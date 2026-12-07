// Hands-off claims cockpit (1 Dec 2026): what the map shows a searcher and an approver for one claim.
// Pure and client-safe: no fetch, no Supabase, no extension calls here.
//
//   contactStep      where a home is on the contact ladder: text first, call after a reply with a number
//   fitLine, fitRows a home's size, distance, rates, pets, availability and match score, each only when known
//   byRank           homes in the agent's own order
//   commsLines       the claim's comms log as display lines, newest last
//   sendAllBatch     the one-tap Send all batch for listings with no number (Furnished Finder and Zillow only)
//   approvalState    every approver in APPROVERS (William) says yes to every claim; submit unlocks only then
import { listingBrand, type Brand } from "./brand.ts";
import { strengthLabel } from "./result-sort.ts";

export type CommsChannel = "quo_text" | "sona_call" | "site_message" | "lookup" | "note" | "approval" | "submit" | "system";

export interface CommsRow {
  at: string;
  homeKey: string | null;
  channel: CommsChannel;
  direction: "in" | "out" | "none";
  actor: string;
  summary: string;
  body: string | null;
}

/** A home's status on the agent's graph (agent_state), as the map reads it. */
export type HomeStatus =
  | "suggested" | "accepted" | "site_message" | "messaged" | "answers_in" | "ok_to_call" | "called" | "verified"
  | "ready" | "submitted" | "declined" | "dropped" | "needs_person";

/**
 * What the cockpit shows beside a home's name. Only what the agent holds: a thing it does not know is absent,
 * never a guess. No landlord detail and no margin is ever here.
 */
export interface CockpitFit {
  /** 1, 2, 3…: the agent's own order among the homes shown. */
  rank?: number;
  /** The match score, 0 to 100. */
  score?: number;
  bedrooms?: number;
  bathrooms?: number;
  distanceMi?: number;
  /** What the family is quoted, per day. */
  ratePerDay?: number;
  /** What the owner charges, per month. */
  ownerMonthly?: number;
  /** "ok", "no", or the words the agent holds. */
  pets?: string;
  /** When the home is free, in words. */
  availability?: string;
}

export interface CockpitHome {
  homeKey: string;
  title: string;
  source: "internal" | "furnished_finder" | "zillow" | "other";
  status: HomeStatus;
  listingUrl: string | null;
  hasPhone: boolean;
  lookupDone: boolean;
  draft: string | null;
  siteMessageSent: boolean;
  /** Left out when the agent holds none of it. */
  fit?: CockpitFit;
}

export type StepPhase = "done" | "now" | "later";
/** `brand`: the step runs on that company's service, so the ladder shows its logo beside the words. */
export interface Step { key: string; label: string; phase: StepPhase; brand?: Brand }

const RANK: Partial<Record<HomeStatus, number>> = {
  accepted: 0, site_message: 0, messaged: 1, answers_in: 1, ok_to_call: 2, called: 3, verified: 4, ready: 4, submitted: 4,
};

/** The contact ladder for one home, in the words a searcher reads. "now" is what the home is waiting on. */
export function contactSteps(h: CockpitHome): Step[] {
  const r = RANK[h.status] ?? -1;
  const at = (n: number): StepPhase => (r > n ? "done" : r === n ? "now" : "later");
  const steps: Step[] = [];
  let first: StepPhase = at(0);
  if (!h.hasPhone || h.siteMessageSent || h.status === "site_message") {
    if (h.status === "site_message") steps.push({ key: "site", label: "Site message ready for Send all", phase: "now" });
    else if (h.siteMessageSent) steps.push({ key: "site", label: "Site message sent with Send all", phase: "done" });
    else if (!h.lookupDone) steps.push({ key: "lookup", label: "Looking up the owner's number", phase: r === 0 ? "now" : "later" });
    if (steps.length && steps[0].phase === "now") first = "later";
  } else if (h.lookupDone) {
    steps.push({ key: "lookup", label: "Number found for the owner", phase: "done" });
  }
  // Texts and calls go out from William's Quo line (the owner's call, 2 Dec 2026).
  if (!h.siteMessageSent) steps.push({ key: "text", label: "Text from William's line", phase: first, brand: "quo" });
  steps.push({ key: "reply", label: "Landlord replies with a number", phase: at(1) });
  steps.push({ key: "call", label: "Sona calls and confirms", phase: r >= 4 ? "done" : r >= 2 ? "now" : "later", brand: "quo" });
  return steps;
}

const BADGE: Record<HomeStatus, { label: string; tone: "ok" | "amber" | "info" | "bad" | "muted" }> = {
  suggested: { label: "Suggested", tone: "muted" },
  accepted: { label: "Assigned", tone: "muted" },
  site_message: { label: "Site message ready", tone: "amber" },
  messaged: { label: "Texted, waiting", tone: "amber" },
  answers_in: { label: "Replied", tone: "info" },
  ok_to_call: { label: "Replied with number", tone: "ok" },
  called: { label: "Called, checking", tone: "info" },
  verified: { label: "Verified by call", tone: "ok" },
  ready: { label: "Ready to approve", tone: "ok" },
  submitted: { label: "Submitted", tone: "ok" },
  declined: { label: "Declined", tone: "bad" },
  dropped: { label: "Dropped", tone: "bad" },
  needs_person: { label: "Needs you", tone: "amber" },
};
export const statusBadge = (s: HomeStatus) => BADGE[s] ?? { label: s, tone: "muted" as const };

// ---------------------------------------------------------------- a home's fit: rank, size, distance, rates, match
/** Homes in the agent's order: ranked homes first, by rank; the rest after them, in the order they came. */
export function byRank<T extends { fit?: { rank?: number } }>(homes: readonly T[]): T[] {
  return homes
    .map((h, i) => ({ h, i }))
    .sort((a, b) => (a.h.fit?.rank ?? Infinity) - (b.h.fit?.rank ?? Infinity) || a.i - b.i)
    .map((x) => x.h);
}

const tenth = (n: number) => String(Math.round(n * 10) / 10);
const wholeDollars = (n: number) => `$${Math.round(n).toLocaleString("en-US")}`;
/** To the cent when there are cents: "$168.25", "$2,000". */
const dollars = (n: number) => `$${n.toLocaleString("en-US", { minimumFractionDigits: Number.isInteger(n) ? 0 : 2, maximumFractionDigits: 2 })}`;
const beds = (n: number) => (n === 0 ? "Studio" : `${tenth(n)} bd`);

/** The rate to the family in full, to the cent: "$168.25 a day". */
export const ratePerDayText = (rate: number) => `${dollars(rate)} a day`;

/** The match score as shown: a whole number from 0 to 100, or null when the home has none. */
export const fitScore = (fit: CockpitFit | undefined): number | null => (fit?.score === undefined ? null : Math.round(fit.score));

/** The line under a home's name, "3 bd · 2 ba · 4.8 mi · $168/day", built only from what is known. Null when nothing is. */
export function fitLine(fit: CockpitFit | undefined): string | null {
  if (!fit) return null;
  const parts = [
    fit.bedrooms !== undefined ? beds(fit.bedrooms) : null,
    fit.bathrooms !== undefined ? `${tenth(fit.bathrooms)} ba` : null,
    fit.distanceMi !== undefined ? `${tenth(fit.distanceMi)} mi` : null,
    fit.ratePerDay !== undefined ? `${wholeDollars(fit.ratePerDay)}/day` : null,
  ].filter((p): p is string => p !== null);
  return parts.length ? parts.join(" · ") : null;
}

/** The detail list for the selected home: one row for each thing that is known, in this order, and no row for the rest. */
export function fitRows(fit: CockpitFit | undefined): { label: string; value: string }[] {
  if (!fit) return [];
  const size = [fit.bedrooms !== undefined ? beds(fit.bedrooms) : null, fit.bathrooms !== undefined ? `${tenth(fit.bathrooms)} ba` : null].filter(Boolean).join(" · ");
  const score = fitScore(fit);
  const rows: [string, string | null][] = [
    ["Size", size || null],
    ["Distance", fit.distanceMi !== undefined ? `${tenth(fit.distanceMi)} mi` : null],
    ["Pets", fit.pets === undefined ? null : fit.pets === "ok" ? "OK" : fit.pets === "no" ? "No pets" : fit.pets],
    ["Available", fit.availability ?? null],
    ["Owner rent", fit.ownerMonthly !== undefined ? `${dollars(fit.ownerMonthly)} a month` : null],
    ["Rate to the family", fit.ratePerDay !== undefined ? ratePerDayText(fit.ratePerDay) : null],
    ["Match", score !== null ? `${score} out of 100 · ${strengthLabel(score)}` : null],
  ];
  return rows.flatMap(([label, value]) => (value ? [{ label, value }] : []));
}

/**
 * The logo a comms line carries: Quo for its texts and for Sona's calls, the listing site for a site message
 * when the line's home is known and came from one. Null for everything else (notes, lookups, approvals).
 */
export function commsBrand(row: Pick<CommsRow, "channel" | "homeKey">, homeSources: Record<string, string> = {}): Brand | null {
  if (row.channel === "quo_text" || row.channel === "sona_call") return "quo";
  if (row.channel === "site_message" && row.homeKey) return listingBrand(homeSources[row.homeKey]);
  return null;
}

/**
 * The comms log, oldest first, one line each. Bodies are cut at 400 characters for the panel.
 * `homeSources` (home key → where the home came from) lets a site message show its listing site's logo.
 */
export function commsLines(rows: CommsRow[], homeTitles: Record<string, string> = {}, homeSources: Record<string, string> = {}) {
  return [...rows]
    .sort((a, b) => Date.parse(a.at) - Date.parse(b.at))
    .map((r) => ({
      ...r,
      who: r.actor === "landlord" && r.homeKey ? `${homeTitles[r.homeKey] ?? "Landlord"} landlord` : r.actor === "agent" ? "Agent" : r.actor,
      incoming: r.direction === "in",
      text: r.body ? (r.body.length > 400 ? r.body.slice(0, 399) + "…" : r.body) : null,
      brand: commsBrand(r, homeSources),
    }));
}

export const SEND_ALL_MAX = 10;
const SEND_ALL_HOSTS = new Set(["www.furnishedfinder.com", "www.zillow.com"]);

/** The batch the searcher's one tap sends (via the Nova Havens extension), and what was left out and why. */
export function sendAllBatch(claimId: string, homes: CockpitHome[]) {
  const items: { homeId: string; url: string; draft: string }[] = [];
  const skipped: { homeKey: string; reason: string }[] = [];
  for (const h of homes) {
    if (h.status !== "site_message" || h.siteMessageSent) continue;
    let host = "";
    try { host = h.listingUrl ? new URL(h.listingUrl).host : ""; } catch { host = ""; }
    if (!h.listingUrl?.startsWith("https://") || !SEND_ALL_HOSTS.has(host)) { skipped.push({ homeKey: h.homeKey, reason: "Not a Furnished Finder or Zillow listing" }); continue; }
    // What would be sent: a draft that is missing, or only spaces, is no message (the extension refuses a whole
    // batch for one empty message, so it must not get in).
    const draft = (h.draft ?? "").slice(0, 2000);
    if (!draft.trim()) { skipped.push({ homeKey: h.homeKey, reason: "No drafted message yet" }); continue; }
    if (items.length >= SEND_ALL_MAX) { skipped.push({ homeKey: h.homeKey, reason: `Only ${SEND_ALL_MAX} per batch` }); continue; }
    items.push({ homeId: h.homeKey, url: h.listingUrl, draft });
  }
  return { batchId: `${claimId}:${items.map((i) => i.homeId).join(",")}`, items, skipped };
}

/**
 * The id of one tap on Send: the claim and its homes, as sendAllBatch names them, plus a part that is new on every
 * tap (`at` is the time of the tap in milliseconds, `rand` a random number from 0 up to 1). The extension never
 * works the same id twice, so every tap has to be a batch of its own, or a person who closed the tabs without
 * sending could never open them again. What stops a message going twice is the extension's own memory of each home.
 */
export function sendAllTapId(batchId: string, at: number, rand: number): string {
  const when = Number.isFinite(at) && at > 0 ? Math.floor(at).toString(36) : "0";
  const salt = Math.floor((Number.isFinite(rand) ? Math.abs(rand) % 1 : 0) * 36 ** 6).toString(36).padStart(6, "0");
  return `${batchId}@${when}.${salt}`;
}

export type ApprovalValue = "approved" | "waiting" | "hold" | "reject";
const APPROVALS = new Set<string>(["approved", "waiting", "hold", "reject"] satisfies ApprovalValue[]);
export interface Approver { key: string; name: string }

/**
 * Who has to say yes before the agent submits a claim: William alone since 2 Dec 2026.
 * Everything reads this list. Add a person here and the panel, its lines and the parser follow.
 */
export const APPROVERS = [{ key: "william", name: "William" }] as const satisfies readonly Approver[];
export type ApproverKey = (typeof APPROVERS)[number]["key"];

/** "William", "William and Dana", "William, Dana and Sam". */
const listed = (names: string[]) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`);

/**
 * Where a claim's approval stands: one row per approver, whether every one has approved, and the line the panel
 * prints. A missing or unknown answer counts as waiting, and an empty list of approvers is never a yes.
 */
export function approvalState(approvals: Record<string, unknown>, approvers: readonly Approver[] = APPROVERS) {
  const rows = approvers.map((p) => {
    const v = approvals[p.key];
    return { ...p, value: (typeof v === "string" && APPROVALS.has(v) ? v : "waiting") as ApprovalValue };
  });
  const names = (of: typeof rows) => listed(of.map((r) => r.name));
  const held = rows.filter((r) => r.value === "hold" || r.value === "reject");
  const waiting = rows.filter((r) => r.value === "waiting");
  return {
    rows,
    allApproved: rows.length > 0 && rows.every((r) => r.value === "approved"),
    line: !rows.length
      ? "No approver is set"
      : held.length
        ? `${names(held)} put this on hold`
        : waiting.length
          ? `Waiting for ${names(waiting)}`
          : `${names(rows)} approved`,
  };
}

/** Where an approved claim goes: Nearsite claims to Nearsite, every other claim by email on its company's template. */
export const submitRoute = (source: string) => (source === "nearsite" ? "Nearsite proposal" : "Email on the company's template");

// ---------------------------------------------------------------- GET /api/claim/:id/cockpit
export interface CockpitResponse {
  enabled: boolean;
  found: boolean;
  source: string | null;
  searcher: string | null;
  stage: string | null;
  /** One answer per approver in APPROVERS; an approver with no row here is still waiting. */
  approvals: Partial<Record<ApproverKey, ApprovalValue>>;
  homes: CockpitHome[];
  comms: CommsRow[];
}

export const COCKPIT_OFF: CockpitResponse = { enabled: false, found: false, source: null, searcher: null, stage: null, approvals: {}, homes: [], comms: [] };

type Row = Record<string, unknown>;
const isRow = (v: unknown): v is Row => v !== null && typeof v === "object" && !Array.isArray(v);
const str = (v: unknown) => (typeof v === "string" && v.trim() ? v : null);
const SOURCES = new Set(["internal", "furnished_finder", "zillow"]);
const STATUSES = new Set<HomeStatus>(["suggested", "accepted", "site_message", "messaged", "answers_in", "ok_to_call", "called", "verified",
  "ready", "submitted", "declined", "dropped", "needs_person"]);
const CHANNELS = new Set<CommsChannel>(["quo_text", "sona_call", "site_message", "lookup", "note", "approval", "submit", "system"]);

/** A real number from `lo` to `hi`; anything else (text, NaN, out of range) is not a value. */
const num = (v: unknown, lo: number, hi: number) => (typeof v === "number" && Number.isFinite(v) && v >= lo && v <= hi ? v : undefined);
/** One tidy line of text, cut to `max`; not text, or blank, is not a value. */
const line = (v: unknown, max: number) => (typeof v === "string" ? v.replace(/\s+/g, " ").trim().slice(0, max).trim() || undefined : undefined);

/**
 * Reads a home's `fit` as map_agent_cockpit hands it on (the agent's own keys). Every field is checked on its
 * own: a bad one is left out and the rest are kept; a key this does not know is dropped. The score is held to
 * 0 to 100. Undefined when nothing usable is left.
 */
export function toCockpitFit(v: unknown): CockpitFit | undefined {
  if (!isRow(v)) return undefined;
  const pets = line(v.pets, 60);
  const read: CockpitFit = {
    rank: typeof v.rank === "number" && Number.isInteger(v.rank) && v.rank >= 1 && v.rank <= 9999 ? v.rank : undefined,
    score: typeof v.score === "number" && Number.isFinite(v.score) ? Math.min(100, Math.max(0, v.score)) : undefined,
    bedrooms: num(v.bedrooms, 0, 50),
    bathrooms: num(v.bathrooms, 0, 50),
    distanceMi: num(v.distance_mi, 0, 10_000),
    ratePerDay: num(v.rate_per_day, 0.01, 1_000_000),
    ownerMonthly: num(v.owner_monthly, 0.01, 10_000_000),
    pets: pets && pets.toLowerCase() !== "unknown" ? pets : undefined,   // "unknown" is not an answer: no row is shown for it
    availability: line(v.availability, 120),
  };
  const fit = Object.fromEntries(Object.entries(read).filter(([, x]) => x !== undefined)) as CockpitFit;
  return Object.keys(fit).length ? fit : undefined;
}

/**
 * Turns map_agent_cockpit's JSON into the response; anything malformed is dropped, never guessed.
 * Homes come back in the agent's order (`byRank`) when it ranked them, else in the order they were given.
 */
export function toCockpitResponse(data: unknown): CockpitResponse {
  if (!isRow(data) || data.ok !== true || data.found !== true) return { ...COCKPIT_OFF, enabled: true };
  const approvals: CockpitResponse["approvals"] = {};
  // Only the approvers in APPROVERS are read; a row for anyone else is ignored.
  if (isRow(data.approvals)) for (const { key } of APPROVERS) {
    const v = data.approvals[key];
    if (typeof v === "string" && APPROVALS.has(v)) approvals[key] = v as ApprovalValue;
  }
  const homes: CockpitHome[] = byRank((Array.isArray(data.homes) ? data.homes : []).filter(isRow).flatMap((h) => {
    const key = str(h.home_key), status = str(h.status) as HomeStatus | null;
    if (!key || !status || !STATUSES.has(status)) return [];
    const src = str(h.source), fit = toCockpitFit(h.fit);
    return [{ homeKey: key, title: str(h.title) ?? key, source: (src && SOURCES.has(src) ? src : "other") as CockpitHome["source"], status,
              listingUrl: str(h.listing_url), hasPhone: h.has_phone === true, lookupDone: h.lookup_done === true, draft: str(h.draft),
              siteMessageSent: h.site_message_sent === true, ...(fit ? { fit } : {}) }];
  }));
  const comms: CommsRow[] = (Array.isArray(data.comms) ? data.comms : []).filter(isRow).flatMap((c) => {
    const ch = str(c.channel) as CommsChannel | null, at = str(c.at), summary = str(c.summary);
    if (!ch || !CHANNELS.has(ch) || !at || !summary) return [];
    const dir = c.direction === "in" || c.direction === "out" ? c.direction : "none";
    return [{ at, homeKey: str(c.home_key), channel: ch, direction: dir, actor: str(c.actor) ?? "agent", summary, body: str(c.body) }];
  });
  return { enabled: true, found: true, source: str(data.source), searcher: str(data.searcher), stage: str(data.stage), approvals, homes, comms };
}
