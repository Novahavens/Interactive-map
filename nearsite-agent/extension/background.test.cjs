// The background worker on a fake browser (fake-chrome.cjs): Send all's checks, the fill, the wait, the repeat, the
// Send all setting, and the old open-listing path. The last tests run the real page script too, in jsdom pages.
//   JSDOM_DIR=<folder with node_modules/jsdom> node --test nearsite-agent/extension/background.test.cjs
const nodeTest = require("node:test");
/** A test that gets stuck fails instead of holding the run up. */
const test = (name, fn) => nodeTest.test(name, { timeout: 20000 }, fn);
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { JSDOM } = require(require.resolve("jsdom", { paths: [process.env.JSDOM_DIR] }));
const { fakeChrome, manualClock, settle, MAP } = require("./fake-chrome.cjs");
const bg = require("./background.js");
const options = require("./options.js");

const FF = "https://www.furnishedfinder.com/property/000001";
const ZL = "https://www.zillow.com/homedetails/000002";
const DRAFT = "Hi, is your home free from Dec 4 for about 60 days?";
const item = (homeId, url = FF, draft = DRAFT) => ({ homeId, url, draft });
const batch = (items, extra = {}) => ({ type: "send-batch", batchId: `9900000001:${items.map((i) => i?.homeId).join(",")}`, items, tapped: true, ...extra });
const ON = { [bg.SEND_SETTING]: true };

/** The real worker on a fresh fake browser. */
function boot(opts, clock = manualClock()) {
  const fake = fakeChrome(opts);
  bg.start(fake.chrome, clock);
  return fake;
}
/** Nothing was opened: no tab, no window. */
const openedNothing = (fake) => fake.calls.tabsCreate.length === 0 && fake.calls.windowsCreate.length === 0;
/** The Send all setting was never written by the worker. */
const settingUntouched = (fake) => fake.calls.localSet.every((w) => !(bg.SEND_SETTING in w));

// ---------------------------------------------------------------------------------------------- C1: refusals

const REFUSALS = [
  ["no tap", batch([item("h1")], { tapped: undefined })],
  ["tapped is false", batch([item("h1")], { tapped: false })],
  ["tapped is the word true, not true", batch([item("h1")], { tapped: "true" })],
  ["tapped is 1", batch([item("h1")], { tapped: 1 })],
  ["no items", batch([])],
  ["items missing", { type: "send-batch", batchId: "b", tapped: true }],
  ["items not a list", { type: "send-batch", batchId: "b", tapped: true, items: { 0: item("h1") } }],
  ["more than 10 items", batch(Array.from({ length: 11 }, (_, i) => item(`h${i}`)))],
  ["http listing", batch([item("h1", "http://www.furnishedfinder.com/property/1")])],
  ["another site", batch([item("h1", "https://evil.example/property/1")])],
  ["a site the extension reads but Send all does not cover", batch([item("h1", "https://www.airbnb.com/rooms/1")])],
  ["a look-alike host", batch([item("h1", "https://www.zillow.com.evil.example/1")])],
  ["the real host as a user name", batch([item("h1", "https://www.zillow.com@evil.example/1")])],
  ["a user name on the real host", batch([item("h1", "https://someone@www.zillow.com/1")])],
  ["another port", batch([item("h1", "https://www.zillow.com:8443/1")])],
  ["not a web address", batch([item("h1", "javascript:alert(1)")])],
  ["address missing", batch([{ homeId: "h1", draft: DRAFT }])],
  ["empty draft", batch([item("h1", FF, "")])],
  ["draft of spaces", batch([item("h1", FF, "  \n ")])],
  ["draft not text", batch([item("h1", FF, 42)])],
  ["draft longer than 2,000 characters", batch([item("h1", FF, "x".repeat(2001))])],
  ["no batch id", { type: "send-batch", items: [item("h1")], tapped: true }],
  ["empty batch id", { type: "send-batch", batchId: "", items: [item("h1")], tapped: true }],
  ["a home twice", batch([item("h1"), item("h1", ZL)])],
  ["home missing", batch([{ url: FF, draft: DRAFT }])],
  ["an item that is not an object", batch([item("h1"), null])],
  ["one bad item among good ones", batch([item("h1"), item("h2", ZL), item("h3", "https://evil.example/3")])],
];

for (const [name, msg] of REFUSALS) {
  test(`send-batch refuses and opens nothing: ${name}`, async () => {
    const fake = boot({ local: ON }); // even with the setting on
    const reply = await fake.fromMap(msg);
    assert.equal(reply.ok, false);
    assert.equal(typeof reply.error, "string");
    assert.ok(reply.error.length > 10, "a plain reason");
    assert.equal(reply.batchId, typeof msg.batchId === "string" ? msg.batchId : "");
    assert.deepEqual(reply.results, []);
    assert.deepEqual(Object.keys(reply).sort(), ["batchId", "error", "ok", "results"]);
    assert.ok(openedNothing(fake), "nothing opens on a refusal");
    assert.deepEqual(Object.keys(fake.store.local), [bg.SEND_SETTING], "a refused batch leaves no note behind");
  });
}

test("send-batch: each refusal gives its own plain reason", () => {
  const reason = (msg) => bg.validateBatch(msg).error;
  assert.match(reason(batch([item("h1")], { tapped: false })), /tap/);
  assert.match(reason(batch([])), /no messages/);
  assert.match(reason(batch(Array.from({ length: 11 }, (_, i) => item(`h${i}`)))), /at most 10/);
  assert.match(reason(batch([item("h1", "http://www.zillow.com/1")])), /https listings on Furnished Finder or Zillow/);
  assert.match(reason(batch([item("h1", FF, "")])), /empty/);
  assert.match(reason(batch([item("h1", FF, "x".repeat(2001))])), /longer than 2,000/);
});

test("send-batch: the limits themselves pass (10 items, 2,000 characters, both sites)", () => {
  const ten = Array.from({ length: 10 }, (_, i) => item(`h${i}`, i % 2 ? ZL : FF, "x".repeat(2000)));
  const v = bg.validateBatch(batch(ten));
  assert.equal(v.ok, true);
  assert.equal(v.items.length, 10);
  assert.deepEqual(v.items[1], { homeId: "h1", url: ZL, draft: "x".repeat(2000) });
});

test("send-batch: only the production map may ask (C7)", async () => {
  for (const sender of [
    { origin: "https://evil.example", url: "https://evil.example/", tab: { id: 1 } },
    { origin: "https://nova-havens-map.vercel.app.evil.example", tab: { id: 1 } },
    { origin: "http://nova-havens-map.vercel.app", tab: { id: 1 } },
    { url: "https://preview-nova-havens-map.vercel.app/", tab: { id: 1 } },
    { id: "another-extension" },
    {},
  ]) {
    const fake = boot({ local: ON });
    const reply = await fake.fromMap(batch([item("h1")]), sender);
    assert.equal(reply.ok, false, JSON.stringify(sender));
    assert.match(reply.error, /Only the Nova Havens map/);
    assert.ok(openedNothing(fake));
  }
  // The map itself, known by its address when the browser gives no origin.
  const fake = boot();
  const going = fake.fromMap(batch([item("h1")]), { url: MAP + "/?claimId=9900000001", tab: { id: 1 } });
  await settle();
  assert.equal(fake.calls.tabsCreate.length, 1);
  fake.closeTab(fake.openTabs()[0]);
  assert.equal((await going).ok, true);
});

// ---------------------------------------------------------------------------------------------- C2: fill, wait, reply

test("send-batch: opens each listing in a background tab, hands its page the draft, and reports what the page says", async () => {
  const fake = boot();
  const going = fake.fromMap(batch([item("h1", FF, "First draft"), item("h2", ZL, "Second draft")]));
  await settle();
  assert.deepEqual(fake.calls.tabsCreate, [{ url: FF, active: false, windowId: 7 }, { url: ZL, active: false, windowId: 7 }]);
  assert.equal(fake.calls.windowsCreate.length, 0);
  const [t1, t2] = fake.openTabs();
  assert.deepEqual(await fake.fromTab(t1, { type: "ready" }), { homeId: "h1", draft: "First draft", batch: true, send: false, pressed: false, held: false });
  assert.deepEqual(await fake.fromTab(t2, { type: "ready" }), { homeId: "h2", draft: "Second draft", batch: true, send: false, pressed: false, held: false });
  // The second page answers first: the reply still follows the batch's order.
  await fake.fromTab(t2, { type: "batch-result", filled: true, sent: false });
  await fake.fromTab(t1, { type: "batch-result", filled: false, sent: false, error: "The message box was not found." });
  assert.deepEqual(await going, {
    ok: true,
    batchId: "9900000001:h1,h2",
    results: [{ homeId: "h1", filled: false, sent: false, error: "The message box was not found." }, { homeId: "h2", filled: true, sent: false }],
  });
  assert.deepEqual(fake.calls.tabsRemove, [], "nothing was sent, so every tab stays open for the person");
  assert.ok(settingUntouched(fake));
});

test("send-batch: at most three listings are open and waiting at once", async () => {
  const fake = boot();
  const going = fake.fromMap(batch(Array.from({ length: 7 }, (_, i) => item(`h${i}`))));
  await settle();
  assert.equal(fake.calls.tabsCreate.length, bg.OPEN_AT_ONCE);
  for (let done = 0; done < 7; done++) {
    await fake.fromTab(fake.openTabs()[done], { type: "batch-result", filled: true, sent: false });
    await settle();
    assert.equal(fake.calls.tabsCreate.length, Math.min(7, bg.OPEN_AT_ONCE + done + 1));
  }
  assert.deepEqual((await going).results.map((r) => r.homeId), ["h0", "h1", "h2", "h3", "h4", "h5", "h6"]);
});

test("send-batch: a page that never answers is reported as not filled after the wait, and its tab stays open", async (t) => {
  const clock = manualClock();
  const fake = boot({ local: ON }, clock);
  let reply;
  fake.fromMap(batch([item("h1")])).then((r) => { reply = r; });
  await settle();
  const [tab] = fake.openTabs();
  clock.tick(bg.QUIET_MS - 1);
  await settle();
  assert.equal(reply, undefined, "still waiting just before the wait is up");
  clock.tick(1);
  await settle();
  assert.deepEqual(reply, { ok: true, batchId: "9900000001:h1", results: [{ homeId: "h1", filled: false, sent: false, error: "The page did not answer in time." }] });
  assert.deepEqual(fake.calls.tabsRemove, []);
  assert.deepEqual(fake.openTabs(), [tab]);
  // Too late now: the page may not press Send, and a late answer changes nothing.
  assert.equal(await fake.fromTab(tab, { type: "press-send" }), false);
  assert.equal(await fake.fromTab(tab, { type: "batch-result", filled: true, sent: true }), null);
  // When the person gets back to the listing in that tab (after signing in, say), the draft is handed over once,
  // as a plain fill: no batch, no Send.
  assert.equal(await fake.fromTab(tab, { type: "ready" }, "https://www.furnishedfinder.com/login"), null);
  assert.deepEqual(await fake.fromTab(tab, { type: "ready" }, FF + "?from=login"), { homeId: "h1", draft: DRAFT });
  assert.equal(await fake.fromTab(tab, { type: "ready" }, FF), null, "handed over once");
  assert.equal(await fake.fromTab(tab, { type: "press-send" }), false);
});

test("send-batch: a tab that keeps talking is still given up when the listing's time is up", async (t) => {
  const clock = manualClock();
  const fake = boot(undefined, clock);
  let reply;
  fake.fromMap(batch([item("h1")])).then((r) => { reply = r; });
  await settle();
  const [tab] = fake.openTabs();
  for (let at = 0; at + 20000 < bg.ITEM_MAX_MS; at += 20000) {
    clock.tick(20000);
    await settle();
    assert.equal(reply, undefined);
    await fake.fromTab(tab, { type: "ready" }); // a page that reloads again and again
  }
  clock.tick(20000);
  await settle();
  assert.equal(reply.results[0].error, "The page did not answer in time.");
});

test("send-batch: a tab the person closes ends the wait for it", async () => {
  const fake = boot();
  const going = fake.fromMap(batch([item("h1")]));
  await settle();
  fake.closeTab(fake.openTabs()[0]);
  assert.deepEqual((await going).results, [{ homeId: "h1", filled: false, sent: false, error: "The tab was closed." }]);
});

test("send-batch: a page on another site in the batch's tab gets nothing", async () => {
  const fake = boot({ local: ON });
  const going = fake.fromMap(batch([item("h1")]));
  await settle();
  const [tab] = fake.openTabs();
  assert.equal(await fake.fromTab(tab, { type: "ready" }, "https://www.airbnb.com/rooms/1"), null);
  assert.equal(await fake.fromTab(tab, { type: "press-send" }, "https://www.airbnb.com/rooms/1"), false);
  fake.closeTab(tab);
  await going;
});

// ---------------------------------------------------------------------------------------------- C4: the repeat

test("send-batch: the same batch again gets the first answer and opens nothing", async () => {
  const fake = boot({ local: ON });
  const msg = batch([item("h1"), item("h2", ZL)]);
  const going = fake.fromMap(msg);
  await settle();
  const [t1, t2] = fake.openTabs();
  assert.equal(await fake.fromTab(t1, { type: "press-send" }), true);
  await fake.fromTab(t1, { type: "batch-result", filled: true, sent: true });
  await fake.fromTab(t2, { type: "batch-result", filled: true, sent: false });
  const first = await going;
  assert.deepEqual(first.results, [{ homeId: "h1", filled: true, sent: true }, { homeId: "h2", filled: true, sent: false }]);

  const again = await fake.fromMap(msg);
  assert.deepEqual(again, first);
  assert.equal(fake.calls.tabsCreate.length, 2, "no tab opened for the repeat");

  // The browser stops and restarts the worker: the first answer still stands.
  const later = fakeChrome({ local: fake.store.local });
  bg.start(later.chrome, manualClock());
  assert.deepEqual(await later.fromMap(msg), first);
  assert.ok(openedNothing(later));
});

test("send-batch: the same batch sent twice at once is worked once", async () => {
  const fake = boot();
  const msg = batch([item("h1")]);
  const a = fake.fromMap(msg);
  const b = fake.fromMap(msg);
  await settle();
  assert.equal(fake.calls.tabsCreate.length, 1);
  await fake.fromTab(fake.openTabs()[0], { type: "batch-result", filled: true, sent: false });
  assert.deepEqual(await a, await b);
  assert.equal(fake.calls.tabsCreate.length, 1);
});

test("send-batch: a batch that started and never finished is not started again", async () => {
  const fake = boot({ local: ON });
  const msg = batch([item("h1")]);
  fake.fromMap(msg); // never answered: the worker is stopped mid-batch
  await settle();
  assert.equal(fake.calls.tabsCreate.length, 1);
  const restarted = fakeChrome({ local: fake.store.local });
  bg.start(restarted.chrome, manualClock());
  const reply = await restarted.fromMap(msg);
  assert.equal(reply.ok, false);
  assert.match(reply.error, /started before and did not finish/);
  assert.deepEqual(reply.results, []);
  assert.ok(openedNothing(restarted));
  fake.closeTab(fake.openTabs()[0]);
});

test("send-batch: when the extension can't read or keep its notes, nothing opens", async () => {
  for (const breakLocal of [{ get: true }, { set: true }]) {
    const fake = boot({ breakLocal });
    const reply = await fake.fromMap(batch([item("h1")]));
    assert.equal(reply.ok, false);
    assert.match(reply.error, /nothing was opened/);
    assert.ok(openedNothing(fake));
  }
});

// ---------------------------------------------------------------------------------------------- C3: the Send all setting

test("setting off (the default): the page is never told it may press Send", async () => {
  const fake = boot(); // nothing stored: off
  // The map can't switch it on from outside, whatever the message carries.
  const going = fake.fromMap(batch([item("h1")], { send: true, sendOn: true, [bg.SEND_SETTING]: true, settings: ON }));
  await settle();
  const [tab] = fake.openTabs();
  assert.equal((await fake.fromTab(tab, { type: "ready" })).send, false);
  assert.equal(await fake.fromTab(tab, { type: "press-send" }), false);
  assert.equal(await fake.fromTab(tab, { type: "press-send", force: true }), false);
  // A page that claims it sent anyway is not believed: no yes was given for this tab.
  await fake.fromTab(tab, { type: "batch-result", filled: true, sent: true });
  assert.deepEqual((await going).results, [{ homeId: "h1", filled: true, sent: false }]);
  assert.deepEqual(fake.calls.tabsRemove, []);
  assert.ok(settingUntouched(fake));
  assert.equal(fake.store.local[bg.SEND_SETTING], undefined);
});

test("setting: only exactly true is on, and an unreadable setting is off", async () => {
  for (const value of ["true", 1, "on", {}, null]) {
    const fake = boot({ local: { [bg.SEND_SETTING]: value } });
    const going = fake.fromMap(batch([item("h1")]));
    await settle();
    const [tab] = fake.openTabs();
    assert.equal((await fake.fromTab(tab, { type: "ready" })).send, false, JSON.stringify(value));
    assert.equal(await fake.fromTab(tab, { type: "press-send" }), false, JSON.stringify(value));
    fake.closeTab(tab);
    await going;
  }
  const bridge = bg.createBridge({
    sendOn: async () => { throw new Error("unreadable"); },
    batches: { get: async () => null, put: async () => {} }, homes: { get: async () => null, put: async () => {} },
    leftovers: { get: async () => null, put: async () => {}, drop: async () => {} },
    openTab: async () => 5, closeTab: async () => {}, later: () => 0, cancel: () => {}, now: () => 0, quietMs: 10, itemMaxMs: 10, atOnce: 3,
  });
  bridge.sendBatch(batch([item("h1")]), { origin: MAP });
  await settle();
  assert.equal((await bridge.fromTab({ type: "ready" }, 5, FF)).send, false);
  assert.equal(await bridge.fromTab({ type: "press-send" }, 5, FF), false);
});

test("no message can change the setting: only the options page writes it", async () => {
  const fake = boot();
  for (const msg of [
    { type: "set-send", on: true }, { type: "settings", [bg.SEND_SETTING]: true }, { type: "send-on" },
    { type: "open-listing", url: FF, homeId: "h1", draft: DRAFT, [bg.SEND_SETTING]: true },
  ]) await fake.fromMap(msg);
  for (const msg of [{ type: "set-send", on: true }, { type: "ready", [bg.SEND_SETTING]: true }, { type: "press-send" }]) await fake.fromTab(101, msg);
  assert.equal(fake.store.local[bg.SEND_SETTING], undefined);
  assert.ok(settingUntouched(fake));
  // What the worker keeps is closed to scripts on listing pages.
  assert.deepEqual(fake.calls.accessLevel, [{ area: "local", accessLevel: "TRUSTED_CONTEXTS" }]);
  // Read off the source too: the key is written in options.js and nowhere else.
  const src = (f) => fs.readFileSync(path.join(__dirname, f), "utf8");
  assert.equal(options.SEND_SETTING, bg.SEND_SETTING);
  assert.match(src("options.js"), /area\.set\(\{ \[SEND_SETTING\]/);
  assert.doesNotMatch(src("background.js"), /set\(\{[^}]*SEND_SETTING/);
  assert.doesNotMatch(src("content.js"), /storage|SEND_SETTING|sendAllPressesSend/);
});

test("setting on: one yes per listing, sent only on the page's word, and only a sent tab is closed", async () => {
  const fake = boot({ local: ON });
  const going = fake.fromMap(batch([item("h1"), item("h2", ZL), item("h3")]));
  await settle();
  const [t1, t2, t3] = fake.openTabs();
  for (const tab of [t1, t2, t3]) assert.equal((await fake.fromTab(tab, { type: "ready" })).send, true);
  // h1: pressed, and the page shows it went.
  assert.equal(await fake.fromTab(t1, { type: "press-send" }), true);
  assert.equal(await fake.fromTab(t1, { type: "press-send" }), false, "never a second yes for the same listing");
  await fake.fromTab(t1, { type: "batch-result", filled: true, sent: true });
  // h2: pressed, but the page never showed it went.
  assert.equal(await fake.fromTab(t2, { type: "press-send" }), true);
  await fake.fromTab(t2, { type: "batch-result", filled: true, sent: false, error: "The page did not show that the message went." });
  // h3: filled, never asked to press (no Send button found, say).
  await fake.fromTab(t3, { type: "batch-result", filled: true, sent: false, error: "The Send button was not found." });
  assert.deepEqual((await going).results, [
    { homeId: "h1", filled: true, sent: true },
    { homeId: "h2", filled: true, sent: false, error: "The page did not show that the message went." },
    { homeId: "h3", filled: true, sent: false, error: "The Send button was not found." },
  ]);
  assert.deepEqual(fake.calls.tabsRemove, [t1], "the sent tab is closed; the others stay open for the person");
  assert.deepEqual(fake.openTabs(), [t2, t3]);
  assert.ok(settingUntouched(fake));
});

test("setting on: a page that reloads after the press is not told to press again", async () => {
  const fake = boot({ local: ON });
  const going = fake.fromMap(batch([item("h1")]));
  await settle();
  const [tab] = fake.openTabs();
  assert.equal(await fake.fromTab(tab, { type: "press-send" }), true);
  // The site moved to a new page after the press: its script starts over and asks what to do.
  const job = await fake.fromTab(tab, { type: "ready" }, "https://www.furnishedfinder.com/messages/sent");
  assert.equal(job.pressed, true);
  assert.equal(job.send, false);
  assert.equal(await fake.fromTab(tab, { type: "press-send" }), false);
  await fake.fromTab(tab, { type: "batch-result", filled: true, sent: true });
  assert.deepEqual((await going).results, [{ homeId: "h1", filled: true, sent: true }]);
});

test("setting on: switched off before the press, the answer is no", async () => {
  const fake = boot({ local: ON });
  const going = fake.fromMap(batch([item("h1")]));
  await settle();
  const [tab] = fake.openTabs();
  assert.equal((await fake.fromTab(tab, { type: "ready" })).send, true);
  fake.store.local[bg.SEND_SETTING] = false; // the person unticks the box on the options page
  assert.equal(await fake.fromTab(tab, { type: "press-send" }), false);
  await fake.fromTab(tab, { type: "batch-result", filled: true, sent: true });
  assert.deepEqual((await going).results, [{ homeId: "h1", filled: true, sent: false }]);
});

test("setting on: a pressed page that then goes silent is reported as not confirmed, never as sent", async (t) => {
  const clock = manualClock();
  const fake = boot({ local: ON }, clock);
  let reply;
  fake.fromMap(batch([item("h1")])).then((r) => { reply = r; });
  await settle();
  const [tab] = fake.openTabs();
  assert.equal(await fake.fromTab(tab, { type: "press-send" }), true);
  clock.tick(bg.QUIET_MS);
  await settle();
  assert.deepEqual(reply.results, [{ homeId: "h1", filled: true, sent: false, error: "Send was pressed, but the page did not show that the message went. Check this tab." }]);
  assert.deepEqual(fake.calls.tabsRemove, []);
});

test("a message that already went is not sent again in a later batch; one pressed but unconfirmed is left to the person", async () => {
  const fake = boot({ local: ON });
  const first = fake.fromMap(batch([item("h1"), item("h2", ZL)]));
  await settle();
  const [t1, t2] = fake.openTabs();
  await fake.fromTab(t1, { type: "press-send" });
  await fake.fromTab(t1, { type: "batch-result", filled: true, sent: true });
  await fake.fromTab(t2, { type: "press-send" });
  await fake.fromTab(t2, { type: "batch-result", filled: true, sent: false, error: "The page did not show that the message went." });
  await first;

  // A new batch (another id) carries both homes again, with a third.
  const second = fake.fromMap(batch([item("h1"), item("h2", ZL), item("h3")]));
  await settle();
  assert.deepEqual(fake.calls.tabsCreate.map((c) => c.url), [FF, ZL, ZL, FF], "h1 is not opened again");
  const [, t2b, t3] = fake.openTabs();
  const held = await fake.fromTab(t2b, { type: "ready" });
  assert.deepEqual([held.send, held.held], [false, true]);
  assert.equal(await fake.fromTab(t2b, { type: "press-send" }), false, "Send is not pressed a second time for h2");
  await fake.fromTab(t2b, { type: "batch-result", filled: true, sent: false });
  assert.equal((await fake.fromTab(t3, { type: "ready" })).send, true);
  await fake.fromTab(t3, { type: "batch-result", filled: true, sent: false });
  const reply = await second;
  assert.deepEqual(reply.results[0], { homeId: "h1", filled: true, sent: true });
  assert.equal(reply.results[1].sent, false);
  assert.match(reply.results[1].error, /pressed for this home before/);
  assert.deepEqual(reply.results[2], { homeId: "h3", filled: true, sent: false });

  // A different message to the same home (another claim, say) is a new message.
  const third = fake.fromMap(batch([item("h1", FF, "A different message for another family")], { batchId: "9900000002:h1" }));
  await settle();
  const t1c = fake.openTabs().at(-1);
  assert.equal(await fake.fromTab(t1c, { type: "press-send" }), true);
  fake.closeTab(t1c);
  await third;
});

// The map gives every tap its own batch id, so the rule "a batch is never worked twice" no longer stands between
// two taps. What stops a second send is what the extension remembers about each home.

test("a new tap is a new batch: with the setting off the listings open again, and Send is still never pressed", async () => {
  const fake = boot();
  const items = [item("h1"), item("h2", ZL)];
  const first = fake.fromMap(batch(items, { batchId: "9900000001:h1,h2@tap1" }));
  await settle();
  for (const tab of fake.openTabs()) await fake.fromTab(tab, { type: "batch-result", filled: true, sent: false });
  assert.deepEqual((await first).results, [{ homeId: "h1", filled: true, sent: false }, { homeId: "h2", filled: true, sent: false }]);
  // The person closed the tabs without sending, and taps Send all again.
  for (const tab of fake.openTabs()) fake.closeTab(tab);
  const second = fake.fromMap(batch(items, { batchId: "9900000001:h1,h2@tap2" }));
  await settle();
  assert.deepEqual(fake.calls.tabsCreate.map((c) => c.url), [FF, ZL, FF, ZL], "both listings are opened again");
  const [t1, t2] = fake.openTabs();
  for (const [tab, homeId] of [[t1, "h1"], [t2, "h2"]]) {
    assert.deepEqual(await fake.fromTab(tab, { type: "ready" }), { homeId, draft: DRAFT, batch: true, send: false, pressed: false, held: false });
    assert.equal(await fake.fromTab(tab, { type: "press-send" }), false);
    await fake.fromTab(tab, { type: "batch-result", filled: true, sent: true }); // a page's own claim counts for nothing
  }
  assert.deepEqual(await second, { ok: true, batchId: "9900000001:h1,h2@tap2", results: [{ homeId: "h1", filled: true, sent: false }, { homeId: "h2", filled: true, sent: false }] });
  assert.deepEqual(fake.calls.tabsRemove, []);
});

test("a new tap with the same home and draft does not send twice: what went is reported as sent, and nothing opens", async () => {
  const fake = boot({ local: ON });
  let yes = 0;
  const ask = async (tab) => { const ok = await fake.fromTab(tab, { type: "press-send" }); if (ok === true) yes++; return ok; };
  const first = fake.fromMap(batch([item("h1")], { batchId: "9900000001:h1@tap1" }));
  await settle();
  const [t1] = fake.openTabs();
  assert.equal(await ask(t1), true);
  await fake.fromTab(t1, { type: "batch-result", filled: true, sent: true });
  assert.deepEqual((await first).results, [{ homeId: "h1", filled: true, sent: true }]);
  // Tap after tap, each with its own id: the answer is "sent" again, and no tab is opened for it.
  const again = async (browser, n) => {
    const before = browser.calls.tabsCreate.length;
    const reply = await browser.fromMap(batch([item("h1")], { batchId: `9900000001:h1@tap${n}` }));
    assert.deepEqual(reply, { ok: true, batchId: `9900000001:h1@tap${n}`, results: [{ homeId: "h1", filled: true, sent: true }] });
    assert.equal(browser.calls.tabsCreate.length, before, "no tab is opened for a message that already went");
  };
  await again(fake, 2);
  await again(fake, 3);
  // The same after the browser stops and restarts the worker.
  const later = fakeChrome({ local: fake.store.local });
  bg.start(later.chrome, manualClock());
  await again(later, 4);
  assert.ok(openedNothing(later));
  assert.equal(yes, 1, "Send was allowed once for this home and draft, over every tap");
});

test("two taps at once: a home is worked by one batch at a time, so Send is never allowed twice for it", async () => {
  const fake = boot({ local: ON });
  const Z3 = "https://www.zillow.com/homedetails/000003";
  const a = fake.fromMap(batch([item("h1"), item("h2", ZL)], { batchId: "9900000001:h1,h2@tap1" }));
  const b = fake.fromMap(batch([item("h1"), item("h2", ZL), item("h3", Z3)], { batchId: "9900000001:h1,h2,h3@tap2" }));
  await settle();
  assert.deepEqual(fake.calls.tabsCreate.map((c) => c.url).sort(), [FF, ZL, Z3].sort(), "one tab per home, not one per tap");
  const yes = {};
  for (const tab of fake.openTabs()) {
    const job = await fake.fromTab(tab, { type: "ready" });
    yes[job.homeId] = (yes[job.homeId] ?? 0) + ((await fake.fromTab(tab, { type: "press-send" })) === true ? 1 : 0);
    await fake.fromTab(tab, { type: "batch-result", filled: true, sent: true });
  }
  assert.deepEqual(yes, { h1: 1, h2: 1, h3: 1 });
  const [ra, rb] = [await a, await b];
  const still = { filled: false, sent: false, error: "This listing is still open from your last Send all. Finish it in its tab." };
  // Whichever tap got to a home first worked it; the other was told it is still open, and pressed nothing.
  for (const homeId of ["h1", "h2"]) {
    const got = [ra, rb].map((r) => r.results.find((x) => x.homeId === homeId));
    assert.deepEqual(got.filter((x) => x.sent), [{ homeId, filled: true, sent: true }], `${homeId} went once`);
    assert.deepEqual(got.filter((x) => !x.sent), [{ homeId, ...still }]);
  }
  assert.deepEqual(rb.results[2], { homeId: "h3", filled: true, sent: true });
  // A third tap, once those are done: all three already went, so nothing opens.
  const c = await fake.fromMap(batch([item("h1"), item("h2", ZL), item("h3", Z3)], { batchId: "9900000001:h1,h2,h3@tap3" }));
  assert.deepEqual(c.results.map((r) => [r.homeId, r.sent]), [["h1", true], ["h2", true], ["h3", true]]);
  assert.equal(fake.calls.tabsCreate.length, 3);
});

// ---------------------------------------------------------------------------------------------- C5: open-listing

test("open-listing is as it was: one docked window, the draft for its page, and never a yes to Send", async () => {
  for (const local of [{}, ON]) {
    const fake = boot({ local });
    assert.deepEqual(await fake.fromMap({ type: "open-listing", homeId: "h9", url: "https://www.vrbo.com/1", draft: "x".repeat(2500) }), { ok: true });
    assert.deepEqual(fake.calls.windowsCreate, [{ url: "https://www.vrbo.com/1", type: "popup", width: 520, height: 900, left: 880, top: 0 }]);
    assert.equal(fake.calls.tabsCreate.length, 0);
    const [tab] = fake.openTabs();
    assert.deepEqual(await fake.fromTab(tab, { type: "ready" }), { homeId: "h9", draft: "x".repeat(2000), mapTab: 1 });
    assert.equal(await fake.fromTab(tab, { type: "press-send" }), false, "never a yes, whatever the setting");
    assert.equal(await fake.fromTab(tab, { type: "batch-result", filled: true, sent: true }), null);
    assert.deepEqual(await fake.fromTab(tab, { type: "ready" }), { homeId: "h9", draft: "x".repeat(2000), mapTab: 1 }, "still the same job on a reload");
    await fake.fromTab(tab, { type: "replies", replies: "Yes, it is free." });
    assert.deepEqual(fake.calls.tabsSendMessage, [[1, { type: "landlord-replies", homeId: "h9", replies: "Yes, it is free." }]]);
    assert.deepEqual(fake.calls.tabsRemove, []);
    assert.deepEqual(Object.keys(fake.store.local), Object.keys(local), "open-listing keeps no notes");
  }
});

test("open-listing still refuses anything that is not https, and a tab nobody opened gets nothing", async () => {
  const fake = boot({ local: ON });
  assert.deepEqual(await fake.fromMap({ type: "open-listing", homeId: "h9", url: "http://www.vrbo.com/1", draft: DRAFT }), { ok: false });
  assert.deepEqual(await fake.fromMap({ type: "open-listing", homeId: "h9", draft: DRAFT }), { ok: false });
  assert.deepEqual(await fake.fromMap({ type: "something-else" }), { ok: false });
  assert.ok(openedNothing(fake));
  assert.equal(await fake.fromTab(555, { type: "ready" }), null);
  assert.equal(await fake.fromTab(555, { type: "press-send" }), false);
});

// ---------------------------------------------------------------------------------------------- C7: the manifest

test("manifest: version 0.2.0, no new permission or site, and only the production map may talk to it", () => {
  const m = JSON.parse(fs.readFileSync(path.join(__dirname, "manifest.json"), "utf8"));
  const sites = ["https://www.furnishedfinder.com/*", "https://www.zillow.com/*", "https://www.airbnb.com/*", "https://www.vrbo.com/*"];
  assert.equal(m.manifest_version, 3);
  assert.equal(m.version, "0.2.0");
  assert.deepEqual(m.permissions, ["storage", "windows", "tabs"]);
  assert.deepEqual(m.host_permissions, sites);
  assert.equal(m.optional_permissions, undefined);
  assert.equal(m.optional_host_permissions, undefined);
  assert.deepEqual(m.externally_connectable, { matches: ["https://nova-havens-map.vercel.app/*"] });
  assert.equal(bg.MAP_ORIGIN + "/*", m.externally_connectable.matches[0]);
  assert.deepEqual(m.content_scripts.map((c) => [c.matches, c.js]), [[sites, ["content.js"]]]);
  assert.deepEqual(m.options_ui, { page: "options.html", open_in_tab: false });
  assert.ok(m.description.length <= 132, "Chrome's limit for a description");
  for (const f of [m.background.service_worker, m.options_ui.page, "options.js", ...m.content_scripts[0].js]) assert.ok(fs.existsSync(path.join(__dirname, f)), f);
  // Send all covers two of the sites the extension can read.
  for (const host of bg.BATCH_HOSTS) assert.ok(sites.includes(`https://${host}/*`));
});

// ---------------------------------------------------------------------------------------------- the options page

const optionsPage = () => new JSDOM(fs.readFileSync(path.join(__dirname, "options.html"), "utf8")).window.document;
const tick = (doc, on) => {
  const box = doc.getElementById("send-on");
  box.checked = on;
  box.dispatchEvent(new doc.defaultView.Event("change", { bubbles: true }));
};

test("options page: off until a person ticks the box, and the tick is what turns Send all's Send on", async () => {
  const fake = fakeChrome();
  const doc = optionsPage();
  await options.initOptions(doc, fake.chrome.storage.local);
  const box = doc.getElementById("send-on");
  assert.equal(box.checked, false);
  assert.equal(box.disabled, false);
  assert.match(doc.getElementById("state").textContent, /^Off: /);
  assert.deepEqual(fake.calls.localSet, [], "opening the page changes nothing");

  tick(doc, true);
  await settle();
  assert.deepEqual(fake.calls.localSet, [{ [bg.SEND_SETTING]: true }]);
  assert.match(doc.getElementById("state").textContent, /^On: /);
  // The worker on the same browser now says yes to a press.
  bg.start(fake.chrome, manualClock());
  const going = fake.fromMap(batch([item("h1")]));
  await settle();
  const [tab] = fake.openTabs();
  assert.equal(await fake.fromTab(tab, { type: "press-send" }), true);
  fake.closeTab(tab);
  await going;

  tick(doc, false);
  await settle();
  assert.equal(fake.store.local[bg.SEND_SETTING], false);
  assert.match(doc.getElementById("state").textContent, /^Off: /);
});

test("options page: shows a setting that is on, and a save that fails is not shown as saved", async () => {
  const doc = optionsPage();
  await options.initOptions(doc, fakeChrome({ local: ON }).chrome.storage.local);
  assert.equal(doc.getElementById("send-on").checked, true);

  const broken = optionsPage();
  await options.initOptions(broken, fakeChrome({ breakLocal: { set: true } }).chrome.storage.local);
  tick(broken, true);
  await settle();
  assert.equal(broken.getElementById("send-on").checked, false);
  assert.match(broken.getElementById("state").textContent, /could not be saved/);

  const html = fs.readFileSync(path.join(__dirname, "options.html"), "utf8");
  assert.match(html, /<script src="options\.js"><\/script>/);
  assert.equal((html.match(/<script/g) || []).length, 1, "no inline script (the browser would block it)");
});

// ---------------------------------------------------------------------------------------------- the whole path

/** A listing page as a site might build it: a message form with the site's own starter text and a Send button. */
function listing(presses, key, { confirms = true } = {}) {
  presses[key] = 0;
  return {
    html: `<body><h1>Listing</h1>
      <form id="contact"><textarea name="message">I am interested in this home.</textarea>
        <button type="button">Request a tour</button><button type="submit">Send message</button></form>
      <div id="notes"></div></body>`,
    setup(w) {
      const doc = w.document;
      doc.getElementById("contact").addEventListener("submit", (e) => {
        e.preventDefault();
        presses[key]++;
        presses[key + ":text"] = doc.querySelector("textarea").value;
        if (!confirms) return;
        doc.querySelector("textarea").value = "";
        doc.getElementById("notes").innerHTML = `<div role="status">Message sent</div>`;
      });
    },
  };
}

test("whole path, setting off: both boxes are filled, Send is pressed zero times, the tabs stay open", async (t) => {
  const presses = {};
  const fake = boot({ JSDOM, pages: { [FF]: listing(presses, "ff"), [ZL]: listing(presses, "zl") } });
  t.after(fake.shutdown);
  const [t1, t2] = [101, 102];
  const reply = await fake.fromMap(batch([item("h1", FF, "Hello from the first draft"), item("h2", ZL, "Hello from the second draft")]));
  assert.deepEqual(reply, { ok: true, batchId: "9900000001:h1,h2", results: [{ homeId: "h1", filled: true, sent: false }, { homeId: "h2", filled: true, sent: false }] });
  assert.equal(fake.page(t1).document.querySelector("textarea").value, "Hello from the first draft");
  assert.equal(fake.page(t2).document.querySelector("textarea").value, "Hello from the second draft");
  assert.deepEqual([presses.ff, presses.zl], [0, 0]);
  assert.deepEqual(fake.calls.tabsRemove, []);
  assert.match(fake.page(t1).document.querySelector("[data-nh-banner]").textContent, /press Send yourself/);
});

test("whole path, setting on: Send is pressed exactly once per listing, with the draft, and the sent tabs close", async (t) => {
  const presses = {};
  const fake = boot({ local: ON, JSDOM, pages: { [FF]: listing(presses, "ff"), [ZL]: listing(presses, "zl") } });
  t.after(fake.shutdown);
  const msg = batch([item("h1", FF, "Hello from the first draft"), item("h2", ZL, "Hello from the second draft")]);
  const reply = await fake.fromMap(msg);
  assert.deepEqual(reply, { ok: true, batchId: "9900000001:h1,h2", results: [{ homeId: "h1", filled: true, sent: true }, { homeId: "h2", filled: true, sent: true }] });
  assert.deepEqual([presses.ff, presses.zl], [1, 1]);
  assert.deepEqual([presses["ff:text"], presses["zl:text"]], ["Hello from the first draft", "Hello from the second draft"]);
  assert.deepEqual(fake.calls.tabsRemove, [101, 102]);
  // The same batch again: the first answer, no tab, no press.
  assert.deepEqual(await fake.fromMap(msg), reply);
  assert.equal(fake.calls.tabsCreate.length, 2);
  assert.deepEqual([presses.ff, presses.zl], [1, 1]);
  // A new tap (the map gives it a new id) with the same homes and drafts: they already went. No tab, no press.
  const tap2 = await fake.fromMap({ ...msg, batchId: `${msg.batchId}@tap2` });
  assert.deepEqual(tap2, { ...reply, batchId: `${msg.batchId}@tap2` });
  assert.equal(fake.calls.tabsCreate.length, 2);
  assert.deepEqual([presses.ff, presses.zl], [1, 1]);
});

test("whole path, setting on: a second tap while the first is still waiting does not press Send a second time", async (t) => {
  const presses = {};
  // A site that takes the press but never shows that the message went: the first tap keeps waiting on it.
  const fake = boot({ local: ON, JSDOM, pages: { [FF]: listing(presses, "ff", { confirms: false }) } });
  t.after(fake.shutdown);
  const draft = "Hello from the first draft";
  const tap = (n) => fake.fromMap(batch([item("h1", FF, draft)], { batchId: `9900000001:h1@tap${n}` }));
  const one = tap(1);
  for (let i = 0; i < 200 && !presses.ff; i++) await settle();
  assert.equal(presses.ff, 1, "the first tap pressed Send");
  assert.deepEqual((await tap(2)).results, [{ homeId: "h1", filled: false, sent: false, error: "This listing is still open from your last Send all. Finish it in its tab." }]);
  assert.equal(fake.calls.tabsCreate.length, 1, "the second tap opened nothing");
  fake.closeTab(101); // the person closes the tab that never confirmed
  assert.deepEqual((await one).results, [{ homeId: "h1", filled: true, sent: false, error: "Send was pressed, but the page did not show that the message went. Check this tab." }]);
  // A third tap, after the first has ended: Send was pressed and never confirmed, so the listing is opened and
  // filled for the person, and Send is not pressed again.
  const three = await tap(3);
  assert.equal(fake.calls.tabsCreate.length, 2);
  assert.equal(three.results[0].sent, false);
  assert.match(three.results[0].error, /pressed for this home before/);
  assert.equal(fake.page(102).document.querySelector("textarea").value, draft);
  assert.equal(presses.ff, 1, "Send was pressed once over all three taps");
});

test("whole path, setting on: open-listing fills the box and never presses Send", async (t) => {
  const presses = {};
  const page = listing(presses, "ff");
  page.html = page.html.replace("I am interested in this home.", "");
  const fake = boot({ local: ON, JSDOM, pages: { [FF]: page } });
  t.after(fake.shutdown);
  assert.deepEqual(await fake.fromMap({ type: "open-listing", homeId: "h1", url: FF, draft: "Hello from the map" }), { ok: true });
  await settle(12);
  const doc = fake.page(101).document;
  assert.equal(doc.querySelector("textarea").value, "Hello from the map");
  assert.match(doc.querySelector("[data-nh-banner]").textContent, /press Send yourself/);
  assert.equal(presses.ff, 0);
  assert.deepEqual(fake.calls.tabsRemove, []);
});
