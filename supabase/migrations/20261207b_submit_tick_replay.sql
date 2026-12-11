-- Adds public.submit_tick_replay(jsonb): replays an approval-gate tick that n8n saved while Supabase was unreachable.
-- It adds the key from nearsite_config inside the database and then calls submit_tick, so the key never leaves the database.
-- Safe to repeat: submit_tick already ignores a tick it has seen (trigger_uuid).
-- Applied to the live database on 7 Dec 2026, recorded here afterwards. Database version 20261207210848 (submit_tick_replay).
-- Live behaviour: a new function only the service role can run. Nothing calls it unless the orchestrator replays a saved tick.
-- Undo: drop function public.submit_tick_replay(jsonb);  (new function, no earlier definition to restore)
-- Note: the file starts after the marker line below; everything after it is the applied statement.

-- ==== applied statements (verbatim) ====
create or replace function public.submit_tick_replay(p jsonb)
returns jsonb
language sql
set search_path = public
as $$
  -- Replays an approval-gate tick that n8n saved while Supabase was unreachable.
  -- The saved copy carries no key; the key is added here from nearsite_config so it never leaves the database.
  select public.submit_tick(
    p || jsonb_build_object('secret', (select value->>'secret' from public.nearsite_config where key = 'agent_monday'))
  );
$$;
revoke all on function public.submit_tick_replay(jsonb) from public, anon, authenticated;
grant execute on function public.submit_tick_replay(jsonb) to service_role;
comment on function public.submit_tick_replay(jsonb) is 'Replay of a saved Nearsite approval-gate tick (workflow 17 buffer, replayed by 00 orchestrator). Idempotent through submit_tick on trigger_uuid.';