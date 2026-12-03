// The hands-off claims cockpit on the dev preview page /dev/cockpit (fictional data, no requests): the logos that
// stand for Nearsite, Zillow, Furnished Finder and Quo, the names they keep for screen readers, and the approval
// panel with William as the only approver. Light and dark at 420 px, and 360 px.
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

async function open(name, { w = 420, h = 1100, theme = "light", query = "" } = {}) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h } });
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
  return { ctx, p, cockpit, home };
}

// ---------- 420 px, light: a Nearsite claim mid-outreach ----------
{
  const { ctx, p, cockpit, home } = await open("light");

  // --- where each home came from ---
  const z = home("2207 Example Way");
  const zLogo = z.locator('img[data-brand="zillow"]');
  check("homes: a Zillow home shows Zillow's logo, not the word", (await text(z)) === "2207 Example Way Texted, waiting" && (await zLogo.count()) === 1, await text(z));
  // Found by role and name: the browser's own accessible name reads the logo as the word.
  const homes = cockpit.locator('ul[aria-label="Assigned homes"]');
  check("homes: the logo is named Zillow for screen readers and on hover", (await zLogo.getAttribute("alt")) === "Zillow" && (await zLogo.getAttribute("title")) === "Zillow" && (await homes.getByRole("button", { name: "2207 Example Way Zillow Texted, waiting", exact: true }).count()) === 1, await homes.ariaSnapshot());
  const f = home("Cedar Ridge townhome");
  const fLogo = f.locator('img[data-brand="furnished_finder"]');
  check("homes: a Furnished Finder home shows its logo and keeps its name", (await text(f)) === "Cedar Ridge townhome Furnished Finder Replied with number" && (await fLogo.count()) === 1, await text(f));
  check("homes: beside its name the Furnished Finder logo is decoration (said once)", (await fLogo.getAttribute("alt")) === "" && (await fLogo.getAttribute("aria-hidden")) === "true" && (await homes.getByRole("button", { name: "Cedar Ridge townhome Furnished Finder Replied with number", exact: true }).count()) === 1);
  const ours = home("14 Sample Court");
  check("homes: our own home stays in words, with no logo", (await text(ours)) === "14 Sample Court Our home Verified by call" && (await ours.locator("[data-brand]").count()) === 0, await text(ours));
  const rows = await cockpit.locator('ul[aria-label="Assigned homes"] button').evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().height * 10) / 10));
  check("homes: a row with a logo is as tall as a row with words", new Set(rows).size === 1, rows.join(" "));
  const sizes = await cockpit.locator("img[data-brand]").evaluateAll((imgs) => imgs.map((i) => `${i.getBoundingClientRect().width}x${i.getBoundingClientRect().height}`));
  check("homes: every colour logo is 14 px square", sizes.length >= 6 && sizes.every((s) => s === "14x14"), [...new Set(sizes)].join(" "));

  // --- the contact ladder ---
  const ladder = cockpit.locator('ol[aria-label="How the landlord is being reached"]');
  const steps = () => ladder.locator("li").evaluateAll((els) => els.map((e) => [e.children[1].innerText.replace(/\s+/g, " ").trim(), e.querySelector("img[data-brand]")?.alt ?? null]));
  check("ladder: the text step reads William's line and carries Quo's logo, as does Sona's call", same(await steps(), [["Text from William's line (done)", "Quo"], ["Landlord replies with a number (done)", null], ["Sona calls and confirms (done)", "Quo"]]), JSON.stringify(await steps()));
  await home("Lakeside cottage").click();
  check("ladder: a site message step has no Quo logo; the later Quo steps keep theirs", same(await steps(), [["Site message ready for Send all (waiting on this)", null], ["Text from William's line (not yet)", "Quo"], ["Landlord replies with a number (not yet)", null], ["Sona calls and confirms (not yet)", "Quo"]]), JSON.stringify(await steps()));
  check("ladder: the old wording is gone", !(await text(cockpit)).includes("Nova Havens line"));
  await ladder.screenshot({ path: `${OUT}/ladder-light.png` });
  await home("14 Sample Court").click();

  // --- approve and submit: William alone ---
  const approval = cockpit.locator("[data-approval]");
  const people = await approval.locator("ul > li").evaluateAll((els) => els.map((e) => e.innerText.replace(/\s+/g, " ").trim()));
  check("approval: William is the only approver", same(people, ["William Waiting"]), people.join(" | "));
  check("approval: nobody else is named", !/\bLou\b|Both approved/.test(await text(cockpit)));
  check("approval: waiting line", (await text(approval.locator("p"))) === "No home has passed the checker yet. Waiting for William. Approvals happen in Slack." && (await approval.getAttribute("data-approval")) === "waiting", await text(approval.locator("p")));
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
  await p.screenshot({ path: `${OUT}/email-light.png` });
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
  const { ctx, p, cockpit } = await open("phone", { w: 360, h: 1100 });
  const off = () => cockpit.evaluate((el) => [...el.querySelectorAll("*")].filter((e) => e.getClientRects().length && e.getBoundingClientRect().right > window.innerWidth + 0.5).map((e) => e.tagName + "." + String(e.className.baseVal ?? e.className).slice(0, 40)));
  check("360: no sideways scroll", await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  check("360: nothing runs off the right edge (Homes)", (await off()).length === 0, (await off()).join(" "));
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
