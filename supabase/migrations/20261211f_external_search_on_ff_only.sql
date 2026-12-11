-- APPLIED 11 Dec 2026 17:22 UTC (a config row change, run by hand; no schema change).
-- External searches switched on, Furnished Finder only for everyone (the owner's word, 11 Dec 2026).
--
-- nearsite_config.search:
--   enabled      false -> true    the background search for new claims (search_due hands claims out)
--   sources      zillow true -> false   searches a person runs (Search Chat, Slack) use Furnished Finder only too
--   start_after  moved to the moment of the switch, so only claims first seen from then on are searched.
--                Without this, about 106 older open claims would have been searched straight away.
-- auto_sources (Furnished Finder only) and board_writes (false) are unchanged. auto_options stays off.
--
-- Tested first in a block that rolled back: search_due answered enabled with nothing due, and
-- search_claim_params listed furnished_finder as the only source.
--
-- Undo (back to how it was before):
--   update public.nearsite_config
--      set value = value || '{"enabled": false, "start_after": "2026-11-19T17:28:05.642414+00:00"}'::jsonb
--                        || jsonb_build_object('sources', (value->'sources') || '{"zillow": true}'::jsonb),
--          updated_at = now()
--    where key = 'search';
-- Fastest stop for the background search only: set enabled to false.

update public.nearsite_config
   set value = value
               || jsonb_build_object('enabled', true, 'start_after', to_jsonb(now()))
               || jsonb_build_object('sources', (value->'sources') || '{"zillow": false}'::jsonb),
       updated_at = now()
 where key = 'search';
