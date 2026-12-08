---
name: nearsite-submit
description: Loads verified homes into Nova Havens' Nearsite supplier portal (Add property, following Lou's rules) and submits proposals for a Nearsite request, through an automated browser that runs one run spec at a time, each one built by our own code and checked again by the live gate. Homes are added first, then the proposal with those homes; a run that saves or submits goes ahead only after the checker passes and the approver has approved in Slack. Use this whenever someone mentions Nearsite proposals, adding a property to Nearsite, submitting options for a Nearsite request, a Nearsite look, or "claims ready to submit on Nearsite".
---

# Nearsite submit

Nearsite is where an adjuster sees our offer, so what lands there must match what we verified, to the dollar.

Nearsite has no API. An automated browser, signed in through a saved profile, does the typing. It runs a whole task from one written instruction, and nobody can stop it between two clicks. So the instruction is never written by you. Our own code writes it. This is a **run spec**.

The live gate believes no file. For every call it builds the instruction again itself and lets only that exact text through. For a run that saves or submits it also runs the checker again and reads the approval from the approvals table itself. The record and the ticket that `ns.py` writes only make a run single-use; they do not open the gate.

You have the run tool and nothing else for Nearsite: no click-by-click browser tool, no form-filling tool, no browser session of your own. Do not write or run scripts that use the agent's own library; only `scripts/ns.py` does that.

## The three kinds of run

| Phase | What it does | Writes |
|---|---|---|
| `look` | Opens Add property and the first screen of the proposal page and reads the fields, their types and their options. Types nothing, saves nothing. | none |
| `add_property` | Looks for the home by name, and if it is not there fills Add property for that one home and presses Save. | save |
| `proposal` | Picks the property by its street name, fills the proposal, compares the Review step with the expected values and presses Submit only when every one is equal. | submit |

## Before the first run

- **A person signs in, once.** The owner signs in to Nearsite on the browser provider's own setup page and saves the profile. Passwords are never typed in chat, never put in a file and never part of an instruction. You do not open that sign-in session yourself.
- The profile's name goes in the private settings file as `nearsite.browser_profile_id`. The repo holds only a placeholder; while it is the placeholder a run would not be signed in.
- To let a run sign in again on its own, the shared Nearsite login is saved in the TinyFish password store, and its item id goes in the private settings file as `nearsite.vault_credential_ids` (a list). The password never goes in a file or a chat.
- **One look.** After the first sign-in, issue and run one `look` (below). Compare what it read with `references/forms.md` and report every difference: a label that reads differently, a field we do not list, an option we do not have. Do not go on to a run that types until a person has confirmed the form map or corrected it.

## Order of work for a claim

1. **Payloads first.** `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/ns.py nearsite-payloads --claim c.json --home h.json`. If `add_property.missing` is not empty, stop and report what is missing.
2. **Plan: homes first.** `ns.py browser-plan --claim c.json --homes homes.json --inventory inventory.json`. It lists the runs in order: one `add_property` for each home that is not in our Nearsite inventory yet, then one `proposal` per home. A proposal never comes before the add-property run of its home (`after`). A plan issues nothing.
   - `inventory.json` is a list of the street names already in our Nearsite inventory: homes whose add-property run you verified earlier, and any list a person gives you. If you are not sure a home is there, leave it out. Its add-property run looks for the name first and stops without adding when it finds it.
3. **Approval before any run that types.** A run that saves or submits is issued only when the checker passes, and the checker wants the approval of every approver in config `approvals.nearsite_required`, given with the Slack button. You cannot hand it a pass. A `look` needs no approval.
   - An approval covers exact values. `ns.py slack-card --items items.json --batch-id <label>` (each item is the claim and its full home records) works the figures out itself and prints the batch id and one digest per home. The id ends in a hash of those digests. Save the whole output as `card.json`; it is the card that goes to Slack.
   - Change a home, a price, a fee or the dates after the card was made and the approval no longer covers it: make a new card and ask again.
4. **Issue one run when its turn comes.**
   - `ns.py browser-spec --phase look [--claim c.json]`
   - `ns.py browser-spec --phase add_property --claim c.json --home h.json --batch-id <batch> --batch-items card.json`
   - `ns.py browser-spec --phase proposal --claim c.json --home h.json --batch-id <batch> --batch-items card.json`
   - A look has no record: the gate builds the same look from its own config.
   - With the switches on, approvals are read from the approvals table by the batch id, and from nowhere else, and this home's digest, worked out now, must be on the card. With the switches off (a dry run), pass the approvals the dry run recorded with `--approvals approvals.json` instead.
   - For a run that saves or submits, also get its one-time ticket: `ns.py issue-ticket --action nearsite_add_property` (or `nearsite_submit`) with the same claim, home, batch id and `--batch-items`.
   - If `issued` is false, stop and report the `blockers`. Save the whole output in the run folder: you need it to check the result.
5. **Run it.** Call the automated-browser run tool with exactly the five fields in `tool_input` (`url`, `goal`, `output_schema`, `use_profile`, `profile_id`) and a fresh `session_id`. Nothing else: no saved passwords, no webhook, no extra instructions. Change one character of the goal and the gate blocks the call.
6. **Check what came back.** Save the result to a file and run `ns.py browser-verify --spec spec.json --result result.json`. Only when `passed` is true do you go on to the runs that come `after` it.
7. **How many at once.** Never more runs open at the same time than config `nearsite.browser_max_concurrent` (the plan's `max_at_once`). Runs in the same `wave` may be open together. Proposals go one at a time.

While `nearsite_writes` is off, stop after the plan and the specs: save them in the run folder and say "ready to submit, waiting on approvals and the switch". Nothing issued while the switches are off opens the gate later: once they are on, the gate checks every run again itself, and the ticket is issued again.

## When a run stops, fails or does not match

A run that saved or submitted is used up. The same run cannot be issued or sent twice, so a retry can never save or submit a second time.

- **The gate blocked the call.** Stop that step and report the reason it gave. The gate may refuse a run that was issued a moment ago, for example when the approval was taken back or the table could not be read. Never look for another route: no other browser tool, no browser session of your own, no shell command.
- **The run stopped, timed out or returned an error.** Do not run it again. It may have saved before it stopped. Run `browser-verify` on whatever came back, mark the home as needing a person and report the problems. A person looks at Nearsite before anything else happens for that home.
- **`browser-verify` names differences.** Same: mark the home as needing a person and report each difference in plain words.
- **The property is already there.** Nothing was added. Tell the person; when they confirm it is the same home with the right details, plan again with that street name in the inventory.
- **A look reports a field or option we do not list.** Report it and wait. The form map is corrected by a person, not by you.

## Rules from Lou

- Property name is the street address only (no city).
- Furnished. Max guests = 2 per bedroom. Bed sizes for every bedroom.
- Apartments need the floor.
- Up to 10 photos from the landlord's link. A run uploads no files, so photos are added by a person for now; say so in your report.
- Notice to vacate 30 days (ours), background check on.
- Contact name and number on every proposal (config `nearsite.proposal_contact`, from the private settings file; the checker blocks a proposal without it).

## What you return

JSON with: the plan, and for each run its phase, home, whether it was issued, whether the gate let it through, whether `browser-verify` passed and its problems; and the homes that need a person, each with the reason.
