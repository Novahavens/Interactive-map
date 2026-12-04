import { test } from "node:test";
import assert from "node:assert/strict";
import { APPROVERS, approvalState, commsBrand, commsLines, contactSteps, sendAllBatch, sendAllTapId, statusBadge, submitRoute, toCockpitResponse, SEND_ALL_MAX, type CockpitHome } from "../../lib/cockpit.ts";
import { parseFeatures } from "../../lib/feature-keys.ts";

const home = (o: Partial<CockpitHome> = {}): CockpitHome => ({
  homeKey: "h1", title: "Cedar Ridge townhome", source: "furnished_finder", status: "accepted", listingUrl: "https://www.furnishedfinder.com/property/1",
  hasPhone: false, lookupDone: false, draft: "Hi, is your home free from Dec 4?", siteMessageSent: false, ...o,
});
const phases = (h: CockpitHome) => contactSteps(h).map((s) => `${s.key}:${s.phase}`);

test("cockpit stays off under MAP_FEATURES=all; on only when named", () => {
  const needs = { secret: true, chat: true, phone: true };
  assert.equal(parseFeatures("all", needs).cockpit, false);
  assert.equal(parseFeatures("all", needs).submit, true);
  assert.equal(parseFeatures("cockpit", needs).cockpit, true);
  assert.equal(parseFeatures("cockpit", { ...needs, secret: false }).cockpit, false);
});

test("contact ladder: lookup first when the listing has no number", () => {
  assert.deepEqual(phases(home()), ["lookup:now", "text:later", "reply:later", "call:later"]);
  assert.deepEqual(phases(home({ hasPhone: true, lookupDone: true })), ["lookup:done", "text:now", "reply:later", "call:later"]);
  assert.deepEqual(phases(home({ hasPhone: true })), ["text:now", "reply:later", "call:later"]);
});

test("contact ladder: site message, then the reply with a number, then the call", () => {
  assert.deepEqual(phases(home({ status: "site_message", lookupDone: true })), ["site:now", "text:later", "reply:later", "call:later"]);
  assert.deepEqual(phases(home({ status: "messaged", lookupDone: true, siteMessageSent: true })), ["site:done", "reply:now", "call:later"]);
  assert.deepEqual(phases(home({ status: "ok_to_call", hasPhone: true })), ["text:done", "reply:done", "call:now"]);
  assert.deepEqual(phases(home({ status: "verified", hasPhone: true })), ["text:done", "reply:done", "call:done"]);
  assert.equal(statusBadge("ok_to_call").label, "Replied with number");
});

test("contact ladder: the text goes from William's line, and the Quo steps carry Quo's logo", () => {
  const steps = contactSteps(home({ hasPhone: true }));
  assert.deepEqual(steps.map((s) => [s.key, s.label, s.brand ?? null]), [
    ["text", "Text from William's line", "quo"],
    ["reply", "Landlord replies with a number", null],
    ["call", "Sona calls and confirms", "quo"],
  ]);
  // The lookup and the site message are not Quo's.
  assert.deepEqual(contactSteps(home({ status: "site_message", lookupDone: true })).filter((s) => s.brand).map((s) => s.key), ["text", "call"]);
});

test("Send all: only drafted Furnished Finder and Zillow listings over https, at most 10", () => {
  const many = Array.from({ length: 12 }, (_, i) => home({ homeKey: `h${i}`, status: "site_message" }));
  const b = sendAllBatch("nearsite:1", [
    ...many,
    home({ homeKey: "x", status: "site_message", listingUrl: "https://evil.example/1" }),
    home({ homeKey: "y", status: "site_message", draft: null }),
    home({ homeKey: "z", status: "site_message", siteMessageSent: true }),
    home({ homeKey: "w", status: "messaged" }),
  ]);
  assert.equal(b.items.length, SEND_ALL_MAX);
  assert.deepEqual(b.skipped.map((s) => s.homeKey), ["h10", "h11", "x", "y"]);
  assert.ok(b.batchId.startsWith("nearsite:1:h0,h1"));
});

test("Send all: a draft that is only spaces is no message, and never reaches a batch", () => {
  const site = (homeKey: string, draft: string | null) => home({ homeKey, status: "site_message", draft });
  const b = sendAllBatch("9900000001", [
    site("a", "   "),
    site("b", "\n\t \r\n"),
    site("c", "  "),                       // no-break and em spaces
    site("d", ""),
    site("e", null),
    site("f", " ".repeat(2000) + "Hi, is your home free?"), // only spaces would be left once it is cut to 2,000
    site("g", "  Hi, is your home free?  "),
  ]);
  assert.deepEqual(b.items, [{ homeId: "g", url: "https://www.furnishedfinder.com/property/1", draft: "  Hi, is your home free?  " }], "a real draft goes as it was written");
  assert.deepEqual(b.skipped, ["a", "b", "c", "d", "e", "f"].map((homeKey) => ({ homeKey, reason: "No drafted message yet" })));
  assert.equal(b.batchId, "9900000001:g");
  // A blank draft takes no place in the batch: ten real ones after it still all go.
  const ten = sendAllBatch("9900000001", [site("blank", " "), ...Array.from({ length: SEND_ALL_MAX }, (_, i) => site(`h${i}`, "Hi"))]);
  assert.equal(ten.items.length, SEND_ALL_MAX);
  assert.deepEqual(ten.skipped, [{ homeKey: "blank", reason: "No drafted message yet" }]);
});

test("Send all: every tap gets an id of its own, and the batch itself stays the same", () => {
  const homes = [home({ homeKey: "h1", status: "site_message" }), home({ homeKey: "h2", status: "site_message" })];
  const b = sendAllBatch("9900000001", homes);
  assert.deepEqual(sendAllBatch("9900000001", homes), b, "the same homes give the same batch: nothing in it depends on the moment");
  assert.equal(b.batchId, "9900000001:h1,h2");
  const at = Date.UTC(2026, 11, 4, 15, 0, 0);
  const one = sendAllTapId(b.batchId, at, 0.25);
  assert.equal(one, `9900000001:h1,h2@${at.toString(36)}.900000`);
  assert.equal(sendAllTapId(b.batchId, at, 0.25), one, "the same tap is the same id");
  assert.ok(one.startsWith(`${b.batchId}@`), "the claim and its homes stay readable in the id");
  // Another moment, or the same millisecond with another draw: another id.
  assert.notEqual(sendAllTapId(b.batchId, at + 1, 0.25), one);
  assert.notEqual(sendAllTapId(b.batchId, at, 0.5), one);
  const many = new Set(Array.from({ length: 500 }, (_, i) => sendAllTapId(b.batchId, at + (i % 5), (i * 7919 % 10007) / 10007)));
  assert.equal(many.size, 500);
  // A clock or a draw that makes no sense still gives a well-formed id with a per-tap part.
  for (const [t, r] of [[NaN, NaN], [-5, -0.5], [Infinity, 2.75], [0, 1]] as const) {
    assert.match(sendAllTapId(b.batchId, t, r), /^9900000001:h1,h2@[0-9a-z]+\.[0-9a-z]{6}$/);
  }
  // The longest id a batch can have fits what the extension takes (1,000 characters).
  const longest = sendAllBatch("9".repeat(20), Array.from({ length: SEND_ALL_MAX }, (_, i) => home({ homeKey: String(i).repeat(80), status: "site_message" })));
  assert.ok(sendAllTapId(longest.batchId, Date.UTC(2100, 0, 1), 0.999999).length < 1000);
});

test("approvals: William alone, for every claim", () => {
  assert.deepEqual(APPROVERS, [{ key: "william", name: "William" }]);
  const waiting = approvalState({});
  assert.deepEqual(waiting.rows, [{ key: "william", name: "William", value: "waiting" }]);
  assert.equal(waiting.allApproved, false);
  assert.equal(waiting.line, "Waiting for William");
  const yes = approvalState({ william: "approved" });
  assert.equal(yes.allApproved, true);
  assert.equal(yes.line, "William approved");
  assert.equal(approvalState({ william: "hold" }).line, "William put this on hold");
  assert.equal(approvalState({ william: "reject" }).line, "William put this on hold");
  assert.equal(approvalState({ william: "hold" }).allApproved, false);
  assert.equal(submitRoute("nearsite"), "Nearsite proposal");
  assert.equal(submitRoute("email"), "Email on the company's template");
});

test("approvals: nobody outside the list counts, and an answer that is not one of ours is still waiting", () => {
  // Lou no longer approves: his yes changes nothing, and his hold does not stop William's yes.
  assert.equal(approvalState({ lou: "approved" }).allApproved, false);
  assert.equal(approvalState({ lou: "approved" }).line, "Waiting for William");
  assert.equal(approvalState({ william: "approved", lou: "hold" }).allApproved, true);
  assert.deepEqual(approvalState({ william: "approved", lou: "hold" }).rows.map((r) => r.key), ["william"]);
  for (const odd of ["maybe", "Approved", "", null, true, 1, { value: "approved" }]) {
    assert.equal(approvalState({ william: odd }).allApproved, false, String(odd));
    assert.equal(approvalState({ william: odd }).line, "Waiting for William");
  }
});

test("approvals: the lines and the yes follow the list, however long it is", () => {
  const two = [{ key: "william", name: "William" }, { key: "dana", name: "Dana" }];
  const three = [...two, { key: "sam", name: "Sam" }];
  assert.equal(approvalState({}, two).line, "Waiting for William and Dana");
  assert.equal(approvalState({ william: "approved" }, two).line, "Waiting for Dana");
  assert.equal(approvalState({ william: "approved" }, two).allApproved, false);
  assert.equal(approvalState({ william: "approved", dana: "approved" }, two).allApproved, true);
  assert.equal(approvalState({ william: "approved", dana: "approved" }, two).line, "William and Dana approved");
  assert.equal(approvalState({ william: "approved", dana: "hold" }, two).line, "Dana put this on hold");
  assert.equal(approvalState({}, three).line, "Waiting for William, Dana and Sam");
  assert.equal(approvalState({ william: "hold", dana: "reject", sam: "approved" }, three).line, "William and Dana put this on hold");
  // No approver listed is never a yes.
  assert.equal(approvalState({ william: "approved" }, []).allApproved, false);
  assert.equal(approvalState({}, []).line, "No approver is set");
});

test("comms lines are oldest first, name the home, cut long bodies", () => {
  const lines = commsLines([
    { at: "2026-12-01T09:31:00Z", homeKey: "h1", channel: "quo_text", direction: "in", actor: "landlord", summary: "Landlord replied", body: "x".repeat(500) },
    { at: "2026-12-01T09:07:00Z", homeKey: "h1", channel: "quo_text", direction: "out", actor: "agent", summary: "First message sent", body: null },
  ], { h1: "Cedar Ridge" });
  assert.deepEqual(lines.map((l) => l.who), ["Agent", "Cedar Ridge landlord"]);
  assert.equal(lines[1].incoming, true);
  assert.equal(lines[1].text?.length, 400);
});

test("comms lines: Quo's logo on its texts and Sona's calls, the listing site's on a site message", () => {
  const sources = { h1: "internal", h2: "furnished_finder", h3: "zillow", h4: "other" };
  const row = (channel: string, homeKey: string | null) => ({ channel, homeKey }) as Parameters<typeof commsBrand>[0];
  assert.equal(commsBrand(row("quo_text", "h1"), sources), "quo");
  assert.equal(commsBrand(row("sona_call", null), sources), "quo");
  assert.equal(commsBrand(row("site_message", "h2"), sources), "furnished_finder");
  assert.equal(commsBrand(row("site_message", "h3"), sources), "zillow");
  // No logo when the home is ours, from another site, unknown, or not named on the row.
  for (const key of ["h1", "h4", "h9", null]) assert.equal(commsBrand(row("site_message", key), sources), null, String(key));
  // A home key that happens to be a built-in name reads as an unknown home, not as an error.
  for (const key of ["constructor", "toString", "__proto__"]) assert.equal(commsBrand(row("site_message", key), sources), null, key);
  assert.equal(commsBrand(row("site_message", "h2")), null);
  for (const channel of ["lookup", "note", "approval", "submit", "system"]) assert.equal(commsBrand(row(channel, "h2"), sources), null, channel);
  const lines = commsLines([
    { at: "2026-12-01T09:07:00Z", homeKey: "h2", channel: "quo_text", direction: "out", actor: "agent", summary: "First message sent", body: null },
    { at: "2026-12-01T09:48:00Z", homeKey: "h3", channel: "site_message", direction: "out", actor: "Alex", summary: "Site message sent with Send all", body: null },
    { at: "2026-12-01T09:50:00Z", homeKey: null, channel: "approval", direction: "none", actor: "William", summary: "Approved", body: null },
  ], {}, sources);
  assert.deepEqual(lines.map((l) => l.brand), ["quo", "zillow", null]);
});

test("API response: malformed rows are dropped, never guessed", () => {
  assert.deepEqual(toCockpitResponse({ ok: true, found: false }).found, false);
  assert.equal(toCockpitResponse(null).enabled, true);
  const r = toCockpitResponse({
    ok: true, found: true, source: "email", searcher: "Alex", stage: "ready", approvals: { william: "approved", lou: "maybe", fuzz: "approved" },
    homes: [{ home_key: "h1", status: "verified", source: "zillow", has_phone: true }, { home_key: "h2", status: "bogus" }, { status: "ready" }],
    comms: [{ at: "2026-12-01T09:00:00Z", channel: "quo_text", direction: "in", actor: "landlord", summary: "Landlord replied" }, { at: "x", channel: "fax", summary: "y" }],
  });
  assert.deepEqual(r.approvals, { william: "approved" });
  assert.deepEqual(r.homes.map((h) => [h.homeKey, h.source, h.hasPhone]), [["h1", "zillow", true]]);
  assert.equal(r.comms.length, 1);
});

test("API response: approvals are read for the listed approvers only", () => {
  const read = (approvals: unknown) => toCockpitResponse({ ok: true, found: true, approvals, homes: [], comms: [] }).approvals;
  assert.deepEqual(read({ william: "hold" }), { william: "hold" });
  // A row for someone who is not an approver (Lou's old one, or any other key) is ignored, valid or not.
  assert.deepEqual(read({ lou: "approved", fuzz: "approved", constructor: "approved" }), {});
  assert.deepEqual(read({ lou: "hold", william: "approved" }), { william: "approved" });
  // An answer that is not one of the four is dropped, so the panel shows William as waiting.
  for (const odd of ["maybe", "APPROVED", "", null, 1, ["approved"]]) assert.deepEqual(read({ william: odd }), {}, String(odd));
  for (const odd of [null, "approved", ["approved"], 3]) assert.deepEqual(read(odd), {}, String(odd));
  assert.equal(approvalState(read({ lou: "approved" })).line, "Waiting for William");
  assert.equal(approvalState(read({ william: "approved", lou: "reject" })).allApproved, true);
});
