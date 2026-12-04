// A stand-in for the browser, for the extension's tests. Nothing here opens a real page or reaches a real site.
//
//   const fake = fakeChrome({ local: { sendAllPressesSend: true } });
//   start(fake.chrome);                                  // the real background worker, on the fake browser
//   const reply = await fake.fromMap({ type: "send-batch", ... });
//   await fake.fromTab(tabId, { type: "ready" });        // what a listing tab's page script would say
//
// With `pages` (url -> { html, setup(window) }) and `JSDOM`, every opened tab becomes a jsdom page that runs the
// real content.js, so a test can drive the whole path from the map's message to the Send button.
const fs = require("node:fs");
const path = require("node:path");

const MAP = "https://nova-havens-map.vercel.app";
const CONTENT = fs.readFileSync(path.join(__dirname, "content.js"), "utf8");
const copy = (v) => (v === undefined ? undefined : structuredClone(v));
/** Lets everything already queued (promises, page loads) run. Uses setImmediate, which the tests never fake. */
const settle = async (turns = 6) => { for (let i = 0; i < turns; i++) await new Promise((go) => setImmediate(go)); };

function fakeChrome({ local = {}, session = {}, pages = null, JSDOM = null, breakLocal = null } = {}) {
  const listeners = { external: [], message: [], removed: [] };
  const store = { local: copy(local), session: copy(session) };
  const calls = { tabsCreate: [], windowsCreate: [], tabsRemove: [], tabsSendMessage: [], localSet: [], accessLevel: [] };
  const tabs = new Map(); // tabId -> { url, window? }
  let nextTab = 101;

  const area = (name) => ({
    async get(keys) {
      if (name === "local" && breakLocal?.get) throw new Error("storage is broken");
      const all = store[name];
      if (keys === null || keys === undefined) return copy(all);
      const out = {};
      for (const k of [].concat(keys)) if (k in all) out[k] = copy(all[k]);
      return out;
    },
    async set(items) {
      if (name === "local" && breakLocal?.set) throw new Error("storage is broken");
      if (name === "local") calls.localSet.push(copy(items));
      Object.assign(store[name], copy(items));
    },
    async remove(keys) {
      for (const k of [].concat(keys)) delete store[name][k];
    },
    async setAccessLevel(level) {
      calls.accessLevel.push({ area: name, ...level });
    },
  });

  /** Sends a message the way the browser would and resolves with the reply (undefined when nobody answers). */
  const deliver = (fns, msg, sender) => new Promise((resolve) => {
    let answered = false;
    const reply = (r) => { if (!answered) { answered = true; resolve(copy(r)); } };
    const kept = fns.map((fn) => fn(copy(msg), sender, reply));
    if (!answered && !kept.includes(true)) resolve(undefined);
  });
  const fromMap = (msg, sender = { origin: MAP, url: MAP + "/", tab: { id: 1, windowId: 7 } }) => deliver(listeners.external, msg, sender);
  const fromTab = (tabId, msg, url) => deliver(listeners.message, msg, { tab: { id: tabId }, url: url ?? tabs.get(tabId)?.url });

  function openPage(tabId, url) {
    const page = pages?.[url];
    if (!page || !JSDOM || !tabs.has(tabId)) return;
    const dom = new JSDOM(page.html, { url, runScripts: "outside-only", pretendToBeVisual: true });
    const w = dom.window;
    w.chrome = { runtime: { lastError: undefined, sendMessage: (m, cb) => { fromTab(tabId, m, w.location.href).then((r) => cb && cb(r)); } } };
    page.setup?.(w, tabId);
    tabs.get(tabId).window = w;
    w.eval(CONTENT); // the real page script, as the browser would run it on the listing
  }
  const newTab = (url) => {
    const id = nextTab++;
    tabs.set(id, { url });
    setImmediate(() => openPage(id, url));
    return id;
  };

  const chrome = {
    runtime: {
      lastError: undefined,
      onMessageExternal: { addListener: (fn) => listeners.external.push(fn) },
      onMessage: { addListener: (fn) => listeners.message.push(fn) },
    },
    storage: { local: area("local"), session: area("session") },
    tabs: {
      async create(opts) {
        calls.tabsCreate.push(copy(opts));
        return { id: newTab(opts.url), windowId: opts.windowId ?? 1 };
      },
      async remove(tabId) {
        calls.tabsRemove.push(tabId);
        closeTab(tabId);
      },
      sendMessage(tabId, msg) {
        calls.tabsSendMessage.push([tabId, copy(msg)]);
      },
      onRemoved: { addListener: (fn) => listeners.removed.push(fn) },
    },
    windows: {
      getCurrent(cb) {
        cb({ left: 0, top: 0, width: 1400, height: 900 });
      },
      create(opts, cb) {
        calls.windowsCreate.push(copy(opts));
        cb({ tabs: [{ id: newTab(opts.url) }] });
      },
    },
  };

  /** The tab goes away (the worker closed it, or a person did). */
  function closeTab(tabId) {
    const tab = tabs.get(tabId);
    if (!tab) return;
    tab.window?.close();
    tabs.delete(tabId);
    for (const fn of listeners.removed) fn(tabId, {});
  }

  return {
    chrome, calls, store, fromMap, fromTab, closeTab,
    /** Ids of the tabs that are open, oldest first. */
    openTabs: () => [...tabs.keys()],
    page: (tabId) => tabs.get(tabId)?.window ?? null,
    /** Closes every page so no timer of theirs outlives the test. */
    shutdown: () => { for (const id of [...tabs.keys()]) { tabs.get(id).window?.close(); tabs.delete(id); } },
  };
}

/** A clock the test moves by hand: `tick(ms)` runs whatever came due, in order. */
function manualClock() {
  let now = 0;
  let last = 0;
  const timers = new Map();
  return {
    later: (fn, ms) => { timers.set(++last, { at: now + ms, fn }); return last; },
    cancel: (handle) => { timers.delete(handle); },
    now: () => now,
    tick(ms) {
      const end = now + ms;
      for (;;) {
        const due = [...timers].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
        if (!due) break;
        now = due[1].at;
        timers.delete(due[0]);
        due[1].fn();
      }
      now = end;
    },
  };
}

module.exports = { fakeChrome, manualClock, settle, MAP };
