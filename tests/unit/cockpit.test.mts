import { test } from "node:test";
import assert from "node:assert/strict";
import { approvalState, commsLines, contactSteps, sendAllBatch, statusBadge, submitRoute, SEND_ALL_MAX, type CockpitHome } from "../../lib/cockpit.ts";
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

test("approvals: both William and Lou, for every claim", () => {
  assert.equal(approvalState({}).line, "Waiting for William and Lou");
  assert.equal(approvalState({ william: "approved" }).line, "Waiting for Lou");
  assert.equal(approvalState({ william: "approved", lou: "approved" }).both, true);
  assert.equal(approvalState({ william: "approved", lou: "hold" }).line, "Lou put this on hold");
  assert.equal(submitRoute("nearsite"), "Nearsite proposal");
  assert.equal(submitRoute("email"), "Email on the company's template");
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

test("API response: malformed rows are dropped, never guessed", async () => {
  const { toCockpitResponse } = await import("../../lib/cockpit.ts");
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
