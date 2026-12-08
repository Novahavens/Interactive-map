# 🧠 Claims agent and cockpit (switched off)

[← README](../../README.md) · [All documentation](../README.md)

The agent takes a claim from request to submit. The map is its cockpit. Nothing goes outward until each owner switch is turned on, one at a time.

## The flow

| # | Step | Who |
|---|---|---|
| 1 | A claim comes in (Nearsite or company) | Intake |
| 2 | **Someone turns on *Search furnished homes*** | Person, in the map |
| 3 | Our homes are matched and ranked first | Agent |
| 4 | Furnished Finder and Zillow, if ours can't fill up to 20 options | Agent |
| 5 | Each home gets a score out of 100 | Agent ([how](ranking.md)) |
| 6 | A text from William's Quo line, inside quiet hours, one thread per landlord. STOP is respected | Agent. Texts off until go-live |
| 7 | A landlord who gives a number or a clear yes has agreed to a call. Only then does Sona (Quo's AI caller) confirm dates, pets, rent and the address | Agent. Calls off until go-live |
| 8 | Listing-site messages for homes with no number, sent with *Send all* from a signed-in account | Person |
| 9 | A checker re-reads each option against the request: dates, bedrooms, pets, budget, and that the landlord confirmed recently | Checker agent |
| 10 | William approves in Slack. He is the only approver | William |
| 11 | Submit. Nearsite claims through TinyFish: homes first, then the proposal. Company claims by email | Agent, after approval and ticket |

Nothing is submitted without the approval and a one-time ticket.

## What the cockpit shows for one claim

- **Search furnished homes**: the claim's switch, and who turned it on and when.
- **Assigned homes**, in the agent's own order, each with a status (*Suggested*, *Assigned*, *Site message ready*, *Texted, waiting*, *Replied*, *Replied with number*, *Called, checking*, *Verified by call*, *Ready to approve*, *Submitted*, *Declined*, *Dropped*, *Needs you*) and a contact ladder: text, reply with a number, call, verified.
- **What is known about each home**: its rank, bedrooms and bathrooms, distance, the rate to the family per day and its match score out of 100 on the row. The selected home also lists pets, availability and the owner's monthly rent. Each is shown only when the agent holds it; nothing is guessed. No landlord name, email, full number, notes or margin reaches the map.
- **Drop this home**, on a home marked *Needs you*, and only while the agent's own panel (`agentGraph`) is on. It records the same drop that panel does. With only `cockpit` on it is not shown.
- **Send all**, for the site messages that are ready. Shows what was left out and why. The extension opens each listing and fills the draft. Its own send setting is off to begin with, so a person presses Send and then marks the home as sent; with the setting on, the extension presses Send once per listing.
- **Comms log**: every text, site message, reply, call, note and approval, newest last. Each line carries the logo of the service it ran on (Quo, Furnished Finder, Zillow).
- **Approval**: the homes that passed the checker, each with its rate per day, and where William's approval stands for the claim.

<p align="center">
  <img alt="Claims drawer and list with the search switch and option counts" src="../screenshots/claims-drawer.jpg" width="100%">
</p>

## The search switch

- Each claim has its own switch, off to begin with. While it is off, the agent searches nothing and texts no landlord for that claim.
- **Off, or unreadable, counts as off.** The agent reads the switch each time it starts or resumes a claim.
- Turning it on records who did it and when. **The agent never writes the switch.**
- Each change adds one line to the claim's comms log.

## The agent's safety locks

- Every outward step (Quo texts and calls, Slack posts, Nearsite saves, emails, Monday and Supabase writes) needs **three locks**: `live.master`, its own switch, and `NEARSITE_AGENT_LIVE=1`. All are off.
- The committed config holds **example** pricing and placeholder people. Real values live in a private overlay that is never committed. While pricing is marked as example, the checker refuses every outreach, call and submit.
- The live gate is a guardrail, not a sandbox. Real credentials should only go to the agent's environment once its switch is on.

Full detail: [`nearsite-agent/README.md`](../../nearsite-agent/README.md) and [docs/HANDS-OFF-CLAIMS-FLOW.md](../HANDS-OFF-CLAIMS-FLOW.md).

## Going live, in order

The full procedure, with a check and an undo for every step, is [docs/GO-LIVE-RUNBOOK.md](../GO-LIVE-RUNBOOK.md). It starts only when the owner says **"ready to switch on"**. One step at a time, each one watched before the next.

0. Preflight: `python3 nearsite-agent/scripts/preflight.py` says go or no-go.
1. Apply the six database migrations.
2. Turn on `agentGraph` and `cockpit` on a Preview, then for the team.
3. Start the agent, reading only, and only for claims whose switch is on.
4. Turn on texts from William's line.
5. Turn on Sona calls, only to landlords who agreed.
6. Turn on *Send all* for listing-site messages (extension installed, fill only at first).
7. Turn on the Slack approval card.
8. Submitting: one look-only run on Nearsite, then homes first, then the proposal.
