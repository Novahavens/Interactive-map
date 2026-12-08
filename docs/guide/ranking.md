# ⚖️ How homes are ranked

[← README](../../README.md) · [All documentation](../README.md)

Homes are ranked with one rubric, in two places: the claims agent (`nearsite-agent/lib/nearsite_core/rubric.py`) and the two database matchers behind the map (`nearsite_match_claim`, `typed_match_claim`). Every home gets a score out of 100, from six parts. The map's *Best match* sort shows the matchers' scores through `map_claim_scores`. A test checks the database functions against the agent's code, so the two cannot drift apart.

| Part | Weight | In short |
|---|---|---|
| **Distance** to the loss | **35** | Full marks within 2 miles, 60 at 5, 40 at 10, 20 at 20, 0 at 50 |
| **Size fit** | **25** | Exact bedrooms 100, one extra 60, two or more extra 35. Minus points for short bathrooms |
| **Speed to send** | **15** | Our home, checked and priced: 100. Outside listing waiting on a landlord: 40 |
| **Availability** | **10** | Free by move-in: 100. Not checked: 50 |
| **Needs** | **10** | Each need met, unknown or missing. Pets, stairs, parking, washer/dryer, fenced yard, garage, school, furnishing |
| **Margin** | **5** | After Nearsite fees. Between equal homes, the one that pays us better goes first |

**Hard filters.** In the agent these block a home: too few bedrooms, pets refused, not free by move-in (or free 7 or more days after it), or a rent above what the client pays. In the database matchers the same homes rank last.

**Thin margin.** A margin under the floor is flagged, not ranked last. The first ten places on a claim go to the ten best homes that clear the floor; after that a thin home keeps its place by score.

The weights come from six months of our own closed claims, not from opinion. Full formulas and known data gaps: [docs/scoring-rubric.md](../scoring-rubric.md).

The agent uses `scoring.model: evidence-v2`. `v1`, the first hand-set weights, is kept for comparison. The owner adopted the rubric on 7 Dec 2026, and the database matchers were changed the same day (`supabase/migrations/20261207_map_score_rubric.sql`). The earlier matchers are kept in the database as `_pre_rubric` copies for a one-step undo.
