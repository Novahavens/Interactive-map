// Send all in the cockpit, inside the real map (feature `cockpit`), with a stand-in for the browser extension:
// one tap hands the batch over; for every listing the extension reports as sent the agent is told through
// POST /api/claim/:id/agent/event, then the panel reloads; a failed post shows a plain note and the result of the
// send stays shown. Every route is mocked with fictional data, no extension is installed, and nothing is sent.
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
const BATCH_ID = `${CLAIM}:h3,h4,h5`;
const health = { ...HEALTH_OFF, features: { ...FEATURES_OFF, cockpit: true } };
const EVENT = (homeKey) => ({ type: "person_action", homeKey, action: "site_message_sent", by: "Tester" });

const browser = await chromium.launch(CHROME ? { executablePath: CHROME } : {});

/**
 * Opens the claim in the map. `reply` is what the stand-in extension answers ("silent": it never answers a value);
 * `extension: false` leaves the page without one; `eventStatus(homeKey, attempt)` is what the event route returns.
 */
async function open(name, { reply = null, extension = true, eventStatus = () => 200 } = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const log = [];       // what happened, in order: "cockpit" reads, "event:<home>" posts
  const posts = [];     // { claim, body, status }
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
        setTimeout(() => cb(reply === "silent" ? undefined : reply), 30);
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
    else r.fulfill({ status, json: { error: "The claims agent is switched off", code: "off" } });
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
  const lines = () => dialog.locator("li").evaluateAll((els) => els.map((e) => [e.children[0].textContent.trim(), e.querySelector("[data-send-result]")?.getAttribute("data-send-result") ?? null, e.querySelector("[data-send-result]")?.textContent.trim() ?? null]));
  const status = async () => ((await dialog.locator('[role="status"]').count()) ? (await dialog.locator('[role="status"]').innerText()).trim() : null);
  return { ctx, p, block, dialog, log, posts, handed, lines, status, send: dialog.getByRole("button", { name: "Send 3 messages" }) };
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
const probe = await open("probe", { reply: { ok: true, batchId: BATCH_ID, results: [] } });
const built = !(await probe.send.isDisabled());
await probe.ctx.close();

if (!built) {
  const required = Boolean(process.env.NEXT_PUBLIC_NH_EXTENSION_ID);
  console.log(`${required ? "FAIL" : "SKIP"}  the server was started without NEXT_PUBLIC_NH_EXTENSION_ID, so the Send all checks below did not run`);
  if (required) failures.push("the server has no extension id built in");
} else {
  // ---------- two of three sent ----------
  {
    const reply = { ok: true, batchId: BATCH_ID, results: [
      { homeId: "h3", filled: true, sent: true },
      { homeId: "h4", filled: true, sent: false, error: "The Send button was not found." },
      { homeId: "h5", filled: true, sent: true },
      { homeId: "h1", filled: true, sent: true },          // not in the batch: never reported
    ] };
    const { ctx, p, dialog, log, posts, send, handed, lines, status } = await open("sent", { reply });
    const before = log.length;
    await send.click();
    await dialog.getByRole("button", { name: "Close" }).waitFor();
    await until(() => log.slice(before).includes("event:h5") && log.lastIndexOf("cockpit") > log.lastIndexOf("event:h5"));
    await p.waitForTimeout(300); // long enough for a post too many to show up
    const h = await handed();
    check("one tap hands the extension one batch: its id, the three listings with their drafts, and tapped",
      h.length === 1 && h[0].id.length > 0 && same(h[0].msg, { type: "send-batch", batchId: BATCH_ID, items: ITEMS, tapped: true }), JSON.stringify(h).slice(0, 300));
    check("the agent is told once for each sent listing, and only those",
      same(posts.map((x) => [x.method, x.claim, x.body]), [["POST", CLAIM, EVENT("h3")], ["POST", CLAIM, EVENT("h5")]]), JSON.stringify(posts));
    // (The panel also reads on its own every 30 seconds, so only the order is checked: a read after the last post.)
    const after = log.slice(before);
    check("then the panel reloads, after the agent was told",
      same(after.filter((x) => x.startsWith("event:")), ["event:h3", "event:h5"]) && after.lastIndexOf("cockpit") > after.lastIndexOf("event:h5"), after.join(" "));
    check("the result of the send is shown", (await status()) === "Sent 2 of 3. The rest are open in tabs for you to finish.", String(await status()));
    check("each listing says what came of it",
      same(await lines(), [["Lakeside cottage", "sent", "Sent"], ["Maple Row duplex", "open", "The Send button was not found."], ["Willow Bend house", "sent", "Sent"]]), JSON.stringify(await lines()));
    check("no note about the agent when every post went through", (await dialog.locator("[data-send-untold]").count()) === 0);
    await dialog.screenshot({ path: `${OUT}/sent.png` });
    await ctx.close();
  }

  // ---------- the extension's own send setting is off: boxes filled, nothing sent ----------
  {
    const reply = { ok: true, batchId: BATCH_ID, results: ITEMS.map((i) => ({ homeId: i.homeId, filled: true, sent: false })) };
    const { ctx, p, dialog, log, posts, send, lines, status } = await open("filled only", { reply });
    const before = log.length;
    await send.click();
    await dialog.getByRole("button", { name: "Close" }).waitFor();
    await until(() => log.slice(before).includes("cockpit"));
    await p.waitForTimeout(300);
    check("nothing sent: the agent is told nothing", posts.length === 0, JSON.stringify(posts));
    check("nothing sent: the note says so and each listing waits for the person",
      (await status()) === "Sent 0 of 3. The rest are open in tabs for you to finish." && (await lines()).every((l) => l[1] === "open" && l[2] === "Filled in. Press Send in its tab."), JSON.stringify(await lines()));
    check("nothing sent: the panel still reloads", log.slice(before).includes("cockpit"), log.slice(before).join(" "));
    await ctx.close();
  }

  // ---------- a post fails: a plain note, the send result stays, and telling again does not send again ----------
  {
    const reply = { ok: true, batchId: BATCH_ID, results: [{ homeId: "h3", filled: true, sent: true }, { homeId: "h4", filled: true, sent: true }, { homeId: "h5", filled: true, sent: true }] };
    // The first try for Maple Row duplex is refused (as when the agent's route is switched off); the second goes through.
    const { ctx, p, dialog, posts, send, handed, lines, status } = await open("post fails", { reply, eventStatus: (home, attempt) => (home === "h4" && attempt === 1 ? 404 : 200) });
    await send.click();
    const untold = dialog.locator("[data-send-untold]");
    await untold.waitFor();
    check("a failed post shows a plain note that names the home",
      (await untold.getByRole("alert").innerText()).trim() === "The message to Maple Row duplex went, but the agent could not be told. Don't send it again: tell the agent again.", await untold.innerText());
    check("a failed post does not hide the result of the send",
      (await status()) === "Sent 3 messages." && (await lines()).every((l) => l[1] === "sent" && l[2] === "Sent"), `${await status()} ${JSON.stringify(await lines())}`);
    check("the other listings were still told", same(posts.map((x) => [x.body.homeKey, x.status]), [["h3", 200], ["h4", 404], ["h5", 200]]), JSON.stringify(posts.map((x) => [x.body.homeKey, x.status])));
    await dialog.screenshot({ path: `${OUT}/untold.png` });
    await untold.getByRole("button", { name: "Tell the agent again" }).click();
    await untold.waitFor({ state: "detached" });
    await p.waitForTimeout(200);
    check("telling the agent again posts only the home that failed, and hands nothing to the extension again",
      same(posts.map((x) => x.body.homeKey), ["h3", "h4", "h5", "h4"]) && same(posts[3].body, EVENT("h4")) && (await handed()).length === 1, JSON.stringify(posts.map((x) => x.body.homeKey)));
    check("after that the note is gone and the result still stands", (await status()) === "Sent 3 messages.");
    await ctx.close();
  }

  // ---------- the extension refuses the batch, or does not answer ----------
  {
    const { ctx, p, dialog, posts, send, status, lines } = await open("refused", { reply: { ok: false, error: "A batch can hold at most 10 messages.", batchId: BATCH_ID, results: [{ homeId: "h3", filled: true, sent: true }] } });
    await send.click();
    await dialog.getByText("A batch can hold at most 10 messages.").waitFor();
    await p.waitForTimeout(300);
    check("a refused batch shows the extension's reason and tells the agent nothing",
      (await status()) === "A batch can hold at most 10 messages." && posts.length === 0 && (await lines()).every((l) => l[1] === null), JSON.stringify(posts));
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
