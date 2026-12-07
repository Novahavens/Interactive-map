# 📞 Quo: calls, texts and the contact log

[← README](../../README.md) · [All documentation](../README.md)

Quo is the phone system. The map uses it in five separate ways.

| Piece | What it does | Needs |
|---|---|---|
| **Call / Text** buttons | Open Quo on **your** device, signed in as you. The call or text goes from your own Quo number and shows in the contact history | Nothing in the map. The Quo app on your phone, or the desktop app |
| **Contact history** (owner card) | Last call (who, length, or no answer), calls and unanswered calls, texts sent and replies, and the last text. Covers the owner's and landlord/PM numbers and every Quo inbox | `QUO_API_KEY` |
| **Contact log** (webhook) | Each answered call, and any text, moves the property's **Last Contact Date** and adds one short note to the Monday item | Quo webhook (`POST /api/quo/webhook`), created by `POST /api/quo/setup` |
| **Owner said** | Quo's AI summary of the call, with what the owner said: availability, rent, deposit, pets, furnished | Quo call summaries on for that number |
| **Update Monday** | Opens **Edit** already filled from the call, each value with the sentence it came from. Nothing changes until you press Save | The Edit feature (`MAP_EDIT_SECRET`) |

<p align="center">
  <img alt="Owner card with (918) 555-0100 and (918) 555-0199, each with Call and Text buttons" src="../screenshots/quo-call-text.png" width="380">
  &nbsp;
  <img alt="The same card on a phone in dark mode, with 44px Call and Text buttons" src="../screenshots/quo-call-text-phone.png" width="200">
</p>

## Call and Text

- **Text** opens Quo's composer with a first line already typed: *Hi Jane, it's Will from Nova Havens about 12 Elm St.* Your name comes from the one typed into *Report bad link*. Without it: "this is Nova Havens".
- **On a phone** (with the Quo app): both buttons open Quo straight to the dialler or the composer. Without the app, the store opens.
- **On a laptop**: *Call* uses Quo's click-to-call. Make Quo your default calling app once (Mac: FaceTime → Settings → *Default for calls* → Quo; Windows: Settings → Default apps → TEL → Quo). *Text* copies the number and tries to open the Quo desktop app. Quo only promises the pre-filled draft on phones, so paste it if the app opens empty. If nothing opens within a couple of seconds, the panel says so.
- Tap the number itself to copy it.
- A number the map can't read as a phone number (a foreign one typed without +) keeps a plain *Call* and copy, with no *Text*.

## Contact history

- Covers the owner's and the landlord/PM's numbers, and every Quo inbox.
- Says "No calls or texts in Quo yet" when there is nothing.
- Counts end in **+** when Quo has more than the 200 calls or texts per number that the map reads.
- Up to 10 minutes behind Quo. Cached for 10 minutes per number. 120 requests per IP per minute.
- Without a Quo key there is no drawer.

## The contact log (Last Contact Date and notes)

What moves **Last Contact Date**:

| Event | Moves the date? | Monday note |
|---|---|---|
| Answered call with the owner or landlord/PM | ✅ Yes | *📞 Will called the owner · 3 min · Oct 27, 2:14 PM · (918) 555-0100 · logged from Quo* |
| Any text | ✅ Yes | *💬 The owner texted* (one a day each way) |
| Unanswered call | ❌ No | *📞 Will tried to call the owner · no answer* (one a day) |

Rules that keep it quiet:

- **One note per property per day** for texts and tries, each way.
- **Which property gets the note.** One number can sit on several properties. The one on an active claim gets it. If none is on an active claim, up to five of the owner's properties get it.
- **Retries never double-post.** Quo retries failed deliveries. The app claims each note before it posts, and a partial failure returns 503 so Quo tries again.
- **Notes to Monday are off by default** (`QUO_MONDAY_NOTES`). Monday emails every update to the people who follow an item, and the notes were reaching people who didn't need them. Last Contact Date still moves with notes off.
- **Live since 29 Oct 2026**, with an off switch. The mode (*off*, *shadow* which records only, *live*) and the pilot list live in Supabase `sync_config` (`QUO_LOG_MODE`, `QUO_LIVE_USERS`).

## Owner said

- Reads the last 3 call summaries from the past 180 days.
- The facts (available date, rent, deposit, pets, furnished, pet rent) come from simple rules, not an AI model. Contradictory facts are dropped.
- Each chip shows the sentence it came from. *More* shows the rest and Quo's next steps.
- A summary that names a street goes to that property. Otherwise the smart pick applies (see the contact log).
- *This number is on 6 properties* means: check the call was about this one before saving.
- Calls that Quo didn't summarise (recording or AI summaries off, very short calls) have no card.

## Backfill and setup (run by a person, once)

| Route | Does |
|---|---|
| `POST /api/quo/setup` | Header `x-map-secret`. Creates or keeps the Quo webhook and stores its signing key in `sync_config` |
| `POST /api/quo/backfill` | Header `x-map-secret`. `{"mode":"scan"}` proposes Last Contact Dates from Quo's history. `{"mode":"apply"}` writes the ones approved. A scan writes nothing |

Full technical reference and the go-live record: [docs/QUO-INTEGRATION.md](../QUO-INTEGRATION.md).
