// Pure logic for the Slack approval button handler. No network here, so it can be
// tested with node:test and imported by the Supabase Edge Function (Deno).

export const ACTIONS = new Set(["approve", "hold", "reject"]);

/** Who must approve when REQUIRED_APPROVERS_JSON is unset. The owner, 2 Dec 2026: William only. */
export const DEFAULT_REQUIRED = ["william"];

/**
 * Reads the handler's settings through get(name) (Deno.env.get in the function).
 *   APPROVERS_JSON           Slack user id -> person key, e.g. {"U00000000A1": "william"}
 *   REQUIRED_APPROVERS_JSON  who must approve, e.g. ["william"]; unset means DEFAULT_REQUIRED
 * A value that isn't valid JSON of the right shape fails closed: nobody can approve.
 */
export function approverSettings(get) {
  const parse = (name, fallback) => {
    const raw = get(name);
    if (raw === undefined || raw === null || raw === "") return fallback;
    try { return JSON.parse(raw); } catch { return null; }
  };
  const approvers = parse("APPROVERS_JSON", {});
  const required = parse("REQUIRED_APPROVERS_JSON", DEFAULT_REQUIRED);
  return {
    approvers: approvers && typeof approvers === "object" && !Array.isArray(approvers) ? approvers : {},
    required: Array.isArray(required) ? required.filter((p) => typeof p === "string" && p) : [],
  };
}

/** "william" -> "William". */
export function displayName(person) {
  const p = String(person || "");
  return p.charAt(0).toUpperCase() + p.slice(1);
}

/** ["a"] -> "A"; ["a", "b"] -> "A and B"; ["a", "b", "c"] -> "A, B and C". */
export function joinNames(people) {
  const n = people.map(displayName);
  return n.length < 2 ? n.join("") : `${n.slice(0, -1).join(", ")} and ${n[n.length - 1]}`;
}

/** Constant-time compare of two strings. */
function safeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let r = 0;
  for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return r === 0;
}

/** Verifies Slack's v0 request signature. Rejects anything older than 5 minutes. */
export async function verifySlack({ signingSecret, timestamp, signature, rawBody, nowSec }) {
  if (!signingSecret || !timestamp || !signature) return { ok: false, why: "missing signature headers" };
  const ts = Number(timestamp);
  if (!Number.isFinite(ts) || Math.abs(nowSec - ts) > 300) return { ok: false, why: "stale or bad timestamp" };
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey("raw", enc.encode(signingSecret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const mac = await crypto.subtle.sign("HMAC", key, enc.encode(`v0:${timestamp}:${rawBody}`));
  const hex = "v0=" + [...new Uint8Array(mac)].map((b) => b.toString(16).padStart(2, "0")).join("");
  return safeEqual(hex, signature) ? { ok: true } : { ok: false, why: "signature mismatch" };
}

/**
 * Turns a Slack block_actions payload into one approval row, or a refusal.
 * approvers: { "U00000000A1": "william" }   (Slack user id -> person key)
 * required:  ["william"]                    (only these people's presses are recorded)
 * Someone in approvers but not in required is refused like a stranger.
 */
export function toApprovalRow(payload, approvers, required = DEFAULT_REQUIRED) {
  if (!payload || payload.type !== "block_actions") return { refuse: "not a button press" };
  const act = (payload.actions || [])[0];
  if (!act || !ACTIONS.has(act.action_id)) return { refuse: "unknown action" };
  const blockId = String(act.block_id || "");
  if (!blockId.startsWith("nearsite_approval:")) return { refuse: "not a Nearsite approval card" };
  const batchId = String(act.value || "");
  if (!batchId || blockId !== `nearsite_approval:${batchId}`) return { refuse: "batch id mismatch" };
  const slackUser = payload.user && payload.user.id;
  const person = approvers[slackUser];
  if (!person || !required.includes(person)) {
    return { refuse: required.length ? `only ${joinNames(required)} can approve` : "no approvers are set up" };
  }
  return { row: { batch_id: batchId, person, action: act.action_id, slack_user: slackUser } };
}

/** Text for the card's context line after a press. Only the required people count. */
export function statusLine(rows, required) {
  const latest = {};
  for (const r of rows) latest[r.person] = r.action;
  const parts = required.map((p) => `${displayName(p)}: ${latest[p] === "approve" ? "approved" : latest[p] || "waiting"}`);
  const all = required.length > 0 && required.every((p) => latest[p] === "approve");
  return { text: parts.join(" · ") + (all ? " · ready to submit" : ""), allApproved: all };
}
