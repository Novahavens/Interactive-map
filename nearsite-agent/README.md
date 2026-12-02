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
| `lib/nearsite_core/` | engine: pricing, scoring (evidence rubric in `rubric.py`, see `docs/scoring-rubric.md`), checker, payloads, templates, messages, slack_card, state, tickets, config, search_switch |
| `scripts/ns.py` | JSON CLI the skills call |
| `scripts/dry_run.py` | offline end-to-end run on fixtures |
| `fixtures/claims.json` | fictional requests 90001-90003 + synthetic landlord answers (no real client data) |
| `tests/` | pytest suite (engine, gate, harness, LangGraph runtime, router, search switch; Postgres tests run when `NEARSITE_TEST_PG` is set) |
| `migrations/001_*.sql`, `002_harness_state.sql` | NOT applied (approvals, outreach channels, harness state, inbox read by the map) |
| `extension/` | MV3 messenger bridge, unpublished, selectors unverified |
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

## Live gate

Allowed only when `live.master`, `live.<switch>` and env `NEARSITE_AGENT_LIVE=1` are all set. Nearsite submit / add-property save and email send also consume a one-time ticket from `ns.py issue-ticket` (re-runs the checker; in live mode reads approvals only from `agent_approvals`, keeping a row only when its person is in `approvals.nearsite_required` and its Slack user matches that approver's). Always blocked: edits to config/hook/tickets, writes to approvals tables, pressing Send in listing messengers. Decisions log to `~/.nearsite-agent/audit.jsonl`. Fails closed on any error.

The gate is a guardrail inside Claude Code, not a sandbox: it matches tool names and text. Real credentials for Quo, Slack and Nearsite should only be given to the agent's environment when its switch is on.
