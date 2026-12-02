-- Live check of the search switch (supabase/migrations/20261202_claim_search_switch.sql) against the real
-- database, leaving nothing behind. Run it through the Supabase SQL editor or the connector. It reads the server
-- secret from sync_config inside the block (never printed), exercises the table and the functions on a made-up
-- claim id and on one real Nearsite claim, then raises an error on purpose so the whole transaction rolls back.
-- The error message is the result.
--
-- Before the migration is applied, run it as one statement batch:  begin; <the migration file>; <this file>; rollback;
-- After it is applied, run this file alone. Either way, check afterwards that nothing stayed:
--   select count(*) from public.claim_search_switch;          -- same as before (0 before go-live)
-- and, when it was run before applying:
--   select count(*) from pg_proc where pronamespace = 'public'::regnamespace
--      and proname in ('map_search_switch_get', 'map_search_switch_set', 'claim_search_switch_ids');   -- 0
--
-- The same file runs on an in-memory Postgres in nearsite-agent/tests/db/search_switch.test.mjs (stubbed claims),
-- so the words below are checked on every pull request.
--
-- Expected (the words must not move):
--   key_present=true; get_wrong=forbidden; set_wrong=forbidden; get_empty has on=false, by null, at null;
--   on_no_name=name_required; long_name=name_too_long; too_many=too_many; get_too_many=too_many;
--   bad_key=bad_claim_key; rows_after_refusals=0; on=true by=Test Person has_at=true changed=1 rows=1 key=monday:999999999999;
--   on_again by=Test Person changed=0; off=false by=Closer has_at=true changed=1; off_again changed=0 rows=1;
--   never_on_off changed=0 rows=1; ns either "skipped" (no Nearsite claim with a Monday item) or key=true
--   same_switch=true (skipped when the claim has no earlier Monday item); anon_read=denied; anon_ids=denied; anon_get_no_secret=forbidden;
--   anon_set_no_secret=forbidden; anon_get_with_secret=true
--   "logged" is 0 until the agent's comms log (agent_comms) exists, then it matches "changed".
do $$
declare
  k text := (select value from public.sync_config where key = 'MAP_EDIT_KEY');
  r text := ''; j jsonb; n int; n0 int;
  pid text := '999999999999'; other text := '999999999998';
  ns_item text; ns_old text; ns_id text;
begin
  r := r || 'key_present=' || (k is not null) || '; ';
  select count(*) into n0 from public.claim_search_switch;

  j := public.map_search_switch_get('wrong', array[pid]);
  r := r || 'get_wrong=' || coalesce(j->>'error', 'ALLOWED') || '; ';
  j := public.map_search_switch_set('wrong', array[pid], true, 'Test');
  r := r || 'set_wrong=' || coalesce(j->>'error', 'ALLOWED') || '; ';
  j := public.map_search_switch_get(k, array[pid, pid]);
  r := r || 'get_empty=' || (j->'claims')::text || '; ';

  j := public.map_search_switch_set(k, array[pid], true, '   ');
  r := r || 'on_no_name=' || coalesce(j->>'error', 'ALLOWED') || '; ';
  j := public.map_search_switch_set(k, array[pid], true, repeat('x', 81));
  r := r || 'long_name=' || coalesce(j->>'error', 'ALLOWED') || '; ';
  j := public.map_search_switch_set(k, (select array_agg((999999990000 + g)::text) from generate_series(1, 51) g), true, 'Test');
  r := r || 'too_many=' || coalesce(j->>'error', 'ALLOWED') || '; ';
  j := public.map_search_switch_get(k, (select array_agg((999999990000 + g)::text) from generate_series(1, 201) g));
  r := r || 'get_too_many=' || coalesce(j->>'error', 'ALLOWED') || '; ';
  j := public.map_search_switch_set(k, array[pid, 'monday:1'], true, 'Test');
  r := r || 'bad_key=' || coalesce(j->>'error', 'ALLOWED') || '; ';
  select count(*) - n0 into n from public.claim_search_switch;
  r := r || 'rows_after_refusals=' || n || '; ';

  j := public.map_search_switch_set(k, array[pid], true, '  Test   Person ');
  select count(*) - n0 into n from public.claim_search_switch;
  r := r || 'on=' || (j->'claims'->0->>'on') || ' by=' || (j->'claims'->0->>'by') || ' has_at=' || ((j->'claims'->0->>'at') is not null)
        || ' changed=' || (j->>'changed') || ' logged=' || (j->>'logged') || ' rows=' || n
        || ' key=' || coalesce((select claim_id from public.claim_search_switch where claim_id = 'monday:' || pid and is_on), '-') || '; ';
  j := public.map_search_switch_set(k, array[pid], true, 'Second');
  r := r || 'on_again by=' || (j->'claims'->0->>'by') || ' changed=' || (j->>'changed') || '; ';
  j := public.map_search_switch_set(k, array[pid], false, 'Closer');
  r := r || 'off=' || (j->'claims'->0->>'on') || ' by=' || (j->'claims'->0->>'by') || ' has_at=' || ((j->'claims'->0->>'at') is not null)
        || ' changed=' || (j->>'changed') || '; ';
  j := public.map_search_switch_set(k, array[pid], false, null);
  select count(*) - n0 into n from public.claim_search_switch;
  r := r || 'off_again changed=' || (j->>'changed') || ' rows=' || n || '; ';
  j := public.map_search_switch_set(k, array[other], false, 'Closer');
  select count(*) - n0 into n from public.claim_search_switch;
  r := r || 'never_on_off changed=' || (j->>'changed') || ' rows=' || n || '; ';

  -- One real Nearsite claim: its row is kept under the agent's id, and its earlier Monday item shows the same switch.
  select c.monday_item_id, c.old_monday_item_id, c.nearsite_claim_id into ns_item, ns_old, ns_id
    from public.nearsite_claims c
   where c.monday_item_id ~ '^\d{1,20}$'
   order by (c.old_monday_item_id is not null) desc, c.monday_item_id
   limit 1;
  if ns_item is null then
    r := r || 'ns=skipped; ';
  else
    j := public.map_search_switch_set(k, array[ns_item], true, 'Test');
    r := r || 'ns key=' || exists (select 1 from public.claim_search_switch where claim_id = 'nearsite:' || ns_id and is_on);
    if ns_old ~ '^\d{1,20}$' then
      j := public.map_search_switch_get(k, array[ns_old]);
      r := r || ' same_switch=' || (j->'claims'->0->>'on');
    else
      r := r || ' same_switch=skipped';
    end if;
    r := r || '; ';
  end if;

  set local role anon;
  begin
    select count(*) into n from public.claim_search_switch;
    r := r || 'anon_read=ALLOWED; ';
  exception when others then r := r || 'anon_read=denied; ';
  end;
  begin
    perform public.claim_search_switch_ids(k, array[pid]);
    r := r || 'anon_ids=ALLOWED; ';
  exception when others then r := r || 'anon_ids=denied; ';
  end;
  j := public.map_search_switch_get(null, array[pid]);
  r := r || 'anon_get_no_secret=' || coalesce(j->>'error', 'ALLOWED') || '; ';
  j := public.map_search_switch_set(null, array[pid], true, 'Anon');
  r := r || 'anon_set_no_secret=' || coalesce(j->>'error', 'ALLOWED') || '; ';
  j := public.map_search_switch_get(k, array[pid]);
  r := r || 'anon_get_with_secret=' || coalesce(j->>'ok', 'false') || '; ';
  reset role;

  raise exception 'ROLLBACK-TEST %', r;
end $$;
