# Scoring rubric for housing options

How the claims agent ranks homes for a claim, and how it orders claims by urgency.

The weights were set from six months of our own finished claims (June to November 2026): which claims closed, which were lost, and which home the client chose out of the homes sent. The figures behind the weights are in a private report, not in this public repository. This page holds the rubric itself.

**The claims agent stays off until go-live.** This changes ranking only and sends nothing. The owner adopted this rubric on 7 Dec 2026. The map's own scores (Supabase) change only when their migration is applied; it is described at the end.

## What the history showed, in words

- **Close to the loss address.** The chosen home is usually one of the closest sent, and claims with a very close option close more often. When the closest home and the cheapest home were different homes, the closest one was chosen far more often.
- **The right size.** Exact bedrooms, then enough bathrooms, is what the chosen home has that the other homes on the same claim often lack.
- **A fast first option.** Sending the first option within a few hours of the claim arriving helps. Sending it merely "within a day" does not.
- **A backup about a day later.** Claims that closed got their second option much sooner than claims that died.
- **Not price.** The cheaper home is not chosen more often. Margin matters to us, but it is not why a client says yes.

## The score

**Home score** = 0.35·D + 0.25·S + 0.15·R + 0.10·A + 0.10·N + 0.05·M (each part 0 to 100).

| Part | Weight | In short |
|---|---|---|
| Distance to the loss | **35** | Full marks within 2 mi, 60 at 5 mi, 40 at 10, 20 at 20, 0 at 50 |
| Size fit | **25** | Exact bedrooms 100, one extra 60, more 35; minus points for missing bathrooms |
| Speed to send | **15** | Our home, checked and priced: 100; outside listing waiting on a landlord: 40 |
| Availability | **10** | Free by move-in 100; not checked 50 |
| Needs (pets, notes) | **10** | Each need met, unknown, or missing |
| Margin | **5** | Kept as a business rule, not as a reason we win |

The code is `nearsite-agent/lib/nearsite_core/rubric.py`.

| Part | Formula |
|---|---|
| **D** distance, d in miles | d ≤ 2: 100 · 2–5: 100 − 13.33·(d−2) · 5–10: 60 − 4·(d−5) · 10–20: 40 − 2·(d−10) · 20–50: 20 − 0.667·(d−20) · > 50: 0 · unknown: 30 |
| **S** size fit | bedrooms: exact 100, +1 60, +2 or more 35, unknown 50, fewer → hard filter; minus 50 if a full bathroom or more short, minus 20 if half a bathroom short; floor 0 |
| **R** speed to send | our home, availability checked and rent known 100 · our home needing a check 70 · outside listing we can reach 40 · outside listing with no contact path 15 |
| **A** availability | free by move-in 100 · free 1–3 days after 80 · 4–6 days after 60 · not checked 50 · not free, or free ≥ 7 days after move-in → hard filter |
| **N** needs | average over the needs that apply (pets; each need read from the notes: no stairs, parking, washer/dryer, fenced yard, garage, school; furnishing): met 1, unknown 0.5, unfurnished 0, × 100; no needs 100; pets refused → hard filter |
| **M** margin after Nearsite fees | ≥ target 100 · floor to target 50–100 (linear) · 0 to floor 0, flagged "needs management's OK" · below 0 → hard filter · unknown 50. Target and floor come from config `pricing` (private overlay). |

**Hard filters** (a blocked home ranks after every unblocked one): pets refused on a pet claim; fewer bedrooms than requested; not free for the move-in date; rent above what the client pays after fees; management-company listing (SOP).

A margin under the floor is **flagged for management**, not dropped. The submission checker still holds the submit until management agrees.

**Tie-breakers**, in order: higher score, closer, exact bedrooms, sooner to send, more margin, home id.

**Claim urgency** (`rubric.claim_urgency`, 0–100; orders the queue, does not rank homes): no option yet and under 4 h: 100 falling to 80 at 4 h · no option, 4–24 h: 70 · no option, over a day: 60 · one option out 24 h or more with no backup: 50 · otherwise 20 · expiring within 24 h: +20 (cap 100).

## Weights and why

| Part | Weight | Why |
|---|---|---|
| Distance | 35 | The only factor that shows up both across claims and among the homes on one claim. It comes from coordinates, so it is not distorted by details filled in after a win. |
| Size | 25 | The strongest signal among the homes on one claim, but somewhat inflated, because home details are often completed after a win. Kept below distance for that reason. |
| Speed | 15 | A fast first option helps a claim close. It cannot be measured per home in past data, so it is weighted below the two measured factors. |
| Availability | 10 | Cannot be tested on past claims (only today's value is stored). It works mainly as a filter. |
| Needs | 10 | Pet policy is unknown for most homes. Mainly a filter. |
| Margin | 5 | Price does not pick the winner. Kept so that, between equal homes, the one that pays us better goes first. |

Nearby weight sets (a little more size, a little less distance, a little more margin) rank past claims about as well. The data cannot tell them apart. This set was chosen because distance has the cleanest evidence.

## What changes from the first scoring

**Agent scorer (`scoring.py`, v1: distance 30, size 20, margin 25, pets 10, availability 10, needs 5).** v1 is kept, and config `scoring.model: "v1"` switches back to it. The default is now `evidence-v2`:

- Margin 25 → 5. A margin under the floor is flagged for management instead of blocked. Only a rent above what the client pays is blocked.
- Distance: full marks up to 2 mi instead of 3, and a steeper fall from 2 to 5 mi.
- Size 20 → 25. An extra bedroom now costs 40 points and two or more cost 65. Bathrooms count.
- New speed-to-send part (15). Pets move into needs plus a hard filter.

**Map scores (Supabase `nearsite_match_claim` / `typed_match_claim`, read by `map_claim_scores`).** Written as `supabase/migrations/20261207_map_score_rubric.sql` and **not applied** until the owner says so. It changes the two matchers to this rubric:

- Six part scores weighted 35, 25, 15, 10, 10, 5, the same functions as the agent's (a test checks the SQL against `rubric.py`).
- A thin margin is flagged, not ranked last. The first ten places on a claim go to the ten best homes that clear the margin floor (the owner's call, 7 Dec 2026); a thin home then keeps its place by score, and if fewer than ten homes clear the floor, thin ones fill in behind them. Homes that rank last are the ones smaller than asked, with pets refused, or not free for the move-in date.
- Same zip no longer adds points; it still shows in the why text.
- Ties: closer, exact bedrooms, sooner to send, more margin.
- Unchanged: the candidate search, radius steps, de-duplication, the columns written and the Monday sync.

## How it was checked

On past closed claims, the rubric was asked to rank every home that had been added to the claim, and we counted how often the home the client chose came first or in the first three. It ranks the chosen home first more often than the first agent scoring and at least as often as the map's current scoring, and puts it in the first three more often than both. The numbers, sample sizes and the checks for data filled in after a win are in the private report.

## Known gaps in the data

- Many lost claims have no written reason, and email-only conversations are not visible.
- Send times come from status changes set by hand, so they can lag the real send.
- Home details are today's values, not the values at send time.
- Amenities beyond bedrooms, bathrooms, pets and furnishing are not stored per home, so they could not be tested.
- Nearsite claims have too few closes for Nearsite-specific weights.

## Reproducing

The claim-level tables, scripts and results are kept outside this public repository. The scripts read the Monday boards and Supabase tables read-only.
