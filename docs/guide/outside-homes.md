# 🌐 Outside homes and phone numbers

[← README](../../README.md) · [All documentation](../README.md)

Our own database comes first. Outside sources fill the gap, and the map names where each home came from.

## Where each piece comes from

| # | Source | What it gives | How it's reached | Switch | State |
|---|---|---|---|---|---|
| 1 | **Our PROPERTY DATABASE** (Monday mirror) | Every property we hold, with pins and history | Supabase functions | always | ✅ Live |
| 2 | **Furnished Finder** and **Zillow** | Outside homes, as Z and F pins and rows | The **Search Chat** workflow in n8n (`MAP_CHAT_URL`) runs the search and answers when it is done (up to about two minutes) | `outside`, `chat` | ⏸ Off |
| 3 | **Coordinates** for listings | Exact or approximate pins | `property-locate` reads Furnished Finder listing pages through **Firecrawl**. **US Census** and **Geocodio** place street addresses | always (server job) | ✅ Live |
| 4 | **A landlord's reply** | Fills in a missing Furnished Finder address. Paste the reply into the outside panel | `POST /api/outside/[listingId]/landlord-reply` | `outside` | ⏸ Off |
| 5 | **Owner phone lookup** | A phone number for a property that has none | Your phone-lookup webhook (`MAP_PHONE_URL`, optional `MAP_PHONE_TOKEN`). Its provider is not named in this repository | `findPhone` | ⏸ Off |
| 6 | **Listing messages** | A drafted message in the listing's own messenger | The **Messenger extension** (Chrome, unpublished) opens the listing beside the map and fills the box. It never presses Send | — | 🚧 Not published |
| 7 | **Send all** | One tap opens the listings with no number and fills each drafted site message. Furnished Finder and Zillow only; up to 10 per batch | The same extension. Its own send setting is off to begin with: it fills, a person presses Send and marks the home as sent. Site boxes not yet checked in a signed-in Chrome | `cockpit` | ⏸ Built, off |
| 8 | **Address search** | Autocomplete for the loss address and the edit form | Google Places (New) and Maps JavaScript | always | ✅ Live |

## How the outside search is ordered

1. **Our homes first.** Outside homes are searched only when ours fall short.
2. **The agreed flow (1 Dec 2026) names Furnished Finder and Zillow.**
3. The agent's sourcing notes (`nearsite-agent/skills/home-sourcing`) also list Airbnb, VRBO and Facebook Marketplace as later fallbacks. **Confirm before switching on** whether the search should use them.

An outside home is marked *unverified* until its landlord confirms. Nothing is messaged from the map until someone presses Send in the listing's own site.

## Known limits

- **Furnished Finder refused the cloud browser** (Cloudflare). Its listing pages are read through Firecrawl, and the messenger extension runs in a signed-in Chrome.
- **Most Furnished Finder homes have no coordinates.** They show as dashed, approximate pins (≈) or as rows only.
- **Outside homes carry no score yet.** Rank orders them.
- **The message boxes' selectors are a first guess.** Each site's box must be checked once in a signed-in Chrome. If a box isn't found, the extension copies the draft to the clipboard and tells the person to paste it.
