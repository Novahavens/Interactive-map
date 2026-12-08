# 🏠 Housing agent (switched off)

[← README](../../README.md) · [All documentation](../README.md)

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

## Chat actions (`chat`)

| Action | Does |
|---|---|
| `open` | First thing when the chat opens. Shows the search so far |
| `message` | Asks the agent to change the search. Up to 1,000 characters |
| `reject` · `more_like` | Drop a home, or find more like it. Both need a `listingId` |
| `undo` | Goes back one search version and starts a new search (it counts against the daily budget) |

Agent words are cleaned of phone numbers and email addresses before they reach the screen.

## Add to claim for an outside home (`addOutside`)

- The map refuses first if the home has no address (409 `no_address`). That way the agent never adds a sub-item with no property behind it.
- The agent adds the home to PROPERTY DATABASE once, then adds the sub-item under the claim.
- With `MONDAY_DRY_RUN=1` it answers as if it had added the home, and sends nothing.

Limits per device: ask and add, 30 per 10 minutes. Phone lookup, 5 per hour and 200 a day overall. The agent also has its own daily search budget.
