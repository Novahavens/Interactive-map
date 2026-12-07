---
id: PRD-HANDS-OFF-GO-LIVE
version: 1
date: 2026-12-04
status: done, built and switched off; waiting for "ready to switch on"
repo: Novahavens/Interactive-map
work_branch: claude/map-agent
flow: docs/HANDS-OFF-CLAIMS-FLOW.md
runbook: docs/GO-LIVE-RUNBOOK.md
owner_trigger_phrase: "ready to switch on"
---

# PRD: finish the hands-off claims agent, ready to switch on

Written to be read by an agent as well as a person. Every requirement has an id. Every work package lists the files it owns and the checks that prove it.

## 1. Purpose

Take searching out of the account managers' job. A claim comes in, a person turns on the search for it, the agent finds and ranks homes, contacts landlords, the team works in the map, William approves in Slack, and the agent submits. The agreed flow is in `docs/HANDS-OFF-CLAIMS-FLOW.md`.

This release builds the last missing pieces. It switches nothing on. After it, the only step left is the owner saying **"ready to switch on"**, which starts `docs/GO-LIVE-RUNBOOK.md`.

## 2. State before this release

Built and switched off, on `main`:

- Map: outside homes, best match, cockpit panel, per-claim *Search furnished homes* switch, logos, Send all button (feature `cockpit`, must be named in `MAP_FEATURES`).
- Agent (`nearsite-agent/`): intake, sourcing, evidence scoring, outreach drafts, checker, approval card, one-time tickets, live gate, search-switch gate. Every `live.*` switch false.

Missing before this release:

| id | Gap |
|---|---|
| G1 | No tables for the comms log and for who works a claim. The cockpit reads `agent_comms` and `agent_assignments` only when they exist. |
| G2 | The Send all button sends `send-batch`; the browser extension only understands `open-listing`. |
| G3 | Nothing records that a site message was sent, so a home never leaves the "site message" step. |
| G4 | The Nearsite submit has no automated-browser runner. Nearsite offers no API. |
| G5 | No single go-live procedure and no preflight check. |

## 3. Definition of done

- DOD-1: G1 to G5 are closed by the work packages below, each with tests.
- DOD-2: `npm run typecheck`, `npm run test:unit`, `npm run build`, the browser suites and `bash nearsite-agent/scripts/verify_all.sh` pass.
- DOD-3: Every `live.*` switch in `nearsite-agent/config/agent-config.json` is still false, and `pricing._example` is still true.
- DOD-4: The production map is unchanged with `MAP_FEATURES` unset. No live database change, no environment change, no deploy of the approval handler, no message, call, post or submit happens in this release.
- DOD-5: A judge that did not write the code has checked every acceptance check in section 6 and section 7.
- DOD-6: `docs/GO-LIVE-RUNBOOK.md` lets a fresh agent run the go-live from the phrase "ready to switch on".

## 4. Hard rules (apply to every work package)

- R1: Nothing outward. No real text, call, email, Slack post, Monday write, Nearsite write or database write to the live project. Tests use fixtures, fakes and in-memory databases.
- R2: Fail closed. An unreadable switch, a missing ticket, an unknown instruction or a missing table means "do nothing and say why".
- R3: The repository is public. No secrets, keys, phone numbers, account or profile ids, internal addresses or business figures in code, tests, docs, commits or pull request text. Example values only (`+15550100000`, `U00000000A1`).
- R4: Commits and pull request text name no model. The commit trailer is only the `Claude-Session:` line.
- R5: Do not change `live.*` values, pricing values or approver values in `agent-config.json`. New keys are allowed where a work package says so.
- R6: Never touch hand-added Monday options. This release does not write to Monday at all.
- R7: Builders do not edit shared files: `.github/workflows/ci.yml`, `nearsite-agent/scripts/verify_all.sh`, `README.md`, `nearsite-agent/README.md`, `docs/**`, `CLAUDE.md`, `AGENTS.md`, `.10x/**`, and existing files in `supabase/migrations/`. A builder reports the test command it added; the integrator wires it in.
- R8: Plain names in user-facing text. Sentence case. No jargon.

## 5. Contracts shared between work packages

```yaml
tables:
  agent_assignments:        # one row per claim
    claim_id: text primary key   # '<claim_source>:<claim_ref>', same key as agent_state.claim_id
    source: text not null        # where the claim came from, as the cockpit shows it
    searcher: text               # who works the claim; null until assigned
    assigned_at: timestamptz
    updated_at: timestamptz
  agent_comms:              # append-only log, one row per event
    id: bigint identity primary key
    key: text unique not null    # idempotency key; a replay never writes a second row
    at: timestamptz not null
    claim_id: text not null
    home_key: text               # null for claim-level rows
    channel: quo_text | sona_call | site_message | lookup | note | approval | submit | system
    direction: in | out | none
    actor: text not null         # 'agent', or a person's name
    summary: text not null       # one line, plain words
    body: text                   # the message text, at most 4000 characters; null when there is none
inbox:
  site_message_sent:        # the map tells the agent a person sent a listing-site message
    type: person_action
    home_key: <home key>
    payload: { action: "site_message_sent" }
extension:
  send-batch:
    request: { type: "send-batch", batchId: string, items: [{ homeId, url, draft }], tapped: true }
    reply:   { ok: boolean, error?: string, batchId: string, results: [{ homeId, filled: boolean, sent: boolean, error?: string }] }
config:
  nearsite.browser_profile_id: string   # the saved sign-in profile for the automated browser; placeholder in the repo, real value in the private overlay
  nearsite.browser_max_concurrent: 2    # how many automated-browser runs may be open at once
```

## 6. Work packages

### WP-A: comms log, assignments, sent site messages, preflight (Python and SQL)

Closes G1, the agent half of G3, and the preflight part of G5.

Owns: `nearsite-agent/migrations/003_comms_and_assignments.sql` (new), `nearsite-agent/lib/nearsite_core/comms.py` (new), `nearsite-agent/lib/nearsite_core/harness.py`, `nearsite-agent/lib/nearsite_core/runtime.py`, `nearsite-agent/scripts/harness.py`, `nearsite-agent/scripts/dry_run.py`, `nearsite-agent/scripts/preflight.py` (new), `nearsite-agent/tests/test_comms.py` (new), `nearsite-agent/tests/test_preflight.py` (new), `nearsite-agent/tests/db/comms.test.mjs` (new), agent fixtures.

Must not edit: `hooks/live_gate.py`, `scripts/ns.py`, `lib/nearsite_core/config.py`, the extension, anything outside `nearsite-agent/`.

Requirements:

- A1: Migration 003 creates both tables exactly as in section 5, idempotent (`if not exists`), with a rollback note in its header. It follows the access pattern of migration 002 (no access for `anon` or `authenticated`; the map reads through its own function). `agent_comms` cannot be updated or deleted, the same way `agent_events` cannot. An index serves "newest rows for one claim".
- A2: `comms.py` builds and validates a row (channel, direction, lengths, a deterministic `key`). A bad row raises; it is never silently written.
- A3: The harness writes one comms row for each of: homes assigned to a searcher, outreach text sent, follow-up sent, landlord reply read, call placed, call result, phone lookup done, site message sent by a person, approval recorded, claim submitted, and a home needing a person. Replaying the same event writes no second row. With every live switch off, the row for a held action says it was held, not that it was sent.
- A4: The harness writes or updates the claim's `agent_assignments` row when a claim is first worked and when the searcher changes.
- A5: The harness handles the inbox item `site_message_sent` from section 5: it sets the home's fact `site_message_sent` to true, moves the home from the site-message step to the messaged step by the graph's own rules, and writes the comms row with the person as actor. An item for a home that is not at the site-message step is recorded as an error on the inbox row and changes nothing.
- A6: `scripts/preflight.py` prints a go or no-go table for go-live and exits non-zero on any no-go. It never prints a secret value, a phone number or an id; it prints only the name of what is missing. It checks at least: every `live.*` switch is false before go-live; the private overlay is found and readable; pricing is not the example; each required approver has a Slack id that is not the placeholder; the outreach number and the proposal contact are not the placeholders; `nearsite.browser_profile_id` is set and not the placeholder; migration files 001 to 003 are present. `--json` prints the same as JSON.

Acceptance checks:

- AC-A1: A database test loads migrations 002 and 003 into an in-memory Postgres, then the map's `20261201_map_agent_cockpit.sql` with stand-ins for the two functions it depends on, and shows the cockpit answer carries the searcher, the source and the comms rows in time order, newest 200.
- AC-A2: A test shows update and delete on `agent_comms` fail, and a second insert with the same `key` adds no row.
- AC-A3: Tests cover every event in A3, the replay case, and the held case.
- AC-A4: Tests cover A5 including the wrong-step case.
- AC-A5: Tests show preflight says no-go on the committed example config, go on a complete fake overlay, and that its output contains none of the overlay's values.
- AC-A6: `python -m pytest -q -p no:cacheprovider nearsite-agent/tests` passes; the dry run still passes.

### WP-B: Nearsite submit through the automated browser (Python)

Closes G4. Nearsite claims: the homes are added first, then the proposal is created with those homes attached, then submitted.

Owns: `nearsite-agent/lib/nearsite_core/browser_submit.py` (new), `nearsite-agent/hooks/live_gate.py`, `nearsite-agent/lib/nearsite_core/tickets.py`, `nearsite-agent/lib/nearsite_core/config.py`, `nearsite-agent/scripts/ns.py`, `nearsite-agent/config/agent-config.json` (new keys under `nearsite` only), `nearsite-agent/skills/nearsite-submit/**`, `nearsite-agent/agents/nearsite-agent.md`, `nearsite-agent/tests/test_browser_submit.py` (new), `nearsite-agent/tests/test_gate.py`.

Must not edit: `harness.py`, `runtime.py`, migrations, the extension, anything outside `nearsite-agent/`.

Background: a hosted automated browser runs a whole task from one written instruction. The live gate sees one tool call, not each click. So an instruction "do not press Save" is not a lock. The design below makes the tool call itself the lock.

Requirements:

- B1: `browser_submit.py` builds a **run spec** for each phase from the existing payloads (`payloads.add_property`, `payloads.proposal`). A run spec is `{ phase, url, goal, output_schema, use_profile: true, profile_id, writes, digest }`. The goal text is deterministic for the same input, lists every field and value to enter, names the one button the run may press at the end, tells the run to stop and report on anything unexpected, and contains no credential. Phases:
  - `look`: opens Add Property and the proposal wizard, reads the field names, types and options, presses nothing that saves, types nothing. `writes: none`.
  - `add_property`: fills Add Property for one home and saves it. `writes: save`.
  - `proposal`: picks the property by its street name, fills the proposal, reads the Review screen, and presses Submit only when every value on Review equals the expected values listed in the goal; otherwise it stops and returns the differences. `writes: submit`.
- B2: `plan(claim, homes, inventory)` returns the ordered runs for a claim: one `add_property` for each home not already in our Nearsite inventory, then the `proposal` run or runs. A proposal run is never ordered before the add-property run of a home it uses.
- B3: Run specs are issued by `ns.py browser-spec`. No file on disk is the authority: the gate rebuilds a `look` from config, and rebuilds a write run from the claim, home and batch in its record, re-runs the checker and reads the approval from `agent_approvals` by batch id. The batch id is a hash of each home's values, so an approval covers exact values. The record and ticket only make a run single use.
- B4: The live gate treats any automated-browser tool call (a hosted run, a raw browser session, or a local browser tool) that targets Nearsite as follows, and audits every decision:
  - a raw browser session to Nearsite: always blocked;
  - a goal the gate cannot rebuild itself to the same digest: blocked;
  - a `look` that matches the rebuilt one: allowed, like any read;
  - an `add_property` or `proposal` spec that matches the rebuilt one: allowed only when the checker passes, the approval is in the table and `live.master` and `live.nearsite_writes` are true, `NEARSITE_AGENT_LIVE=1`, and a valid unused ticket for that action exists; the ticket is consumed when the call is allowed;
  - a record is single use for write phases.
  Existing gate behaviour for other hosts and tools is unchanged.
- B5: `verify_result(spec, result)` checks what the run returned: for `add_property`, that it saved and that the saved values equal the payload; for `proposal`, that `payloads.review_matches` finds no difference and that it submitted. Any difference returns a list of plain-word problems; the caller marks the home as needing a person.
- B6: `ns.py` gains `browser-spec` (issue a spec; write phases refuse without the checker passing) and `browser-verify` (run B5 on a result file). Existing commands are unchanged.
- B7: The `nearsite-submit` skill is rewritten around the run specs: one `look` run after the first sign-in to confirm `references/forms.md`; homes first; approval before any run that types; at most `nearsite.browser_max_concurrent` runs at once; what to do when a run stops. `references/forms.md` says at its top that the field list is not yet confirmed against the live portal.
- B8: `agent-config.json` gains `nearsite.browser_profile_id` (placeholder) and `nearsite.browser_max_concurrent: 2`. Nothing else in the file changes.

Acceptance checks:

- AC-B1: Tests show the same input gives the same goal and digest, a changed value changes the digest, and no goal contains a value that is not in the payload or the config.
- AC-B2: Tests show the order rule in B2, including a home already in inventory.
- AC-B3: Gate tests, with every switch off: a `look` spec passes; `add_property` and `proposal` specs are blocked; an unsigned goal is blocked; a raw session to Nearsite is blocked; a hand-edited record is blocked.
- AC-B4: Gate tests, with the three locks open in a test config: a write spec without a ticket is blocked; with a ticket it passes once and the ticket and the record are spent; the same call again is blocked.
- AC-B5: Tests show `verify_result` passes a matching result and names each difference in a non-matching one.
- AC-B6: `python -m pytest -q -p no:cacheprovider nearsite-agent/tests` passes; the committed config still has every `live.*` switch false and example pricing.

### WP-C: Send all in the browser extension, and telling the agent (JavaScript and TypeScript)

Closes G2 and the map half of G3.

Owns: `nearsite-agent/extension/**`, `components/cockpit/SendAll.tsx`, `lib/agent-graph.ts`, `tests/unit/**` for those, `tests/browser/**` for the cockpit where needed.

Must not edit: Python, SQL, `MapApp.tsx`, the feature keys.

Requirements:

- C1: The extension answers `send-batch` as in section 5. It refuses, with a plain reason, when `tapped` is not true, when there are no items or more than 10, when a URL is not `https` on Furnished Finder or Zillow, or when a draft is empty or longer than 2,000 characters. Nothing opens when it refuses.
- C2: For each item it opens the listing, fills the message box with the draft, and reports `filled`. A page whose box is not found within the wait is reported as not filled and stays open for the person.
- C3: The extension has its own send setting, off by default, changed only on the extension's own options page. With it off, the extension never presses Send and reports `sent: false` for every item. With it on, it presses the site's Send button once per item, reports `sent: true` only when the page shows the message went, and leaves any other tab open for the person.
- C4: The same `batchId` is never worked twice: a repeat gets the first answer.
- C5: The existing `open-listing` path is unchanged and never presses Send, whatever the setting.
- C6: `lib/agent-graph.ts` accepts `person_action` with action `site_message_sent`. After a batch, `SendAll.tsx` posts that event through the existing agent event route for each item the extension reported as sent, then reloads the panel. A failed post shows a plain note and does not hide the result of the send.
- C7: Manifest version becomes 0.2.0. No new host permission. Only the production map origin may talk to the extension.

Acceptance checks:

- AC-C1: Extension tests with a fake `chrome` cover every refusal in C1, the fill, the timeout, the repeat batch, and the reply shape.
- AC-C2: Extension tests show Send is pressed zero times with the setting off, exactly once per item with it on, and never for `open-listing`.
- AC-C3: Unit tests cover the new `person_action` and its rejection cases.
- AC-C4: `npm run typecheck`, `npm run test:unit` and the cockpit browser suites pass.

### WP-D: go-live runbook, final plan, wiring (integrator)

Closes G5.

- D1: `docs/GO-LIVE-RUNBOOK.md`: the trigger phrase, the steps in order, the check after each step, how to undo each step, and what only a person can do.
- D2: New test commands are added to `.github/workflows/ci.yml` and `nearsite-agent/scripts/verify_all.sh`.
- D3: `docs/HANDS-OFF-CLAIMS-FLOW.md`, `README.md` and `.10x/status.md` say what is now built.

## 7. Judge checklist

The judge is a separate agent that wrote none of the code. For each line it answers pass or fail with the evidence.

- J1: Every acceptance check in section 6, by running the tests and reading them. A test that cannot fail does not count.
- J2: DOD-2 by running the commands.
- J3: DOD-3 and R5 by reading the diff of `agent-config.json`.
- J4: R2 by trying to get a Nearsite write, a Send press, or a comms row that claims a send, through with the switches off.
- J5: R3 and R4 by searching the diff and the commit messages.
- J6: R7 by listing who changed which file.
- J7: Migration 003 by reading it for access rules and by loading 001, 002 and 003 in order on a clean database.

## 8. Not in this release, and why

| Item | Why not |
|---|---|
| Applying migrations to the live database | It is the first step of go-live. |
| Setting `MAP_FEATURES`, any `live.*` switch, or any secret | Go-live. |
| Deploying the Slack approval handler | Go-live; it needs the Slack app's signing secret. |
| The first `look` run on the live Nearsite portal | It needs a person to sign in to Nearsite in the automated browser's saved profile first. |
| Changing the map's own match scores to the rubric's weights | It changes ranking the team sees. The owner adopted the rubric on 7 Dec 2026 and asked for this change; it is its own reviewed migration, applied on the owner's word. |
| Road miles for distance (pull request 35) | Separate work. |

## 9. Go-live

Starts only when the owner says **"ready to switch on"**. The procedure is `docs/GO-LIVE-RUNBOOK.md`. One step at a time, each watched before the next.
