import { test } from "node:test";
import assert from "node:assert/strict";
import {
  COPY, MAX_READ, MAX_SET, NAME_MAX, SEARCH_SWITCH_OFF, SWITCH_LABEL, bulkCopy, chunk, parseIds, parseSet, readSwitchAnswer, saveError,
  switchCopy, switchList, switchState, whenLabel,
} from "../../lib/search-switch.ts";

const TZ = "America/Chicago";
const row = (o: Record<string, unknown> = {}) => ({ claim_key: "9900000001", on: true, by: "Dana Whitfield", at: "2026-12-02T14:04:00+00:00", ...o });
const claimsOf = (data: unknown) => {
  const a = readSwitchAnswer(data);
  assert.equal(a.kind, "ok");
  return a.kind === "ok" ? a.claims : new Map();
};

test("the label and the limits the routes and the database share", () => {
  assert.equal(SWITCH_LABEL, "Search furnished homes");
  assert.deepEqual([MAX_READ, MAX_SET, NAME_MAX], [200, 50, 80]);
  assert.deepEqual(SEARCH_SWITCH_OFF, { enabled: false, on: false, by: null, at: null });
});

test("readSwitchAnswer: a good answer, by Monday claim item id", () => {
  const a = readSwitchAnswer({ ok: true, claims: [row(), row({ claim_key: "9900000002", on: false, by: null, at: null })], changed: 1, logged: 0 });
  assert.equal(a.kind, "ok");
  if (a.kind !== "ok") return;
  assert.equal(a.changed, 1);
  assert.deepEqual(a.claims.get("9900000001"), { on: true, by: "Dana Whitfield", at: "2026-12-02T14:04:00+00:00" });
  assert.deepEqual(a.claims.get("9900000002"), { on: false, by: null, at: null });
  assert.equal(readSwitchAnswer({ ok: true, claims: [] }).kind, "ok");
});

test("readSwitchAnswer: a refused secret, a refused request, and anything else", () => {
  assert.deepEqual(readSwitchAnswer({ ok: false, error: "forbidden" }), { kind: "forbidden" });
  for (const error of ["too_many", "bad_claim_key", "name_required", "name_too_long", "bad_request"]) {
    assert.deepEqual(readSwitchAnswer({ ok: false, error }), { kind: "refused", error });
  }
  for (const junk of [null, undefined, "ok", 1, [], {}, { ok: "true", claims: [] }, { ok: 1, claims: [] }, { ok: false }, { ok: false, error: "surprise" },
    { ok: true }, { ok: true, claims: {} }, { ok: true, claims: "none" }]) {
    assert.deepEqual(readSwitchAnswer(junk), { kind: "malformed" }, JSON.stringify(junk));
  }
});

test("readSwitchAnswer: on only when the row says so with a boolean; a bad row is dropped, never guessed on", () => {
  for (const on of ["true", 1, "on", "t", null, undefined, {}]) {
    assert.equal(claimsOf({ ok: true, claims: [row({ on })] }).size, 0, `on=${JSON.stringify(on)}`);
  }
  for (const claim_key of [9900000001, "monday:9900000001", "", "12 34", "1".repeat(21), null]) {
    assert.equal(claimsOf({ ok: true, claims: [row({ claim_key })] }).size, 0, `claim_key=${JSON.stringify(claim_key)}`);
  }
  assert.equal(claimsOf({ ok: true, claims: [null, "x", 3, [row()]] }).size, 0);
  // A dropped claim reads as off.
  assert.deepEqual(switchState(claimsOf({ ok: true, claims: [row({ on: "true" })] }), "9900000001"), { enabled: true, on: false, by: null, at: null });
});

test("readSwitchAnswer: who and when are kept only when they are a name and a real time", () => {
  const read = (o: Record<string, unknown>) => claimsOf({ ok: true, claims: [row(o)] }).get("9900000001");
  assert.deepEqual(read({ by: "  Dana  ", at: "2026-12-02T14:04:00Z" }), { on: true, by: "Dana", at: "2026-12-02T14:04:00Z" });
  assert.deepEqual(read({ by: "   ", at: "soon" }), { on: true, by: null, at: null });
  assert.deepEqual(read({ by: 7, at: 1764684240 }), { on: true, by: null, at: null });
  assert.equal(read({ by: "x".repeat(200) })?.by?.length, 80);
  for (const changed of [-1, 1.5, "2", null]) {
    const a = readSwitchAnswer({ ok: true, claims: [], changed });
    assert.equal(a.kind === "ok" ? a.changed : -1, 0, JSON.stringify(changed));
  }
});

test("switchState and switchList: a claim the answer does not name is off", () => {
  const claims = claimsOf({ ok: true, claims: [row()] });
  assert.deepEqual(switchState(claims, "9900000001"), { enabled: true, on: true, by: "Dana Whitfield", at: "2026-12-02T14:04:00+00:00" });
  assert.deepEqual(switchState(claims, "9900000009"), { enabled: true, on: false, by: null, at: null });
  assert.deepEqual(switchList(claims, ["9900000009", "9900000001"]), {
    enabled: true,
    claims: { "9900000009": { on: false, by: null, at: null }, "9900000001": { on: true, by: "Dana Whitfield", at: "2026-12-02T14:04:00+00:00" } },
  });
});

test("parseIds: digits only, repeats dropped, too many refused (not cut)", () => {
  assert.deepEqual(parseIds("9900000001, 9900000002,,9900000001", 200), { ok: true, value: ["9900000001", "9900000002"] });
  assert.deepEqual(parseIds(["1", "2", "1"], 50), { ok: true, value: ["1", "2"] });
  assert.deepEqual(parseIds("", 200), { ok: true, value: [] });
  for (const bad of ["12a", "monday:1", "1;drop", "1 2", "-1", "1".repeat(21)]) assert.equal(parseIds(bad, 200).ok, false, bad);
  for (const bad of [null, undefined, 5, { ids: [] }, [1, 2], ["1", null], [["1"]]]) assert.equal(parseIds(bad, 50).ok, false, JSON.stringify(bad));
  const many = (n: number) => Array.from({ length: n }, (_, i) => String(1000 + i));
  assert.equal(parseIds(many(50), MAX_SET).ok, true);
  assert.deepEqual(parseIds(many(51), MAX_SET), { ok: false, status: 413, code: "too_many", error: "At most 50 claims at a time" });
  assert.equal(parseIds(many(200).join(","), MAX_READ).ok, true);
  assert.equal(parseIds(many(201).join(","), MAX_READ).ok, false);
  // 60 copies of one id are one claim.
  assert.deepEqual(parseIds(Array.from({ length: 60 }, () => "7"), MAX_SET), { ok: true, value: ["7"] });
});

test("parseSet: on must be a real boolean, and turning on needs a name", () => {
  assert.deepEqual(parseSet({ on: true, by: "  Dana   Whitfield " }), { ok: true, value: { on: true, by: "Dana Whitfield" } });
  assert.deepEqual(parseSet({ on: false }), { ok: true, value: { on: false, by: "" } });
  assert.deepEqual(parseSet({ on: false, by: null }), { ok: true, value: { on: false, by: "" } });
  for (const on of ["true", 1, "on", null, undefined, []]) assert.equal(parseSet({ on, by: "Dana" }).ok, false, JSON.stringify(on));
  for (const body of [null, "x", 3, [], [{ on: true, by: "Dana" }]]) assert.equal(parseSet(body).ok, false, JSON.stringify(body));
  for (const by of ["", "   ", null, undefined, "​​"]) {
    const r = parseSet({ on: true, by });
    assert.equal(r.ok === false && r.code, "name_required", JSON.stringify(by));
  }
  assert.equal(parseSet({ on: true, by: "x".repeat(80) }).ok, true);
  assert.equal(parseSet({ on: true, by: "x".repeat(81) }).ok, false);
  assert.equal(parseSet({ on: true, by: { name: "Dana" } }).ok, false);
  // Control characters never reach the database or the log line.
  assert.deepEqual(parseSet({ on: true, by: "Dana\u0000\nWhitfield‮" }), { ok: true, value: { on: true, by: "Dana Whitfield" } });
});

test("the words on screen for each state", () => {
  assert.deepEqual(switchCopy({ on: false, by: null, at: null }, TZ), {
    status: null,
    line: "Nothing is searched and no landlord is contacted until this is on.",
  });
  assert.deepEqual(switchCopy({ on: true, by: "Dana", at: "2026-12-02T14:04:00Z" }, TZ), {
    status: "On · turned on by Dana, Dec 2, 8:04 AM",
    line: "The agent stops before submitting. William approves first.",
  });
  assert.equal(switchCopy({ on: false, by: "Theo", at: "2026-12-02T20:14:00Z" }, TZ).line,
    "Turned off by Theo, Dec 2, 2:14 PM. Nothing is searched and no landlord is contacted until this is on.");
  // Whatever is missing is left out, never invented.
  assert.equal(switchCopy({ on: true, by: null, at: null }, TZ).status, "On");
  assert.equal(switchCopy({ on: true, by: "Dana", at: "not a time" }, TZ).status, "On · turned on by Dana");
  assert.equal(switchCopy({ on: true, by: null, at: "2026-12-02T14:04:00Z" }, TZ).status, "On · turned on Dec 2, 8:04 AM");
  assert.equal(switchCopy({ on: false, by: null, at: "2026-12-02T20:14:00Z" }, TZ).line,
    "Turned off Dec 2, 2:14 PM. Nothing is searched and no landlord is contacted until this is on.");
  assert.equal(switchCopy({ on: false, by: "Theo", at: null }, TZ).line, "Turned off by Theo. Nothing is searched and no landlord is contacted until this is on.");
  assert.equal(COPY.confirm, "Start the search and landlord texts for this claim?");
  assert.deepEqual([COPY.start, COPY.cancel, COPY.badge], ["Start", "Cancel", "Search off"]);
});

test("whenLabel is the device's time, empty for no time", () => {
  assert.equal(whenLabel("2026-12-02T14:04:00Z", TZ), "Dec 2, 8:04 AM");
  assert.equal(whenLabel("2026-12-02T14:04:00Z", "America/New_York"), "Dec 2, 9:04 AM");
  assert.equal(whenLabel(null, TZ), "");
  assert.equal(whenLabel("nope", TZ), "");
});

test("the line after a failed save", () => {
  assert.equal(saveError(502), "Could not save. Nothing changed. Try again.");
  assert.equal(saveError(0), "Could not save. Nothing changed. Try again.");
  assert.equal(saveError(429, "rate_limited"), "Too many changes in a few minutes. Try again shortly.");
  assert.equal(saveError(400, "name_required"), "Add your name to turn this on.");
});

test("the bulk control's words, and its batches of 50", () => {
  assert.equal(bulkCopy(3).button, "Turn on search for 3 claims");
  assert.equal(bulkCopy(1).button, "Turn on search for 1 claim");
  assert.equal(bulkCopy(3).confirm, "Start the search and landlord texts for 3 claims?");
  assert.equal(bulkCopy(1).confirm, COPY.confirm);
  assert.equal(bulkCopy(3).done, "Search is on for 3 claims.");
  assert.equal(bulkCopy(120).partial(50), "Search is on for 50 of 120 claims. Try again for the rest.");
  assert.deepEqual(chunk([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]]);
  assert.deepEqual(chunk([], 50), []);
  assert.deepEqual(chunk(Array.from({ length: 120 }, (_, i) => i), 50).map((c) => c.length), [50, 50, 20]);
});
