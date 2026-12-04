import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import {
  AGENT_FAST_WINDOW_MS,
  AGENT_POLL_FAST_MS,
  AGENT_POLL_SLOW_MS,
  NO_AGENT,
  agentClaimFor,
  agentPollDelay,
  canSubmit,
  claimCounts,
  createTeller,
  eventAllowed,
  homeActions,
  homeStep,
  parseAgentEvent,
  readSendAllReply,
  reportSiteMessagesSent,
  sendAllItem,
  sendAllLine,
  sendAllNote,
  siteMessageSentEvent,
  toAgentState,
  untoldNote,
} from "../../lib/agent-graph.ts";
import { SEND_ALL_MAX, sendAllBatch, sendAllTapId, type CockpitHome } from "../../lib/cockpit.ts";

const answer = {
  ok: true,
  claim_key: "nearsite:90001",
  state: {
    stage: "ready",
    label: "Ready to submit",
    waiting_on: null,
    homes: {
      "111": { status: "suggested", label: "Suggested", waiting_on: "a person to tick or X", draft: null },
      "222": { status: "accepted", label: "Accepted", waiting_on: null, draft: "Hi! This is the housing team." },
      "333": { status: "ready", label: "Ready", waiting_on: null },
      bad: { label: "no status" },
    },
    held: ["w1", "w2"],
  },
};

test("toAgentState reads the projection and drops malformed homes", () => {
  const st = toAgentState(answer);
  assert.equal(st.enabled, true);
  assert.equal(st.claimKey, "nearsite:90001");
  assert.equal(st.stage, "ready");
  assert.deepEqual(Object.keys(st.homes), ["111", "222", "333"]);
  assert.equal(st.homes["222"].draft, "Hi! This is the housing team.");
  assert.equal(st.homes["333"].draft, null);
  assert.equal(st.held, 2);
});

test("toAgentState: a refusal or an unknown claim reads as not running", () => {
  for (const d of [null, { ok: false, error: "forbidden" }, { ok: true, claim_key: null, state: null }, "x"]) {
    const st = toAgentState(d);
    assert.equal(st.enabled, true);
    assert.equal(st.claimKey, null);
    assert.deepEqual(st.homes, {});
  }
  assert.equal(NO_AGENT.enabled, false);
});

test("homeActions: tick or X only when suggested; message once accepted; hand back when it needs a person", () => {
  assert.deepEqual(homeActions("suggested"), { pick: true, message: false, sendBack: false });
  assert.deepEqual(homeActions("accepted"), { pick: false, message: true, sendBack: false });
  assert.deepEqual(homeActions("site_message"), { pick: false, message: true, sendBack: false });
  assert.deepEqual(homeActions("messaged"), { pick: false, message: true, sendBack: false });
  assert.deepEqual(homeActions("needs_person"), { pick: false, message: false, sendBack: true });
  assert.deepEqual(homeActions("verified"), { pick: false, message: false, sendBack: false });
  assert.deepEqual(homeActions(undefined), { pick: false, message: false, sendBack: false });
});

test("Submit shows only when the claim is ready", () => {
  const st = toAgentState(answer);
  assert.equal(canSubmit(st), true);
  assert.equal(canSubmit({ ...st, stage: "sourcing" }), false);
  assert.equal(canSubmit(NO_AGENT), false);
});

test("homeStep and claimCounts", () => {
  const st = toAgentState(answer);
  assert.equal(homeStep(st, "111")?.status, "suggested");
  assert.equal(homeStep(st, "999"), null);
  assert.equal(homeStep(null, "111"), null);
  assert.deepEqual(claimCounts(st), { homes: 3, needYou: 1, ready: 1 });
});

test("parseAgentEvent accepts a tick or X, Submit, drop and hand back, and nothing else of that kind", () => {
  assert.deepEqual(parseAgentEvent({ type: "submit_pressed" }), { ok: true, type: "submit_pressed", homeKey: null, payload: {} });
  assert.deepEqual(parseAgentEvent({ type: "human_pick", homeKey: "111", decision: "accept" }), {
    ok: true, type: "human_pick", homeKey: "111", payload: { decision: "accept" },
  });
  assert.deepEqual(parseAgentEvent({ type: "person_action", homeKey: "111", action: "resume", resumeTo: "verified" }), {
    ok: true, type: "person_action", homeKey: "111", payload: { action: "resume", resume_to: "verified" },
  });
  assert.equal(parseAgentEvent({ type: "person_action", homeKey: "111", action: "drop" }).ok, true);
  for (const bad of [
    null,
    [],
    { type: "send_text" },
    { type: "human_pick", homeKey: "111", decision: "maybe" },
    { type: "human_pick", homeKey: "../x", decision: "accept" },
    { type: "human_pick", decision: "accept" },
    { type: "person_action", homeKey: "111", action: "resume", resumeTo: "submitted" },
    { type: "person_action", homeKey: "111", action: "delete" },
  ]) {
    assert.equal(parseAgentEvent(bad).ok, false, JSON.stringify(bad));
  }
});

// ---------------------------------------------------------------- Send all: a site message went

test("parseAgentEvent accepts person_action site_message_sent, in the inbox shape the agent reads", () => {
  // PRD section 5: { type: person_action, home_key, payload: { action: "site_message_sent" } }.
  assert.deepEqual(parseAgentEvent({ type: "person_action", homeKey: "ff:000003", action: "site_message_sent" }), {
    ok: true, type: "person_action", homeKey: "ff:000003", payload: { action: "site_message_sent" },
  });
  // Nothing else the caller adds reaches the payload.
  assert.deepEqual(
    parseAgentEvent({ type: "person_action", homeKey: "h4", action: "site_message_sent", by: "Alex", resumeTo: "verified", payload: { action: "drop" }, sent: false, url: "https://evil.example" }),
    { ok: true, type: "person_action", homeKey: "h4", payload: { action: "site_message_sent" } },
  );
});

test("parseAgentEvent rejects a site_message_sent that is not for one valid home, or not spelled exactly", () => {
  for (const bad of [
    { type: "person_action", action: "site_message_sent" },
    { type: "person_action", homeKey: "", action: "site_message_sent" },
    { type: "person_action", homeKey: null, action: "site_message_sent" },
    { type: "person_action", homeKey: 42, action: "site_message_sent" },
    { type: "person_action", homeKey: ["h4"], action: "site_message_sent" },
    { type: "person_action", homeKey: "../h4", action: "site_message_sent" },
    { type: "person_action", homeKey: "h 4", action: "site_message_sent" },
    { type: "person_action", homeKey: "h4;drop", action: "site_message_sent" },
    { type: "person_action", homeKey: "h".repeat(81), action: "site_message_sent" },
    { type: "person_action", homeKey: "h4", action: "site_message_send" },
    { type: "person_action", homeKey: "h4", action: "SITE_MESSAGE_SENT" },
    { type: "person_action", homeKey: "h4", action: " site_message_sent" },
    { type: "person_action", homeKey: "h4", action: ["site_message_sent"] },
    { type: "person_action", homeKey: "h4", action: { action: "site_message_sent" } },
    { type: "person_action", homeKey: "h4", payload: { action: "site_message_sent" } },
    { type: "person_action", homeKey: "h4" },
    { type: "site_message_sent", homeKey: "h4" },
    { type: "site_message_sent", homeKey: "h4", action: "site_message_sent" },
    { type: "human_pick", homeKey: "h4", action: "site_message_sent" },
    { type: "person_action", homeKey: "h4", action: "quo_text_sent" },
    "site_message_sent",
    [{ type: "person_action", homeKey: "h4", action: "site_message_sent" }],
  ]) {
    const r = parseAgentEvent(bad);
    assert.equal(r.ok, false, JSON.stringify(bad));
    assert.ok(!r.ok && r.error.length > 0);
  }
  // The reason names what is allowed.
  const r = parseAgentEvent({ type: "person_action", homeKey: "h4", action: "site_message_send" });
  assert.equal(!r.ok && r.error, "action must be drop, resume with a step, or site_message_sent");
  // Submit stays Submit: an action word on it never turns it into a sent message.
  assert.deepEqual(parseAgentEvent({ type: "submit_pressed", action: "site_message_sent", homeKey: "h4" }), { ok: true, type: "submit_pressed", homeKey: null, payload: {} });
  // The older actions still read as before.
  assert.deepEqual(parseAgentEvent({ type: "person_action", homeKey: "h4", action: "drop" }), { ok: true, type: "person_action", homeKey: "h4", payload: { action: "drop" } });
});

test("siteMessageSentEvent builds a body the event route's parser takes", () => {
  assert.deepEqual(siteMessageSentEvent("h4"), { type: "person_action", homeKey: "h4", action: "site_message_sent" });
  assert.deepEqual(siteMessageSentEvent("h4", "  Alex   Example "), { type: "person_action", homeKey: "h4", action: "site_message_sent", by: "Alex Example" });
  assert.deepEqual(siteMessageSentEvent("h4", "  "), { type: "person_action", homeKey: "h4", action: "site_message_sent" });
  assert.equal(String(siteMessageSentEvent("h4", "n".repeat(80)).by).length, 60, "the route takes names up to 60 characters");
  assert.deepEqual(parseAgentEvent(siteMessageSentEvent("h4", "Alex")), { ok: true, type: "person_action", homeKey: "h4", payload: { action: "site_message_sent" } });
});

test("readSendAllReply: only homes of the batch, each once, and sent only when exactly true", () => {
  const reply = {
    ok: true,
    batchId: "9900000001:h1,h2,h3,h4",
    results: [
      { homeId: "h2", filled: true, sent: false },
      { homeId: "h1", filled: true, sent: true },
      { homeId: "h3", filled: false, sent: false, error: "The message box was not found." },
      { homeId: "h1", filled: true, sent: false },
      { homeId: "stranger", filled: true, sent: true },
      { homeId: "h4", filled: true, sent: "true" },
      null,
      "h4",
    ],
  };
  const r = readSendAllReply(reply, ["h1", "h2", "h3", "h4", "h5"]);
  assert.ok(r.ok);
  assert.deepEqual(r.sent, ["h1"], "a home that was not in the batch is never reported, and the word true is not true");
  assert.deepEqual(r.results, [
    { homeId: "h1", filled: true, sent: true, error: null },
    { homeId: "h2", filled: true, sent: false, error: null },
    { homeId: "h3", filled: false, sent: false, error: "The message box was not found." },
    { homeId: "h4", filled: true, sent: false, error: null },
    { homeId: "h5", filled: false, sent: false, error: null },
  ]);
  // The extension's own send setting is off: everything filled, nothing sent, so nothing to tell the agent.
  const off = readSendAllReply({ ok: true, batchId: "b", results: [{ homeId: "h1", filled: true, sent: false }, { homeId: "h2", filled: true, sent: false }] }, ["h1", "h2"]);
  assert.deepEqual(off.ok && off.sent, []);
});

test("readSendAllReply: a missing, refused or malformed answer is a failed batch", () => {
  assert.deepEqual(readSendAllReply(undefined, ["h1"]), { ok: false, error: null });
  assert.deepEqual(readSendAllReply(null, ["h1"]), { ok: false, error: null });
  assert.deepEqual(readSendAllReply("ok", ["h1"]), { ok: false, error: null });
  assert.deepEqual(readSendAllReply({ ok: false, error: "A batch can hold at most 10 messages.", batchId: "b", results: [] }, ["h1"]), { ok: false, error: "A batch can hold at most 10 messages." });
  assert.deepEqual(readSendAllReply({ ok: false, results: [{ homeId: "h1", filled: true, sent: true }] }, ["h1"]), { ok: false, error: null }, "a refusal sends nothing, whatever it carries");
  assert.deepEqual(readSendAllReply({ ok: true }, ["h1"]), { ok: false, error: null });
  assert.deepEqual(readSendAllReply({ ok: "true", results: [] }, ["h1"]), { ok: false, error: null });
  // The old open-listing answer ({ ok: true } with no results) is not a batch answer.
  assert.deepEqual(readSendAllReply({ ok: true, results: "none" }, ["h1"]), { ok: false, error: null });
});

test("after a batch the agent is told once for each sent home, and only those", async () => {
  const posts: { claimId: string; body: Record<string, unknown> }[] = [];
  const post = async (claimId: string, body: Record<string, unknown>) => { posts.push({ claimId, body }); return true; };
  const reply = readSendAllReply({ ok: true, batchId: "b", results: [
    { homeId: "h1", filled: true, sent: true }, { homeId: "h2", filled: true, sent: false }, { homeId: "h3", filled: true, sent: true }, { homeId: "h9", filled: true, sent: true },
  ] }, ["h1", "h2", "h3"]);
  assert.ok(reply.ok);
  assert.deepEqual(await reportSiteMessagesSent("9900000001", reply.sent, post, "Alex (example)"), []);
  assert.deepEqual(posts, [
    { claimId: "9900000001", body: { type: "person_action", homeKey: "h1", action: "site_message_sent", by: "Alex (example)" } },
    { claimId: "9900000001", body: { type: "person_action", homeKey: "h3", action: "site_message_sent", by: "Alex (example)" } },
  ]);
  // Every body is one the route's parser takes.
  for (const p of posts) assert.equal(parseAgentEvent(p.body).ok, true);
  // Nothing sent, nothing posted.
  posts.length = 0;
  assert.deepEqual(await reportSiteMessagesSent("9900000001", [], post), []);
  assert.equal(posts.length, 0);
  // The same home twice is told once.
  assert.deepEqual(await reportSiteMessagesSent("9900000001", ["h1", "h1"], post), []);
  assert.equal(posts.length, 1);
});

test("a post that fails is reported back, and the other homes are still told", async () => {
  const tried: string[] = [];
  const post = async (_claimId: string, body: Record<string, unknown>) => {
    tried.push(String(body.homeKey));
    if (body.homeKey === "h1") return false;                       // the route said no (switched off, refused)
    if (body.homeKey === "h2") throw new Error("network dropped");  // the request never got there
    if (body.homeKey === "h3") return "yes" as unknown as boolean;  // only a real yes counts
    return true;
  };
  assert.deepEqual(await reportSiteMessagesSent("9900000001", ["h1", "h2", "h3", "h4"], post), ["h1", "h2", "h3"]);
  assert.deepEqual(tried, ["h1", "h2", "h3", "h4"]);
});

test("Send all wording: the result of the send, each listing's line, and the note when the agent could not be told", () => {
  assert.equal(sendAllNote(1, 1), "Sent 1 message.");
  assert.equal(sendAllNote(3, 3), "Sent 3 messages.");
  assert.equal(sendAllNote(1, 3), "Sent 1 of 3. The rest are open in tabs for you to finish.");
  assert.equal(sendAllNote(0, 2), "Sent 0 of 2. The rest are open in tabs for you to finish.");
  assert.equal(sendAllLine({ homeId: "h1", filled: true, sent: true, error: null }), "Sent");
  assert.equal(sendAllLine({ homeId: "h1", filled: true, sent: false, error: null }), "Filled in. Press Send in its tab.");
  assert.equal(sendAllLine({ homeId: "h1", filled: false, sent: false, error: null }), "Not filled in. Finish it in its tab.");
  assert.equal(sendAllLine({ homeId: "h1", filled: false, sent: false, error: "The message box was not found." }), "The message box was not found.");
  assert.equal(untoldNote([]), "");
  assert.equal(untoldNote(["Lakeside cottage"]), "The message to Lakeside cottage went, but the agent could not be told. Don't send it again: tell the agent again.");
  assert.equal(untoldNote(["A", "B", "C"]), "The messages to A, B and C went, but the agent could not be told. Don't send them again: tell the agent again.");
});

test("I sent it: one home is told once, however often it is pressed, and a failed post can be tried again", async () => {
  const posts: { claimId: string; body: Record<string, unknown> }[] = [];
  let fail = new Set<string>();
  const gate: { open: (() => void) | null } = { open: null };
  const post = async (claimId: string, body: Record<string, unknown>) => {
    posts.push({ claimId, body });
    if (gate.open === null) await new Promise<void>((go) => { gate.open = go; }); // the first post waits until let go
    return !fail.has(String(body.homeKey));
  };
  let name = "Alex (example)";
  let changes = 0;
  const teller = createTeller("9900000001", post, () => name);
  const onChange = () => { changes++; };

  // Two quick presses for the same home while the first post is still on its way: one post.
  const first = teller.tell(["h4"], onChange);
  assert.deepEqual([...teller.state()], [["h4", "telling"]]);
  const second = teller.tell(["h4"], onChange);
  assert.deepEqual(await second, { told: [], failed: [] });
  assert.equal(posts.length, 1);
  assert.ok(gate.open, "the first post is still on its way");
  gate.open();
  assert.deepEqual(await first, { told: ["h4"], failed: [] });
  assert.deepEqual(posts, [{ claimId: "9900000001", body: { type: "person_action", homeKey: "h4", action: "site_message_sent", by: "Alex (example)" } }]);
  assert.deepEqual([...teller.state()], [["h4", "told"]]);
  assert.equal(changes, 2, "once when the post starts, once when it ends");

  // Recorded: pressing again, alone or with others, never posts for it again.
  assert.deepEqual(await teller.tell(["h4"], onChange), { told: [], failed: [] });
  assert.equal(posts.length, 1);
  assert.equal(changes, 2);

  // A post that fails leaves the home untold, and it can be told again. The others are not posted a second time.
  fail = new Set(["h5"]);
  name = "Sam Sample";
  assert.deepEqual(await teller.tell(["h4", "h5", "h6", "h5"]), { told: ["h6"], failed: ["h5"] });
  assert.deepEqual(posts.slice(1).map((p) => [p.body.homeKey, p.body.by]), [["h5", "Sam Sample"], ["h6", "Sam Sample"]], "the name is read at each post");
  assert.deepEqual([...teller.state()], [["h4", "told"], ["h5", "untold"], ["h6", "told"]]);
  fail = new Set();
  assert.deepEqual(await teller.tell(["h5", "h6"]), { told: ["h5"], failed: [] });
  assert.deepEqual(posts.map((p) => p.body.homeKey), ["h4", "h5", "h6", "h5"]);
  assert.deepEqual([...teller.state().values()], ["told", "told", "told"]);
  // Every body is one the event route's parser takes, and the state handed out is a copy.
  for (const p of posts) assert.equal(parseAgentEvent(p.body).ok, true);
  (teller.state() as unknown as Map<string, string>).delete("h4");
  assert.equal(teller.state().get("h4"), "told");

  // No name, or a name that cannot be read: the post still goes, without one.
  const quiet: Record<string, unknown>[] = [];
  const nameless = createTeller("9900000001", async (_c, body) => { quiet.push(body); return true; }, () => { throw new Error("storage is blocked"); });
  assert.deepEqual(await nameless.tell(["h1"]), { told: ["h1"], failed: [] });
  assert.deepEqual(await createTeller("9900000001", async (_c, body) => { quiet.push(body); return true; }).tell(["h2"]), { told: ["h2"], failed: [] });
  assert.deepEqual(quiet, [
    { type: "person_action", homeKey: "h1", action: "site_message_sent" },
    { type: "person_action", homeKey: "h2", action: "site_message_sent" },
  ]);
});

test("each listing of a worked batch: the I sent it button shows only while it is the person's to say", () => {
  const filled = { homeId: "h4", filled: true, sent: false, error: null };
  const noBox = { homeId: "h4", filled: false, sent: false, error: "The message box was not found." };
  const sent = { homeId: "h4", filled: true, sent: true, error: null };
  // The extension only filled it in (its send setting is off): the person presses Send, then says so.
  assert.deepEqual(sendAllItem(filled), { state: "open", line: "Filled in. Press Send in its tab.", canSay: true, saying: false });
  assert.deepEqual(sendAllItem(filled, null), sendAllItem(filled));
  assert.deepEqual(sendAllItem(noBox), { state: "open", line: "The message box was not found.", canSay: true, saying: false });
  // Pressed: nothing more to press while it is recorded, and nothing ever again once it is.
  assert.deepEqual(sendAllItem(filled, "telling"), { state: "open", line: "Filled in. Press Send in its tab.", canSay: false, saying: true });
  assert.deepEqual(sendAllItem(filled, "told"), { state: "recorded", line: "Recorded as sent", canSay: false, saying: false });
  assert.deepEqual(sendAllItem(noBox, "told"), { state: "recorded", line: "Recorded as sent", canSay: false, saying: false });
  // The post failed: the retry is the note's "Tell the agent again", not a second "I sent it".
  assert.deepEqual(sendAllItem(filled, "untold"), { state: "untold", line: "Not recorded yet", canSay: false, saying: false });
  // The extension sent it: never the person's to say, whatever the agent has been told so far.
  for (const told of [undefined, "telling", "told", "untold"] as const) {
    assert.deepEqual(sendAllItem(sent, told), { state: "sent", line: "Sent", canSay: false, saying: false });
  }
});

test("the batch the map hands over is one the extension's rules take, and its homes are the ones reported back", () => {
  const home = (o: Partial<CockpitHome>): CockpitHome => ({
    homeKey: "h1", title: "Lakeside cottage", source: "furnished_finder", status: "site_message", listingUrl: "https://www.furnishedfinder.com/property/000003",
    hasPhone: false, lookupDone: true, draft: "Hi, is your home free from Dec 4?", siteMessageSent: false, ...o,
  });
  const batch = sendAllBatch("9900000001", [home({}), home({ homeKey: "h2", listingUrl: "https://www.zillow.com/homedetails/000002" })]);
  assert.equal(batch.batchId, "9900000001:h1,h2");
  const reply = readSendAllReply({ ok: true, batchId: batch.batchId, results: batch.items.map((i) => ({ homeId: i.homeId, filled: true, sent: i.homeId === "h2" })) }, batch.items.map((i) => i.homeId));
  assert.deepEqual(reply.ok && reply.sent, ["h2"]);
  // Each home key the batch carries is one the event route accepts.
  for (const i of batch.items) assert.equal(parseAgentEvent(siteMessageSentEvent(i.homeId)).ok, true);
});

test("the map and the extension agree on a batch: the extension's own check takes what the map builds, with the same limit", () => {
  // The extension's real rules (plain script, loaded as it is shipped). Nothing is opened: this is only its check.
  const ext = createRequire(import.meta.url)("../../nearsite-agent/extension/background.js") as {
    validateBatch: (msg: unknown) => { ok: boolean; error?: string; batchId?: string; items?: unknown[] };
    BATCH_MAX: number;
    BATCH_HOSTS: string[];
  };
  const home = (n: number, o: Partial<CockpitHome> = {}): CockpitHome => ({
    homeKey: `h${n}`, title: `Example home ${n}`, source: n % 2 ? "furnished_finder" : "zillow", status: "site_message",
    listingUrl: n % 2 ? `https://www.furnishedfinder.com/property/00000${n}` : `https://www.zillow.com/homedetails/00000${n}`,
    hasPhone: false, lookupDone: true, draft: `Hi, is home ${n} free from Dec 8?`, siteMessageSent: false, ...o,
  });
  assert.equal(SEND_ALL_MAX, ext.BATCH_MAX);
  // More homes than fit: the map trims to the limit, and the extension takes exactly that batch.
  const many = sendAllBatch("9900000001", Array.from({ length: SEND_ALL_MAX + 3 }, (_, i) => home(i + 1)));
  assert.equal(many.items.length, SEND_ALL_MAX);
  const taken = ext.validateBatch({ type: "send-batch", batchId: many.batchId, items: many.items, tapped: true });
  assert.deepEqual(taken, { ok: true, batchId: many.batchId, items: many.items });
  // The same batch without the tap is refused, so the tap is what the extension goes by.
  assert.equal(ext.validateBatch({ type: "send-batch", batchId: many.batchId, items: many.items }).ok, false);
  // What the panel really sends is the id of one tap. Two taps on the same homes are two ids, and the extension
  // takes both: a repeat of the first would only get the first answer back and open nothing.
  const tap1 = sendAllTapId(many.batchId, Date.UTC(2026, 11, 4, 15, 0, 0), 0.25);
  const tap2 = sendAllTapId(many.batchId, Date.UTC(2026, 11, 4, 15, 0, 9), 0.75);
  assert.notEqual(tap1, tap2);
  for (const batchId of [tap1, tap2]) {
    assert.deepEqual(ext.validateBatch({ type: "send-batch", batchId, items: many.items, tapped: true }), { ok: true, batchId, items: many.items });
  }
  // Even the longest id a batch can have (ten homes with the longest keys the event route takes) is taken.
  const long = sendAllBatch("9".repeat(20), Array.from({ length: SEND_ALL_MAX }, (_, i) => home(i + 1, { homeKey: String(i).repeat(80) })));
  for (const i of long.items) assert.equal(parseAgentEvent(siteMessageSentEvent(i.homeId)).ok, true);
  assert.equal(ext.validateBatch({ type: "send-batch", batchId: sendAllTapId(long.batchId, Date.UTC(2100, 0, 1), 0.999999), items: long.items, tapped: true }).ok, true);
  // Every site the map puts in a batch is one the extension allows.
  for (const i of many.items) assert.ok(ext.BATCH_HOSTS.includes(new URL(i.url).host), i.url);
  // What the map leaves out, the extension would refuse on its own: neither side leans on the other.
  const odd = [home(1, { listingUrl: "https://www.airbnb.com/rooms/000001" }), home(2, { listingUrl: "http://www.zillow.com/homedetails/000002" }), home(3, { draft: "" }), home(4, { draft: "   \n" })];
  assert.equal(sendAllBatch("9900000001", odd).items.length, 0);
  for (const h of odd) {
    assert.equal(ext.validateBatch({ type: "send-batch", batchId: "b", items: [{ homeId: h.homeKey, url: h.listingUrl, draft: h.draft ?? "" }], tapped: true }).ok, false, h.homeKey);
  }
});

test("the cockpit follows the open work item: a Nearsite claim from the drawer counts too (review fix)", () => {
  // MapApp's work item is the Claim Process claim or, with no claim, the Nearsite claim's Monday item.
  assert.equal(agentClaimFor(true, { id: "9900000001" }), "9900000001");
  assert.equal(agentClaimFor(true, null), null);
  assert.equal(agentClaimFor(false, { id: "9900000001" }), null);
});

test("the cockpit keeps reading: fast right after a decision, slower otherwise, never in a hidden tab (review fix)", () => {
  const now = 1_000_000;
  assert.equal(agentPollDelay(now, null, false), AGENT_POLL_SLOW_MS);
  assert.equal(agentPollDelay(now, now - 1_000, false), AGENT_POLL_FAST_MS);
  assert.equal(agentPollDelay(now, now - AGENT_FAST_WINDOW_MS - 1, false), AGENT_POLL_SLOW_MS);
  assert.equal(agentPollDelay(now, now - 1_000, true), null);
  assert.ok(AGENT_POLL_FAST_MS < AGENT_POLL_SLOW_MS);
});

test("eventAllowed: the cockpit alone takes only a sent site message; the agent's panel takes everything", () => {
  const sent = { type: "person_action" as const, payload: { action: "site_message_sent" } };
  const others = [
    { type: "human_pick" as const, payload: { decision: "accept" } },
    { type: "submit_pressed" as const, payload: {} },
    { type: "person_action" as const, payload: { action: "drop" } },
    { type: "person_action" as const, payload: { action: "resume", resume_to: "messaged" } },
  ];
  assert.equal(eventAllowed(sent, { agentGraph: false, cockpit: true }), true);
  for (const ev of others) assert.equal(eventAllowed(ev, { agentGraph: false, cockpit: true }), false);
  for (const ev of [sent, ...others]) {
    assert.equal(eventAllowed(ev, { agentGraph: true, cockpit: false }), true);
    assert.equal(eventAllowed(ev, { agentGraph: true, cockpit: true }), true);
    assert.equal(eventAllowed(ev, { agentGraph: false, cockpit: false }), false);
  }
});
