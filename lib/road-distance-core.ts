// Pure parts of the map's road-distance call, kept apart from lib/road-distance.ts so node tests can load them.

export type DistanceSource = "road" | "straight_line";
export type DistancePick = { miles: number; source: DistanceSource };

export const STRAIGHT_TAG = "(straight line)";

/** Road miles are on only when ROAD_DISTANCE is "on" and the server key the function checks is present. */
export function roadDistanceOn(flag: string | undefined, secret: string | null | undefined): boolean {
  return (flag ?? "").trim().toLowerCase() === "on" && !!secret;
}

/** The one result for this home from the road-distance response, or null when it has none. */
export function pickResult(body: unknown, key: string): DistancePick | null {
  const results = (body as { results?: Array<{ key?: unknown; miles?: unknown; source?: unknown }> } | null)?.results;
  const r = Array.isArray(results) ? results.find((x) => String(x?.key) === key) : undefined;
  const miles = Number(r?.miles);
  if (!r || r.miles == null || !Number.isFinite(miles)) return null;
  return { miles, source: r.source === "road" ? "road" : "straight_line" };
}

/** Sub-item name with "(straight line)" added when the figure is the fallback, kept within Monday's 255. */
export function optionName(base: string, source: DistanceSource | null, max = 255): string {
  if (source !== "straight_line" || base.includes(STRAIGHT_TAG)) return base.slice(0, max);
  const tag = ` ${STRAIGHT_TAG}`;
  return base.length + tag.length <= max ? base + tag : base.slice(0, max - tag.length) + tag;
}
