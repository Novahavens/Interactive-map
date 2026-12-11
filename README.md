<div align="center">

# 🗺️ Nova Havens · Property Map

**Find temporary housing near a family's damaged home, shortlist it on the claim, and send it to the relocation specialist. All in one screen.**

[![Live app](https://img.shields.io/badge/live-nova--havens--map.vercel.app-000000?logo=vercel&logoColor=white)](https://nova-havens-map.vercel.app)
[![Next.js](https://img.shields.io/badge/Next.js-15-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org)
[![React](https://img.shields.io/badge/React-19-149ECA?logo=react&logoColor=white)](https://react.dev)
[![shadcn/ui](https://img.shields.io/badge/shadcn%2Fui-Radix%20%2B%20cmdk-000000?logo=shadcnui&logoColor=white)](https://ui.shadcn.com)
[![Supabase](https://img.shields.io/badge/Supabase-PostGIS-3ECF8E?logo=supabase&logoColor=white)](https://supabase.com/dashboard/project/nmandvqfuwvqxeabptjd)
[![monday.com](https://img.shields.io/badge/monday.com-system%20of%20record-FF3D57?logo=mondaydotcom&logoColor=white)](https://novahavens-company.monday.com/boards/18415735059)
[![Google Maps](https://img.shields.io/badge/Google%20Maps-JS%20%2B%20Places%20(New)-4285F4?logo=googlemaps&logoColor=white)](https://developers.google.com/maps/documentation/javascript)

[**Open the map**](https://nova-havens-map.vercel.app) · [Start here](#-start-here) · [▶ Tutorial](https://nova-havens-map.vercel.app/video/property-map-tutorial.mp4) · [Status](#-status-board) · [Map tour](#-map-tour-every-function) · [Quo](#-quo-calls-texts-and-the-contact-log) · [External searches](#-outside-homes-and-phone-numbers) · [TinyFish](#-tinyfish-nearsite-submit) · [Claim assignment](#-who-works-which-claim) · [Run it locally](#-run-it-locally) · [Deploy](#-deploying) · [Troubleshooting](#-troubleshooting)

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/hero-dark.jpg">
  <img alt="The property map: active claim in the header, loss-centred radius with priced pins, results list on the left and the property panel with fit checks and move-in total on the right" src="docs/screenshots/hero-light.jpg" width="100%">
</picture>

<sub>All screenshots use fictional demo claims and properties.</sub>

<br>

<a href="https://nova-havens-map.vercel.app/video/property-map-tutorial.mp4"><img alt="Watch the tutorial: every function of the map in about two minutes" src="docs/video/tutorial-poster.jpg" width="72%"></a>

<sub>▶ <b><a href="https://nova-havens-map.vercel.app/video/property-map-tutorial.mp4">Watch the tutorial</a></b> (2 min 14 s, narrated with captions) · every function, one claim start to finish · <a href="video-tutorial/">how it was made</a> · older <a href="https://nova-havens-map.vercel.app/video/property-map-launch.mp4">77 s launch video</a></sub>

</div>

---

> [!IMPORTANT]
> **`main` deploys to production.** Anything marked *switched off* is in the code but does nothing on the live map until its switch is named in Vercel. The retired AI Studio prototype lives in [`legacy/`](legacy/).

---

## 🚦 Start here

For a person or an AI agent picking this repo up cold. Read this section first; it tells you what is live, what to read, where each part lives and what you may not do.

### What this repo is

One Next.js app (the **property map**) plus one Python plugin (the **claims agent**, in `nearsite-agent/`). Together they take a housing claim from arrival to a submitted option. The map is live. The claims agent is built and switched off.

### Where things stand (8 Dec 2026)

> **Current status and what we are waiting on before go-live: [docs/STATUS-BEFORE-GO-LIVE.md](docs/STATUS-BEFORE-GO-LIVE.md).** Keep that page current; it is the hand-off point.

- **Live:** the map, Quo call and text, claim intake, and the home scoring in the database (the rubric, applied 7 Dec 2026; its five decisions approved 8 Dec 2026).
- **Built and off:** the housing-agent features, the cockpit, the claims agent, landlord texts and AI calls, Send all, the Slack approval, the Nearsite submit.
- **Not applied:** six database migrations for the agent and the cockpit ([Database status](#-database-status)).
- **Waiting on:** three answers from the approver (pricing, proposal contact, Quo line settings) and a few account jobs for the owner. Then a private **test lane** on the owner's word **"go on the test lane"**.
- **Go-live** starts only when the owner says **"ready to switch on"**, and then follows [docs/GO-LIVE-RUNBOOK.md](docs/GO-LIVE-RUNBOOK.md) one step at a time.

### Read in this order

| # | File | What it gives you |
|---|---|---|
| 1 | [`CLAUDE.md`](CLAUDE.md) (same text in [`AGENTS.md`](AGENTS.md)) | The working rules and every past decision with its reason |
| 2 | [`docs/STATUS-BEFORE-GO-LIVE.md`](docs/STATUS-BEFORE-GO-LIVE.md) | Where we are today and exactly what we are waiting on before go-live |
| 3 | This README | What each part does, the routes, the data, how to run it |
| 4 | [`docs/GO-LIVE-RUNBOOK.md`](docs/GO-LIVE-RUNBOOK.md) | The go-live steps S0 to S8, the kill switches, the undo for each step |
| 5 | [`docs/PRD-hands-off-go-live.md`](docs/PRD-hands-off-go-live.md) | The build spec for the claims agent, with requirement ids |
| 6 | [`docs/HANDS-OFF-CLAIMS-FLOW.md`](docs/HANDS-OFF-CLAIMS-FLOW.md) | The agreed flow in plain words, and who decides what |
| 7 | [`docs/scoring-rubric.md`](docs/scoring-rubric.md) | How homes are ranked, and what changed in the database |
| 8 | [`nearsite-agent/README.md`](nearsite-agent/README.md) | The claims agent: layout, safety gate, how to verify |
| 9 | [`.10x/status.md`](.10x/status.md) | Step-by-step history of what was built and checked |

### Rules that always apply

- **This repo is public.** No secrets, phone numbers, people's ids or business figures in code, commits, pull requests or docs.
- **Nothing goes live without the owner's word.** That covers migrations, settings, deploys, switches and any run against the real Nearsite.
- **Pull requests open as drafts** and merge only when the owner says so. `main` deploys to production.
- **Commits and pull request text name no AI model.**
- **Never change options that people added by hand on the Monday boards.**
- **Passwords and keys go into each service's own settings page**, never into a chat, a commit or a doc.
- **Committed agent settings keep every live switch off** and the pricing marked as an example. CI fails otherwise.

### Where each part lives

| Part | Where | Start with |
|---|---|---|
| The map (pages, API routes) | `app/`, `components/`, `lib/` | `components/MapApp.tsx`, `app/api/` |
| Feature switches | `lib/features.ts`, `lib/feature-keys.ts` | `featureOn(...)` reads `MAP_FEATURES` |
| Cockpit and search switch | `components/cockpit/`, `lib/cockpit.ts`, `lib/search-switch.ts`, `lib/agent-graph.ts` | `components/cockpit/ClaimCockpit.tsx` |
| Cockpit and agent routes | `app/api/claim/[claimId]/cockpit`, `agent`, `search-switch`; `app/api/claims/search-switch` | [API routes](#-api-routes) |
| Claims agent engine | `nearsite-agent/lib/nearsite_core/` | `harness.py` (steps), `runtime.py`, `checker.py`, `rubric.py` |
| Safety gate | `nearsite-agent/hooks/live_gate.py`, `hooks.json` | The docstring at the top of `live_gate.py` |
| Agent commands | `nearsite-agent/scripts/` | `ns.py` (the CLI), `preflight.py`, `verify_all.sh`, `dry_run.py` |
| Agent skills and sub-agents | `nearsite-agent/skills/`, `nearsite-agent/agents/` | `skills/nearsite-orchestrator/SKILL.md` |
| Agent settings | `nearsite-agent/config/agent-config.json` | Real values live in a private overlay, never here |
| Nearsite submit | `nearsite-agent/lib/nearsite_core/browser_submit.py`, `skills/nearsite-submit/` | `skills/nearsite-submit/references/forms.md` |
| Slack approval handler | `nearsite-agent/handlers/slack-approvals/` | `logic.mjs` |
| Messenger extension (Send all) | `nearsite-agent/extension/` | `README.md` in that folder |
| Database changes for the map | `supabase/migrations/` | [Database status](#-database-status) |
| Database changes for the agent | `nearsite-agent/migrations/` | `001`, `002`, `003` |
| Edge functions | `supabase/functions/` | `monday-webhook`, `property-locate` |
| Tests | `tests/` (map), `nearsite-agent/tests/` (agent) | [Checks](#how-to-check-your-work) below |
| CI | `.github/workflows/ci.yml` | Two jobs: *Map* and *Nearsite agent* |

### How to check your work

Run these before every push. All of them work with no secrets and send nothing.

```bash
npm ci
npm run typecheck
npm run test:unit
npm run build

pip install -r nearsite-agent/requirements-dev.txt
bash nearsite-agent/scripts/verify_all.sh      # every agent check, ends with ALL CHECKS PASSED
python3 nearsite-agent/scripts/preflight.py    # go or no-go for go-live; no-go on the committed settings by design
```

Production health: `GET https://nova-havens-map.vercel.app/api/health` answers `ok` and lists every feature switch.

### Outside services this repo talks to

An agent needs access to these to do more than read code. The ids here are not secrets; keys and sign-ins are never in the repo.

| Service | Used for | Which one |
|---|---|---|
| GitHub | Code, pull requests, CI | `Novahavens/Interactive-map` |
| Vercel | Hosting, settings (`MAP_FEATURES`), deploys | Team `nova-havens`, project `nova-havens-map` |
| Supabase | Database and edge functions | Project `nmandvqfuwvqxeabptjd` |
| monday.com | Claims and property boards (the source of truth) | [Data sources](#-data-sources) |
| Quo | Calls, texts, AI calls | [Quo](#-quo-calls-texts-and-the-contact-log) |
| n8n | Claim intake and the Nearsite workflows | Address kept out of this repo |
| TinyFish | Automated browser for the Nearsite submit | [TinyFish](#-tinyfish-nearsite-submit) |
| Slack | The approver's Approve button | [Runbook](docs/GO-LIVE-RUNBOOK.md) S7 |

### First moves for an agent

1. Read the files in the table above, in order.
2. Confirm the state yourself, read-only: production health, open pull requests, which migrations are applied.
3. Tell the owner what you found and what you plan to do. Then wait for their word before changing anything outside this repo.

---

## 🧭 At a glance

| 1 · Find | 2 · Shortlist | 3 · Send |
|---|---|---|
| Pick a claim with **Ctrl/⌘ K**. The map shows every mapped home within 5–30 miles, coloured by our history with it. | Check fit and the move-in total in the panel, then **Add to claim** with one tap. | **Send summary** to the relocation specialist. It is logged on the Monday claim. |

Behind the scenes:

- **Monday is the source of truth.** The map reads the boards, adds sub-items and posts updates. It never changes a property or claim on its own.
- **Quo** handles calls and texts with owners, and keeps Monday's *Last Contact Date* up to date.
- **Outside homes** from Furnished Finder and Zillow, and the **housing agent** that finds them, are built and switched off.
- **The claims agent** (Nearsite) ranks homes, drafts landlord messages and submits only after William approves. Built and switched off.

---

## 📊 Status board

Checked on 8 Dec 2026 against the live `/api/health`, which answers `ok` with every housing-agent switch off. Everything in the hands-off flow is now built and switched off; turning it on is the [go-live runbook](docs/GO-LIVE-RUNBOOK.md), which starts on the owner's word.

| Part | State | How to turn it on |
|---|---|---|
| Map, claims drawer, filters, pins, property panel | ✅ **Live** | — |
| Add to claim · Send summary · Edit listing · Report bad link | ✅ **Live** | — |
| Quo: Call / Text, contact history, Last Contact Date, Owner said | ✅ **Live** | Contact history needs `QUO_API_KEY` |
| Home scoring in the database (the [rubric](#-how-homes-are-ranked)) | ✅ **Live** since 7 Dec 2026 | — |
| Housing agent: outside homes, Best match, chat, add outside, submit status, Mine / All, Nearsite tab, Find phone, text templates | ⏸ Built, **off** | `MAP_FEATURES` ([details](#-housing-agent-switched-off)) |
| Claims-agent step on the map (`agentGraph`) | ⏸ Built, **off**. Migration **not applied** | `MAP_FEATURES` + migration ([runbook](docs/GO-LIVE-RUNBOOK.md) S1, S2) |
| Hands-off cockpit and *Search furnished homes* (`cockpit`) | ⏸ Built, **off**. Two migrations **not applied** | `MAP_FEATURES` names `cockpit` (`all` leaves it off) + migrations ([runbook](docs/GO-LIVE-RUNBOOK.md) S1, S2) |
| Comms log and who works each claim (`agent_comms`, `agent_assignments`) | ⏸ Built, **off**. Migration **not applied** | Agent migration 003 ([runbook](docs/GO-LIVE-RUNBOOK.md) S1) |
| Nearsite submit through TinyFish | ⏸ Built and tested against a stand-in, **off**. Nearsite sign-in saved in the TinyFish profile (8 Dec). It can sign itself back in from TinyFish's password store, on Nearsite only ([#51](https://github.com/Novahavens/Interactive-map/pull/51)). **Not yet run on the real Nearsite**: needs a look-only run to confirm the forms | [Runbook](docs/GO-LIVE-RUNBOOK.md) S8 |
| Messenger extension (Message landlord, Send all) | ⏸ Built, unpublished. Send all's batch is in the bundled extension; its own send setting is off by default, so it fills and a person presses Send. Site boxes not yet checked in a signed-in Chrome | Load unpacked; not on the Chrome Web Store ([runbook](docs/GO-LIVE-RUNBOOK.md) S6) |
| Slack approval card | ⏸ Built and tested, **not deployed**. Posts as the *Nova Havens Claims* Slack app ([#52](https://github.com/Novahavens/Interactive-map/pull/52)); the app is not created yet | [Runbook](docs/GO-LIVE-RUNBOOK.md) S7 |
| Automatic outside search (old n8n job 14, not in this repo) | ✅ **Live**. Since 8 Dec it adds only homes whose landlord we can reach (Furnished Finder today), within 10 miles when known, Furnished Finder first ([details](docs/STATUS-BEFORE-GO-LIVE.md#5-change-on-8-dec-2026-the-automatic-outside-search)) | Settings in Supabase `nearsite_config` (`auto_options`) |
| Road miles for *Distance to Loss* | 🚧 Draft [PR #35](https://github.com/Novahavens/Interactive-map/pull/35). Its migration is already in the live database ([see below](#-database-status)) | Not merged |

---

## 🗂️ Contents

- [Start here](#-start-here)
- [Map tour](#-map-tour-every-function) · [Quo](#-quo-calls-texts-and-the-contact-log) · [Outside homes and phone numbers](#-outside-homes-and-phone-numbers) · [TinyFish](#-tinyfish-nearsite-submit) · [Who works which claim](#-who-works-which-claim)
- [Housing agent](#-housing-agent-switched-off) · [Claims agent and cockpit](#-claims-agent-and-cockpit-switched-off) · [How homes are ranked](#-how-homes-are-ranked)
- [How it works](#-how-it-works) · [API routes](#-api-routes) · [Data sources](#-data-sources) · [Database status](#-database-status)
- [Run it locally](#-run-it-locally) · [Environment variables](#-environment-variables) · [Deploying](#-deploying) · [Security](#-security--access) · [Troubleshooting](#-troubleshooting) · [What's new](#-whats-new) · [Roadmap](#-roadmap)

---

## 🗺️ Map tour: every function

### 1 · Claims

- **Ctrl/⌘ K** (or the **Claims** button) opens the claims drawer: every claim waiting on housing options, newest first.
- Search by name or address. **Show test claims** adds the testing group. Refresh reloads the list.
- Each row shows the loss address, what the family needs, how many options are already on the claim, and the **account manager**.
- Picking a claim fills the search box with its loss address, centres the map, shows its options as black pins, and puts `?claimId=…` in the URL. A refresh or a shared link opens the same claim. Opening the map from Monday with `?claimId=` does the same.

<p align="center">
  <img alt="Active claims drawer with search, test-claim toggle, refresh and option counts" src="docs/screenshots/claims-drawer.jpg" width="100%">
</p>

> [!NOTE]
> **"Active" means the claim is in *New Housing Request* or *New Option Needed*** on the Claim Process Board. That is set by `MONDAY_ACTIVE_CLAIM_GROUPS`, so the definition can change without a code change.

### 2 · Search and radius

1. **Search box**: Google Places autocomplete for the loss address. Picking a claim fills it in.
2. **Radius**: 5, 10 (default), 15, 20 or 30 miles.
3. **Filters**: *Pets allowed*, *Has photos*, *Rent listed*.
4. **Sort**: green first, then nearest. With `bestMatch` on, *Best match* sits beside *Nearest*.
5. **Coverage note** under the list: how many properties can't be shown because their address has no location. Nothing is hidden silently.

### 3 · Pins and colours

Every property is exactly one colour. The rule lives in the database and is checked in order, so **red always beats green**.

| Dot | Meaning |
|---|---|
| 🟢 **Used before** (circle) | We placed a tenant with this owner, or the owner is Preferred / Approved, or the property is in the Preferred group |
| 🟡 **Neutral** (diamond) | In the database, no history with us |
| 🔴 **Do not use** (square) | The group or the owner is DO NOT USE. Shown for context; can't be added to a claim |
| 🟠 **Loss** | The damaged-residence address |
| ⚫ **On this claim** | Already an option on the selected claim |
| 🔘 **7** | Several pins close together. Zoom in to split them |

The shapes let the three colours read apart without relying on red versus green. The legend also filters: tap a colour chip to hide or show it.

Each list row also shows what is known right now:

| Chip | Means |
|---|---|
| **Available now / soon**, *Unverified*, **Unavailable**, ~~Listing removed~~ | The availability monitor's last answer |
| **On claim Smith — #1234 · Option Submitted** | Already an option on another active claim. *Add to claim* asks "Add anyway?" |
| **Bad link** | The listing link is dead (reported from the map, or by the monitor) |
| **Last contact Oct 5** | *Last Contact Date* on the property |

<p align="center">
  <img alt="Map with green, yellow and red dots, the legend and filter chips, the claim information card and a green property's status banner" src="docs/screenshots/status-dots.jpg" width="100%">
</p>

### 4 · Results list and phone sheet

- **Desktop**: the list sits in the left rail. Hovering a row grows its pin and pans the map to it. Hovering a pin lights up its row.
- **Phone**: a bottom sheet with three heights. **Peek** shows the count and the family line, **half** keeps the map usable above it, **expanded** gives the list about 80% of the screen. Drag the handle or swipe the list. Search, radius and filters fold into one row.
- **The family at a glance** sits above the list: "2 adults · 1 child · 1 pet · 3 bd / 2 ba · move-in Nov 2".

<p align="center">
  <img alt="Phone: map with radius and pins" src="docs/screenshots/mobile-map.jpg" width="31%">
  &nbsp;
  <img alt="Phone: results bottom sheet at half height with the family line and status chips" src="docs/screenshots/mobile-sheet.jpg" width="31%">
  &nbsp;
  <img alt="Phone, dark mode: active claims drawer" src="docs/screenshots/mobile-claims-dark.jpg" width="31%">
</p>

> [!TIP]
> A property only shows up if its **Full Address** in the Monday PROPERTY DATABASE has a location. The footnote under the list counts the ones that don't. Fixing the address in Monday is what makes them appear.

### 5 · Property panel

Tap a pin or a row. The panel holds these parts, top to bottom:

| Part | What you get |
|---|---|
| **Availability pill** | The monitor's answer, *from Nov 1* (next availability), and when it was last checked. **date passed** warns that the date is out of date |
| **Status banner** | The colour and *why*, plus **Other claims** the property is already on |
| **Key facts** | Beds, baths, rent and pets, first |
| **Fit against this claim** | Family size, pets, FRV and move-in date, each ticked, flagged or marked unknown |
| **Cost to place** | Monthly rent, every deposit and fee, and the **move-in total** (recurring pet rent is shown but left out of it) |
| **Property, contacts, notes & links** | Beds, baths, sq ft, type, owner and landlord, listing, photo folder, *Open in Monday* |
| **Contact history (Quo)** | The owner card's history. Closed until opened. [Details](#-quo-calls-texts-and-the-contact-log) |
| **Call · Text** | Beside each owner and landlord/PM number. [Details](#-quo-calls-texts-and-the-contact-log) |
| **Owner said** | After an answered call, what the owner said. [Details](#-quo-calls-texts-and-the-contact-log) |
| **Add to claim** | One sub-item on the selected claim. [Below](#6--add-to-claim) |
| **Edit** | Change listing details. [Below](#7--edit-a-listing) |
| **Report bad link** | Marks the listing link as bad. [Below](#8--report-bad-link) |

<p align="center">
  <img alt="Availability pill at the top of the panel: Available soon, from Nov 1, checked Oct 22" src="docs/screenshots/availability-pill.png" width="380">
  &nbsp;
  <img alt="Edit form: next availability, beds and baths, rent and fees, with a changed field showing its old value" src="docs/screenshots/edit-listing.png" width="380">
</p>

### 6 · Add to claim

- Creates **one** sub-item on the selected claim with status **To Do**. Never *Ready to Submit*, because a new option hasn't been vetted yet. It is linked to the property.
- Fills **Distance to Loss (mi)**: the straight-line distance from the loss address, to two decimals. Left blank if the claim has no loss address or the property isn't on the map.
- The pin turns black. One at a time is deliberate: it is the quality gate.
- Red properties can't be added, whether the group or the owner says DO NOT USE.
- Options added by hand in Monday aren't touched.

### 7 · Edit a listing

*Edit* (top right of the panel) changes:

- next availability, bedrooms, bathrooms, square feet, pets allowed, furnished, fenced yard
- monthly rent, security deposit, cleaning, admin, application and move-in fees, pet deposit, pet fee, monthly pet rent
- the listing link, terms and notes
- **Address**: start typing and pick from Google's suggestions. The pick carries the map position, so saving moves the pin and the distance.

How saving works:

1. Type your name once (it is shared with *Report bad link*), then **Save N changes**.
2. **Monday is updated first.** The map shows the new values at once, and the Monday item gets a note listing each change and who made it.
3. If someone changed the same field in Monday since you opened the form, the map shows **Monday now** next to **You entered**. Keep theirs or save yours.
4. Closing with unsaved changes asks *Discard N changes?*

Not editable here, on purpose: availability (the monitor sets it), owner and landlord contacts (they set the colour), and the name.

### 8 · Report bad link

Next to the listing link: type your name, optionally what is wrong, then **Send**. The property gets *ZZ.Status = BAD LINK* and a note on Monday. The link is struck through on the map at once. Monday's automation tells properties@. One report per property per day.

### 9 · Send summary

Appears under *The family needs* when the claim has at least one option.

<p align="center">
  <img alt="Send summary sheet: recipient and subject, email preview with every option and its move-in total, Copy and Email buttons" src="docs/screenshots/send-summary.jpg" width="100%">
</p>

- **Preview**: the loss address, the family's needs, then one block per option (nearest first) with rent, every fee, **move-in total**, distance, availability, and listing and photo links. **Owner contacts are left out.**
- **Email {specialist}**: copies the summary, opens your mail app addressed to the specialist with the subject filled in, and logs the summary as an update on the Monday claim. Paste and send.
- **Copy**: copies only. Nothing is logged.

> [!TIP]
> Relocation specialists are external, so a Monday @mention can't reach them. The address comes from the claim's *Specialist Email* column. If it is blank, the sheet says so and you can still copy.

### 10 · Keyboard, phone and dev pages

- **Ctrl/⌘ K** opens claims. **Esc** closes the agent chat when focus is inside it.
- Works from 360 px up, in light and dark. It follows the system theme, with a toggle.
- `/dev/*` pages are component previews for the browser tests. They answer 404 in production.

---

## 📞 Quo: calls, texts and the contact log

Quo is the phone system. The map uses it in five separate ways.

| Piece | What it does | Needs |
|---|---|---|
| **Call / Text** buttons | Open Quo on **your** device, signed in as you. The call or text goes from your own Quo number and shows in the contact history | Nothing in the map. The Quo app on your phone, or the desktop app |
| **Contact history** (owner card) | Last call (who, length, or no answer), calls and unanswered calls, texts sent and replies, and the last text. Covers the owner's and landlord/PM numbers and every Quo inbox | `QUO_API_KEY` |
| **Contact log** (webhook) | Each answered call, and any text, moves the property's **Last Contact Date** and adds one short note to the Monday item | Quo webhook (`POST /api/quo/webhook`), created by `POST /api/quo/setup` |
| **Owner said** | Quo's AI summary of the call, with what the owner said: availability, rent, deposit, pets, furnished | Quo call summaries on for that number |
| **Update Monday** | Opens **Edit** already filled from the call, each value with the sentence it came from. Nothing changes until you press Save | The Edit feature (`MAP_EDIT_SECRET`) |

<p align="center">
  <img alt="Owner card with (918) 555-0100 and (918) 555-0199, each with Call and Text buttons" src="docs/screenshots/quo-call-text.png" width="380">
  &nbsp;
  <img alt="The same card on a phone in dark mode, with 44px Call and Text buttons" src="docs/screenshots/quo-call-text-phone.png" width="200">
</p>

### Call and Text

- **Text** opens Quo's composer with a first line already typed: *Hi Jane, it's Will from Nova Havens about 12 Elm St.* Your name comes from the one typed into *Report bad link*. Without it: "this is Nova Havens".
- **On a phone** (with the Quo app): both buttons open Quo straight to the dialler or the composer. Without the app, the store opens.
- **On a laptop**: *Call* uses Quo's click-to-call. Make Quo your default calling app once (Mac: FaceTime → Settings → *Default for calls* → Quo; Windows: Settings → Default apps → TEL → Quo). *Text* copies the number and tries to open the Quo desktop app. Quo only promises the pre-filled draft on phones, so paste it if the app opens empty. If nothing opens within a couple of seconds, the panel says so.
- Tap the number itself to copy it.
- A number the map can't read as a phone number (a foreign one typed without +) keeps a plain *Call* and copy, with no *Text*.

### Contact history

- Covers the owner's and the landlord/PM's numbers, and every Quo inbox.
- Says "No calls or texts in Quo yet" when there is nothing.
- Counts end in **+** when Quo has more than the 200 calls or texts per number that the map reads.
- Up to 10 minutes behind Quo. Cached for 10 minutes per number. 120 requests per IP per minute.
- Without a Quo key there is no drawer.

### The contact log (Last Contact Date and notes)

What moves **Last Contact Date**:

| Event | Moves the date? | Monday note |
|---|---|---|
| Answered call with the owner or landlord/PM | ✅ Yes | *📞 Will called the owner · 3 min · Oct 27, 2:14 PM · (918) 555-0100 · logged from Quo* |
| Any text | ✅ Yes | *💬 The owner texted* (one a day each way) |
| Unanswered call | ❌ No | *📞 Will tried to call the owner · no answer* (one a day) |

Rules that keep it quiet:

- **One note per property per day** for texts and tries, each way.
- **Which property gets the note.** One number can sit on several properties. The one on an active claim gets it. If none is on an active claim, up to five of the owner's properties get it.
- **Retries never double-post.** Quo retries failed deliveries. The app claims each note before it posts, and a partial failure returns 503 so Quo tries again.
- **Notes to Monday are off by default** (`QUO_MONDAY_NOTES`). Monday emails every update to the people who follow an item, and the notes were reaching people who didn't need them. Last Contact Date still moves with notes off.
- **Live since 29 Oct 2026**, with an off switch. The mode (*off*, *shadow* which records only, *live*) and the pilot list live in Supabase `sync_config` (`QUO_LOG_MODE`, `QUO_LIVE_USERS`).

### Owner said

- Reads the last 3 call summaries from the past 180 days.
- The facts (available date, rent, deposit, pets, furnished, pet rent) come from simple rules, not an AI model. Contradictory facts are dropped.
- Each chip shows the sentence it came from. *More* shows the rest and Quo's next steps.
- A summary that names a street goes to that property. Otherwise the smart pick applies (see the contact log).
- *This number is on 6 properties* means: check the call was about this one before saving.
- Calls that Quo didn't summarise (recording or AI summaries off, very short calls) have no card.

### Backfill and setup (run by a person, once)

| Route | Does |
|---|---|
| `POST /api/quo/setup` | Header `x-map-secret`. Creates or keeps the Quo webhook and stores its signing key in `sync_config` |
| `POST /api/quo/backfill` | Header `x-map-secret`. `{"mode":"scan"}` proposes Last Contact Dates from Quo's history. `{"mode":"apply"}` writes the ones approved. A scan writes nothing |

Full technical reference and the go-live record: [docs/QUO-INTEGRATION.md](docs/QUO-INTEGRATION.md).

---

## 🌐 Outside homes and phone numbers

Our own database comes first. Outside sources fill the gap, and the map names where each home came from.

### Where each piece comes from

| # | Source | What it gives | How it's reached | Switch | State |
|---|---|---|---|---|---|
| 1 | **Our PROPERTY DATABASE** (Monday mirror) | Every property we hold, with pins and history | Supabase functions | always | ✅ Live |
| 2 | **Furnished Finder** and **Zillow** | Outside homes, as Z and F pins and rows | The **Search Chat** workflow in n8n (`MAP_CHAT_URL`) runs the search and answers when it is done (up to about two minutes) | `outside`, `chat` | ⏸ Off |
| 3 | **Coordinates** for listings | Exact or approximate pins | `property-locate` reads Furnished Finder listing pages through **Firecrawl**. **US Census** and **Geocodio** place street addresses | always (server job) | ✅ Live |
| 4 | **A landlord's reply** | Fills in a missing Furnished Finder address. Paste the reply into the outside panel | `POST /api/outside/[listingId]/landlord-reply` | `outside` | ⏸ Off |
| 5 | **Owner phone lookup** | A phone number for a property that has none | Your phone-lookup webhook (`MAP_PHONE_URL`, optional `MAP_PHONE_TOKEN`). Its provider is not named in this repository | `findPhone` | ⏸ Off |
| 6 | **Listing messages** | A drafted message in the listing's own messenger | The **Messenger extension** (Chrome, unpublished) opens the listing beside the map and fills the box. It never presses Send | — | 🚧 Not published |
| 7 | **Send all** | One tap opens the listings with no number and fills each drafted site message. Furnished Finder and Zillow only; up to 10 per batch | The same extension. Its own send setting is off to begin with: it fills, a person presses Send and marks the home as sent. Site boxes not yet checked in a signed-in Chrome | `cockpit` | ⏸ Built, off |
| 8 | **Address search** | Autocomplete for the loss address and the edit form | Google Places (New) and Maps JavaScript | always | ✅ Live |

### How the outside search is ordered

1. **Our homes first.** Outside homes are searched only when ours fall short.
2. **The agreed flow (1 Dec 2026) names Furnished Finder and Zillow.**
3. The agent's sourcing notes (`nearsite-agent/skills/home-sourcing`) also list Airbnb, VRBO and Facebook Marketplace as later fallbacks. **Confirm before switching on** whether the search should use them.

**The automatic outside search** (the older n8n job that adds options to live claims, 8 Dec 2026) adds only homes whose landlord we can reach, which today means Furnished Finder only. It skips apartment-building pages, room-only listings and anything known to be over 10 miles away, and puts Furnished Finder and the nearest homes first. Zillow stays in *Find homes* for a person to add by hand. On the board, an outside option's name ends in "· Furnished Finder" and its *Why* column says "Outside search … Added automatically"; our own homes are named by address with miles and carry a score.

An outside home is marked *unverified* until its landlord confirms. Nothing is messaged from the map until someone presses Send in the listing's own site.

### Known limits

- **Furnished Finder refused the cloud browser** (Cloudflare). Its listing pages are read through Firecrawl, and the messenger extension runs in a signed-in Chrome.
- **Most Furnished Finder homes have no coordinates.** They show as dashed, approximate pins (≈) or as rows only.
- **Outside homes carry no score yet.** Rank orders them.
- **Furnished Finder homes added automatically show no miles**, because their map location is not stored. They can't yet be sorted or capped by distance.
- **The message boxes' selectors are a first guess.** Each site's box must be checked once in a signed-in Chrome. If a box isn't found, the extension copies the draft to the clipboard and tells the person to paste it.

---

## 🤖 TinyFish (Nearsite submit)

**TinyFish is the browser-automation service that does the Nearsite submit. The step is built and switched off. It has not yet run on the real Nearsite.** The map does not call it; the claims agent does, after approval.

### Why it's needed

Nearsite offers us no API. A submit has to be done on Nearsite's own screens. TinyFish runs those steps in an automated browser, under one saved sign-in to Nearsite.

### What it does

1. Adds each approved home to our Nearsite inventory. Homes always go first.
2. Creates the proposal with those homes attached.
3. Compares Nearsite's Review step with what William approved, to the dollar, and submits only when every value is equal.

Company claims don't use TinyFish. They go out by email, on the company's template.

### How it is kept safe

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

### What is still needed before it can run

- ~~**One saved Nearsite sign-in.**~~ Done 8 Dec 2026: saved in the TinyFish profile and checked. Passwords are never typed in chat or put in a file.
- **The shared login in TinyFish's password store**, and its id in the private settings (`nearsite.vault_credential_ids`), so the robot can sign back in when its session expires ([#51](https://github.com/Novahavens/Interactive-map/pull/51)).
- **One look-only run.** It reads the real forms. Until it has been compared with the agent's field list (`nearsite-agent/skills/nearsite-submit/references/forms.md`), that list is unconfirmed and no run that types goes ahead.
- **Photos** are added by a person for now. A run uploads no files.

Full detail: [`nearsite-agent/README.md`](nearsite-agent/README.md).

---

## 👥 Who works which claim

This section says what the app does today, and what is not built.

### Where claims come from

| Source | Board | Label in the agent |
|---|---|---|
| Company claims (email or the website form) | Claim Process Board `9030696652` | `monday:<item id>` |
| Nearsite requests | Nearsite Claims board `18438016194` | `nearsite:<id>` |

The agent treats both alike. Each claim keeps its source label, so every home traces back to the board it came from.

### Who a claim names

Each claim carries people in Monday's columns:

- **Account manager**, **Searcher** and **Coordinator** on the Claim Process Board.
- **Assigned to** on a Nearsite claim.

### How a person finds their claims

- **Mine / All** (switch `mine`) filters the claims drawer by the name typed on this device. It matches the account manager (company claims) or *assigned to* (Nearsite). Free Nearsite claims also show under Mine.
- **Pick up** on an unowned Nearsite claim only **opens** it. It assigns nothing. Opening a claim never makes you its owner.

### Who starts the search

- **No claim is searched until someone turns on *Search furnished homes* for it** in the map (switch `cockpit`). Off is the starting state.
- Several claims can be turned on at once from the claims list.
- Turning a claim's switch off pauses the agent on that claim. Work the agent has already handed out is not recalled.

### Who gets the homes

- The agent assigns homes to the claim. The cockpit lists them, with where each landlord is on the contact ladder.
- **The searcher accepts or declines each home.** Tick to accept (the home shows *Assigned*). Cross to decline.
- **William is the only approver** for a Nearsite submit. The list lives in the agent config (`approvals.nearsite_required`).

### What is not built

- **Automatic routing** of a new claim to a particular searcher, by rule or rotation. There is none. The searcher is whoever the claim names.
- **`agent_assignments`** (claim → searcher) and the comms log are built (agent migration 003, **not applied**). Until it is applied, the cockpit shows no searcher and an empty comms log.
- **Two submit paths**, kept separate. Company claims go out by email. Nearsite claims go through the Nearsite screens ([TinyFish](#-tinyfish-nearsite-submit): built, off, not yet run on the real portal).

---

## 🏠 Housing agent (switched off)

The map can show the housing agent's work for the open claim. **Every switch is off until `MAP_FEATURES` names it**, so merging changes nothing on the live map.

| Switch (`MAP_FEATURES`) | What appears | Needs |
|---|---|---|
| `outside` | Outside homes as pins (outlined, Z or F) and rows. The landlord-reply box | `MAP_EDIT_SECRET` |
| `bestMatch` | *Best match* / *Nearest* sort, score and Stretch | `MAP_EDIT_SECRET` |
| `chat` | Chat bubble, bottom right of the map: ask the agent to change the search, undo, or open a home | `MAP_CHAT_URL`, `MAP_CHAT_TOKEN` |
| `addOutside` | *Add to claim* for outside homes | `MAP_CHAT_URL`, `MAP_CHAT_TOKEN` |
| `submit` | To Do → Ready to Submit → Option Submitted on the claim (read only) | `MAP_EDIT_SECRET` |
| `mine` | *Mine / All* filter in the claims drawer | Nothing |
| `nearsite` | *Nearsite* tab in the claims drawer. *Pick up* only opens a claim | `MAP_EDIT_SECRET` |
| `findPhone` | *Find phone* when a property has no number | `MAP_PHONE_URL` |
| `templates` | Text templates (*Availability*, *Address*, *Rate*) and the outreach line | `MAP_EDIT_SECRET` |
| `agentGraph` | The claims agent's step for the claim and for each home: *Use this home*, *Not this one*, *Message landlord*, *Hand back to agent* | `MAP_EDIT_SECRET`, the agent's tables, `20261127_agent_graph.sql` |
| `cockpit` | The hands-off cockpit under the claim brief: *Search furnished homes*, the homes, the contact ladder, the comms log and William's approval. **Must be named. `all` leaves it off** | `MAP_EDIT_SECRET`, the agent's tables, `20261201_map_agent_cockpit.sql`, `20261202_claim_search_switch.sql` |

`MAP_FEATURES=all` turns on every switch except `cockpit`. `/api/health` reports what is really on.

### Chat actions (`chat`)

| Action | Does |
|---|---|
| `open` | First thing when the chat opens. Shows the search so far |
| `message` | Asks the agent to change the search. Up to 1,000 characters |
| `reject` · `more_like` | Drop a home, or find more like it. Both need a `listingId` |
| `undo` | Goes back one search version and starts a new search (it counts against the daily budget) |

Agent words are cleaned of phone numbers and email addresses before they reach the screen.

### Add to claim for an outside home (`addOutside`)

- The map refuses first if the home has no address (409 `no_address`). That way the agent never adds a sub-item with no property behind it.
- The agent adds the home to PROPERTY DATABASE once, then adds the sub-item under the claim.
- With `MONDAY_DRY_RUN=1` it answers as if it had added the home, and sends nothing.

Limits per device: ask and add, 30 per 10 minutes. Phone lookup, 5 per hour and 200 a day overall. The agent also has its own daily search budget.

---

## 🧠 Claims agent and cockpit (switched off)

The agent takes a claim from request to submit. The map is its cockpit. Nothing goes outward until each owner switch is turned on, one at a time.

### The flow

| # | Step | Who |
|---|---|---|
| 1 | A claim comes in (Nearsite or company) | Intake |
| 2 | **Someone turns on *Search furnished homes*** | Person, in the map |
| 3 | Our homes are matched and ranked first | Agent |
| 4 | Furnished Finder and Zillow, if ours can't fill up to 20 options | Agent |
| 5 | Each home gets a score out of 100 | Agent ([how](#-how-homes-are-ranked)) |
| 6 | A text from William's Quo line, inside quiet hours, one thread per landlord. STOP is respected | Agent. Texts off until go-live |
| 7 | A landlord who gives a number or a clear yes has agreed to a call. Only then does Sona (Quo's AI caller) confirm dates, pets, rent and the address | Agent. Calls off until go-live |
| 8 | Listing-site messages for homes with no number, sent with *Send all* from a signed-in account | Person |
| 9 | A checker re-reads each option against the request: dates, bedrooms, pets, budget, and that the landlord confirmed recently | Checker agent |
| 10 | William approves in Slack. He is the only approver | William |
| 11 | Submit. Nearsite claims through TinyFish: homes first, then the proposal. Company claims by email | Agent, after approval and ticket |

Nothing is submitted without the approval and a one-time ticket.

### What the cockpit shows for one claim

- **Search furnished homes**: the claim's switch, and who turned it on and when.
- **Assigned homes**, in the agent's own order, each with a status (*Suggested*, *Assigned*, *Site message ready*, *Texted, waiting*, *Replied*, *Replied with number*, *Called, checking*, *Verified by call*, *Ready to approve*, *Submitted*, *Declined*, *Dropped*, *Needs you*) and a contact ladder: text, reply with a number, call, verified.
- **What is known about each home**: its rank, bedrooms and bathrooms, distance, the rate to the family per day and its match score out of 100 on the row. The selected home also lists pets, availability and the owner's monthly rent. Each is shown only when the agent holds it; nothing is guessed. No landlord name, email, full number, notes or margin reaches the map.
- **Drop this home**, on a home marked *Needs you*, and only while the agent's own panel (`agentGraph`) is on. It records the same drop that panel does. With only `cockpit` on it is not shown.
- **Send all**, for the site messages that are ready. Shows what was left out and why. The extension opens each listing and fills the draft. Its own send setting is off to begin with, so a person presses Send and then marks the home as sent; with the setting on, the extension presses Send once per listing.
- **Comms log**: every text, site message, reply, call, note and approval, newest last. Each line carries the logo of the service it ran on (Quo, Furnished Finder, Zillow).
- **Approval**: the homes that passed the checker, each with its rate per day, and where William's approval stands for the claim.

<p align="center">
  <img alt="Claims drawer and list with the search switch and option counts" src="docs/screenshots/claims-drawer.jpg" width="100%">
</p>

### The search switch

- Each claim has its own switch, off to begin with. While it is off, the agent searches nothing and texts no landlord for that claim.
- **Off, or unreadable, counts as off.** The agent reads the switch each time it starts or resumes a claim.
- Turning it on records who did it and when. **The agent never writes the switch.**
- Each change adds one line to the claim's comms log.

### The agent's safety locks

- Every outward step (Quo texts and calls, Slack posts, Nearsite saves, emails, Monday and Supabase writes) needs **three locks**: `live.master`, its own switch, and `NEARSITE_AGENT_LIVE=1`. All are off.
- The committed config holds **example** pricing and placeholder people. Real values live in a private overlay that is never committed. While pricing is marked as example, the checker refuses every outreach, call and submit.
- The live gate is a guardrail, not a sandbox. Real credentials should only go to the agent's environment once its switch is on.

Full detail: [`nearsite-agent/README.md`](nearsite-agent/README.md) and [docs/HANDS-OFF-CLAIMS-FLOW.md](docs/HANDS-OFF-CLAIMS-FLOW.md).

### Going live, in order

The full procedure, with a check and an undo for every step, is [docs/GO-LIVE-RUNBOOK.md](docs/GO-LIVE-RUNBOOK.md). It starts only when the owner says **"ready to switch on"**. One step at a time, each one watched before the next.

0. Preflight: `python3 nearsite-agent/scripts/preflight.py` says go or no-go.
1. Apply the six database migrations.
2. Turn on `agentGraph` and `cockpit` on a Preview, then for the team.
3. Start the agent, reading only, and only for claims whose switch is on.
4. Turn on texts from William's line.
5. Turn on Sona calls, only to landlords who agreed.
6. Turn on *Send all* for listing-site messages (extension installed, fill only at first).
7. Turn on the Slack approval card.
8. Submitting: one look-only run on Nearsite, then homes first, then the proposal.

---

## ⚖️ How homes are ranked

Homes are ranked with one rubric, in two places: the claims agent (`nearsite-agent/lib/nearsite_core/rubric.py`) and the two database matchers behind the map (`nearsite_match_claim`, `typed_match_claim`). Every home gets a score out of 100, from six parts. The map's *Best match* sort shows the matchers' scores through `map_claim_scores`. A test checks the database functions against the agent's code, so the two cannot drift apart.

| Part | Weight | In short |
|---|---|---|
| **Distance** to the loss | **35** | Full marks within 2 miles, 60 at 5, 40 at 10, 20 at 20, 0 at 50 |
| **Size fit** | **25** | Exact bedrooms 100, one extra 60, two or more extra 35. Minus points for short bathrooms |
| **Speed to send** | **15** | Our home, checked and priced: 100. Outside listing waiting on a landlord: 40 |
| **Availability** | **10** | Free by move-in: 100. Not checked: 50 |
| **Needs** | **10** | Each need met, unknown or missing. Pets, stairs, parking, washer/dryer, fenced yard, garage, school, furnishing |
| **Margin** | **5** | After Nearsite fees. Between equal homes, the one that pays us better goes first |

**Hard filters.** In the agent these block a home: too few bedrooms, pets refused, not free by move-in (or free 7 or more days after it), or a rent above what the client pays. In the database matchers the same homes rank last.

**Thin margin.** A margin under the floor is flagged, not ranked last. The first ten places on a claim go to the ten best homes that clear the floor; after that a thin home keeps its place by score.

The weights come from six months of our own closed claims, not from opinion. Full formulas and known data gaps: [docs/scoring-rubric.md](docs/scoring-rubric.md).

The agent uses `scoring.model: evidence-v2`. `v1`, the first hand-set weights, is kept for comparison. The owner adopted the rubric on 7 Dec 2026, and the database matchers were changed the same day (`supabase/migrations/20261207_map_score_rubric.sql`). The earlier matchers are kept in the database as `_pre_rubric` copies for a one-step undo.

---

## 🧱 How it works

```mermaid
flowchart LR
  subgraph monday["monday.com · system of record"]
    PB[("PROPERTY DATABASE")]
    CB[("Claim Process Board")]
    NB[("Nearsite Claims board")]
    LB[("Landlord and PM board")]
  end

  subgraph supa["Supabase · map database"]
    EF["Edge functions<br/>monday-webhook · property-locate<br/>used-before-sync · landlord-webhook · claim-options-sync"]
    T[("properties mirror<br/>PostGIS")]
    RPC["SQL functions<br/>properties_within_radius · map_* · quo_*"]
  end

  subgraph vercel["Vercel · Next.js"]
    UI["Map UI<br/>MapApp · PropertyPanel · claims drawer · cockpit"]
    API["API routes /api/*"]
  end

  subgraph ext["Outside services"]
    GM["Google Maps and Places"]
    QUO["Quo<br/>calls · texts · summaries"]
    SC["Search Chat workflow (n8n)"]
    FC["Firecrawl · Census · Geocodio"]
    PH["Phone-lookup webhook"]
    CH["Messenger extension (Chrome)"]
    TF["TinyFish (built, off)"]
  end

  PB --> EF --> T --> RPC --> API
  LB --> EF
  CB --> API
  NB --> API
  UI <--> API
  UI <--> GM
  UI -.-> CH
  API <--> QUO
  API <--> SC
  API --> PH
  EF --> FC
  API -.-> TF
```

- **Monday is the source of truth.** Nobody edits property or claim data in this app. It reads, adds sub-items and posts updates.
- **Supabase is a read-optimised mirror** of the PROPERTY DATABASE, so "everything within 10 miles" is one PostGIS query.
- **Only the Next.js server holds secrets.** The browser talks to `/api/*`.
- Dotted lines are optional or planned.

<details>
<summary><b>A searcher's flow, end to end</b></summary>

```mermaid
sequenceDiagram
  actor S as Searcher
  participant A as Property map
  participant M as monday.com
  participant DB as Supabase
  actor R as Relocation specialist
  S->>A: Ctrl/⌘ K → pick a claim
  A->>M: Active claims · loss address · needs
  A->>DB: properties_within_radius(lat, lng, 10 mi)
  DB-->>A: Pins + coverage
  S->>A: Tap a pin → check fit and move-in total
  S->>A: Add to claim
  A->>M: Create sub-item (To Do, Distance to Loss)
  S->>A: Send summary
  A-->>S: Summary copied + email opened
  A->>M: Log summary as an update on the claim
  S->>R: Paste and send from own mailbox
```

</details>

### Tech stack

| Layer | What we use |
|---|---|
| App | **Next.js 15** (App Router) · **React 19** · **TypeScript 5.9** |
| UI | **Tailwind CSS 4** · **shadcn/ui** (Radix, **cmdk**) · `lucide-react` |
| Map | Google Maps JS · Advanced Markers · `@googlemaps/markerclusterer` · Places API (New) |
| Data | Supabase Postgres + PostGIS · `@supabase/supabase-js` (server only) |
| Work systems | monday.com GraphQL API (server only) · Quo API and webhooks · n8n (Search Chat) |
| Outside data | Firecrawl · US Census geocoder · Geocodio · Furnished Finder and Zillow (through the agent) |
| Agents | Python · LangGraph harness (Nearsite agent) · Chrome MV3 extension (messenger) |
| Hosting | Vercel (team **Nova Havens**, project **nova-havens-map**, preset **Next.js**), Node 22 |

### Project structure

```text
.
├── app/
│   ├── page.tsx · layout.tsx · globals.css     # the map, ?claimId=, design tokens
│   ├── api/                                    # every route, see API routes
│   └── dev/                                    # component previews for browser tests (404 in production)
├── components/
│   ├── MapApp.tsx · MapCanvas.tsx              # page shell, Google map, pins, clustering, radius
│   ├── PropertyPanel.tsx · StatusDot.tsx       # property panel; one colour and shape per property
│   ├── ActiveClaimsDrawer.tsx · SummarySheet.tsx · ClaimBrief.tsx
│   ├── ResultsSheet.tsx · ResultRow.tsx · MapKey.tsx · SearchBox.tsx
│   ├── AgentChat.tsx · AgentBubble.tsx         # housing agent chat (chat)
│   ├── OutsidePanel.tsx · OutsideRow.tsx       # outside homes (outside)
│   ├── NearsiteList.tsx                        # Nearsite tab (nearsite)
│   ├── cockpit/                                # ClaimCockpit, ContactLadder, CommsLog, SendAll, SearchSwitch (cockpit)
│   └── property/                               # Quo buttons, contact history, Owner said, edit form, find phone, templates
├── lib/
│   ├── monday.ts                               # server-only Monday client, columns, dry-run guard
│   ├── quo.ts · quo-links.ts · quo-events.ts · quo-signature.ts · quo-config.ts · owner-said.ts · contact.ts
│   ├── status.ts · availability.ts · listing-edit.ts · summary.ts
│   ├── map-agent.ts · agent-chat.ts · features.ts · feature-keys.ts    # housing agent
│   ├── cockpit.ts · search-switch.ts           # cockpit rules and the search switch
│   └── supabase.ts · google.ts · types.ts
├── supabase/
│   ├── migrations/                             # the map's database changes, see Database status
│   └── functions/                              # edge functions: monday-webhook, property-locate, landlord-webhook, ...
├── nearsite-agent/                             # claims agent (Python, LangGraph), switched off
│   ├── lib/nearsite_core/                      # engine: harness, runtime, checker, rubric, comms, browser_submit, approvals
│   ├── hooks/live_gate.py                      # the safety gate on every outward step
│   ├── scripts/                                # ns.py (CLI), preflight.py, verify_all.sh, dry_run.py
│   ├── skills/ · agents/                       # what the agent follows at each step
│   ├── migrations/                             # 001 to 003, not applied
│   ├── handlers/slack-approvals/               # the Approve button handler, not deployed
│   ├── extension/                              # Chrome extension: Message landlord, Send all
│   └── tests/                                  # pytest, plus tests/db on an in-memory Postgres
├── docs/                                       # GO-LIVE-RUNBOOK, PRDs, HANDS-OFF-CLAIMS-FLOW, scoring-rubric, Quo, listing edits
├── tests/                                      # unit, browser (Playwright), api, sql (rolled back on live data)
├── .github/workflows/ci.yml                    # CI: Map job and Nearsite agent job
├── .10x/                                       # build notes: status.md, specs, decisions, handoffs
├── CLAUDE.md · AGENTS.md                       # working rules and past decisions, for any agent
├── legacy/                                     # retired AI Studio prototype (reference only)
└── vercel.json · next.config.ts · .env.example
```

---

## 🔌 API routes

### Map and property

| Route | Returns | Backed by |
|---|---|---|
| `GET /api/health` | `{ ok, dryRun, quo, editing, features }`. `features` shows each switch on or off. `quo` is whether `QUO_API_KEY` is set. `editing` is whether listing edits are on | env |
| `GET /api/properties?lat=&lng=&miles=` | `{ pins, coverage }`. Each pin has `map_status`, `availability`, `link_status`, `last_contact` and `other_claims` | `properties_within_radius_v4`, `database_coverage` |
| `GET /api/properties/[id]` | Full property record, with `map_status`, `map_reason` and `other_claims` | `property_detail`, `property_map_status`, `property_claim_options` |
| `POST /api/properties/[id]/edit` | `{ ok, detail, noted, mirrored }`. Body `{ editor, changes, base, source? }`. Validates; rate-limited (30 per IP per 10 min, 20 saved edits per property per hour, 500 a day). Answers 409 `conflict` with Monday's values if they changed. Writes Monday, mirrors Supabase, posts the change note. 409 `busy`, 413, 429, 502 `monday_error`, 403/503 `editing_off`. See [docs/LISTING-EDITS.md](docs/LISTING-EDITS.md) | `listing_edit_guard` / `_mirror` / `_finish`, Monday `change_multiple_column_values`, `create_update` |
| `POST /api/properties/[id]/flag-link` | `{ ok, alreadyFlagged, noted }`. Sets *ZZ.Status = BAD LINK* and posts an update. 409 if reported in the last 24 h; 429 over 10 per IP per 10 min or 300 a day | `flag_link_guard` / `flag_link_undo`, Monday `change_column_value`, `create_update` |
| `POST /api/claim/add` | Creates the linked sub-item (status *To Do*) and writes *Distance to Loss* into `numeric_mm7np0z7`. Refuses a red property, by group or owner | Monday, `property_map_status`, `property_distance_miles` |

### Claims

| Route | Returns | Backed by |
|---|---|---|
| `GET /api/claims/active?q=&includeTest=&fresh=` | `{ claims, count }`, each with `accountManager`. Cached 60 s | Monday `items_page` / `next_items_page` per group |
| `GET /api/claims/nearsite?fresh=1` | Housing agent (`nearsite`). Claims on the Nearsite board. 60 s cache | `map_nearsite_claims` |
| `GET /api/claim/[claimId]` | Loss address, needs, claim brief, attached options and pins | Monday, `properties_by_ids_v2` |
| `GET /api/claim/[claimId]/summary` | `{ subject, text, html, optionCount, recipient }` | Monday, `property_detail`, `property_distance_miles` |
| `POST /api/claim/[claimId]/summary` | Logs the summary as a Monday update. The body is rebuilt server-side | Monday `create_update` |

### Quo

| Route | Returns | Backed by |
|---|---|---|
| `GET /api/properties/[id]/contact` | `{ enabled, numbers, digest }`. `enabled: false` with no Quo key. 502 `quo_error`. 120 per IP per minute. Cached 10 min per phone | Quo `GET /v1/calls`, `/v1/messages`, `/v1/phone-numbers`, `/v1/users` |
| `GET /api/properties/[id]/owner-said` | `{ enabled, calls }`. The last 3 call summaries (180 days) and the facts read from them, with who applied them. Not cached | `quo_owner_said` |
| `POST /api/quo/webhook` | Quo's one webhook (API version 2026-03-30): calls, texts, call summaries. Signature-checked. Moves Last Contact Date and posts the note in live mode; records only in shadow mode. 401 bad signature; 503 means Quo retries | `quo_*` functions, Monday `change_multiple_column_values`, `create_update` |
| `POST /api/quo/setup` | Header `x-map-secret`. Creates or keeps the webhook and stores its key in `sync_config` | Quo `POST /webhooks`, `quo_set_webhook` |
| `POST /api/quo/backfill` | Header `x-map-secret`. `{"mode":"scan"}` proposes dates; `{"mode":"apply"}` writes the approved ones | Quo `GET /v1/conversations`, `/v1/calls`, `/v1/messages`; `quo_backfill_*` |

### Housing agent (each answers `{ "enabled": false, … }` while its switch is off)

| Route | Switch | What it does | Backed by |
|---|---|---|---|
| `GET /api/claim/[claimId]/outside` | `outside` | Outside homes from the latest search, fitting first, then by rank. Cached 15 s | `map_outside_homes` |
| `GET /api/claim/[claimId]/scores` | `bestMatch` | Match scores for the claim's options. Empty is normal for unscored claims | `map_claim_scores` |
| `GET /api/claim/[claimId]/submit-status` | `submit` | Read only: To Do → Ready → Submitted, or Blocked with a reason | `map_submit_status` |
| `POST /api/claim/[claimId]/ask` | `chat` | Chat actions `open`, `message`, `reject`, `more_like`, `undo`. 30 per IP per 10 min. Can take up to about 100 s while a search runs | Search Chat workflow (`MAP_CHAT_URL`), `map_claim_context` |
| `POST /api/claim/[claimId]/add-outside` | `addOutside` | 201 added, 200 already on the claim, 409 `no_address`, 503 `feature_off` | Search Chat workflow, `map_claim_context` |
| `POST /api/outside/[listingId]/landlord-reply` | `outside` | Fills a Furnished Finder address from a pasted landlord reply | Housing agent functions |
| `GET\|POST /api/properties/[id]/find-phone` | `findPhone` | GET the latest saved lookup (90 days). POST runs one: 5 per IP per hour, 200 a day | Phone-lookup webhook (`MAP_PHONE_URL`), `map_phone_lookup_*` |
| `GET /api/properties/[id]/outreach` | `templates` | The outreach line under the text templates | `map_outreach_status` |

### Cockpit and claims agent

| Route | Switch | What it does | Backed by |
|---|---|---|---|
| `GET /api/claim/[claimId]/cockpit` | `cockpit` | The searcher, the assigned homes, the comms log and the approval for one claim. Read only, never cached | `map_agent_cockpit` (migration **not applied**) |
| `GET\|POST /api/claim/[claimId]/search-switch` | `cockpit` | One claim's *Search furnished homes* switch: `{ enabled, on, by, at }`. POST `{ on, by }` (a name is needed to turn on). 30 changes per IP per 10 min | `map_search_switch_get` / `_set` (migration **not applied**) |
| `GET\|POST /api/claims/search-switch` | `cockpit` | The same switch for a list. GET `?ids=a,b,c` (up to 200). POST `{ ids, on, by }` (up to 50; 10 per IP per 10 min) | `map_search_switch_get` / `_set` |
| `GET /api/claim/[claimId]/agent` | `agentGraph` | The claims agent's state for the claim. Read only. `agent_not_installed` until its tables exist | `map_agent_state` |
| `POST /api/claim/[claimId]/agent/event` | `agentGraph` | Records a person's decision on the claim or a home. Only inserts into the agent's inbox; nothing is sent from the map | `map_agent_event` |

---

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

---

## 🗃️ Database status

Checked against the live database on 7 Dec 2026. The map's migrations live in `supabase/migrations/`, the agent's in `nearsite-agent/migrations/`.

| Migration | What it is for | In the live database? | Notes |
|---|---|---|---|
| `20261126_map_agent.sql` (recorded as `map_agent_housing_read_functions`) | Housing agent read functions | ✅ Applied | Checked by `tests/sql/map-agent-rollback.sql` |
| `landlord_address`, `landlord_replies` (26 Nov) | Landlord reply address fill | ✅ Applied | |
| `20261201_road_distance.sql` | Road miles for *Distance to Loss* | ⚠️ **Applied, but its file is only on draft PR #35** | Not on `main`. This is why the Supabase Preview check fails on `main` ([Troubleshooting](#-troubleshooting)) |
| `20261207_map_score_rubric.sql` | The two matchers score with the rubric | ✅ Applied 7 Dec 2026 | The earlier matchers are kept as `typed_match_claim_pre_rubric` and `nearsite_match_claim_pre_rubric`. Undo steps are in the file header |
| `20261127_agent_graph.sql` | Claims-agent step on the map | ❌ Not applied | Needed for `agentGraph` |
| `20261201_map_agent_cockpit.sql` | Read-only cockpit view | ❌ Not applied | Waits for approval: Will and Virginia to approve go-live, Fuzz to say go (per the file's header) |
| `20261202_claim_search_switch.sql` | *Search furnished homes* switch | ❌ Not applied | Same approval gate. Rollback statements are in the file header |
| `nearsite-agent/migrations/001_*.sql`, `002_harness_state.sql`, `003_comms_and_assignments.sql` | Approvals, outreach channels, agent state, the comms log and who works each claim | ❌ Not applied | Runbook S1 |

| `20261207b`, `20261208a`, `20261208b` (7–8 Dec, recorded 11 Dec) | Feedback replay, auto-options picks, room-only listings | ✅ Applied | Auto-options switch stays off. Recorded as files on 11 Dec, checked against the database byte for byte |
| `20261210a` to `20261210d`, `20261211a`, `20261211b` (recorded 11 Dec) | Louise's matching rules as test copies, and the source label | ✅ Applied (test copies) | Not used by live matching. Kept so the live rules can be checked and undone |
| `20261211c` (recorded 11 Dec) | **Louise's matching rules for Nearsite claims** | ✅ Applied, **live** | Switch: `nearsite_config.match_rules.enabled`. Set it to `false` to go back to the old behaviour exactly |
| `20261211_typed_match_rules.sql` | Hand-made claims use the same rules | ❌ **Not applied** | Tested in a rolled-back transaction. Applying it changes hand-made claims straight away, because the rules are already on |
| `20261211_ff_enrich.sql` | Furnished Finder details agent (functions and log) | ❌ Not applied | Switched off. Applies with the agent's dry run |

Every migration here is additive except `20261207_map_score_rubric.sql`, which replaces the two matcher functions and keeps copies of the old ones. The 8 Dec auto-options functions were replaced too; no earlier copy was saved, so their undo is partial (their file headers explain it). The six not yet applied are step S1 of the [runbook](docs/GO-LIVE-RUNBOOK.md).

---

## 💻 Run it locally

**You need:** Node.js **22**, npm, and the environment variables below.

```bash
git clone https://github.com/Novahavens/Interactive-map.git
cd Interactive-map
npm install
cp .env.example .env.local   # fill in the values; MONDAY_DRY_RUN=1 is already set
npm run dev                  # http://localhost:3000
```

> [!CAUTION]
> Keep **`MONDAY_DRY_RUN=1`** locally. With it on, *Add to claim* and *Send summary* log what they would send, instead of writing to the real Monday boards. A **Dry run** chip shows in the header. Reads still hit Monday.

| Script | Does |
|---|---|
| `npm run dev` | Dev server with hot reload |
| `npm run build` | Production build (also type-checks) |
| `npm run start` | Serve the production build |
| `npm run typecheck` | `tsc --noEmit` |
| `npm run test:unit` | Pure rules: phone parsing, the contact digest, Quo links and text draft, listing-edit validation, Monday formats, the availability pill, the contact log's rules, Owner said, webhook signatures, the cockpit and the search switch |

Browser and API checks run against a server on `BASE` (default `http://localhost:3012`). They mock Monday and write nothing:

| Check | Runs |
|---|---|
| `node tests/browser/live-status.mjs` · `real-data.mjs` | The map end to end, on fixtures and on the real database |
| `node tests/browser/contact-digest.mjs` | The Quo digest in every state (Quo mocked) |
| `node tests/browser/edit-listing.mjs` | The availability pill, and the edit form: validation, the exact request, success, conflicts, errors, discard prompts, keyboard use |
| `node tests/browser/contact-actions.mjs` | Call and Text on a laptop and an iPhone: links, clipboard, draft text, the "Quo didn't open" hints |
| `node tests/browser/owner-said.mjs` | The Owner said card in every state, and the Edit form filled from a call |
| `node tests/browser/cockpit.mjs` · `cockpit-in-map.mjs` | The cockpit, its switch and Send all |
| `node tests/api/edit-route.mjs` | The edit route against one mock of Monday and Supabase. Start `node tests/api/edit-route.mjs serve` and the app with `SUPABASE_URL=http://127.0.0.1:3098 SUPABASE_KEY=test MONDAY_API_URL=http://127.0.0.1:3098/v2 MONDAY_API_TOKEN=test MAP_EDIT_SECRET=test` first |
| `node tests/api/quo-webhook.mjs` | The Quo webhook, setup, backfill and the edit route's call source, against one mock of Quo, Monday and Supabase (commands in the file's header) |
| `node tests/api/contact-route.mjs` | The contact route against a mock Quo. Start `node tests/api/contact-route.mjs serve` and the app with `QUO_API_KEY=test-key QUO_API_BASE=http://127.0.0.1:3099/v1` first |

The Nearsite agent has its own tests: see [`nearsite-agent/README.md`](nearsite-agent/README.md).

---

## ⚙️ Environment variables

| Variable | Where | Notes |
|---|---|---|
| `NEXT_PUBLIC_GOOGLE_MAPS_API_KEY` | Browser | Maps JS and Places (New). **Public by design, so it must be referrer-restricted** |
| `NEXT_PUBLIC_GOOGLE_MAPS_MAP_ID` | Browser | For Advanced Markers. `DEMO_MAP_ID` works for testing only |
| `NEXT_PUBLIC_NH_EXTENSION_ID` | Browser | The messenger extension's id. Lets *Message landlord* and *Send all* reach it. Public by design: it is only an id |
| `SUPABASE_URL` · `SUPABASE_KEY` | Server | Project URL and publishable key |
| `MONDAY_API_TOKEN` | Server | Sub-items and updates are created **as the token's owner** |
| `MONDAY_PROPERTY_BOARD_ID` · `MONDAY_CLAIM_BOARD_ID` · `MONDAY_CLAIM_SUBITEM_BOARD_ID` | Server | `18415735059` · `9030696652` · `9205253360` |
| `MONDAY_DRY_RUN` | Server | `1` = never write to Monday. **Local only. Never set in Production** |
| `MONDAY_ACTIVE_CLAIM_GROUPS` · `MONDAY_TEST_CLAIM_GROUP` | Server | Optional. Which groups count as active, and the testing group |
| `MAP_EDIT_SECRET` | Server | Turns on listing edits, and the housing-agent functions. Must equal the `MAP_EDIT_KEY` row in Supabase `sync_config`. Without it the *Edit* button doesn't show |
| `MAP_EDITING` | Server | Optional kill switch: `off` hides *Edit* and refuses saves, without touching the secret |
| `QUO_API_KEY` | Server | Quo → *Settings → API* (owner or admin key). Enables contact history, the Owner said lookups, the backfill and webhook setup. The Call and Text buttons need no key |
| `QUO_MONDAY_NOTES` | Server | Optional. `on` posts the contact log's one-line notes to Monday. Default off |
| `QUO_TIMEZONE` | Server | Optional. Days and note times for the contact log. Default `America/Chicago`. The contact log's modes and the webhook keys live in Supabase `sync_config` |
| `MAP_FEATURES` | Server | Housing-agent switches: a comma list of `outside`, `bestMatch`, `chat`, `addOutside`, `submit`, `mine`, `nearsite`, `findPhone`, `templates`, `agentGraph`, `cockpit`, or `all` (everything except `cockpit`). **Not set = everything off** |
| `MAP_CHAT_URL` · `MAP_CHAT_TOKEN` | Server | For `chat` and `addOutside`: the Search Chat webhook address and its key. Never `NEXT_PUBLIC_` |
| `MAP_CHAT_USER_ID` | Server | Optional. Who the map is to the Search Chat workflow. Default `map`. Must be on its pilot list if it has one |
| `MAP_PHONE_URL` · `MAP_PHONE_TOKEN` | Server | For `findPhone`: the phone-lookup webhook, and an optional shared secret sent as `x-map-secret` |

Production and Preview have everything the map needs today. The housing agent's `MAP_FEATURES`, `MAP_CHAT_*` and `MAP_PHONE_*` are **not set yet**, which keeps it off. Never commit `.env.local`.

---

## 🚀 Deploying

Hosting is **Vercel** → team *Nova Havens* → project **[nova-havens-map](https://vercel.com/nova-havens/nova-havens-map)** (framework preset **Next.js**), connected to this repository.

| You do | Vercel does |
|---|---|
| Push a branch or open a PR | Builds a **preview** (Vercel login required to view) |
| Merge to `main` | Builds and promotes to **production**: [nova-havens-map.vercel.app](https://nova-havens-map.vercel.app) |
| Change an environment variable | Nothing until the next deploy. `NEXT_PUBLIC_*` values are baked in at build time, so *Redeploy* |
| Need to undo | *Deployments → ⋯ → Instant Rollback* |

**Where production stands (3 Dec 2026):** `main` at `f6ae94d` is deployed and READY. Its health check answers `ok`, and every housing-agent switch is off. The cockpit and claims-agent code is live but switched off.

> [!WARNING]
> Previews use the real `MONDAY_API_TOKEN`, so *Add to claim* and *Send summary* on a preview write to real claims. Test on a claim in the testing group, or set `MONDAY_DRY_RUN=1` on the **Preview** environment only.

### Google Maps setup

1. Enable the **[Maps JavaScript API](https://console.cloud.google.com/apis/library/maps-backend.googleapis.com)** and the **[Places API (New)](https://console.cloud.google.com/apis/library/places.googleapis.com)**.
2. On the key, set **Website restrictions** to `https://nova-havens-map.vercel.app/*`, `https://nova-havens-map-nova-havens.vercel.app/*`, `https://nova-havens-map-git-main-nova-havens.vercel.app/*` and `http://localhost:3000/*`. Set **API restrictions** to those two APIs only.
3. Link **billing**, or the map shows *"For development purposes only"*.
4. *(Recommended)* Create a real **Map ID** and set `NEXT_PUBLIC_GOOGLE_MAPS_MAP_ID`.

### Embedding in Monday

The app sends `Content-Security-Policy: frame-ancestors 'self' https://*.monday.com`, so it can live inside Monday:

```text
https://nova-havens-map.vercel.app/?claimId={claim item id}
```

`claim_id` and `itemId` work as aliases. Without an id, the map opens with the claims drawer one keystroke away.

---

## 🔐 Security & access

| Thing | Exposure | What protects it |
|---|---|---|
| Production URL | Anyone with the link | `noindex`. Share internally only: it shows owner contacts and can add options to claims |
| Google Maps key | In the page | Website restriction above. Keep it in place |
| `MONDAY_API_TOKEN` | Server only (Vercel *Sensitive*) | Rotate in Monday → Developers if it leaks, update Vercel, redeploy |
| `SUPABASE_KEY` | Server only | Table is RLS-locked. Functions are `SECURITY DEFINER` |
| Quo webhook | Quo's calls only | Signature-checked, keys kept in `sync_config` |
| Summary email | The searcher's own mailbox | Built server-side from Monday and Supabase. Owner contacts excluded. Preview in a sandboxed frame |
| *Search furnished homes* switch (off: needs `cockpit`) | Anyone with the link can see whether a claim's search is on and who turned it on, and can change it | The `cockpit` switch. The database functions need the server secret. Limits per device. Every change kept with a name and a time. The name is the one the device remembers, not a login. Turning it on only lets the agent start; nothing is submitted without William's approval |
| Housing agent (off by default) | Anyone with the link can read outside homes, scores, submit status, the Nearsite list and a saved phone lookup. Can ask the agent to search, add an outside home, or start a phone lookup | Each switch in `MAP_FEATURES`. The database functions need the server secret. Per-device limits. The agent's daily search budget. Agent words cleaned of phone numbers and emails |

### How a property gets its dot colour

One rule, in the database (`map_status_reason`, migration `20261022_map_status.sql`), checked in this order. The first match wins, so **red always beats green**.

| # | If… | Colour | Reason shown |
|---|---|---|---|
| 1 | The property's group is *DO NOT USE* | 🔴 red | In the DO NOT USE group |
| 2 | Its owner's approval status is *DO NOT USE* | 🔴 red | The owner is marked DO NOT USE |
| 3 | The group is the Preferred group (the typo *PREFERED* counts) | 🟢 green | In the Preferred group |
| 4 | Its owner is *Preferred* | 🟢 green | The owner is marked Preferred |
| 5 | Its owner is *Approved* | 🟢 green | The owner is marked Approved |
| 6 | *Rental History* says *Currently* or *Previously Rented* | 🟢 green | We have placed a family here before |
| 7 | The owner's email or phone is on a claim in a *placed* group | 🟢 green | We have placed a tenant with this owner before |
| 8 | Anything else, including a missing or unrecognised group | 🟡 yellow | No history with us yet |

**Placed groups** on the Claim Process Board: *Incoming Move In*, *Current Tenant*, *45 / 30 / 10 Days To Vacate*, *Moved Out (Need to collect deposit)*, *Damage Deposit Dispute*, *Moved Out/Deposit Returned*. Not counted: *New Housing Request*, *New Option Needed*, *Waiting Adjuster approval*, *Adjuster Approved / Walkthrough*, *Stuck*, *Lost*, and the testing group.

**What the team does in Monday**

- **Mark an owner** *Preferred* or *DO NOT USE* in *Approvement Status* on the landlord board. It applies to every property linked to that owner, within seconds.
- **Link properties to their owner** (*Owner Full Name* on the property, or *Property Ownership* on the owner). Only linked properties carry the owner's status.
- **Move the claim to the right group.** A claim that reaches a placed group makes its owner green within 10 minutes, or straight away when the claim-board webhook fires.
- **Keep each option's status current** on the claim. An option counts as "on a claim" while its status is To Do, Ready to Submit, Potential option, Pending details, Option Submitted, Awaiting Response, Available, See Note, FF Calendar, Selected – WON or Lease signing, and the claim is in a working or placed group.
- **Blacklist from a claim:** open the option's property, then its owner, and set the owner's *Approvement Status*. The sub-item status "DO NOT USE" only marks that one option.
- The map writes to Monday in exactly three places: the sub-item **Add to claim** creates, *Distance to Loss* on it, and *ZZ.Status = BAD LINK* plus a note from **Report bad link**. Plus Quo's notes and Last Contact Date (the contact log), and edits you save. Nothing else.

**How fast changes show**

| Change in Monday | On the map |
|---|---|
| Owner's approval status, note, phone or email | A few seconds (owner-board webhook → `monday-webhook`) |
| A property's group, owner link or details | A few seconds (`monday-webhook`) |
| A claim moves into or out of a placed group | Up to 10 minutes (`used-before-sync`; faster when the claim-board webhook fires) |
| An option's status changes, a new option, a claim changes group | Seconds (claim-board webhooks → `claim-options-sync`), otherwise within 10 minutes |
| Availability or link status from the monitor, Last Contact Date | A few seconds (`monday-webhook`) |
| Report bad link from the map | Instant on the map; the Monday write and note within a second |

`used-before-sync` keeps the previous list if Monday returns fewer than 50 contacts, so an outage can't turn every green dot yellow. Webhook URLs carry a key (`MAP_HOOK_KEY` in `sync_config`).

---

## 🩺 Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Grey map, or "Oops! Something went wrong" | Key missing, or domain not allowed (`RefererNotAllowedMapError`) | Add the domain to the key's website list; check the env var; redeploy |
| Address search shows nothing | Places API (New) not enabled or not allowed on the key | Enable it and allow it on the key |
| A property isn't on the map | The locator couldn't place it | `select * from locate_needs_review` shows why. Fix the name, city, zip or link in Monday; it is retried within a minute |
| Pin is dashed with **≈** | Placed from a listing page or a street centre | Confirm the street with the host and enter it in *Full Address* |
| Claims drawer is empty | No claims in the active groups, or the groups changed | Check the board; adjust `MONDAY_ACTIVE_CLAIM_GROUPS` |
| **Add to claim** is greyed out | No claim selected, or the property is red | Ctrl/⌘ K → pick a claim. The panel says why a property is red |
| A property is yellow but we've used the owner | Owner not linked to the property, the claim isn't in a placed group, or the email or phone differs | Link the owner; check the owner's email and phone on the claim; `select reason from properties_map_status where monday_item_id = '…'` |
| Owner marked Preferred or DO NOT USE, but the dots haven't changed | No properties linked to the owner, or the owner-board webhook is missing | Link the properties; check *Webhooks* on the landlord board for the `landlord-webhook` URL |
| No green dots for claims we placed | `used-before-sync` is failing | `select * from used_before_log order by id desc limit 5` |
| "On claim" shows a claim that was closed | The claim is still in a working group, or the sync hasn't run | Move the claim to Lost or Moved Out. `select * from claim_options_log order by id desc limit 5` |
| No contact history on the owner card | `QUO_API_KEY` not set, or the property has no owner or landlord phone | Add the key in Vercel and redeploy. Add the phone in Monday |
| "Couldn't reach Quo right now" | Quo is down, or the key was revoked (Vercel logs show `Quo /calls returned 401`) | Try again. Replace the key if it persists |
| The history misses a call we made | It came from a number outside Quo, or is within the last 10 minutes | Calls from personal phones aren't in Quo. Reopen after 10 minutes |
| **Call** opens FaceTime, Skype or nothing on a laptop | Quo isn't the default calling app on that computer | [Make Quo the default](https://support.quo.com/core-concepts/calling/click-to-call). The panel links to this when Quo doesn't answer |
| **Text** on a laptop opens Quo with an empty composer, or nothing | Quo's deep links are documented for its phone apps only | The number is on your clipboard. Paste it into *To* in Quo |
| **Call** or **Text** on a phone opens the App or Play Store | The Quo app isn't installed | Install it and sign in |
| The call or text went from the wrong Quo number | Quo uses the number selected in your app | Switch the number in Quo (top left) before calling |
| Last Contact Date didn't move after a call | Log in shadow or off mode; the call wasn't answered; the number isn't on that property; or it came from outside Quo | `select value from sync_config where key = 'QUO_LOG_MODE'`; `select state, error from contact_events order by received_at desc limit 10` |
| A Quo note went on the wrong one of an owner's properties | The owner's number is on several properties, and none is on an active claim | The date is still right; the note names the number. Delete the note in Monday if it confuses |
| No Owner said card after a call | Recording or AI summaries off for that Quo number, the call wasn't answered, or Quo hasn't finished the summary | Turn both on in Quo for the number. Reopen the property later |
| No *Edit* button on the panel | `MAP_EDIT_SECRET` not set, or `MAP_EDITING=off` | Set the secret in Vercel (it must match `sync_config` `MAP_EDIT_KEY`) and redeploy |
| Saving says "Someone changed this in Monday" | A field you edited was changed in Monday after you opened the form | Pick *Use Monday's values* or *Save mine anyway* |
| Saving says "Someone else is saving this property" | Another save on the same property is in progress (or crashed in the last 30 s) | Wait a moment and save again |
| An edit saved, but the map still shows the old value | The mirror step failed; Monday has the new value | It arrives within seconds through the Monday webhook. Reopen the property |
| I want to undo an edit | — | Edit it back on the map or in Monday. The Monday note lists the old values |
| Report bad link says "Too many reports" | 10 per person per 10 minutes, or 300 a day | Wait, or flag it on the board (ZZ.Status) |
| A reported link isn't BAD LINK on Monday | The Monday write failed and was rolled back (the map said so) | Try again. Check `MONDAY_API_TOKEN` |
| Send summary is greyed out | The claim has no options yet | Add at least one |
| "No specialist email on the claim" | *Relocation Specialist* not linked on the claim | Link the specialist in Monday, or copy and send manually |
| Nothing appears in Monday after adding | `MONDAY_DRY_RUN=1` is on (look for the chip) | Expected locally. Unset it only where real writes are intended |
| Adding or logging fails | `MONDAY_API_TOKEN` expired | Update it in Vercel and redeploy |
| **Supabase Preview** check fails on `main` with "Remote migration versions not found in local migrations directory" | The database has `20261201_road_distance` applied, but its file is only on draft PR #35 | Owner's decision. Merging PR #35 fixes the file side. Do not remove the migration from the database without the owner |
| The cockpit doesn't appear on a claim | `cockpit` not named in `MAP_FEATURES` (`all` doesn't include it), or its migrations aren't applied | Name `cockpit` only after the migrations are applied |
| The *Search furnished homes* switch can't be changed (502) | The switch's migration (`20261202`) isn't applied | Expected until it is applied |
| **Message landlord** copies the draft instead of opening the listing | The messenger extension isn't installed, or `NEXT_PUBLIC_NH_EXTENSION_ID` isn't set | Load the extension (Chrome, Developer mode, Load unpacked), set the id, redeploy |
| **Send all** says the extension didn't answer | The extension isn't installed or loaded in this Chrome, or the map doesn't know its id (`NEXT_PUBLIC_NH_EXTENSION_ID`) | Load the extension, check the id in the map's settings, and reload the map |
| A Furnished Finder listing won't open in the extension | Cloudflare blocks the cloud browser and some signed-in sessions | Open it by hand in a signed-in Chrome, then check the site's box selectors |
| *Find phone* shows off | `findPhone` not named in `MAP_FEATURES`, or `MAP_PHONE_URL` not set | Name it and set the URL, then redeploy |

---

## 🆕 What's new

### 11 December 2026

Draft PR [#54](https://github.com/Novahavens/Interactive-map/pull/54). Plain-language notes: [`docs/RELEASE-NOTES-2026-12-11.md`](docs/RELEASE-NOTES-2026-12-11.md).

| | Change |
|---|---|
| 🧾 | **Database records.** Every live database change from 7 to 11 Dec is now in `supabase/migrations/` and matches the database exactly |
| 🎯 | **Hand-made claims** will use the same matching rules as Nearsite claims (5, 10, 15, 20 miles, at most 10 options, excluded sites skipped, source on every option). Built and tested, **not yet applied** |
| 🔎 | **Automatic search** uses our own database and Furnished Finder only. Zillow, Trulia and Airbnb stay available for a person to add by hand |
| 🏠 | **Street field** holds only the house number and street. City, state and zip go in their own columns (rule built, renames not yet run) |
| 🧰 | **Furnished Finder details agent** (bedrooms, bathrooms, rent). Built and switched off; a dry run comes first |
| 📝 | **Claims agent instructions** match the agreed rules |

### December 2026

Everything here is merged to `main`. All of it is **switched off** until its switch is turned on, except the home scoring, which is live.

| | Change | PR |
|---|---|---|
| 🔎 | **Automatic outside search tightened** (live, database side). Only homes whose landlord we can reach (Furnished Finder today), within 10 miles when known, nearest first; no apartment-building pages or rooms | — |
| 🔐 | **The Nearsite robot can sign itself back in** from TinyFish's password store, on Nearsite only; every other site is still refused | [#51](https://github.com/Novahavens/Interactive-map/pull/51) |
| 💬 | **The approval card posts as our own Slack app**, *Nova Havens Claims* | [#52](https://github.com/Novahavens/Interactive-map/pull/52) |
| 🏠 | **Cockpit shows each home's rank, size, distance, rate and match** | [#49](https://github.com/Novahavens/Interactive-map/pull/49) |
| 🧮 | **The map's home scores follow the rubric**, live in the database since 7 Dec. A thin margin is flagged, not ranked last, and the first ten places go to homes that clear the margin floor | [#44](https://github.com/Novahavens/Interactive-map/pull/44), [#45](https://github.com/Novahavens/Interactive-map/pull/45) |
| 🤝 | **The hands-off claims agent, complete and switched off.** Comms log and assignments, one claim id everywhere, go-live preflight and runbook, Nearsite submit behind a safety gate, Send all in the extension | [#42](https://github.com/Novahavens/Interactive-map/pull/42) |
| 🧭 | **Hands-off claims cockpit in the map** (`cockpit`). The claim's homes, the contact ladder, the comms log and approval, the *Search furnished homes* switch per claim, and *Send all*. Migrations not applied | [#36](https://github.com/Novahavens/Interactive-map/pull/36), [#40](https://github.com/Novahavens/Interactive-map/pull/40) |
| 👤 | **William is the only approver** for Nearsite submits (was two). Who approves is config, not code | [#37](https://github.com/Novahavens/Interactive-map/pull/37) |
| 📊 | **Evidence-based scoring rubric.** Weights come from six months of closed claims. Adopted by the owner on 7 Dec 2026 | [#38](https://github.com/Novahavens/Interactive-map/pull/38) |
| 🏷️ | **Logos** for Nearsite, Zillow, Furnished Finder and Quo, in the cockpit and the map key | [#39](https://github.com/Novahavens/Interactive-map/pull/39) |

<details>
<summary><b>November 2026</b></summary>

| | Change | PR |
|---|---|---|
| 🧩 | **Housing agent on the map, merged switched off.** Outside homes (Zillow, Furnished Finder) as pins and rows, *Best match* sort, the agent chat, *Add to claim* for outside homes, submit status, *Mine / All* and a *Nearsite* tab in the claims drawer, *Find phone* and text templates. Every part is behind a switch in `MAP_FEATURES` | [#26](https://github.com/Novahavens/Interactive-map/pull/26), [#30](https://github.com/Novahavens/Interactive-map/pull/30), [#32](https://github.com/Novahavens/Interactive-map/pull/32), [#33](https://github.com/Novahavens/Interactive-map/pull/33) |
| 🟢 | **"Available now" read from the status.** The panel and the summary say *Available now* when the status says so and no later date is set | [#25](https://github.com/Novahavens/Interactive-map/pull/25) |
| 📍 | **Address field in Edit**, with Google's suggestions. Saving it moves the pin | [#24](https://github.com/Novahavens/Interactive-map/pull/24) |
| 🔕 | **Quo notes no longer email everyone who follows a Monday item.** Off by default (`QUO_MONDAY_NOTES`). Last Contact Date still moves | [#23](https://github.com/Novahavens/Interactive-map/pull/23) |

</details>

<details>
<summary><b>October 2026</b></summary>

| | Change | PR |
|---|---|---|
| 📦 | **Live source recovered into the repo.** All 24 files of production deployment `dpl_6beu23Uhss23wPB2hEJVWqAkG74r` pulled from Vercel and verified against their blob hashes. Prototype moved to `legacy/`. Vercel preset switched from Vite to Next.js | [#5](https://github.com/Novahavens/Interactive-map/pull/5), [#6](https://github.com/Novahavens/Interactive-map/pull/6) |
| 🧪 | **Monday dry-run guard** (`MONDAY_DRY_RUN=1`), `GET /api/health`, and a *Dry run* chip in the header | [#5](https://github.com/Novahavens/Interactive-map/pull/5) |
| 🗂️ | **Active Claims drawer** (shadcn Sheet and cmdk), **Ctrl/⌘ K**, claim switching without leaving the map, and **"Adding to: {claim}"** on the property panel | [#6](https://github.com/Novahavens/Interactive-map/pull/6) |
| ✉️ | **Send summary** to the relocation specialist: preview, copy, email, and a log on the Monday claim | [#7](https://github.com/Novahavens/Interactive-map/pull/7) |
| 🎨 | **shadcn/ui**, themed through the existing design tokens, so new components match light and dark mode | [#6](https://github.com/Novahavens/Interactive-map/pull/6) |
| 📍 | **Coordinates for the rest of the database.** `property-locate` places Furnished Finder listings from their own pages, and street-only and near-miss addresses through Geocodio. Area-level pins are drawn dashed with **≈** | [#10](https://github.com/Novahavens/Interactive-map/pull/10) |
| 🚦 | **Green, yellow and red dots.** Every property is exactly one colour, decided in one place (the database). Each colour has its own shape, and the legend also filters | [#13](https://github.com/Novahavens/Interactive-map/pull/13) |
| 📋 | **Claim information card** and an owner-status banner with the reason and notes. Tenant phone and email are deliberately left out: the map URL has no login | [#13](https://github.com/Novahavens/Interactive-map/pull/13) |
| 🔔 | **Owner changes reach the map in seconds** through a webhook on the owner board | [#13](https://github.com/Novahavens/Interactive-map/pull/13) |
| 🟢 | **Live status on every property**: availability, **"On claim …"**, **Last contact** and **Bad link** | [#14](https://github.com/Novahavens/Interactive-map/pull/14) |
| 🔗 | **Report bad link** from the property panel. Rate-limited, once per property per day | [#14](https://github.com/Novahavens/Interactive-map/pull/14) |
| 📞 | **Contact history from Quo** on the owner card, and a **Filters** drawer | [#15](https://github.com/Novahavens/Interactive-map/pull/15) |
| ☎️ | **Call and Text from the panel, through your own Quo.** The text comes pre-written | [#16](https://github.com/Novahavens/Interactive-map/pull/16) |
| ✏️ | **Edit listing details from the map**, written to Monday first, with a note on the item | [#17](https://github.com/Novahavens/Interactive-map/pull/17) |
| 📒 | **Calls and texts log themselves in Monday.** Last Contact Date and one short note. Live since 29 Oct, with an off switch | [#18](https://github.com/Novahavens/Interactive-map/pull/18) |
| 🗣️ | **Owner said.** Quo's AI summary shows on the panel, and **Update Monday** opens Edit already filled in | [#18](https://github.com/Novahavens/Interactive-map/pull/18) |
| 📱 | **Phone results sheet** with peek, half and expanded states | [#14](https://github.com/Novahavens/Interactive-map/pull/14) |

</details>

---

## 📌 Roadmap

**Shipped:** the map, claims drawer, pins and colours, Add to claim, Send summary, Edit listing, Report bad link, availability, Quo (call and text, contact history, contact log, Owner said), the housing agent (switched off), the cockpit (switched off), the evidence rubric (live in the database matchers since 7 Dec 2026), the claims agent with its safety gate, preflight and runbook (off), and William as the only approver.

**Waiting on a decision**

- [ ] **Apply the cockpit and claims-agent migrations.** Waits for Will and Virginia to approve go-live and Fuzz to say go.
- [ ] **Decide PR [#35](https://github.com/Novahavens/Interactive-map/pull/35) (road miles).** Its migration is already in the live database.
- [x] **Scoring rubric adopted** by the owner on 7 Dec 2026, and applied to the database matchers.
- [ ] **Say "ready to switch on"** to start the [go-live runbook](docs/GO-LIVE-RUNBOOK.md).
- [ ] **Confirm the outside-search sources:** Furnished Finder and Zillow only, or the wider list in the sourcing notes.

**Next**

- [ ] Save one Nearsite sign-in in TinyFish, then one look-only run to confirm the forms. The submit step itself is built.
- [ ] Deploy the Slack approval card ([runbook](docs/GO-LIVE-RUNBOOK.md) S7).
- [ ] Check each listing site once in a signed-in Chrome. Then decide on publishing the extension (owner's go-ahead).
- [ ] Fill in past Last Contact Dates from Quo's history (report first, then apply).
- [ ] Coverage badge: switch to `database_coverage()`.
- [ ] Grey out claims that already have options sent, in the drawer.
- [ ] *Add to claim* and the agent chat for Nearsite claims. Today they work on the Claim Process Board only.
- [ ] **Report a problem** (screenshot and note to Slack): [#12](https://github.com/Novahavens/Interactive-map/pull/12), held until the owner says merge.
- [ ] A real Google **Map ID**; optional server-only Supabase access.

---

## 🧪 Legacy prototype

[`legacy/`](legacy/) holds the **1 Sep 2026 AI Studio prototype** (Vite and Lit, sample data only). It is excluded from builds and kept for reference. The travel-time calculator and the internal-notes editor are ideas worth porting.

---

<div align="center">

Built for the Nova Havens Tech Team · owned by **Fazal Abed**

</div>
