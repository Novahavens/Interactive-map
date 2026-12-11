-- Replaces the dry-run function public.nearsite_match_dryrun so it can also run the LIVE matcher for comparison.
-- New third argument p_live: true runs the live nearsite_match_claim, false (the default) runs the v4 test copy.
-- Either way the run is rolled back inside the function, so nothing is saved (the live match writes are undone too).
-- Applied to the live database on 10 Dec 2026, recorded here afterwards. Database version 20261210173752 (nearsite_match_dryrun_compare_live).
-- Test tool, not live behaviour: only the service role may run it (access is locked down by the next change, 20261210d).
-- Undo: drop function public.nearsite_match_dryrun(text, jsonb, boolean);  This function is a new test tool: the statements drop the
-- two-argument version from 20261210a; to bring it back, re-run its create statement from that file.
-- Note: the file starts after the marker line below; everything after it is the applied statements.

-- ==== applied statements (verbatim) ====
drop function if exists public.nearsite_match_dryrun(text, jsonb);
-- Dry run for one claim: p_live=true runs the live function, false runs the v4 copy. Everything is rolled back; nothing is saved.
create or replace function public.nearsite_match_dryrun(p_id text, p_rules jsonb, p_live boolean default false)
 returns jsonb language plpgsql set search_path to 'public', 'extensions'
as $d$
declare v jsonb;
begin
  begin
    update public.nearsite_config set value = p_rules where key = 'match_rules';
    if p_live then perform public.nearsite_match_claim(p_id); else perform public.nearsite_match_claim_v4(p_id); end if;
    select jsonb_build_object('n', count(*), 'fit', count(*) filter (where not m.smaller and not m.thin),
             'min_mi', min(m.distance_mi), 'max_mi', max(m.distance_mi),
             'radius', (select radius_used_mi from public.nearsite_claims where nearsite_claim_id = p_id),
             'status', (select match_status from public.nearsite_claims where nearsite_claim_id = p_id),
             'ordered', coalesce(bool_and(m.rank = m.rn), true),
             'ids', coalesce(jsonb_agg(m.property_id order by m.rank), '[]'::jsonb))
      into v
      from (select nm.*, row_number() over (order by nm.distance_mi, nm.rank) as rn
              from public.nearsite_matches nm where nm.nearsite_claim_id = p_id and nm.rank < 99) m;
    raise exception 'dry run rollback' using errcode = 'P0D01';
  exception when sqlstate 'P0D01' then
    null;
  end;
  return v;
end $d$;
revoke all on function public.nearsite_match_dryrun(text, jsonb, boolean) from public, anon, authenticated;