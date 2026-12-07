# 🤖 TinyFish (Nearsite submit)

[← README](../../README.md) · [All documentation](../README.md)

**TinyFish is the browser-automation service that does the Nearsite submit. The step is built and switched off. It has not yet run on the real Nearsite.** The map does not call it; the claims agent does, after approval.

## Why it's needed

Nearsite offers us no API. A submit has to be done on Nearsite's own screens. TinyFish runs those steps in an automated browser, under one saved sign-in to Nearsite.

## What it does

1. Adds each approved home to our Nearsite inventory. Homes always go first.
2. Creates the proposal with those homes attached.
3. Compares Nearsite's Review step with what William approved, to the dollar, and submits only when every value is equal.

Company claims don't use TinyFish. They go out by email, on the company's template.

## How it is kept safe

An automated browser runs a whole task from one written instruction, and nobody can stop it between two clicks. So the instruction is never written by the agent as it goes:

- Our own code writes each instruction (a **run spec**, `ns.py browser-spec`). There are three kinds: `look` (reads the forms, saves nothing), `add_property` and `proposal`.
- The live gate lets the browser reach Nearsite **only** with an instruction it can build itself. It rebuilds the instruction from the settings (a look) or from the claim and home it was issued for (a write), re-runs the checker, and reads William's approval from the approvals table itself. It trusts no approval, record or ticket file the agent could have written. Change one character and the run is blocked. A raw browser session aimed at Nearsite is always blocked.
- William's approval covers the exact values on the card: the batch id is a hash of each home's values, so a changed price needs a new approval.
- A run that saves or submits also needs every gate below. Its ticket and its record make it single use: a run goes once, and a second go needs a new ticket and a new approval. These files sit in the agent's state folder, so a person looks at Nearsite before any retry (the submit skill says how).
- This is a guardrail inside Claude Code, not a sandbox. The real lock is that the Nearsite sign-in is only saved when the owner chooses, at step S8 of the runbook.
- After each run, `ns.py browser-verify` compares what came back with what was expected and names every difference.

| Gate | Where | Today |
|---|---|---|
| `live.master` and `live.nearsite_writes` | Agent config | Off |
| `NEARSITE_AGENT_LIVE=1` | Environment | Not set |
| William's Approve in Slack | Slack approval card (built, not deployed) | Not given |
| One-time ticket, valid 120 minutes | `ns.py issue-ticket` re-runs the checker first | Not issued |
| Run spec the gate can rebuild | `ns.py browser-spec` re-runs the checker first | Not issued |

## What is still needed before it can run

- **One saved Nearsite sign-in.** A person signs in once on TinyFish's own setup page. Passwords are never typed in chat or put in a file.
- **One look-only run.** It reads the real forms. Until it has been compared with the agent's field list (`nearsite-agent/skills/nearsite-submit/references/forms.md`), that list is unconfirmed and no run that types goes ahead.
- **Photos** are added by a person for now. A run uploads no files.

Full detail: [`nearsite-agent/README.md`](../../nearsite-agent/README.md).
