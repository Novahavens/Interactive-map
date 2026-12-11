# Hands-off claims flow

What the claims agent and the map cockpit do for a claim, in order. This is the agreed flow; each decision carries its date. **Every outward step is switched off** until the owner turns it on, one switch at a time.

The goal: take searching out of the account managers' job. Every claim gets accurate, ranked options that are ready to submit, and people only click to move it forward.

## The flow

1. **A claim comes in.** Two kinds, treated alike: Nearsite requests, and company claims that arrive by email or the website form. Each keeps a label for where it came from.
2. **A person turns on the search.** Nothing is searched and no landlord is contacted for a claim until someone turns on *Search furnished homes* on that claim in the map, or for several claims at once. Off is the starting state. Turning it off again pauses the agent on that claim. *(William, 1 Dec 2026.)*
3. **Our homes first.** The agent matches the claim against our own property database and ranks the homes. A claim gets up to 10 options. The search widens in steps of 5 miles (5, 10, 15, then 20) and never goes past 20 miles.
4. **Then outside listings.** If our database cannot fill the 10, the search extends to Furnished Finder only. Zillow, Trulia, Airbnb and VRBO are not searched automatically. Since 11 Dec 2026, Zillow is off for searches a person runs too; an account manager may still add one of those by hand. Every home says where it came from, and an outside home shows its site's logo.
5. **Ranking.** Every home gets a score out of 100: distance to the loss address first, then the right size, then how soon it can be sent, availability, the family's needs, and margin last. The weights come from our own history of closed claims, not from opinion. See [scoring-rubric.md](scoring-rubric.md). *(William, 1 Dec 2026.)*
6. **Text first.** The landlord gets a text from William's Quo line, inside quiet hours, one thread per landlord, and STOP is respected. A listing with no phone number anywhere gets a message on the listing site instead, sent from a signed-in account with one press by a person. *(Number: 2 Dec 2026.)*
7. **Consent, then the AI call.** A landlord who replies with a number, or with a clear yes, has agreed to a call. Only then does Sona, Quo's AI caller, ring to confirm dates, pets, rent and the address. A landlord who does not want a call carries on by text.
8. **The cockpit.** The map shows, for the open claim: the search switch, the homes the agent assigned, where each landlord is on the contact ladder, the comms log (every text, site message, reply and call) and where the approval stands. The team works in the map only.
9. **Check.** Just before approval, a checker re-reads each option against the request: dates, bedrooms, pets, budget, and that the landlord confirmed recently.
10. **William approves.** In Slack. He is the only approver. *(2 Dec 2026; before that, two approvers.)* The list of approvers is a setting, not code.
11. **Submit.**
    - **Nearsite claims:** the homes are added on Nearsite first, then the proposal is created with those homes attached, then submitted. This runs in an automated browser (TinyFish) under a saved sign-in, because Nearsite offers us no API.
    - **Company claims:** an email on the company's template.

    Nothing is submitted without the approval and a one-time ticket.

## What a person still does

- Turns on the search for a claim.
- Presses *Send all* for listing-site messages.
- Picks up verified homes, calls where needed, and closes.
- William approves.

## Switches

| Switch | Where | What it gates |
|---|---|---|
| `cockpit` | `MAP_FEATURES` on the map | The search switch and the cockpit panel. Must be named: `all` leaves it off. |
| *Search furnished homes* | On each claim, in the map | Whether the agent may search and contact landlords for that claim. |
| `require_search_switch` | Agent config | Makes the agent obey the per-claim switch. On by default; a switch it cannot read counts as off. |
| `live.master` and one switch per outward step | Agent config | Texts, calls, Slack posts, Nearsite writes, email. All off. Each also needs `NEARSITE_AGENT_LIVE=1`. |
| `scoring.model` | Agent config | `evidence-v2` (the rubric) or `v1` (the first hand-set weights). |

## Not live yet

Everything in the flow is built and switched off. What is left is switching on, and a few things only a person can do.

- None of the new database migrations is applied: the agent's three (approvals, state, comms log and assignments), `20261127_agent_graph.sql`, `20261201_map_agent_cockpit.sql` and `20261202_claim_search_switch.sql`.
- The owner adopted the scoring rubric on 7 Dec 2026, so it no longer holds the agent off. The agent still stays off until go-live.
- The Nearsite submit through TinyFish is built and has not run on the real portal. It needs one sign-in to Nearsite saved in the automated browser, then one look-only run to confirm the forms.
- The Slack approval handler is built and tested, and not deployed.
- *Send all* is in the bundled browser extension. The extension is not installed for the team yet, and the message boxes on each listing site have not been checked in a signed-in Chrome. Its own send setting starts off: it fills, a person presses Send.
- The real pricing, the approver's Slack id, the outreach number and the proposal contact live in a private settings file that still has to be filled.

## Going live, in order

The procedure, with a check and an undo for every step, is [GO-LIVE-RUNBOOK.md](GO-LIVE-RUNBOOK.md). It starts only when the owner says **"ready to switch on"**. One step at a time, each watched before the next.

0. Preflight: go or no-go.
1. Add the database tables.
2. Turn on `agentGraph` and `cockpit` on a Preview, then for the team.
3. Start the agent, reading only, and only for claims whose search switch is on.
4. Turn on texts from William's line.
5. Turn on Sona calls, only to landlords who agreed.
6. Turn on *Send all* for listing-site messages.
7. Turn on the Slack approval card.
8. Submitting: one look-only run on Nearsite, then homes first, then the proposal.
