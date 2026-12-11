-- Louise's matching rules (agreed 9 Dec 2026), built as a separate test copy first.
-- Adds: a saved copy of the live nearsite_match_claim, the rules row nearsite_config.match_rules (enabled = false),
-- the helper public.nearsite_match_rule_ok, the TEST COPY public.nearsite_match_claim_v4(text), and a dry-run function
-- public.nearsite_match_dryrun(text, jsonb) that runs the copy and then rolls everything back.
-- The rules: search 5, 10, 15, 20 miles and never past 20; at most 10 options; closest first; leave out listing sites
-- (Zillow, Trulia, Airbnb, VRBO, HotPads, Realtor), homes with no link, bad or missing links, and homes not fully furnished.
-- Applied to the live database on 10 Dec 2026, recorded here afterwards. Database version 20261210173603 (nearsite_match_v4_candidate_louise_rules).
-- Test copy, not live behaviour: live matching is unchanged by this migration. The v4 function is not called by the workflows,
-- and match_rules.enabled was false. (The rules were switched on later, see 20261211c_nearsite_match_rules_v4_live_per_fuzz_2026_12_11.sql.)
-- Undo: the live nearsite_match_claim was not changed here. A copy of it was saved in public.nearsite_fn_backup,
-- row saved with reason 'before v4: 5/10/15/20 mile tiers, max 10, closest first, listing-site/bad-link/not-furnished exclusions (Louise, 2026-12-09 meeting)'.
-- To remove the test objects: drop function public.nearsite_match_dryrun(text, jsonb); drop function public.nearsite_match_claim_v4(text);
-- drop function public.nearsite_match_rule_ok(jsonb, text, text, text); delete from public.nearsite_config where key = 'match_rules';
-- Note: the file starts after the marker line below; everything after it is the applied statements.

-- ==== applied statements (verbatim) ====
-- Louise's matching rules (Dec 9 meeting), built as a separate copy first. Live matching is unchanged by this migration.
insert into public.nearsite_fn_backup (fn_name, def, reason, saved_at)
select 'nearsite_match_claim', pg_get_functiondef(p.oid), 'before v4: 5/10/15/20 mile tiers, max 10, closest first, listing-site/bad-link/not-furnished exclusions (Louise, 2026-12-09 meeting)', now()
  from pg_proc p where p.proname = 'nearsite_match_claim' and p.pronamespace = 'public'::regnamespace;

insert into public.nearsite_config (key, value, updated_at)
select 'match_rules', '{"enabled": false, "version": 4, "radius_steps_mi": [5, 10, 15, 20], "fit_target": 5, "max_options": 10, "exclude_link_regex": "zillow\\.com|trulia\\.com|airbnb\\.|vrbo\\.com|hotpads\\.com|realtor\\.com", "require_link": true, "exclude_link_status": ["BAD LINK", "Missing Link"], "exclude_furnished": ["No", "Semi-Furnished"]}'::jsonb, now()
 where not exists (select 1 from public.nearsite_config where key = 'match_rules');

create or replace function public.nearsite_match_rule_ok(p_rules jsonb, p_link text, p_link_status text, p_furnished text)
 returns boolean language sql immutable set search_path to 'public'
as $f$
  select (nullif(p_rules->>'exclude_link_regex', '') is null or coalesce(p_link, '') !~* (p_rules->>'exclude_link_regex'))
     and (not coalesce((p_rules->>'require_link')::boolean, false) or coalesce(btrim(p_link), '') <> '')
     and not (coalesce(p_rules->'exclude_link_status', '[]'::jsonb) ? coalesce(p_link_status, ''))
     and not (coalesce(p_rules->'exclude_furnished', '[]'::jsonb) ? coalesce(p_furnished, ''))
$f$;

create or replace function public.nearsite_match_claim_v4(p_id text)
 returns jsonb
 language plpgsql
 set search_path to 'public', 'extensions'
as $function$
declare
  c public.nearsite_claims;
  v_target numeric := public.nearsite_cfg('markup_target')::text::numeric;
  v_floor numeric := public.nearsite_cfg('markup_floor')::text::numeric;
  v_plat_default numeric := public.nearsite_cfg('platform_fee_default')::text::numeric;
  v_max int := public.nearsite_cfg('max_subitems')::text::int;
  v_min int := public.nearsite_cfg('min_matches')::text::int;
  v_tol numeric := coalesce(public.nearsite_cfg('size_tolerance')::text::numeric, 1);
  v_widen numeric := coalesce(public.nearsite_cfg('widen_radius_mi')::text::numeric, 100);
  -- v4 (Louise, 9 Dec 2026): rules live in nearsite_config.match_rules. enabled=false gives the old behaviour exactly.
  v_rules jsonb := coalesce(public.nearsite_cfg('match_rules'), '{}'::jsonb);
  v_new boolean := false;
  v_fit_target int := 5;
  v_steps jsonb;
  v_plat numeric; v_fees numeric; v_cap numeric; v_target_rent numeric;
  v_radius numeric; v_step numeric; v_count int := 0; v_found int; v_fit int; v_thin int; v_status text;
  v_am_name text; v_am_email text; v_lat double precision; v_lng double precision; v_avoid text[];
  v_beds_min numeric; v_baths_min numeric; v_pets boolean;
begin
  v_new := coalesce((v_rules->>'enabled')::boolean, false);
  v_steps := public.nearsite_cfg('radius_steps_mi');
  if v_new then
    v_max := coalesce((v_rules->>'max_options')::int, v_max);
    v_fit_target := coalesce((v_rules->>'fit_target')::int, v_min, 5);
    v_steps := coalesce(v_rules->'radius_steps_mi', v_steps);
  end if;

  select * into c from public.nearsite_claims where nearsite_claim_id = p_id;
  if not found then raise exception 'nearsite claim % not found', p_id; end if;

  select am_name, am_email into v_am_name, v_am_email from public.nearsite_am_routing where state = c.state and active;
  if v_am_email is null then
    v_am_name := public.nearsite_cfg('default_am')->>'name';
    v_am_email := public.nearsite_cfg('default_am')->>'email';
  end if;

  if c.lat is null and c.zip is not null then
    select avg(p.lat), avg(p.lng) into v_lat, v_lng from public.properties p
     where p.zipcode = c.zip and p.geom is not null and p.geocode_status = 'ok';
    if v_lat is not null then
      update public.nearsite_claims set lat = v_lat, lng = v_lng, geo_precision = 'zip area', geo_source = 'centre of our homes in the zip'
       where nearsite_claim_id = p_id;
    end if;
  end if;
  if v_lat is null and c.lat is null and c.city is not null and c.state is not null then
    select avg(p.lat), avg(p.lng) into v_lat, v_lng from public.properties p
     where lower(p.city) = lower(c.city) and public.nearsite_state_code(p.state) = c.state and p.geom is not null and p.geocode_status = 'ok';
    if v_lat is not null then
      update public.nearsite_claims set lat = v_lat, lng = v_lng, geo_precision = 'city area', geo_source = 'centre of our homes in the city'
       where nearsite_claim_id = p_id;
    end if;
  end if;
  select * into c from public.nearsite_claims where nearsite_claim_id = p_id;

  v_plat := coalesce(c.platform_fee_pct, v_plat_default);
  v_fees := public.nearsite_fees_monthly(c.budget_monthly, c.referral_fee_rate, c.referral_fee_type, c.referral_fee_cap, c.referral_fee_enabled, v_plat);
  v_cap := case when c.budget_monthly > 0 then round(c.budget_monthly - coalesce(v_fees, 0), 2) end;
  v_target_rent := case when v_cap is not null then round(v_cap - v_target, 2) end;

  if c.lat is null then
    update public.nearsite_claims set match_status = 'Needs location', max_rate = v_cap, fees_monthly = v_fees, target_rent = v_target_rent, radius_used_mi = null,
      assigned_am_name = v_am_name, assigned_am_email = v_am_email,
      match_state = 'done', sync_state = 'pending', sync_next_at = now(), last_error = 'No usable loss address', updated_at = now()
     where nearsite_claim_id = p_id;
    insert into public.nearsite_claim_events (nearsite_claim_id, kind, detail) values (p_id, 'matched', jsonb_build_object('status', 'Needs location'));
    return jsonb_build_object('ok', true, 'match_status', 'Needs location', 'matches', 0);
  end if;

  v_avoid := public.nearsite_avoid_places(c.notes);
  v_beds_min := public.nearsite_min_beds(c.beds, c.raw, v_tol);
  v_baths_min := case when c.baths is not null then greatest(c.baths - v_tol, 0) end;
  v_pets := coalesce(c.pets, '') ~ '[1-9]' or (coalesce(c.pets, '') ~* '\m(dog|cat|pet)s?\M' and coalesce(c.pets, '') !~* '\mno\M');

  -- Old rule: widen until there are v_max candidates. New rule: stop at the first ring (5, 10, 15, 20 mi) that holds
  -- v_fit_target homes that fit (right size, full margin, pets ok). Never beyond the last ring.
  for v_step in select x::numeric from jsonb_array_elements_text(v_steps) x loop
    v_radius := v_step;
    select count(distinct coalesce(public.nearsite_home_key(cd.name), cd.property_id)) filter (where not v_new or (
                 (c.beds is null or cd.bedrooms is null or cd.bedrooms >= c.beds)
             and (c.baths is null or cd.bathrooms is null or cd.bathrooms >= c.baths)
             and not (v_cap is not null and cd.monthly_rate is not null and v_cap - cd.monthly_rate < v_floor)
             and (not v_pets or coalesce(pa.pet_status, '') !~* '^\s*(no|not)\M')))
      into v_count
      from public.nearsite_candidates(c.lat, c.lng, v_beds_min, v_baths_min, v_cap, v_step, c.move_in, 500) cd
      left join public.properties pa on pa.monday_item_id = cd.property_id
     where not public.nearsite_is_avoided(v_avoid, pa.city, cd.name)
       and (not v_new or public.nearsite_match_rule_ok(v_rules, pa.property_link, pa.link_status, pa.furnished));
    exit when v_count >= case when v_new then v_fit_target else v_max end;
  end loop;
  if not v_new and v_count < v_max and v_widen > v_radius then v_radius := v_widen; end if;

  update public.nearsite_matches
     set rank = 99, why = case when monday_subitem_id is not null then 'No longer fits after the claim changed' else why end
   where nearsite_claim_id = p_id;

  with cand as (
    select cd.*, pa.zipcode, pa.pet_status
      from public.nearsite_candidates(c.lat, c.lng, v_beds_min, v_baths_min, v_cap, v_radius, c.move_in, 500) cd
      left join public.properties pa on pa.monday_item_id = cd.property_id
     where not public.nearsite_is_avoided(v_avoid, pa.city, cd.name)
       and (not v_new or public.nearsite_match_rule_ok(v_rules, pa.property_link, pa.link_status, pa.furnished))
  ), scored as (
    select cand.*,
      case when v_cap is null or cand.monthly_rate is null then null else round(v_cap - cand.monthly_rate, 0) end as margin,
      c.beds as want_beds,
      public.rubric_distance(cand.distance_mi) as p_dist,
      public.rubric_size(c.beds, c.baths, cand.bedrooms, cand.bathrooms) as p_size,
      case when (lower(coalesce(cand.availability, '')) like '%now%' or lower(coalesce(cand.availability, '')) = 'available')
                and lower(coalesce(cand.availability, '')) not like '%unverified%' and cand.monthly_rate is not null then 100 else 70 end as p_speed,
      public.rubric_availability(cand.availability, cand.next_availability, c.move_in) as p_avail,
      case when not v_pets then 100
           when coalesce(btrim(cand.pet_status), '') = '' then 50
           when cand.pet_status ~* '^\s*(no|not)\M' then 0 else 100 end as p_needs,
      public.rubric_margin(case when v_cap is null or cand.monthly_rate is null then null else v_cap - cand.monthly_rate end, v_target, v_floor) as p_margin,
      case when c.zip is not null and cand.zipcode is not null and left(cand.zipcode, 5) = c.zip then 5 else 0 end as s_zip,
      ((c.beds is not null and cand.bedrooms is not null and cand.bedrooms < c.beds)
        or (c.baths is not null and cand.bathrooms is not null and cand.bathrooms < c.baths)) as is_smaller,
      (v_cap is not null and cand.monthly_rate is not null and v_cap - cand.monthly_rate < v_floor) as is_thin,
      (cand.distance_mi > 50) as is_far,
      case when v_pets then coalesce(cand.pet_status, '') !~* '^\s*(no|not)\M' else true end as pets_ok
    from cand
  ), final as (
    select s.*, public.rubric_score(s.p_dist, s.p_size, s.p_speed, s.p_avail, s.p_needs, s.p_margin) as score,
           (s.is_smaller or not s.pets_ok or s.p_avail is null) as is_blocked
      from scored s
  ), dedup as (
    select d.* from (
      select f2.*, row_number() over (partition by coalesce(public.nearsite_home_key(f2.name), f2.property_id)
                                      order by f2.is_blocked, f2.score desc, f2.distance_mi) as rn_dup
        from final f2) d
     where d.rn_dup = 1
  ), dedup2 as (
    select d2.* from (
      select x.*, row_number() over (partition by x.monthly_rate, x.bedrooms, x.bathrooms, round(x.distance_mi * 10)
                                     order by x.is_blocked, x.score desc, x.distance_mi) as rn_dup2
        from dedup x) d2
     where d2.rn_dup2 = 1
  ), pool as (
    select d.* from dedup2 d
  ),
  nt as (
    select p.*, row_number() over (partition by (not p.is_thin and not p.is_blocked)
        order by p.score desc, p.distance_mi,
        case when p.want_beds is not null and p.bedrooms = p.want_beds then 0 else 1 end, p.p_speed desc, coalesce(p.margin, 0) desc,
        case p.availability when 'Available Now' then 0 when 'Available Soon' then 1 when 'Available (Unverified)' then 2 else 3 end,
        case p.trust when 'green' then 0 else 1 end, p.property_id) as nt_rank
      from pool p
  ), ranked as (
    select n.*, row_number() over (order by
        case when not n.is_thin and not n.is_blocked and n.nt_rank <= 10 then 0 else 1 end,
        n.is_blocked, n.score desc, n.distance_mi,
        case when n.want_beds is not null and n.bedrooms = n.want_beds then 0 else 1 end, n.p_speed desc, coalesce(n.margin, 0) desc,
        case n.availability when 'Available Now' then 0 when 'Available Soon' then 1 when 'Available (Unverified)' then 2 else 3 end,
        case n.trust when 'green' then 0 else 1 end, n.property_id) as r
      from nt n
  )
  , picked as (
    -- r picks the best v_max homes inside the ring; r_near lists those closest first (Louise: always closest first).
    select r.*, row_number() over (order by r.distance_mi, r.r) as r_near, concat_ws(' · ',
        case when r.margin is not null then 'Margin $' || to_char(r.margin, 'FM999,999') || '/mo' else 'No budget posted' end,
        trim_scale(r.distance_mi)::text || ' mi',
        coalesce(trim_scale(r.bedrooms)::text, '?') || ' bd / ' || coalesce(trim_scale(r.bathrooms)::text, '?') || ' ba',
        coalesce(r.availability, 'Availability not checked'),
        case when r.is_thin then 'Thin margin (under $' || to_char(v_floor, 'FM999,999') || ')' end,
        case when r.is_smaller then 'Smaller than requested' end,
        case when r.is_far then 'Beyond 50 mi' end,
        case when r.s_zip > 0 then 'Same zip' end,
        case when v_pets and not r.pets_ok then 'Check pet policy' end) as why_text
    from ranked r
    where r.r <= v_max
  )
  insert into public.nearsite_matches (nearsite_claim_id, property_id, rank, score, distance_mi, monthly_rate, pct_of_budget,
      headroom_usd, margin_usd, thin, same_zip, zipcode, pets_ok, bedrooms, bathrooms, availability, trust, why, stretch, smaller, score_breakdown)
  select p_id, pk.property_id, case when v_new then pk.r_near else pk.r end, pk.score, pk.distance_mi, pk.monthly_rate,
    case when c.budget_monthly > 0 and pk.monthly_rate > 0 then round(100 * pk.monthly_rate / c.budget_monthly, 1) end,
    pk.margin, pk.margin, pk.is_thin, pk.s_zip > 0, pk.zipcode, pk.pets_ok,
    pk.bedrooms, pk.bathrooms, pk.availability, pk.trust, pk.why_text, pk.is_far, pk.is_smaller,
    jsonb_build_object('distance', round(pk.p_dist, 1), 'size', round(pk.p_size, 1), 'speed', pk.p_speed, 'availability', pk.p_avail,
      'needs', pk.p_needs, 'margin', round(pk.p_margin, 1), 'zip', pk.s_zip,
      'thin', pk.is_thin, 'far', pk.is_far, 'smaller', pk.is_smaller, 'pets_ok', pk.pets_ok, 'blocked', pk.is_blocked,
      'radius_mi', v_radius, 'cap', v_cap, 'target_rent', v_target_rent, 'fees_monthly', v_fees, 'platform_pct', v_plat,
      'version', case when v_new then 4 else 3 end)
  from picked pk
  on conflict (nearsite_claim_id, property_id) do update set
    rank = excluded.rank, score = excluded.score, distance_mi = excluded.distance_mi, monthly_rate = excluded.monthly_rate,
    pct_of_budget = excluded.pct_of_budget, headroom_usd = excluded.headroom_usd, margin_usd = excluded.margin_usd, thin = excluded.thin,
    same_zip = excluded.same_zip, zipcode = excluded.zipcode, pets_ok = excluded.pets_ok, bedrooms = excluded.bedrooms,
    bathrooms = excluded.bathrooms, availability = excluded.availability, trust = excluded.trust, why = excluded.why,
    stretch = excluded.stretch, smaller = excluded.smaller, score_breakdown = excluded.score_breakdown;

  select count(*), count(*) filter (where not smaller and not thin), count(*) filter (where thin) into v_found, v_fit, v_thin
    from public.nearsite_matches where nearsite_claim_id = p_id and rank < 99;
  v_status := case when v_found = 0 then 'No Match' when v_fit >= v_min then 'Matched' else 'Partial' end;

  update public.nearsite_claims set match_status = v_status, max_rate = v_cap, fees_monthly = v_fees, target_rent = v_target_rent, radius_used_mi = v_radius,
    assigned_am_name = v_am_name, assigned_am_email = v_am_email,
    match_state = 'done', sync_state = 'pending', sync_next_at = now(), last_error = null, updated_at = now()
   where nearsite_claim_id = p_id;
  insert into public.nearsite_claim_events (nearsite_claim_id, kind, detail)
  values (p_id, 'matched', jsonb_build_object('status', v_status, 'found', v_found, 'fit', v_fit, 'thin', v_thin, 'radius_mi', v_radius,
                                              'cap', v_cap, 'target_rent', v_target_rent, 'fees_monthly', v_fees,
                                              'version', case when v_new then 4 else 3 end));

  return jsonb_build_object('ok', true, 'match_status', v_status, 'matches', v_found, 'fit', v_fit, 'thin', v_thin,
                            'radius_mi', v_radius, 'cap', v_cap, 'target_rent', v_target_rent, 'fees_monthly', v_fees, 'geo_precision', c.geo_precision);
end $function$;

-- Dry run: runs the v4 copy for one claim with the given rules, reads the result, then rolls everything back. Nothing is saved.
create or replace function public.nearsite_match_dryrun(p_id text, p_rules jsonb)
 returns jsonb language plpgsql set search_path to 'public', 'extensions'
as $d$
declare v jsonb;
begin
  begin
    update public.nearsite_config set value = p_rules where key = 'match_rules';
    perform public.nearsite_match_claim_v4(p_id);
    select jsonb_build_object('n', count(*), 'fit', count(*) filter (where not m.smaller and not m.thin),
             'min_mi', min(m.distance_mi), 'max_mi', max(m.distance_mi),
             'radius', (select radius_used_mi from public.nearsite_claims where nearsite_claim_id = p_id),
             'status', (select match_status from public.nearsite_claims where nearsite_claim_id = p_id),
             'ordered', coalesce(bool_and(m.rank = m.rn), true),
             'ids', coalesce(jsonb_agg(m.property_id order by m.rank), '[]'::jsonb))
      into v
      from (select nm.*, row_number() over (order by nm.distance_mi, nm.rank) as rn
              from public.nearsite_matches nm where nm.nearsite_claim_id = p_id and nm.rank < 99) m;
    raise exception 'dry run rollback' using errcode = 'P0D01';
  exception when sqlstate 'P0D01' then
    null;
  end;
  return v;
end $d$;
revoke all on function public.nearsite_match_dryrun(text, jsonb) from public, anon, authenticated;