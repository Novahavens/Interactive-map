-- NOT APPLIED. Hands-off claims cockpit (1 Dec 2026): read-only view of the agent's work on one claim for the map.
-- Reads the agent's tables: agent_state (nearsite-agent migration 002) and, when they exist, agent_assignments and
-- agent_comms (a later agent migration). Before agent_state exists it answers "not found"; without the other two
-- the homes still show, with no searcher and an empty comms log.
-- Apply only after Will and Virginia approve the go-live and Fuzz says go. The map shows nothing from it until
-- MAP_FEATURES names "cockpit" ("all" leaves it off).
--
-- Additive only. SECURITY DEFINER and granted to anon like the other map_* functions, so it takes the server-only
-- secret first (listing_edit_key_ok). Reads only; writes nothing.
--
-- Rollback: drop function if exists public.map_agent_cockpit(text, text);

create or replace function public.map_agent_cockpit(p_secret text, p_claim_item_id text)
returns jsonb
language plpgsql
stable
security definer
set search_path to 'public'
as $$
declare v_id text; v_state jsonb; v_source text; v_searcher text; v_comms jsonb;
begin
  if not public.listing_edit_key_ok(p_secret) then return jsonb_build_object('ok', false, 'error', 'forbidden'); end if;
  if p_claim_item_id is null or p_claim_item_id !~ '^\d{1,20}$' then
    return jsonb_build_object('ok', true, 'found', false);
  end if;

  -- Before the agent's tables exist there is nothing to show: answer "not found", never an error.
  if to_regclass('public.agent_state') is null then return jsonb_build_object('ok', true, 'found', false); end if;

  -- The agent keys claims '<source>:<ref>'; the map knows the Monday item. Reuse map_claim_refs to get there.
  select s.claim_id, s.state into v_id, v_state
    from public.map_claim_refs(p_secret, p_claim_item_id) r
    join public.agent_state s on s.claim_id = r.claim_source || ':' || r.claim_ref
   order by s.updated_at desc
   limit 1;
  if v_id is null then return jsonb_build_object('ok', true, 'found', false); end if;

  -- Who works the claim and the comms log live in two more agent tables. Their migration is separate, so read
  -- them only when they exist: without them the homes still show, with no searcher and an empty log.
  if to_regclass('public.agent_assignments') is not null then
    execute 'select a.source, a.searcher from public.agent_assignments a where a.claim_id = $1'
       into v_source, v_searcher using v_id;
  end if;
  if to_regclass('public.agent_comms') is not null then
    execute $q$
      select jsonb_agg(jsonb_build_object('at', c.at, 'home_key', c.home_key, 'channel', c.channel, 'direction', c.direction,
                                          'actor', c.actor, 'summary', c.summary, 'body', c.body) order by c.at)
        from (select * from public.agent_comms where claim_id = $1 order by at desc limit 200) c
    $q$ into v_comms using v_id;
  end if;

  return jsonb_build_object(
    'ok', true,
    'found', true,
    'claim_id', v_id,
    'source', coalesce(v_source, split_part(v_id, ':', 1)),
    'searcher', v_searcher,
    'stage', v_state->>'stage',
    'approvals', coalesce(v_state->'facts'->'approvals', '{}'::jsonb),
    'homes', coalesce((
      select jsonb_agg(jsonb_build_object(
               'home_key', h.key,
               'title', coalesce(h.value->'home'->>'title', h.value->'home'->>'address', h.key),
               'source', coalesce(h.value->'home'->>'source', 'other'),
               'status', h.value->>'status',
               'listing_url', h.value->'home'->>'listing_url',
               'has_phone', (coalesce(h.value->'facts'->>'landlord_phone', h.value->'facts'->>'found_phone',
                                      h.value->'home'->>'landlord_phone', h.value->'home'->>'listing_phone') is not null),
               'lookup_done', coalesce((h.value->'facts'->>'lookup_done')::boolean, false),
               'draft', h.value->'facts'->>'draft_message',
               'site_message_sent', coalesce((h.value->'facts'->>'site_message_sent')::boolean, false))
               -- What the cockpit shows beside the home's name (rank, score, size, distance, rates, pets,
               -- availability), exactly as the agent wrote it. Passed on only when it is an object; else left out.
               || case when jsonb_typeof(h.value->'fit') = 'object' then jsonb_build_object('fit', h.value->'fit') else '{}'::jsonb end)
        from jsonb_each(coalesce(v_state->'homes', '{}'::jsonb)) h
       where h.value->>'status' not in ('suggested', 'declined')), '[]'::jsonb),
    'comms', coalesce(v_comms, '[]'::jsonb));
end $$;

revoke all on function public.map_agent_cockpit(text, text) from public;
grant execute on function public.map_agent_cockpit(text, text) to anon, authenticated, service_role;
