# ⚙️ Environment variables

[← README](../../README.md) · [All documentation](../README.md)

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
