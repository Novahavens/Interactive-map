// The hands-off cockpit inside the real map (feature `cockpit`): the claims drawer marks claims whose search is
// off and offers "turn on for all"; an open claim shows the "Search furnished homes" switch first and, under it,
// the agent's work on the claim. With the feature off, none of it is drawn and none of its routes are called.
// Every read is mocked with fictional data, so it needs no keys and writes nothing.
//
//   BASE=http://localhost:3100 node tests/browser/cockpit-in-map.mjs [screenshot-dir]
import fs from "node:fs";
import { createRequire } from "node:module";
import { HEALTH_OFF, FEATURES_OFF } from "../fixtures/map-agent.mjs";

const BASE = process.env.BASE ?? "http://localhost:3100";
const OUT = process.argv[2] ?? "test-results/cockpit-in-map";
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

// ---------- fixtures (fictional) ----------
const LOSS = { lat: 36.0865, lng: -95.8593, address: "100 Demo Street, Tulsa, OK 74133, USA" };
const needs = { adults: 2, children: 1, bedrooms: 3, bathrooms: 2, pets: 1, frv: 3000, moveIn: "2026-12-08" };
const brief = {
  status: "Working on it", group: "New Housing Request", receivedOn: "2026-12-01", moveIn: "2026-12-08", leaseMonths: 3,
  frv: 3000, adults: 2, children: 1, bedrooms: 3, bathrooms: 2, pets: 1, petDescription: "One small dog, 20 lb",
  utilityCap: 250, specialRequests: null, accountManager: "Alex Example", searcher: "Demo Searcher", coordinator: "Demo Coordinator", company: "Demo Co",
};
const ids = ["9900000201", "9900000202", "9900000203"];
const names = ["Sampleton family", "Placeholder household", "Madeup, Pat"];
const listRow = (id, i) => ({
  id, name: names[i], lossAddress: LOSS.address, lat: LOSS.lat, lng: LOSS.lng, needs, createdAt: "2026-12-01T15:00:00Z",
  status: "Working on it", attachedCount: 0, group: "New Housing Request", isTest: false, accountManager: "Alex Example",
});
const CLAIMS = ids.map(listRow);
const claimOf = (id) => ({ id, name: names[ids.indexOf(id)], loss: LOSS, needs, attached: [], attachedPins: [], brief });
const COCKPIT = {
  enabled: true, found: true, source: "nearsite", searcher: "Alex (example)", stage: "outreach", approvals: {},
  homes: [
    { homeKey: "h1", title: "14 Sample Court", source: "internal", status: "verified", listingUrl: null, hasPhone: true, lookupDone: false, draft: null, siteMessageSent: false },
    { homeKey: "h2", title: "2207 Example Way", source: "zillow", status: "messaged", listingUrl: "https://www.zillow.com/homedetails/000002", hasPhone: true, lookupDone: false, draft: null, siteMessageSent: false },
  ],
  comms: [{ at: "2026-12-01T09:06:00Z", homeKey: null, channel: "system", direction: "none", actor: "agent", summary: "Assigned 2 home(s) to Alex (example)", body: null }],
};
const health = (...on) => ({ ...HEALTH_OFF, features: { ...FEATURES_OFF, ...Object.fromEntries(on.map((k) => [k, true])) } });

const browser = await chromium.launch(CHROME ? { executablePath: CHROME } : {});

async function open({ cockpit, w = 1440, h = 900, theme = "light" }) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h } });
  // 9900000202 starts with its search on; the other two start off.
  const rows = new Map([["9900000202", { on: true, by: "Sam Sample", at: "2026-12-01T15:05:00Z" }]]);
  const row = (id) => rows.get(id) ?? { on: false, by: null, at: null };
  const calls = { cockpit: 0, one: 0, list: 0, posts: [] };
  await ctx.addInitScript((t) => {
    try {
      localStorage.setItem("nh-theme", t);
      localStorage.setItem("nh-reporter-name", "Tester");
    } catch {}
  }, theme);
  await ctx.route("**/api/health", (r) => r.fulfill({ json: cockpit ? health("cockpit") : health() }));
  await ctx.route("**/api/claims/active**", (r) => r.fulfill({ json: { claims: CLAIMS, count: CLAIMS.length } }));
  await ctx.route("**/api/properties?**", (r) => r.fulfill({ json: { pins: [], coverage: { mappable: 0, unmapped: 0 } } }));
  await ctx.route(/\/api\/claim\/(\d+)$/, (r) => r.fulfill({ json: claimOf(/claim\/(\d+)$/.exec(r.request().url())[1]) }));
  await ctx.route(/\/api\/claim\/(\d+)\/cockpit$/, (r) => {
    calls.cockpit++;
    const id = /claim\/(\d+)\//.exec(r.request().url())[1];
    // The agent only has the first claim; for the others the panel has nothing to draw.
    r.fulfill({ json: id === ids[0] ? COCKPIT : { ...COCKPIT, found: false, homes: [], comms: [] } });
  });
  await ctx.route(/\/api\/claim\/(\d+)\/search-switch$/, (r) => {
    calls.one++;
    const req = r.request();
    const id = /claim\/(\d+)\//.exec(req.url())[1];
    if (req.method() === "POST") {
      const body = JSON.parse(req.postData() ?? "{}");
      calls.posts.push({ id, ...body });
      rows.set(id, { on: body.on === true, by: body.by || null, at: "2026-12-02T10:00:00Z" });
    }
    r.fulfill({ json: { enabled: true, ...row(id) } });
  });
  await ctx.route(/\/api\/claims\/search-switch(\?.*)?$/, (r) => {
    calls.list++;
    const req = r.request();
    const body = req.method() === "POST" ? JSON.parse(req.postData() ?? "{}") : null;
    const asked = body ? body.ids : (new URL(req.url()).searchParams.get("ids") ?? "").split(",").filter(Boolean);
    if (body) {
      calls.posts.push({ ids: asked, on: body.on, by: body.by });
      for (const id of asked) rows.set(id, { on: body.on === true, by: body.by || null, at: "2026-12-02T10:00:00Z" });
    }
    r.fulfill({ json: { enabled: true, claims: Object.fromEntries(asked.map((id) => [id, row(id)])) } });
  });
  const p = await ctx.newPage();
  // Google Maps is not part of this check (there is no key here): only the page's own errors count.
  p.on("pageerror", (e) => !/google|maps/i.test(String(e)) && errors.push(`${cockpit ? "on" : "off"}: ${e}`));
  return { ctx, p, calls };
}

async function openDrawer(p) {
  const drawer = p.locator('[data-slot="sheet-content"]');
  // A press can land before the page is live: press until the drawer opens (a press on its scrim is harmless).
  for (let i = 0; i < 10 && !(await drawer.count()); i++) {
    await p.getByRole("button", { name: "Active claims" }).click({ timeout: 2000 }).catch(() => {});
    await drawer.waitFor({ timeout: 2000 }).catch(() => {});
  }
  return drawer;
}

// ---------- feature off: nothing new is drawn and nothing new is asked ----------
{
  const { ctx, p, calls } = await open({ cockpit: false });
  await p.goto(`${BASE}/?claimId=${ids[0]}`, { waitUntil: "networkidle" });
  const drawer = await openDrawer(p);
  await drawer.getByText(names[0]).first().waitFor();
  check("off: no search switch, no cockpit, no badge and no bulk control",
    (await p.locator("[data-cockpit], [data-search-switch], [data-search-switch-badge], [data-search-switch-bulk]").count()) === 0);
  check("off: none of the cockpit routes were called", calls.cockpit + calls.one + calls.list === 0, JSON.stringify(calls));
  await ctx.close();
}

// ---------- feature on ----------
for (const theme of ["light", "dark"]) {
  const { ctx, p, calls } = await open({ cockpit: true, theme });
  await p.goto(`${BASE}/`, { waitUntil: "networkidle" });
  const drawer = await openDrawer(p);
  await drawer.getByText(names[0]).first().waitFor();
  const badges = drawer.locator("[data-search-switch-badge]");
  await badges.first().waitFor();
  const bulk = drawer.locator("[data-search-switch-bulk]");
  if (theme === "light") {
    check("drawer: the two claims whose search is off carry the badge; the one that is on does not", (await badges.count()) === 2, String(await badges.count()));
    check("drawer: the bulk control offers the two claims", /2 claims/.test(await bulk.innerText()), await bulk.innerText());
  }
  await p.screenshot({ path: `${OUT}/drawer-${theme}.png` });

  // Open the first claim: the switch stands first under the brief, then the agent's work.
  await drawer.getByText(names[0]).first().click();
  const block = p.locator("[data-cockpit]:visible").first();
  await block.waitFor();
  const sw = block.locator("[data-search-switch]");
  await block.locator('[data-search-switch="off"]').waitFor();
  await block.getByLabel("Agent work on this claim").waitFor();
  if (theme === "light") {
    const order = await block.evaluate((el) => {
      const s = el.querySelector("[data-search-switch]"), c = el.querySelector('section[aria-label="Agent work on this claim"]');
      return s && c ? s.getBoundingClientRect().top < c.getBoundingClientRect().top : false;
    });
    check("open claim: the search switch comes before the agent's work", order);
    check("open claim: the agent's two homes are listed", (await block.getByLabel("Assigned homes").locator("li").count()) === 2);
    await block.getByRole("switch").click();
    const confirm = block.locator("[data-search-switch-confirm]");
    await confirm.waitFor();
    check("turning on asks once before anything starts", calls.posts.length === 0 && (await sw.getAttribute("data-search-switch")) === "off");
    await confirm.getByRole("button", { name: "Start" }).click();
    await block.locator('[data-search-switch="on"]').waitFor();
    check("Start turns the search on for this claim, under the name on the device",
      calls.posts.length === 1 && calls.posts[0].id === ids[0] && calls.posts[0].on === true && calls.posts[0].by === "Tester", JSON.stringify(calls.posts));
  }
  await block.scrollIntoViewIfNeeded();
  await p.screenshot({ path: `${OUT}/claim-${theme}.png` });

  // A claim the agent does not have yet: the switch still shows, the panel draws nothing.
  if (theme === "light") {
    const d2 = await openDrawer(p);
    await d2.getByText(names[2]).first().click();
    const b2 = p.locator("[data-cockpit]:visible").first();
    await b2.locator('[data-search-switch="off"]').waitFor();
    check("a claim the agent has not picked up: the switch shows and the work panel is empty",
      (await b2.locator('section[aria-label="Agent work on this claim"]').count()) === 0);
  }
  await ctx.close();
}

// ---------- phone width ----------
{
  const { ctx, p } = await open({ cockpit: true, w: 360, h: 780 });
  await p.goto(`${BASE}/?claimId=${ids[0]}`, { waitUntil: "networkidle" });
  const overflow = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  check("360 px: the page does not scroll sideways", overflow <= 0, String(overflow));
  await p.screenshot({ path: `${OUT}/claim-360.png` });
  await ctx.close();
}

await browser.close();
if (errors.length) console.log("page errors:\n" + errors.join("\n"));
if (failures.length || errors.length) {
  console.log(`\n${failures.length} failed, ${errors.length} page errors`);
  process.exit(1);
}
console.log("\nall passed");
