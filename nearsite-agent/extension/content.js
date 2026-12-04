// Pre-fills the listing's message box with the draft. For a listing opened with "Message landlord" it never
// presses Send: a person does. For a Send all batch it presses Send once, and only when the background worker says
// yes for this tab (the extension's own setting is on, and it has not said yes for this listing before).
// Site selectors are a first guess (the sites refuse automated browsers, so they could not be
// checked from the cloud). If no box is found, the draft goes on the clipboard and the banner
// says to paste it, so the flow still works while selectors are tuned.
//
// `send` (which buttons could be Send) and `sent` (where a site says a message went) exist only for the two sites
// Send all covers. A site without `send` is never pressed.
const SENT_NOTE = "[role='alert'], [role='status'], [aria-live], [class*='success' i], [class*='confirm' i], [class*='toast' i], [class*='sent' i]";
const SITES = {
  "www.furnishedfinder.com": { box: "textarea[name='message'], textarea[id*='message' i]", thread: "[class*='message' i]", send: "button, input[type='submit']", sent: SENT_NOTE },
  "www.zillow.com": { box: "textarea[name='message'], textarea[id*='message' i]", thread: "[class*='Message']", send: "button, input[type='submit']", sent: SENT_NOTE },
  "www.airbnb.com": { box: "textarea[id*='message' i], textarea", thread: "[data-testid*='message']" },
  "www.vrbo.com": { box: "textarea[id*='message' i], textarea", thread: "[class*='message' i]" },
};
/** What a Send button says. Anything else ("Request a tour", "Apply", "Submit") is not pressed. */
const SEND_LABEL = /^send( (a )?(message|inquiry|enquiry|request))?$/i;
/** Words a page uses once a message has gone ("Message sent", "Your inquiry has been sent"). "will be sent" and "not sent" don't count. */
const SENT_TEXT = /\b(message|inquiry|enquiry)\s+(has been\s+|was\s+|is\s+|successfully\s+)?(sent|delivered)\b|\b(sent|delivered)\s+successfully\b/i;

const NOTES = {
  filled: "Nova Havens: message filled in. Check it, then press Send yourself.",
  noBox: "Nova Havens: the message box was not found. Open the message form and the draft will drop in, or copy it from the map. Then press Send yourself.",
  ownWords: "Nova Havens: the message box already holds your own words, so it was left alone.",
  noButton: "Nova Havens: message filled in, but the Send button was not found. Check it, then press Send yourself.",
  notConfirmed: "Nova Havens: Send was pressed, but the page did not show that the message went. Check your sent messages before you send again.",
  pressedBefore: "Nova Havens: Send was pressed for this home before and the page did not confirm it. Check your sent messages before you press Send.",
};
const NO_BOX = "The message box was not found.";

function visible(el) {
  if (el.disabled || el.readOnly || el.hidden) return false;
  const st = el.ownerDocument.defaultView.getComputedStyle(el);
  return st.display !== "none" && st.visibility !== "hidden";
}

/** True when the element and everything around it is drawn (a box inside a closed form is not). */
function showing(el) {
  if (!el.isConnected) return false;
  const view = el.ownerDocument.defaultView;
  for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
    if (e.hidden) return false;
    const st = view.getComputedStyle(e);
    if (st.display === "none" || st.visibility === "hidden") return false;
  }
  return true;
}

const oneLine = (s) => String(s || "").replace(/\s+/g, " ").trim();
/** A message box hands back line ends as "\n" whatever went in. */
const sameText = (a, b) => String(a).replace(/\r\n?/g, "\n") === String(b).replace(/\r\n?/g, "\n");

/** Finds the message box: the site's selector first, then any visible textarea that reads like a message box. */
function pickBox(doc, site) {
  const tried = site ? [...doc.querySelectorAll(site.box)].filter(visible) : [];
  if (tried.length) return tried[0];
  const hint = /message|note|question|contact|inquir|ask/i;
  const all = [...doc.querySelectorAll("textarea")].filter(visible);
  return all.find((t) => hint.test([t.name, t.id, t.placeholder, t.getAttribute("aria-label")].join(" "))) || (all.length === 1 ? all[0] : null);
}

function banner(doc, text) {
  for (const old of doc.querySelectorAll("[data-nh-banner]")) old.remove();
  const note = doc.createElement("div");
  note.setAttribute("data-nh-banner", "1");
  note.textContent = text;
  note.style.cssText = "position:fixed;top:8px;left:8px;right:8px;z-index:2147483647;background:#111;color:#fff;padding:8px 10px;border-radius:8px;font:13px system-ui";
  doc.body.appendChild(note);
  return note;
}

function put(box, draft) {
  box.focus();
  const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(box), "value")?.set;
  setter ? setter.call(box, draft) : (box.value = draft); // works with React-controlled inputs
  box.dispatchEvent(new box.ownerDocument.defaultView.Event("input", { bubbles: true }));
}

function fill(doc, site, draft) {
  const box = pickBox(doc, site);
  if (!box) return { filled: false };
  if (!box.value) put(box, draft);
  return { filled: true, box };
}

/**
 * Send all: the box has to end up holding the draft and nothing else, because that is what Send would send.
 * Text the site put in the box is replaced; words a person typed (`typed(box)`) are left alone.
 */
function fillForBatch(doc, site, draft, typed) {
  const box = pickBox(doc, site);
  if (!box || !showing(box)) return { filled: false };
  if (!sameText(box.value, draft)) {
    if (box.value && typed(box)) return { filled: false, box, error: "The message box already holds your own words." };
    put(box, draft);
  }
  return sameText(box.value, draft) ? { filled: true, box } : { filled: false, box, error: "The message box did not take the message." };
}

/** The one Send button of the form the box sits in. None, or more than one that could be it: null, so nothing is pressed. */
function findSend(site, box) {
  if (!site?.send || !box) return null;
  const scope = box.form || box.closest("form, [role='dialog']");
  if (!scope) return null;
  const hits = [...scope.querySelectorAll(site.send)].filter((b) =>
    showing(b) && !b.disabled && b.getAttribute("aria-disabled") !== "true" && SEND_LABEL.test(oneLine(b.textContent || b.value || b.getAttribute("aria-label"))));
  return hits.length === 1 ? hits[0] : null;
}

/** How many times the page says a message went ("Message sent"), in the places a site puts such a note. Our own banner never counts. */
function sentNotes(doc, site) {
  if (!site?.sent) return 0;
  let n = 0;
  for (const el of doc.querySelectorAll(site.sent)) {
    if (el.closest("[data-nh-banner]") || !showing(el)) continue;
    n += (oneLine(el.textContent).match(new RegExp(SENT_TEXT.source, "gi")) || []).length;
  }
  return n;
}

/** How many places in the message thread show the draft (the box itself, and anything wrapped around it, left out). */
function draftInThread(doc, site, draft, box) {
  if (!site?.thread) return 0;
  const want = oneLine(draft);
  return [...doc.querySelectorAll(site.thread)].filter((el) =>
    el !== box && !el.contains(box) && !el.closest("[data-nh-banner]") && showing(el) && oneLine(el.textContent).includes(want)).length;
}

/**
 * One listing of a Send all batch, on its page. `d`: {doc, site, ask(msg) -> the background's answer, wait(ms),
 * typed(box), note(text), tries?}. Fills the box, presses Send at most once and only on the background's yes,
 * and tells the background what happened: {filled, sent, error?}. `sent` is true only when the page showed it.
 */
async function runBatchJob(job, d) {
  const tries = d.tries ?? 10;
  const done = async (r, note) => {
    if (note) d.note(note);
    await d.ask({ type: "batch-result", ...r });
    return r;
  };
  if (job.pressed) {
    // Send was pressed before this page loaded (the site moved on after the press). Only read whether it went.
    for (let n = tries; ; n--) {
      if (sentNotes(d.doc, d.site) > 0) return done({ filled: true, sent: true });
      if (n <= 0) break;
      await d.wait(1000);
    }
    return done({ filled: true, sent: false, error: "The page did not show that the message went." }, NOTES.notConfirmed);
  }
  let r = { filled: false };
  for (let n = tries; ; n--) {
    r = fillForBatch(d.doc, d.site, job.draft, d.typed);
    if (r.filled || r.error || n <= 0) break;
    await d.wait(1000);
  }
  if (!r.filled) return done({ filled: false, sent: false, error: r.error || NO_BOX }, r.error ? NOTES.ownWords : NOTES.noBox);
  if (!job.send) return done({ filled: true, sent: false }, job.held ? NOTES.pressedBefore : NOTES.filled);
  const button = findSend(d.site, r.box);
  if (!button) return done({ filled: true, sent: false, error: "The Send button was not found." }, NOTES.noButton);
  if ((await d.ask({ type: "press-send" })) !== true) return done({ filled: true, sent: false }, NOTES.filled);
  if (!sameText(r.box.value, job.draft) || !showing(button) || button.disabled) {
    return done({ filled: true, sent: false, error: "The page changed before Send could be pressed." }, NOTES.filled);
  }
  // The page shows the message went when a new "Message sent" note appears, or when the box lets go of the draft
  // and the draft turns up in the thread. Both are counted before the press, so older words on the page don't count.
  const notes = sentNotes(d.doc, d.site);
  const inThread = draftInThread(d.doc, d.site, job.draft, r.box);
  const went = () => sentNotes(d.doc, d.site) > notes
    || ((!r.box.isConnected || !r.box.value) && draftInThread(d.doc, d.site, job.draft, r.box) > inThread);
  button.click(); // the one press for this listing
  for (let n = tries; ; n--) {
    if (went()) return done({ filled: true, sent: true });
    if (n <= 0) break;
    await d.wait(1000);
  }
  return done({ filled: true, sent: false, error: "The page did not show that the message went." }, NOTES.notConfirmed);
}

if (typeof chrome !== "undefined" && chrome.runtime?.sendMessage) {
  // Boxes a person typed in. Only real key presses count; the fill above does not.
  const typedIn = new WeakSet();
  document.addEventListener("input", (e) => { if (e.isTrusted) typedIn.add(e.target); }, true);
  chrome.runtime.sendMessage({ type: "ready" }, (job) => {
    if (!job) return;
    const site = SITES[location.host];
    let shown = false;
    const tryFill = (n) => {
      const r = fill(document, site, job.draft);
      if (r.filled) { banner(document, "Nova Havens: message filled in. Check it, then press Send yourself."); shown = true; return; }
      if (n > 0) return setTimeout(() => tryFill(n - 1), 1000);
      navigator.clipboard?.writeText(job.draft).catch(() => {});
      if (!shown) banner(document, "Nova Havens: open the message box and paste (the draft is on your clipboard). Then press Send yourself.");
    };
    if (job.batch) {
      const ask = (msg) => new Promise((answer) => {
        try { chrome.runtime.sendMessage(msg, (r) => { void chrome.runtime.lastError; answer(r); }); } catch { answer(undefined); }
      });
      const wait = (ms) => new Promise((go) => setTimeout(go, ms));
      // Box not found (the form may open on a click): keep looking a while so the draft drops in. Fill only.
      const keepLooking = (n) => {
        if (fill(document, site, job.draft).filled) return banner(document, NOTES.filled);
        if (n > 0) setTimeout(() => keepLooking(n - 1), 1000);
      };
      runBatchJob(job, { doc: document, site, ask, wait, typed: (box) => typedIn.has(box), note: (text) => banner(document, text) })
        .then((r) => { if (!r.filled && r.error === NO_BOX) keepLooking(120); }, () => {});
      return;
    }
    tryFill(10);
    let last = "";
    setInterval(() => {
      const sel = site ? site.thread : "[class*='message' i]";
      const t = [...document.querySelectorAll(sel)].map((e) => e.innerText.trim()).filter(Boolean).join("\n---\n");
      if (t && t !== last) { last = t; chrome.runtime.sendMessage({ type: "replies", replies: t.slice(-8000) }); }
    }, 30000);
  });
}

if (typeof module !== "undefined") module.exports = { pickBox, fill, fillForBatch, findSend, sentNotes, draftInThread, runBatchJob, showing, SITES, SEND_LABEL, SENT_TEXT, NOTES };
