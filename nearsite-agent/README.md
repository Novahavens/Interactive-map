# Nearsite claims agent

Claude Code plugin for Nova Havens' claims pipeline: intake, sourcing (our homes first), landlord outreach, verification calls, a checker gate, Slack approval by the approvers in config (William), then Nearsite or email submission. A LangGraph harness walks each claim and home on a graph and resumes on events (Quo replies, Slack presses, map decisions). **Ships switched off**: every outward step needs three locks plus, for submits, a one-time ticket.

## Private values (never in this repo)

`config/agent-config.json` holds **example** pricing and placeholder people (`pricing._example: true`). The real pricing rules, phone numbers, approvers and Slack ids live in a private overlay, loaded over the committed config by `config.load()`:

- env `NEARSITE_AGENT_CONFIG_LOCAL=/path/to/agent-config.local.json`, or
- `config/agent-config.local.json` (git-ignored).

While `pricing._example` is true the checker refuses every outreach, call and submit ("Pricing rules not loaded"), so the agent can't act on example numbers. Tests and fixtures use fictional claims and homes only.

## Layout

| Path | What |
|---|---|
| `.claude-plugin/plugin.json` | manifest |
| `skills/` | 9 skills: nearsite-orchestrator, claim-intake, home-sourcing, landlord-outreach, verification-call, submission-checker, nearsite-submit, email-submission, approval-and-reporting |
| `agents/` | orchestrator + 8 sub-agents (checker-agent has no write tools) |
| `hooks/hooks.json`, `hooks/live_gate.py` | PreToolUse live gate on `mcp__.*`, Bash and file edits |
| `lib/nearsite_core/` | engine: pricing, scoring (evidence rubric in `rubric.py`, see `docs/scoring-rubric.md`), checker, payloads, templates, messages, slack_card, state, tickets, config, search_switch, comms (the comms log and who works a claim), browser_submit (run specs for the Nearsite submit, rebuilt by the gate) |
| `scripts/ns.py` | JSON CLI the skills call, including `browser-plan`, `browser-spec` and `browser-verify` for the Nearsite submit |
| `scripts/preflight.py` | go or no-go before go-live: names what is still missing, never prints a value (`--json` for a machine) |
| `scripts/dry_run.py` | offline end-to-end run on fixtures |
| `fixtures/claims.json` | fictional requests 90001-90003 + synthetic landlord answers (no real client data) |
| `tests/` | pytest suite (engine, gate, harness, LangGraph runtime, router, search switch, comms log, preflight, run specs; Postgres tests run when `NEARSITE_TEST_PG` is set) and `tests/db/` (the migrations on an in-memory Postgres) |
| `migrations/001_*.sql`, `002_harness_state.sql`, `003_comms_and_assignments.sql` | NOT applied (approvals, outreach channels, harness state, inbox read by the map, the comms log and who works each claim) |
| `extension/` | MV3 messenger bridge: Message landlord and the Send all batch. Unpublished; selectors not yet checked in a signed-in Chrome; its own send setting is off by default (it fills, a person presses Send) |
| `config/agent-config.json` | every live switch `false`; example pricing (see above) |
| `requirements-dev.txt` | pinned Python dependencies |

## Verify

```
pip install -r requirements-dev.txt
python3 -m pytest -q -p no:cacheprovider tests
python3 scripts/dry_run.py --out /tmp/nearsite-dry
bash scripts/verify_all.sh          # everything, including the node tests
```

CI (`.github/workflows/ci.yml`, job *agent*) runs all of it on every pull request, with a throwaway Postgres for the checkpointer tests.

## Search switch

A person decides when the agent starts on a claim. In the map each claim has a **Search furnished homes** switch, off to begin with.

- **Off** (or no row, or the switch can't be read): the harness hands out no work for the claim. No search of our homes or outside sites, no landlord text, follow-up or call, no submission. The claim shows `hold: waiting_for_switch` and waits for "someone to turn on Search furnished homes in the map".
- **On**: the claim runs as before and stops at the approval step.
- **Off again**: work not yet handed to an agent is held. Work already handed over is not recalled. A landlord's STOP is still honoured.
- Config: `require_search_switch` (default `true`). Only an explicit `false` removes the requirement.
- The switch lives in the map's table `claim_search_switch`, keyed by the agent's claim id (`nearsite:90003`, `monday:1234567890`). The migration is `supabase/migrations/20261202_claim_search_switch.sql` and is **NOT applied**. Until it is, the production runtime can't read the switch, so every claim waits.
- The runtime reads the switch each time a claim is started or resumed (`search_switch.pg_reader`; `SupabaseStore.search_switches` over REST). Reads need no live switch. The agent never writes it: the live gate blocks any write to the table and any call of `map_search_switch_set`.

## Nearsite submit (automated browser)

Nearsite has no API, so a hosted automated browser does the typing under one saved sign-in. It runs a whole task from one written instruction, so the gate cannot watch each click. The rule instead: **only an instruction the gate can build itself may run against Nearsite.** The gate rebuilds a look from the settings and a write from the claim and home it was issued for, re-runs the checker and reads the approval from `agent_approvals`; no approval, record or ticket file on disk is the authority.

- `ns.py browser-plan` orders the runs for a claim: one `add_property` per home not yet in our Nearsite inventory, then one `proposal` per home. Homes always come first. A plan issues nothing.
- `ns.py slack-post --card card.json` posts the approval card as the Nova Havens Claims Slack app (bot token in `NEARSITE_SLACK_BOT_TOKEN`, channel in `approvals.slack_channel`), only with `slack_posts` live. Slack sends a button press to the app that posted the card, so this is the only way the card is posted; the gate refuses it through a Slack connector.
- `ns.py browser-spec --phase look|add_property|proposal` writes the instruction (a **run spec**); a write also leaves a record under the state folder (`run-specs/`) that only makes it single use. A run that saves or submits is issued only when the checker passes and, live, only with the approval of exactly these values (`slack-card` prints the batch id and each home's digest; pass them back with `--batch-items`).
- `ns.py browser-verify` compares what a run returned with what was expected and names every difference.
- A `look` reads the forms and saves nothing; the gate rebuilds it and allows an exact match. An `add_property` or `proposal` run needs the three locks, a rebuilt matching spec, a passing checker, the approval in the table and a one-time ticket; both record and ticket are spent, so the same run does not go twice (the files sit in the state folder; a person checks Nearsite before any retry). When live, the hook's environment needs `SUPABASE_URL` and `SUPABASE_READ_KEY` to read approvals, or every write run is denied.
- A raw browser session aimed at Nearsite, and any instruction the gate cannot build itself, is always blocked. The agent has no step-by-step browser tools.
- Config: `nearsite.browser_profile_id` (a placeholder here; the real saved sign-in is named in the private overlay) and `nearsite.browser_max_concurrent`.
- Signing in again: when the saved session has expired, a run may use the TinyFish password store, but only with the items named in `nearsite.vault_credential_ids` (private overlay; ids only, never a password) and only on an https address on nearsite.com. With none named, the default, a run never carries the password store. The gate puts the items into the specs it builds and refuses any call whose items differ.
- **Not yet run on the real portal.** The field list in `skills/nearsite-submit/references/forms.md` is unconfirmed until a person has signed in once and one `look` has been compared with it.

## Comms log and who works a claim

`migrations/003_comms_and_assignments.sql` adds `agent_comms` (one line per text, call, site message, lookup, note, approval and submit; lines are never changed or deleted) and `agent_assignments` (claim to searcher). The harness and the runtime write a line for each event, once: a replay adds nothing. With a switch off, a text, call or submit is logged as **held**, never as sent. If a write to the log fails, the lines wait in the claim's state and are written on the next step; a claim that has already finished when the database recovers does not retry them, so check the log's last lines for a finished claim after any database outage. The map's cockpit reads both tables when they exist.

## What the map is shown for each home

The row the agent writes to `agent_state` for the map (`harness.projection`, the same from every store) holds, per home: the step it is at, its title and where it came from, the drafted first message, whether a lookup was done, and the landlord's number as its last four digits only. It also holds `fit`, the few things the cockpit shows beside the home's name:

| Key | What it is |
|-----|------------|
| `rank` | 1, 2, 3…: the agent's own order among the homes the cockpit lists (nothing against it first, then the higher score; a tie keeps the listing order) |
| `score` | The rubric score, 0 to 100 |
| `bedrooms`, `bathrooms`, `distance_mi` | As the agent holds them; what the landlord confirmed wins over the listing |
| `rate_per_day` | What the family is quoted per day. Only with real pricing (never while pricing is marked as example) and a known owner rent |
| `owner_monthly` | The owner's monthly rent |
| `pets` | `ok`, `no`, or the words the agent holds |
| `availability` | In words: the landlord's dates, else the landlord's no, else the listing's dates, else the landlord's yes, else the listing's words |

A value the agent does not hold is left out, never guessed. Nothing else about the home is in the row: no landlord name, email or full number, no notes and no margin.

## Before go-live

`python3 scripts/preflight.py` prints go or no-go for each thing go-live needs (real pricing, the approver's Slack id, the outreach number, the proposal contact, the browser profile, the migrations). On the committed config it is no-go by design. The steps themselves are in [`docs/GO-LIVE-RUNBOOK.md`](../docs/GO-LIVE-RUNBOOK.md) and start only on the owner's word.

## Live gate

Allowed only when `live.master`, `live.<switch>` and env `NEARSITE_AGENT_LIVE=1` are all set. Nearsite submit / add-property save and email send also consume a one-time ticket from `ns.py issue-ticket` (re-runs the checker; in live mode reads approvals only from `agent_approvals`, keeping a row only when its person is in `approvals.nearsite_required` and its Slack user matches that approver's). Always blocked: edits to config, the private overlay, the hook, the code the hook runs and the state folder (tickets, run records, the audit log); pointing the agent's tools at another config or state folder; writes to approvals tables; pressing Send in listing messengers; a raw browser session or a command-line write aimed at Nearsite. Decisions log to `~/.nearsite-agent/audit.jsonl`. Fails closed on any error.

The gate is a guardrail inside Claude Code, not a sandbox: it matches tool names and text. Real credentials for Quo, Slack and Nearsite should only be given to the agent's environment when its switch is on.
