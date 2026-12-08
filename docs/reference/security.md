# 🔐 Security & access

[← README](../../README.md) · [All documentation](../README.md)

| Thing | Exposure | What protects it |
|---|---|---|
| Production URL | Anyone with the link | `noindex`. Share internally only: it shows owner contacts and can add options to claims |
| Google Maps key | In the page | Website restriction ([Google Maps setup](deploying.md#google-maps-setup)). Keep it in place |
| `MONDAY_API_TOKEN` | Server only (Vercel *Sensitive*) | Rotate in Monday → Developers if it leaks, update Vercel, redeploy |
| `SUPABASE_KEY` | Server only | Table is RLS-locked. Functions are `SECURITY DEFINER` |
| Quo webhook | Quo's calls only | Signature-checked, keys kept in `sync_config` |
| Summary email | The searcher's own mailbox | Built server-side from Monday and Supabase. Owner contacts excluded. Preview in a sandboxed frame |
| *Search furnished homes* switch (off: needs `cockpit`) | Anyone with the link can see whether a claim's search is on and who turned it on, and can change it | The `cockpit` switch. The database functions need the server secret. Limits per device. Every change kept with a name and a time. The name is the one the device remembers, not a login. Turning it on only lets the agent start; nothing is submitted without William's approval |
| Housing agent (off by default) | Anyone with the link can read outside homes, scores, submit status, the Nearsite list and a saved phone lookup. Can ask the agent to search, add an outside home, or start a phone lookup | Each switch in `MAP_FEATURES`. The database functions need the server secret. Per-device limits. The agent's daily search budget. Agent words cleaned of phone numbers and emails |
