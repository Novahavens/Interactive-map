-- NOT APPLIED. Written for review; apply only after the owner's go-ahead (it is the first step of go-live).
-- Who works each claim, and each claim's comms log. The map's cockpit reads both through map_agent_cockpit
-- (supabase/migrations/20261201_map_agent_cockpit.sql); until this file is applied the cockpit shows the
-- homes with no searcher and an empty log.
--
--   agent_assignments   one row per claim: where it came from and who works it
--   agent_comms         append-only log, one row per event (a text, a call, a site message, a lookup,
--                       an approval, a submit, a home that needs a person)
--
-- Writers: the agent's harness, over its own database connection (lib/nearsite_core/comms.py holds the
-- statements). The map's search switch also adds one "system" line per change (map_search_switch_set); it
-- gives no key and no time, so both have defaults here.
--
-- Access, as in 002: row level security on with no policy, and no table rights for anon or authenticated.
-- The map reads through its own function; nothing here is reachable with the publishable key.
--
-- Additive only: new objects, nothing existing altered or dropped. Needs nothing from 001 or 002, and the
-- whole file can be run again.
--
-- Rollback (the cockpit then shows no searcher and an empty log again; the agent keeps working and keeps
-- the lines it could not write until the tables are back):
--   drop table if exists public.agent_comms;
--   drop function if exists public.agent_comms_no_change();
--   drop table if exists public.agent_assignments;

-- 1. Who works a claim. Written when the agent first works a claim and whenever the searcher changes.
create table if not exists public.agent_assignments (
  claim_id text primary key,          -- '<claim_source>:<claim_ref>', same key as agent_state.claim_id
  source text not null,               -- where the claim came from, as the cockpit shows it ('nearsite', 'monday', ...)
  searcher text,                      -- who works the claim; null until assigned
  assigned_at timestamptz,            -- when the current searcher was set; null while there is none
  updated_at timestamptz default now()
);

-- 2. The comms log. One row per event, never changed afterwards.
create table if not exists public.agent_comms (
  id bigint generated always as identity primary key,
  -- Idempotency key: the harness derives it from the event, so a replay never writes a second row
  -- (insert ... on conflict (key) do nothing). A writer that gives none gets a fresh one.
  key text unique not null default ('auto:' || gen_random_uuid()::text),
  at timestamptz not null default now(),
  claim_id text not null,             -- '<claim_source>:<claim_ref>', same key as agent_state.claim_id
  home_key text,                      -- null for claim-level rows
  channel text not null
    constraint agent_comms_channel_check
    check (channel in ('quo_text', 'sona_call', 'site_message', 'lookup', 'note', 'approval', 'submit', 'system')),
  direction text not null
    constraint agent_comms_direction_check check (direction in ('in', 'out', 'none')),
  actor text not null,                -- 'agent', or a person's name
  summary text not null,              -- one line, plain words
  body text                           -- the message text; null when there is none
    constraint agent_comms_body_check check (char_length(body) <= 4000)
);

-- Newest rows for one claim: the cockpit reads "where claim_id = ... order by at desc limit 200".
create index if not exists agent_comms_claim_at_idx on public.agent_comms (claim_id, at desc);

-- Append-only, the same way agent_events is: the log is the record of what was said and done.
create or replace function public.agent_comms_no_change() returns trigger language plpgsql
set search_path to ''
as $$
begin
  raise exception 'agent_comms is append-only';
end $$;
drop trigger if exists agent_comms_append_only on public.agent_comms;
create trigger agent_comms_append_only before update or delete on public.agent_comms
  for each row execute function public.agent_comms_no_change();
drop trigger if exists agent_comms_no_truncate on public.agent_comms;
create trigger agent_comms_no_truncate before truncate on public.agent_comms
  for each statement execute function public.agent_comms_no_change();

alter table public.agent_assignments enable row level security;
alter table public.agent_comms enable row level security;

-- Supabase gives its API roles rights on new tables by default. Take them away where those roles exist
-- (a plain Postgres without them is left alone, so this file loads there too).
do $$
declare r text;
begin
  foreach r in array array['anon', 'authenticated'] loop
    if exists (select 1 from pg_roles where rolname = r) then
      execute format('revoke all on table public.agent_assignments, public.agent_comms from %I', r);
    end if;
  end loop;
end $$;

comment on table public.agent_assignments is
  'Who works each claim: one row per claim, written by the agent. Read by the map only through map_agent_cockpit.';
comment on table public.agent_comms is
  'The claim comms log: append-only, one row per event, idempotent on key. Read by the map only through map_agent_cockpit.';
