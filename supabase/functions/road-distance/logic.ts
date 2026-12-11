// Pure helpers for road-distance: no network, no database. Tested in logic_test.ts.

export type LatLng = { lat: number; lng: number };
export type Provider = "google" | "ors";
export type Source = "road" | "straight_line";

export const METERS_PER_MILE = 1609.344;

/** Great-circle miles (the same figure PostGIS geography gives, to within a few feet over claim distances). */
export function haversineMiles(a: LatLng, b: LatLng): number {
  const R = 3958.7613; // mean Earth radius in miles
  const rad = (d: number) => (d * Math.PI) / 180;
  const dLat = rad(b.lat - a.lat);
  const dLng = rad(b.lng - a.lng);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}

/** Two decimals, the precision Distance to Loss has always carried. */
export function round2(n: number): number {
  return Math.round(n * 100) / 100;
}

export function metersToMiles(m: number): number {
  return round2(m / METERS_PER_MILE);
}

/** Number(null) and Number("") are 0, which would put a missing pin at 0,0. This keeps them missing. */
export function toCoord(v: unknown): number {
  return v == null || (typeof v === "string" && v.trim() === "") ? NaN : Number(v);
}

export function isLatLng(p: unknown): p is LatLng {
  const o = p as LatLng | null;
  return !!o && Number.isFinite(o.lat) && Number.isFinite(o.lng) && Math.abs(o.lat) <= 90 && Math.abs(o.lng) <= 180;
}

/** Cache key for a point: 5 decimals is about a metre, so the same geocode always hits the same row,
 *  and a moved pin (address edited) misses and is looked up again. */
export function pointKey(p: LatLng): string {
  return `${p.lat.toFixed(5)},${p.lng.toFixed(5)}`;
}

export function parseProvider(v: string | null | undefined): Provider | null {
  const s = (v ?? "").trim().toLowerCase();
  return s === "google" || s === "ors" ? s : null;
}

export function chunk<T>(xs: T[], size: number): T[][] {
  const out: T[][] = [];
  for (let i = 0; i < xs.length; i += size) out.push(xs.slice(i, i + size));
  return out;
}

/** Google Routes computeRouteMatrix (REST, non-streaming) answers with an array of elements.
 *  Returns metres by destination index; an element without a route is left out. */
export function parseGoogleMatrix(body: unknown, count: number): (number | null)[] {
  const out: (number | null)[] = Array(count).fill(null);
  if (!Array.isArray(body)) return out;
  for (const el of body as Array<Record<string, unknown>>) {
    const i = Number(el.destinationIndex ?? 0);
    const status = el.status as { code?: number } | undefined;
    if (status && status.code && status.code !== 0) continue;
    if (el.condition && el.condition !== "ROUTE_EXISTS") continue;
    const m = Number(el.distanceMeters);
    if (Number.isInteger(i) && i >= 0 && i < count && Number.isFinite(m)) out[i] = m;
  }
  return out;
}

/** openrouteservice matrix with sources [0] and destinations [1..n], units "m": distances[0][i]. */
export function parseOrsMatrix(body: unknown, count: number): (number | null)[] {
  const row = (body as { distances?: (number | null)[][] } | null)?.distances?.[0];
  const out: (number | null)[] = Array(count).fill(null);
  if (!Array.isArray(row)) return out;
  for (let i = 0; i < count; i++) {
    const m = row[i];
    out[i] = typeof m === "number" && Number.isFinite(m) ? m : null;
  }
  return out;
}

/** Whether a dry-run row keeps its approval: only if what would be written has not changed since it was approved. */
export function keepsApproval(
  prev: { approved: boolean; new_miles: number | string | null; new_name: string | null } | undefined,
  next: { new_miles: number | null; new_name: string | null },
): boolean {
  if (!prev?.approved) return false;
  const a = prev.new_miles == null ? null : Number(prev.new_miles);
  return a === next.new_miles && (prev.new_name ?? null) === (next.new_name ?? null);
}

/** A road distance shorter than the straight line, or absurdly longer, is a bad route (snapped to the wrong
 *  road or an island). Such a result falls back to the straight line rather than going on a claim. */
export function plausible(roadMiles: number, straightMiles: number): boolean {
  if (!Number.isFinite(roadMiles) || roadMiles < 0) return false;
  if (roadMiles + 0.05 < straightMiles) return false;
  return roadMiles <= Math.max(straightMiles * 4, straightMiles + 20);
}

export const STRAIGHT_TAG = "(straight line)";

// Names written by the automations end in "– 3.4 mi" or "– 8.56 mi" (en dash or hyphen). The map's names carry no distance.

/** The option's name with its distance suffix, if it has one, brought up to date. Names without a suffix
 *  are left exactly as they are (hand-written names are never touched). */
export function renameMiles(name: string, miles: number, source: Source): string {
  const m = name.match(/\s([–-])\s\d+(?:\.(\d+))?\s?mi(?:\s\(straight line\))?\s*$/);
  if (!m) return name;
  const decimals = Math.min(m[2]?.length ?? 1, 2); // keep the writer's own precision (14 uses 1, others 2)
  const tag = source === "straight_line" ? ` ${STRAIGHT_TAG}` : "";
  return name.slice(0, m.index) + ` ${m[1]} ${miles.toFixed(decimals)} mi${tag}`;
}

/** The map's own names ("Oak St 2BR $3,200") get the tag appended only when the figure is a fallback. */
export function tagIfStraight(name: string, source: Source, max = 255): string {
  if (source !== "straight_line" || name.includes(STRAIGHT_TAG)) return name.slice(0, max);
  const tag = ` ${STRAIGHT_TAG}`;
  return name.length + tag.length <= max ? name + tag : name.slice(0, max - tag.length) + tag;
}

/** Constant-time comparison for the shared secrets. */
export function safeEqual(a: string, b: string): boolean {
  const x = new TextEncoder().encode(a);
  const y = new TextEncoder().encode(b);
  let diff = x.length ^ y.length;
  for (let i = 0; i < Math.max(x.length, y.length); i++) diff |= (x[i] ?? 0) ^ (y[i] ?? 0);
  return diff === 0;
}
