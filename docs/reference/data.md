# 📚 Data: boards, database and migrations

[← README](../../README.md) · [All documentation](../README.md)

## 📚 Data sources

### monday.com boards

| Board | ID | Role |
|---|---|---|
| [PROPERTY DATABASE](https://novahavens-company.monday.com/boards/18415735059) | `18415735059` | Every property: location, type, beds and baths, rent and fees, pets, owner, photos, notes, *Availability* and *Availability Checked* (set by the monitor), *Last Contact Date*, *ZZ.Status*. Groups: *PROPERTY DATA BASE* (and the older *Data Base*), *OWNER PREFERED*, *OWNER DO NOT USE* |
| [Claim Process Board](https://novahavens-company.monday.com/boards/9030696652) | `9030696652` | One item per claim: *Damaged Residence Address*, needs, *Current Status*, *Relocation Specialist* and *Specialist Email*, and the groups *New Housing Request* and *New Option Needed* (active) plus the testing group |
| Subitems of the Claim Process Board | `9205253360` | The options on a claim, linked through *Property Selected*, with *Status* and *Distance to Loss (mi)* (`numeric_mm7np0z7`, written by **Add to claim** only) |
| Nearsite Claims board | `18438016194` | Nearsite requests. Read by the map's Nearsite tab and the claims agent |
| [Landlord & PMs Contact](https://novahavens-company.monday.com/boards/9616452671) | `9616452671` | Owners and property managers with *Approvement Status* (*Preferred* / *DO NOT USE*), note, phone and email, linked to their properties. Drives red and green |

### Supabase: *Interactive Map database* (`nmandvqfuwvqxeabptjd`)

| Object | What it is |
|---|---|
| `properties` (table) | Mirror of the property board, keyed by `monday_item_id`, with a generated PostGIS `geom` and `move_in_total`. RLS on, no policies: reachable only through the functions below |
| `properties_within_radius_v4`, `database_coverage` | Pin layer (radius clamped to 1–30 mi) and the database-wide coverage count |
| `property_detail`, `property_map_status`, `property_claim_options`, `properties_by_ids_v2`, `property_distance_miles` | Panel record, the colour and its reason, options on other claims, pins by id, *Distance to Loss* |
| `map_status_reason()`, `map_status_of()`, `properties_map_status` (view) | The one rule that gives every property its colour |
| `claim_options` (table), `claim-options-sync` + `claim_options_kick()` | Every active option on an active claim. Every 10 minutes and on claim-board webhooks. A partial read never wipes it |
| `used_before_keys` (table), `used-before-sync` + `used_before_kick()` | Owner emails and phones from claims where a tenant was placed. Refreshed every 10 minutes |
| `flag_link_log` (table), `flag_link_guard()`, `flag_link_undo()` | Report bad link: the limits, who reported what, and the rollback if Monday can't be reached |
| `monday-webhook`, `monday-backfill` | Keep the mirror in sync with Monday within seconds |
| `landlord-webhook` | Owner-board changes: re-reads every property that owner has |
| `property-locate` + `locate_sweep()` | Fill in coordinates for anything unmapped and write them back to Monday |
| `locate_candidates`, `locate_needs_review` (views) | What the locator tries next, and what only a person can fix |
| `quo_*` tables and functions | The contact log, events, summaries, webhook keys in `sync_config`, and the backfill |
| `map_*` functions | Everything the housing agent and the cockpit read. Each takes the server-only secret first |

### How a property gets its pin

| Board has… | Route | Pin |
|---|---|---|
| A *Full Address* (location column) | Mirrored by `monday-webhook` | Exact, on the map within about 2 seconds |
| A numbered street with a zip or city and state | US Census geocoder; Geocodio if Census misses | Exact |
| A street with no number, or a Zillow, Trulia or Redfin link | Geocodio | Exact, or **≈ approximate** (street centre) |
| A Furnished Finder listing ID or link | The listing's own page, read through Firecrawl | **≈ approximate** (the site never shows the street) |
| Nothing locational | None | Listed in `locate_needs_review` for the team |

New or edited unmapped items start a run straight away, with a 30-second cron as a safety net, so they reach the map in about a minute. Every pin is written back to Monday's location column, so Monday stays the source of truth. A row that fails is retried only after someone edits it on the board. Needs the `FIRECRAWL_API_KEY` and `GEOCODIO_API_KEY` edge-function secrets.

## 🗃️ Database status

Checked against the live database on 7 Dec 2026. The map's migrations live in `supabase/migrations/`, the agent's in `nearsite-agent/migrations/`.

| Migration | What it is for | In the live database? | Notes |
|---|---|---|---|
| `20261126_map_agent.sql` (recorded as `map_agent_housing_read_functions`) | Housing agent read functions | ✅ Applied | Checked by `tests/sql/map-agent-rollback.sql` |
| `landlord_address`, `landlord_replies` (26 Nov) | Landlord reply address fill | ✅ Applied | |
| `20261201_road_distance.sql` | Road miles for *Distance to Loss* | ⚠️ **Applied, but its file is only on draft PR #35** | Not on `main`. This is why the Supabase Preview check fails on `main` ([Troubleshooting](troubleshooting.md)) |
| `20261207_map_score_rubric.sql` | The two matchers score with the rubric | ✅ Applied 7 Dec 2026 | The earlier matchers are kept as `typed_match_claim_pre_rubric` and `nearsite_match_claim_pre_rubric`. Undo steps are in the file header |
| `20261127_agent_graph.sql` | Claims-agent step on the map | ❌ Not applied | Needed for `agentGraph` |
| `20261201_map_agent_cockpit.sql` | Read-only cockpit view | ❌ Not applied | Waits for approval: Will and Virginia to approve go-live, Fuzz to say go (per the file's header) |
| `20261202_claim_search_switch.sql` | *Search furnished homes* switch | ❌ Not applied | Same approval gate. Rollback statements are in the file header |
| `nearsite-agent/migrations/001_*.sql`, `002_harness_state.sql`, `003_comms_and_assignments.sql` | Approvals, outreach channels, agent state, the comms log and who works each claim | ❌ Not applied | Runbook S1 |

Every migration here is additive except `20261207_map_score_rubric.sql`, which replaces the two matcher functions and keeps copies of the old ones. The six not yet applied are step S1 of the [runbook](../GO-LIVE-RUNBOOK.md).
