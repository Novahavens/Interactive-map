# Where we are, and what we are waiting on before go-live

**Last checked: 8 Dec 2026.** Read this first if you are picking the project up. It says what is live, what is built but switched off, and exactly what has to happen before the hands-off claims tool goes live.

- How to switch things on, step by step: [GO-LIVE-RUNBOOK.md](GO-LIVE-RUNBOOK.md) (steps S0 to S8, items only a person can do P1 to P8).
- What the tool does: [HANDS-OFF-CLAIMS-FLOW.md](HANDS-OFF-CLAIMS-FLOW.md) and [PRD-hands-off-go-live.md](PRD-hands-off-go-live.md).
- Working rules and past decisions: [`CLAUDE.md`](../CLAUDE.md).

> Nothing below goes live without the owner's word. Two phrases start work: **"go on the test lane"** (set up the private test copy, after team hours) and **"ready to switch on"** (go-live on the real boards, following the runbook).

---

## 1. In one paragraph

The map is live and the team uses it every day. The hands-off claims tool is fully built, tested in CI and switched off. It covers the per-claim search switch, ranking, landlord texts and AI calls, Send all, the cockpit, the Slack approval and the Nearsite submit. The next step is a **test lane**: a private copy where the owner and the approver try every feature end to end without touching live boards, real landlords or the team. Before that test can run in full, we are waiting on **three answers from the approver** and **a few account jobs for the owner** (section 4).

---

## 2. What is live today

| Part | State | Notes |
|---|---|---|
| The map (claims drawer, pins, property panel, Add to claim, Send summary, Edit listing) | ✅ Live | `main` deploys to production |
| Quo call and text, contact history, Last Contact Date | ✅ Live | |
| Home scores in the database follow the [scoring rubric](scoring-rubric.md) | ✅ Live since 7 Dec 2026 | The rubric's five decisions were approved on 8 Dec 2026 |
| Old n8n automation: claim intake and the automatic outside search (job 14 / 14b) | ✅ Live | Not part of this repo. Tightened on 8 Dec 2026, see section 5 |

## 3. Built and switched off

| Part | Where | What it still needs |
|---|---|---|
| Cockpit and *Search furnished homes* switch (`cockpit`) | `components/cockpit/`, `lib/cockpit.ts` | Its migrations (runbook S1) and `MAP_FEATURES` naming `cockpit` (S2) |
| Claims agent (engine, checker, safety gate) | `nearsite-agent/` | The six migrations (S1); the private settings complete (section 4) |
| Landlord texts and AI calls from the approver's Quo line | `nearsite-agent/` | The Quo line settings (section 4) |
| Send all (fills listing-site messages; a person presses Send) | `nearsite-agent/extension/` | Installed in each searcher's Chrome (S6). A test copy that also works on the private test map has been made for the owner |
| Slack approval card, posted as the *Nova Havens Claims* app | `nearsite-agent/handlers/slack-approvals/`, `scripts/slack_post.py` ([#52](https://github.com/Novahavens/Interactive-map/pull/52)) | The Slack app created and added to the test channel (section 4) |
| Nearsite submit through TinyFish, homes first, then the proposal | `nearsite-agent/lib/nearsite_core/browser_submit.py` | A look-only run on the real Nearsite (section 4) |
| Nearsite robot can sign itself back in, Nearsite only | `hooks/live_gate.py`, `browser_submit.py` ([#51](https://github.com/Novahavens/Interactive-map/pull/51), merged 8 Dec) | The password-store entry's id in the private settings |

**Database:** six migrations are written and **not applied** (`20261127_agent_graph`, `20261201_map_agent_cockpit`, `20261202_claim_search_switch`, agent `001` to `003`). They only add things, and nothing live reads them. Details: [README, Database status](../README.md#-database-status).

---

## 4. What we are waiting on

### 4a. Answers from the approver (William)

He has been asked in Slack and reminded on 8 Dec. No answer yet.

| # | Question | Why it blocks | Goes into |
|---|---|---|---|
| 1 | **Pricing**: the real pricing for proposals | The preflight fails while the committed example pricing is in use | Private settings (`pricing`) |
| 2 | **Proposal contact**: the name and phone that go on Nearsite proposals | The preflight fails without it | Private settings (`nearsite.proposal_contact`) |
| 3 | **Quo line**: set the time zone to the team's (it is set to another country's), turn on the "this call may be recorded" notice, and confirm the AI-call allowance for the plan | Texts must go out inside allowed hours, and AI calls need the notice and enough allowance | The Quo line's own settings (only the owner or a Quo admin can change them) |

Preflight today, with the private settings in place: **NO-GO, 2 of 9 checks need work** (items 1 and 2 above). Run it with `python3 nearsite-agent/scripts/preflight.py`.

### 4b. Owner jobs (accounts only a person can touch)

| Job | Status | Runbook |
|---|---|---|
| Rubric approved | ✅ Done 8 Dec | P1 |
| Nearsite sign-in saved in the TinyFish profile | ✅ Done 8 Dec (checked: the dashboard opens signed in) | P2 |
| Store the shared Nearsite login in TinyFish's password store and pass on its id, so the robot can sign back in | ⏳ Waiting | P2 |
| Slack: add the approver and the *Nova Havens Claims* app to the private test channel, create and install the app from its manifest, give the signing secret and bot token to their settings pages | ⏳ Waiting. The channel exists with only the owner in it. An automated browser can do the Slack steps once the owner saves a Slack sign-in for it | P4 |
| TinyFish wallet: top up and turn on automatic top-up | ⏳ Waiting. The balance is low and does not top up by itself | P8 |
| Install the Send all test copy in Chrome | ⏳ Waiting | P6 |
| Decide what happens to the old automatic outside search (job 14) when the new tool takes over | ⏳ Open. Tightened for now (section 5) | P7 |

### 4c. Then the test lane (on "go on the test lane", after team hours)

1. Copy the Monday boards into a test workspace and check the column ids match.
2. A private Vercel Preview of `main` pointed at the test boards, with `MAP_FEATURES` naming `cockpit` and `agentGraph`. Production unchanged.
3. Apply the six migrations (runbook S1) and check the live map still answers as before.
4. Three or four test claims with made-up family names. The test "landlords" are our own phone numbers.
5. Point the agent at the test boards; the Slack card goes to the private test channel; Send all with its send setting off.
6. Try every off switch once.
7. Feature-by-feature test with the owner and the approver, then a team round. Then go-live on the real boards, one runbook step at a time, with the first real Nearsite submit watched by the approver.

---

## 5. Change on 8 Dec 2026: the automatic outside search

The old n8n job adds up to five outside homes to a live claim when our own database has fewer than three strong homes near it. Team feedback was that it added Zillow homes we could not act on: no landlord contact, some not for rent, apartment-building pages, and homes too far away.

**What changed (live, in the database function the job calls, `auto_options_choose`):**

- Only homes whose landlord we can reach are added. Today that means Furnished Finder only. Zillow stays in *Find homes* for a person to add by hand. Airbnb is not part of the automatic search.
- Apartment-building pages and room-only listings are skipped.
- Nothing known to be more than 10 miles away is added. Closer homes come first, and Furnished Finder comes first.
- When nothing fits, the note on the claim gives the real reason.

**Why the outside search stays on:** it only runs when our own database falls short. Without it, searchers start those claims from almost nothing.

**How to tell where an option came from on the board:**

- Our database: named by address with miles (for example "12 Oak St – 4.2 mi"), has a score, and links to our Property Database.
- Internet search: the name ends in "· Furnished Finder", the *Why* column says "Outside search … Added automatically", and the link opens the listing.

**Settings** (Supabase `nearsite_config`, key `auto_options`; each can be turned back without a code change): `require_contact`, `max_mi`, `prefer_source`.

**Still open:**

- Furnished Finder homes have no map location stored, so they show no miles and can't be sorted or capped by distance yet. Next fix, on the owner's word.
- Zillow options that were added automatically before the change are being removed from open claims after team hours on 8 Dec. Options added by hand are never touched.
- This function lives only in the database, not in this repo, like the rest of the n8n side.

---

## 6. Keep this page current

Update the date at the top and the tables in section 4 whenever an item moves. When everything in section 4 is done and the test lane has passed, this page hands over to the [go-live runbook](GO-LIVE-RUNBOOK.md).
