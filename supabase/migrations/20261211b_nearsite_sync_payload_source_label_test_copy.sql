-- Saves the live option-sync function public.nearsite_sync_payload into public.nearsite_fn_backup, then builds a TEST COPY of it,
-- public.nearsite_sync_payload_v4test(text), in which the option link text says where the home came from ("DB · Furnished Finder")
-- instead of "Open property" (only while nearsite_config.match_rules.enabled is true; otherwise the old text). The copy is closed
-- to public, anon and authenticated. The statement stops with an error unless the old link text appears exactly once.
-- Applied to the live database on 11 Dec 2026, recorded here afterwards. Database version 20261211130210 (nearsite_sync_payload_source_label_test_copy).
-- Test copy, not live behaviour: the live nearsite_sync_payload is not changed here (the next change, 20261211c, puts the copy live).
-- Undo: restore from nearsite_fn_backup, row saved with reason 'before source label on the option link text (DB · Furnished Finder instead of Open property), 2026-12-11'.
-- To remove the test copy: drop function public.nearsite_sync_payload_v4test(text);  (after 20261211c the live function is the
-- tested copy; the saved row above holds the earlier definition).
-- Note: the file starts after the marker line below; everything after it is the applied statements.

-- ==== applied statements (verbatim) ====
-- Test copy only. The live nearsite_sync_payload is not changed here.
insert into public.nearsite_fn_backup (fn_name, def, reason, saved_at)
select 'nearsite_sync_payload', pg_get_functiondef(p.oid), 'before source label on the option link text (DB · Furnished Finder instead of Open property), 2026-12-11', now()
  from pg_proc p where p.proname = 'nearsite_sync_payload' and p.pronamespace = 'public'::regnamespace;

do $do$
declare d text; n int;
begin
  select pg_get_functiondef(p.oid) into d from pg_proc p where p.proname = 'nearsite_sync_payload' and p.pronamespace = 'public'::regnamespace;
  n := (length(d) - length(replace(d, $a$'text', 'Open property'$a$, ''))) / length($a$'text', 'Open property'$a$);
  if n <> 1 then raise exception 'expected exactly one Open property link text, found %', n; end if;
  d := replace(d, $a$'text', 'Open property'$a$,
                  $b$'text', case when coalesce(public.nearsite_cfg('match_rules')->>'enabled', 'false') = 'true' then 'DB · ' || public.nearsite_source_label(p.property_link) else 'Open property' end$b$);
  d := replace(d, 'FUNCTION public.nearsite_sync_payload(', 'FUNCTION public.nearsite_sync_payload_v4test(');
  if position('nearsite_sync_payload_v4test(' in d) = 0 then raise exception 'rename for test copy failed'; end if;
  execute d;
end $do$;
revoke all on function public.nearsite_sync_payload_v4test(text) from public, anon, authenticated;