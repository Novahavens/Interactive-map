import type { Pin } from "./types";
import { petsAllowed } from "./utils.ts";

// The rule lives in the database (map_status_reason in supabase/migrations/20261022_map_status.sql);
// this file only names and colours the three history results. Anything unrecognised is neutral. The pin adds
// blue for an unavailable home (pinStatus below); the history colour is still shown in the panel and the list.

export type MapStatus = "green" | "yellow" | "red";

export const STATUS_ORDER: MapStatus[] = ["green", "yellow", "red"];

export function asMapStatus(v: unknown): MapStatus {
  return v === "green" || v === "red" ? v : "yellow";
}

/** What a pin shows: the three history colours, plus blue for a home that is unavailable right now.
 *  The history colour stays in the panel and the list; only the pin and the legend row change. */
export type PinStatus = MapStatus | "unavailable";

export const PIN_ORDER: PinStatus[] = [...STATUS_ORDER, "unavailable"];

/** A home is unavailable when its availability label says so. Other labels ("Listing removed",
 *  "Unverified", "Available soon", blank) keep their history colour. */
export function isUnavailable(availability: string | null | undefined): boolean {
  return (availability ?? "").trim().toLowerCase() === "unavailable";
}

/** Red ("do not use") always wins. Otherwise an unavailable home is blue. Otherwise its history colour. */
export function pinStatus(p: Pick<Pin, "map_status" | "availability">): PinStatus {
  const s = asMapStatus(p.map_status);
  if (s === "red") return "red";
  return isUnavailable(p.availability) ? "unavailable" : s;
}

/** Each colour also has its own shape, so the three read apart without relying on red versus green. */
export const STATUS = {
  green: { color: "#17c964", label: "Used before", help: "We have worked with this owner, or they are marked Preferred", shape: "circle" },
  yellow: { color: "#facc15", label: "Neutral", help: "In the database, no history with us", shape: "diamond" },
  red: { color: "#ee0000", label: "Do not use", help: "Do not use", shape: "square" },
} satisfies Record<MapStatus, { color: string; label: string; help: string; shape: "circle" | "diamond" | "square" }>;

/** Look of every pin and legend row. Blue and a triangle, so it reads apart from the other three in colour and shape. */
export const PIN_LOOK = {
  ...STATUS,
  unavailable: { color: "#0ea5e9", label: "Unavailable", help: "Unavailable right now", shape: "triangle" },
} satisfies Record<PinStatus, { color: string; label: string; help: string; shape: "circle" | "diamond" | "square" | "triangle" }>;

/** Why a property has its colour: the reason codes returned by property_map_status(). */
const REASON_TEXT: Record<string, string> = {
  dnu_group: "In the DO NOT USE group",
  dnu_owner: "The owner is marked DO NOT USE",
  preferred_group: "In the Preferred group",
  owner_preferred: "The owner is marked Preferred",
  owner_approved: "The owner is marked Approved",
  rented_before: "We have placed a family here before",
  used_before: "We have placed a tenant with this owner before",
  none: "No history with us yet",
};

export function reasonText(reason: string | null | undefined): string {
  return REASON_TEXT[reason ?? "none"] ?? REASON_TEXT.none;
}

export interface PinFilters {
  pets: boolean;
  photos: boolean;
  priced: boolean;
  hidden: Record<PinStatus, boolean>;
}

export function passesFilters(p: Pin, f: PinFilters): boolean {
  if (f.pets && petsAllowed(p.pet_status) !== true) return false;
  if (f.photos && !p.has_photos) return false;
  if (f.priced && p.monthly_rate == null) return false;
  return !f.hidden[pinStatus(p)];
}
