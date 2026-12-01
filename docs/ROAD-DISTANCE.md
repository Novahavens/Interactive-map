# Road miles for Distance to Loss

**Why:** Distance to Loss on claim options was the straight line from the loss address to the home. Lou checks
options against Google Maps driving distance, and many were several miles off (Slack, 30 Nov 2026).

**What:** one Supabase edge function, `road-distance`, is now the only place the figure is worked out. It asks
Google Routes (Compute Route Matrix, driving, no traffic) for the road distance, keeps results in
`public.road_distance_cache`, and falls back to the straight line if Google fails. A fallback is marked: the
response says `source: "straight_line"` and the option's name ends in "(straight line)".

Everything ships **off**. Nothing live changes until the switches below are turned on.

## Who writes Distance to Loss

| Writer | Today | After go-live |
|---|---|---|
| Map, Add to claim (`app/api/claim/add/route.ts`) | `property_distance_miles` (PostGIS straight line) | `road-distance` when `ROAD_DISTANCE=on`, straight line otherwise |
| n8n Nearsite 14 Automatic options, node "Plan the adds" | `typed_matches.distance_mi` (straight line) | `road-distance` via a new node (below) |
| n8n Nearsite 08 Search Chat API, Claim Process Board branch | writes no distance for Zillow / Furnished Finder homes | `road-distance` with the listing's own pin |

Search radius, ranking and "within 10 / 20 miles" rules stay straight-line on purpose: they are a cheap filter and
need no API call.

## Switches

| Switch | Where | Off | On |
|---|---|---|---|
| `ROAD_DISTANCE_PROVIDER` | `public.sync_config` | `off` (straight line only) | `google` |
| `GOOGLE_ROUTES_API_KEY` | Supabase Edge Function secrets | not set | the server key |
| `ROAD_DISTANCE` | Vercel env, nova-havens-map | unset (old behaviour) | `on` |
| `ROAD_BACKFILL_WRITE` | `public.sync_config` | `off` | `on` only while writing an approved backfill |

## The Google key (Fuzz)

1. In Google Cloud Console, open the project that holds the map's Maps key (billing is already on there).
2. APIs & Services, Library: enable **Routes API**.
3. APIs & Services, Credentials, Create credentials, API key. Edit it:
   - Name: `nova-havens road-distance (server)`.
   - Application restrictions: **None** (Supabase functions have no fixed IP address).
   - API restrictions: **Restrict key**, tick **Routes API** only.
4. Optional safety cap: Routes API, Quotas, set *Compute Route Matrix elements per day* to 1,000.
5. Supabase dashboard, project *Interactive Map database*, Edge Functions, **Secrets**: add
   `GOOGLE_ROUTES_API_KEY` with the key. Never paste the key in chat or commit it.

Cost: Compute Route Matrix Essentials is free for the first 10,000 elements a month, then $5 per 1,000
(Google's price list, read 1 Dec 2026). November created about 2,500 options; the backfill is about 1,667.

Terms: Google's service terms allow caching only lat/lng (30 days) and place IDs. Storing road miles in Monday is
outside that; Fuzz chose Google knowing this (1 Dec 2026). The function deletes its own Google cache rows after
30 days.

## Backfill (dry run first)

The function's `backfill_dry_run` mode reads every option that already has a Distance to Loss (1,667 on
1 Dec 2026), works out road miles, and saves old vs new in `public.road_distance_backfill`. It writes nothing to
Monday. Review with:

```sql
select * from public.road_distance_backfill_review limit 50;
```

Only rows with a real road figure (`source = 'road'`) can ever be written. Names change only where they end in a
"– N mi" suffix written by the automations; hand-written names are never touched.

After approval:

```sql
update public.road_distance_backfill set approved = true where source = 'road' and new_miles is distinct from old_miles;
update public.sync_config set value = 'on', updated_at = now() where key = 'ROAD_BACKFILL_WRITE';
```

then call `backfill_write` in batches of 25 until `attempted` is 0, and set `ROAD_BACKFILL_WRITE` back to `off`.

## n8n changes (made at go-live, not before)

**Nearsite 14, typed-in claims branch.** Add an HTTP Request node **Road miles (Supabase)** between
"Read the claim's options (Monday)" and "Plan the adds":

- POST `https://nmandvqfuwvqxeabptjd.supabase.co/functions/v1/road-distance`, credential *Supabase account*
  (sends the service-role key, which the function accepts), timeout 20 s, On Error: continue.
- Body:
  `{{ JSON.stringify({ mode: 'lookup', claimRef: $('Our homes for typed-in claims').item.json.claim_ref, destinations: $('Our homes for typed-in claims').item.json.homes.map(h => ({ key: String(h.property_item_id), propertyId: String(h.property_item_id) })) }) }}`

In "Plan the adds", read Monday from the earlier node and take miles from the new one:

```js
const m = $('Read the claim\'s options (Monday)').item.json || {};
const road = $json || {};
const roadBy = {};
(Array.isArray(road.results) ? road.results : []).forEach(function (r) { roadBy[String(r.key)] = r; });
// inside the todo loop, replacing the distance and name lines:
const rr = roadBy[String(h.property_item_id)];
const d = rr && rr.miles != null && isFinite(Number(rr.miles)) ? Number(rr.miles) : Number(h.distance_mi);
const tag = road.provider && !(rr && rr.source === 'road') ? ' (straight line)' : '';
const name = String(h.name || 'Our home').slice(0, 185) + (isFinite(d) ? ' – ' + (Math.round(d * 10) / 10) + ' mi' + tag : '');
```

If the function is down, `road` is an error body, `road.provider` is undefined, and 14 behaves exactly as today.
One call per claim (up to 5 homes), so no extra executions and no new schedule.

**Nearsite 08, Claim Process Board branch.** Same call with the claim's loss pin as `origin` and the listing's own
`lat`/`lng` as the destination, then add `numeric_mm7np0z7` to the sub-item's column values.

## Rollback

Set `ROAD_DISTANCE` off in Vercel and `ROAD_DISTANCE_PROVIDER` to `off`. Both writers go back to straight-line
figures at once; nothing else depends on the function.
