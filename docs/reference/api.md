# 🔌 API routes

[← README](../../README.md) · [All documentation](../README.md)

## Map and property

| Route | Returns | Backed by |
|---|---|---|
| `GET /api/health` | `{ ok, dryRun, quo, editing, features }`. `features` shows each switch on or off. `quo` is whether `QUO_API_KEY` is set. `editing` is whether listing edits are on | env |
| `GET /api/properties?lat=&lng=&miles=` | `{ pins, coverage }`. Each pin has `map_status`, `availability`, `link_status`, `last_contact` and `other_claims` | `properties_within_radius_v4`, `database_coverage` |
| `GET /api/properties/[id]` | Full property record, with `map_status`, `map_reason` and `other_claims` | `property_detail`, `property_map_status`, `property_claim_options` |
| `POST /api/properties/[id]/edit` | `{ ok, detail, noted, mirrored }`. Body `{ editor, changes, base, source? }`. Validates; rate-limited (30 per IP per 10 min, 20 saved edits per property per hour, 500 a day). Answers 409 `conflict` with Monday's values if they changed. Writes Monday, mirrors Supabase, posts the change note. 409 `busy`, 413, 429, 502 `monday_error`, 403/503 `editing_off`. See [docs/LISTING-EDITS.md](../LISTING-EDITS.md) | `listing_edit_guard` / `_mirror` / `_finish`, Monday `change_multiple_column_values`, `create_update` |
| `POST /api/properties/[id]/flag-link` | `{ ok, alreadyFlagged, noted }`. Sets *ZZ.Status = BAD LINK* and posts an update. 409 if reported in the last 24 h; 429 over 10 per IP per 10 min or 300 a day | `flag_link_guard` / `flag_link_undo`, Monday `change_column_value`, `create_update` |
| `POST /api/claim/add` | Creates the linked sub-item (status *To Do*) and writes *Distance to Loss* into `numeric_mm7np0z7`. Refuses a red property, by group or owner | Monday, `property_map_status`, `property_distance_miles` |

## Claims

| Route | Returns | Backed by |
|---|---|---|
| `GET /api/claims/active?q=&includeTest=&fresh=` | `{ claims, count }`, each with `accountManager`. Cached 60 s | Monday `items_page` / `next_items_page` per group |
| `GET /api/claims/nearsite?fresh=1` | Housing agent (`nearsite`). Claims on the Nearsite board. 60 s cache | `map_nearsite_claims` |
| `GET /api/claim/[claimId]` | Loss address, needs, claim brief, attached options and pins | Monday, `properties_by_ids_v2` |
| `GET /api/claim/[claimId]/summary` | `{ subject, text, html, optionCount, recipient }` | Monday, `property_detail`, `property_distance_miles` |
| `POST /api/claim/[claimId]/summary` | Logs the summary as a Monday update. The body is rebuilt server-side | Monday `create_update` |

## Quo

| Route | Returns | Backed by |
|---|---|---|
| `GET /api/properties/[id]/contact` | `{ enabled, numbers, digest }`. `enabled: false` with no Quo key. 502 `quo_error`. 120 per IP per minute. Cached 10 min per phone | Quo `GET /v1/calls`, `/v1/messages`, `/v1/phone-numbers`, `/v1/users` |
| `GET /api/properties/[id]/owner-said` | `{ enabled, calls }`. The last 3 call summaries (180 days) and the facts read from them, with who applied them. Not cached | `quo_owner_said` |
| `POST /api/quo/webhook` | Quo's one webhook (API version 2026-03-30): calls, texts, call summaries. Signature-checked. Moves Last Contact Date and posts the note in live mode; records only in shadow mode. 401 bad signature; 503 means Quo retries | `quo_*` functions, Monday `change_multiple_column_values`, `create_update` |
| `POST /api/quo/setup` | Header `x-map-secret`. Creates or keeps the webhook and stores its key in `sync_config` | Quo `POST /webhooks`, `quo_set_webhook` |
| `POST /api/quo/backfill` | Header `x-map-secret`. `{"mode":"scan"}` proposes dates; `{"mode":"apply"}` writes the approved ones | Quo `GET /v1/conversations`, `/v1/calls`, `/v1/messages`; `quo_backfill_*` |

## Housing agent (each answers `{ "enabled": false, … }` while its switch is off)

| Route | Switch | What it does | Backed by |
|---|---|---|---|
| `GET /api/claim/[claimId]/outside` | `outside` | Outside homes from the latest search, fitting first, then by rank. Cached 15 s | `map_outside_homes` |
| `GET /api/claim/[claimId]/scores` | `bestMatch` | Match scores for the claim's options. Empty is normal for unscored claims | `map_claim_scores` |
| `GET /api/claim/[claimId]/submit-status` | `submit` | Read only: To Do → Ready → Submitted, or Blocked with a reason | `map_submit_status` |
| `POST /api/claim/[claimId]/ask` | `chat` | Chat actions `open`, `message`, `reject`, `more_like`, `undo`. 30 per IP per 10 min. Can take up to about 100 s while a search runs | Search Chat workflow (`MAP_CHAT_URL`), `map_claim_context` |
| `POST /api/claim/[claimId]/add-outside` | `addOutside` | 201 added, 200 already on the claim, 409 `no_address`, 503 `feature_off` | Search Chat workflow, `map_claim_context` |
| `POST /api/outside/[listingId]/landlord-reply` | `outside` | Fills a Furnished Finder address from a pasted landlord reply | Housing agent functions |
| `GET\|POST /api/properties/[id]/find-phone` | `findPhone` | GET the latest saved lookup (90 days). POST runs one: 5 per IP per hour, 200 a day | Phone-lookup webhook (`MAP_PHONE_URL`), `map_phone_lookup_*` |
| `GET /api/properties/[id]/outreach` | `templates` | The outreach line under the text templates | `map_outreach_status` |

## Cockpit and claims agent

| Route | Switch | What it does | Backed by |
|---|---|---|---|
| `GET /api/claim/[claimId]/cockpit` | `cockpit` | The searcher, the assigned homes, the comms log and the approval for one claim. Read only, never cached | `map_agent_cockpit` (migration **not applied**) |
| `GET\|POST /api/claim/[claimId]/search-switch` | `cockpit` | One claim's *Search furnished homes* switch: `{ enabled, on, by, at }`. POST `{ on, by }` (a name is needed to turn on). 30 changes per IP per 10 min | `map_search_switch_get` / `_set` (migration **not applied**) |
| `GET\|POST /api/claims/search-switch` | `cockpit` | The same switch for a list. GET `?ids=a,b,c` (up to 200). POST `{ ids, on, by }` (up to 50; 10 per IP per 10 min) | `map_search_switch_get` / `_set` |
| `GET /api/claim/[claimId]/agent` | `agentGraph` | The claims agent's state for the claim. Read only. `agent_not_installed` until its tables exist | `map_agent_state` |
| `POST /api/claim/[claimId]/agent/event` | `agentGraph` | Records a person's decision on the claim or a home. Only inserts into the agent's inbox; nothing is sent from the map | `map_agent_event` |
