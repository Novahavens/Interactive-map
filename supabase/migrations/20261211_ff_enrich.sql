-- Furnished Finder details agent (weekly): fills BLANK bedrooms, bathrooms and monthly rent on homes whose
-- link is a Furnished Finder property page. Read the page, check the numbers, write only into empty cells.
--
-- STATUS: NOT APPLIED (written 11 Dec 2026). Additive only: one config row, one log table, three functions.
--
--   nearsite_config 'ff_enrich'   the switches: enabled / live / per_run / max_attempts / fields
--   public.ff_enrich_log          one row per home per attempt: what the page said, what was blank, what happened
--   public.ff_enrich_due(int)     the next homes to read. Empty when enabled is false.
--   public.ff_enrich_record(jsonb) checks one page result, logs it, returns the monday values to write
--                                 (only for cells still blank right now, and only when live is true)
--   public.ff_enrich_confirm(...) the workflow reports whether the monday write worked
--   public.ff_enrich_daily_report(day) William's daily counts: looked at, would fill, filled, skipped, unreadable
--   Stop sign: three pages in a row unreadable or failed writes stops the run (ff_enrich_due returns no homes).
--              To resume, set nearsite_config ff_enrich.resume_after to the time a person checked.
--
-- Switches: off (enabled=false) -> dry run (enabled=true, live=false: reads and logs "would write", writes nothing)
--           -> live (enabled=true, live=true).
-- The workflow never writes Availability and never touches a home that is not a Furnished Finder property page.
-- Every function is service_role only (n8n uses the service key). The table has RLS on and no policies.
--
-- UNDO (nothing else depends on these):
--   drop function if exists public.ff_enrich_confirm(bigint, boolean, text);
--   drop function if exists public.ff_enrich_daily_report(date);
--   drop function if exists public.ff_enrich_record(jsonb);
--   drop function if exists public.ff_enrich_due(integer);
--   drop table if exists public.ff_enrich_log;
--   delete from public.nearsite_config where key = 'ff_enrich';
-- Values already written to monday stay (they were blank before; ff_enrich_log.wrote lists each one, so a
-- person can clear them by hand if needed). Fastest stop: update nearsite_config set value = jsonb_set(value,
-- '{enabled}', 'false') where key = 'ff_enrich';
--
-- Rent bounds (500 to 20000 a month): the existing monthly_rate values run from 300 to 26000, 1st percentile
-- 1350, median 3485, 99th percentile 11000; only a handful sit under 500 or over 20000 and those look like
-- typing slips. Anything outside is rejected and logged, never written.

-- 1. Switches (inserted only when missing).
insert into public.nearsite_config (key, value, note)
select 'ff_enrich',
       '{"enabled": false, "live": false, "per_run": 50, "max_attempts": 3, "fields": ["bedrooms","bathrooms","monthly_rate"]}'::jsonb,
       'Weekly Furnished Finder details agent. enabled=false stops it; live=false is a dry run (logs only).'
where not exists (select 1 from public.nearsite_config where key = 'ff_enrich');

-- 2. Log: one row per home per attempt.
create table if not exists public.ff_enrich_log (
  id               bigint generated always as identity primary key,
  run_id           text        not null,
  property_item_id text        not null,
  created_at       timestamptz not null default now(),
  mode             text        not null check (mode in ('dry', 'live')),
  link             text,
  blank_before     text[]      not null default '{}',
  page_said        jsonb,
  accepted         jsonb       not null default '{}'::jsonb,
  rejected         jsonb       not null default '{}'::jsonb,
  wrote            jsonb       not null default '{}'::jsonb,   -- field -> value handed to monday (live) or "would write" (dry)
  status           text        not null,
  reason           text,
  result           jsonb,                                      -- exactly what ff_enrich_record answered (makes retries safe)
  confirmed_at     timestamptz,
  confirm_ok       boolean,
  confirm_error    text,
  unique (run_id, property_item_id)
);
create index if not exists ff_enrich_log_item_idx on public.ff_enrich_log (property_item_id, created_at desc);
alter table public.ff_enrich_log enable row level security;       -- no policies: only service_role reads or writes
revoke all on public.ff_enrich_log from public, anon, authenticated;
grant all on public.ff_enrich_log to service_role;

-- 3. The next homes to read.
-- Stop sign: true when the last three log rows after resume_after all failed. Used by ff_enrich_due and ff_enrich_record.
create or replace function public.ff_enrich_stopped()
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select (select count(*) from (
            select status from public.ff_enrich_log
             where created_at > coalesce((select (value->>'resume_after')::timestamptz from public.nearsite_config where key = 'ff_enrich'), '-infinity'::timestamptz)
             order by created_at desc, id desc limit 3) s
          where s.status in ('page_unreadable', 'write_failed')) = 3
$$;

create or replace function public.ff_enrich_due(p_limit integer default null)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  cfg        jsonb := coalesce((select value from public.nearsite_config where key = 'ff_enrich'), '{}'::jsonb);
  v_enabled  boolean := coalesce((cfg->>'enabled')::boolean, false);
  v_live     boolean := coalesce((cfg->>'live')::boolean, false);
  v_per_run  int := greatest(coalesce((cfg->>'per_run')::int, 50), 0);
  v_max_att  int := coalesce((cfg->>'max_attempts')::int, 3);
  v_retry    int := coalesce((cfg->>'retry_days')::int, 30);
  v_fields   text[] := array(select jsonb_array_elements_text(coalesce(cfg->'fields', '["bedrooms","bathrooms","monthly_rate"]'::jsonb)));
  v_limit    int;
  v_run      text := gen_random_uuid()::text;
  v_homes    jsonb;
begin
  if not v_enabled then
    return jsonb_build_object('enabled', false, 'live', false, 'run_id', null, 'homes', '[]'::jsonb);
  end if;

  -- Stop sign: three pages in a row unreadable or failed writes = stop, and a person looks at ff_enrich_log.
  -- To resume, set nearsite_config ff_enrich.resume_after to the time the person checked (rows before it are ignored).
  if public.ff_enrich_stopped() then
    return jsonb_build_object('enabled', true, 'live', v_live, 'run_id', null, 'homes', '[]'::jsonb, 'stopped', true,
                              'stop_reason', 'three failures in a row: a person checks ff_enrich_log, then sets resume_after');
  end if;

  v_limit := least(coalesce(p_limit, v_per_run), v_per_run);

  select coalesce(jsonb_agg(jsonb_build_object('monday_item_id', d.monday_item_id, 'url', d.property_link, 'blank', d.blank)
                            order by d.last_try nulls first, d.monday_item_id), '[]'::jsonb)
    into v_homes
    from (
      select p.monday_item_id, p.property_link, b.blank,
             (select max(l.created_at) from public.ff_enrich_log l where l.property_item_id = p.monday_item_id) as last_try
        from public.properties p
        cross join lateral (
          select array_remove(array[
                   case when 'bedrooms'     = any(v_fields) and p.bedrooms     is null then 'bedrooms'     end,
                   case when 'bathrooms'    = any(v_fields) and p.bathrooms    is null then 'bathrooms'    end,
                   case when 'monthly_rate' = any(v_fields) and p.monthly_rate is null then 'monthly_rate' end
                 ], null) as blank
        ) b
       where cardinality(b.blank) > 0
         and p.property_link ~* '^https?://(www\.)?furnishedfinder\.com/property/'
         and coalesce(p.link_status, '') not in ('BAD LINK', 'Missing Link')
         and coalesce(p.availability, '') <> 'Listing Removed'
         -- not tried (live) in the last retry_days, and under max_attempts live tries
         and not exists (select 1 from public.ff_enrich_log l
                          where l.property_item_id = p.monday_item_id and l.mode = 'live'
                            and l.created_at > now() - make_interval(days => v_retry))
         and (select count(*) from public.ff_enrich_log l
               where l.property_item_id = p.monday_item_id and l.mode = 'live') < v_max_att
       order by (select max(l.created_at) from public.ff_enrich_log l where l.property_item_id = p.monday_item_id) nulls first,
                p.monday_item_id
       limit v_limit
    ) d;

  return jsonb_build_object('enabled', true, 'live', v_live, 'run_id', v_run, 'homes', v_homes);
end
$$;

-- 4. Check one page result, log it, say what (if anything) to write.
--    p = {run_id, property_item_id, read_ok, error, page: {bedrooms, bathrooms, monthly_rate}}
create or replace function public.ff_enrich_record(p jsonb)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  cfg       jsonb := coalesce((select value from public.nearsite_config where key = 'ff_enrich'), '{}'::jsonb);
  v_enabled boolean := coalesce((cfg->>'enabled')::boolean, false);
  v_live    boolean := coalesce((cfg->>'live')::boolean, false);
  v_fields  text[] := array(select jsonb_array_elements_text(coalesce(cfg->'fields', '["bedrooms","bathrooms","monthly_rate"]'::jsonb)));
  v_run     text := nullif(p->>'run_id', '');
  v_item    text := nullif(p->>'property_item_id', '');
  v_page    jsonb := case when jsonb_typeof(p->'page') = 'object' then p->'page' else '{}'::jsonb end;
  v_read_ok boolean := coalesce((p->>'read_ok')::boolean, false);
  r         public.properties;
  f         text;
  raw       text;
  n         numeric;
  v_blank   text[] := '{}';
  v_acc     jsonb := '{}'::jsonb;
  v_rej     jsonb := '{}'::jsonb;
  v_write   jsonb := '{}'::jsonb;
  v_cols    jsonb := '{}'::jsonb;
  v_status  text;
  v_reason  text;
  v_res     jsonb;
  v_id      bigint;
  v_old     public.ff_enrich_log;
begin
  if v_run is null or v_item is null then
    return jsonb_build_object('ok', false, 'error', 'run_id and property_item_id are required', 'monday', '{}'::jsonb);
  end if;
  if not v_enabled then
    return jsonb_build_object('ok', true, 'status', 'off', 'monday', '{}'::jsonb);
  end if;

  -- Stop sign applies to Monday writes too, so a batch already running stops. Nothing is logged while stopped,
  -- so the failure streak stays as it is and only a person's resume_after clears it.
  if public.ff_enrich_stopped() then
    return jsonb_build_object('ok', true, 'status', 'stopped', 'monday', '{}'::jsonb,
                              'stop_reason', 'three failures in a row: a person checks ff_enrich_log, then sets resume_after');
  end if;

  -- A repeat of the same call (retry) gets the first answer back and logs nothing new.
  select * into v_old from public.ff_enrich_log where run_id = v_run and property_item_id = v_item;
  if found then
    return coalesce(v_old.result, '{}'::jsonb) || jsonb_build_object('repeat', true);
  end if;

  select * into r from public.properties where monday_item_id = v_item;
  if not found or coalesce(r.property_link, '') !~* '^https?://(www\.)?furnishedfinder\.com/property/' then
    v_status := 'skipped'; v_reason := 'not a Furnished Finder property page, or home not found';
  elsif not v_read_ok then
    v_status := 'page_unreadable'; v_reason := left(coalesce(nullif(p->>'error', ''), 'page could not be read'), 300);
  end if;

  if v_status is null then
    -- Which cells are blank right now (live copy of the home, not what was blank when the list was made).
    if 'bedrooms'     = any(v_fields) and r.bedrooms     is null then v_blank := array_append(v_blank, 'bedrooms');     end if;
    if 'bathrooms'    = any(v_fields) and r.bathrooms    is null then v_blank := array_append(v_blank, 'bathrooms');    end if;
    if 'monthly_rate' = any(v_fields) and r.monthly_rate is null then v_blank := array_append(v_blank, 'monthly_rate'); end if;

    foreach f in array v_fields loop
      if not (f in ('bedrooms', 'bathrooms', 'monthly_rate')) then continue; end if;
      if v_page->f is null or jsonb_typeof(v_page->f) = 'null' then continue; end if;   -- page did not say
      raw := btrim(v_page->>f);
      raw := regexp_replace(raw, '^\$', '');
      raw := replace(raw, ',', '');
      if raw !~ '^[0-9]+(\.[0-9]+)?$' then
        v_rej := v_rej || jsonb_build_object(f, 'not a number: ' || left(v_page->>f, 40));
        continue;
      end if;
      n := raw::numeric;
      if f = 'bedrooms' then
        if n <> trunc(n) or n < 0 or n > 12 then v_rej := v_rej || jsonb_build_object(f, 'must be a whole number from 0 to 12: ' || raw);
        else v_acc := v_acc || jsonb_build_object(f, n); end if;
      elsif f = 'bathrooms' then
        if n < 0 or n > 12 or (n * 2) <> trunc(n * 2) then v_rej := v_rej || jsonb_build_object(f, 'must be 0 to 12 in halves: ' || raw);
        else v_acc := v_acc || jsonb_build_object(f, n); end if;
      else
        if n < 500 or n > 20000 then v_rej := v_rej || jsonb_build_object(f, 'rent outside 500 to 20000 a month: ' || raw);
        else v_acc := v_acc || jsonb_build_object(f, round(n, 2)); end if;
      end if;
    end loop;

    -- Only cells that are still blank. A cell somebody filled since the list was made is left alone.
    for f in select jsonb_object_keys(v_acc) loop
      if f = any(v_blank) then v_write := v_write || jsonb_build_object(f, v_acc->f); end if;
    end loop;

    if v_write = '{}'::jsonb then
      v_status := 'nothing_to_write';
      v_reason := case when cardinality(v_blank) = 0 then 'no field is blank any more'
                       when v_acc = '{}'::jsonb and v_rej <> '{}'::jsonb then 'every value on the page was rejected'
                       when v_acc = '{}'::jsonb then 'the page did not state a blank field'
                       else 'the accepted values were for fields that are already filled' end;
    elsif v_live then
      v_status := 'to_write';
      v_reason := 'handed to the workflow to write to monday';
    else
      v_status := 'would_write';
      v_reason := 'dry run: nothing written (live is false)';
    end if;
  end if;

  -- Monday column values, only when live and something is to be written.
  if v_status = 'to_write' then
    if v_write ? 'bedrooms'     then v_cols := v_cols || jsonb_build_object('numeric_mm44r6x9', (v_write->>'bedrooms')); end if;
    if v_write ? 'bathrooms'    then v_cols := v_cols || jsonb_build_object('numeric_mm44dmx5', (v_write->>'bathrooms')); end if;
    if v_write ? 'monthly_rate' then v_cols := v_cols || jsonb_build_object('numeric_mm44b6ew', (v_write->>'monthly_rate')); end if;
  end if;

  insert into public.ff_enrich_log (run_id, property_item_id, mode, link, blank_before, page_said, accepted, rejected, wrote, status, reason)
  values (v_run, v_item, case when v_live then 'live' else 'dry' end, r.property_link, v_blank,
          case when v_page = '{}'::jsonb then null else v_page end, v_acc, v_rej, v_write, v_status, v_reason)
  returning id into v_id;

  v_res := jsonb_build_object('ok', true, 'log_id', v_id, 'status', v_status, 'reason', v_reason,
                              'monday', v_cols, 'board_id', '18415735059', 'item_id', v_item,
                              'would_write', case when v_status = 'would_write' then v_write else '{}'::jsonb end,
                              'rejected', v_rej);
  update public.ff_enrich_log set result = v_res where id = v_id;
  return v_res;
end
$$;

-- 5. The workflow tells us whether the monday write worked.
create or replace function public.ff_enrich_confirm(p_log_id bigint, p_ok boolean, p_error text default null)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  update public.ff_enrich_log
     set confirmed_at = now(), confirm_ok = p_ok, confirm_error = left(p_error, 300),
         status = case when status = 'to_write' then (case when p_ok then 'written' else 'write_failed' end) else status end
   where id = p_log_id and mode = 'live';
  return jsonb_build_object('ok', found);
end
$$;

-- 6. Daily report (William's receipts summary): counts for one day, no addresses, no owner details.
create or replace function public.ff_enrich_daily_report(p_day date default current_date)
returns jsonb
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select jsonb_build_object(
    'day', p_day,
    'homes_looked_at',    count(*),
    'would_fill',         count(*) filter (where status = 'would_write'),
    'filled',             count(*) filter (where status = 'written'),
    'write_failed',       count(*) filter (where status = 'write_failed'),
    'skipped',            count(*) filter (where status in ('skipped', 'nothing_to_write')),
    'unreadable',         count(*) filter (where status = 'page_unreadable'),
    'out_of_range_values', count(*) filter (where rejected <> '{}'::jsonb)
  )
  from public.ff_enrich_log
  where created_at >= p_day::timestamptz and created_at < (p_day + 1)::timestamptz
$$;

-- 7. service_role only.
revoke all on function public.ff_enrich_daily_report(date)        from public, anon, authenticated;
grant execute on function public.ff_enrich_daily_report(date)     to service_role;
revoke all on function public.ff_enrich_stopped()                      from public, anon, authenticated;
grant execute on function public.ff_enrich_stopped()                      to service_role;
revoke all on function public.ff_enrich_due(integer)              from public, anon, authenticated;
revoke all on function public.ff_enrich_record(jsonb)             from public, anon, authenticated;
revoke all on function public.ff_enrich_confirm(bigint, boolean, text) from public, anon, authenticated;
grant execute on function public.ff_enrich_due(integer)              to service_role;
grant execute on function public.ff_enrich_record(jsonb)             to service_role;
grant execute on function public.ff_enrich_confirm(bigint, boolean, text) to service_role;
