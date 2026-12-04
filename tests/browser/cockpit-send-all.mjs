// Send all in the cockpit, inside the real map (feature `cockpit`), with a stand-in for the browser extension:
//   - one tap hands the extension one batch, and every tap is a batch of its own (a new id each time);
//   - for every listing the extension reports as sent the agent is told through POST /api/claim/:id/agent/event,
//     then the panel reloads;
//   - a listing the extension only filled in gets its own "I sent it" button, which tells the agent once for that
//     one home;
//   - a failed post shows a plain note, and the result of the send stays shown.
// Every route is mocked with fictional data, no extension is installed, and nothing is sent.
//
//   BASE=http://localhost:3100 node tests/browser/cockpit-send-all.mjs [screenshot-dir]
//
// The Send button needs the extension's id, which the build reads from NEXT_PUBLIC_NH_EXTENSION_ID. Start the dev
// server with it set to any value (and set it for this script too) to run every check. Without it only the
// "extension not installed" state can be checked, and the rest is reported as skipped.
import fs from "node:fs";
import { createRequire } from "node:module";
import { HEALTH_OFF, FEATURES_OFF } from "../fixtures/map-agent.mjs";

const BASE = process.env.BASE ?? "http://localhost:3100";
const OUT = process.argv[2] ?? "test-results/cockpit-send-all";
const { chromium } = await import("playwright-core").catch(() => {
  const require = createRequire(import.meta.url);
  for (const id of [process.env.PW_CORE, "playwright", "/opt/node-tools/node_modules/playwright"].filter(Boolean)) {
    try {
      return require(id);
    } catch {}
  }
  throw new Error("playwright isn't installed; set PW_CORE to its index.js");
});
const CHROME = [process.env.CHROME, "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"].find((p) => p && fs.existsSync(p));
fs.mkdirSync(OUT, { recursive: true });

const failures = [];
const errors = [];
const check = (name, ok, extra = "") => {
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? "  " + extra : ""}`);
  if (!ok) failures.push(name);
};
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
/** Waits until `ok()` holds, or gives up after `ms` (the check that follows then fails with what was seen). */
const until = async (ok, ms = 5000) => {
  for (const end = Date.now() + ms; !ok() && Date.now() < end; ) await new Promise((r) => setTimeout(r, 50));
};

// ---------- fixtures (fictional) ----------
const CLAIM = "9900000201";
const LOSS = { lat: 36.0865, lng: -95.8593, address: "100 Demo Street, Tulsa, OK 74133, USA" };
const needs = { adults: 2, children: 1, bedrooms: 3, bathrooms: 2, pets: 1, frv: 3000, moveIn: "2026-12-08" };
const brief = {
  status: "Working on it", group: "New Housing Request", receivedOn: "2026-12-01", moveIn: "2026-12-08", leaseMonths: 3,
  frv: 3000, adults: 2, children: 1, bedrooms: 3, bathrooms: 2, pets: 1, petDescription: "One small dog, 20 lb",
  utilityCap: 250, specialRequests: null, accountManager: "Alex Example", searcher: "Demo Searcher", coordinator: "Demo Coordinator", company: "Demo Co",
};
const CLAIMS = [{
  id: CLAIM, name: "Sampleton family", lossAddress: LOSS.address, lat: LOSS.lat, lng: LOSS.lng, needs, createdAt: "2026-12-01T15:00:00Z",
  status: "Working on it", attachedCount: 0, group: "New Housing Request", isTest: false, accountManager: "Alex Example",
}];
const DRAFT = (n) => `Hi, I'm with the housing team at Nova Havens. Is home ${n} free from Dec 8 for about 90 days?`;
const site = (homeKey, title, source, listingUrl, n) => ({ homeKey, title, source, status: "site_message", listingUrl, hasPhone: false, lookupDone: true, draft: DRAFT(n), siteMessageSent: false });
const HOMES = [
  { homeKey: "h1", title: "14 Sample Court", source: "internal", status: "verified", listingUrl: null, hasPhone: true, lookupDone: false, draft: null, siteMessageSent: false },
  site("h3", "Lakeside cottage", "furnished_finder", "https://www.furnishedfinder.com/property/000003", 3),
  site("h4", "Maple Row duplex", "zillow", "https://www.zillow.com/homedetails/000004", 4),
  site("h5", "Willow Bend house", "furnished_finder", "https://www.furnishedfinder.com/property/000005", 5),
];
const COCKPIT = {
  enabled: true, found: true, source: "nearsite", searcher: "Alex (example)", stage: "outreach", approvals: {}, homes: HOMES,
  comms: [{ at: "2026-12-01T09:06:00Z", homeKey: null, channel: "system", direction: "none", actor: "agent", summary: "Assigned 4 home(s) to Alex (example)", body: null }],
};
const ITEMS = HOMES.slice(1).map((h) => ({ homeId: h.homeKey, url: h.listingUrl, draft: h.draft }));
/** The id of a tap: the claim and its homes, then a part that is new on every tap. */
const TAP_ID = (homes) => new RegExp(`^${CLAIM}:${homes}@[0-9a-z]+\\.[0-9a-z]{6}$`);
const health = { ...HEALTH_OFF, features: { ...FEATURES_OFF, cockpit: true } };
const EVENT = (homeKey) => ({ type: "person_action", homeKey, action: "site_message_sent", by: "Tester" });
const FILLED_ONLY = { ok: true, results: ITEMS.map((i) => ({ homeId: i.homeId, filled: true, sent: false })) };
const WAITING = "Sent 0 of 3. The rest are open in tabs for you to finish.";

const browser = await chromium.launch(CHROME ? { executablePath: CHROME } : {});

/**
 * Opens the claim in the map and the Send all dialog. `reply` is what the stand-in extension answers, with the
 * batch id it was given put on it, as the real one does ("silent": it never answers a value); `extension: false`
 * leaves the page without one; `eventStatus(homeKey, attempt)` is what the mocked event route returns.
 */
async function open(name, { reply = null, extension = true, eventStatus = () => 200 } = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const log = [];       // what happened, in order: "cockpit" reads, "event:<home>" posts
  const posts = [];     // { method, claim, body, status }
  const tries = {};
  await ctx.addInitScript(({ extension, reply }) => {
    try {
      localStorage.setItem("nh-theme", "light");
      localStorage.setItem("nh-reporter-name", "Tester");
    } catch {}
    window.__handed = [];
    if (!extension) return;
    const runtime = {
      lastError: undefined,
      sendMessage: (id, msg, cb) => {
        window.__handed.push({ id, msg });
        setTimeout(() => cb(reply === "silent" ? undefined : { ...reply, batchId: msg.batchId }), 30);
      },
    };
    const chrome = window.chrome && typeof window.chrome === "object" ? window.chrome : {};
    try { chrome.runtime = runtime; } catch {}
    if (chrome.runtime !== runtime) Object.defineProperty(chrome, "runtime", { value: runtime, configurable: true });
    if (window.chrome !== chrome) Object.defineProperty(window, "chrome", { value: chrome, configurable: true });
  }, { extension, reply });
  await ctx.route("**/api/health", (r) => r.fulfill({ json: health }));
  await ctx.route("**/api/claims/active**", (r) => r.fulfill({ json: { claims: CLAIMS, count: CLAIMS.length } }));
  await ctx.route("**/api/properties?**", (r) => r.fulfill({ json: { pins: [], coverage: { mappable: 0, unmapped: 0 } } }));
  await ctx.route(/\/api\/claim\/(\d+)$/, (r) => r.fulfill({ json: { id: CLAIM, name: "Sampleton family", loss: LOSS, needs, attached: [], attachedPins: [], brief } }));
  await ctx.route(/\/api\/claim\/(\d+)\/cockpit$/, (r) => {
    log.push("cockpit");
    r.fulfill({ json: COCKPIT });
  });
  await ctx.route(/\/api\/claim\/(\d+)\/search-switch$/, (r) => r.fulfill({ json: { enabled: true, on: true, by: "Sam Sample", at: "2026-12-01T15:05:00Z" } }));
  await ctx.route(/\/api\/claims\/search-switch(\?.*)?$/, (r) => r.fulfill({ json: { enabled: true, claims: { [CLAIM]: { on: true, by: "Sam Sample", at: "2026-12-01T15:05:00Z" } } } }));
  await ctx.route(/\/api\/claim\/(\d+)\/agent\/event$/, (r) => {
    const req = r.request();
    const body = JSON.parse(req.postData() ?? "{}");
    tries[body.homeKey] = (tries[body.homeKey] ?? 0) + 1;
    const status = eventStatus(body.homeKey, tries[body.homeKey]);
    posts.push({ method: req.method(), claim: /claim\/(\d+)\//.exec(req.url())[1], body, status });
    log.push(`event:${body.homeKey}`);
    if (status === 200) r.fulfill({ json: { ok: true } });
    else r.fulfill({ status, json: { error: "Could not record that. Try again." } });
  });
  const p = await ctx.newPage();
  // Google Maps is not part of this check (there is no key here): only the page's own errors count.
  p.on("pageerror", (e) => !/google|maps/i.test(String(e)) && errors.push(`${name}: ${e}`));

  await p.goto(`${BASE}/`, { waitUntil: "networkidle" });
  const drawer = p.locator('[data-slot="sheet-content"]');
  // A press can land before the page is live: press until the drawer opens (a press on its scrim is harmless).
  for (let i = 0; i < 10 && !(await drawer.count()); i++) {
    await p.getByRole("button", { name: "Active claims" }).click({ timeout: 2000 }).catch(() => {});
    await drawer.waitFor({ timeout: 2000 }).catch(() => {});
  }
  await drawer.getByText("Sampleton family").first().click();
  const block = p.locator("[data-cockpit]:visible").first();
  await block.getByLabel("Agent work on this claim").waitFor();
  await block.getByRole("button", { name: "Send all site messages (3)" }).click();
  const dialog = block.getByRole("dialog", { name: "Send all site messages" });
  await dialog.waitFor();
  const handed = () => p.evaluate(() => window.__handed);
  /** Each listing in the dialog: [title, what came of it, its line]. */
  const lines = () => dialog.locator("li").evaluateAll((els) => els.map((e) => [e.children[0].textContent.trim(), e.querySelector("[data-send-result]")?.getAttribute("data-send-result") ?? null, e.querySelector("[data-send-result]")?.textContent.trim() ?? null]));
  /** Every button in the dialog, by its full name. */
  const buttons = () => dialog.getByRole("button").evaluateAll((els) => els.map((e) => e.textContent.trim()));
  const status = async () => ((await dialog.locator('[role="status"]').count()) ? (await dialog.locator('[role="status"]').innerText()).trim() : null);
  const item = (title) => dialog.locator("li", { hasText: title });
  const iSentIt = (title) => item(title).getByRole("button", { name: "I sent it" });
  /** Waits for a panel read that came after the last post (or after `from`, when nothing is posted). */
  const reloaded = (from) => until(() => log.lastIndexOf("cockpit") >= from && log.lastIndexOf("cockpit") > log.findLastIndex((x) => x.startsWith("event:")));
  return { ctx, p, block, dialog, log, posts, handed, lines, buttons, status, item, iSentIt, reloaded, send: dialog.getByRole("button", { name: "Send 3 messages" }) };
}

// ---------- no extension on this browser: nothing can be handed over ----------
{
  const { ctx, dialog, posts, send, handed } = await open("no extension", { extension: false });
  check("no extension: the dialog says to install it, and Send is switched off",
    (await dialog.getByText("Install the Nova Havens extension in Chrome to send from here.").count()) === 1 && (await send.isDisabled()));
  check("no extension: the three drafts are listed for review", (await dialog.locator("li").count()) === 3);
  check("no extension: nothing was handed over and the agent was told nothing", (await handed()).length === 0 && posts.length === 0);
  await ctx.close();
}

// Is the extension's id built into this server? Without it the Send button stays off whatever the browser has.
const probe = await open("probe", { reply: { ok: true, results: [] } });
const built = !(await probe.send.isDisabled());
await probe.ctx.close();

if (!built) {
  const required = Boolean(process.env.NEXT_PUBLIC_NH_EXTENSION_ID);
  console.log(`${required ? "FAIL" : "SKIP"}  the server was started without NEXT_PUBLIC_NH_EXTENSION_ID, so the Send all checks below did not run`);
  if (required) failures.push("the server has no extension id built in");
} else {
  // ---------- two of three sent ----------
  {
    const reply = { ok: true, results: [
      { homeId: "h3", filled: true, sent: true },
      { homeId: "h4", filled: true, sent: false, error: "The Send button was not found." },
      { homeId: "h5", filled: true, sent: true },
      { homeId: "h1", filled: true, sent: true },          // not in the batch: never reported
    ] };
    const { ctx, p, block, dialog, log, posts, send, handed, lines, buttons, status, reloaded } = await open("sent", { reply });
    const before = log.length;
    await send.dblclick(); // two quick taps are one batch
    await dialog.getByRole("button", { name: "Close" }).waitFor();
    await until(() => log.includes("event:h5"));
    await reloaded(before);
    await p.waitForTimeout(300); // long enough for a post or a batch too many to show up
    const h = await handed();
    const { batchId, ...rest } = h[0]?.msg ?? {};
    check("one tap hands the extension one batch: the three listings with their drafts, and tapped",
      h.length === 1 && h[0].id.length > 0 && same(rest, { type: "send-batch", items: ITEMS, tapped: true }), JSON.stringify(h).slice(0, 300));
    check("the batch id names the claim and its homes, with a part of its own for this tap", TAP_ID("h3,h4,h5").test(batchId), String(batchId));
    check("the agent is told once for each sent listing, and only those",
      same(posts.map((x) => [x.method, x.claim, x.body]), [["POST", CLAIM, EVENT("h3")], ["POST", CLAIM, EVENT("h5")]]), JSON.stringify(posts));
    // (The panel also reads on its own every 30 seconds, so only the order is checked: a read after the last post.)
    const after = log.slice(before);
    check("then the panel reloads, after the agent was told",
      same(after.filter((x) => x.startsWith("event:")), ["event:h3", "event:h5"]) && after.lastIndexOf("cockpit") > after.lastIndexOf("event:h5"), after.join(" "));
    check("the result of the send is shown", (await status()) === "Sent 2 of 3. The rest are open in tabs for you to finish.", String(await status()));
    check("each listing says what came of it",
      same(await lines(), [["Lakeside cottage", "sent", "Sent"], ["Maple Row duplex", "open", "The Send button was not found."], ["Willow Bend house", "sent", "Sent"]]), JSON.stringify(await lines()));
    check("only the listing that was not sent has an I sent it button", same(await buttons(), ["I sent it: Maple Row duplex", "Close"]), JSON.stringify(await buttons()));
    check("no note about the agent when every post went through", (await dialog.locator("[data-send-untold]").count()) === 0);
    check("the listings that went are not offered again: one is left to send",
      (await block.getByRole("button", { name: "Send all site messages (1)" }).count()) === 1, await block.getByRole("button", { name: /site messages/ }).first().innerText());
    await dialog.screenshot({ path: `${OUT}/sent.png` });
    await ctx.close();
  }

  // ---------- the extension's own send setting is off: boxes filled, nothing sent, the person says "I sent it" ----------
  {
    const { ctx, p, block, dialog, log, posts, send, handed, lines, buttons, status, item, iSentIt, reloaded } = await open("filled only", { reply: FILLED_ONLY });
    let before = log.length;
    await send.click();
    await dialog.getByRole("button", { name: "Close" }).waitFor();
    await reloaded(before);
    await p.waitForTimeout(300);
    check("nothing sent: the agent is told nothing", posts.length === 0, JSON.stringify(posts));
    check("nothing sent: the note says so and each listing waits for the person",
      (await status()) === WAITING && (await lines()).every((l) => l[1] === "open" && l[2] === "Filled in. Press Send in its tab."), JSON.stringify(await lines()));
    check("nothing sent: the panel still reloads", log.slice(before).includes("cockpit"), log.slice(before).join(" "));

    // The person closed the tabs without sending, and taps Send all again: a new batch, so the listings open again.
    await dialog.getByRole("button", { name: "Close" }).click();
    await block.getByRole("button", { name: "Send all site messages (3)" }).click();
    await dialog.getByRole("button", { name: "Send 3 messages" }).click();
    await dialog.getByRole("button", { name: "Close" }).waitFor();
    const h = await handed();
    const ids = h.map((x) => x.msg.batchId);
    check("a new tap is a new batch: the same listings are handed over again under another id",
      h.length === 2 && ids.every((id) => TAP_ID("h3,h4,h5").test(id)) && ids[0] !== ids[1] && same(h[1].msg.items, ITEMS) && h[1].msg.tapped === true, JSON.stringify(ids));
    check("still nothing told to the agent", posts.length === 0, JSON.stringify(posts));

    // Each listing has its own button, and there is no button for all of them at once.
    check("each listing that was not sent has its own I sent it button, and nothing marks them all",
      same(await buttons(), ["I sent it: Lakeside cottage", "I sent it: Maple Row duplex", "I sent it: Willow Bend house", "Close"]), JSON.stringify(await buttons()));

    before = log.length;
    await iSentIt("Maple Row duplex").dblclick(); // pressed twice in a hurry
    await item("Maple Row duplex").locator('[data-send-result="recorded"]').waitFor();
    await reloaded(before);
    await p.waitForTimeout(300);
    check("I sent it tells the agent once, for that one home",
      same(posts.map((x) => [x.method, x.claim, x.body]), [["POST", CLAIM, EVENT("h4")]]), JSON.stringify(posts));
    check("it is shown as recorded, and its button is gone",
      same(await lines(), [["Lakeside cottage", "open", "Filled in. Press Send in its tab."], ["Maple Row duplex", "recorded", "Recorded as sent"], ["Willow Bend house", "open", "Filled in. Press Send in its tab."]])
        && same(await buttons(), ["I sent it: Lakeside cottage", "I sent it: Willow Bend house", "Close"]), `${JSON.stringify(await lines())} ${JSON.stringify(await buttons())}`);
    check("then the panel reloads", log.slice(before).lastIndexOf("cockpit") > log.slice(before).lastIndexOf("event:h4") && log.slice(before).includes("event:h4"), log.slice(before).join(" "));
    check("the result of the send still stands, and nothing was handed to the extension for it", (await status()) === WAITING && (await handed()).length === 2);
    await dialog.screenshot({ path: `${OUT}/i-sent-it.png` });

    await iSentIt("Lakeside cottage").click();
    await item("Lakeside cottage").locator('[data-send-result="recorded"]').waitFor();
    await p.waitForTimeout(300);
    check("the next one is told the same way, and the first is not told again",
      same(posts.map((x) => x.body), [EVENT("h4"), EVENT("h3")]) && same(await buttons(), ["I sent it: Willow Bend house", "Close"]), JSON.stringify(posts.map((x) => x.body.homeKey)));
    check("the homes the person sent are not offered again: one is left to send",
      (await block.getByRole("button", { name: "Send all site messages (1)" }).count()) === 1, await block.getByRole("button", { name: /site messages/ }).first().innerText());

    // One more tap: only the listing that is left goes to the extension.
    await dialog.getByRole("button", { name: "Close" }).click();
    await block.getByRole("button", { name: "Send all site messages (1)" }).click();
    await dialog.getByRole("button", { name: "Send 1 message" }).click();
    await dialog.getByRole("button", { name: "Close" }).waitFor();
    const last = (await handed())[2]?.msg;
    check("the next batch carries only the listing that is left", TAP_ID("h5").test(last?.batchId) && same(last?.items, [ITEMS[2]]), JSON.stringify(last).slice(0, 200));
    await ctx.close();
  }

  // ---------- a post fails: a plain note, the send result stays, and telling again does not send again ----------
  {
    const reply = { ok: true, results: [{ homeId: "h3", filled: true, sent: true }, { homeId: "h4", filled: true, sent: true }, { homeId: "h5", filled: true, sent: true }] };
    // The first try for Maple Row duplex does not get through; the second does.
    const { ctx, p, dialog, posts, send, handed, lines, buttons, status } = await open("post fails", { reply, eventStatus: (home, attempt) => (home === "h4" && attempt === 1 ? 503 : 200) });
    await send.click();
    const untold = dialog.locator("[data-send-untold]");
    await untold.waitFor();
    check("a failed post shows a plain note that names the home",
      (await untold.getByRole("alert").innerText()).trim() === "The message to Maple Row duplex went, but the agent could not be told. Don't send it again: tell the agent again.", await untold.innerText());
    check("a failed post does not hide the result of the send",
      (await status()) === "Sent 3 messages." && (await lines()).every((l) => l[1] === "sent" && l[2] === "Sent"), `${await status()} ${JSON.stringify(await lines())}`);
    check("the other listings were still told", same(posts.map((x) => [x.body.homeKey, x.status]), [["h3", 200], ["h4", 503], ["h5", 200]]), JSON.stringify(posts.map((x) => [x.body.homeKey, x.status])));
    check("a listing the extension sent has no I sent it button", same(await buttons(), ["Tell the agent again", "Close"]), JSON.stringify(await buttons()));
    await dialog.screenshot({ path: `${OUT}/untold.png` });
    await untold.getByRole("button", { name: "Tell the agent again" }).click();
    await untold.waitFor({ state: "detached" });
    await p.waitForTimeout(200);
    check("telling the agent again posts only the home that failed, and hands nothing to the extension again",
      same(posts.map((x) => x.body.homeKey), ["h3", "h4", "h5", "h4"]) && same(posts[3].body, EVENT("h4")) && (await handed()).length === 1, JSON.stringify(posts.map((x) => x.body.homeKey)));
    check("after that the note is gone and the result still stands", (await status()) === "Sent 3 messages.");
    await ctx.close();
  }

  // ---------- "I sent it", and the post fails: the same note, and the person can try again ----------
  {
    const { ctx, p, dialog, log, posts, send, handed, lines, buttons, status, item, iSentIt, reloaded } = await open("I sent it fails", { reply: FILLED_ONLY, eventStatus: (home, attempt) => (home === "h5" && attempt === 1 ? 503 : 200) });
    await send.click();
    await dialog.getByRole("button", { name: "Close" }).waitFor();
    await iSentIt("Willow Bend house").click();
    const untold = dialog.locator("[data-send-untold]");
    await untold.waitFor();
    check("I sent it, post failed: the same plain note, naming the home",
      (await untold.getByRole("alert").innerText()).trim() === "The message to Willow Bend house went, but the agent could not be told. Don't send it again: tell the agent again.", await untold.innerText());
    check("I sent it, post failed: the listing is not shown as recorded",
      same((await lines())[2], ["Willow Bend house", "untold", "Not recorded yet"]) && same(posts.map((x) => [x.body.homeKey, x.status]), [["h5", 503]]), JSON.stringify(await lines()));
    check("I sent it, post failed: trying again is the note's button, and the other listings keep theirs",
      same(await buttons(), ["I sent it: Lakeside cottage", "I sent it: Maple Row duplex", "Tell the agent again", "Close"]), JSON.stringify(await buttons()));
    const before = log.length;
    await untold.getByRole("button", { name: "Tell the agent again" }).click();
    await item("Willow Bend house").locator('[data-send-result="recorded"]').waitFor();
    await untold.waitFor({ state: "detached" });
    await reloaded(before);
    await p.waitForTimeout(300);
    check("trying again records it: one more post for that home, and the note goes",
      same(posts.map((x) => [x.body.homeKey, x.status]), [["h5", 503], ["h5", 200]]) && same(posts[1].body, EVENT("h5")) && same((await lines())[2], ["Willow Bend house", "recorded", "Recorded as sent"]),
      JSON.stringify(posts.map((x) => [x.body.homeKey, x.status])));
    check("once recorded it cannot be pressed again, and the panel reloads",
      same(await buttons(), ["I sent it: Lakeside cottage", "I sent it: Maple Row duplex", "Close"]) && log.slice(before).lastIndexOf("cockpit") > log.slice(before).lastIndexOf("event:h5"), `${JSON.stringify(await buttons())} ${log.slice(before).join(" ")}`);
    check("nothing was handed to the extension for any of this", (await handed()).length === 1 && (await status()) === WAITING);
    await ctx.close();
  }

  // ---------- the extension refuses the batch, or does not answer ----------
  {
    const { ctx, p, dialog, posts, send, status, lines, buttons } = await open("refused", { reply: { ok: false, error: "A batch can hold at most 10 messages.", results: [{ homeId: "h3", filled: true, sent: true }] } });
    await send.click();
    await dialog.getByText("A batch can hold at most 10 messages.").waitFor();
    await p.waitForTimeout(300);
    check("a refused batch shows the extension's reason and tells the agent nothing",
      (await status()) === "A batch can hold at most 10 messages." && posts.length === 0 && (await lines()).every((l) => l[1] === null), JSON.stringify(posts));
    check("a refused batch opened nothing, so there is nothing to say I sent it for", same(await buttons(), ["Cancel", "Send 3 messages"]), JSON.stringify(await buttons()));
    await ctx.close();
  }
  {
    const { ctx, p, dialog, posts, send, status } = await open("silent", { reply: "silent" });
    await send.click();
    await dialog.getByText("The Nova Havens extension didn't answer.").waitFor();
    await p.waitForTimeout(300);
    check("an extension that does not answer is said plainly, and the agent is told nothing", (await status()) === "The Nova Havens extension didn't answer." && posts.length === 0);
    await ctx.close();
  }
}

await browser.close();
if (errors.length) console.log("page errors:\n" + errors.join("\n"));
if (failures.length || errors.length) {
  console.log(`\n${failures.length} failed, ${errors.length} page errors`);
  process.exit(1);
}
console.log("\nall passed");
