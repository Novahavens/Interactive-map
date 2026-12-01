import "server-only";
import { pickResult, roadDistanceOn, type DistancePick } from "./road-distance-core";

/**
 * Road miles from a claim's loss pin to one home, via the road-distance edge function (the one place
 * Distance to Loss is worked out). Off unless ROAD_DISTANCE=on; then it needs MAP_EDIT_SECRET, which the
 * function checks against sync_config MAP_EDIT_KEY. Returns null on any failure so the caller can fall back
 * to the straight-line figure it has always used; adding a home to a claim never fails because of this.
 */
export async function roadMilesToProperty(
  loss: { lat: number; lng: number },
  propertyId: string,
  timeoutMs = 8000,
): Promise<DistancePick | null> {
  const secret = process.env.MAP_EDIT_SECRET?.trim();
  if (!roadDistanceOn(process.env.ROAD_DISTANCE, secret)) return null;
  const base = process.env.SUPABASE_URL;
  if (!base) return null;
  try {
    const res = await fetch(`${base}/functions/v1/road-distance`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-map-key": secret! },
      body: JSON.stringify({ mode: "lookup", origin: loss, destinations: [{ key: propertyId, propertyId }] }),
      signal: AbortSignal.timeout(timeoutMs),
      cache: "no-store",
    });
    if (!res.ok) {
      console.error("road-distance returned", res.status);
      return null;
    }
    return pickResult(await res.json(), propertyId);
  } catch (e) {
    console.error("road-distance call failed", e instanceof Error ? e.message : e);
    return null;
  }
}
