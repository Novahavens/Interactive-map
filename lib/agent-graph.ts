// Claims agent graph on the map (flag `agentGraph`): the pure half. The agent (agent/ in this repo) keeps every
// claim on a state graph and writes a short projection to agent_state; the map reads it through
// map_agent_state() and sends what people decide (tick or X, Submit, send back) through map_agent_event().
// No I/O and only type imports, so `npm run test:unit` covers every rule here.

export type AgentEventType = "human_pick" | "submit_pressed" | "person_action";

export interface AgentHome {
  status: string;
  label: string;
  waitingOn: string | null;
  /** The landlord message the agent drafted for this home (in-app send through the extension). */
  draft: string | null;
}

export interface AgentState {
  enabled: boolean;
  /** Claim key, e.g. "nearsite:90003" or "monday:1234567890". Null: the agent isn't running this claim. */
  claimKey: string | null;
  stage: string | null;
  label: string | null;
  waitingOn: string | null;
  homes: Record<string, AgentHome>;
  held: number;
}

export const NO_AGENT: AgentState = Object.freeze({ enabled: false, claimKey: null, stage: null, label: null, waitingOn: null, homes: {}, held: 0 }) as AgentState;

type Row = Record<string, unknown>;
const isRow = (v: unknown): v is Row => v !== null && typeof v === "object" && !Array.isArray(v);
const str = (v: unknown): string | null => (typeof v === "string" && v.trim() !== "" ? v : null);

/** map_agent_state's answer -> AgentState. Anything malformed reads as "not running". */
export function toAgentState(data: unknown): AgentState {
  if (!isRow(data) || data.ok !== true || !isRow(data.state)) return { ...NO_AGENT, enabled: true };
  const s = data.state;
  const homes: Record<string, AgentHome> = {};
  if (isRow(s.homes)) {
    for (const [k, h] of Object.entries(s.homes)) {
      if (!isRow(h) || !str(h.status)) continue;
      homes[k] = { status: String(h.status), label: str(h.label) ?? String(h.status), waitingOn: str(h.waiting_on), draft: str(h.draft) };
    }
  }
  return {
    enabled: true,
    claimKey: str(data.claim_key),
    stage: str(s.stage),
    label: str(s.label),
    waitingOn: str(s.waiting_on),
    homes,
    held: Array.isArray(s.held) ? s.held.length : 0,
  };
}

/** What a person can do to a home in this status. */
export function homeActions(status: string | null | undefined): { pick: boolean; message: boolean; sendBack: boolean } {
  return {
    pick: status === "suggested",
    // "site_message" is how the agent shows an accepted home that has no number yet and a listing page: same as accepted here.
    message: status === "accepted" || status === "site_message" || status === "messaged",
    sendBack: status === "needs_person",
  };
}

/** Submit is offered only when the claim is ready (a home passed the checker). */
export const canSubmit = (st: AgentState) => st.enabled && st.stage === "ready";

/**
 * Which person actions the event route takes, by which features are on. With `agentGraph` on: all of them. With only
 * `cockpit` on: only "my site message went" (Send all needs it); ticks, Submit, drop and send-back stay with the
 * agent's own panel, so turning the cockpit on never opens them by the back door.
 */
export function eventAllowed(ev: { type: AgentEventType; payload: Record<string, unknown> }, on: { agentGraph: boolean; cockpit: boolean }): boolean {
  if (on.agentGraph) return true;
  return on.cockpit && ev.type === "person_action" && ev.payload.action === "site_message_sent";
}

const HOME_KEY_RE = /^[A-Za-z0-9:_-]{1,80}$/;
const RESUME_TO = new Set(["messaged", "ok_to_call", "called", "verified"]);

/** Validates a POST body from the panel. Returns the event or an error message. */
export function parseAgentEvent(body: unknown): { ok: true; type: AgentEventType; homeKey: string | null; payload: Row } | { ok: false; error: string } {
  if (!isRow(body)) return { ok: false, error: "Expected a JSON object" };
  const type = body.type;
  if (type === "submit_pressed") return { ok: true, type, homeKey: null, payload: {} };
  const homeKey = str(body.homeKey);
  if (!homeKey || !HOME_KEY_RE.test(homeKey)) return { ok: false, error: "Invalid home" };
  if (type === "human_pick") {
    if (body.decision !== "accept" && body.decision !== "decline") return { ok: false, error: "decision must be accept or decline" };
    return { ok: true, type, homeKey, payload: { decision: body.decision } };
  }
  if (type === "person_action") {
    if (body.action === "drop") return { ok: true, type, homeKey, payload: { action: "drop" } };
    if (body.action === "resume" && typeof body.resumeTo === "string" && RESUME_TO.has(body.resumeTo))
      return { ok: true, type, homeKey, payload: { action: "resume", resume_to: body.resumeTo } };
    // A person's listing-site message went (Send all). The agent moves the home on from the site-message step.
    if (body.action === "site_message_sent") return { ok: true, type, homeKey, payload: { action: "site_message_sent" } };
    return { ok: false, error: "action must be drop, resume with a step, or site_message_sent" };
  }
  return { ok: false, error: "Unknown action" };
}

// ---------------------------------------------------------------- Send all: telling the agent a site message went
// The extension answers a batch with { ok, error?, batchId, results: [{ homeId, filled, sent, error? }] }. For every
// home it reports as sent, the map posts one person_action through POST /api/claim/:claimId/agent/event. A home the
// extension only filled in is posted the same way once the person says "I sent it" for that one home.

/** The body the map posts once a person's listing-site message went. `by` is the name this device remembers. */
export function siteMessageSentEvent(homeKey: string, by?: string | null): Record<string, unknown> {
  const name = (by ?? "").replace(/\s+/g, " ").trim().slice(0, 60);
  return { type: "person_action", homeKey, action: "site_message_sent", ...(name ? { by: name } : {}) };
}

export interface SendAllResult {
  homeId: string;
  filled: boolean;
  sent: boolean;
  error: string | null;
}

/**
 * Reads the extension's answer to a batch. Only homes that were in the batch count, each once, in the batch's
 * order; `sent` and `filled` only when exactly true; a home the answer leaves out was not sent. An answer that is
 * missing, refused or malformed is a failed batch, with the extension's own reason when it gave one.
 */
export function readSendAllReply(
  reply: unknown,
  homeIds: readonly string[],
): { ok: true; results: SendAllResult[]; sent: string[] } | { ok: false; error: string | null } {
  if (!isRow(reply) || reply.ok !== true || !Array.isArray(reply.results)) return { ok: false, error: isRow(reply) ? str(reply.error) : null };
  const byHome = new Map<string, Row>();
  for (const r of reply.results) if (isRow(r) && typeof r.homeId === "string" && !byHome.has(r.homeId)) byHome.set(r.homeId, r);
  const results = [...new Set(homeIds)].map((homeId): SendAllResult => {
    const r = byHome.get(homeId);
    const sent = r?.sent === true;
    return { homeId, filled: sent || r?.filled === true, sent, error: sent ? null : str(r?.error) };
  });
  return { ok: true, results, sent: results.filter((r) => r.sent).map((r) => r.homeId) };
}

/** Sends one event body for a claim; true when the route took it. The caller supplies it (fetch in the browser). */
export type PostAgentEvent = (claimId: string, body: Record<string, unknown>) => Promise<boolean>;

/**
 * Tells the agent about each sent site message, one home after the other. Returns the homes it could not be told
 * about (the route is off, the network dropped, the agent is not running the claim). Never throws.
 */
export async function reportSiteMessagesSent(claimId: string, homeKeys: readonly string[], post: PostAgentEvent, by?: string | null): Promise<string[]> {
  const failed: string[] = [];
  for (const homeKey of [...new Set(homeKeys)]) {
    let ok = false;
    try {
      ok = (await post(claimId, siteMessageSentEvent(homeKey, by))) === true;
    } catch {
      ok = false;
    }
    if (!ok) failed.push(homeKey);
  }
  return failed;
}

/** What the agent has been told about one home whose message went: on its way, recorded, or could not be told. */
export type AgentTold = "telling" | "told" | "untold";

/**
 * Remembers which homes of a claim the agent has been told about, so a home is never told twice and never while a
 * post for it is still on its way (two quick presses post once). A home whose post failed can be told again.
 * `by` is read at each post (the name this device remembers); `onChange` runs whenever a home's state changes.
 */
export function createTeller(claimId: string, post: PostAgentEvent, by?: () => string | null) {
  const state = new Map<string, AgentTold>();
  return {
    /** Every home whose message was said to have gone, and how far telling the agent got (a copy). */
    state: (): ReadonlyMap<string, AgentTold> => new Map(state),
    /** Tells the agent about the homes that still need it. Resolves with the ones recorded now and the ones that failed. */
    async tell(homeKeys: readonly string[], onChange?: () => void): Promise<{ told: string[]; failed: string[] }> {
      const keys = [...new Set(homeKeys)].filter((k) => state.get(k) !== "telling" && state.get(k) !== "told");
      if (!keys.length) return { told: [], failed: [] };
      for (const k of keys) state.set(k, "telling");
      onChange?.();
      let name: string | null = null;
      try { name = by?.() ?? null; } catch { name = null; }
      const failed = new Set(await reportSiteMessagesSent(claimId, keys, post, name));
      for (const k of keys) state.set(k, failed.has(k) ? "untold" : "told");
      onChange?.();
      return { told: keys.filter((k) => !failed.has(k)), failed: keys.filter((k) => failed.has(k)) };
    },
  };
}

/**
 * What one listing of a worked batch shows: its line, and whether the person can say "I sent it" (the extension
 * only fills the box until its own send setting is on, so the person presses Send and says so here).
 *   sent      the extension sent it. Nothing to press.
 *   open      not sent. The extension's own line and the "I sent it" button (`saying`: pressed, being recorded).
 *   recorded  the person said it went and the agent has been told. The button is gone for good.
 *   untold    the person said it went but the agent could not be told. The note under the list offers to try again.
 */
export function sendAllItem(r: SendAllResult, told?: AgentTold | null): { state: "sent" | "open" | "recorded" | "untold"; line: string; canSay: boolean; saying: boolean } {
  if (r.sent) return { state: "sent", line: "Sent", canSay: false, saying: false };
  if (told === "told") return { state: "recorded", line: "Recorded as sent", canSay: false, saying: false };
  if (told === "untold") return { state: "untold", line: "Not recorded yet", canSay: false, saying: false };
  return { state: "open", line: sendAllLine(r), canSay: told !== "telling", saying: told === "telling" };
}

/** The line under the batch once the extension has answered. */
export function sendAllNote(sent: number, total: number): string {
  return sent === total ? `Sent ${sent} message${sent === 1 ? "" : "s"}.` : `Sent ${sent} of ${total}. The rest are open in tabs for you to finish.`;
}

/** What happened to one listing of the batch, in the words a searcher reads. */
export function sendAllLine(r: SendAllResult): string {
  if (r.sent) return "Sent";
  if (r.error) return r.error;
  return r.filled ? "Filled in. Press Send in its tab." : "Not filled in. Finish it in its tab.";
}

/** The line shown when a message went but the agent could not be told. `names` are the homes' titles. */
export function untoldNote(names: readonly string[]): string {
  if (!names.length) return "";
  const many = names.length > 1;
  const listed = many ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0];
  return `The message${many ? "s" : ""} to ${listed} went, but the agent could not be told. Don't send ${many ? "them" : "it"} again: tell the agent again.`;
}

/** The home a person sees in the panel: the agent's step for it, or null when the agent hasn't got it. */
export function homeStep(st: AgentState | null, propertyId: string | null | undefined): AgentHome | null {
  if (!st?.enabled || !propertyId) return null;
  return st.homes[propertyId] ?? null;
}

/** Counts for the claim line: homes the agent is working, waiting on a person, and ready to submit. */
export function claimCounts(st: AgentState): { homes: number; needYou: number; ready: number } {
  const hs = Object.values(st.homes);
  return {
    homes: hs.length,
    needYou: hs.filter((h) => h.status === "suggested" || h.status === "needs_person").length,
    ready: hs.filter((h) => h.status === "ready").length,
  };
}

/**
 * Which claim the cockpit follows: the open work item, so a Nearsite claim opened from the drawer counts as
 * much as a Claim Process claim (both are Monday item ids that map_claim_refs resolves).
 */
export function agentClaimFor(on: boolean, work: { id: string } | null | undefined): string | null {
  return on && work?.id ? work.id : null;
}

/** Re-read soon after a decision (the agent picks it up within seconds), slower otherwise, never in a hidden tab. */
export const AGENT_POLL_FAST_MS = 4_000;
export const AGENT_POLL_SLOW_MS = 20_000;
export const AGENT_FAST_WINDOW_MS = 60_000;
export function agentPollDelay(now: number, lastSentAt: number | null, hidden: boolean): number | null {
  if (hidden) return null;
  return lastSentAt !== null && now - lastSentAt < AGENT_FAST_WINDOW_MS ? AGENT_POLL_FAST_MS : AGENT_POLL_SLOW_MS;
}
