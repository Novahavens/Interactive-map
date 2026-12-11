-- APPLIED 11 Dec 2026 15:21 UTC (database version 20261211152116, with Notify version 50ecabc6).
-- New-claim emails for corporate Nearsite claims, and one email per claim (11 Dec 2026).
--
-- Why: on 9 Dec, 16 of 43 new Nearsite claims were corporate. Corporate claims were never emailed, so the
-- claims inbox the team uses to spot new work missed over a third of new claims.
--
-- What changes:
--   1. nearsite_ingest: a NEW corporate claim is queued for an email like an insurance claim. Existing
--      corporate claims are not touched (no back-catalogue emails).
--   2. nearsite_notify_payload: adds `claim_type`, and sends a corporate claim to the claims inbox only
--      (nearsite_config.default_am.email), never to William's email or Slack. Insurance is unchanged.
--   3. nearsite_config.digest_threshold 3 -> 100: every claim gets its own email (Notify picks up at most
--      40 claims per run, so the summary never triggers).
-- Goes with the Notify workflow change (per-claim recipient, "corporate" in the subject). Apply the
-- workflow change first, then this file.
--
-- Undo:
--   update public.nearsite_config set value = '3'::jsonb, updated_at = now() where key = 'digest_threshold';
--   and restore both functions from public.nearsite_fn_backup (rows saved below, reason
--   'before corporate claim emails').

insert into public.nearsite_fn_backup (fn_name, def, reason, saved_at)
select p.proname, pg_get_functiondef(p.oid), 'before corporate claim emails (11 Dec 2026)', now()
  from pg_proc p
 where p.pronamespace = 'public'::regnamespace and p.proname in ('nearsite_ingest', 'nearsite_notify_payload');

do $do$
declare d text; d0 text;
begin
  -- 1. Queue new corporate claims for an email.
  select pg_get_functiondef(p.oid) into d from pg_proc p
   where p.pronamespace = 'public'::regnamespace and p.proname = 'nearsite_ingest';
  d0 := d;
  d := replace(d,
    $a$case when i.claim_type <> 'insurance' or i.closed or v_backfill then 'not_needed' when v_ok_alerts then 'pending' else 'held' end$a$,
    $b$case when i.claim_type not in ('insurance', 'corporate') or i.closed or v_backfill then 'not_needed' when v_ok_alerts then 'pending' else 'held' end$b$);
  if d = d0 then raise exception 'nearsite_ingest: notify rule not found, nothing changed'; end if;
  execute d;

  -- 2. Claim type in the payload; corporate goes to the claims inbox only.
  select pg_get_functiondef(p.oid) into d from pg_proc p
   where p.pronamespace = 'public'::regnamespace and p.proname = 'nearsite_notify_payload';
  d0 := d;
  d := replace(d,
    $a$'to', case when v_live then w else pv end,$a$,
    $b$'claim_type', c.claim_type,
    'to', case when not v_live then pv
               when c.claim_type = 'corporate' then jsonb_build_object('name', 'Claims inbox', 'email', public.nearsite_cfg('default_am')->>'email')
               else w end,$b$);
  if d = d0 then raise exception 'nearsite_notify_payload: recipient line not found, nothing changed'; end if;
  execute d;
end $do$;

-- 3. One email per claim.
update public.nearsite_config set value = '100'::jsonb, updated_at = now() where key = 'digest_threshold';
