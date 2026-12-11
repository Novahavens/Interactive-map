# Pipeline reference

## Claim stages (Monday groups on the All Claims board 18441658213)
new → sourcing → outreach → verifying → ready → submitted → won | lost.
Allowed moves are in `lib/nearsite_core/state.py` (`CLAIM_MOVES`). A claim can step back (verifying → sourcing) when every home drops.

## Search furnished homes (the switch on each claim)
Off by default. Until a person turns it on in the map, a claim is on hold (`waiting_for_switch`) at whatever stage it is in: nothing is searched, no landlord is contacted, nothing is submitted. On, it runs to the approval step. Config `require_search_switch` (default true); table `claim_search_switch` (read-only for the agent). A switch that can't be read is off.

## Home statuses (chips in the map's claim panel)
suggested → accepted | declined → messaged → answers_in → ok_to_call → called → verified → ready → submitted.
Any step can go to `dropped` or `needs_person`. Allowed moves: `HOME_MOVES`.

## Sources of claims
- Nearsite: workflow "Nearsite · 00" polls the portal into `nearsite_claims`.
- Website form: JotForm → "Website Intake v4" → Claim Process.
- Email: adjusters at CRS, Example Insurance and others; each company has its own option template.
All land in one place (the unified `all_claims` view, migration 001) and on the Monday All Claims board, with a Source column and views for Nearsite and Other.

## Sourcing defaults (config `sourcing`)
target 10 homes; internal is enough when 5 homes score 70+ with no blockers. Search radius 5, then 10, 15 and 20 miles, never past 20. Our database first, then Furnished Finder only. Zillow, Trulia, Airbnb and VRBO are not used in automated search; an account manager may add one by hand. Every home says where it came from.

## Pricing (config `pricing`, from the Master Markup Calculator)
Monthly markup target and floor come from config `pricing` (real values in the private overlay; under the floor needs management). Nearsite takes 6% platform + the request's referral fee (usually 10%), so a Nearsite quote is (owner rent + markup target) ÷ 0.84, capped at the budget. Per-day rate = monthly ÷ 30.

## Who approves
Nearsite submits: William, in Slack (config `approvals.nearsite_required`; the owner, 2 Dec 2026). Email options: a person sends the draft.

## Quo
From +15550100000 (the shared Quo inbox). Sona text conversations and calls use automation credits: 1,000 a month, a call is 50, keep 100 in reserve. That's about 18 calls a month on the current plan.
