# How a property gets its dot colour

[← README](../../README.md) · [All documentation](../README.md)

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
