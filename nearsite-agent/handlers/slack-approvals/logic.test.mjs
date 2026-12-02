import { test } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { verifySlack, toApprovalRow, statusLine, approverSettings, joinNames, DEFAULT_REQUIRED } from "./logic.mjs";

// U00000000B2 stands for a Slack id still left in APPROVERS_JSON for someone who is no longer an approver.
const APPROVERS = { U00000000A1: "william", U00000000B2: "former" };
const REQUIRED = ["william"];
const press = (user, action, batch = "b1", block = `nearsite_approval:${batch}`) => ({
  type: "block_actions", user: { id: user }, actions: [{ action_id: action, value: batch, block_id: block }],
});
const sign = (secret, ts, body) => "v0=" + createHmac("sha256", secret).update(`v0:${ts}:${body}`).digest("hex");
const env = (vars) => (name) => vars[name];

test("valid Slack signature passes, tampered or stale fails", async () => {
  const body = "payload=%7B%7D", ts = "1790000000";
  const sig = sign("s3cret", ts, body);
  assert.equal((await verifySlack({ signingSecret: "s3cret", timestamp: ts, signature: sig, rawBody: body, nowSec: 1790000010 })).ok, true);
  assert.equal((await verifySlack({ signingSecret: "s3cret", timestamp: ts, signature: sig, rawBody: body + "x", nowSec: 1790000010 })).ok, false);
  assert.equal((await verifySlack({ signingSecret: "s3cret", timestamp: ts, signature: sig, rawBody: body, nowSec: 1790000400 })).ok, false);
  assert.equal((await verifySlack({ signingSecret: "", timestamp: ts, signature: sig, rawBody: body, nowSec: 1790000010 })).ok, false);
});

test("only the configured approvers can approve; anyone else is refused by name of who can", () => {
  assert.deepEqual(toApprovalRow(press("U00000000A1", "approve"), APPROVERS, REQUIRED).row,
    { batch_id: "b1", person: "william", action: "approve", slack_user: "U00000000A1" });
  // still listed in APPROVERS_JSON but not in the required list: refused like a stranger
  assert.match(toApprovalRow(press("U00000000B2", "approve"), APPROVERS, REQUIRED).refuse, /^only William can approve$/);
  assert.match(toApprovalRow(press("U00000000B2", "hold"), APPROVERS, REQUIRED).refuse, /^only William can approve$/);
  assert.match(toApprovalRow(press("UOTHER", "approve"), APPROVERS, REQUIRED).refuse, /^only William can approve$/);
  // the list is data: widen it and the refusal names everyone on it
  assert.equal(toApprovalRow(press("U00000000B2", "hold"), APPROVERS, ["william", "former"]).row.person, "former");
  assert.match(toApprovalRow(press("UOTHER", "approve"), APPROVERS, ["william", "former"]).refuse, /^only William and Former can approve$/);
  // no one configured: nobody can approve
  assert.equal(toApprovalRow(press("U00000000A1", "approve"), APPROVERS, []).refuse, "no approvers are set up");
});

test("settings: William only by default; bad JSON fails closed", () => {
  assert.deepEqual(DEFAULT_REQUIRED, ["william"]);
  assert.deepEqual(approverSettings(env({ APPROVERS_JSON: '{"U00000000A1":"william"}' })),
    { approvers: { U00000000A1: "william" }, required: ["william"] });
  assert.deepEqual(approverSettings(env({ REQUIRED_APPROVERS_JSON: '["william","former"]' })).required, ["william", "former"]);
  assert.deepEqual(approverSettings(env({ REQUIRED_APPROVERS_JSON: "not json", APPROVERS_JSON: "{oops" })), { approvers: {}, required: [] });
  assert.deepEqual(approverSettings(env({ REQUIRED_APPROVERS_JSON: '{"william":true}' })).required, []);
  assert.equal(joinNames(["a", "b", "c"]), "A, B and C");
});

test("bad presses are refused", () => {
  assert.ok(toApprovalRow(press("U00000000A1", "delete"), APPROVERS, REQUIRED).refuse);
  assert.ok(toApprovalRow(press("U00000000A1", "approve", "b1", "other_card:b1"), APPROVERS, REQUIRED).refuse);
  assert.ok(toApprovalRow(press("U00000000A1", "approve", "b1", "nearsite_approval:b2"), APPROVERS, REQUIRED).refuse);
  assert.ok(toApprovalRow({ type: "view_submission" }, APPROVERS, REQUIRED).refuse);
});

test("William's approval alone unlocks; the latest press counts; nobody else's press counts", () => {
  assert.equal(statusLine([], REQUIRED).allApproved, false);
  const one = statusLine([{ person: "william", action: "approve" }], REQUIRED);
  assert.equal(one.allApproved, true);
  assert.equal(one.text, "William: approved · ready to submit");
  assert.equal(statusLine([{ person: "william", action: "approve" }, { person: "william", action: "hold" }], REQUIRED).allApproved, false);
  assert.equal(statusLine([{ person: "former", action: "approve" }], REQUIRED).allApproved, false);
  assert.equal(statusLine([{ person: "william", action: "approve" }], ["william", "former"]).allApproved, false);
  assert.equal(statusLine([{ person: "william", action: "approve" }], []).allApproved, false);   // empty list never unlocks
});
