-- APPLIED 11 Dec 2026 15:41 UTC (database version 20261211154115). Hand-made claims (Claim Process board items) follow the same matching rules as Nearsite claims (11 Dec 2026).
--
-- Purpose. public.typed_match_claim(p_ref) now reads the same rules row, nearsite_config.match_rules, that
-- nearsite_match_claim already reads (v4). With match_rules.enabled = true:
--   * search 5, 10, 15, 20 miles (radius_steps_mi) and never past the last step; widen_radius_mi is not used;
--   * a ring is accepted when it holds ring_min_options[ring] homes (5 for the first ring, then 1), counting one
--     per distinct home and applying the same link, furnished and avoid-place checks as the pick;
--   * at most max_options options (10);
--   * homes are skipped when the listing link is on an excluded site, is missing, has a bad link status, or the
--     home is not furnished (nearsite_match_rule_ok);
--   * nearer homes come first: a home in an inner ring always beats one in an outer ring, and the saved rank
--     lists the chosen homes nearest first (the Monday sub-item order follows rank);
--   * each option's "why" text ends with "Source: DB · <site>" (nearsite_source_label), e.g. "DB · Furnished Finder".
-- With match_rules.enabled = false (or the row missing) the function behaves exactly as it does today.
--
-- Where typed claims differ from Nearsite claims on purpose:
--   * no fees or platform share: the cap is the claim's own max_rate (as today);
--   * minimum bedrooms is the typed rule (beds minus size_tolerance), not nearsite_min_beds (no raw text to read);
--   * same-price/same-size/same-distance de-duplication (dedup2) is not added; typed claims keep today's
--     one-per-home de-duplication only;
--   * homes already added to Monday (monday_subitem_id set) are kept and not offered again, as today;
--   * near_perfect and inside_np keep today's meaning (auto-options uses them).
-- Nothing else changes: no table, no other function, no grant. typed_inside_done and auto_options_due_monday are
-- not touched (they read rank, name, distance_mi, monthly_rate and why from typed_matches).
--
-- Access. Service role only, identical to the live function (revoke/grant repeated below, same result).
--
-- Undo (either one):
--   1. Switch off:  update public.nearsite_config set value = value || '{"enabled": false}'::jsonb, updated_at = now()
--                    where key = 'match_rules';   -- NOTE: this also switches off the Nearsite claim rules.
--   2. Put the old function back (the text is saved by the insert below):
--        do $u$ declare d text; begin
--          select def into d from public.nearsite_fn_backup
--           where fn_name = 'typed_match_claim' and reason like 'before typed rules%' order by id desc limit 1;
--          if d is null then raise exception 'backup not found'; end if;
--          execute d;
--        end $u$;
--   Options already added to Monday are never touched by this change or by its undo.

insert into public.nearsite_fn_backup (fn_name, def, reason, saved_at)
select 'typed_match_claim', pg_get_functiondef(p.oid),
       'before typed rules: 5/10/15/20 mile rings, max 10, nearest first, link/furnished exclusions, source label (11 Dec 2026)', now()
  from pg_proc p where p.proname = 'typed_match_claim' and p.pronamespace = 'public'::regnamespace;

create or replace function public.typed_match_claim(p_ref text)
 returns jsonb
 language plpgsql
 set search_path to 'public', 'extensions'
as $function$
declare
  s public.search_claims;
  v_target numeric := public.nearsite_cfg('markup_target')::text::numeric;
  v_floor numeric := public.nearsite_cfg('markup_floor')::text::numeric;
  v_max int := coalesce(public.nearsite_cfg('max_subitems')::text::int, 20);
  v_tol numeric := coalesce(public.nearsite_cfg('size_tolerance')::text::numeric, 1);
  v_widen numeric := coalesce(public.nearsite_cfg('widen_radius_mi')::text::numeric, 20);
  v_np_mi numeric := coalesce((public.nearsite_cfg('auto_options')->>'near_perfect_max_mi')::numeric, 10);
  -- Same rules row as nearsite_match_claim. enabled=false gives today's behaviour exactly.
  v_rules jsonb := coalesce(public.nearsite_cfg('match_rules'), '{}'::jsonb);
  v_new boolean := false;
  v_fit_target int := 1; v_fit_only boolean := false; v_ring_min jsonb; v_need int := 1;
  v_steps jsonb;
  v_cap numeric; v_radius numeric; v_step numeric; v_count int := 0; v_avoid text[];
  v_beds_min numeric; v_baths_min numeric; v_pets boolean; v_found int; v_np int;
begin
  v_new := coalesce((v_rules->>'enabled')::boolean, false);
  v_steps := public.nearsite_cfg('radius_steps_mi');
  if v_new then
    v_max := coalesce((v_rules->>'max_options')::int, v_max);
    v_fit_target := case when jsonb_typeof(v_rules->'ring_min_options') = 'number' then (v_rules->>'ring_min_options')::int else 1 end;
    v_ring_min := case when jsonb_typeof(v_rules->'ring_min_options') = 'array' then v_rules->'ring_min_options' end;
    v_fit_only := coalesce((v_rules->>'ring_fit_only')::boolean, false);
    v_steps := coalesce(v_rules->'radius_steps_mi', v_steps);
  end if;

  select * into s from public.search_claims where claim_source = 'monday' and claim_ref = p_ref;
  if not found or s.lat is null then return jsonb_build_object('ok', false, 'reason', 'no claim or no location'); end if;
  v_cap := case when s.max_rate > 0 then s.max_rate end;
  v_avoid := public.nearsite_avoid_places(s.notes);
  v_beds_min := case when s.beds is not null then greatest(s.beds - v_tol, 0) end;
  v_baths_min := case when s.baths is not null then greatest(s.baths - v_tol, 0) end;
  v_pets := coalesce(s.pets, '') ~ '[1-9]' or (coalesce(s.pets, '') ~* '\m(dog|cat|pet)s?\M' and coalesce(s.pets, '') !~* '\mno\M');

  if not v_new then
    -- Today's rule, unchanged: widen until there are v_max candidates, then up to widen_radius_mi.
    for v_step in select x::numeric from jsonb_array_elements_text(v_steps) x loop
      v_radius := v_step;
      select count(*) into v_count from public.nearsite_candidates(s.lat, s.lng, v_beds_min, v_baths_min, v_cap, v_step, s.move_in, 500);
      exit when v_count >= v_max;
    end loop;
    if v_count < v_max and v_widen > coalesce(v_radius, 0) then v_radius := v_widen; end if;
  else
    -- Rules rule: stop at the first ring that holds enough homes (ring_min_options). Never beyond the last ring.
    for v_step, v_need in select x.val::numeric, coalesce((v_ring_min->>(x.ord::int - 1))::int, v_fit_target)
                            from jsonb_array_elements_text(v_steps) with ordinality x(val, ord) order by x.ord loop
      v_radius := v_step;
      select count(distinct coalesce(public.nearsite_home_key(cd.name), cd.property_id)) filter (where not v_fit_only or (
                   (s.beds is null or cd.bedrooms is null or cd.bedrooms >= s.beds)
               and (s.baths is null or cd.bathrooms is null or cd.bathrooms >= s.baths)
               and not (v_cap is not null and cd.monthly_rate is not null and v_cap - cd.monthly_rate < v_floor)
               and (not v_pets or coalesce(pa.pet_status, '') !~* '^\s*(no|not)\M')))
        into v_count
        from public.nearsite_candidates(s.lat, s.lng, v_beds_min, v_baths_min, v_cap, v_step, s.move_in, 500) cd
        left join public.properties pa on pa.monday_item_id = cd.property_id
       where not public.nearsite_is_avoided(v_avoid, pa.city, cd.name)
         and public.nearsite_match_rule_ok(v_rules, pa.property_link, pa.link_status, pa.furnished);
      exit when v_count >= v_need;
    end loop;
  end if;

  delete from public.typed_matches where claim_ref = p_ref and monday_subitem_id is null;

  with cand as (
    select cd.*, pa.zipcode, pa.pet_status, pa.property_link as listing_link
      from public.nearsite_candidates(s.lat, s.lng, v_beds_min, v_baths_min, v_cap, v_radius, s.move_in, 500) cd
      left join public.properties pa on pa.monday_item_id = cd.property_id
     where not public.nearsite_is_avoided(v_avoid, pa.city, cd.name)
       and (not v_new or public.nearsite_match_rule_ok(v_rules, pa.property_link, pa.link_status, pa.furnished))
  ), scored as (
    select cand.*,
      case when v_cap is null or cand.monthly_rate is null then null else round(v_cap - cand.monthly_rate, 0) end as margin,
      s.beds as want_beds,
      public.rubric_distance(cand.distance_mi) as p_dist,
      public.rubric_size(s.beds, s.baths, cand.bedrooms, cand.bathrooms) as p_size,
      case when (lower(coalesce(cand.availability, '')) like '%now%' or lower(coalesce(cand.availability, '')) = 'available')
                and lower(coalesce(cand.availability, '')) not like '%unverified%' and cand.monthly_rate is not null then 100 else 70 end as p_speed,
      public.rubric_availability(cand.availability, cand.next_availability, s.move_in) as p_avail,
      case when not v_pets then 100
           when coalesce(btrim(cand.pet_status), '') = '' then 50
           when cand.pet_status ~* '^\s*(no|not)\M' then 0 else 100 end as p_needs,
      public.rubric_margin(case when v_cap is null or cand.monthly_rate is null then null else v_cap - cand.monthly_rate end, v_target, v_floor) as p_margin,
      case when s.zip is not null and cand.zipcode is not null and left(cand.zipcode, 5) = left(s.zip, 5) then 5 else 0 end as s_zip,
      ((s.beds is not null and cand.bedrooms is not null and cand.bedrooms < s.beds)
        or (s.baths is not null and cand.bathrooms is not null and cand.bathrooms < s.baths)) as is_smaller,
      (v_cap is not null and cand.monthly_rate is not null and v_cap - cand.monthly_rate < v_floor) as is_thin,
      (cand.distance_mi > 50) as is_far,
      case when v_pets then coalesce(cand.pet_status, '') !~* '^\s*(no|not)\M' else true end as pets_ok
    from cand
  ), final as (
    select f.*, public.rubric_score(f.p_dist, f.p_size, f.p_speed, f.p_avail, f.p_needs, f.p_margin) as score,
           (f.is_smaller or not f.pets_ok or f.p_avail is null) as is_blocked
      from scored f
  ), dedup as (
    select d.* from (select f2.*, row_number() over (partition by coalesce(public.nearsite_home_key(f2.name), f2.property_id)
                                                    order by f2.is_blocked, f2.score desc, f2.distance_mi) as rn from final f2) d
     where d.rn = 1
  ), pool as (
    select f.* from dedup f
     where not exists (select 1 from public.typed_matches t where t.claim_ref = p_ref and t.property_id = f.property_id)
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
        case when v_new then (select count(*) from jsonb_array_elements_text(v_steps) st where st::numeric < n.distance_mi) else 0 end,
        case when not n.is_thin and not n.is_blocked and n.nt_rank <= 10 then 0 else 1 end,
        n.is_blocked, n.score desc, n.distance_mi,
        case when n.want_beds is not null and n.bedrooms = n.want_beds then 0 else 1 end, n.p_speed desc, coalesce(n.margin, 0) desc,
        case n.availability when 'Available Now' then 0 when 'Available Soon' then 1 when 'Available (Unverified)' then 2 else 3 end,
        case n.trust when 'green' then 0 else 1 end, n.property_id) as r
      from nt n
  ), picked as (
    -- r picks the best v_max homes; r_near lists those closest first. Old behaviour keeps r as the saved rank.
    select r.*, row_number() over (order by r.distance_mi, r.r) as r_near
      from ranked r where r.r <= v_max
  )
  insert into public.typed_matches (claim_ref, property_id, rank, score, name, distance_mi, monthly_rate, margin_usd, bedrooms, bathrooms,
                                    availability, thin, smaller, far, pets_ok, near_perfect, why)
  select p_ref, r.property_id, case when v_new then r.r_near else r.r end, r.score, r.name, r.distance_mi, r.monthly_rate, r.margin, r.bedrooms, r.bathrooms, r.availability,
         r.is_thin, r.is_smaller, r.is_far, r.pets_ok,
         (not r.is_smaller and not r.is_far and r.pets_ok and coalesce(r.margin, 0) >= v_target and r.distance_mi <= v_np_mi
          and coalesce(r.availability, '') <> 'Unavailable'),
         concat_ws(' · ',
           case when r.margin is not null then 'Margin $' || to_char(r.margin, 'FM999,999') || '/mo' end,
           trim_scale(r.distance_mi)::text || ' mi',
           coalesce(trim_scale(r.bedrooms)::text, '?') || ' bd / ' || coalesce(trim_scale(r.bathrooms)::text, '?') || ' ba',
           coalesce(r.availability, 'Availability not checked'),
           case when r.is_thin then 'Thin margin' end,
           case when r.is_smaller then 'Smaller than requested' end,
           case when v_pets and not r.pets_ok then 'Check pet policy' end,
           case when v_new then 'Source: DB · ' || public.nearsite_source_label(r.listing_link) end)
    from picked r;

  select count(*), count(*) filter (where near_perfect) into v_found, v_np from public.typed_matches where claim_ref = p_ref;
  update public.search_claims set inside_np = v_np, updated_at = now() where claim_source = 'monday' and claim_ref = p_ref;
  return jsonb_build_object('ok', true, 'found', v_found, 'near_perfect', v_np, 'radius_mi', v_radius, 'cap', v_cap);
end
$function$;

revoke all on function public.typed_match_claim(text) from public, anon, authenticated;
grant execute on function public.typed_match_claim(text) to service_role;
