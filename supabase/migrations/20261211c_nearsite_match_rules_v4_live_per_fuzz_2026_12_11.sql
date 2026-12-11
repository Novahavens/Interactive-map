-- Louise's matching rules go LIVE for new and changed Nearsite claims (owner's word, 11 Dec 2026).
-- Puts the tested copies in place of the live functions: nearsite_sync_payload (option link text says the source, "DB · Furnished Finder")
-- and nearsite_match_claim (max 10 options; 5 within 5 miles, else 10 miles; 15 and 20 miles only when nothing is closer; nearer first;
-- the source is in the note), then sets nearsite_config.match_rules.enabled = true.
-- Nothing is renamed or dropped. Options already on the boards are not touched.
-- Applied to the live database on 11 Dec 2026, recorded here afterwards. Database version 20261211130232 (nearsite_match_rules_v4_live_per_fuzz_2026_12_11).
-- Live behaviour: yes, for claims that are new or change after this point.
-- Undo, first and enough: update public.nearsite_config set value = value || '{"enabled": false}'::jsonb where key = 'match_rules';
-- (switch is nearsite_config.match_rules.enabled = false; the old behaviour comes back exactly, per the statement's own note).
-- Full undo of the two functions: restore from nearsite_fn_backup, the rows saved with reason
-- 'before v4: 5/10/15/20 mile tiers, max 10, closest first, listing-site/bad-link/not-furnished exclusions (Louise, 2026-12-09 meeting)' (nearsite_match_claim)
-- and 'before source label on the option link text (DB · Furnished Finder instead of Open property), 2026-12-11' (nearsite_sync_payload).
-- Note: the file starts after the marker line below; everything after it is the applied statements.

-- ==== applied statements (verbatim) ====
-- Fuzz, 2026-12-11: "Check this and implement it." Louise's matching rules go live for new and changed Nearsite claims.
-- Nothing is renamed or dropped. Options already on the boards are not touched. Old definitions are in nearsite_fn_backup.
-- Roll back: set nearsite_config.match_rules.enabled to false (old behaviour exactly, checked on 30 of 30 claims).
do $do$
declare d text;
begin
  -- 1. Option link text states the source (DB · Furnished Finder) instead of "Open property".
  select pg_get_functiondef(p.oid) into d from pg_proc p where p.proname = 'nearsite_sync_payload_v4test' and p.pronamespace = 'public'::regnamespace;
  if d is null or position('FUNCTION public.nearsite_sync_payload_v4test(' in d) = 0 then raise exception 'tested sync payload copy not found'; end if;
  d := replace(d, 'FUNCTION public.nearsite_sync_payload_v4test(', 'FUNCTION public.nearsite_sync_payload(');
  execute d;

  -- 2. Matching: max 10, 5 within 5 miles, else 10 miles, 15 and 20 only when nothing closer, nearer first, source in the note.
  select pg_get_functiondef(p.oid) into d from pg_proc p where p.proname = 'nearsite_match_claim_v4' and p.pronamespace = 'public'::regnamespace;
  if d is null or position('FUNCTION public.nearsite_match_claim_v4(' in d) = 0 then raise exception 'tested matching copy not found'; end if;
  d := replace(d, 'FUNCTION public.nearsite_match_claim_v4(', 'FUNCTION public.nearsite_match_claim(');
  execute d;
end $do$;

update public.nearsite_config set value = value || '{"enabled": true}'::jsonb, updated_at = now() where key = 'match_rules';