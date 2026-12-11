-- Makes the "when to stop widening the search" rule of the v4 TEST COPY (public.nearsite_match_claim_v4) configurable.
-- ring_min_options = how many options a ring needs before the search stops widening (1 = only widen when a ring has nothing).
-- ring_fit_only = count only homes that fully fit. The statement patches the function text in place (each patch stops with an
-- error if its text is not found) and, in nearsite_config.match_rules, removes fit_target and sets ring_min_options = 1 and ring_fit_only = false.
-- Applied to the live database on 10 Dec 2026, recorded here afterwards. Database version 20261210173848 (nearsite_match_v4_ring_rule_options).
-- Test copy, not live behaviour: it changes the v4 copy only, which nothing live calls at this point; match_rules.enabled was false.
-- Undo: nothing was saved for the v4 copy. To go back, re-create nearsite_match_claim_v4 from 20261210a_nearsite_match_v4_candidate_louise_rules.sql
-- and restore the rules row: update public.nearsite_config set value = (value - 'ring_min_options' - 'ring_fit_only') || '{"fit_target": 5}'::jsonb where key = 'match_rules';
-- (the live match_rules row has since been replaced, see 20261211c_nearsite_match_rules_v4_live_per_fuzz_2026_12_11.sql).
-- Note: the file starts after the marker line below; everything after it is the applied statements.

-- ==== applied statements (verbatim) ====
-- v4 copy only: make the ring rule configurable. ring_min_options = how many options a ring needs before we stop widening
-- (1 = Louise's literal rule: only widen when a ring has nothing). ring_fit_only = count only homes that fully fit.
do $$
declare d text; d0 text;
begin
  select pg_get_functiondef(p.oid) into d from pg_proc p where p.proname = 'nearsite_match_claim_v4' and p.pronamespace = 'public'::regnamespace;
  d0 := d;
  d := replace(d, 'v_fit_target int := 5;', 'v_fit_target int := 1; v_fit_only boolean := false;');
  if d = d0 then raise exception 'patch 1 did not match'; end if; d0 := d;
  d := replace(d, 'v_fit_target := coalesce((v_rules->>''fit_target'')::int, v_min, 5);',
                  'v_fit_target := coalesce((v_rules->>''ring_min_options'')::int, 1); v_fit_only := coalesce((v_rules->>''ring_fit_only'')::boolean, false);');
  if d = d0 then raise exception 'patch 2 did not match'; end if; d0 := d;
  d := replace(d, 'filter (where not v_new or (', 'filter (where not v_new or not v_fit_only or (');
  if d = d0 then raise exception 'patch 3 did not match'; end if;
  execute d;
end $$;
update public.nearsite_config
   set value = (value - 'fit_target') || '{"ring_min_options": 1, "ring_fit_only": false}'::jsonb
 where key = 'match_rules';