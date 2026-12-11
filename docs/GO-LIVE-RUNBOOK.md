---
id: GO-LIVE-RUNBOOK
version: 1
date: 2026-12-04
trigger_phrase: "ready to switch on"
prd: docs/PRD-hands-off-go-live.md
flow: docs/HANDS-OFF-CLAIMS-FLOW.md
rule: one step at a time; check before the next; stop on any failed check
---

# Go-live runbook: the hands-off claims agent

Everything in the flow is built and switched off. This is the procedure that turns it on. It starts only when the owner says **"ready to switch on"**. Until then nothing here is run.

Written so an agent can follow it. Each step has an id, what it needs, what to do, how to check it, and how to undo it.

## How to use this

1. Run the preflight (step S0). It says go or no-go for each step.
2. Work the steps in order. After each one, run its check. If the check fails, undo the step and stop.
3. Do not run two steps at once. Watch each for at least one real claim before the next, unless the owner says otherwise.
4. Ids, numbers and keys are never written here. They live in the private overlay, the hosting settings and the private handoff notes (`.handoff/`, not in git).

## The kill switches (know these first)

| Switch | Where | Effect |
|---|---|---|
| `live.master` set false | the agent's private overlay | The agent does nothing outward. Takes effect on its next action. |
| `NEARSITE_AGENT_LIVE` unset | the agent's environment | Same, and survives a bad overlay. |
| *Search furnished homes* off | on the claim, in the map | The agent hands out no new work for that claim. |
| `MAP_FEATURES` without `cockpit` | Vercel, then redeploy | The cockpit and the search switch disappear from the map. |
| `APPROVALS_HANDLER_LIVE` not `1` | the approval handler's settings | Button presses are answered and not recorded, so no ticket can be issued. |
| Extension send setting off | each searcher's Chrome | The extension fills message boxes and never presses Send. |

## Things only a person can do (get these first)

| id | What | Who | Needed by |
|---|---|---|---|
| P1 | ~~Read the scoring rubric and answer its decisions~~ Done: the owner adopted the rubric on 7 Dec 2026. Two items stay open: the map's own scores (see the list below) and a look into why Nearsite requests close so rarely | Owner | S3 |
| P2 | Sign in to Nearsite once in the automated browser's saved profile, on its setup page. **Not before S8**: until that sign-in exists, no automated run can be signed in to Nearsite, whatever else goes wrong | Owner or William | S8 |
| P3 | Fill the private overlay: real pricing, the approver's Slack id, the outreach number, the proposal contact, the automated-browser profile id | Owner | S3 |
| P4 | Create the Nova Havens Claims Slack app (bot scope chat:write, interactivity on, button address = the handler), invite it to the approval channel, give its signing secret to the handler and its bot token to the agent as `NEARSITE_SLACK_BOT_TOKEN`, and name the channel id in the overlay as `approvals.slack_channel` | Owner | S7 |
| P5 | Size the Quo plan for the number of AI calls, decide on the call-recording notice, and fix the line's time zone | Owner | S5 |
| P6 | Install the extension in each searcher's Chrome and note its id | Each searcher | S6 |
| P7 | Decide whether the older automatic search job in n8n is paused, so it does not work against the per-claim switch | Owner | S3 |
| P8 | Keep funds in the automated browser's wallet (it does not top up by itself) | Owner | S8 |

## Ground rules for the agent's environment

The live gate is a guardrail inside the agent's own session, not a sandbox. These rules are what make it hold. Check them at S3 and keep them.

- **Keys arrive with their step.** A service's key or connection is added to the agent's environment at that service's step and not before (Quo at S4, Slack at S7, the Nearsite sign-in at S8). With a switch off, the agent should hold nothing that could reach that service.
- **`NEARSITE_AGENT_LIVE` is set by a person**, in the environment the agent is started in. The agent cannot set it for itself. Unset, nothing outward passes, whatever a settings file says.
- **The private overlay is not the agent's to write.** Where the runtime allows, keep the file read-only for the user the agent runs as. Preflight notes it when it is writable.
- **The plugin is installed where the agent's user cannot write.** The gate protects its own files by matching tool names and text, which a determined agent can get around (for example with git commands that rewrite files). Install the plugin from a copy that is read-only for the agent's user, not from a writable checkout of this repository. This must hold before S8.
- **Claude Code's own settings are not the agent's to write** (`.claude/settings*.json`, the plugin's manifest and hooks file, `.mcp.json`). Keep them read-only for the agent's user. The hook's `SUPABASE_URL` must be an `https` address.
- **The hook's environment has `SUPABASE_URL` (an `https` address) and `SUPABASE_READ_KEY`** once the Nearsite switches are live, or every write run is denied. Inside the repository that holds the plugin the agent cannot `git pull` or stash; a person does that, or the agent fetches and then merges.
- **Browser tools that drive a person's own Chrome** (claude-in-chrome, browser-use, chrome-devtools) are not given to the agent while `live.nearsite_writes` is on: a click in a Chrome already signed in to Nearsite is not something a ticket can cover.
- **The agent's database user cannot write approvals or the search switch.** Give it no insert, update or delete on `agent_approvals` or `claim_search_switch`. Approvals are written only by the Slack handler; the switch only by the map. Try an insert as the agent's user once: it must fail.

## Steps

### S0. Preflight

- Do: `python3 nearsite-agent/scripts/preflight.py` (add `--json` for a machine). It reads the private overlay from `NEARSITE_AGENT_CONFIG_LOCAL`, which a person sets in the environment the agent is started in; the agent may not point its tools at another settings file, and the live gate blocks a command that tries. Then `bash nearsite-agent/scripts/verify_all.sh`. Then read `/api/health` on production.
- Check: preflight prints go on every line, or names what is missing (names only, never a value). Every check in `verify_all.sh` passes. Production health is `ok` and every feature is false.
- Stop if: preflight says no-go on something the next step needs. Fix what it names first. On the committed settings alone it is no-go by design: the real values are not in the repo.

### S1. Add the database tables

- Needs: nothing from a person.
- Do: apply to the Supabase project, in this order, each as its own migration named after its file:
  1. `nearsite-agent/migrations/001_agent_approvals_and_outreach_channels.sql`
  2. `nearsite-agent/migrations/002_harness_state.sql`
  3. `nearsite-agent/migrations/003_comms_and_assignments.sql`
  4. `supabase/migrations/20261127_agent_graph.sql`
  5. `supabase/migrations/20261201_map_agent_cockpit.sql`
  6. `supabase/migrations/20261202_claim_search_switch.sql`
- Check: the agent tables exist and are empty; the functions `map_agent_cockpit` and the two `map_search_switch_*` functions exist; `anon` cannot read any agent table directly; the map still answers `/api/health` and `/api/claims/active` as before. Run the read-only parts of `tests/sql/search-switch-rollback.sql`.
- Undo: each migration's header lists what to drop. Drop in reverse order. Nothing reads these tables until S2.
- Not in this list: `supabase/migrations/20261211_ff_enrich.sql` (Furnished Finder details agent). It is applied with its own dry run, not at go-live, and only on the owner's yes.
- Note: all six are additive. No existing table or function is changed.

### S2. Turn on the cockpit in the map

- Needs: S1.
- Do: on a Preview deployment first, set `MAP_FEATURES` to name both `agentGraph` and `cockpit` (`cockpit` must be named; `all` leaves it off), together with the features the team already agreed to use. `agentGraph` is the agent's step on each home, where a person ticks or drops a home; the route that records a person's action answers when either of the two is on. Open the Preview, open a claim, check the search switch and the panel. Then set the same on Production and redeploy.
- Check: `/api/health` shows `agentGraph: true` and `cockpit: true`. A claim shows the switch, off. Turning it on asks once, then shows who turned it on. The claims drawer marks claims whose search is off. A home in the panel shows the agent's step.
- Undo: remove `cockpit` and `agentGraph` from `MAP_FEATURES` and redeploy.

### S3. Start the agent, reading only

- Needs: S2, P1, P3, P7.
- Do: give the agent a place to run on a schedule (a session with the `nearsite-agent` plugin, the private overlay, and a database connection for its state). In the overlay set `live.master` and `live.supabase_writes` true and leave every other `live.*` false. Set `NEARSITE_AGENT_LIVE=1` in that environment. Turn on *Search furnished homes* for one test claim only.
- Check: the test claim gets ranked homes in the cockpit, up to 20, ours first. Claims with the switch off show "waiting for the switch". The comms log shows the assignment. No text, call, post or submit happened: the comms log shows each as held, and the gate's audit file shows no outward call allowed. The ground rules above hold: an insert into `agent_approvals` as the agent's database user fails.
- Undo: `live.master` false.

### S4. Texts from William's line

- Needs: S3.
- Do: `live.quo_texts` true in the overlay.
- Check: one landlord on the test claim gets one text, inside the allowed hours, on one thread. The comms log shows it as sent. A reply appears in the log and moves the home on. STOP is honoured.
- Undo: `live.quo_texts` false. Held texts stay held.

### S5. AI calls, only to landlords who agreed

- Needs: S4, P5.
- Do: `live.quo_calls` true.
- Check: a call is placed only for a landlord whose reply agreed to a call. The call's result lands in the comms log. The monthly call budget in config is respected.
- Undo: `live.quo_calls` false.

### S6. Send all for listing-site messages

- Needs: S2, P6.
- Do: set the extension's id in the map's settings (`NEXT_PUBLIC_NH_EXTENSION_ID`) and redeploy. Each searcher checks once, signed in, that the message box and the Send button are found on Furnished Finder and Zillow; adjust the selectors in the extension if not. Leave the extension's send setting off for the first batches (its options page; off is the default): it fills, the person presses Send on the listing and then **I sent it** on that home in the cockpit. Turn the setting on per searcher once the fill has been right for several batches.
- Check: Send all opens each listing with the draft filled. After **I sent it**, or with the setting on after the extension's own Send, the home moves to "messaged" with a line in the comms log, once. A second tap never sends the same message to the same home again.
- Undo: extension send setting off, or remove the extension id and redeploy.

### S7. The Slack approval card

- Needs: S3, P4.
- Do: deploy `nearsite-agent/handlers/slack-approvals` as an edge function **with the platform's own sign-in check (JWT verification) turned off**. Slack sends no Supabase sign-in with a button press, so with the default left on every press is turned away with a 401 before the handler runs. The handler does its own check: it verifies Slack's signature on every request. Set its settings: the Slack signing secret, the approver list, the required approvers, and `APPROVALS_HANDLER_LIVE=1`. Point the Slack app's button address at it. Set `live.slack_posts` true in the overlay. The card is posted by `ns.py slack-post` as that same app (bot token in `NEARSITE_SLACK_BOT_TOKEN`, channel in `approvals.slack_channel`): Slack sends a press only to the app that posted the card, so a card posted any other way can't be approved.
- Check: a request with no Slack signature gets the handler's own "bad signature" answer (401 from the handler, not from the platform). The card for the test claim appears in the approvals channel. William's press is recorded once in `agent_approvals`. A press from anyone else is refused. The cockpit shows the approval.
- Undo: `APPROVALS_HANDLER_LIVE` to anything but `1`; `live.slack_posts` false.

### S8. Submitting

- Needs: S7, P2, P8.
- Do, in this order:
  1. Issue and run one `look` run (`ns.py browser-spec --phase look`) on the Nearsite portal. It reads the forms and saves nothing. Compare what it returns with `nearsite-agent/skills/nearsite-submit/references/forms.md`. A person confirms the field list or corrects the file. No run that types goes ahead before that.
  2. Set `live.nearsite_writes` true.
  3. For one approved test claim, plan the runs (`ns.py browser-plan`): one `add_property` per home not yet in our Nearsite inventory, then one `proposal` per home. Homes always go first.
  4. For each run in order: its one-time ticket (`ns.py issue-ticket`) and its run spec (`ns.py browser-spec --phase add_property` or `proposal`), each given the approval's batch id and the card's items file (`--batch-items card.json`, the output kept from `ns.py slack-card`, which prints the batch id). Both exist only after the checker passes and William has approved those exact values; the gate rebuilds the run and reads the approval itself. The hook's environment needs `SUPABASE_URL` and `SUPABASE_READ_KEY` for that read. Run it, then check what came back with `ns.py browser-verify` before the next run. Photos are added by a person; a run uploads no files.
  5. For company claims, set `live.email_send` true and send one on the company's template.
- Check: the homes are in our Nearsite inventory. The proposal on Nearsite matches what William approved, to the dollar (`ns.py browser-verify` passes). The ticket and the run's record are spent. The comms log shows the submit. The same run sent again is blocked, and so is any instruction the gate cannot build itself.
- If a run stops or does not match: do not run it again. A person looks at Nearsite first. The submit skill says what to do in each case.
- Undo: `live.nearsite_writes` and `live.email_send` false. A proposal already submitted is withdrawn by a person on Nearsite.

## After go-live

- Watch the agent's audit file and the comms log daily for the first week.
- `live.monday_writes` and `live.n8n_changes` stay false. This build does not write to Monday.
- Any change to who approves is a settings change in the overlay and the handler, never a code change.

## Not part of this runbook

- Changing the map's own match scores to the rubric's weights. The owner asked for it on 7 Dec 2026. It is its own migration, written and reviewed first, and applied to the live database only on the owner's word.
- Road miles for distance (pull request 35).
