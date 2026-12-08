<div align="center">

# 🗺️ Nova Havens · Property Map

**Find temporary housing near a family's damaged home, shortlist it on the claim, and send it to the relocation specialist. All in one screen.**

[![CI](https://github.com/Novahavens/Interactive-map/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Novahavens/Interactive-map/actions/workflows/ci.yml)
[![Live app](https://img.shields.io/badge/live-nova--havens--map.vercel.app-000000?logo=vercel&logoColor=white)](https://nova-havens-map.vercel.app)
[![Next.js](https://img.shields.io/badge/Next.js-15-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org)
[![React](https://img.shields.io/badge/React-19-149ECA?logo=react&logoColor=white)](https://react.dev)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.9-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org)
[![shadcn/ui](https://img.shields.io/badge/shadcn%2Fui-Radix%20%2B%20cmdk-000000?logo=shadcnui&logoColor=white)](https://ui.shadcn.com)
[![Supabase](https://img.shields.io/badge/Supabase-PostGIS-3ECF8E?logo=supabase&logoColor=white)](https://supabase.com)
[![monday.com](https://img.shields.io/badge/monday.com-system%20of%20record-FF3D57?logo=mondaydotcom&logoColor=white)](https://monday.com)
[![Google Maps](https://img.shields.io/badge/Google%20Maps-JS%20%2B%20Places%20(New)-4285F4?logo=googlemaps&logoColor=white)](https://developers.google.com/maps/documentation/javascript)

[**Open the map**](https://nova-havens-map.vercel.app) · [Quick start](#-quick-start) · [Features](#-features) · [How it works](#-how-it-works) · [Status](#-status-board) · [Documentation](#-documentation) · [Start here](#-start-here) · [Contributing](#-contributing)

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/hero-dark.jpg">
  <img alt="The property map: active claim in the header, loss-centred radius with priced pins, results list on the left and the property panel with fit checks and move-in total on the right" src="docs/screenshots/hero-light.jpg" width="100%">
</picture>

<sub>All screenshots and videos use fictional demo claims and properties.</sub>

<br>

<a href="https://nova-havens-map.vercel.app/video/property-map-tutorial.mp4"><img alt="Watch the tutorial: every function of the map in about two minutes" src="docs/video/tutorial-poster.jpg" width="72%"></a>

<sub>▶ <b><a href="https://nova-havens-map.vercel.app/video/property-map-tutorial.mp4">Watch the tutorial</a></b> (2 min 14 s, narrated with captions) · every function, one claim start to finish · <a href="video-tutorial/">how it was made</a> · older <a href="https://nova-havens-map.vercel.app/video/property-map-launch.mp4">77 s launch video</a><br>
▶ <b><a href="https://nova-havens-map.vercel.app/video/claims-flow.mp4">How a claim moves through the map</a></b> (74 s, narrated) · the hands-off flow, from a new claim to a submitted option · <a href="video-claims-flow/">how it was made</a></sub>

</div>

---

> [!IMPORTANT]
> **`main` deploys to production.** Anything marked *switched off* is in the code but does nothing on the live map until its switch is named in the hosting settings. See the [status board](#-status-board) for what is live today.

---

## 🗂️ Contents

- [At a glance](#-at-a-glance)
- [Features](#-features)
- [Quick start](#-quick-start)
- [Configuration](#-configuration)
- [How it works](#-how-it-works)
- [Status board](#-status-board)
- [Start here](#-start-here): for a person or an AI agent picking the repo up
- [Documentation](#-documentation)
- [Testing](#-testing)
- [Deploying](#-deploying)
- [Security](#-security)
- [Contributing](#-contributing)
- [Roadmap and changelog](#-roadmap-and-changelog)
- [License](#-license)

---

## 🧭 At a glance

Nova Havens places families in furnished homes while their own home is repaired after an insurance claim. This repo is the tool the team does that with: a map of every home we know, tied to the claim being worked.

| 1 · Find | 2 · Shortlist | 3 · Send |
|---|---|---|
| Pick a claim with **Ctrl/⌘ K**. The map shows every mapped home within 5–30 miles, coloured by our history with it. | Check fit and the move-in total in the panel, then **Add to claim** with one tap. | **Send summary** to the relocation specialist. It is logged on the Monday claim. |

Behind the scenes:

- **Monday is the source of truth.** The map reads the boards, adds sub-items and posts updates. It never changes a property or claim on its own.
- **Quo** handles calls and texts with owners, and keeps Monday's *Last Contact Date* up to date.
- **Outside homes** from Furnished Finder and Zillow, and the **housing agent** that finds them, are built and switched off.
- **The claims agent** (Nearsite) ranks homes, drafts landlord messages and submits only after William approves. Built and switched off.

**Design rules the code follows**

- **A person starts it and a person approves it.** The agent only searches and drafts in between.
- **New work ships switched off.** Every feature has a named switch, and the default is off.
- **Secrets stay on the server.** The browser only talks to `/api/*`.
- **No surprises on the boards.** The map never edits a property or a claim by itself.

---

## ✨ Features

**Live today**

| Feature | What it does | Guide |
|---|---|---|
| Claims drawer | Pick a claim with **Ctrl/⌘ K**. The map centres on the damaged home and draws a 5 to 30 mile radius | [Map tour](docs/guide/map-tour.md) |
| Pins and results | Every mapped home in range, coloured by our history with it, with a sortable list beside the map | [Map tour](docs/guide/map-tour.md) |
| Property panel | Fit checks against the claim, the move-in total, owner contacts and availability | [Map tour](docs/guide/map-tour.md) |
| Add to claim · Send summary | One tap adds the home to the claim on Monday. The summary goes to the relocation specialist and is logged on the claim | [Map tour](docs/guide/map-tour.md) |
| Edit listing · Report bad link | Fix a home's details from the map, or flag a dead listing link | [Listing edits](docs/LISTING-EDITS.md) |
| Quo calls and texts | Call or text an owner from the panel, see the contact history, and keep Monday's *Last Contact Date* current | [Quo](docs/guide/quo.md) |
| Home scoring | Homes are ranked by a rubric built from six months of closed claims | [How homes are ranked](docs/guide/ranking.md) |
| Phone and Monday | Works on a phone, and embeds inside a Monday board | [Deploying](docs/reference/deploying.md) |

**Built and switched off**

| Feature | What it does | Guide |
|---|---|---|
| Housing agent | Outside homes from Furnished Finder and Zillow, *Best match* sort, an agent chat, phone lookup and text templates | [Housing agent](docs/guide/housing-agent.md) |
| Claims cockpit | One screen per claim: the *Search furnished homes* switch, the ranked homes with how well each fits, the contact ladder, the comms log, *Send all* and the approval | [Claims agent and cockpit](docs/guide/claims-agent-and-cockpit.md) |
| Claims agent | Ranks homes, texts and calls landlords, and submits to Nearsite only after the approver signs off in Slack. Every outward step passes a safety gate | [Agent README](nearsite-agent/README.md) |
| Nearsite submit | An automated browser adds the homes, then the proposal | [Nearsite submit](docs/guide/nearsite-submit.md) |

---

## 🚀 Quick start

**You need:** Node.js **22** and npm. Python 3.12 only if you work on the claims agent.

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
| `npm run test:unit` | The pure rules, with no network |

No keys to hand? The component previews under `/dev/*` (for example `/dev/cockpit`) render on made-up data. They are what the browser tests drive, and they answer 404 in production.

More in [Development](docs/reference/development.md): every script, the browser and API checks, and how to run each one.

---

## ⚙️ Configuration

The map reads its settings from environment variables. These are enough to boot it:

| Variable | Where | What it is |
|---|---|---|
| `NEXT_PUBLIC_GOOGLE_MAPS_API_KEY` | Browser | Maps JS and Places (New). Public by design, so restrict it by website |
| `NEXT_PUBLIC_GOOGLE_MAPS_MAP_ID` | Browser | For Advanced Markers. `DEMO_MAP_ID` works for testing only |
| `SUPABASE_URL` · `SUPABASE_KEY` | Server | Project URL and publishable key |
| `MONDAY_API_TOKEN` | Server | Reads the boards. Writes are made as the token's owner |
| `MONDAY_DRY_RUN` | Server | `1` = never write to Monday. Local only |

Everything else is optional and off by default. `MAP_FEATURES` names the switched-off features to turn on; **not set means everything is off**. The full list, with what each one enables, is in [Configuration](docs/reference/configuration.md).

Never commit `.env.local`. Keys go into each service's own settings page, never into a commit, an issue or a pull request.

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
- Dotted lines are optional or switched off.

| Layer | What we use |
|---|---|
| App | **Next.js 15** (App Router) · **React 19** · **TypeScript 5.9** |
| UI | **Tailwind CSS 4** · **shadcn/ui** (Radix, **cmdk**) · `lucide-react` |
| Map | Google Maps JS · Advanced Markers · `@googlemaps/markerclusterer` · Places API (New) |
| Data | Supabase Postgres + PostGIS · monday.com GraphQL API (server only) |
| Agents | Python · LangGraph harness (claims agent) · Chrome MV3 extension (messenger) |
| Hosting | Vercel, Node 22 |

The full picture, with a searcher's flow end to end and the project tree, is in [Architecture](docs/reference/architecture.md). The routes are in the [API reference](docs/reference/api.md) and the boards and tables in [Data](docs/reference/data.md).

---

## 📊 Status board

Checked on 7 Dec 2026 against the live `/api/health`, which answers `ok` with every housing-agent switch off. Everything in the hands-off flow is now built and switched off; turning it on is the [go-live runbook](docs/GO-LIVE-RUNBOOK.md), which starts on the owner's word.

| Part | State | How to turn it on |
|---|---|---|
| Map, claims drawer, filters, pins, property panel | ✅ **Live** | — |
| Add to claim · Send summary · Edit listing · Report bad link | ✅ **Live** | — |
| Quo: Call / Text, contact history, Last Contact Date, Owner said | ✅ **Live** | Contact history needs `QUO_API_KEY` |
| Home scoring in the database (the [rubric](docs/guide/ranking.md)) | ✅ **Live** since 7 Dec 2026 | — |
| Housing agent: outside homes, Best match, chat, add outside, submit status, Mine / All, Nearsite tab, Find phone, text templates | ⏸ Built, **off** | `MAP_FEATURES` ([details](docs/guide/housing-agent.md)) |
| Claims-agent step on the map (`agentGraph`) | ⏸ Built, **off**. Migration **not applied** | `MAP_FEATURES` + migration ([runbook](docs/GO-LIVE-RUNBOOK.md) S1, S2) |
| Hands-off cockpit and *Search furnished homes* (`cockpit`) | ⏸ Built, **off**. Two migrations **not applied** | `MAP_FEATURES` names `cockpit` (`all` leaves it off) + migrations ([runbook](docs/GO-LIVE-RUNBOOK.md) S1, S2) |
| Comms log and who works each claim (`agent_comms`, `agent_assignments`) | ⏸ Built, **off**. Migration **not applied** | Agent migration 003 ([runbook](docs/GO-LIVE-RUNBOOK.md) S1) |
| Nearsite submit through TinyFish | ⏸ Built and tested against a stand-in, **off**. **Not yet run on the real Nearsite**: needs one saved sign-in and a look-only run to confirm the forms | [Runbook](docs/GO-LIVE-RUNBOOK.md) S8 |
| Messenger extension (Message landlord, Send all) | ⏸ Built, unpublished. Send all's batch is in the bundled extension; its own send setting is off by default, so it fills and a person presses Send. Site boxes not yet checked in a signed-in Chrome | Load unpacked; not on the Chrome Web Store ([runbook](docs/GO-LIVE-RUNBOOK.md) S6) |
| Slack approval card | ⏸ Built and tested, **not deployed** | [Runbook](docs/GO-LIVE-RUNBOOK.md) S7 |
| Road miles for *Distance to Loss* | 🚧 Draft [PR #35](https://github.com/Novahavens/Interactive-map/pull/35). Its migration is already in the live database ([database status](docs/reference/data.md#-database-status)) | Not merged |

---

## 🚦 Start here

For a person or an AI agent picking this repo up cold. Read this section first; it tells you what is live, what to read, where each part lives and what you may not do.

### What this repo is

One Next.js app (the **property map**) plus one Python plugin (the **claims agent**, in `nearsite-agent/`). Together they take a housing claim from arrival to a submitted option. The map is live. The claims agent is built and switched off.

### Where things stand (7 Dec 2026)

- **Live:** the map, Quo call and text, claim intake, and the home scoring in the database (the rubric, applied 7 Dec 2026).
- **Built and off:** the housing-agent features, the cockpit, the claims agent, landlord texts and AI calls, Send all, the Slack approval, the Nearsite submit.
- **Not applied:** six database migrations for the agent and the cockpit ([Database status](docs/reference/data.md#-database-status)).
- **Go-live** starts only when the owner says **"ready to switch on"**, and then follows [docs/GO-LIVE-RUNBOOK.md](docs/GO-LIVE-RUNBOOK.md) one step at a time.

### Read in this order

| # | File | What it gives you |
|---|---|---|
| 1 | [`CLAUDE.md`](CLAUDE.md) (same text in [`AGENTS.md`](AGENTS.md)) | The working rules and every past decision with its reason |
| 2 | This README, then [`docs/README.md`](docs/README.md) | What is live and how to run it, then the index of every guide and reference page |
| 3 | [`docs/GO-LIVE-RUNBOOK.md`](docs/GO-LIVE-RUNBOOK.md) | The go-live steps S0 to S8, the kill switches, the undo for each step |
| 4 | [`docs/PRD-hands-off-go-live.md`](docs/PRD-hands-off-go-live.md) | The build spec for the claims agent, with requirement ids |
| 5 | [`docs/HANDS-OFF-CLAIMS-FLOW.md`](docs/HANDS-OFF-CLAIMS-FLOW.md) | The agreed flow in plain words, and who decides what |
| 6 | [`docs/scoring-rubric.md`](docs/scoring-rubric.md) | How homes are ranked, and what changed in the database |
| 7 | [`nearsite-agent/README.md`](nearsite-agent/README.md) | The claims agent: layout, safety gate, how to verify |
| 8 | [`.10x/status.md`](.10x/status.md) | Step-by-step history of what was built and checked |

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
| Cockpit and agent routes | `app/api/claim/[claimId]/cockpit`, `agent`, `search-switch`; `app/api/claims/search-switch` | [API routes](docs/reference/api.md) |
| Claims agent engine | `nearsite-agent/lib/nearsite_core/` | `harness.py` (steps), `runtime.py`, `checker.py`, `rubric.py` |
| Safety gate | `nearsite-agent/hooks/live_gate.py`, `hooks.json` | The docstring at the top of `live_gate.py` |
| Agent commands | `nearsite-agent/scripts/` | `ns.py` (the CLI), `preflight.py`, `verify_all.sh`, `dry_run.py` |
| Agent skills and sub-agents | `nearsite-agent/skills/`, `nearsite-agent/agents/` | `skills/nearsite-orchestrator/SKILL.md` |
| Agent settings | `nearsite-agent/config/agent-config.json` | Real values live in a private overlay, never here |
| Nearsite submit | `nearsite-agent/lib/nearsite_core/browser_submit.py`, `skills/nearsite-submit/` | `skills/nearsite-submit/references/forms.md` |
| Slack approval handler | `nearsite-agent/handlers/slack-approvals/` | `logic.mjs` |
| Messenger extension (Send all) | `nearsite-agent/extension/` | `README.md` in that folder |
| Database changes for the map | `supabase/migrations/` | [Database status](docs/reference/data.md#-database-status) |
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
| monday.com | Claims and property boards (the source of truth) | [Data sources](docs/reference/data.md#-data-sources) |
| Quo | Calls, texts, AI calls | [Quo](docs/guide/quo.md) |
| n8n | Claim intake and the Nearsite workflows | Address kept out of this repo |
| TinyFish | Automated browser for the Nearsite submit | [TinyFish](docs/guide/nearsite-submit.md) |
| Slack | The approver's Approve button | [Runbook](docs/GO-LIVE-RUNBOOK.md) S7 |

### First moves for an agent

1. Read the files in the table above, in order.
2. Confirm the state yourself, read-only: production health, open pull requests, which migrations are applied.
3. Tell the owner what you found and what you plan to do. Then wait for their word before changing anything outside this repo.

---

## 📚 Documentation

Everything is indexed in [`docs/README.md`](docs/README.md).

| If you want to… | Read |
|---|---|
| Learn every function of the map | [Map tour](docs/guide/map-tour.md) · [Dot colours](docs/guide/dot-colours.md) |
| Understand calls, texts and the contact log | [Quo](docs/guide/quo.md) · [Quo integration notes](docs/QUO-INTEGRATION.md) |
| See where outside homes and phone numbers come from | [Outside homes](docs/guide/outside-homes.md) |
| Know who works which claim | [Claim assignment](docs/guide/claim-assignment.md) |
| Understand the switched-off agents | [Housing agent](docs/guide/housing-agent.md) · [Claims agent and cockpit](docs/guide/claims-agent-and-cockpit.md) · [Nearsite submit](docs/guide/nearsite-submit.md) |
| See how homes are ranked | [Ranking](docs/guide/ranking.md) · [Scoring rubric](docs/scoring-rubric.md) |
| Understand the system | [Architecture](docs/reference/architecture.md) · [API routes](docs/reference/api.md) · [Data](docs/reference/data.md) |
| Run, configure and ship it | [Development](docs/reference/development.md) · [Configuration](docs/reference/configuration.md) · [Deploying](docs/reference/deploying.md) |
| Fix something | [Troubleshooting](docs/reference/troubleshooting.md) |
| Take the claims agent live | [Go-live runbook](docs/GO-LIVE-RUNBOOK.md) · [Hands-off claims flow](docs/HANDS-OFF-CLAIMS-FLOW.md) |
| Work on the claims agent | [`nearsite-agent/README.md`](nearsite-agent/README.md) |

---

## 🧪 Testing

CI runs two jobs on every pull request, with no secrets and every live action off: **Map** (typecheck, unit tests, build, browser suites on mocked routes) and **Nearsite agent** (engine, safety gate, handlers, extension, migrations on an in-memory Postgres, and a dry run on fictional claims).

Run the same checks yourself with the commands under [How to check your work](#how-to-check-your-work). Each browser and API check is listed in [Development](docs/reference/development.md).

---

## 🚢 Deploying

Hosting is Vercel. A branch or a pull request builds a preview; a merge to `main` builds and promotes to production. Undo with *Instant Rollback*. Google Maps setup, embedding in Monday and the preview warning are in [Deploying](docs/reference/deploying.md).

---

## 🔐 Security

- To report a vulnerability, follow [`SECURITY.md`](SECURITY.md). Please do not post the details in a public issue.
- What is exposed and what protects it, item by item, is in [Security and access](docs/reference/security.md).
- This repo is public. It holds no secrets, phone numbers or business figures, and it must stay that way.

---

## 🤝 Contributing

Read [`CONTRIBUTING.md`](CONTRIBUTING.md) first. In short:

1. Branch from `main`.
2. Keep every new feature behind a switch that is off by default.
3. Run the [checks](#how-to-check-your-work) before you push.
4. Open the pull request as a **draft**. It merges on the owner's word, because `main` deploys to production.

AI agents working in this repo follow [`AGENTS.md`](AGENTS.md) (the same text as [`CLAUDE.md`](CLAUDE.md)).

---

## 📌 Roadmap and changelog

- What is next, and what is waiting on a decision: [Roadmap](docs/ROADMAP.md).
- What changed and when: [Changelog](CHANGELOG.md).
- [`legacy/`](legacy/) holds the **1 Sep 2026 AI Studio prototype** (Vite and Lit, sample data only). It is excluded from builds and kept for reference. The travel-time calculator and the internal-notes editor are ideas worth porting.

---

## 📄 License

This repository does not carry an open-source license yet. Until one is added, the code is published for reference and normal copyright applies: you may read it, but you have no license to copy, change or redistribute it.

---

<div align="center">

Built for the Nova Havens Tech Team · owned by **Fazal Abed**

</div>
