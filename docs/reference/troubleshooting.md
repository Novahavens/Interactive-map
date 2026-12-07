# 🩺 Troubleshooting

[← README](../../README.md) · [All documentation](../README.md)

| Symptom | Likely cause | Fix |
|---|---|---|
| Grey map, or "Oops! Something went wrong" | Key missing, or domain not allowed (`RefererNotAllowedMapError`) | Add the domain to the key's website list; check the env var; redeploy |
| Address search shows nothing | Places API (New) not enabled or not allowed on the key | Enable it and allow it on the key |
| A property isn't on the map | The locator couldn't place it | `select * from locate_needs_review` shows why. Fix the name, city, zip or link in Monday; it is retried within a minute |
| Pin is dashed with **≈** | Placed from a listing page or a street centre | Confirm the street with the host and enter it in *Full Address* |
| Claims drawer is empty | No claims in the active groups, or the groups changed | Check the board; adjust `MONDAY_ACTIVE_CLAIM_GROUPS` |
| **Add to claim** is greyed out | No claim selected, or the property is red | Ctrl/⌘ K → pick a claim. The panel says why a property is red |
| A property is yellow but we've used the owner | Owner not linked to the property, the claim isn't in a placed group, or the email or phone differs | Link the owner; check the owner's email and phone on the claim; `select reason from properties_map_status where monday_item_id = '…'` |
| Owner marked Preferred or DO NOT USE, but the dots haven't changed | No properties linked to the owner, or the owner-board webhook is missing | Link the properties; check *Webhooks* on the landlord board for the `landlord-webhook` URL |
| No green dots for claims we placed | `used-before-sync` is failing | `select * from used_before_log order by id desc limit 5` |
| "On claim" shows a claim that was closed | The claim is still in a working group, or the sync hasn't run | Move the claim to Lost or Moved Out. `select * from claim_options_log order by id desc limit 5` |
| No contact history on the owner card | `QUO_API_KEY` not set, or the property has no owner or landlord phone | Add the key in Vercel and redeploy. Add the phone in Monday |
| "Couldn't reach Quo right now" | Quo is down, or the key was revoked (Vercel logs show `Quo /calls returned 401`) | Try again. Replace the key if it persists |
| The history misses a call we made | It came from a number outside Quo, or is within the last 10 minutes | Calls from personal phones aren't in Quo. Reopen after 10 minutes |
| **Call** opens FaceTime, Skype or nothing on a laptop | Quo isn't the default calling app on that computer | [Make Quo the default](https://support.quo.com/core-concepts/calling/click-to-call). The panel links to this when Quo doesn't answer |
| **Text** on a laptop opens Quo with an empty composer, or nothing | Quo's deep links are documented for its phone apps only | The number is on your clipboard. Paste it into *To* in Quo |
| **Call** or **Text** on a phone opens the App or Play Store | The Quo app isn't installed | Install it and sign in |
| The call or text went from the wrong Quo number | Quo uses the number selected in your app | Switch the number in Quo (top left) before calling |
| Last Contact Date didn't move after a call | Log in shadow or off mode; the call wasn't answered; the number isn't on that property; or it came from outside Quo | `select value from sync_config where key = 'QUO_LOG_MODE'`; `select state, error from contact_events order by received_at desc limit 10` |
| A Quo note went on the wrong one of an owner's properties | The owner's number is on several properties, and none is on an active claim | The date is still right; the note names the number. Delete the note in Monday if it confuses |
| No Owner said card after a call | Recording or AI summaries off for that Quo number, the call wasn't answered, or Quo hasn't finished the summary | Turn both on in Quo for the number. Reopen the property later |
| No *Edit* button on the panel | `MAP_EDIT_SECRET` not set, or `MAP_EDITING=off` | Set the secret in Vercel (it must match `sync_config` `MAP_EDIT_KEY`) and redeploy |
| Saving says "Someone changed this in Monday" | A field you edited was changed in Monday after you opened the form | Pick *Use Monday's values* or *Save mine anyway* |
| Saving says "Someone else is saving this property" | Another save on the same property is in progress (or crashed in the last 30 s) | Wait a moment and save again |
| An edit saved, but the map still shows the old value | The mirror step failed; Monday has the new value | It arrives within seconds through the Monday webhook. Reopen the property |
| I want to undo an edit | — | Edit it back on the map or in Monday. The Monday note lists the old values |
| Report bad link says "Too many reports" | 10 per person per 10 minutes, or 300 a day | Wait, or flag it on the board (ZZ.Status) |
| A reported link isn't BAD LINK on Monday | The Monday write failed and was rolled back (the map said so) | Try again. Check `MONDAY_API_TOKEN` |
| Send summary is greyed out | The claim has no options yet | Add at least one |
| "No specialist email on the claim" | *Relocation Specialist* not linked on the claim | Link the specialist in Monday, or copy and send manually |
| Nothing appears in Monday after adding | `MONDAY_DRY_RUN=1` is on (look for the chip) | Expected locally. Unset it only where real writes are intended |
| Adding or logging fails | `MONDAY_API_TOKEN` expired | Update it in Vercel and redeploy |
| **Supabase Preview** check fails on `main` with "Remote migration versions not found in local migrations directory" | The database has `20261201_road_distance` applied, but its file is only on draft PR #35 | Owner's decision. Merging PR #35 fixes the file side. Do not remove the migration from the database without the owner |
| The cockpit doesn't appear on a claim | `cockpit` not named in `MAP_FEATURES` (`all` doesn't include it), or its migrations aren't applied | Name `cockpit` only after the migrations are applied |
| The *Search furnished homes* switch can't be changed (502) | The switch's migration (`20261202`) isn't applied | Expected until it is applied |
| **Message landlord** copies the draft instead of opening the listing | The messenger extension isn't installed, or `NEXT_PUBLIC_NH_EXTENSION_ID` isn't set | Load the extension (Chrome, Developer mode, Load unpacked), set the id, redeploy |
| **Send all** says the extension didn't answer | The extension isn't installed or loaded in this Chrome, or the map doesn't know its id (`NEXT_PUBLIC_NH_EXTENSION_ID`) | Load the extension, check the id in the map's settings, and reload the map |
| A Furnished Finder listing won't open in the extension | Cloudflare blocks the cloud browser and some signed-in sessions | Open it by hand in a signed-in Chrome, then check the site's box selectors |
| *Find phone* shows off | `findPhone` not named in `MAP_FEATURES`, or `MAP_PHONE_URL` not set | Name it and set the URL, then redeploy |
