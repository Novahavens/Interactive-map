# 🧱 How it works

[← README](../../README.md) · [All documentation](../README.md)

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

## Tech stack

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

## Project structure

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
