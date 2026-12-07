import { test } from "node:test";
import assert from "node:assert/strict";
import {
  APPROVERS, approvalState, byRank, commsBrand, commsLines, contactSteps, fitLine, fitRows, fitScore, ratePerDayText, sendAllBatch, sendAllTapId, statusBadge,
  submitRoute, toCockpitFit, toCockpitResponse, SEND_ALL_MAX, type CockpitFit, type CockpitHome,
} from "../../lib/cockpit.ts";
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

// ---------------------------------------------------------------- a home's fit: what the agent holds about it
const FIT_RAW = { rank: 2, score: 91.5, bedrooms: 3, bathrooms: 2.5, distance_mi: 4.8, rate_per_day: 168.25, owner_monthly: 3100, pets: "ok", availability: "From 4 Dec 2026" };
const FIT: CockpitFit = { rank: 2, score: 91.5, bedrooms: 3, bathrooms: 2.5, distanceMi: 4.8, ratePerDay: 168.25, ownerMonthly: 3100, pets: "ok", availability: "From 4 Dec 2026" };

test("fit: what the agent wrote is read as it is, value for value", () => {
  assert.deepEqual(toCockpitFit(FIT_RAW), FIT);
  assert.deepEqual(toCockpitFit({ score: 0, bedrooms: 0, bathrooms: 1, distance_mi: 0 }), { score: 0, bedrooms: 0, bathrooms: 1, distanceMi: 0 });
  assert.deepEqual(toCockpitFit({ pets: "no" }), { pets: "no" });
  const r = toCockpitResponse({ ok: true, found: true, homes: [{ home_key: "h1", status: "accepted", fit: FIT_RAW }, { home_key: "h2", status: "accepted" }], comms: [] });
  assert.deepEqual(r.homes.map((h) => [h.homeKey, h.fit]), [["h1", FIT], ["h2", undefined]]);
  assert.ok(!("fit" in r.homes[1]), "a home with nothing known has no fit at all");
});

test("fit: a bad field is left out on its own, never guessed; the rest are kept", () => {
  const { bedrooms: _beds, ownerMonthly: _rent, ...withoutTwo } = FIT;
  for (const odd of [null, undefined, "", "3", "three", NaN, Infinity, -Infinity, -1, true, false, [], {}, [3]]) {
    const all = toCockpitFit({ rank: odd, score: typeof odd === "number" ? String(odd) : odd, bedrooms: odd, bathrooms: odd, distance_mi: odd, rate_per_day: odd,
                               owner_monthly: odd, pets: typeof odd === "string" ? "  " : odd, availability: typeof odd === "string" ? "" : odd });
    assert.equal(all, undefined, String(odd));
    assert.deepEqual(toCockpitFit({ ...FIT_RAW, bedrooms: odd, owner_monthly: odd }), withoutTwo, String(odd));
  }
  // A rank is a whole number from 1 up. A rate or a rent of nothing is not a rate.
  for (const odd of [0, -2, 1.5, 10_000, "1"]) assert.equal(toCockpitFit({ rank: odd }), undefined, String(odd));
  assert.deepEqual(toCockpitFit({ rank: 1 }), { rank: 1 });
  assert.equal(toCockpitFit({ rate_per_day: 0, owner_monthly: 0 }), undefined);
  assert.equal(toCockpitFit({ bedrooms: 51, bathrooms: 99, distance_mi: 10_001, rate_per_day: 1e7, owner_monthly: 1e8 }), undefined);
  // The score is held to 0 to 100.
  assert.deepEqual([140, 100.4, -3, 71.5].map((score) => toCockpitFit({ score })?.score), [100, 100, 0, 71.5]);
  // Text is one tidy line, cut short; "unknown" is not an answer.
  assert.deepEqual(toCockpitFit({ pets: "  Cats only,\n by request ", availability: " Available\tnow " }), { pets: "Cats only, by request", availability: "Available now" });
  assert.equal(toCockpitFit({ pets: "p".repeat(200) })?.pets?.length, 60);
  assert.equal(toCockpitFit({ availability: "a".repeat(500) })?.availability?.length, 120);
  for (const word of ["unknown", "Unknown", " UNKNOWN "]) assert.equal(toCockpitFit({ pets: word }), undefined, word);
  // Not an object: no fit. A key this does not know is dropped, whatever it holds.
  for (const odd of [null, undefined, "fit", 7, true, [FIT_RAW]]) assert.equal(toCockpitFit(odd), undefined, String(odd));
  assert.deepEqual(toCockpitFit({ ...FIT_RAW, landlord_name: "Pat Example", landlord_phone: "+15550100000", markup_monthly: 999, notes: "made up", ratePerDay: 1, distanceMi: 1 }), FIT);
});

test("fit: homes come in the agent's order when it ranked them, else as they were given", () => {
  const h = (homeKey: string, rank?: unknown) => ({ home_key: homeKey, status: "accepted", ...(rank === undefined ? {} : { fit: { rank } }) });
  const order = (homes: unknown[]) => toCockpitResponse({ ok: true, found: true, homes, comms: [] }).homes.map((x) => x.homeKey);
  assert.deepEqual(order([h("b"), h("a"), h("c")]), ["b", "a", "c"], "no ranks: as given");
  assert.deepEqual(order([h("a", 3), h("b", 1), h("c", 2)]), ["b", "c", "a"]);
  // A home with no rank (or a rank that is not one) comes after the ranked ones, in the order given.
  assert.deepEqual(order([h("x"), h("a", 2), h("y", "1"), h("b", 1), h("z", 0)]), ["b", "a", "x", "y", "z"]);
  assert.deepEqual(order([h("a", 1), h("b", 1), h("c", 1)]), ["a", "b", "c"], "the same rank twice keeps the order given");
  const given = [{ id: 1, fit: { rank: 2 } }, { id: 2 }, { id: 3, fit: { rank: 1 } }];
  assert.deepEqual(byRank(given).map((x) => x.id), [3, 1, 2]);
  assert.deepEqual(given.map((x) => x.id), [1, 2, 3], "the list handed in is not changed");
  assert.deepEqual(byRank([]), []);
});

test("fit: the line under a home's name is built only from what is known", () => {
  assert.equal(fitLine(FIT), "3 bd · 2.5 ba · 4.8 mi · $168/day");
  assert.equal(fitLine({ bedrooms: 3, bathrooms: 2, distanceMi: 4.8, ratePerDay: 168 }), "3 bd · 2 ba · 4.8 mi · $168/day");
  assert.equal(fitLine({ bedrooms: 3, distanceMi: 11.34 }), "3 bd · 11.3 mi");
  assert.equal(fitLine({ ratePerDay: 1234.5 }), "$1,235/day");
  assert.equal(fitLine({ bedrooms: 0, bathrooms: 1, distanceMi: 0 }), "Studio · 1 ba · 0 mi");
  // Rank, score, pets, availability and the owner's rent are not on this line.
  for (const none of [undefined, {}, { rank: 1, score: 90, pets: "ok", availability: "Available now", ownerMonthly: 3000 }]) assert.equal(fitLine(none), null);
  assert.deepEqual([fitScore(FIT), fitScore({ score: 0 }), fitScore({ score: 99.5 }), fitScore({}), fitScore(undefined)], [92, 0, 100, null, null]);
  assert.deepEqual([ratePerDayText(168), ratePerDayText(168.25), ratePerDayText(1234.5)], ["$168 a day", "$168.25 a day", "$1,234.50 a day"]);
});

test("fit: the detail list has a row for each thing known, and no row for the rest", () => {
  assert.deepEqual(fitRows(FIT), [
    { label: "Size", value: "3 bd · 2.5 ba" },
    { label: "Distance", value: "4.8 mi" },
    { label: "Pets", value: "OK" },
    { label: "Available", value: "From 4 Dec 2026" },
    { label: "Owner rent", value: "$3,100 a month" },
    { label: "Rate to the family", value: "$168.25 a day" },
    { label: "Match", value: "92 out of 100 · Strong" },
  ]);
  assert.deepEqual(fitRows({ bathrooms: 2, pets: "no", score: 60 }), [{ label: "Size", value: "2 ba" }, { label: "Pets", value: "No pets" }, { label: "Match", value: "60 out of 100 · Fair" }]);
  assert.deepEqual(fitRows({ pets: "Small dogs only", score: 12 }), [{ label: "Pets", value: "Small dogs only" }, { label: "Match", value: "12 out of 100 · Weak" }]);
  assert.deepEqual(fitRows({ rank: 4 }), [], "a rank alone is nothing to list");
  assert.deepEqual(fitRows(undefined), []);
  assert.deepEqual(fitRows({}), []);
});
