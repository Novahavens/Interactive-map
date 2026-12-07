# Changelog

[← README](README.md) · [All documentation](docs/README.md)

## December 2026

Everything here is merged to `main`. All of it is **switched off** until its switch is turned on, except the home scoring, which is live.

| | Change | PR |
|---|---|---|
| 📖 | **The docs are reorganised.** A shorter README as the front door, the guides and reference pages under `docs/`, and new `CONTRIBUTING.md`, `SECURITY.md` and this changelog. Nothing from the old README was dropped | [#50](https://github.com/Novahavens/Interactive-map/pull/50) |
| 🏠 | **The cockpit shows what is known about each home**: its rank, size, distance, rate per day and match score, and the approval tab lists the homes being approved. A landlord's no is never hidden by the listing's dates. Switched off | [#49](https://github.com/Novahavens/Interactive-map/pull/49) |
| 🎬 | **A 74-second narrated video** of how a claim moves through the map | [#48](https://github.com/Novahavens/Interactive-map/pull/48) |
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
