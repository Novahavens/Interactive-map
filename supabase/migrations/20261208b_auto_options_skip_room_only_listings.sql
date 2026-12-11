-- Automatic option picking now skips single-room listings (room rentals, shared houses, roommate posts).
-- It edits public.auto_options_choose(jsonb) in place: such a listing is treated like a "complex" and left out.
-- A person can still add a room by hand. If the text it looks for is not found, the statement stops and changes nothing.
-- Applied to the live database on 8 Dec 2026, recorded here afterwards. Database version 20261208191426 (auto_options_skip_room_only_listings).
-- Live behaviour for the function itself; auto_options.enabled was off at the time, so it only matters once that is switched on.
-- Undo: no copy of the earlier definition was saved in public.nearsite_fn_backup (it holds no row for auto_options_choose).
-- To undo only this step, re-create public.auto_options_choose from 20261208a_auto_options_pick_reachable_near_ff_first.sql,
-- which is the definition this statement started from.
-- Note: the file starts after the marker line below; everything after it is the applied statement.

-- ==== applied statements (verbatim) ====
do $$
declare d text; n text;
begin
  d := pg_get_functiondef('public.auto_options_choose(jsonb)'::regprocedure);
  n := replace(d,
    $a$case when coalesce(hs.home->>'url', '') ~* 'zillow\.com/(apartments|b)/' then 'complex'$a$,
    $b$case when coalesce(hs.home->>'url', '') ~* 'zillow\.com/(apartments|b)/' then 'complex'
                -- a single room is not a home for a family: skip it (a person can still add it by hand)
                when coalesce(hs.home->>'title', '') || ' ' || coalesce(hs.home->>'listing_title', '') ~* '(room rental|room for rent|rooms? available|private room|shared (room|house|home|bath)|bedroom in (a|my|our)|single room|\mroommates?\M)' then 'complex'$b$);
  if n = d then raise exception 'pattern not found, nothing changed'; end if;
  execute n;
end $$;