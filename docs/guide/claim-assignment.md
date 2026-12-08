# 👥 Who works which claim

[← README](../../README.md) · [All documentation](../README.md)

This section says what the app does today, and what is not built.

## Where claims come from

| Source | Board | Label in the agent |
|---|---|---|
| Company claims (email or the website form) | Claim Process Board `9030696652` | `monday:<item id>` |
| Nearsite requests | Nearsite Claims board `18438016194` | `nearsite:<id>` |

The agent treats both alike. Each claim keeps its source label, so every home traces back to the board it came from.

## Who a claim names

Each claim carries people in Monday's columns:

- **Account manager**, **Searcher** and **Coordinator** on the Claim Process Board.
- **Assigned to** on a Nearsite claim.

## How a person finds their claims

- **Mine / All** (switch `mine`) filters the claims drawer by the name typed on this device. It matches the account manager (company claims) or *assigned to* (Nearsite). Free Nearsite claims also show under Mine.
- **Pick up** on an unowned Nearsite claim only **opens** it. It assigns nothing. Opening a claim never makes you its owner.

## Who starts the search

- **No claim is searched until someone turns on *Search furnished homes* for it** in the map (switch `cockpit`). Off is the starting state.
- Several claims can be turned on at once from the claims list.
- Turning a claim's switch off pauses the agent on that claim. Work the agent has already handed out is not recalled.

## Who gets the homes

- The agent assigns homes to the claim. The cockpit lists them, with where each landlord is on the contact ladder.
- **The searcher accepts or declines each home.** Tick to accept (the home shows *Assigned*). Cross to decline.
- **William is the only approver** for a Nearsite submit. The list lives in the agent config (`approvals.nearsite_required`).

## What is not built

- **Automatic routing** of a new claim to a particular searcher, by rule or rotation. There is none. The searcher is whoever the claim names.
- **`agent_assignments`** (claim → searcher) and the comms log are built (agent migration 003, **not applied**). Until it is applied, the cockpit shows no searcher and an empty comms log.
- **Two submit paths**, kept separate. Company claims go out by email. Nearsite claims go through the Nearsite screens ([TinyFish](nearsite-submit.md): built, off, not yet run on the real portal).
