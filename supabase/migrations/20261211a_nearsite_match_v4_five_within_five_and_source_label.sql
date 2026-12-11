-- Matching rules from the 9 Dec meeting, as set by Fuzz on 11 Dec 2026, built into the v4 TEST COPY (nearsite_match_claim_v4):
--   * at most 10 options; aim for 5 within 5 miles; if fewer, widen to 10 miles; 15 and 20 miles only when nothing is closer;
--   * nearer homes are picked first;
--   * every option's "why" text ends with "Source: DB · <site>".
-- Adds public.nearsite_source_label(link) (gives "Furnished Finder", "Zillow", and so on; service role only), patches the v4 copy
-- in place (each patch stops with an error if its text is not found), and sets in nearsite_config.match_rules:
-- ring_min_options = [5, 1, 1, 1], max_options = 10, radius_steps_mi = [5, 10, 15, 20], only while match_rules.enabled is false.
-- Applied to the live database on 11 Dec 2026, recorded here afterwards. Database version 20261211130108 (nearsite_match_v4_five_within_five_and_source_label).
-- Test copy, not live behaviour: live matching is not changed by this migration. (nearsite_source_label is a new helper.)
-- Undo: nothing was saved for the v4 copy. To go back, re-create nearsite_match_claim_v4 from 20261210a_nearsite_match_v4_candidate_louise_rules.sql
-- and re-apply the patches in 20261210c_nearsite_match_v4_ring_rule_options.sql; to remove the helper:
-- drop function public.nearsite_source_label(text);  (only after nothing calls it: the live matcher and the sync function use it from 11 Dec).
-- Note: the file starts after the marker line below; everything after it is the applied statements.

-- ==== applied statements (verbatim) ====
-- Test copy only (nearsite_match_claim_v4). Live matching is not changed by this migration.
-- Fuzz 2026-12-11, from Louise's 9 Dec meeting: max 10; 5 within 5 miles; if fewer, widen to 10 miles; 15 and 20 only when
-- there is nothing closer; nearer homes are picked first; every option states its source.
create or replace function public.nearsite_source_label(p_link text)
 returns text language sql immutable set search_path to 'public'
as $f$
  select case
    when coalesce(btrim(p_link), '') = '' then 'no listing link'
    when p_link ~* 'furnishedfinder' then 'Furnished Finder'
    when p_link ~* 'zillow\.' then 'Zillow'
    when p_link ~* 'airbnb\.' then 'Airbnb'
    when p_link ~* 'vrbo\.' then 'VRBO'
    when p_link ~* 'trulia\.' then 'Trulia'
    when p_link ~* 'apartments\.com' then 'Apartments.com'
    when p_link ~* 'hotpads\.' then 'HotPads'
    when p_link ~* 'realtor\.com' then 'Realtor.com'
    else coalesce(nullif(split_part(regexp_replace(lower(btrim(p_link)), '^https?://(www\.)?', ''), '/', 1), ''), 'other site')
  end
$f$;
revoke all on function public.nearsite_source_label(text) from public, anon, authenticated;
grant execute on function public.nearsite_source_label(text) to service_role;

do $do$
declare d text; d0 text;
begin
  select pg_get_functiondef(p.oid) into d from pg_proc p where p.proname = 'nearsite_match_claim_v4' and p.pronamespace = 'public'::regnamespace;
  if d is null then raise exception 'test copy not found'; end if;

  d0 := d;
  d := replace(d, $a$v_fit_target int := 1; v_fit_only boolean := false;$a$,
                  $b$v_fit_target int := 1; v_fit_only boolean := false; v_ring_min jsonb; v_need int := 1;$b$);
  if d = d0 then raise exception 'patch 1 did not match'; end if;

  d0 := d;
  d := replace(d, $a$v_fit_target := coalesce((v_rules->>'ring_min_options')::int, 1);$a$,
                  $b$v_fit_target := case when jsonb_typeof(v_rules->'ring_min_options') = 'number' then (v_rules->>'ring_min_options')::int else 1 end; v_ring_min := case when jsonb_typeof(v_rules->'ring_min_options') = 'array' then v_rules->'ring_min_options' end;$b$);
  if d = d0 then raise exception 'patch 2 did not match'; end if;

  d0 := d;
  d := replace(d, $a$for v_step in select x::numeric from jsonb_array_elements_text(v_steps) x loop$a$,
                  $b$for v_step, v_need in select x.val::numeric, coalesce((v_ring_min->>(x.ord::int - 1))::int, v_fit_target) from jsonb_array_elements_text(v_steps) with ordinality x(val, ord) order by x.ord loop$b$);
  if d = d0 then raise exception 'patch 3 did not match'; end if;

  d0 := d;
  d := replace(d, $a$exit when v_count >= case when v_new then v_fit_target else v_max end;$a$,
                  $b$exit when v_count >= case when v_new then v_need else v_max end;$b$);
  if d = d0 then raise exception 'patch 4 did not match'; end if;

  d0 := d;
  d := replace(d, $a$select cd.*, pa.zipcode, pa.pet_status$a$, $b$select cd.*, pa.zipcode, pa.pet_status, pa.property_link as listing_link$b$);
  if d = d0 then raise exception 'patch 5 did not match'; end if;

  d0 := d;
  d := replace(d, $a$case when not n.is_thin and not n.is_blocked and n.nt_rank <= 10 then 0 else 1 end,$a$,
                  $b$case when v_new then (select count(*) from jsonb_array_elements_text(v_steps) s where s::numeric < n.distance_mi) else 0 end, case when not n.is_thin and not n.is_blocked and n.nt_rank <= 10 then 0 else 1 end,$b$);
  if d = d0 then raise exception 'patch 6 did not match'; end if;

  d0 := d;
  d := replace(d, $a$case when v_pets and not r.pets_ok then 'Check pet policy' end) as why_text$a$,
                  $b$case when v_pets and not r.pets_ok then 'Check pet policy' end, case when v_new then 'Source: DB · ' || public.nearsite_source_label(r.listing_link) end) as why_text$b$);
  if d = d0 then raise exception 'patch 7 did not match'; end if;

  execute d;
end $do$;

update public.nearsite_config
   set value = value || '{"ring_min_options": [5, 1, 1, 1], "max_options": 10, "radius_steps_mi": [5, 10, 15, 20]}'::jsonb, updated_at = now()
 where key = 'match_rules' and coalesce(value->>'enabled', 'false') = 'false';