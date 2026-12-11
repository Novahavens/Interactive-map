-- The map's own match scores follow the scoring rubric (docs/scoring-rubric.md), adopted by the owner on 7 Dec 2026.
-- APPLIED to the live database on 7 Dec 2026, on the owner's word. It changes which homes the matcher picks and how they are ranked.
--
-- Changes the two matchers, nearsite_match_claim (Nearsite claims) and typed_match_claim (Claim Process Board claims):
--   * Six part scores weighted into 100: distance 35, size 25, speed to send 15, availability 10, needs 10, margin 5
--     (before: margin 40, bedrooms 25, distance 25, bathrooms 10, same zip 5, which added up to 105 and was capped).
--   * A thin margin no longer ranks a home last. It is flagged ("Thin margin") and the home keeps its place by score, except
--     that the first ten places on a claim go to the ten best homes that clear the margin floor (owner's call, 7 Dec 2026).
--   * Homes that rank last now: smaller than requested, pets refused on a pet claim, not free for the move-in date.
--   * Same zip no longer adds points (it still shows in the why text).
--   * Ties: closer, then exact bedrooms, then sooner to send, then more margin.
-- The part scores are small pure functions (rubric_*) so they can be tested on their own and checked against the
-- agent's Python rubric (nearsite-agent/lib/nearsite_core/rubric.py). Nothing else about the matchers changes: same
-- candidate search, same radius steps, same dedup, same columns written, same Monday sync.
--
-- Roll back: before applying, the two matchers as they were were copied inside the database as
-- public.typed_match_claim_pre_rubric(text) and public.nearsite_match_claim_pre_rubric(text) (service_role only).
-- To undo, re-create each original from its copy, for example:
--   do $$ declare d text; begin
--     select replace(pg_get_functiondef('public.typed_match_claim_pre_rubric(text)'::regprocedure), '_pre_rubric(', '(') into d; execute d;
--     select replace(pg_get_functiondef('public.nearsite_match_claim_pre_rubric(text)'::regprocedure), '_pre_rubric(', '(') into d; execute d;
--   end $$;
-- then drop the rubric_* functions (rubric_distance, rubric_size, rubric_availability, rubric_margin, rubric_score).
-- Picks already written keep the scores they were given; the next run of a claim rewrites them.

-- 100 within 2 mi, 60 at 5, 40 at 10, 20 at 20, 0 at 50 (straight lines between); unknown 30.
create or replace function public.rubric_distance(p_mi numeric)
returns numeric language sql immutable set search_path to 'public' as $$
  select case
    when p_mi is null then 30
    when p_mi <= 2 then 100
    when p_mi <= 5 then 100 - (p_mi - 2) * 40 / 3
    when p_mi <= 10 then 60 - (p_mi - 5) * 4
    when p_mi <= 20 then 40 - (p_mi - 10) * 2
    when p_mi <= 50 then 20 - (p_mi - 20) * 2 / 3
    else 0 end $$;

-- Bedrooms first: exact 100, one extra 60, two or more extra 35, fewer 0, unknown 50; then minus 50 for a bathroom or
-- more short, minus 20 for half a bathroom short. Clamped to 0..100.
create or replace function public.rubric_size(p_need_beds numeric, p_need_baths numeric, p_beds numeric, p_baths numeric)
returns numeric language sql immutable set search_path to 'public' as $$
  select greatest(0, least(100,
    case when p_beds is null then 50
         when p_need_beds is null or p_need_beds = 0 then 100
         when p_beds < p_need_beds then 0
         when p_beds = p_need_beds then 100
         when p_beds - p_need_beds <= 1 then 60
         else 35 end
    - case when p_baths is not null and p_need_baths is not null and p_need_baths <> 0 then
        case when p_need_baths - p_baths >= 1 then 50 when p_need_baths - p_baths > 0 then 20 else 0 end
      else 0 end)) $$;

-- Free for the move-in date 100; free 1 to 3 days after 80; 4 to 6 days after 60; not checked 50. Not free, or free
-- only a week or more after move-in: null (the caller ranks the home last).
create or replace function public.rubric_availability(p_availability text, p_next date, p_move_in date)
returns numeric language sql immutable set search_path to 'public' as $$
  select case
    when lower(coalesce(p_availability, '')) ~ '(not available|unavailable|listing removed|booked)' then
      case when p_next is not null and p_move_in is not null and p_next <= p_move_in then 100 end
    when p_next is not null and p_move_in is not null then
      case when p_next - p_move_in <= 0 then 100 when p_next - p_move_in <= 3 then 80
           when p_next - p_move_in >= 7 then null else 60 end
    when (lower(coalesce(p_availability, '')) like '%now%' or lower(coalesce(p_availability, '')) = 'available')
         and lower(coalesce(p_availability, '')) not like '%unverified%' then 100
    else 50 end $$;

-- What we keep each month against the target and the floor: at or above the target 100; between the floor and the
-- target 50 to 100; under the floor 0 (flagged, not dropped); rent or budget unknown 50.
create or replace function public.rubric_margin(p_margin numeric, p_target numeric, p_floor numeric)
returns numeric language sql immutable set search_path to 'public' as $$
  select case
    when p_margin is null then 50
    when p_margin >= p_target then 100
    when p_margin >= p_floor then 50 + 50 * (p_margin - p_floor) / greatest(p_target - p_floor, 1)
    else 0 end $$;

create or replace function public.rubric_score(p_distance numeric, p_size numeric, p_speed numeric, p_avail numeric,
                                                p_needs numeric, p_margin numeric)
returns numeric language sql immutable set search_path to 'public' as $$
  select least(100, round(0.35 * coalesce(p_distance, 0) + 0.25 * coalesce(p_size, 0) + 0.15 * coalesce(p_speed, 0)
                          + 0.10 * coalesce(p_avail, 0) + 0.10 * coalesce(p_needs, 0) + 0.05 * coalesce(p_margin, 0), 1)) $$;

-- Claim Process Board claims.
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
  v_cap numeric; v_radius numeric; v_step numeric; v_count int := 0; v_avoid text[];
  v_beds_min numeric; v_baths_min numeric; v_pets boolean; v_found int; v_np int;
begin
  select * into s from public.search_claims where claim_source = 'monday' and claim_ref = p_ref;
  if not found or s.lat is null then return jsonb_build_object('ok', false, 'reason', 'no claim or no location'); end if;
  v_cap := case when s.max_rate > 0 then s.max_rate end;
  v_avoid := public.nearsite_avoid_places(s.notes);
  v_beds_min := case when s.beds is not null then greatest(s.beds - v_tol, 0) end;
  v_baths_min := case when s.baths is not null then greatest(s.baths - v_tol, 0) end;
  v_pets := coalesce(s.pets, '') ~ '[1-9]' or (coalesce(s.pets, '') ~* '\m(dog|cat|pet)s?\M' and coalesce(s.pets, '') !~* '\mno\M');

  for v_step in select x::numeric from jsonb_array_elements_text(public.nearsite_cfg('radius_steps_mi')) x loop
    v_radius := v_step;
    select count(*) into v_count from public.nearsite_candidates(s.lat, s.lng, v_beds_min, v_baths_min, v_cap, v_step, s.move_in, 500);
    exit when v_count >= v_max;
  end loop;
  if v_count < v_max and v_widen > coalesce(v_radius, 0) then v_radius := v_widen; end if;

  -- Rows not yet in Monday are replaced; rows already added stay as they are.
  delete from public.typed_matches where claim_ref = p_ref and monday_subitem_id is null;

  with cand as (
    select cd.*, pa.zipcode, pa.pet_status
      from public.nearsite_candidates(s.lat, s.lng, v_beds_min, v_baths_min, v_cap, v_radius, s.move_in, 500) cd
      left join public.properties pa on pa.monday_item_id = cd.property_id
     where not public.nearsite_is_avoided(v_avoid, pa.city, cd.name)
  ), scored as (
    select cand.*,
      case when v_cap is null or cand.monthly_rate is null then null else round(v_cap - cand.monthly_rate, 0) end as margin,
      s.beds as want_beds,
      public.rubric_distance(cand.distance_mi) as p_dist,
      public.rubric_size(s.beds, s.baths, cand.bedrooms, cand.bathrooms) as p_size,
      -- Our own home: checked and priced goes out in minutes (100); otherwise it needs a quick check first (70).
      case when (lower(coalesce(cand.availability, '')) like '%now%' or lower(coalesce(cand.availability, '')) = 'available')
                and lower(coalesce(cand.availability, '')) not like '%unverified%' and cand.monthly_rate is not null then 100 else 70 end as p_speed,
      public.rubric_availability(cand.availability, cand.next_availability, s.move_in) as p_avail,
      -- Needs: pets only here (the notes' other needs are not stored per home). Taken 100, unknown 50, refused 0.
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
  -- clear-first:begin
  nt as (
    -- The ten best homes that clear the margin floor and are not blocked take the first ten places.
    select p.*, row_number() over (partition by (not p.is_thin and not p.is_blocked)
        order by p.score desc, p.distance_mi,
        case when p.want_beds is not null and p.bedrooms = p.want_beds then 0 else 1 end, p.p_speed desc, coalesce(p.margin, 0) desc,
        case p.availability when 'Available Now' then 0 when 'Available Soon' then 1 when 'Available (Unverified)' then 2 else 3 end,
        case p.trust when 'green' then 0 else 1 end, p.property_id) as nt_rank
      from pool p
  ), ranked as (
    -- Then everything else: blocked homes last; a thin margin is flagged and keeps its score-based place after the
    -- first ten. Ties: closer, exact bedrooms, sooner to send, more margin, availability, trust.
    select n.*, row_number() over (order by
        case when not n.is_thin and not n.is_blocked and n.nt_rank <= 10 then 0 else 1 end,
        n.is_blocked, n.score desc, n.distance_mi,
        case when n.want_beds is not null and n.bedrooms = n.want_beds then 0 else 1 end, n.p_speed desc, coalesce(n.margin, 0) desc,
        case n.availability when 'Available Now' then 0 when 'Available Soon' then 1 when 'Available (Unverified)' then 2 else 3 end,
        case n.trust when 'green' then 0 else 1 end, n.property_id) as r
      from nt n
  )
  -- clear-first:end
  insert into public.typed_matches (claim_ref, property_id, rank, score, name, distance_mi, monthly_rate, margin_usd, bedrooms, bathrooms,
                                    availability, thin, smaller, far, pets_ok, near_perfect, why)
  select p_ref, r.property_id, r.r, r.score, r.name, r.distance_mi, r.monthly_rate, r.margin, r.bedrooms, r.bathrooms, r.availability,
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
           case when v_pets and not r.pets_ok then 'Check pet policy' end)
    from ranked r where r.r <= v_max;

  select count(*), count(*) filter (where near_perfect) into v_found, v_np from public.typed_matches where claim_ref = p_ref;
  update public.search_claims set inside_np = v_np, updated_at = now() where claim_source = 'monday' and claim_ref = p_ref;
  return jsonb_build_object('ok', true, 'found', v_found, 'near_perfect', v_np, 'radius_mi', v_radius, 'cap', v_cap);
end
$function$;

-- Nearsite claims.
create or replace function public.nearsite_match_claim(p_id text)
returns jsonb
language plpgsql
set search_path to 'public', 'extensions'
as $function$
declare
  c public.nearsite_claims;
  v_target numeric := public.nearsite_cfg('markup_target')::text::numeric;      -- $1,500 take-home William wants
  v_floor numeric := public.nearsite_cfg('markup_floor')::text::numeric;        -- $800: below this a home is "thin margin"
  v_plat_default numeric := public.nearsite_cfg('platform_fee_default')::text::numeric;
  v_max int := public.nearsite_cfg('max_subitems')::text::int;                  -- 20 homes per claim
  v_min int := public.nearsite_cfg('min_matches')::text::int;                   -- fits needed for "Matched"
  v_tol numeric := coalesce(public.nearsite_cfg('size_tolerance')::text::numeric, 1);
  v_widen numeric := coalesce(public.nearsite_cfg('widen_radius_mi')::text::numeric, 100);
  v_plat numeric; v_fees numeric; v_cap numeric; v_target_rent numeric;
  v_radius numeric; v_step numeric; v_count int := 0; v_found int; v_fit int; v_thin int; v_status text;
  v_am_name text; v_am_email text; v_lat double precision; v_lng double precision; v_avoid text[];
  v_beds_min numeric; v_baths_min numeric; v_pets boolean;
begin
  select * into c from public.nearsite_claims where nearsite_claim_id = p_id;
  if not found then raise exception 'nearsite claim % not found', p_id; end if;

  select am_name, am_email into v_am_name, v_am_email from public.nearsite_am_routing where state = c.state and active;
  if v_am_email is null then
    v_am_name := public.nearsite_cfg('default_am')->>'name';
    v_am_email := public.nearsite_cfg('default_am')->>'email';
  end if;

  -- No street-level location: centre of our own homes in the same zip, then the same city.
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

  -- Money: Nearsite's fees come off the budget first; what is left minus the rent is our margin.
  v_plat := coalesce(c.platform_fee_pct, v_plat_default);
  v_fees := public.nearsite_fees_monthly(c.budget_monthly, c.referral_fee_rate, c.referral_fee_type, c.referral_fee_cap, c.referral_fee_enabled, v_plat);
  v_cap := case when c.budget_monthly > 0 then round(c.budget_monthly - coalesce(v_fees, 0), 2) end;          -- rent at which margin is $0
  v_target_rent := case when v_cap is not null then round(v_cap - v_target, 2) end;                            -- rent that leaves the full $1,500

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

  -- Widen 10 -> 25 -> 50 mi until 20 distinct homes are available; beyond that, one wider sweep (100 mi) flagged "Beyond 50 mi".
  for v_step in select x::numeric from jsonb_array_elements_text(public.nearsite_cfg('radius_steps_mi')) x loop
    v_radius := v_step;
    select count(distinct coalesce(public.nearsite_home_key(cd.name), cd.property_id)) into v_count
      from public.nearsite_candidates(c.lat, c.lng, v_beds_min, v_baths_min, v_cap, v_step, c.move_in, 500) cd
      left join public.properties pa on pa.monday_item_id = cd.property_id
     where not public.nearsite_is_avoided(v_avoid, pa.city, cd.name);
    exit when v_count >= v_max;
  end loop;
  if v_count < v_max and v_widen > v_radius then v_radius := v_widen; end if;

  -- Retire previous picks (kept for history); this run's picks are re-activated or added below.
  update public.nearsite_matches
     set rank = 99, why = case when monday_subitem_id is not null then 'No longer fits after the claim changed' else why end
   where nearsite_claim_id = p_id;

  with cand as (
    select cd.*, pa.zipcode, pa.pet_status
      from public.nearsite_candidates(c.lat, c.lng, v_beds_min, v_baths_min, v_cap, v_radius, c.move_in, 500) cd
      left join public.properties pa on pa.monday_item_id = cd.property_id
     where not public.nearsite_is_avoided(v_avoid, pa.city, cd.name)
  ), scored as (
    select cand.*,
      case when v_cap is null or cand.monthly_rate is null then null else round(v_cap - cand.monthly_rate, 0) end as margin,
      -- The rubric (docs/scoring-rubric.md): distance 35, size 25, speed 15, availability 10, needs 10, margin 5.
      c.beds as want_beds,
      public.rubric_distance(cand.distance_mi) as p_dist,
      public.rubric_size(c.beds, c.baths, cand.bedrooms, cand.bathrooms) as p_size,
      -- Our own home: checked and priced goes out in minutes (100); otherwise it needs a quick check first (70).
      case when (lower(coalesce(cand.availability, '')) like '%now%' or lower(coalesce(cand.availability, '')) = 'available')
                and lower(coalesce(cand.availability, '')) not like '%unverified%' and cand.monthly_rate is not null then 100 else 70 end as p_speed,
      public.rubric_availability(cand.availability, cand.next_availability, c.move_in) as p_avail,
      -- Needs: pets only here (the notes' other needs are not stored per home). Taken 100, unknown 50, refused 0.
      case when not v_pets then 100
           when coalesce(btrim(cand.pet_status), '') = '' then 50
           when cand.pet_status ~* '^\s*(no|not)\M' then 0 else 100 end as p_needs,
      public.rubric_margin(case when v_cap is null or cand.monthly_rate is null then null else v_cap - cand.monthly_rate end, v_target, v_floor) as p_margin,
      -- Same zip as the loss address: shown in the why text, no points.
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
  -- clear-first:begin
  nt as (
    -- The ten best homes that clear the margin floor and are not blocked take the first ten places.
    select p.*, row_number() over (partition by (not p.is_thin and not p.is_blocked)
        order by p.score desc, p.distance_mi,
        case when p.want_beds is not null and p.bedrooms = p.want_beds then 0 else 1 end, p.p_speed desc, coalesce(p.margin, 0) desc,
        case p.availability when 'Available Now' then 0 when 'Available Soon' then 1 when 'Available (Unverified)' then 2 else 3 end,
        case p.trust when 'green' then 0 else 1 end, p.property_id) as nt_rank
      from pool p
  ), ranked as (
    -- Then everything else: blocked homes last; a thin margin is flagged and keeps its score-based place after the
    -- first ten. Ties: closer, exact bedrooms, sooner to send, more margin, availability, trust.
    select n.*, row_number() over (order by
        case when not n.is_thin and not n.is_blocked and n.nt_rank <= 10 then 0 else 1 end,
        n.is_blocked, n.score desc, n.distance_mi,
        case when n.want_beds is not null and n.bedrooms = n.want_beds then 0 else 1 end, n.p_speed desc, coalesce(n.margin, 0) desc,
        case n.availability when 'Available Now' then 0 when 'Available Soon' then 1 when 'Available (Unverified)' then 2 else 3 end,
        case n.trust when 'green' then 0 else 1 end, n.property_id) as r
      from nt n
  )
  -- clear-first:end
  , picked as (
    select r.*, concat_ws(' · ',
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
  select p_id, pk.property_id, pk.r, pk.score, pk.distance_mi, pk.monthly_rate,
    case when c.budget_monthly > 0 and pk.monthly_rate > 0 then round(100 * pk.monthly_rate / c.budget_monthly, 1) end,
    pk.margin, pk.margin, pk.is_thin, pk.s_zip > 0, pk.zipcode, pk.pets_ok,
    pk.bedrooms, pk.bathrooms, pk.availability, pk.trust, pk.why_text, pk.is_far, pk.is_smaller,
    jsonb_build_object('distance', round(pk.p_dist, 1), 'size', round(pk.p_size, 1), 'speed', pk.p_speed, 'availability', pk.p_avail,
      'needs', pk.p_needs, 'margin', round(pk.p_margin, 1), 'zip', pk.s_zip,
      'thin', pk.is_thin, 'far', pk.is_far, 'smaller', pk.is_smaller, 'pets_ok', pk.pets_ok, 'blocked', pk.is_blocked,
      'radius_mi', v_radius, 'cap', v_cap, 'target_rent', v_target_rent, 'fees_monthly', v_fees, 'platform_pct', v_plat, 'version', 3)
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
                                              'cap', v_cap, 'target_rent', v_target_rent, 'fees_monthly', v_fees, 'version', 3));

  return jsonb_build_object('ok', true, 'match_status', v_status, 'matches', v_found, 'fit', v_fit, 'thin', v_thin,
                            'radius_mi', v_radius, 'cap', v_cap, 'target_rent', v_target_rent, 'fees_monthly', v_fees, 'geo_precision', c.geo_precision);
end $function$;
