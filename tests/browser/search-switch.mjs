// "Search furnished homes" switch on the dev preview page /dev/search-switch: turning on asks once and Start turns
// it on, Cancel and Escape leave it off, turning off is immediate, the keyboard does all of it, a failed save
// goes back with a plain line, and the claims list shows its badge and bulk control. The exact requests are
// checked. Both routes are mocked; nothing is written anywhere.
//
//   BASE=http://localhost:3141 node tests/browser/search-switch.mjs [screenshot-dir]
import fs from "node:fs";
import { createRequire } from "node:module";

const BASE = process.env.BASE ?? "http://localhost:3141";
const OUT = process.argv[2] ?? "test-results/search-switch";
const require = createRequire(import.meta.url);
const { chromium } = await import("playwright").catch(() => require(process.env.PW ?? "/opt/node-tools/node_modules/playwright"));
fs.mkdirSync(OUT, { recursive: true });

const failures = [];
const errors = [];
const check = (name, ok, extra = "") => {
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? "  " + extra : ""}`);
  if (!ok) failures.push(name);
};

const NAME = "Dana Whitfield";
const OFF_LINE = "Nothing is searched and no landlord is contacted until this is on.";
const ON_LINE = "The agent stops before submitting. William approves first.";
const ASK = "Start the search and landlord texts for this claim?";
const LIST_IDS = ["9900000201", "9900000202", "9900000203", "9900000204"];

const browser = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME } : {});

async function open(name, { w = 1280, h = 1500, theme = "light", reporter = NAME, touch = false, net = true } = {}) {
  const ctx = await browser.newContext({
    viewport: { width: w, height: h },
    timezoneId: "America/Chicago",
    deviceScaleFactor: 2,
    ...(touch ? { hasTouch: true, isMobile: true } : {}),
  });
  await ctx.addInitScript(
    ({ t, r }) => {
      try {
        localStorage.setItem("nh-theme", t);
        if (r) localStorage.setItem("nh-reporter-name", r);
        else localStorage.removeItem("nh-reporter-name");
      } catch {}
    },
    { t: theme, r: reporter },
  );
  // What the two routes would answer, kept per page.
  const rows = new Map([
    ["9900000102", { on: true, by: NAME, at: "2026-12-02T14:04:00Z" }],
    ["9900000203", { on: true, by: "Theo Brandt", at: "2026-12-01T15:30:00Z" }],
  ]);
  const row = (id) => rows.get(id) ?? { on: false, by: null, at: null };
  const set = (id, on, by) => {
    if (row(id).on !== on) rows.set(id, { on, by: by || null, at: new Date().toISOString() });
  };
  const requests = [];
  const posts = {};
  await ctx.route(/\/api\/claim\/(\d+)\/search-switch$/, async (route) => {
    const req = route.request();
    const id = /claim\/(\d+)\//.exec(req.url())[1];
    const method = req.method();
    requests.push({ id, method, path: new URL(req.url()).pathname, body: req.postData(), type: req.headers()["content-type"] ?? null });
    if (id === "9900000104") return route.fulfill({ json: { enabled: false, on: false, by: null, at: null } });
    if (id === "9900000105") return route.fulfill({ status: 502, json: { error: "Database query failed", code: "db_error" } });
    if (method === "POST") {
      posts[id] = (posts[id] ?? 0) + 1;
      await new Promise((r) => setTimeout(r, 900)); // long enough to see the change before the answer
      if (id === "9900000103") {
        return posts[id] === 1
          ? route.fulfill({ status: 502, json: { error: "Database query failed", code: "db_error" } })
          : route.fulfill({ status: 429, json: { error: "Too many changes in a few minutes. Try again shortly", code: "rate_limited" } });
      }
      const body = JSON.parse(req.postData() ?? "{}");
      set(id, body.on === true, body.by);
    }
    return route.fulfill({ json: { enabled: true, ...row(id) } });
  });
  await ctx.route(/\/api\/claims\/search-switch(\?.*)?$/, async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const method = req.method();
    requests.push({ id: "list", method, path: url.pathname, search: url.search, body: req.postData(), type: req.headers()["content-type"] ?? null });
    const body = method === "POST" ? JSON.parse(req.postData() ?? "{}") : null;
    const ids = body ? body.ids : (url.searchParams.get("ids") ?? "").split(",").filter(Boolean);
    if (body) {
      await new Promise((r) => setTimeout(r, 400));
      for (const id of ids) set(id, body.on === true, body.by);
    }
    return route.fulfill({ json: { enabled: true, claims: Object.fromEntries(ids.map((id) => [id, row(id)])) } });
  });
  const p = await ctx.newPage();
  p.on("pageerror", (e) => errors.push(`${name}: ${e}`));
  p.on("console", (m) => {
    if (m.type() === "error" && !/Failed to load resource|favicon|net::ERR/i.test(m.text())) errors.push(`${name}: ${m.text()}`);
  });
  await p.goto(`${BASE}/dev/search-switch${net ? "?net=1" : ""}`, { waitUntil: "networkidle" });
  await p.locator('[data-case="live-off"] [data-search-switch="off"]').waitFor();
  await p.locator('[data-case="live-on"] [data-search-switch="on"]').waitFor();
  const c = (id) => p.locator(`[data-case="${id}"]`);
  return { ctx, p, c, requests, posts };
}

const text = async (loc) => (await loc.innerText()).replace(/\s+/g, " ").trim();
const sw = (card) => card.getByRole("switch", { name: "Search furnished homes" });
const checked = (card) => sw(card).getAttribute("aria-checked");
const focused = (loc) => loc.evaluate((e) => e === document.activeElement);
const of = (requests, id, method) => requests.filter((r) => r.id === id && r.method === method);
const line = (card) => card.locator("[data-search-switch-line]");
const status = (card) => card.locator("[data-search-switch-status]");
const confirm = (card) => card.locator("[data-search-switch-confirm]");
const TURNED_ON = /^On · turned on by Dana Whitfield, [A-Z][a-z]{2} \d{1,2}, \d{1,2}:\d{2} [AP]M$/;

// ---------- desktop, light: pointer ----------
{
  const { ctx, p, c, requests } = await open("desktop");

  // On mount: one read per live switch (React's dev StrictMode mounts twice, so "once" is "at most twice"), no change.
  const gets = requests.filter((r) => r.method === "GET" && r.id !== "list");
  const perId = Object.values(Object.groupBy(gets, (r) => r.id)).map((g) => g.length);
  check("on mount each switch reads GET /api/claim/:id/search-switch", perId.length === 5 && perId.every((n) => n >= 1 && n <= 2) && gets.every((r) => r.path === `/api/claim/${r.id}/search-switch` && r.body === null), JSON.stringify(perId));
  check("nothing is changed before a person presses", requests.every((r) => r.method !== "POST"));
  check("sample state (initial) reads nothing", !requests.some((r) => r.id === "9900000106"));

  // Off
  const off = c("live-off");
  check("off: a real switch, named by its label, not checked", (await sw(off).count()) === 1 && (await checked(off)) === "false" && (await sw(off).evaluate((e) => e.tagName)) === "BUTTON");
  check("off: one plain line", (await text(line(off))) === OFF_LINE && (await status(off).count()) === 0, await text(off));
  await off.screenshot({ path: `${OUT}/off.png` });

  // Flip on: it asks first, inline.
  await sw(off).click();
  await confirm(off).waitFor();
  check("turning on asks once, inline: the question, Start and Cancel", (await text(confirm(off).locator("p"))) === ASK
    && (await confirm(off).getByRole("button").allInnerTexts()).join("|") === "Start|Cancel", await text(confirm(off)));
  check("asking changes nothing yet", (await checked(off)) === "false" && of(requests, "9900000101", "POST").length === 0);
  check("the question is a labelled group and has the focus", (await confirm(off).getAttribute("role")) === "group"
    && (await p.locator(`[id="${await confirm(off).getAttribute("aria-labelledby")}"]`).innerText()) === ASK && (await focused(confirm(off))));
  await off.screenshot({ path: `${OUT}/confirm.png` });

  // Cancel
  await confirm(off).getByRole("button", { name: "Cancel" }).click();
  check("Cancel: the question goes, nothing is sent, still off, focus back on the switch", (await confirm(off).count()) === 0 && (await checked(off)) === "false"
    && of(requests, "9900000101", "POST").length === 0 && (await focused(sw(off))));

  // Start
  await sw(off).click();
  await confirm(off).getByRole("button", { name: "Start" }).click();
  check("Start: on at once, before the save answers", (await checked(off)) === "true" && (await off.locator("[data-phase]").getAttribute("data-phase")) === "saving"
    && (await sw(off).getAttribute("aria-disabled")) === "true" && (await confirm(off).count()) === 0);
  await off.locator('[data-phase="idle"][data-search-switch="on"]').waitFor();
  const post = of(requests, "9900000101", "POST");
  check("exact request: one POST /api/claim/9900000101/search-switch { on: true, by: the remembered name }", post.length === 1
    && post[0].path === "/api/claim/9900000101/search-switch" && post[0].body === JSON.stringify({ on: true, by: NAME }) && /application\/json/.test(post[0].type ?? ""), JSON.stringify(post));
  check("on: who turned it on and when", TURNED_ON.test(await text(status(off))), await text(status(off)));
  check("on: the agent stops before submitting and William approves first", (await text(line(off))) === ON_LINE);
  check("on: checked, usable again, focus on the switch", (await checked(off)) === "true" && (await sw(off).getAttribute("aria-disabled")) === null && (await focused(sw(off))));
  check("onChange was told the saved state", (await p.getByTestId("log").innerText()).includes("9900000101 on by Dana Whitfield"));
  await off.screenshot({ path: `${OUT}/on.png` });

  // Flip off: immediate, no question.
  await sw(off).click();
  check("turning off is immediate: no question, off at once", (await confirm(off).count()) === 0 && (await checked(off)) === "false");
  await off.locator('[data-phase="idle"][data-search-switch="off"]').waitFor();
  const offPost = of(requests, "9900000101", "POST");
  check("exact request: POST { on: false, by }", offPost.length === 2 && offPost[1].body === JSON.stringify({ on: false, by: NAME }), JSON.stringify(offPost[1]));
  check("off again: says who turned it off, then the plain line", /^Turned off by Dana Whitfield, .+ [AP]M\. Nothing is searched and no landlord is contacted until this is on\.$/.test(await text(line(off))), await text(line(off)));

  // The label is part of the target.
  await off.locator("label").click();
  check("pressing the label presses the switch", (await confirm(off).count()) === 1);
  await sw(off).click();
  check("pressing the switch again closes the question", (await confirm(off).count()) === 0 && of(requests, "9900000101", "POST").length === 2);

  // An on claim reads with the time in the device's zone.
  const on = c("live-on");
  check("a claim that is on: checked, with name and time", (await checked(on)) === "true" && (await text(status(on))) === "On · turned on by Dana Whitfield, Dec 2, 8:04 AM", await text(status(on)));

  // A save that fails goes back, with a plain line.
  const bad = c("live-never-saves");
  await sw(bad).click();
  await confirm(bad).getByRole("button", { name: "Start" }).click();
  check("failed save: shown on while it saves", (await checked(bad)) === "true");
  await bad.locator("[data-search-switch-error]").waitFor();
  const err = bad.locator("[data-search-switch-error]");
  check("failed save: back to off, with a plain line", (await checked(bad)) === "false" && (await text(err)) === "Could not save. Nothing changed. Try again."
    && (await err.getAttribute("role")) === "alert" && (await text(line(bad))) === OFF_LINE, await text(bad));
  await bad.screenshot({ path: `${OUT}/save-failed.png` });
  await sw(bad).click();
  check("pressing again clears the error line", (await bad.locator("[data-search-switch-error]").count()) === 0);
  await confirm(bad).getByRole("button", { name: "Start" }).click();
  await bad.locator("[data-search-switch-error]").waitFor();
  check("too many changes (429): its own plain line, still off", (await text(bad.locator("[data-search-switch-error]"))) === "Too many changes in a few minutes. Try again shortly." && (await checked(bad)) === "false");

  // Feature off, and a claim that cannot be read.
  const dis = c("live-feature-off");
  check("feature off: disabled with a short note", (await sw(dis).getAttribute("aria-disabled")) === "true" && (await text(dis.locator("[data-search-switch-why]"))) === "Not set up yet." && (await line(dis).count()) === 0);
  await sw(dis).click({ force: true });
  await sw(dis).press("Enter");
  check("feature off: pressing it asks nothing and sends nothing", (await confirm(dis).count()) === 0 && of(requests, "9900000104", "POST").length === 0);
  const gone = c("live-cannot-load");
  check("cannot be read: disabled, says so", (await sw(gone).getAttribute("aria-disabled")) === "true" && (await text(gone.locator("[data-search-switch-why]"))) === "Could not load this. Refresh to try again.");

  // Sample state never calls the API.
  const sample = c("live-sample");
  await sw(sample).click();
  check("sample state: a press changes what is drawn and calls nothing", (await checked(sample)) === "false" && !requests.some((r) => r.id === "9900000106")
    && (await p.getByTestId("log").innerText()).includes("9900000106 off (sample)"));

  check("the fixed gallery shows off, confirm, on and saving failed", (await c("view-off").locator('[data-search-switch="off"]').count()) === 1
    && (await text(confirm(c("view-confirm")).locator("p"))) === ASK && (await checked(c("view-on"))) === "true"
    && (await text(c("view-save-failed").locator("[data-search-switch-error]"))) === "Could not save. Nothing changed. Try again.");
  await p.screenshot({ path: `${OUT}/page-light.png` });
  await ctx.close();
}

// ---------- desktop, light: keyboard only ----------
{
  const { ctx, p, c, requests } = await open("keyboard");
  const on = c("live-on");
  await sw(on).focus();
  await p.keyboard.press("Space");
  check("keyboard: Space turns an on claim off at once", (await checked(on)) === "false" && (await confirm(on).count()) === 0);
  await on.locator('[data-phase="idle"][data-search-switch="off"]').waitFor();
  check("keyboard: that sent POST { on: false }", of(requests, "9900000102", "POST").length === 1 && JSON.parse(of(requests, "9900000102", "POST")[0].body).on === false);

  await p.keyboard.press("Enter");
  await confirm(on).waitFor();
  check("keyboard: Enter on the switch asks first", (await checked(on)) === "false" && (await focused(confirm(on))) && of(requests, "9900000102", "POST").length === 1);
  await p.keyboard.press("Escape");
  check("keyboard: Escape cancels and focus goes back to the switch", (await confirm(on).count()) === 0 && (await focused(sw(on))) && (await checked(on)) === "false");

  await p.keyboard.press("Space");
  await confirm(on).waitFor();
  await p.keyboard.press("Tab");
  check("keyboard: Tab goes to Start, then Cancel", await focused(confirm(on).getByRole("button", { name: "Start" })));
  await p.keyboard.press("Tab");
  check("keyboard: …then Cancel", await focused(confirm(on).getByRole("button", { name: "Cancel" })));
  await p.keyboard.press("Shift+Tab");
  await p.keyboard.press("Enter");
  check("keyboard: Enter on Start turns it on at once", (await checked(on)) === "true");
  await on.locator('[data-phase="idle"][data-search-switch="on"]').waitFor();
  const posts = of(requests, "9900000102", "POST");
  check("keyboard: that sent POST { on: true, by }, once", posts.length === 2 && posts[1].body === JSON.stringify({ on: true, by: NAME }), JSON.stringify(posts));
  check("keyboard: focus is back on the switch, with a visible ring", (await focused(sw(on))) && (await sw(on).evaluate((e) => getComputedStyle(e).outlineStyle !== "none" && parseFloat(getComputedStyle(e).outlineWidth) >= 2)));
  await on.screenshot({ path: `${OUT}/keyboard-focus.png` });

  // A held Enter key must not walk through the question on its own.
  const off = c("live-off");
  await sw(off).focus();
  await p.keyboard.down("Enter");
  await p.keyboard.down("Enter");
  await p.keyboard.down("Enter");
  await p.keyboard.up("Enter");
  await p.waitForTimeout(300);
  check("keyboard: a held Enter never starts the search by itself", of(requests, "9900000101", "POST").length === 0 && (await checked(off)) === "false");
  await ctx.close();
}

// ---------- claims list: badge and bulk control ----------
{
  const { ctx, p, c, requests } = await open("list");
  const list = c("list");
  await list.locator("[data-search-switch-badge]").first().waitFor();
  const read = of(requests, "list", "GET");
  check("the list reads GET /api/claims/search-switch?ids=…, every id in one request", read.length >= 1 && read.length <= 2 && read.every((r) => r.search === `?ids=${LIST_IDS.join(",")}`), JSON.stringify(read.map((r) => r.search)));
  const badges = async () => Object.fromEntries(await Promise.all(LIST_IDS.map(async (id) => [id, await list.locator(`[data-claim="${id}"] [data-search-switch-badge]`).allInnerTexts()])));
  check("badge: 'Search off' on the claims that are off, nothing on the one that is on", JSON.stringify(await badges()) === JSON.stringify({ 9900000201: ["Search off"], 9900000202: ["Search off"], 9900000203: [], 9900000204: ["Search off"] }), JSON.stringify(await badges()));
  const bulk = list.getByRole("button", { name: "Turn on search for 3 claims" });
  check("bulk: 'Turn on search for 3 claims'", (await bulk.count()) === 1);
  await list.screenshot({ path: `${OUT}/bulk.png` });
  await bulk.click();
  check("bulk: the same one-step question, for 3 claims", (await text(confirm(list).locator("p"))) === "Start the search and landlord texts for 3 claims?" && of(requests, "list", "POST").length === 0);
  await list.screenshot({ path: `${OUT}/bulk-confirm.png` });
  await confirm(list).getByRole("button", { name: "Cancel" }).click();
  check("bulk: Cancel sends nothing", (await confirm(list).count()) === 0 && of(requests, "list", "POST").length === 0 && (await list.locator("[data-search-switch-badge]").count()) === 3);
  await bulk.click();
  await confirm(list).getByRole("button", { name: "Start" }).click();
  await list.locator("[data-search-switch-note]").waitFor();
  const post = of(requests, "list", "POST");
  check("exact request: one POST /api/claims/search-switch { ids: the three that are off, on: true, by }", post.length === 1 && post[0].path === "/api/claims/search-switch"
    && post[0].body === JSON.stringify({ ids: ["9900000201", "9900000202", "9900000204"], on: true, by: NAME }) && /application\/json/.test(post[0].type ?? ""), JSON.stringify(post));
  check("bulk: done line, no badge left, the button is gone", (await text(list.locator("[data-search-switch-note]"))) === "Search is on for 3 claims."
    && (await list.locator("[data-search-switch-badge]").count()) === 0 && (await list.getByRole("button", { name: /Turn on search/ }).count()) === 0, await text(list));
  await list.screenshot({ path: `${OUT}/bulk-done.png` });
  await ctx.close();
}

// ---------- no name on this device ----------
{
  const { ctx, p, c, requests } = await open("no-name", { reporter: "" });
  const off = c("live-off");
  check("no name: the switch is disabled with a short note", (await sw(off).getAttribute("aria-disabled")) === "true" && (await text(off.locator("[data-search-switch-why]"))) === "Add your name to turn this on.");
  await sw(off).click({ force: true });
  check("no name: pressing it asks nothing and sends nothing", (await confirm(off).count()) === 0 && requests.every((r) => r.method !== "POST"));
  const bulk = c("list").getByRole("button", { name: /Turn on search for 3 claims/ });
  await bulk.waitFor();
  await bulk.click({ force: true });
  check("no name: the bulk control is disabled too", (await bulk.getAttribute("aria-disabled")) === "true" && (await confirm(c("list")).count()) === 0 && requests.every((r) => r.method !== "POST"));
  await off.screenshot({ path: `${OUT}/no-name.png` });

  // An on claim can still be paused: stopping must never wait for a name.
  const on = c("live-on");
  check("no name: a claim that is on can still be turned off", (await sw(on).getAttribute("aria-disabled")) === null);

  await off.getByRole("button", { name: "Add your name" }).click();
  const input = off.getByLabel("Your name, as it is on Monday");
  check("no name: 'Add your name' opens one field, focused", (await input.count()) === 1 && (await focused(input)));
  await input.fill("  Theo   Brandt ");
  await p.keyboard.press("Enter");
  check("no name: saving the name enables the switch and remembers it on this device", (await sw(off).getAttribute("aria-disabled")) === null
    && (await p.evaluate(() => localStorage.getItem("nh-reporter-name"))) === "Theo Brandt" && (await off.locator("[data-search-switch-why]").count()) === 0);
  await sw(off).click();
  await confirm(off).getByRole("button", { name: "Start" }).click();
  await off.locator('[data-phase="idle"][data-search-switch="on"]').waitFor();
  check("no name: the new name goes with the change", of(requests, "9900000101", "POST")[0]?.body === JSON.stringify({ on: true, by: "Theo Brandt" }));
  await ctx.close();
}

// ---------- phone, 360 px, touch: light and dark ----------
for (const theme of ["light", "dark"]) {
  const { ctx, p, c } = await open(`phone-${theme}`, { w: 360, h: 780, theme, touch: true });
  check(`phone ${theme}: the theme is applied`, (await p.evaluate(() => document.documentElement.getAttribute("data-theme"))) === theme);
  check(`phone ${theme}: nothing is wider than 360 px`, await p.evaluate(() => {
    const main = document.querySelector("main");
    return document.documentElement.scrollWidth <= 360 && main.scrollWidth <= main.clientWidth;
  }));
  const off = c("live-off");
  await off.scrollIntoViewIfNeeded();
  const box = await sw(off).boundingBox();
  check(`phone ${theme}: the switch is a 44 px touch target`, box.width >= 44 && box.height >= 44, JSON.stringify(box));
  await off.screenshot({ path: `${OUT}/phone-off-${theme}.png` });
  await sw(off).tap();
  await confirm(off).waitFor();
  const sizes = await confirm(off).getByRole("button").evaluateAll((els) => els.map((e) => e.getBoundingClientRect().height));
  check(`phone ${theme}: Start and Cancel are 44 px tall`, sizes.length === 2 && sizes.every((hh) => hh >= 44), JSON.stringify(sizes));
  check(`phone ${theme}: the question fits`, await confirm(off).evaluate((e) => e.scrollWidth <= e.clientWidth));
  await off.screenshot({ path: `${OUT}/phone-confirm-${theme}.png` });
  await confirm(off).getByRole("button", { name: "Start" }).tap();
  await off.locator('[data-phase="idle"][data-search-switch="on"]').waitFor();
  check(`phone ${theme}: Start turns it on`, (await checked(off)) === "true" && TURNED_ON.test(await text(status(off))));
  check(`phone ${theme}: the on lines wrap inside the card`, await off.evaluate((e) => e.scrollWidth <= e.clientWidth));
  await off.screenshot({ path: `${OUT}/phone-on-${theme}.png` });
  await sw(off).tap();
  await off.locator('[data-phase="idle"][data-search-switch="off"]').waitFor();
  check(`phone ${theme}: a tap turns it off`, (await checked(off)) === "false");
  const bulkBox = await c("list").getByRole("button", { name: /Turn on search/ }).boundingBox();
  check(`phone ${theme}: the bulk button is 44 px tall`, bulkBox.height >= 44, JSON.stringify(bulkBox));
  await c("list").scrollIntoViewIfNeeded();
  await c("list").screenshot({ path: `${OUT}/phone-list-${theme}.png` });
  await p.locator("main").evaluate((e) => e.scrollTo(0, 0));
  await p.screenshot({ path: `${OUT}/phone-page-${theme}.png` });
  await ctx.close();
}

// ---------- desktop, dark ----------
{
  const { ctx, p, c } = await open("dark", { theme: "dark" });
  const off = c("live-off");
  await sw(off).click();
  await confirm(off).getByRole("button", { name: "Start" }).click();
  await off.locator('[data-phase="idle"][data-search-switch="on"]').waitFor();
  check("dark: the same switch works", (await checked(off)) === "true" && (await p.evaluate(() => document.documentElement.getAttribute("data-theme"))) === "dark");
  await off.screenshot({ path: `${OUT}/on-dark.png` });
  await c("view-confirm").screenshot({ path: `${OUT}/confirm-dark.png` });
  await p.screenshot({ path: `${OUT}/page-dark.png` });
  await ctx.close();
}

// ---------- the page's own answers (no mocks): what a person sees on /dev/search-switch ----------
{
  const { ctx, c } = await open("page-answers", { net: false });
  const off = c("live-off");
  await sw(off).click();
  await confirm(off).getByRole("button", { name: "Start" }).click();
  await off.locator('[data-phase="idle"][data-search-switch="on"]').waitFor();
  check("without mocks the page answers its own routes: Start turns it on", (await checked(off)) === "true" && TURNED_ON.test(await text(status(off))));
  const bad = c("live-never-saves");
  await sw(bad).click();
  await confirm(bad).getByRole("button", { name: "Start" }).click();
  await bad.locator("[data-search-switch-error]").waitFor();
  check("without mocks: the claim that never saves goes back to off", (await checked(bad)) === "false");
  await ctx.close();
}

await browser.close();
check("no page or console errors", errors.length === 0, errors.slice(0, 5).join(" | "));
console.log(failures.length ? `\n${failures.length} FAILED:\n - ${failures.join("\n - ")}` : "\nALL PASSED");
process.exit(failures.length ? 1 : 0);
