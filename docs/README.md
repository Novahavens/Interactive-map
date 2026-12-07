# Documentation

[← README](../README.md)

Everything written about the property map and the claims agent, in one index. New here? Read the [README](../README.md) first, then come back.

## Guides: what each part does

| Page | What it covers |
|---|---|
| [Map tour](guide/map-tour.md) | Every function of the map: claims, search and radius, pins, the results list, the property panel, Add to claim, Edit, Report bad link, Send summary, keyboard and phone |
| [How a property gets its dot colour](guide/dot-colours.md) | The one rule behind red, green and yellow, what the team does in Monday, and how fast a change shows |
| [Quo](guide/quo.md) | Call and Text, contact history, the contact log, Owner said, the backfill |
| [Outside homes and phone numbers](guide/outside-homes.md) | Where outside listings and owner phone numbers come from, how the search is ordered, known limits |
| [Who works which claim](guide/claim-assignment.md) | Where claims come from, who a claim names, who starts the search, who gets the homes |
| [How homes are ranked](guide/ranking.md) | The scoring rubric in short |
| [Housing agent](guide/housing-agent.md) | The switched-off map features: outside homes, Best match, chat, Add to claim for outside homes |
| [Claims agent and cockpit](guide/claims-agent-and-cockpit.md) | The hands-off flow, what the cockpit shows, the search switch, the safety locks, going live |
| [Nearsite submit](guide/nearsite-submit.md) | The automated browser step: why it is needed, what it does, how it is kept safe |

## Reference: how it is built and run

| Page | What it covers |
|---|---|
| [Architecture](reference/architecture.md) | The system diagram, a searcher's flow end to end, the tech stack, the project tree |
| [API routes](reference/api.md) | Every route under `/api` |
| [Data](reference/data.md) | The Monday boards, the Supabase tables and functions, and which migrations are applied |
| [Development](reference/development.md) | Running it locally, every script, the browser and API checks |
| [Configuration](reference/configuration.md) | Every environment variable |
| [Deploying](reference/deploying.md) | Vercel, Google Maps setup, embedding in Monday |
| [Security and access](reference/security.md) | What is exposed and what protects it |
| [Troubleshooting](reference/troubleshooting.md) | Symptoms and fixes |

## Operations and specs

| Page | What it covers |
|---|---|
| [Go-live runbook](GO-LIVE-RUNBOOK.md) | Steps S0 to S8 to switch the claims agent on, the kill switches, the undo for each step |
| [Hands-off claims flow](HANDS-OFF-CLAIMS-FLOW.md) | The agreed flow in plain words, and who decides what |
| [PRD: hands-off go-live](PRD-hands-off-go-live.md) | The build spec for the claims agent, with requirement ids |
| [Scoring rubric](scoring-rubric.md) | How homes are ranked, in full, and what changed in the database |
| [Listing edits](LISTING-EDITS.md) | How an edit on the map reaches Monday and Supabase |
| [Quo integration](QUO-INTEGRATION.md) | How the map talks to Quo, in detail |
| [Roadmap](ROADMAP.md) | What is next and what is waiting on a decision |
| [Changelog](../CHANGELOG.md) | What changed and when |

## Elsewhere in the repo

| Page | What it covers |
|---|---|
| [`nearsite-agent/README.md`](../nearsite-agent/README.md) | The claims agent: layout, safety gate, how to verify |
| [`nearsite-agent/extension/README.md`](../nearsite-agent/extension/README.md) | The messenger extension: Message landlord and Send all |
| [`CONTRIBUTING.md`](../CONTRIBUTING.md) | How to propose a change |
| [`SECURITY.md`](../SECURITY.md) | How to report a vulnerability |
| [`AGENTS.md`](../AGENTS.md) · [`CLAUDE.md`](../CLAUDE.md) | Working rules and past decisions, for AI agents |
| [`video-tutorial/`](../video-tutorial/) · [`video-claims-flow/`](../video-claims-flow/) | How the two videos were made, and how to rebuild them |

## History

Kept for the record. These describe work that is finished.

| Page | What it covers |
|---|---|
| [Build plan](BUILD-PLAN.md) | The October 2026 plan. Every phase is done |
| [PRD: claims drawer and specialist summary](PRD-claims-drawer-and-specialist-summary.md) | The October 2026 spec. All shipped |
| [`PHASE_TWO_IMPLEMENTATION.md`](../PHASE_TWO_IMPLEMENTATION.md) | The phase two implementation guide |
| [`legacy/`](../legacy/) | The retired 1 Sep 2026 AI Studio prototype |
