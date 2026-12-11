-- Live check of the typed-claim matching rules (supabase/migrations/20261211_typed_match_rules.sql) against the real
-- database, leaving nothing behind. Run it through the Supabase SQL editor or the connector. It runs
-- typed_match_claim on the 10 newest hand-made claims that have a location, with the live rules and with the rules
-- off, checks the answers, then raises an error on purpose so the whole transaction rolls back. The error message
-- is the result. typed_match_claim makes no outward calls and the tables it writes have no triggers (checked in
-- pg_proc and pg_trigger before this file was written).
--
-- Before the migration is applied, run it as one batch:  begin; <the migration file>; <this file>; rollback;
-- After it is applied, run this file alone. Either way, check afterwards that nothing stayed:
--   select count(*) from public.typed_matches;                                   -- same as before
--   select md5(value::text) from public.nearsite_config where key = 'match_rules';   -- same as before
--   select md5(pg_get_functiondef('public.typed_match_claim(text)'::regprocedure));  -- same as before
--
-- Expected (the words must not move):
--   reads_rules=true; claims=10 (fewer only if fewer have a location);
--   rules_on:  every claim has options<=max_options, max_mi<=20, radius<=20, nearest_first=true, bad_links=0, no_source=0;
--   rules_off: every claim has radius<=widen_radius_mi and options<=max_subitems (today's behaviour);
--   ALL_PASS=true
do $t$
declare
  orig jsonb; refs text[]; ref text; ret jsonb; r text := ''; n int; maxd numeric; ordok boolean; bad int; badsrc int;
  mx int; fails int := 0; v_widen numeric; v_msub int; i int := 0;
begin
  select value into orig from public.nearsite_config where key = 'match_rules';
  r := r || 'reads_rules=' || (position('match_rules' in pg_get_functiondef('public.typed_match_claim(text)'::regprocedure)) > 0) || '; ';
  if position('match_rules' in pg_get_functiondef('public.typed_match_claim(text)'::regprocedure)) = 0 then fails := fails + 1; end if;
  select array_agg(claim_ref) into refs from (select claim_ref from public.search_claims
     where claim_source = 'monday' and lat is not null order by first_seen_at desc nulls last, claim_ref limit 10) q;
  r := r || 'claims=' || coalesce(cardinality(refs), 0) || E'\n';
  v_widen := coalesce(public.nearsite_cfg('widen_radius_mi')::text::numeric, 20);
  v_msub := coalesce(public.nearsite_cfg('max_subitems')::text::int, 20);

  -- rules on (the live rules, forced on for this check)
  update public.nearsite_config set value = coalesce(orig, '{}'::jsonb) || '{"enabled": true}'::jsonb where key = 'match_rules';
  mx := coalesce((public.nearsite_cfg('match_rules')->>'max_options')::int, 10);
  foreach ref in array coalesce(refs, '{}') loop
    i := i + 1;
    ret := public.typed_match_claim(ref);
    select count(*), max(distance_mi) into n, maxd from public.typed_matches where claim_ref = ref and monday_subitem_id is null;
    select coalesce(bool_and(d >= pd), true) into ordok from (select distance_mi d, lag(distance_mi) over (order by rank) pd
       from public.typed_matches where claim_ref = ref and monday_subitem_id is null) q;
    select count(*) into bad from public.typed_matches t left join public.properties p on p.monday_item_id = t.property_id
     where t.claim_ref = ref and t.monday_subitem_id is null
       and not public.nearsite_match_rule_ok(public.nearsite_cfg('match_rules'), p.property_link, p.link_status, p.furnished);
    select count(*) into badsrc from public.typed_matches t
     where t.claim_ref = ref and t.monday_subitem_id is null and t.why !~ 'Source: DB · ';
    if n > mx or coalesce(maxd, 0) > 20 or coalesce((ret->>'radius_mi')::numeric, 0) > 20 or not ordok or bad > 0 or badsrc > 0 then fails := fails + 1; end if;
    r := r || format('on  %s n=%s max_mi=%s radius=%s nearest_first=%s bad_links=%s no_source=%s', i, n, maxd, ret->>'radius_mi', ordok, bad, badsrc) || E'\n';
  end loop;

  -- rules off: today's behaviour
  update public.nearsite_config set value = coalesce(orig, '{}'::jsonb) || '{"enabled": false}'::jsonb where key = 'match_rules';
  i := 0;
  foreach ref in array coalesce(refs, '{}') loop
    i := i + 1;
    ret := public.typed_match_claim(ref);
    select count(*) into n from public.typed_matches where claim_ref = ref and monday_subitem_id is null;
    if coalesce((ret->>'radius_mi')::numeric, 0) > v_widen or n > v_msub then fails := fails + 1; end if;
    r := r || format('off %s n=%s radius=%s', i, n, ret->>'radius_mi') || E'\n';
  end loop;

  r := r || 'ALL_PASS=' || (fails = 0);
  raise exception E'TYPED MATCH RULES CHECK (rolled back on purpose)\n%', r;
end
$t$;
