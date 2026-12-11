-- Automatic option picking (public.auto_options_choose) now follows the team's 8 Dec 2026 feedback:
--   * only homes whose landlord we can reach (a way to ask the landlord, or a phone);
--   * skip apartment-building pages;
--   * skip homes farther than max_mi (default 10 miles);
--   * Furnished Finder first (prefer_source), then nearest first.
-- Each rule can be turned off in nearsite_config under the key auto_options. The statements also set
-- require_contact = true, max_mi = 10 and prefer_source = "furnished_finder" there, and drop the unused helper
-- public.auto_options_choose_try(jsonb) if it exists.
-- Applied to the live database on 8 Dec 2026, recorded here afterwards. Database version 20261208191246 (auto_options_pick_reachable_near_ff_first).
-- Live behaviour for the function; auto_options.enabled was off at the time, so it only matters once that is switched on.
-- Undo: no copy of the earlier definition was saved in public.nearsite_fn_backup (it holds no row for auto_options_choose),
-- so there is no exact restore from the database. Soft undo: in nearsite_config, key auto_options, set require_contact = false
-- and max_mi = 0 (0 turns the distance rule off); the building-page rule and the Furnished Finder ordering stay.
-- Note: the file starts after the marker line below; everything after it is the applied statements.

-- ==== applied statements (verbatim) ====
CREATE OR REPLACE FUNCTION public.auto_options_choose(p jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 STABLE
 SET search_path TO 'public'
AS $function$
declare
  cfg jsonb := coalesce(public.nearsite_cfg('auto_options'), '{}'::jsonb);
  v_add int := coalesce((cfg->>'add_max')::int, 5);
  v_floor numeric := coalesce((cfg->>'min_margin')::numeric, 800);
  v_run bigint := case when coalesce(p->>'run_id', '') ~ '^[0-9]+$' then (p->>'run_id')::bigint end;
  v_row public.auto_options_runs%rowtype;
  v_urls text[]; v_max numeric; v_target numeric; v_search uuid; v_res jsonb; v_homes jsonb; v_picks jsonb;
  v_done int; v_room int; v_thin int; v_dupes int; v_norent int; v_cheap int; v_min_rent numeric;
  v_nocontact int; v_far int; v_complex int;
  -- 8 Dec 2026 (team feedback): only add homes whose landlord we can reach, skip apartment-building pages,
  -- skip homes known to be far away, and put Furnished Finder first, nearest first. Each rule can be turned off in nearsite_config.
  v_need_contact boolean := coalesce((cfg->>'require_contact')::boolean, true);
  v_max_mi numeric := coalesce((cfg->>'max_mi')::numeric, 10);
  v_first text := coalesce(cfg->>'prefer_source', 'furnished_finder');
begin
  select * into v_row from public.auto_options_runs where id = v_run;
  if not found then return jsonb_build_object('search_ok', false, 'error', 'run not found'); end if;

  select cp.max_rate, cp.target_rent into v_max, v_target
    from public.search_claim_pool cp where cp.claim_source = v_row.claim_source and cp.claim_ref = v_row.claim_ref;
  if v_max is null then return jsonb_build_object('search_ok', false, 'error', 'the claim has no rent limit'); end if;
  v_min_rent := greatest(coalesce((cfg->>'min_rent')::numeric, 700), coalesce((cfg->>'min_rent_share')::numeric, 0.3) * v_max);

  select se.id into v_search from public.searches se
   where se.claim_source = v_row.claim_source and se.claim_ref = v_row.claim_ref order by se.created_at desc limit 1;
  if v_search is null then return jsonb_build_object('search_ok', false, 'error', 'no search was saved for this claim'); end if;

  v_res := public.chat_get_search(v_search, 30, null);
  if v_res->'run' is null or jsonb_typeof(v_res->'run') = 'null' or coalesce(v_res->'run'->>'status', '') <> 'done' then
    return jsonb_build_object('search_ok', false, 'error', 'the outside search did not finish');
  end if;
  v_homes := coalesce(v_res->'homes', '[]'::jsonb);

  select coalesce(array_agg(q.k), '{}') into v_urls
    from (select public.auto_url_key(u.val) as k
            from jsonb_array_elements_text(case when jsonb_typeof(p->'existing_urls') = 'array' then p->'existing_urls' else '[]'::jsonb end) u(val)) q
   where q.k is not null;

  select count(*) into v_done from public.chat_added_homes a
   where a.claim_source = v_row.claim_source and a.claim_ref = v_row.claim_ref and a.added_by = 'auto';
  v_room := greatest(0, v_add - v_done);

  with hs as (
    select t.home, t.ord,
           nullif(t.home->>'rent', '')::numeric as rent,
           (coalesce((t.home->>'on_claim')::boolean, false)
            or coalesce(public.auto_url_key(t.home->>'url') = any(v_urls), false)
            or exists (select 1 from public.external_listings el join public.nearsite_matches nm on nm.property_id = el.property_item_id
                        where el.id = (t.home->>'listing_id')::uuid and v_row.claim_source = 'nearsite'
                          and nm.nearsite_claim_id = v_row.claim_ref and nm.rank < 99)) as dupe
      from jsonb_array_elements(v_homes) with ordinality t(home, ord)
  ), cl as (
    select hs.*,
           case when coalesce(hs.home->>'url', '') ~* 'zillow\.com/(apartments|b)/' then 'complex'
                when v_need_contact and not (coalesce((hs.home->>'can_ask_landlord')::boolean, false) or coalesce((hs.home->>'has_phone')::boolean, false)) then 'no_contact'
                when v_max_mi > 0 and nullif(hs.home->>'distance_mi', '')::numeric > v_max_mi then 'too_far'
                when hs.rent is null then 'no_rent' when hs.rent < v_min_rent then 'too_cheap'
                when hs.rent > v_max - v_floor then 'thin' else 'ok' end as money,
           case when hs.home->>'source' = v_first then 0 else 1 end as src_pr,
           nullif(hs.home->>'distance_mi', '')::numeric as mi
      from hs
  )
  select
    (select coalesce(jsonb_agg(jsonb_build_object('listing_id', q.home->>'listing_id', 'title', q.home->>'title', 'rent', q.rent,
                                 'source', q.home->>'source', 'distance_mi', q.home->'distance_mi', 'url', q.home->>'url',
                                 'full_margin', q.pr = 0) order by q.src_pr, q.pr, q.mi nulls last, q.ord), '[]'::jsonb)
       from (select cl.home, cl.rent, cl.ord, cl.src_pr, cl.mi, case when v_target is not null and cl.rent <= v_target then 0 else 1 end as pr
               from cl where not cl.dupe and cl.money = 'ok'
              order by cl.src_pr, 6, cl.mi nulls last, cl.ord limit v_room) q),
    (select count(*) from cl where not cl.dupe and cl.money = 'thin'),
    (select count(*) from cl where cl.dupe),
    (select count(*) from cl where not cl.dupe and cl.money = 'no_rent'),
    (select count(*) from cl where not cl.dupe and cl.money = 'too_cheap'),
    (select count(*) from cl where not cl.dupe and cl.money = 'no_contact'),
    (select count(*) from cl where not cl.dupe and cl.money = 'too_far'),
    (select count(*) from cl where not cl.dupe and cl.money = 'complex')
    into v_picks, v_thin, v_dupes, v_norent, v_cheap, v_nocontact, v_far, v_complex;

  return jsonb_build_object('search_ok', true,
    'found', coalesce((v_res->'run'->>'found')::int, 0),
    'fitting', coalesce((v_res->'run'->>'fitting')::int, jsonb_array_length(v_homes)),
    'looked_at', jsonb_array_length(v_homes), 'thin', v_thin, 'already_on_claim', v_dupes, 'no_rent', v_norent, 'too_cheap', v_cheap,
    'no_contact', v_nocontact, 'too_far', v_far, 'building_page', v_complex, 'max_mi', v_max_mi,
    'added_before', v_done, 'min_margin', v_floor, 'min_rent', round(v_min_rent), 'rent_max', v_max, 'target_rent', v_target, 'picks', v_picks);
end
$function$;

update public.nearsite_config
   set value = value || '{"require_contact": true, "max_mi": 10, "prefer_source": "furnished_finder"}'::jsonb,
       updated_at = now()
 where key = 'auto_options';

drop function if exists public.auto_options_choose_try(jsonb);