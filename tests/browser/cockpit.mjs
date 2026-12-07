// The hands-off claims cockpit on the dev preview page /dev/cockpit (fictional data, no requests): the logos that
// stand for Nearsite, Zillow, Furnished Finder and Quo, the names they keep for screen readers, each home's rank,
// size, distance, rate and match score (only what is known), the detail list for the selected home, "Drop this
// home" under the agent panel's own rule, and the approval panel with William as the only approver and the homes
// up for approval. Light and dark at 420 px, and 360 px. The one request the page can make (a drop) is mocked.
//
//   BASE=http://localhost:3100 node tests/browser/cockpit.mjs [screenshot-dir]
import fs from "node:fs";
import { createRequire } from "node:module";

const BASE = process.env.BASE ?? "http://localhost:3100";
const OUT = process.argv[2] ?? "test-results/cockpit";
const require = createRequire(import.meta.url);
const { chromium } = await import("playwright-core")
  .catch(() => require("playwright"))
  .catch(() => (process.env.PW_CORE ? import(process.env.PW_CORE) : Promise.reject(new Error("playwright isn't installed; set PW_CORE to playwright-core's index.mjs"))));
fs.mkdirSync(OUT, { recursive: true });

const failures = [];
const errors = [];
const check = (name, ok, extra = "") => {
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${extra ? "  " + extra : ""}`);
  if (!ok) failures.push(name);
};
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const text = async (loc) => (await loc.innerText()).replace(/\s+/g, " ").trim();
const allLoaded = (loc) => loc.evaluateAll((imgs) => imgs.length > 0 && imgs.every((i) => i.complete && i.naturalWidth > 0));

const browser = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME } : {});

async function open(name, { w = 420, h = 1100, theme = "light", query = "", eventStatus = null } = {}) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h } });
  // The only request the preview can make is a person's action for the agent. It is answered here, never by a server.
  const posts = [];
  await ctx.route("**/api/claim/*/agent/event", (r) => {
    posts.push({ url: new URL(r.request().url()).pathname, method: r.request().method(), body: JSON.parse(r.request().postData() ?? "null") });
    r.fulfill(eventStatus === 200 ? { json: { ok: true } } : { status: eventStatus ?? 404, json: { error: "off", code: "off" } });
  });
  await ctx.addInitScript((t) => {
    try {
      localStorage.setItem("nh-theme", t);
    } catch {}
  }, theme);
  const p = await ctx.newPage();
  p.on("pageerror", (e) => errors.push(`${name}: ${e}`));
  p.on("console", (m) => {
    if (m.type() === "error" && !/Failed to load resource|favicon|net::ERR/i.test(m.text())) errors.push(`${name}: ${m.text()}`);
  });
  await p.goto(`${BASE}/dev/cockpit${query}`, { waitUntil: "networkidle" });
  const cockpit = p.locator('section[aria-label="Agent work on this claim"]');
  await cockpit.waitFor();
  const home = (title) => cockpit.locator('ul[aria-label="Assigned homes"] button', { hasText: title });
  /** The detail list of the selected home, as [label, value] pairs; [] when it has none. */
  const about = () => cockpit.locator('dl[aria-label="About this home"]').evaluateAll((dls) => dls.flatMap((dl) => [...dl.querySelectorAll("dt")].map((dt) => [dt.innerText.trim(), dt.nextElementSibling.innerText.trim()])));
  return { ctx, p, cockpit, home, about, posts };
}

// ---------- 420 px, light: a Nearsite claim mid-outreach ----------
{
  const { ctx, p, cockpit, home, about, posts } = await open("light");

  // --- where each home came from, and what is known about it ---
  const z = home("2207 Example Way");
  const zLogo = z.locator('img[data-brand="zillow"]');
  check("homes: a Zillow home shows Zillow's logo, not the word", (await text(z)) === "Rank 3 2207 Example Way Texted, waiting 4 bd · 2 ba · 6.2 mi · $165/day 81 match" && (await zLogo.count()) === 1, await text(z));
  // Found by role and name: the browser's own accessible name reads the logo as the word.
  const homes = cockpit.locator('ul[aria-label="Assigned homes"]');
  check("homes: the logo is named Zillow for screen readers and on hover", (await zLogo.getAttribute("alt")) === "Zillow" && (await zLogo.getAttribute("title")) === "Zillow" && (await homes.getByRole("button", { name: "Rank 3 2207 Example Way Texted, waiting Zillow 4 bd · 2 ba · 6.2 mi · $165/day 81 match", exact: true }).count()) === 1, await homes.ariaSnapshot());
  const f = home("Cedar Ridge townhome");
  const fLogo = f.locator('img[data-brand="furnished_finder"]');
  check("homes: a Furnished Finder home shows its logo and keeps its name", (await text(f)) === "Rank 1 Cedar Ridge townhome Replied with number Furnished Finder 3 bd · 2.5 ba · 4.8 mi · $173/day 94 match" && (await fLogo.count()) === 1, await text(f));
  check("homes: beside its name the Furnished Finder logo is decoration (said once)", (await fLogo.getAttribute("alt")) === "" && (await fLogo.getAttribute("aria-hidden")) === "true" && (await homes.getByRole("button", { name: "Rank 1 Cedar Ridge townhome Replied with number Furnished Finder 3 bd · 2.5 ba · 4.8 mi · $173/day 94 match", exact: true }).count()) === 1);
  const ours = home("14 Sample Court");
  check("homes: our own home stays in words, with no logo", (await text(ours)) === "Rank 2 14 Sample Court Verified by call Our home 3 bd · 2 ba · 2.4 mi · $168/day 91 match" && (await ours.locator("[data-brand]").count()) === 0, await text(ours));
  const rows = await cockpit.locator('ul[aria-label="Assigned homes"] button').evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().height * 10) / 10));
  check("homes: every row is the same height: with a logo or with words, with facts or with none", new Set(rows).size === 1, rows.join(" "));
  const sizes = await cockpit.locator("img[data-brand]").evaluateAll((imgs) => imgs.map((i) => `${i.getBoundingClientRect().width}x${i.getBoundingClientRect().height}`));
  check("homes: every colour logo is 14 px square", sizes.length >= 6 && sizes.every((s) => s === "14x14"), [...new Set(sizes)].join(" "));

  // --- rank, the facts line and the match score ---
  const listed = await homes.locator("button").evaluateAll((els) => els.map((e) => [
    e.getAttribute("data-home"),
    e.querySelector("[data-home-rank]")?.innerText.replace(/\s+/g, " ").trim() ?? null,
    e.querySelector("[data-home-facts]")?.innerText.trim() ?? null,
    e.querySelector("[data-home-score]")?.innerText.replace(/\s+/g, " ").trim() ?? null,
  ]));
  check("homes: listed in the agent's order, each with its rank, what is known about it and its match score; a home with none shows none", same(listed, [
    ["h2", "Rank 1", "3 bd · 2.5 ba · 4.8 mi · $173/day", "94 match"],
    ["h1", "Rank 2", "3 bd · 2 ba · 2.4 mi · $168/day", "91 match"],
    ["h3", "Rank 3", "4 bd · 2 ba · 6.2 mi · $165/day", "81 match"],
    ["h4", "Rank 4", "3 bd · 2 ba · 7.9 mi · $158/day", "74 match"],
    ["h5", "Rank 5", "3 bd · 11.3 mi", "66 match"],
    ["h6", null, null, null],
  ]), JSON.stringify(listed));
  const bare = home("Maple Row duplex");
  check("homes: a home the agent holds nothing about reads as it did before", (await text(bare)) === "Maple Row duplex Texted, waiting Furnished Finder", await text(bare));
  const place = await ours.evaluate((b) => {
    const box = (sel) => b.querySelector(sel).getBoundingClientRect();
    const title = b.querySelector("[title]").getBoundingClientRect(), rank = box("[data-home-rank]"), facts = box("[data-home-facts]"), score = box("[data-home-score]"), row = b.getBoundingClientRect();
    return { rankFirst: rank.right <= title.left, factsUnder: facts.top >= title.bottom - 1, scoreRight: score.left >= title.right && row.right - score.right < 16, rankHidden: getComputedStyle(b.querySelector("[data-home-rank] .sr-only")).position };
  });
  check("homes: the rank stands before the name, the facts on a second line under it, the score at the right", place.rankFirst && place.factsUnder && place.scoreRight && place.rankHidden === "absolute", JSON.stringify(place));

  // --- the selected home: what is known about it, then the contact ladder ---
  const detail = cockpit.locator("[data-home-detail]");
  check("detail: the top home is selected first", (await detail.getAttribute("data-home-detail")) === "h2" && (await f.getAttribute("aria-pressed")) === "true");
  check("detail: half a bathroom and cents in a rate are shown as they are", same(await about(), [["Size", "3 bd · 2.5 ba"], ["Distance", "4.8 mi"], ["Pets", "OK"], ["Available", "Yes, the landlord confirmed it"], ["Owner rent", "$3,250 a month"], ["Rate to the family", "$172.50 a day"], ["Match", "94 out of 100 · Strong"]]), JSON.stringify(await about()));
  await ours.click();
  check("detail: Size, Distance, Pets, Available, Owner rent, Rate to the family and Match for a home with all of them", same(await about(), [["Size", "3 bd · 2 ba"], ["Distance", "2.4 mi"], ["Pets", "OK"], ["Available", "From 4 Dec 2026"], ["Owner rent", "$3,100 a month"], ["Rate to the family", "$168 a day"], ["Match", "91 out of 100 · Strong"]]), JSON.stringify(await about()));
  const ladder = cockpit.locator('ol[aria-label="How the landlord is being reached"]');
  const above = await detail.evaluate((d) => {
    const dl = d.querySelector("dl").getBoundingClientRect(), ol = d.querySelector("ol").getBoundingClientRect(), box = d.getBoundingClientRect();
    return dl.bottom <= ol.top && dl.right <= box.right && d.firstElementChild.firstElementChild.innerText.trim();
  });
  check("detail: the list stands above the contact ladder, under the home's full name", above === "14 Sample Court", String(above));
  await z.click();
  check("detail: a row only for what is known (no pets, no availability)", same(await about(), [["Size", "4 bd · 2 ba"], ["Distance", "6.2 mi"], ["Owner rent", "$2,950 a month"], ["Rate to the family", "$165 a day"], ["Match", "81 out of 100 · Strong"]]), JSON.stringify(await about()));
  await home("Willow Bend house").click();
  check("detail: a home with little known shows only that", same(await about(), [["Size", "3 bd"], ["Distance", "11.3 mi"], ["Match", "66 out of 100 · Fair"]]), JSON.stringify(await about()));
  await bare.click();
  check("detail: a home with nothing known has no list, and still its ladder", (await about()).length === 0 && (await cockpit.locator("dl").count()) === 0 && (await ladder.locator("li").count()) === 3 && (await detail.getAttribute("data-home-detail")) === "h6");
  check("detail: nothing private is on the page: no landlord name, email or margin", !/landlord name|@|margin|markup/i.test(await text(cockpit)));
  check("drop: not offered while no home is with a person", (await cockpit.locator("[data-home-drop]").count()) === 0 && (await cockpit.getByRole("button", { name: "Drop this home" }).count()) === 0);
  await ours.click();

  // --- the contact ladder ---
  const steps = () => ladder.locator("li").evaluateAll((els) => els.map((e) => [e.children[1].innerText.replace(/\s+/g, " ").trim(), e.querySelector("img[data-brand]")?.alt ?? null]));
  check("ladder: the text step reads William's line and carries Quo's logo, as does Sona's call", same(await steps(), [["Text from William's line (done)", "Quo"], ["Landlord replies with a number (done)", null], ["Sona calls and confirms (done)", "Quo"]]), JSON.stringify(await steps()));
  await home("Lakeside cottage").click();
  check("ladder: a site message step has no Quo logo; the later Quo steps keep theirs", same(await steps(), [["Site message ready for Send all (waiting on this)", null], ["Text from William's line (not yet)", "Quo"], ["Landlord replies with a number (not yet)", null], ["Sona calls and confirms (not yet)", "Quo"]]), JSON.stringify(await steps()));
  check("detail: words the agent holds for pets and availability are shown as they are", same((await about()).filter(([k]) => k === "Pets" || k === "Available"), [["Pets", "Small dogs only"], ["Available", "Available now"]]), JSON.stringify(await about()));
  check("ladder: the old wording is gone", !(await text(cockpit)).includes("Nova Havens line"));
  await detail.screenshot({ path: `${OUT}/ladder-light.png` });
  await home("14 Sample Court").click();

  // --- approve and submit: William alone ---
  const approval = cockpit.locator("[data-approval]");
  const people = await approval.locator("ul > li").evaluateAll((els) => els.map((e) => e.innerText.replace(/\s+/g, " ").trim()));
  check("approval: William is the only approver", same(people, ["William Waiting"]), people.join(" | "));
  check("approval: nobody else is named", !/\bLou\b|Both approved/.test(await text(cockpit)));
  check("approval: waiting line", (await text(approval.locator("p"))) === "No home has passed the checker yet. Waiting for William. Approvals happen in Slack." && (await approval.getAttribute("data-approval")) === "waiting", await text(approval.locator("p")));
  check("approval: no home has passed the checker, so none is listed for approval", (await approval.locator("ol").count()) === 0);
  const route = approval.locator("[data-submit-route]");
  const nsLogo = route.locator('svg[data-brand="nearsite"]');
  check("approval: the route shows Nearsite's logo, then the word proposal", (await text(route)) === "proposal" && (await nsLogo.count()) === 1 && /- img "Nearsite"\s*\n\s*- text: proposal/.test(await approval.ariaSnapshot()), `${await text(route)} / ${await approval.ariaSnapshot()}`);
  check("approval: the logo is an image named Nearsite, with the name on hover", (await nsLogo.getAttribute("role")) === "img" && (await nsLogo.getAttribute("aria-label")) === "Nearsite" && (await nsLogo.locator("title").textContent()) === "Nearsite");
  const ns = await route.evaluate((r) => {
    const s = r.querySelector("svg");
    const box = s.getBoundingClientRect();
    return { fill: getComputedStyle(s).fill, ink: getComputedStyle(r).color, w: Math.round(box.width * 10) / 10, h: box.height };
  });
  check("approval: the logo is drawn in the line's own colour, 16 px tall with its shape kept", ns.fill === ns.ink && ns.h === 16 && ns.w === 72.3, JSON.stringify(ns));

  // --- comms log ---
  await cockpit.getByRole("tab", { name: "Comms log" }).click();
  const log = cockpit.locator('ol[aria-label="Comms log"]');
  const lines = await log.locator("li").evaluateAll((els) => els.map((e) => [e.querySelector("div > div > span").textContent.trim(), e.querySelector("[data-brand]")?.getAttribute("data-brand") ?? null]));
  check("comms: Quo's logo on its texts and on Sona's call, the listing site's on a site message, none elsewhere", same(lines, [["Agent", null], ["Agent", "quo"], ["Cedar Ridge townhome landlord", "quo"], ["Agent", "quo"], ["Agent", null], ["Alex (example)", "furnished_finder"]]), JSON.stringify(lines));
  const last = log.locator("li").last();
  check("comms: a Furnished Finder site message names the site in words too", (await text(last)).includes("Alex (example) Furnished Finder Site message sent with Send all"), await text(last));
  check("comms: the Quo logos are named Quo", same(await log.locator('img[data-brand="quo"]').evaluateAll((imgs) => imgs.map((i) => `${i.alt}/${i.title}`)), ["Quo/Quo", "Quo/Quo", "Quo/Quo"]));
  check("every logo image has loaded", await allLoaded(p.locator("img[data-brand]")));
  await p.screenshot({ path: `${OUT}/comms-light.png` });
  await cockpit.getByRole("tab", { name: "Homes" }).click();
  await p.screenshot({ path: `${OUT}/homes-light.png` });
  check("the preview asked the server for nothing", posts.length === 0, JSON.stringify(posts));
  await ctx.close();
}

// ---------- a company claim William has approved ----------
{
  const { ctx, p, cockpit } = await open("email", { query: "?claim=email" });
  const approval = cockpit.locator("[data-approval]");
  const people = await approval.locator("ul > li").evaluateAll((els) => els.map((e) => e.innerText.replace(/\s+/g, " ").trim()));
  check("approved: one approver, approved", same(people, ["William Approved"]) && (await approval.getAttribute("data-approval")) === "approved", people.join(" | "));
  check("approved: the line names William and what happens next", (await text(approval.locator("p"))) === "2 homes passed the checker. William approved: the agent submits next.", await text(approval.locator("p")));
  const route = approval.locator("[data-submit-route]");
  check("approved: an email claim's route stays in words, with no logo", (await text(route)) === "Email on the company's template" && (await route.locator("[data-brand]").count()) === 0);
  // The homes being approved, in the agent's order, each with its rate to the family, above William's row.
  const up = approval.getByRole("list", { name: "Homes to approve" });
  const listed = await up.locator("li").evaluateAll((els) => els.map((e) => [...e.children].map((c) => c.innerText.trim())));
  check("approved: the homes up for approval are listed with their rate per day", same(listed, [["Cedar Ridge townhome", "$172.50 a day"], ["14 Sample Court", "$168 a day"]]), JSON.stringify(listed));
  const order = await approval.evaluate((a) => a.querySelector("ol").getBoundingClientRect().bottom <= a.querySelector("ul").getBoundingClientRect().top);
  check("approved: the homes stand above William's row", order);
  await p.screenshot({ path: `${OUT}/email-light.png` });
  await ctx.close();
}

// ---------- a home handed to a person: "Drop this home", under the agent panel's own rule ----------
{
  // The agent's own panel is on and the server takes the drop.
  const { ctx, p, cockpit, home, posts } = await open("stuck", { query: "?claim=stuck", eventStatus: 200 });
  const drop = cockpit.getByRole("button", { name: "Drop this home" });
  check("drop: not offered for a home the agent is still working", (await cockpit.locator("[data-home-detail]").getAttribute("data-home-detail")) === "h2" && (await drop.count()) === 0);
  const stuck = home("2207 Example Way");
  await stuck.click();
  check("drop: offered for the home that needs a person, under its contact ladder", (await text(stuck)).includes("Needs you") && (await drop.count()) === 1 && (await cockpit.locator("[data-home-detail]").evaluate((d) => d.querySelector("ol").getBoundingClientRect().bottom <= d.querySelector("[data-home-drop]").getBoundingClientRect().top)));
  await p.screenshot({ path: `${OUT}/drop-light.png` });
  check("drop: nothing is sent before the click", posts.length === 0);
  await drop.click();
  const said = cockpit.locator("[data-home-drop] [role=status]");
  await said.waitFor();
  check("drop: one click records it the way the agent's panel does", same(posts, [{ url: "/api/claim/9900000001/agent/event", method: "POST", body: { homeKey: "h3", type: "person_action", action: "drop" } }]), JSON.stringify(posts));
  check("drop: the page says so, and the button is gone so it cannot go twice", (await text(said)) === "Dropped. The agent takes it off this claim." && (await drop.count()) === 0);
  await home("Cedar Ridge townhome").click();
  await stuck.click();
  check("drop: still marked as dropped after looking at another home", (await said.count()) === 1 && (await drop.count()) === 0 && posts.length === 1);
  await ctx.close();
}
{
  // The server refuses: the page says it did not go through and the button stays.
  const { ctx, cockpit, home, posts } = await open("stuck-refused", { query: "?claim=stuck", eventStatus: 404 });
  await home("2207 Example Way").click();
  const drop = cockpit.getByRole("button", { name: "Drop this home" });
  await drop.click();
  const alert = cockpit.locator("[data-home-drop] [role=alert]");
  await alert.waitFor();
  check("drop: a refusal is said, and the home can be tried again", (await text(alert)) === "That didn't go through. Try again." && (await drop.count()) === 1 && (await drop.isEnabled()) && posts.length === 1 && (await cockpit.locator("[data-home-drop] [role=status]").count()) === 0);
  await ctx.close();
}
{
  // The agent's own panel is off: the same home, and no drop is offered (the event route would refuse it).
  const { ctx, cockpit, home, posts } = await open("stuck-panel-off", { query: "?claim=stuck&panel=off" });
  await home("2207 Example Way").click();
  check("drop: not offered while the agent's own panel is off", (await cockpit.locator("[data-home-detail]").getAttribute("data-home-detail")) === "h3" && (await cockpit.locator("[data-home-drop]").count()) === 0 && (await cockpit.getByRole("button", { name: /drop/i }).count()) === 0 && posts.length === 0);
  await ctx.close();
}

// ---------- dark ----------
{
  const { ctx, p, cockpit } = await open("dark", { theme: "dark" });
  check("dark theme is on", (await p.locator("html").getAttribute("data-theme")) === "dark");
  // A black logo would vanish on the dark surface: Nearsite's is drawn in the muted text colour of its line.
  const fill = await cockpit.locator('[data-submit-route] svg[data-brand="nearsite"]').evaluate((s) => getComputedStyle(s).fill);
  check("dark: the Nearsite logo is light on the dark surface", fill === "rgb(161, 161, 161)", fill);
  check("dark: the colour logos have loaded", await allLoaded(p.locator("img[data-brand]")));
  await p.screenshot({ path: `${OUT}/homes-dark.png` });
  await cockpit.getByRole("tab", { name: "Comms log" }).click();
  await p.screenshot({ path: `${OUT}/comms-dark.png` });
  await ctx.close();
}

// ---------- 360 px ----------
{
  const { ctx, p, cockpit, home, about } = await open("phone", { w: 360, h: 1100 });
  // The screen-reader-only words are 1 px boxes that sit where they are read; they are not drawn.
  const off = () => cockpit.evaluate((el) => [...el.querySelectorAll("*:not(.sr-only)")].filter((e) => e.getClientRects().length && e.getBoundingClientRect().right > window.innerWidth + 0.5).map((e) => e.tagName + "." + String(e.className.baseVal ?? e.className).slice(0, 40)));
  check("360: no sideways scroll", await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  check("360: nothing runs off the right edge (Homes)", (await off()).length === 0, (await off()).join(" "));
  const narrow = await cockpit.locator('ul[aria-label="Assigned homes"] button').evaluateAll((els) => els.map((b) => {
    const row = b.getBoundingClientRect(), inside = (sel) => [...b.querySelectorAll(sel)].every((e) => e.getBoundingClientRect().right <= row.right + 0.5 && e.getBoundingClientRect().left >= row.left - 0.5);
    return inside("[data-home-rank], [data-home-facts], [data-home-score], [title]") && (b.querySelector("[data-home-facts]")?.scrollWidth ?? 0) <= (b.querySelector("[data-home-facts]")?.clientWidth ?? 0) + 1;
  }));
  check("360: every home's rank, facts and score stay inside its row, with the facts in full", narrow.length === 6 && narrow.every(Boolean), narrow.join(" "));
  check("360: the detail list is whole", (await about()).length === 7 && (await cockpit.locator("dl").evaluate((dl) => dl.scrollWidth <= dl.clientWidth + 1)));
  await home("Lakeside cottage").click();
  check("360: nothing runs off the right edge (a home with words for pets and availability)", (await off()).length === 0, (await off()).join(" "));
  const head = await cockpit.locator("[data-approval] > div").first().evaluate((d) => [...d.children].map((c) => Math.round(c.getBoundingClientRect().top + c.getBoundingClientRect().height / 2)));
  check("360: the approval heading and the Nearsite route share one line", Math.abs(head[0] - head[1]) <= 1, head.join(" "));
  await p.screenshot({ path: `${OUT}/homes-360.png` });
  await cockpit.getByRole("tab", { name: "Comms log" }).click();
  check("360: nothing runs off the right edge (Comms log)", (await off()).length === 0, (await off()).join(" "));
  await p.screenshot({ path: `${OUT}/comms-360.png` });
  await ctx.close();
}

await browser.close();
check("no page errors", errors.length === 0, errors.join(" | ").slice(0, 600));
console.log(failures.length ? `\n${failures.length} FAILED:\n- ${failures.join("\n- ")}` : "\nAll passed");
process.exit(failures.length ? 1 : 0);
