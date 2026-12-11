-- Locks down who can run the two v4 test objects: nearsite_match_claim_v4(text) and nearsite_match_rule_ok(jsonb, text, text, text).
-- Access is taken from public, anon and authenticated and given to the service role only (the same as the live matching function).
-- Applied to the live database on 10 Dec 2026, recorded here afterwards. Database version 20261210174031 (nearsite_match_v4_test_copy_lock_down_access).
-- Test copy, not live behaviour: it only tightens access to the test functions.
-- Undo: not needed (it only removes access). To reopen, grant execute on those functions to the roles you want.
-- Note: the file starts after the marker line below; everything after it is the applied statements.

-- ==== applied statements (verbatim) ====
-- Test copies only (not used by anything live): same access as the live matching function, postgres and service_role.
revoke all on function public.nearsite_match_claim_v4(text) from public, anon, authenticated;
grant execute on function public.nearsite_match_claim_v4(text) to service_role;
revoke all on function public.nearsite_match_rule_ok(jsonb, text, text, text) from public, anon, authenticated;
grant execute on function public.nearsite_match_rule_ok(jsonb, text, text, text) to service_role;