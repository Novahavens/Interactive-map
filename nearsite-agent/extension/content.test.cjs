const nodeTest = require("node:test");
/** A test that gets stuck fails instead of holding the run up. */
const test = (name, fn) => nodeTest.test(name, { timeout: 20000 }, fn);
const assert = require("node:assert/strict");
const { JSDOM } = require(require.resolve("jsdom", { paths: [process.env.JSDOM_DIR] }));
const { pickBox, fill, fillForBatch, findSend, sentNotes, draftInThread, runBatchJob, showing, SITES, SEND_LABEL, SENT_TEXT, NOTES } = require("./content.js");

const dom = (html) => new JSDOM(`<body>${html}</body>`).window.document;
const FF = SITES["www.furnishedfinder.com"];
const ZL = SITES["www.zillow.com"];

test("finds the site's own message box", () => {
  const d = dom(`<textarea name="search"></textarea><textarea name="message"></textarea>`);
  assert.equal(pickBox(d, SITES["www.furnishedfinder.com"]).name, "message");
});

test("falls back to a textarea that reads like a message box", () => {
  const d = dom(`<textarea id="review"></textarea><textarea placeholder="Ask the host a question"></textarea>`);
  assert.match(pickBox(d, { box: "textarea.nope" }).placeholder, /Ask the host/);
});

test("no guess when several unrelated boxes exist", () => {
  assert.equal(pickBox(dom(`<textarea id="a"></textarea><textarea id="b"></textarea>`), { box: ".nope" }), null);
});

test("fills an empty box, never overwrites what the person typed, never clicks Send", () => {
  const d = dom(`<textarea name="message"></textarea><button id="send">Send</button>`);
  let clicked = false;
  d.getElementById("send").addEventListener("click", () => (clicked = true));
  assert.equal(fill(d, SITES["www.zillow.com"], "Hi!").box.value, "Hi!");
  const d2 = dom(`<textarea name="message">my words</textarea>`);
  assert.equal(fill(d2, SITES["www.zillow.com"], "Hi!").box.value, "my words");
  assert.equal(clicked, false);
});

test("background.js only opens https listings, and Send is pressed in one place only", () => {
  const read = (f) => require("node:fs").readFileSync(__dirname + "/" + f, "utf8");
  assert.match(read("background.js"), /\^https:/);
  // The worker and the options page never touch a page's buttons.
  for (const f of ["background.js", "options.js"]) assert.doesNotMatch(read(f), /\.click\(|submit\(|executeScript|dispatchEvent/, f);
  // The page script presses in exactly one place (runBatchJob, after the worker's yes) and never submits a form itself.
  const page = read("content.js");
  assert.equal((page.match(/\.click\(/g) || []).length, 1);
  assert.doesNotMatch(page, /submit\(|\bkeydown\b|\bKeyboardEvent\b|MouseEvent/);
  assert.ok(page.indexOf(".click(") > page.indexOf("async function runBatchJob") && page.indexOf(".click(") < page.indexOf("if (typeof chrome"));
});

// ---------------------------------------------------------------------------------------------- Send all, on the page

const DRAFT = "Hi, is your home free from Dec 4 for about 60 days?";

/**
 * A listing page for a batch: a message form with a Send button. `after(doc)` is what the site does when the
 * form is sent (default: nothing). `presses.n` counts real presses of Send.
 */
function page({ box = `<textarea name="message"></textarea>`, buttons = `<button type="submit">Send message</button>`, extra = "", after } = {}) {
  const d = dom(`<form id="contact">${box}${buttons}</form><div id="notes"></div>${extra}`);
  const presses = { n: 0, text: null };
  d.getElementById("contact").addEventListener("submit", (e) => {
    e.preventDefault();
    presses.n++;
    presses.text = d.querySelector("textarea")?.value ?? null;
    after?.(d);
  });
  return { d, presses };
}
/** The site clears the box and says the message went. */
const confirms = (d) => {
  d.querySelector("textarea").value = "";
  d.getElementById("notes").innerHTML = `<div role="status">Message sent</div>`;
};
/** What a job needs from outside, with every question to the background and every wait written down. */
function deps(d, site, opts = {}) {
  const { typed = () => false, tries = 3, onWait } = opts;
  const yes = "yes" in opts ? opts.yes : true; // the background's answer to "may I press Send?"
  const asked = [];
  const notes = [];
  let waits = 0;
  return {
    asked, notes, waits: () => waits,
    doc: d, site, tries, typed,
    note: (text) => notes.push(text),
    wait: async (ms) => { assert.equal(ms, 1000); waits++; onWait?.(waits); },
    ask: async (msg) => { asked.push(msg); return msg.type === "press-send" ? yes : true; },
  };
}
const job = (o = {}) => ({ homeId: "h1", draft: DRAFT, batch: true, send: false, pressed: false, held: false, ...o });

test("Send all, setting off: the box is filled and Send is pressed zero times", async () => {
  const { d, presses } = page({ after: confirms });
  const x = deps(d, FF);
  assert.deepEqual(await runBatchJob(job({ send: false }), x), { filled: true, sent: false });
  assert.equal(d.querySelector("textarea").value, DRAFT);
  assert.equal(presses.n, 0);
  assert.deepEqual(x.asked, [{ type: "batch-result", filled: true, sent: false }], "it does not even ask to press");
  assert.deepEqual(x.notes, [NOTES.filled]);
});

test("Send all, setting on: Send is pressed exactly once, with the draft, and sent is reported when the page shows it went", async () => {
  for (const site of [FF, ZL]) {
    const { d, presses } = page({ after: confirms });
    const x = deps(d, site);
    assert.deepEqual(await runBatchJob(job({ send: true }), x), { filled: true, sent: true });
    assert.equal(presses.n, 1);
    assert.equal(presses.text, DRAFT);
    assert.deepEqual(x.asked, [{ type: "press-send" }, { type: "batch-result", filled: true, sent: true }]);
    assert.equal(x.waits(), 0);
  }
});

test("Send all, setting on: without the background's yes, Send is not pressed", async () => {
  for (const answer of [false, undefined, null, "true", 1, { ok: true }]) {
    const { d, presses } = page({ after: confirms });
    const x = deps(d, FF, { yes: answer });
    assert.deepEqual(await runBatchJob(job({ send: true }), x), { filled: true, sent: false }, String(answer));
    assert.equal(presses.n, 0, String(answer));
    assert.equal(d.querySelector("textarea").value, DRAFT);
  }
});

test("Send all, setting on: a page that never shows the message went is pressed once and reported as not sent", async () => {
  const { d, presses } = page(); // the site does nothing we can see
  const x = deps(d, FF, { tries: 5 });
  const r = await runBatchJob(job({ send: true }), x);
  assert.deepEqual(r, { filled: true, sent: false, error: "The page did not show that the message went." });
  assert.equal(presses.n, 1, "one press, never a second try");
  assert.equal(x.waits(), 5, "it looked for the whole wait");
  assert.deepEqual(x.notes, [NOTES.notConfirmed]);
});

test("Send all, setting on: the page may take a moment to show it went", async () => {
  const { d, presses } = page();
  const x = deps(d, FF, { tries: 5, onWait: (n) => { if (n === 2) confirms(d); } });
  assert.deepEqual(await runBatchJob(job({ send: true }), x), { filled: true, sent: true });
  assert.equal(presses.n, 1);
  assert.equal(x.waits(), 2);
});

test("Send all: a box that is not found within the wait is reported as not filled, and nothing is pressed", async () => {
  const d = dom(`<h1>Sign in to message this landlord</h1><button>Send message</button>`);
  let pressed = 0;
  d.querySelector("button").addEventListener("click", () => pressed++);
  const x = deps(d, FF, { tries: 4 });
  assert.deepEqual(await runBatchJob(job({ send: true }), x), { filled: false, sent: false, error: "The message box was not found." });
  assert.equal(x.waits(), 4);
  assert.equal(pressed, 0);
  assert.deepEqual(x.asked, [{ type: "batch-result", filled: false, sent: false, error: "The message box was not found." }]);
  assert.deepEqual(x.notes, [NOTES.noBox]);
});

test("Send all: a box that shows up during the wait is filled", async () => {
  const { d, presses } = page({ box: "" });
  const x = deps(d, FF, { tries: 6, onWait: (n) => { if (n === 3) d.getElementById("contact").insertAdjacentHTML("afterbegin", `<textarea name="message"></textarea>`); } });
  assert.deepEqual(await runBatchJob(job(), x), { filled: true, sent: false });
  assert.equal(x.waits(), 3);
  assert.equal(d.querySelector("textarea").value, DRAFT);
  assert.equal(presses.n, 0);
});

test("Send all: text the site put in the box is replaced; a person's own words are not, and are never sent", async () => {
  const starter = `<textarea name="message">I am interested in this home.</textarea>`;
  const a = page({ box: starter, after: confirms });
  assert.deepEqual(await runBatchJob(job({ send: true }), deps(a.d, ZL)), { filled: true, sent: true });
  assert.equal(a.presses.text, DRAFT, "what went is the draft, not the site's starter text");

  const b = page({ box: starter, after: confirms });
  const x = deps(b.d, ZL, { typed: () => true });
  assert.deepEqual(await runBatchJob(job({ send: true }), x), { filled: false, sent: false, error: "The message box already holds your own words." });
  assert.equal(b.d.querySelector("textarea").value, "I am interested in this home.");
  assert.equal(b.presses.n, 0);
  assert.equal(x.waits(), 0, "no point waiting: the box is there");
});

test("Send all: a box inside a closed form is not there yet", () => {
  const d = dom(`<div style="display:none"><form><textarea name="message"></textarea><button>Send</button></form></div>`);
  assert.deepEqual(fillForBatch(d, FF, DRAFT, () => false), { filled: false });
  assert.equal(d.querySelector("textarea").value, "");
  assert.equal(showing(d.querySelector("button")), false);
  d.querySelector("div").style.display = "block";
  assert.equal(fillForBatch(d, FF, DRAFT, () => false).filled, true);
});

test("Send all: a draft with Windows line ends still counts as filled", () => {
  const d = dom(`<form><textarea name="message"></textarea></form>`);
  assert.equal(fillForBatch(d, FF, "Line one\r\nLine two", () => false).filled, true);
});

test("Send all, setting on: no Send button it can be sure of means no press", async () => {
  const cases = {
    "no button": "",
    "two that could be it": `<button type="submit">Send</button><button type="button">Send message</button>`,
    "only other buttons": `<button type="submit">Request a tour</button><button type="button">Apply now</button><button>Submit</button>`,
    "a Send that is switched off": `<button type="submit" disabled>Send</button>`,
    "a Send that is hidden": `<button type="submit" style="display:none">Send</button>`,
  };
  for (const [name, buttons] of Object.entries(cases)) {
    const { d, presses } = page({ buttons, after: confirms });
    let clicks = 0;
    for (const b of d.querySelectorAll("button")) b.addEventListener("click", () => clicks++);
    const x = deps(d, FF);
    assert.deepEqual(await runBatchJob(job({ send: true }), x), { filled: true, sent: false, error: "The Send button was not found." }, name);
    assert.equal(presses.n + clicks, 0, name);
    assert.deepEqual(x.asked.map((m) => m.type), ["batch-result"], name);
  }
});

test("findSend: the one Send of the box's own form, by its words", () => {
  const d = dom(`
    <form id="search"><input name="q"><button type="submit">Send</button></form>
    <form id="contact"><textarea name="message"></textarea>
      <button type="button">Request a tour</button><button type="submit"> Send  Message </button></form>`);
  const box = d.querySelector("textarea");
  assert.equal(findSend(FF, box).textContent.trim().replace(/\s+/g, " "), "Send Message");
  assert.equal(findSend(FF, box).closest("form").id, "contact", "never a button of another form");
  assert.equal(findSend(SITES["www.airbnb.com"], box), null, "a site Send all does not cover is never pressed");
  assert.equal(findSend(undefined, box), null);
  // No form or dialog around the box: not sure enough.
  const loose = dom(`<textarea name="message"></textarea><button>Send</button>`);
  assert.equal(findSend(FF, loose.querySelector("textarea")), null);
  const input = dom(`<div role="dialog"><textarea name="message"></textarea><input type="submit" value="Send"></div>`);
  assert.equal(findSend(FF, input.querySelector("textarea")).value, "Send");
  for (const ok of ["Send", "send message", "Send a message", "Send inquiry", "Send request"]) assert.match(ok, SEND_LABEL);
  for (const no of ["Request a tour", "Submit", "Apply", "Send application", "Sending", "Resend code", "Book now"]) assert.doesNotMatch(no, SEND_LABEL);
});

test("sentNotes: only words that say a message went, where they can be seen", () => {
  const count = (html) => sentNotes(dom(html), FF);
  assert.equal(count(`<div role="status">Message sent</div>`), 1);
  assert.equal(count(`<div class="toast">Your inquiry has been sent!</div>`), 1);
  assert.equal(count(`<p class="success-note">Sent successfully</p>`), 1);
  assert.equal(count(`<div role="status" hidden>Message sent</div>`), 0);
  assert.equal(count(`<div style="display:none"><div role="alert">Message sent</div></div>`), 0);
  assert.equal(count(`<div role="status">Your message will be sent to the owner.</div>`), 0);
  assert.equal(count(`<div role="alert">Your message could not be sent.</div>`), 0);
  assert.equal(count(`<div role="alert">Message was not sent. Try again.</div>`), 0);
  assert.equal(count(`<p>Message sent</p>`), 0, "plain page text is not a note");
  assert.equal(count(`<div role="status" data-nh-banner="1">Nova Havens: message sent</div>`), 0, "our own banner never counts");
  assert.equal(sentNotes(dom(`<div role="status">Message sent</div>`), SITES["www.airbnb.com"]), 0);
  for (const no of [NOTES.filled, NOTES.notConfirmed, NOTES.pressedBefore, NOTES.noButton, NOTES.noBox]) assert.doesNotMatch(no, SENT_TEXT);
});

test("Send all, setting on: the draft showing in the thread counts only once the box has let go of it", async () => {
  // A messenger: the sent message joins the thread and the box empties. No "Message sent" note.
  const thread = (d) => { d.getElementById("notes").innerHTML = `<div class="message-bubble">${d.querySelector("textarea").value}</div>`; };
  const a = page({ after: (d) => { thread(d); d.querySelector("textarea").value = ""; } });
  assert.deepEqual(await runBatchJob(job({ send: true }), deps(a.d, FF)), { filled: true, sent: true });
  // A preview of the message with the box still full is not a sent message.
  const b = page({ after: thread });
  assert.equal((await runBatchJob(job({ send: true }), deps(b.d, FF))).sent, false);
  assert.equal(b.presses.n, 1);
  // The same words already in the thread from an earlier message don't count either.
  const c = page({ extra: `<div class="message-bubble">${DRAFT}</div>`, after: (d) => { d.querySelector("textarea").value = ""; } });
  assert.equal(draftInThread(c.d, FF, DRAFT, c.d.querySelector("textarea")), 1);
  assert.equal((await runBatchJob(job({ send: true }), deps(c.d, FF))).sent, false);
  // Nor does a "Message sent" note that was on the page before the press.
  const e = page({ extra: `<div role="status">Message sent</div>` });
  assert.equal((await runBatchJob(job({ send: true }), deps(e.d, FF))).sent, false);
  assert.equal(e.presses.n, 1);
});

test("Send all: after the press, a page that loads again only reads whether the message went", async () => {
  // The site moved to a new page after the press. No fill, no press, whatever the page holds.
  const a = page({ extra: `<div role="status">Your message has been sent</div>`, after: confirms });
  const x = deps(a.d, FF);
  assert.deepEqual(await runBatchJob(job({ send: true, pressed: true }), x), { filled: true, sent: true });
  assert.equal(a.presses.n, 0);
  assert.equal(a.d.querySelector("textarea").value, "", "the box is not filled a second time");
  assert.deepEqual(x.asked, [{ type: "batch-result", filled: true, sent: true }]);

  const b = page({ after: confirms });
  const y = deps(b.d, FF, { tries: 4 });
  assert.deepEqual(await runBatchJob(job({ send: true, pressed: true }), y), { filled: true, sent: false, error: "The page did not show that the message went." });
  assert.equal(b.presses.n, 0);
  assert.equal(y.waits(), 4);
});

test("Send all: a home whose Send was pressed before is filled for the person and not pressed", async () => {
  const { d, presses } = page({ after: confirms });
  const x = deps(d, FF);
  assert.deepEqual(await runBatchJob(job({ send: false, held: true }), x), { filled: true, sent: false });
  assert.equal(presses.n, 0);
  assert.deepEqual(x.notes, [NOTES.pressedBefore]);
});

test("Send all, setting on: if the box changes between the yes and the press, nothing is pressed", async () => {
  const { d, presses } = page({ after: confirms });
  const x = deps(d, FF);
  x.ask = async (msg) => {
    if (msg.type === "press-send") d.querySelector("textarea").value = "Something else entirely";
    return true;
  };
  const r = await runBatchJob(job({ send: true }), x);
  assert.equal(r.sent, false);
  assert.equal(presses.n, 0);
});

// ---------------------------------------------------------------------------------------------- the page script as the browser runs it

/** Runs the real content.js in a jsdom page with a stand-in background that answers `ready` with `job`. */
async function runOnPage(html, job, { yes = true } = {}) {
  const window = new JSDOM(`<body>${html}</body>`, { url: "https://www.furnishedfinder.com/property/000001", runScripts: "outside-only", pretendToBeVisual: true }).window;
  const asked = [];
  window.chrome = { runtime: { lastError: undefined, sendMessage: (msg, cb) => {
    asked.push(msg);
    setImmediate(() => cb?.(msg.type === "ready" ? job : msg.type === "press-send" ? yes : true));
  } } };
  let presses = 0;
  window.document.querySelector("form").addEventListener("submit", (e) => {
    e.preventDefault();
    presses++;
    window.document.querySelector("textarea").value = "";
    window.document.getElementById("notes").innerHTML = `<div role="status">Message sent</div>`;
  });
  window.eval(require("node:fs").readFileSync(__dirname + "/content.js", "utf8"));
  for (let i = 0; i < 12; i++) await new Promise((go) => setImmediate(go));
  const out = { asked: asked.map((m) => m.type), presses: () => presses, box: window.document.querySelector("textarea").value, banner: window.document.querySelector("[data-nh-banner]")?.textContent ?? null };
  window.close();
  return out;
}
const FORM = `<form><textarea name="message"></textarea><button type="submit">Send message</button></form><div id="notes"></div>`;

test("page script: a listing opened with Message landlord is filled and never pressed, even if the background would say yes", async () => {
  const r = await runOnPage(FORM, { homeId: "h1", draft: DRAFT, mapTab: 1 }, { yes: true });
  assert.equal(r.box, DRAFT);
  assert.equal(r.presses(), 0);
  assert.deepEqual(r.asked, ["ready"], "it never asks to press");
  assert.equal(r.banner, NOTES.filled);
});

test("page script: a batch job is pressed once on a yes, not at all on a no, and not at all with the setting off", async () => {
  const on = await runOnPage(FORM, job({ send: true }), { yes: true });
  assert.equal(on.presses(), 1);
  assert.deepEqual(on.asked, ["ready", "press-send", "batch-result"]);

  const no = await runOnPage(FORM, job({ send: true }), { yes: false });
  assert.equal(no.presses(), 0);
  assert.equal(no.box, DRAFT);

  const off = await runOnPage(FORM, job({ send: false }), { yes: true });
  assert.equal(off.presses(), 0);
  assert.deepEqual(off.asked, ["ready", "batch-result"]);
  assert.equal(off.banner, NOTES.filled);
});

test("page script: no job, nothing happens", async () => {
  const r = await runOnPage(FORM, null);
  assert.equal(r.box, "");
  assert.equal(r.presses(), 0);
  assert.equal(r.banner, null);
  assert.deepEqual(r.asked, ["ready"]);
});
