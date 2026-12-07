# 💻 Run it locally

[← README](../../README.md) · [All documentation](../README.md)

**You need:** Node.js **22**, npm, and the environment variables in [Configuration](configuration.md).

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

The Nearsite agent has its own tests: see [`nearsite-agent/README.md`](../../nearsite-agent/README.md).
