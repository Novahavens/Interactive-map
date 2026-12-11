-- APPLIED 11 Dec 2026 15:42 UTC (database version 20261211154237).
-- Automatic searches use our own sources list, and no saved search goes past 20 miles (11 Dec 2026).
--
-- 1. nearsite_config.search gains auto_sources = Furnished Finder only. chat_request_run uses it for automatic
--    runs (requested_by = 'auto', the 14/14b automatic options workflows) and keeps search.sources for runs a
--    person asks for (Search Chat panel, Slack). If auto_sources is ever missing, automatic runs fall back to
--    Furnished Finder only (fails closed).
-- 2. search_version never stores a radius over 20 miles: a larger radius_mi is saved as 20.
--
-- Each function is saved to nearsite_fn_backup first. Each text swap raises an error if the expected line is
-- not found, so nothing half-applies.
--
-- Undo:
--   update public.nearsite_config set value = value - 'auto_sources', updated_at = now() where key = 'search';
--   and restore chat_request_run and search_version from nearsite_fn_backup
--   (reason like 'before auto sources and 20 mile cap%'), newest row for each, with execute <def>.

insert into public.nearsite_fn_backup (fn_name, def, reason, saved_at)
select p.proname, pg_get_functiondef(p.oid), 'before auto sources and 20 mile cap (11 Dec 2026)', now()
  from pg_proc p where p.pronamespace = 'public'::regnamespace and p.proname in ('chat_request_run', 'search_version');

update public.nearsite_config
   set value = value || jsonb_build_object('auto_sources', '{"furnished_finder":true,"zillow":false,"vrbo":false,"craigslist":false}'::jsonb),
       updated_at = now()
 where key = 'search';

do $m$
declare d text; n text;
begin
  d := pg_get_functiondef('public.chat_request_run(uuid,text,text,text,text)'::regprocedure);
  n := replace(d,
    $o$jsonb_each(public.nearsite_cfg('search')->'sources') e(k, val)$o$,
    $o$jsonb_each(case when p_requested_by = 'auto'
         then coalesce(public.nearsite_cfg('search')->'auto_sources', '{"furnished_finder":true}'::jsonb)
         else public.nearsite_cfg('search')->'sources' end) e(k, val)$o$);
  if n = d then raise exception 'chat_request_run: sources line not found'; end if;
  execute n;

  d := pg_get_functiondef('public.search_version(text,text,jsonb,text,text,text,uuid)'::regprocedure);
  n := replace(d,
    $o$v_params := (v_params || coalesce(p_patch,'{}'::jsonb)) || jsonb_build_object('furnished', true);$o$,
    $o$v_params := (v_params || coalesce(p_patch,'{}'::jsonb)) || jsonb_build_object('furnished', true);
  if coalesce(v_params->>'radius_mi','') ~ '^[0-9]+(\.[0-9]+)?$' and (v_params->>'radius_mi')::numeric > 20 then
    v_params := v_params || jsonb_build_object('radius_mi', 20);  -- never past 20 miles
  end if;$o$);
  if n = d then raise exception 'search_version: params line not found'; end if;
  execute n;
end
$m$;
