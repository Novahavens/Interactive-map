-- Road miles for Distance to Loss (road-distance edge function).
-- Additive only: two new tables and two sync_config switches that start OFF. Nothing existing changes.

-- Saved provider results by pin pair, so the same claim and home is never looked up twice.
-- Google results are deleted after 30 days by the function itself (Google's storage terms).
create table if not exists public.road_distance_cache (
  origin_key  text not null,              -- loss pin, 5 decimals "lat,lng"
  dest_key    text not null,              -- home pin, 5 decimals "lat,lng"
  provider    text not null check (provider in ('google', 'ors')),
  meters      double precision not null check (meters >= 0),
  computed_at timestamptz not null default now(),
  primary key (origin_key, dest_key, provider)
);
alter table public.road_distance_cache enable row level security; -- service role only, no policies

-- Dry-run list: every option that already carries a Distance to Loss, old vs new. Nothing reaches Monday
-- until a row is approved and ROAD_BACKFILL_WRITE is 'on'.
create table if not exists public.road_distance_backfill (
  subitem_id     text primary key,
  claim_id       text,
  property_id    text,
  subitem_name   text,
  creator        text,
  created_at     timestamptz,
  old_miles      numeric,
  new_miles      numeric,
  straight_miles numeric,
  source         text check (source in ('road', 'straight_line')),
  provider       text,
  new_name       text,
  note           text,
  checked_at     timestamptz not null default now(),
  approved       boolean not null default false,
  written_at     timestamptz,
  write_error    text
);
alter table public.road_distance_backfill enable row level security; -- service role only, no policies

-- Read-only view for review: biggest changes first.
create or replace view public.road_distance_backfill_review with (security_invoker = on) as
select subitem_id, claim_id, property_id, subitem_name, creator, created_at,
       old_miles, new_miles, round(new_miles - old_miles, 2) as change_miles,
       source, provider, note, approved, written_at
from public.road_distance_backfill
order by abs(coalesce(new_miles - old_miles, 0)) desc;
revoke all on public.road_distance_backfill_review from anon, authenticated;

insert into public.sync_config (key, value) values
  ('ROAD_DISTANCE_PROVIDER', 'off'),   -- 'google' or 'ors' once its key is set; anything else = straight line
  ('ROAD_BACKFILL_WRITE', 'off')       -- 'on' only after the dry-run list is approved
on conflict (key) do nothing;
