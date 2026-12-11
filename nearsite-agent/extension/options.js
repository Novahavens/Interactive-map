// The extension's one setting: whether Send all presses Send. Off unless a person ticks the box on this page.
// Nothing else writes it: the background worker only reads it, and the map has no message that changes it.
const SEND_SETTING = "sendAllPressesSend";

/** Shows the setting in the tick box and saves a change. `area` is chrome.storage.local (or a stand-in with get and set). */
async function initOptions(doc, area) {
  const box = doc.getElementById("send-on");
  const state = doc.getElementById("state");
  const say = (on) => {
    state.textContent = on
      ? "On: Send all presses Send once for each listing in a batch you confirm on the map."
      : "Off: Send all only fills in each message. You press Send yourself.";
  };
  let on = false;
  try { on = (await area.get(SEND_SETTING))[SEND_SETTING] === true; } catch { on = false; }
  box.checked = on;
  box.disabled = false;
  say(on);
  box.addEventListener("change", async () => {
    const want = box.checked === true;
    try {
      await area.set({ [SEND_SETTING]: want });
      say(want);
    } catch {
      box.checked = !want;
      state.textContent = "That could not be saved. Try again.";
    }
  });
}

if (typeof chrome !== "undefined" && chrome.storage?.local && typeof document !== "undefined") initOptions(document, chrome.storage.local);

if (typeof module !== "undefined") module.exports = { initOptions, SEND_SETTING };
