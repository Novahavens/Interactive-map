# 🗺️ Map tour: every function

[← README](../../README.md) · [All documentation](../README.md)

## 1 · Claims

- **Ctrl/⌘ K** (or the **Claims** button) opens the claims drawer: every claim waiting on housing options, newest first.
- Search by name or address. **Show test claims** adds the testing group. Refresh reloads the list.
- Each row shows the loss address, what the family needs, how many options are already on the claim, and the **account manager**.
- Picking a claim fills the search box with its loss address, centres the map, shows its options as black pins, and puts `?claimId=…` in the URL. A refresh or a shared link opens the same claim. Opening the map from Monday with `?claimId=` does the same.

<p align="center">
  <img alt="Active claims drawer with search, test-claim toggle, refresh and option counts" src="../screenshots/claims-drawer.jpg" width="100%">
</p>

> [!NOTE]
> **"Active" means the claim is in *New Housing Request* or *New Option Needed*** on the Claim Process Board. That is set by `MONDAY_ACTIVE_CLAIM_GROUPS`, so the definition can change without a code change.

## 2 · Search and radius

1. **Search box**: Google Places autocomplete for the loss address. Picking a claim fills it in.
2. **Radius**: 5, 10 (default), 15, 20 or 30 miles.
3. **Filters**: *Pets allowed*, *Has photos*, *Rent listed*.
4. **Sort**: green first, then nearest. With `bestMatch` on, *Best match* sits beside *Nearest*.
5. **Coverage note** under the list: how many properties can't be shown because their address has no location. Nothing is hidden silently.

## 3 · Pins and colours

Every property is exactly one colour. The rule lives in the database and is checked in order, so **red always beats green**. The full rule, and how fast a change on Monday shows, is in [How a property gets its dot colour](dot-colours.md).

| Dot | Meaning |
|---|---|
| 🟢 **Used before** (circle) | We placed a tenant with this owner, or the owner is Preferred / Approved, or the property is in the Preferred group |
| 🟡 **Neutral** (diamond) | In the database, no history with us |
| 🔴 **Do not use** (square) | The group or the owner is DO NOT USE. Shown for context; can't be added to a claim |
| 🟠 **Loss** | The damaged-residence address |
| ⚫ **On this claim** | Already an option on the selected claim |
| 🔘 **7** | Several pins close together. Zoom in to split them |

The shapes let the three colours read apart without relying on red versus green. The legend also filters: tap a colour chip to hide or show it.

Each list row also shows what is known right now:

| Chip | Means |
|---|---|
| **Available now / soon**, *Unverified*, **Unavailable**, ~~Listing removed~~ | The availability monitor's last answer |
| **On claim Smith — #1234 · Option Submitted** | Already an option on another active claim. *Add to claim* asks "Add anyway?" |
| **Bad link** | The listing link is dead (reported from the map, or by the monitor) |
| **Last contact Oct 5** | *Last Contact Date* on the property |

<p align="center">
  <img alt="Map with green, yellow and red dots, the legend and filter chips, the claim information card and a green property's status banner" src="../screenshots/status-dots.jpg" width="100%">
</p>

## 4 · Results list and phone sheet

- **Desktop**: the list sits in the left rail. Hovering a row grows its pin and pans the map to it. Hovering a pin lights up its row.
- **Phone**: a bottom sheet with three heights. **Peek** shows the count and the family line, **half** keeps the map usable above it, **expanded** gives the list about 80% of the screen. Drag the handle or swipe the list. Search, radius and filters fold into one row.
- **The family at a glance** sits above the list: "2 adults · 1 child · 1 pet · 3 bd / 2 ba · move-in Nov 2".

<p align="center">
  <img alt="Phone: map with radius and pins" src="../screenshots/mobile-map.jpg" width="31%">
  &nbsp;
  <img alt="Phone: results bottom sheet at half height with the family line and status chips" src="../screenshots/mobile-sheet.jpg" width="31%">
  &nbsp;
  <img alt="Phone, dark mode: active claims drawer" src="../screenshots/mobile-claims-dark.jpg" width="31%">
</p>

> [!TIP]
> A property only shows up if its **Full Address** in the Monday PROPERTY DATABASE has a location. The footnote under the list counts the ones that don't. Fixing the address in Monday is what makes them appear.

## 5 · Property panel

Tap a pin or a row. The panel holds these parts, top to bottom:

| Part | What you get |
|---|---|
| **Availability pill** | The monitor's answer, *from Nov 1* (next availability), and when it was last checked. **date passed** warns that the date is out of date |
| **Status banner** | The colour and *why*, plus **Other claims** the property is already on |
| **Key facts** | Beds, baths, rent and pets, first |
| **Fit against this claim** | Family size, pets, FRV and move-in date, each ticked, flagged or marked unknown |
| **Cost to place** | Monthly rent, every deposit and fee, and the **move-in total** (recurring pet rent is shown but left out of it) |
| **Property, contacts, notes & links** | Beds, baths, sq ft, type, owner and landlord, listing, photo folder, *Open in Monday* |
| **Contact history (Quo)** | The owner card's history. Closed until opened. [Details](quo.md) |
| **Call · Text** | Beside each owner and landlord/PM number. [Details](quo.md) |
| **Owner said** | After an answered call, what the owner said. [Details](quo.md) |
| **Add to claim** | One sub-item on the selected claim. [Below](#6--add-to-claim) |
| **Edit** | Change listing details. [Below](#7--edit-a-listing) |
| **Report bad link** | Marks the listing link as bad. [Below](#8--report-bad-link) |

<p align="center">
  <img alt="Availability pill at the top of the panel: Available soon, from Nov 1, checked Oct 22" src="../screenshots/availability-pill.png" width="380">
  &nbsp;
  <img alt="Edit form: next availability, beds and baths, rent and fees, with a changed field showing its old value" src="../screenshots/edit-listing.png" width="380">
</p>

## 6 · Add to claim

- Creates **one** sub-item on the selected claim with status **To Do**. Never *Ready to Submit*, because a new option hasn't been vetted yet. It is linked to the property.
- Fills **Distance to Loss (mi)**: the straight-line distance from the loss address, to two decimals. Left blank if the claim has no loss address or the property isn't on the map.
- The pin turns black. One at a time is deliberate: it is the quality gate.
- Red properties can't be added, whether the group or the owner says DO NOT USE.
- Options added by hand in Monday aren't touched.

## 7 · Edit a listing

*Edit* (top right of the panel) changes:

- next availability, bedrooms, bathrooms, square feet, pets allowed, furnished, fenced yard
- monthly rent, security deposit, cleaning, admin, application and move-in fees, pet deposit, pet fee, monthly pet rent
- the listing link, terms and notes
- **Address**: start typing and pick from Google's suggestions. The pick carries the map position, so saving moves the pin and the distance.

How saving works:

1. Type your name once (it is shared with *Report bad link*), then **Save N changes**.
2. **Monday is updated first.** The map shows the new values at once, and the Monday item gets a note listing each change and who made it.
3. If someone changed the same field in Monday since you opened the form, the map shows **Monday now** next to **You entered**. Keep theirs or save yours.
4. Closing with unsaved changes asks *Discard N changes?*

Not editable here, on purpose: availability (the monitor sets it), owner and landlord contacts (they set the colour), and the name.

## 8 · Report bad link

Next to the listing link: type your name, optionally what is wrong, then **Send**. The property gets *ZZ.Status = BAD LINK* and a note on Monday. The link is struck through on the map at once. Monday's automation tells properties@. One report per property per day.

## 9 · Send summary

Appears under *The family needs* when the claim has at least one option.

<p align="center">
  <img alt="Send summary sheet: recipient and subject, email preview with every option and its move-in total, Copy and Email buttons" src="../screenshots/send-summary.jpg" width="100%">
</p>

- **Preview**: the loss address, the family's needs, then one block per option (nearest first) with rent, every fee, **move-in total**, distance, availability, and listing and photo links. **Owner contacts are left out.**
- **Email {specialist}**: copies the summary, opens your mail app addressed to the specialist with the subject filled in, and logs the summary as an update on the Monday claim. Paste and send.
- **Copy**: copies only. Nothing is logged.

> [!TIP]
> Relocation specialists are external, so a Monday @mention can't reach them. The address comes from the claim's *Specialist Email* column. If it is blank, the sheet says so and you can still copy.

## 10 · Keyboard, phone and dev pages

- **Ctrl/⌘ K** opens claims. **Esc** closes the agent chat when focus is inside it.
- Works from 360 px up, in light and dark. It follows the system theme, with a toggle.
- `/dev/*` pages are component previews for the browser tests. They answer 404 in production.
