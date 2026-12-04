// The messenger bridge's background worker. Two things the map can ask for:
//
//   open-listing   {type, homeId, url, draft}: opens one listing in a small window docked to the right and hands its
//                  page the draft. It never sends anything, whatever the Send all setting says.
//   send-batch     {type, batchId, items: [{homeId, url, draft}], tapped: true}: the map's one-tap Send all. The batch
//                  is checked before anything opens, each listing opens in a tab, and the answer is
//                  {ok, error?, batchId, results: [{homeId, filled, sent, error?}]}.
//
// Send is pressed only when the extension's own setting is on (the options page; off by default), at most once per
// home, and only after this worker has said yes to that one tab. `sent` is true only when the page showed that the
// message went. The rules live in plain functions (validateBatch, createBridge) that take what they need as
// arguments, so background.test.cjs runs them without a browser; start() is the thin part that talks to chrome.

const MAP_ORIGIN = "https://nova-havens-map.vercel.app";
const BATCH_HOSTS = ["www.furnishedfinder.com", "www.zillow.com"];
const BATCH_MAX = 10;
const DRAFT_MAX = 2000;
/** The key of the Send all setting in chrome.storage.local. Only options.js writes it. */
const SEND_SETTING = "sendAllPressesSend";
const OPEN_AT_ONCE = 3;
/** How long a tab may stay silent before its listing is given up. Kept under the 30 s after which Chrome may stop an idle worker. */
const QUIET_MS = 25000;
/** The longest one listing may take, however much its tab talks. */
const ITEM_MAX_MS = 60000;
/** How many batches and homes the extension remembers. */
const KEEP = 500;
const TAB_MESSAGES = ["ready", "press-send", "batch-result"];

const NOT_CONFIRMED = "Send was pressed, but the page did not show that the message went. Check this tab.";
const PRESSED_BEFORE = "Send was pressed for this home before and the page did not confirm it. Check your sent messages before sending again.";
const STILL_OPEN = "This listing is still open from your last Send all. Finish it in its tab.";

/** The listing as a URL when it is https on Furnished Finder or Zillow, else null. */
function listingUrl(url) {
  if (typeof url !== "string") return null;
  let u;
  try { u = new URL(url); } catch { return null; }
  return u.protocol === "https:" && BATCH_HOSTS.includes(u.host) && !u.username && !u.password ? u : null;
}

/** Checks a send-batch message before anything opens. {ok: true, batchId, items} or {ok: false, error, batchId}. */
function validateBatch(msg) {
  const batchId = typeof msg?.batchId === "string" ? msg.batchId : "";
  const no = (error) => ({ ok: false, error, batchId });
  if (msg?.tapped !== true) return no("Send all needs your tap on the map first.");
  if (!batchId || batchId.length > 1000) return no("This batch has no name, so nothing was opened.");
  const items = msg.items;
  if (!Array.isArray(items) || items.length === 0) return no("There are no messages in this batch.");
  if (items.length > BATCH_MAX) return no(`A batch can hold at most ${BATCH_MAX} messages.`);
  const seen = new Set();
  const clean = [];
  for (const it of items) {
    const homeId = typeof it?.homeId === "string" ? it.homeId : "";
    if (!homeId.trim() || homeId.length > 80) return no("A message is missing its home.");
    if (seen.has(homeId)) return no("The same home is in this batch twice.");
    seen.add(homeId);
    const url = listingUrl(it.url);
    if (!url) return no("Only https listings on Furnished Finder or Zillow can be messaged.");
    if (typeof it.draft !== "string" || !it.draft.trim()) return no("A message is empty.");
    if (it.draft.length > DRAFT_MAX) return no("A message is longer than 2,000 characters.");
    clean.push({ homeId, url: url.href, draft: it.draft });
  }
  return { ok: true, batchId, items: clean };
}

/** True when the message came from the production map. The manifest allows no other site; this is the second lock. */
function fromMap(sender) {
  let origin = sender?.origin;
  if (!origin) {
    try { origin = new URL(sender?.url).origin; } catch { origin = ""; }
  }
  return origin === MAP_ORIGIN;
}

const hostOf = (url) => {
  try { return new URL(url).host; } catch { return ""; }
};
const pageOf = (url) => {
  try { const u = new URL(url); return u.origin + u.pathname.replace(/\/+$/, ""); } catch { return ""; }
};

/** A short stand-in for a draft, so the extension can tell "this same message" without keeping the words. */
function fingerprint(text) {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  return `${text.length}:${(h >>> 0).toString(36)}`;
}

/** Runs work(item) for every item, a few at a time, and keeps the answers in the items' order. */
async function pool(items, atOnce, work) {
  const out = new Array(items.length);
  let next = 0;
  const lane = async () => {
    while (next < items.length) {
      const i = next++;
      out[i] = await work(items[i]);
    }
  };
  await Promise.all(Array.from({ length: Math.max(1, Math.min(atOnce, items.length)) }, lane));
  return out;
}

/**
 * The Send all rules, with everything outside them passed in:
 *   openTab(url, windowId) -> tab id      closeTab(tabId)       sendOn() -> the setting, read fresh
 *   batches / homes: {get(id), put(id, record)}      what was worked before (kept across restarts)
 *   leftovers: {get(tabId), put(tabId, job), drop(tabId)}        a draft a person still has to send from an open tab
 *   later(fn, ms) / cancel(handle) / now()           quietMs, itemMaxMs, atOnce
 */
function createBridge(d) {
  const live = new Map(); // tabId -> the listing a batch is waiting on. Gone if the worker stops: then nothing is pressed.
  const running = new Map(); // batchId -> the answer being worked out
  const working = new Set(); // homes a batch is working right now (see workItem)

  const sendOn = async () => {
    try { return (await d.sendOn()) === true; } catch { return false; } // an unreadable setting is off
  };

  /** The map's send-batch. Always answers; opens nothing unless the whole batch passes. */
  function sendBatch(msg, sender) {
    const v = validateBatch(msg);
    const refuse = (error) => ({ ok: false, error, batchId: v.batchId, results: [] });
    if (!fromMap(sender)) return Promise.resolve(refuse("Only the Nova Havens map can use Send all."));
    if (!v.ok) return Promise.resolve(refuse(v.error));
    const already = running.get(v.batchId);
    if (already) return already; // the same batch again while it is being worked: one answer for both
    const answer = work(v, sender?.tab?.windowId, refuse).catch(() => refuse("Something went wrong in the extension. Check the open tabs before trying again."));
    running.set(v.batchId, answer);
    answer.then(() => running.delete(v.batchId));
    return answer;
  }

  async function work({ batchId, items }, windowId, refuse) {
    let before;
    try { before = await d.batches.get(batchId); } catch { return refuse("The extension could not read its notes, so nothing was opened."); }
    // A batch is never worked twice: a repeat gets the first answer. One that started and never finished (the
    // browser stopped the worker) may have pressed Send, so it is not started again either.
    if (before) return before.answer ?? refuse("This batch was started before and did not finish. Check the tabs it opened. Nothing new was opened.");
    try { await d.batches.put(batchId, { at: d.now(), answer: null }); } catch { return refuse("The extension could not keep its notes, so nothing was opened."); }
    const send = await sendOn();
    const results = await pool(items, d.atOnce, (item) => workItem(item, send, windowId));
    const answer = { ok: true, batchId, results };
    try { await d.batches.put(batchId, { at: d.now(), answer }); } catch { /* the answer still goes back */ }
    return answer;
  }

  const result = (homeId, filled, sent, error) => (error ? { homeId, filled, sent, error } : { homeId, filled, sent });

  /**
   * One listing, never throws. A home is worked by one batch at a time: every tap on the map is a batch of its own,
   * and two of them must never both press Send for the same home. A second batch that carries a home while the first
   * is still waiting on it opens nothing for that home.
   */
  async function workItem(item, send, windowId) {
    if (working.has(item.homeId)) return result(item.homeId, false, false, STILL_OPEN);
    working.add(item.homeId);
    try {
      return await openAndWait(item, send, windowId);
    } finally {
      working.delete(item.homeId);
    }
  }

  /** Open the listing and wait for its page to say what happened. */
  async function openAndWait(item, send, windowId) {
    const draft = fingerprint(item.draft);
    let earlier;
    try { earlier = await d.homes.get(item.homeId); } catch { return result(item.homeId, false, false, "The extension could not read its notes, so this listing was not opened."); }
    const same = !!earlier && earlier.draft === draft;
    // This same message already went to this home (an earlier batch): say so again and open nothing.
    if (same && earlier.state === "sent") return result(item.homeId, true, true);
    // Send was pressed for it before and the page never confirmed: open it for the person, never press again.
    const held = same && earlier.state === "pressed";
    let tabId;
    try { tabId = await d.openTab(item.url, windowId); } catch { return result(item.homeId, false, false, "The listing could not be opened."); }
    return new Promise((resolve) => {
      live.set(tabId, { homeId: item.homeId, draft: item.draft, url: item.url, host: hostOf(item.url), fingerprint: draft,
                        send: send && !held, held, pressed: false, filled: false, started: d.now(), timer: null, resolve });
      arm(tabId);
    });
  }

  /** (Re)starts the wait for a tab: it ends when the tab stays silent too long, or when the listing's time is up. */
  function arm(tabId) {
    const job = live.get(tabId);
    if (!job) return;
    d.cancel(job.timer);
    const left = Math.min(d.quietMs, job.started + d.itemMaxMs - d.now());
    job.timer = d.later(() => finish(tabId, job.pressed ? { filled: true, sent: false, error: NOT_CONFIRMED }
                                                         : { filled: job.filled, sent: false, error: "The page did not answer in time." }),
                        Math.max(0, left));
  }

  /** Ends the wait for a tab with what is known. A tab whose message went is closed; any other stays open. */
  async function finish(tabId, r, tabGone = false) {
    const job = live.get(tabId);
    if (!job) return;
    live.delete(tabId);
    d.cancel(job.timer);
    const sent = r.sent === true && job.pressed; // a page can't claim a send this worker never allowed
    const filled = sent || r.filled === true || job.filled;
    try {
      if (sent) {
        await d.homes.put(job.homeId, { at: d.now(), draft: job.fingerprint, state: "sent" });
        if (!tabGone) await d.closeTab(tabId);
      } else if (!filled && !job.pressed && !tabGone) {
        // The box was never found (often: not signed in). Keep the draft for this tab so it drops in, once, when
        // the person gets back to the listing. That later fill never sends.
        await d.leftovers.put(tabId, { homeId: job.homeId, draft: job.draft, url: job.url });
      }
    } catch { /* the answer below still stands */ }
    const error = typeof r.error === "string" && r.error ? r.error.slice(0, 200) : job.held ? PRESSED_BEFORE : undefined;
    job.resolve(sent ? result(job.homeId, true, true) : result(job.homeId, filled, false, error));
  }

  /** A message from a listing tab's page script. `url` is the page it came from. */
  async function fromTab(msg, tabId, url) {
    const job = live.get(tabId);
    if (msg?.type === "ready") {
      if (job) {
        if (hostOf(url) !== job.host) return null; // the tab left the listing's site: nothing to do there
        arm(tabId);
        return { homeId: job.homeId, draft: job.draft, batch: true, send: job.send, pressed: job.pressed, held: job.held };
      }
      let left = null;
      try { left = await d.leftovers.get(tabId); } catch { left = null; }
      if (!left || pageOf(left.url) !== pageOf(url)) return null;
      try { await d.leftovers.drop(tabId); } catch { return null; }
      return { homeId: left.homeId, draft: left.draft }; // a plain job: filled for the person, never sent
    }
    if (msg?.type === "press-send") {
      // The page asks before it presses Send. Yes is said once per listing, and only while the setting is on.
      if (!job || !job.send || job.pressed || hostOf(url) !== job.host) return false;
      job.send = false; // one ask per listing, whatever the answer turns out to be
      job.filled = true;
      arm(tabId);
      if (!(await sendOn())) return false; // read again at the moment of the press
      if (live.get(tabId) !== job) return false;
      try { await d.homes.put(job.homeId, { at: d.now(), draft: job.fingerprint, state: "pressed" }); } catch { return false; }
      if (live.get(tabId) !== job) return false; // its time ran out meanwhile: no press
      job.pressed = true;
      return true;
    }
    if (msg?.type === "batch-result") {
      if (!job) return null;
      await finish(tabId, msg);
      return true;
    }
    return null;
  }

  /** The person closed a tab: stop waiting for it and forget its draft. */
  async function tabClosed(tabId) {
    const job = live.get(tabId);
    if (job) await finish(tabId, job.pressed ? { filled: true, sent: false, error: NOT_CONFIRMED } : { filled: job.filled, sent: false, error: "The tab was closed." }, true);
    try { await d.leftovers.drop(tabId); } catch { /* nothing kept */ }
  }

  return { sendBatch, fromTab, tabClosed };
}

const REAL_CLOCK = { later: (fn, ms) => setTimeout(fn, ms), cancel: (handle) => clearTimeout(handle), now: () => Date.now() };

/** Wires the rules to the browser. Everything chrome.* is here. `clock` is swapped only by the tests. */
function start(chrome, clock = REAL_CLOCK) {
  const pending = new Map(); // tabId -> {homeId, draft}

  const local = chrome.storage.local;
  const session = chrome.storage.session;
  // Only the extension's own pages and this worker may read or change what is kept here, the Send all setting
  // included: scripts on listing pages get no access.
  try { local.setAccessLevel?.({ accessLevel: "TRUSTED_CONTEXTS" })?.catch?.(() => {}); } catch { /* older Chrome */ }

  /** Records under one prefix in chrome.storage.local; the oldest go once there are more than KEEP. */
  const kept = (prefix) => ({
    get: async (id) => (await local.get(prefix + id))[prefix + id] ?? null,
    put: async (id, record) => {
      await local.set({ [prefix + id]: record });
      const all = await local.get(null);
      const keys = Object.keys(all).filter((k) => k.startsWith(prefix));
      if (keys.length > KEEP) await local.remove(keys.sort((a, b) => (all[a]?.at || 0) - (all[b]?.at || 0)).slice(0, keys.length - KEEP));
    },
  });

  const bridge = createBridge({
    openTab: async (url, windowId) => (await chrome.tabs.create(windowId === undefined ? { url, active: false } : { url, active: false, windowId })).id,
    closeTab: (tabId) => chrome.tabs.remove(tabId),
    sendOn: async () => (await local.get(SEND_SETTING))[SEND_SETTING] === true,
    batches: kept("batch:"),
    homes: kept("home:"),
    leftovers: {
      get: async (tabId) => (await session.get("left:" + tabId))["left:" + tabId] ?? null,
      put: (tabId, job) => session.set({ ["left:" + tabId]: job }),
      drop: (tabId) => session.remove("left:" + tabId),
    },
    later: clock.later,
    cancel: clock.cancel,
    now: clock.now,
    quietMs: QUIET_MS,
    itemMaxMs: ITEM_MAX_MS,
    atOnce: OPEN_AT_ONCE,
  });

  chrome.runtime.onMessageExternal.addListener((msg, sender, reply) => {
    if (msg?.type === "send-batch") {
      const batchId = typeof msg.batchId === "string" ? msg.batchId : "";
      bridge.sendBatch(msg, sender).then(reply, () => reply({ ok: false, error: "Something went wrong in the extension.", batchId, results: [] }));
      return true;
    }
    if (msg?.type !== "open-listing" || !/^https:\/\//.test(msg.url || "")) return reply({ ok: false });
    chrome.windows.getCurrent((cur) => {
      const width = 520;
      chrome.windows.create(
        { url: msg.url, type: "popup", width, height: cur.height, left: (cur.left || 0) + cur.width - width, top: cur.top },
        (w) => { pending.set(w.tabs[0].id, { homeId: msg.homeId, draft: String(msg.draft || "").slice(0, 2000), mapTab: sender.tab?.id }); reply({ ok: true }); }
      );
    });
    return true;
  });

  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    const tabId = sender.tab?.id;
    // A listing opened with open-listing: its page gets the draft to fill in, and nothing else.
    if (msg?.type === "ready" && pending.has(tabId)) return reply(pending.get(tabId));
    if (msg?.type === "replies") {
      const p = pending.get(tabId);
      if (p?.mapTab) chrome.tabs.sendMessage(p.mapTab, { type: "landlord-replies", homeId: p.homeId, replies: msg.replies });
      return;
    }
    if (!TAB_MESSAGES.includes(msg?.type)) return;
    const no = msg.type === "press-send" ? false : null;
    if (tabId === undefined || pending.has(tabId)) return reply(no); // never a yes to Send for an open-listing window
    bridge.fromTab(msg, tabId, sender.url || sender.tab?.url || "").then(reply, () => reply(no));
    return true;
  });

  chrome.tabs.onRemoved?.addListener((tabId) => { bridge.tabClosed(tabId); });
}

if (typeof chrome !== "undefined" && chrome.runtime?.onMessageExternal) start(chrome);

if (typeof module !== "undefined") {
  module.exports = { validateBatch, createBridge, start, fromMap, fingerprint, pool, listingUrl,
                     MAP_ORIGIN, BATCH_HOSTS, BATCH_MAX, DRAFT_MAX, SEND_SETTING, QUIET_MS, ITEM_MAX_MS, OPEN_AT_ONCE };
}
