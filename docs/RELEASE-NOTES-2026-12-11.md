# Release notes: 11 December 2026

Draft PR: [#54](https://github.com/Novahavens/Interactive-map/pull/54)

These notes are for the team. They say what changed, what is live, and what is waiting for a yes.

## The short version

- **Live now:** the matching rules for Nearsite and hand-made claims (5, 10, 15, 20 miles, at most 10 options, excluded sites skipped, every option says where it came from). Automatic search uses Furnished Finder only, never past 20 miles. Outside homes are on the production map (Furnished Finder only, [#63](https://github.com/Novahavens/Interactive-map/pull/63)). Blank landlords on the map are fixed. Corporate claim emails go to the claims inbox.
- **Waiting for a yes:** publishing the 'Distance unknown' text for outside options; applying the Furnished Finder agent migration, then its 20-home dry run ([#64](https://github.com/Novahavens/Interactive-map/pull/64)); the street-field rule.
- **Done earlier today:** the blue "unavailable" pin on the map ([#56](https://github.com/Novahavens/Interactive-map/pull/56)).

## What changed, in plain words

### 1. Search rules

- **Nearsite claims** now search in steps of 5, then 10, 15 and 20 miles, and never past 20. Each claim gets at most 10 options, nearest first.
- **Excluded sites:** homes whose listing is on Zillow, Trulia, Airbnb, VRBO, HotPads or Realtor.com are skipped. A home with a bad or missing link is skipped too.
- **Furnished Finder** is the only outside site used by the automatic search. A person can still add a Zillow or Airbnb home by hand.
- **Source on every option:** the link text says where the home came from, for example "DB · Furnished Finder".

### 2. Hand-made claims (live since 11 Dec, 15:41 UTC)

Claims that someone types in by hand now get the same rules: at most 10 options, nearest first, never past 20 miles, excluded sites and bad links skipped, and each option says "Source: DB · <site>". It was tested again on 10 real claims just before going live, in a test that undoes itself. Options already on Monday are not touched.

Also live since 11 Dec, 15:45 UTC:

- **Automatic searches use Furnished Finder only.** Searches a person runs from Search Chat or Slack can still use Zillow.
- **Never past 20 miles in Search Chat.** "Wider" now adds 5 miles, and any radius is rounded to 5, 10, 15 or 20. A saved search can no longer hold more than 20.
- **The Furnished Finder map box stays inside 20 miles.** Before, its corners reached about 28 miles.
- **Outside options say where they came from:** "Search · Furnished Finder" when the automatic search added it, "Hand · Zillow" when a person did.
- **Blank landlords on the map fixed.** The sync asked Monday for up to 100 landlords at a time but only got 25 back, so about 355 landlords showed blank. The sync now gets all of them, and a full refresh ran straight away.

### 3. Database records

Every database change made from 7 to 11 Dec is now a file in the repo. Each file matches the live database exactly. Nothing about the live system changed in this step.

### 4. Street field (waiting for a yes)

The street field should hold only the house number and street. City, state and zip go in their own columns. A rule is built. It fills blank columns and never overwrites one. When it is not sure, it leaves the row for a person to check. Column renames are dropped: Monday headings stay as they are.

- Units (like "Apt 4") are moved to Terms and Notes, not dropped.
- Building names (like "Aurum, 2055 Main St") are dropped from the name. Someone adds the building name to Terms and Notes by hand.

### 5. Furnished Finder details agent (switched off)

A weekly job that fills blank bedrooms, bathrooms and monthly rent from Furnished Finder pages. It only fills empty cells, logs every attempt, and checks each value against a range before writing. It is switched off. Two of William's guardrails are now in the file: a stop sign (three pages in a row that can't be read or written stop the run until a person checks the log) and a daily count of what it did ([#64](https://github.com/Novahavens/Interactive-map/pull/64)). The migration is not applied yet. The first run is a dry run: it reads pages and writes nothing, and a person checks a sample by eye (rent first).

### 6. Claims agent instructions

The claims agent's written rules match the rules above. The agent is still switched off.

## What is not live yet

| Item | State | What is needed |
|---|---|---|
| Street-field rule | Built | Your yes |
| Furnished Finder agent | Built, off ([#64](https://github.com/Novahavens/Interactive-map/pull/64)) | Your yes to apply, then a 20-home dry run |
| 'Distance unknown' text for outside options | Drafted in n8n, not published | Your yes to publish |
| Amenities and availability for the Furnished Finder agent | Not decided | Your decision (William asked for them; the agent fills three fields today) |
| Owner-change automation in monday | Stopped since 2 Dec | Someone with board-admin rights re-authorises it |

## How to undo

- **Nearsite matching rules:** set `nearsite_config.match_rules.enabled` to `false`. This goes back to the old behaviour.
- **Hand-made claims:** the file header has the undo, which restores the saved copy of the old function.
- **Furnished Finder agent:** set `enabled` to `false` in its config. Its tables can be dropped (undo steps are in the file).
- **Renames:** a saved copy of the old names is the undo.

## Known gaps

- Units cannot yet be written to Terms and Notes automatically. The step that does it is not built.
- Some city and state cells hold bad data (a number in the city, a full state name). They are flagged, not fixed.
- Furnished Finder homes whose names are just an ID are outside the street-field rule.
- Rent from Furnished Finder pages has not been checked against our own numbers. The dry run is designed to do that check first.
