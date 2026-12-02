-- NOT APPLIED. "Search furnished homes" switch (2 Dec 2026): a person decides, per claim, when the agent starts.
-- While a claim's switch is off (or it has no row) the agent searches nothing and contacts no landlord for it.
-- Once a person turns it on in the map the agent works the claim up to the approval step; turning it off pauses
-- the agent on that claim. Apply only after Will and Virginia approve the go-live and Fuzz says go. The map shows
-- nothing from it until MAP_FEATURES names "cockpit" ("all" leaves it off).
--
--   claim_search_switch       one row per claim: on or off, who turned it on and when, who turned it off and when
--   claim_search_switch_ids   a Monday claim item id → the agent's claim ids (not callable by API roles)
--   map_search_switch_get     the state of up to 200 claims (no row = off)
--   map_search_switch_set     turns up to 50 claims on or off, records who and when, answers the new state
--
-- Claim key. The map knows a claim by its Monday item id (p_claim_keys: the same id map_agent_cockpit takes). Rows
-- are kept under the agent's claim id, '<source>:<ref>' as in agent_state, reached through map_claim_refs: the
-- join the cockpit makes. So the agent reads the switch by its own key, and a claim with more than one Monday item
-- has one switch. A claim the search system has not saved yet is kept as 'monday:<item id>', the id it gets once
-- it is saved. A claim with several ids reads as on when any of them is on, and a change sets them all.
--
-- Needs map_claim_refs and listing_edit_key_ok (20261126_map_agent.sql, 20261027_listing_edit.sql). When the
-- agent's comms log exists (agent_comms, the table map_agent_cockpit reads), each change also adds one "system"
-- line per claim ("<name> turned the search on"). Without that table, or if the line cannot be written, the
-- switch still works and the answer says "logged": 0.
--
-- Additive only: new objects, nothing existing altered or dropped. The table has RLS on and no policy. The two
-- map_* functions are SECURITY DEFINER and granted to anon like the other map_* functions (the app holds only the
-- publishable key), so each takes the server-only secret first (listing_edit_key_ok). The agent only reads the
-- table, over its own database connection; nothing here lets it turn a switch on.
--
-- Every statement stands on its own so it can be applied one at a time, and the whole file can be re-run.
--
-- Rollback (the map's routes then answer 502, and the agent, which treats an unreadable switch as off, stops
-- starting new work until require_search_switch is set to false in its config):
--   drop function if exists public.map_search_switch_set(text, text[], boolean, text);
--   drop function if exists public.map_search_switch_get(text, text[]);
--   drop function if exists public.claim_search_switch_ids(text, text[]);
--   drop table if exists public.claim_search_switch;

-- 1. The switch. No row means off. `turned_on_*` and `turned_off_*` keep the last time each happened, so the map
--    can say who started the search and who paused it. Written only by map_search_switch_set.
create table if not exists public.claim_search_switch (
  claim_id      text primary key
                constraint claim_search_switch_claim_id_check
                check (char_length(claim_id) between 3 and 120 and position(':' in claim_id) > 1),
  is_on         boolean not null default false,
  turned_on_by  text constraint claim_search_switch_on_by_check check (char_length(turned_on_by) <= 80),
  turned_on_at  timestamptz,
  turned_off_by text constraint claim_search_switch_off_by_check check (char_length(turned_off_by) <= 80),
  turned_off_at timestamptz,
  updated_at    timestamptz not null default now()
);

alter table public.claim_search_switch enable row level security;

revoke all on table public.claim_search_switch from anon, authenticated;

comment on table public.claim_search_switch is
  'Search furnished homes: per claim, whether a person has told the agent to start. No row = off. Written only by map_search_switch_set; the agent only reads it.';

-- 2. Monday claim item ids → the agent's claim ids, one row per pair. Not callable by API roles; the definer
--    functions below call it as owner. A wrong secret makes map_claim_refs answer nothing, and the two callers
--    have refused it before they get here.
create or replace function public.claim_search_switch_ids(p_secret text, p_claim_keys text[])
returns table(claim_key text, claim_id text)
language sql
stable
set search_path to 'public'
as $$
  with keys as (select distinct k from unnest(p_claim_keys) k where k ~ '^\d{1,20}$'),
       refs as (select k.k, r.claim_source || ':' || r.claim_ref as id
                  from keys k cross join lateral public.map_claim_refs(p_secret, k.k) r)
  select r.k, r.id from refs r
  union
  select k.k, 'monday:' || k.k from keys k where not exists (select 1 from refs r where r.k = k.k);
$$;

revoke all on function public.claim_search_switch_ids(text, text[]) from public, anon, authenticated;

-- 3. Read. Answers {"ok": true, "claims": [{"claim_key", "on", "by", "at"}]} with one entry per key asked for:
--    `by` and `at` are who turned it on and when while it is on, and who turned it off and when while it is off
--    (both null for a claim nobody has touched). At most 200 keys, each a Monday item id.
create or replace function public.map_search_switch_get(p_secret text, p_claim_keys text[])
returns jsonb
language plpgsql
stable
security definer
set search_path to 'public'
as $$
declare v_claims jsonb;
begin
  if not public.listing_edit_key_ok(p_secret) then return jsonb_build_object('ok', false, 'error', 'forbidden'); end if;
  if p_claim_keys is null or cardinality(p_claim_keys) = 0 then
    return jsonb_build_object('ok', true, 'claims', '[]'::jsonb);
  end if;
  if cardinality(p_claim_keys) > 200 then return jsonb_build_object('ok', false, 'error', 'too_many'); end if;
  if exists (select 1 from unnest(p_claim_keys) k where k is null or k !~ '^\d{1,20}$') then
    return jsonb_build_object('ok', false, 'error', 'bad_claim_key');
  end if;

  select jsonb_agg(jsonb_build_object('claim_key', k.k, 'on', coalesce(x.is_on, false), 'by', x.by, 'at', x.at) order by k.k)
    into v_claims
    from (select distinct k from unnest(p_claim_keys) k) k
    left join lateral (
      select s.is_on,
             case when s.is_on then s.turned_on_by else s.turned_off_by end as by,
             case when s.is_on then s.turned_on_at else s.turned_off_at end as at
        from public.claim_search_switch_ids(p_secret, array[k.k]) i
        join public.claim_search_switch s on s.claim_id = i.claim_id
       order by s.is_on desc, s.updated_at desc
       limit 1) x on true;

  return jsonb_build_object('ok', true, 'claims', coalesce(v_claims, '[]'::jsonb));
end $$;

revoke all on function public.map_search_switch_get(text, text[]) from public;

grant execute on function public.map_search_switch_get(text, text[]) to anon, authenticated, service_role;

-- 4. Write. Turns every claim asked for on or off (a single claim is an array of one; at most 50). A name of at
--    most 80 characters is needed to turn on. A claim already in that state is left as it is, so the first
--    person's name and time stay and no second log line is written. Answers what map_search_switch_get answers,
--    plus "changed" (how many claim ids changed) and "logged" (how many log lines were written).
create or replace function public.map_search_switch_set(p_secret text, p_claim_keys text[], p_on boolean, p_by text)
returns jsonb
language plpgsql
security definer
set search_path to 'public'
as $$
declare v_by text := nullif(btrim(regexp_replace(coalesce(p_by, ''), '\s+', ' ', 'g')), '');
        v_changed text[]; v_id text; v_logged int := 0;
begin
  if not public.listing_edit_key_ok(p_secret) then return jsonb_build_object('ok', false, 'error', 'forbidden'); end if;
  if p_on is null or p_claim_keys is null or cardinality(p_claim_keys) = 0 then
    return jsonb_build_object('ok', false, 'error', 'bad_request');
  end if;
  if cardinality(p_claim_keys) > 50 then return jsonb_build_object('ok', false, 'error', 'too_many'); end if;
  if exists (select 1 from unnest(p_claim_keys) k where k is null or k !~ '^\d{1,20}$') then
    return jsonb_build_object('ok', false, 'error', 'bad_claim_key');
  end if;
  if char_length(coalesce(v_by, '')) > 80 then return jsonb_build_object('ok', false, 'error', 'name_too_long'); end if;
  if p_on and v_by is null then return jsonb_build_object('ok', false, 'error', 'name_required'); end if;

  if p_on then
    with up as (
      insert into public.claim_search_switch as s (claim_id, is_on, turned_on_by, turned_on_at, updated_at)
      select distinct i.claim_id, true, v_by, now(), now()
        from public.claim_search_switch_ids(p_secret, p_claim_keys) i
      on conflict (claim_id) do update
         set is_on = true, turned_on_by = excluded.turned_on_by, turned_on_at = excluded.turned_on_at,
             updated_at = excluded.updated_at
       where not s.is_on
      returning s.claim_id)
    select coalesce(array_agg(u.claim_id), '{}') into v_changed from up u;
  else
    -- A claim with no row is already off: nothing to write.
    with up as (
      update public.claim_search_switch s
         set is_on = false, turned_off_by = v_by, turned_off_at = now(), updated_at = now()
       where s.is_on
         and s.claim_id in (select i.claim_id from public.claim_search_switch_ids(p_secret, p_claim_keys) i)
      returning s.claim_id)
    select coalesce(array_agg(u.claim_id), '{}') into v_changed from up u;
  end if;

  -- One line per changed claim in the claim's comms log, when that table is there. The switch never fails
  -- because of the log: a missing table or a line it will not take is skipped and counted out of "logged".
  if cardinality(v_changed) > 0 and to_regclass('public.agent_comms') is not null then
    foreach v_id in array v_changed loop
      begin
        execute 'insert into public.agent_comms (claim_id, channel, direction, actor, summary) values ($1, $2, $3, $4, $5)'
          using v_id, 'system', 'none', coalesce(v_by, 'map'),
                coalesce(v_by, 'Someone') || ' turned the search ' || case when p_on then 'on' else 'off' end;
        v_logged := v_logged + 1;
      exception when others then
        raise log 'map_search_switch_set: comms line not written for %: %', v_id, sqlerrm;
      end;
    end loop;
  end if;

  return public.map_search_switch_get(p_secret, p_claim_keys)
         || jsonb_build_object('changed', cardinality(v_changed), 'logged', v_logged);
end $$;

revoke all on function public.map_search_switch_set(text, text[], boolean, text) from public;

grant execute on function public.map_search_switch_set(text, text[], boolean, text) to anon, authenticated, service_role;
