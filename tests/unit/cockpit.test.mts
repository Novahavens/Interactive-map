import { test } from "node:test";
import assert from "node:assert/strict";
import { APPROVERS, approvalState, commsLines, contactSteps, sendAllBatch, statusBadge, submitRoute, toCockpitResponse, SEND_ALL_MAX, type CockpitHome } from "../../lib/cockpit.ts";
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
