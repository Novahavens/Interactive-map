// "Search furnished homes" switch (2 Dec 2026): a person decides, per claim, when the agent starts searching
// and texting landlords. Pure and client-safe: no fetch, no Supabase, no storage here.
//
//   readSwitchAnswer   what map_search_switch_get / _set answered, read strictly: anything unclear is not "on"
//   switchState        one claim's { enabled, on, by, at } out of that answer
//   parseIds, parseSet what the routes accept: Monday claim item ids, { on, by }
//   switchCopy         the words on screen for each state
//
// The database functions are in supabase/migrations/20261202_claim_search_switch.sql (not applied).
import { ID_RE, cleanText } from "./map-agent.ts";

export const SWITCH_LABEL = "Search furnished homes";
/** Most claims one read may ask about, and most one change may set (the database functions' own limits). */
export const MAX_READ = 200;
export const MAX_SET = 50;
/** The longest name kept as "turned on by". */
export const NAME_MAX = 80;

/** One claim's switch. `by` and `at` are who turned it on and when while on, and who turned it off and when while off. */
export interface SwitchRow {
  on: boolean;
  by: string | null;
  at: string | null;
}

/** GET|POST /api/claim/:claimId/search-switch. `enabled: false` while the `cockpit` feature is off. */
export interface SearchSwitchState extends SwitchRow {
  enabled: boolean;
}

/** GET|POST /api/claims/search-switch: one entry per claim asked for. */
export interface SearchSwitchList {
  enabled: boolean;
  claims: Record<string, SwitchRow>;
}

export const SWITCH_ROW_OFF: SwitchRow = { on: false, by: null, at: null };
export const SEARCH_SWITCH_OFF: SearchSwitchState = { enabled: false, ...SWITCH_ROW_OFF };
export const SEARCH_SWITCH_LIST_OFF: SearchSwitchList = { enabled: false, claims: {} };

type Row = Record<string, unknown>;
const isRow = (v: unknown): v is Row => v !== null && typeof v === "object" && !Array.isArray(v);

// ---------------------------------------------------------------- the database's answer
export type SwitchAnswer =
  /** The claims the function answered for, by Monday claim item id. */
  | { kind: "ok"; claims: Map<string, SwitchRow>; changed: number }
  /** The function refused the server secret. */
  | { kind: "forbidden" }
  /** The function refused what it was asked: too_many, bad_claim_key, name_required, name_too_long, bad_request. */
  | { kind: "refused"; error: string }
  /** Not an answer this code understands. */
  | { kind: "malformed" };

const REFUSALS = new Set(["too_many", "bad_claim_key", "name_required", "name_too_long", "bad_request"]);

/**
 * Reads the JSON of map_search_switch_get / map_search_switch_set. Strict on purpose: a claim counts as on only
 * when its row says `on: true` with a boolean; a row that is not shaped right is dropped, so its claim reads as
 * off, never guessed on.
 */
export function readSwitchAnswer(data: unknown): SwitchAnswer {
  if (!isRow(data) || typeof data.ok !== "boolean") return { kind: "malformed" };
  if (data.ok !== true) {
    if (data.error === "forbidden") return { kind: "forbidden" };
    return typeof data.error === "string" && REFUSALS.has(data.error) ? { kind: "refused", error: data.error } : { kind: "malformed" };
  }
  if (!Array.isArray(data.claims)) return { kind: "malformed" };
  const claims = new Map<string, SwitchRow>();
  for (const c of data.claims) {
    if (!isRow(c) || typeof c.claim_key !== "string" || !ID_RE.test(c.claim_key) || typeof c.on !== "boolean") continue;
    const by = typeof c.by === "string" && c.by.trim() ? c.by.trim().slice(0, NAME_MAX) : null;
    const at = typeof c.at === "string" && !Number.isNaN(Date.parse(c.at)) ? c.at : null;
    claims.set(c.claim_key, { on: c.on, by, at });
  }
  const changed = typeof data.changed === "number" && Number.isInteger(data.changed) && data.changed >= 0 ? data.changed : 0;
  return { kind: "ok", claims, changed };
}

/** One claim out of an answer. A claim the answer does not name is off. */
export function switchState(claims: ReadonlyMap<string, SwitchRow>, claimId: string): SearchSwitchState {
  return { enabled: true, ...(claims.get(claimId) ?? SWITCH_ROW_OFF) };
}

/** Every claim asked for out of an answer, off when the answer does not name it. */
export function switchList(claims: ReadonlyMap<string, SwitchRow>, ids: readonly string[]): SearchSwitchList {
  return { enabled: true, claims: Object.fromEntries(ids.map((id) => [id, claims.get(id) ?? SWITCH_ROW_OFF])) };
}

// ---------------------------------------------------------------- what the routes accept
export type Parsed<T> = { ok: true; value: T } | { ok: false; status: 400 | 413; code: string; error: string };
const bad = (code: string, error: string, status: 400 | 413 = 400): { ok: false; status: 400 | 413; code: string; error: string } => ({ ok: false, status, code, error });

/**
 * Monday claim item ids from `?ids=a,b,c` (a string) or a JSON array. Each is 1–20 digits; repeats are dropped;
 * more than `max` is refused, not cut, so no claim is silently left out.
 */
export function parseIds(raw: unknown, max: number): Parsed<string[]> {
  const list = typeof raw === "string" ? raw.split(",").map((s) => s.trim()).filter(Boolean) : Array.isArray(raw) ? raw : null;
  if (list === null) return bad("bad_request", "ids must be a list of claim ids");
  const ids = new Set<string>();
  for (const v of list) {
    if (typeof v !== "string" || !ID_RE.test(v)) return bad("bad_request", "Invalid claim id");
    ids.add(v);
    if (ids.size > max) return bad("too_many", `At most ${max} claims at a time`, 413);
  }
  return { ok: true, value: [...ids] };
}

/** `{ on, by }` of a change. `on` must be a real boolean; a name is needed to turn the search on. */
export function parseSet(body: unknown): Parsed<{ on: boolean; by: string }> {
  if (!isRow(body)) return bad("bad_request", "Body must be a JSON object");
  if (typeof body.on !== "boolean") return bad("bad_request", "on must be true or false");
  const by = cleanText(body.by, NAME_MAX);
  if (by === undefined) return bad("bad_request", `by must be text up to ${NAME_MAX} characters`);
  if (body.on && !by) return bad("name_required", "Add your name before you turn the search on");
  return { ok: true, value: { on: body.on, by } };
}

// ---------------------------------------------------------------- the words on screen
export const COPY = {
  label: SWITCH_LABEL,
  offLine: "Nothing is searched and no landlord is contacted until this is on.",
  onLine: "The agent stops before submitting. William approves first.",
  confirm: "Start the search and landlord texts for this claim?",
  start: "Start",
  cancel: "Cancel",
  notSetUp: "Not set up yet.",
  noName: "Add your name to turn this on.",
  loadFailed: "Could not load this. Refresh to try again.",
  saveFailed: "Could not save. Nothing changed. Try again.",
  busy: "Too many changes in a few minutes. Try again shortly.",
  badge: "Search off",
} as const;

/** "Dec 2, 8:04 AM" in the device's time zone ("" for a date that cannot be read). `timeZone` is for tests. */
export function whenLabel(iso: string | null, timeZone?: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone });
}

/**
 * The two lines under the switch.
 *   on:   "On · turned on by Dana, Dec 2, 8:04 AM" and that the agent stops before submitting
 *   off:  one line: nothing is searched and no landlord is contacted until it is on (with who paused it, if someone did)
 */
export function switchCopy(s: SwitchRow, timeZone?: string): { status: string | null; line: string } {
  const when = whenLabel(s.at, timeZone);
  // "by Dana, Dec 2, 8:04 AM", "by Dana" or "Dec 2, 8:04 AM": whatever is known, nothing invented.
  const who = [s.by ? `by ${s.by}` : "", when].filter(Boolean).join(", ");
  if (s.on) return { status: who ? `On · turned on ${who}` : "On", line: COPY.onLine };
  return { status: null, line: who ? `Turned off ${who}. ${COPY.offLine}` : COPY.offLine };
}

/** The line after a save did not go through. */
export function saveError(status: number, code?: string | null): string {
  if (status === 429) return COPY.busy;
  if (code === "name_required") return COPY.noName;
  return COPY.saveFailed;
}

const claims = (n: number) => `${n} ${n === 1 ? "claim" : "claims"}`;

/** The bulk control's words for N claims whose search is off. `partial` is for when only `done` of them were saved. */
export function bulkCopy(n: number): { button: string; confirm: string; done: string; failed: string; partial: (done: number) => string } {
  return {
    button: `Turn on search for ${claims(n)}`,
    confirm: n === 1 ? COPY.confirm : `Start the search and landlord texts for ${claims(n)}?`,
    done: `Search is on for ${claims(n)}.`,
    failed: "Could not turn the search on. Nothing changed. Try again.",
    partial: (done) => `Search is on for ${done} of ${claims(n)}. Try again for the rest.`,
  };
}

/** `ids` in groups of at most `size`, in order (the routes take 200 per read and 50 per change). */
export function chunk<T>(ids: readonly T[], size: number): T[][] {
  const out: T[][] = [];
  for (let i = 0; i < ids.length; i += size) out.push(ids.slice(i, i + size));
  return out;
}
