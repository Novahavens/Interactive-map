// Road miles from a claim's loss address to one or more homes: the single place Distance to Loss is worked out.
//
//   POST x-map-key: <MAP_EDIT_KEY>   the map's Add to claim (mode "lookup" only)
//   POST x-sync-secret, or Bearer <service-role key>   n8n (Nearsite 14 auto options, 08 outside homes), backfill runs
//
// Modes (JSON body):
//   lookup           { origin: {lat,lng} | claimRef, destinations: [{ key, propertyId? , lat?, lng? }] }
//                    -> { provider, results: [{ key, miles, straightMiles, source: "road"|"straight_line" }] }
//                    A propertyId is resolved to its pin in public.properties.
//   backfill_dry_run { cursor?, limit? }  reads options on the claim sub-item board that already carry a
//                    Distance to Loss, works out road miles, saves old vs new in public.road_distance_backfill.
//                    Writes nothing to Monday. Returns the next cursor (null when done).
//   backfill_write   { limit? }  writes approved rows that have a real road figure to Monday. Refuses unless
//                    sync_config ROAD_BACKFILL_WRITE = 'on'.
//
// Provider: sync_config ROAD_DISTANCE_PROVIDER = 'google' | 'ors' (anything else = straight line only).
// Secrets: GOOGLE_ROUTES_API_KEY or ORS_API_KEY, MONDAY_API_TOKEN (backfill only).
// Any failure falls back to the straight line, marked source "straight_line"; it never fails the caller.
// Results are kept in public.road_distance_cache by pin pair. Google results are kept 30 days at most.
//
// Self-contained on purpose (no ../_shared imports), so it deploys as two files and changes to the
// property sync's shared code can never break it.
import { createClient, type SupabaseClient } from "npm:@supabase/supabase-js@2";
import {
  chunk, haversineMiles, isLatLng, metersToMiles, parseGoogleMatrix, parseOrsMatrix, parseProvider, plausible,
  keepsApproval, pointKey, renameMiles, round2, safeEqual, toCoord, type LatLng, type Provider, type Source,
} from "./logic.ts";

let client: SupabaseClient | undefined;
function supabase(): SupabaseClient {
  client ??= createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, {
    auth: { persistSession: false },
  });
  return client;
}

/** Value from public.sync_config (service-role only). A read error throws, never reads as "not set". */
async function config(key: string): Promise<string | null> {
  const { data, error } = await supabase().from("sync_config").select("value").eq("key", key).maybeSingle();
  if (error) throw new Error(`sync_config read failed: ${error.message}`);
  return (data as { value?: string } | null)?.value ?? null;
}

async function monday<T>(query: string, variables: Record<string, unknown> = {}): Promise<T> {
  const token = Deno.env.get("MONDAY_API_TOKEN");
  if (!token) throw new Error("MONDAY_API_TOKEN secret is not set on this function.");
  const res = await fetch("https://api.monday.com/v2", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: token, "API-Version": "2024-10" },
    body: JSON.stringify({ query, variables }),
  });
  const body = await res.json().catch(() => ({}));
  // monday answers 200 with an errors array; a body without data is a failure.
  if (!res.ok || !body?.data || (Array.isArray(body.errors) && body.errors.length)) {
    throw new Error(body?.errors?.[0]?.message ?? `monday.com returned ${res.status}`);
  }
  return body.data as T;
}

const SUBITEM_BOARD = "9205253360";
const COL_DISTANCE = "numeric_mm7np0z7";
const COL_PROPERTY = "board_relation_mm441";
const COL_LOSS = "location_mkqdyjmk"; // on the parent claim
const MAX_DESTINATIONS = 100;
const GOOGLE_CACHE_DAYS = 30;

type Dest = { key: string; point: LatLng | null };
type Result = { key: string; miles: number | null; straightMiles: number | null; source: Source | null; note?: string };

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

async function caller(req: Request): Promise<"cron" | "map" | null> {
  // n8n's "Supabase account" credential sends the service-role key as a bearer token.
  const bearer = req.headers.get("authorization")?.replace(/^Bearer\s+/i, "").trim();
  const service = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (bearer && service && safeEqual(bearer, service)) return "cron";
  const sync = req.headers.get("x-sync-secret");
  if (sync) {
    const s = await config("SYNC_SECRET");
    return s && safeEqual(sync, s) ? "cron" : null;
  }
  const mapKey = req.headers.get("x-map-key");
  if (mapKey) {
    const k = await config("MAP_EDIT_KEY");
    return k && safeEqual(mapKey, k) ? "map" : null;
  }
  return null;
}

// ---------- providers ----------

async function googleMeters(origin: LatLng, dests: LatLng[], key: string): Promise<(number | null)[]> {
  const out: (number | null)[] = [];
  for (const part of chunk(dests, 25)) {
    const wp = (p: LatLng) => ({ waypoint: { location: { latLng: { latitude: p.lat, longitude: p.lng } } } });
    const res = await fetch("https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": key,
        // Only these fields, and no traffic options, keep every element on the Essentials price.
        "X-Goog-FieldMask": "originIndex,destinationIndex,distanceMeters,status,condition",
      },
      body: JSON.stringify({ origins: [wp(origin)], destinations: part.map(wp), travelMode: "DRIVE" }),
      signal: AbortSignal.timeout(10_000),
    });
    if (!res.ok) throw new Error(`Google Routes ${res.status}: ${(await res.text()).slice(0, 200)}`);
    out.push(...parseGoogleMatrix(await res.json(), part.length));
  }
  return out;
}

async function orsMeters(origin: LatLng, dests: LatLng[], key: string): Promise<(number | null)[]> {
  const out: (number | null)[] = [];
  for (const part of chunk(dests, 50)) {
    const res = await fetch("https://api.heigit.org/openrouteservice/v2/matrix/driving-car", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: key },
      body: JSON.stringify({
        locations: [[origin.lng, origin.lat], ...part.map((p) => [p.lng, p.lat])],
        sources: ["0"],
        destinations: part.map((_, i) => String(i + 1)),
        metrics: ["distance"],
        units: "m",
      }),
      signal: AbortSignal.timeout(10_000),
    });
    if (!res.ok) throw new Error(`openrouteservice ${res.status}: ${(await res.text()).slice(0, 200)}`);
    out.push(...parseOrsMatrix(await res.json(), part.length));
  }
  return out;
}

async function providerSetup(): Promise<{ provider: Provider; key: string } | null> {
  const provider = parseProvider(await config("ROAD_DISTANCE_PROVIDER"));
  if (!provider) return null;
  const key = Deno.env.get(provider === "google" ? "GOOGLE_ROUTES_API_KEY" : "ORS_API_KEY")?.trim();
  return key ? { provider, key } : null;
}

// ---------- the one computation every mode shares ----------

async function compute(origin: LatLng, dests: Dest[]): Promise<{ provider: Provider | null; results: Result[]; error?: string }> {
  const sb = supabase();
  const setup = await providerSetup();
  const results: Result[] = dests.map((d) => ({
    key: d.key,
    miles: d.point ? round2(haversineMiles(origin, d.point)) : null,
    straightMiles: d.point ? round2(haversineMiles(origin, d.point)) : null,
    source: d.point ? "straight_line" : null,
    note: d.point ? undefined : "no pin for this home",
  }));
  if (!setup) return { provider: null, results, error: "no road provider configured" };

  const oKey = pointKey(origin);
  const want = dests.map((d, i) => ({ i, point: d.point })).filter((x): x is { i: number; point: LatLng } => !!x.point);
  if (!want.length) return { provider: setup.provider, results };

  // Cache first.
  if (setup.provider === "google") {
    const cutoff = new Date(Date.now() - GOOGLE_CACHE_DAYS * 864e5).toISOString();
    await sb.from("road_distance_cache").delete().eq("provider", "google").lt("computed_at", cutoff);
  }
  const { data: cached } = await sb.from("road_distance_cache").select("dest_key, meters")
    .eq("provider", setup.provider).eq("origin_key", oKey).in("dest_key", want.map((w) => pointKey(w.point)));
  const hit = new Map((cached ?? []).map((r: { dest_key: string; meters: number }) => [r.dest_key, r.meters]));

  const missing = want.filter((w) => !hit.has(pointKey(w.point)));
  let error: string | undefined;
  if (missing.length) {
    try {
      const meters = setup.provider === "google"
        ? await googleMeters(origin, missing.map((m) => m.point), setup.key)
        : await orsMeters(origin, missing.map((m) => m.point), setup.key);
      const rows: { origin_key: string; dest_key: string; provider: Provider; meters: number }[] = [];
      missing.forEach((m, j) => {
        const v = meters[j];
        if (v == null) return;
        hit.set(pointKey(m.point), v);
        rows.push({ origin_key: oKey, dest_key: pointKey(m.point), provider: setup.provider, meters: v });
      });
      if (rows.length) {
        const { error: e } = await sb.from("road_distance_cache").upsert(rows, { onConflict: "origin_key,dest_key,provider" });
        if (e) console.error("road_distance_cache upsert failed", e.message);
      }
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
      console.error("road distance lookup failed, using straight line", error);
    }
  }

  for (const w of want) {
    const m = hit.get(pointKey(w.point));
    const r = results[w.i];
    if (m == null) { r.note = r.note ?? "no road route found"; continue; }
    const road = metersToMiles(m);
    if (plausible(road, r.straightMiles!)) { r.miles = road; r.source = "road"; }
    else r.note = `road result ${road} mi looked wrong`;
  }
  return { provider: setup.provider, results, error };
}

async function propertyPins(ids: string[]): Promise<Map<string, LatLng>> {
  const out = new Map<string, LatLng>();
  if (!ids.length) return out;
  const { data, error } = await supabase().from("properties").select("monday_item_id, lat, lng").in("monday_item_id", ids);
  if (error) throw new Error(`properties read failed: ${error.message}`);
  for (const r of (data ?? []) as { monday_item_id: string; lat: number | null; lng: number | null }[]) {
    if (isLatLng({ lat: r.lat, lng: r.lng })) out.set(r.monday_item_id, { lat: r.lat!, lng: r.lng! });
  }
  return out;
}

// ---------- lookup ----------

type LookupBody = {
  origin?: unknown;
  claimRef?: unknown; // a typed-in claim in public.search_claims (Nearsite 14): its loss pin is the origin
  destinations?: Array<{ key?: unknown; propertyId?: unknown; lat?: unknown; lng?: unknown }>;
};

async function claimPin(claimRef: string): Promise<LatLng | null> {
  const { data, error } = await supabase().from("search_claims").select("lat, lng")
    .eq("claim_ref", claimRef).limit(1).maybeSingle();
  if (error) throw new Error(`search_claims read failed: ${error.message}`);
  const p = { lat: toCoord((data as { lat?: unknown } | null)?.lat), lng: toCoord((data as { lng?: unknown } | null)?.lng) };
  return data && isLatLng(p) ? p : null;
}

async function lookup(body: LookupBody) {
  if (!isLatLng(body.origin) && typeof body.claimRef === "string" && body.claimRef) {
    body.origin = await claimPin(body.claimRef);
  }
  if (!isLatLng(body.origin)) return json({ error: "origin {lat,lng} or a claimRef with a pin is required" }, 400);
  const raw = Array.isArray(body.destinations) ? body.destinations : [];
  if (!raw.length || raw.length > MAX_DESTINATIONS) return json({ error: `1 to ${MAX_DESTINATIONS} destinations` }, 400);
  const pins = await propertyPins(raw.map((d) => (typeof d.propertyId === "string" || typeof d.propertyId === "number") ? String(d.propertyId) : "").filter((s) => /^\d+$/.test(s)));
  const dests: Dest[] = raw.map((d, i) => {
    const key = String(d.key ?? d.propertyId ?? i);
    const own = { lat: toCoord(d.lat), lng: toCoord(d.lng) };
    const point = isLatLng(own) ? own : pins.get(String(d.propertyId ?? "")) ?? null;
    return { key, point };
  });
  return json(await compute(body.origin as LatLng, dests));
}

// ---------- backfill ----------

type SubRaw = {
  id: string; name: string; created_at: string; creator: { name: string } | null;
  parent_item: { id: string; column_values: Array<{ id: string; lat?: number | null; lng?: number | null }> } | null;
  column_values: Array<{ id: string; text: string | null; linked_item_ids?: string[] }>;
};
type Page = { cursor: string | null; items: SubRaw[] };

const SUB_FIELDS = `id name created_at creator { name }
  parent_item { id column_values(ids: ["${COL_LOSS}"]) { id ... on LocationValue { lat lng } } }
  column_values(ids: ["${COL_PROPERTY}", "${COL_DISTANCE}"]) { id text ... on BoardRelationValue { linked_item_ids } }`;

async function backfillDryRun(body: { cursor?: unknown; limit?: unknown }) {
  const limit = Math.min(Math.max(Number(body.limit) || 100, 1), 100);
  const cursor = typeof body.cursor === "string" && body.cursor ? body.cursor : null;
  const page: Page = cursor
    ? (await monday<{ next_items_page: Page }>(
        `query ($c: String!) { next_items_page(limit: ${limit}, cursor: $c) { cursor items { ${SUB_FIELDS} } } }`, { c: cursor })).next_items_page
    : (await monday<{ boards: { items_page: Page }[] }>(
        `query { boards(ids: [${SUBITEM_BOARD}]) { items_page(limit: ${limit}, query_params: { rules: [{ column_id: "${COL_DISTANCE}", compare_value: [], operator: is_not_empty }] }) { cursor items { ${SUB_FIELDS} } } } }`,
      )).boards[0].items_page;

  const subs = page.items.map((s) => {
    const col = (id: string) => s.column_values.find((c) => c.id === id);
    const loc = s.parent_item?.column_values.find((c) => c.id === COL_LOSS);
    const loss = loc && isLatLng({ lat: loc.lat, lng: loc.lng }) ? { lat: loc.lat!, lng: loc.lng! } : null;
    const old = Number(col(COL_DISTANCE)?.text);
    return {
      s, loss, claimId: s.parent_item?.id ?? null,
      propertyId: col(COL_PROPERTY)?.linked_item_ids?.[0] ? String(col(COL_PROPERTY)!.linked_item_ids![0]) : null,
      oldMiles: Number.isFinite(old) ? old : null,
    };
  });
  const pins = await propertyPins(subs.map((x) => x.propertyId).filter((x): x is string => !!x));

  // One provider call per claim: its loss address to every home on it.
  const byClaim = new Map<string, typeof subs>();
  for (const x of subs) if (x.loss && x.propertyId && pins.has(x.propertyId)) {
    const k = `${x.claimId}|${pointKey(x.loss)}`;
    byClaim.set(k, [...(byClaim.get(k) ?? []), x]);
  }
  const computed = new Map<string, Result & { provider: Provider | null }>();
  let providerError: string | undefined;
  for (const group of byClaim.values()) {
    const { provider, results, error } = await compute(group[0].loss!, group.map((x) => ({ key: x.s.id, point: pins.get(x.propertyId!)! })));
    providerError ??= error;
    for (const r of results) computed.set(r.key, { ...r, provider });
  }

  const rows = subs.map((x) => {
    const r = computed.get(x.s.id);
    const note = !x.claimId ? "no parent claim" : !x.loss ? "claim has no loss pin" : !x.propertyId ? "no property linked"
      : !pins.has(x.propertyId) ? "home has no pin in the map database" : r?.note ?? null;
    const newMiles = r?.miles ?? null;
    return {
      subitem_id: x.s.id, claim_id: x.claimId, property_id: x.propertyId, subitem_name: x.s.name,
      creator: x.s.creator?.name ?? null, created_at: x.s.created_at,
      old_miles: x.oldMiles, new_miles: newMiles, straight_miles: r?.straightMiles ?? null,
      source: r?.source ?? null, provider: r?.provider ?? null,
      // Only a real road figure ever changes an option; a fallback row keeps its old miles and name.
      new_name: newMiles != null && r?.source === "road" ? renameMiles(x.s.name, newMiles, "road") : x.s.name,
      note, checked_at: new Date().toISOString(),
    };
  });
  if (rows.length) {
    // A re-run never overwrites a row already written to Monday, and an approval survives only if the
    // figure and name it approved are unchanged; otherwise the row goes back to unapproved for review.
    const { data: prevRows, error: readErr } = await supabase().from("road_distance_backfill")
      .select("subitem_id, approved, new_miles, new_name, written_at").in("subitem_id", rows.map((r) => r.subitem_id));
    if (readErr) throw new Error(`road_distance_backfill read failed: ${readErr.message}`);
    type Prev = { subitem_id: string; approved: boolean; new_miles: number | string | null; new_name: string | null; written_at: string | null };
    const prev = new Map(((prevRows ?? []) as Prev[]).map((p) => [p.subitem_id, p]));
    const fresh = rows.filter((r) => !prev.get(r.subitem_id)?.written_at)
      .map((r) => ({ ...r, approved: keepsApproval(prev.get(r.subitem_id), r) }));
    if (fresh.length) {
      const { error } = await supabase().from("road_distance_backfill").upsert(fresh, { onConflict: "subitem_id" });
      if (error) throw new Error(`road_distance_backfill upsert failed: ${error.message}`);
    }
  }
  return json({ processed: rows.length, cursor: page.cursor, providerError: providerError ?? null });
}

async function backfillWrite(body: { limit?: unknown }) {
  if ((await config("ROAD_BACKFILL_WRITE"))?.trim().toLowerCase() !== "on") {
    return json({ error: "Writing is off. Set sync_config ROAD_BACKFILL_WRITE = 'on' once the dry-run list is approved." }, 409);
  }
  const limit = Math.min(Math.max(Number(body.limit) || 25, 1), 50);
  const sb = supabase();
  const { data, error } = await sb.from("road_distance_backfill")
    .select("subitem_id, subitem_name, new_miles, new_name")
    .eq("approved", true).eq("source", "road").is("written_at", null).not("new_miles", "is", null).limit(limit);
  if (error) throw new Error(`road_distance_backfill read failed: ${error.message}`);
  let written = 0;
  for (const r of (data ?? []) as { subitem_id: string; subitem_name: string; new_miles: number; new_name: string | null }[]) {
    const cols: Record<string, string> = { [COL_DISTANCE]: String(r.new_miles) };
    if (r.new_name && r.new_name !== r.subitem_name) cols.name = r.new_name;
    try {
      await monday(
        `mutation ($b: ID!, $i: ID!, $v: JSON!) { change_multiple_column_values(board_id: $b, item_id: $i, column_values: $v) { id } }`,
        { b: SUBITEM_BOARD, i: r.subitem_id, v: JSON.stringify(cols) },
      );
      await sb.from("road_distance_backfill").update({ written_at: new Date().toISOString(), write_error: null }).eq("subitem_id", r.subitem_id);
      written++;
    } catch (e) {
      await sb.from("road_distance_backfill").update({ write_error: e instanceof Error ? e.message : String(e) }).eq("subitem_id", r.subitem_id);
    }
  }
  return json({ written, attempted: (data ?? []).length });
}

Deno.serve(async (req) => {
  if (req.method !== "POST") return json({ error: "POST only" }, 405);
  try {
    const who = await caller(req);
    if (!who) return json({ error: "unauthorized" }, 401);
    const body = await req.json().catch(() => ({})) as Record<string, unknown>;
    const mode = String(body.mode ?? "lookup");
    if (mode === "lookup") return await lookup(body as LookupBody);
    if (who !== "cron") return json({ error: "this mode needs the sync secret" }, 403);
    if (mode === "backfill_dry_run") return await backfillDryRun(body);
    if (mode === "backfill_write") return await backfillWrite(body);
    return json({ error: `unknown mode ${mode}` }, 400);
  } catch (e) {
    console.error("road-distance failed", e);
    return json({ error: e instanceof Error ? e.message : "road-distance failed" }, 500);
  }
});
