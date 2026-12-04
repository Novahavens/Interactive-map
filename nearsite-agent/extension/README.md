# Messenger bridge (unpublished)

Lets a searcher message landlords through the listing site's own messenger without leaving the map. The messages go from the searcher's own signed-in account, in their own browser. Version 0.2.0.

Set up for the map at https://nova-havens-map.vercel.app. Only that site can talk to the extension.

## One listing: Message landlord

1. In the map, the home's "Message landlord" button calls `chrome.runtime.sendMessage(EXTENSION_ID, {type:"open-listing", homeId, url, draft})`.
2. The extension opens the listing in a narrow window docked beside the map and fills the message box with the draft.
3. The person reads it and presses Send. On this path the extension never presses Send, whatever its setting says.
4. The extension reads the visible thread every 30 seconds and passes new text back to the map, where the outreach agent maps the answers onto the home.

Why not an iframe: listing sites block being framed and their sign-in cookies don't work inside another site's frame.

## Many listings: Send all

The map's "Send all site messages" button hands over one batch after the person's one tap:

```
ask:    { type: "send-batch", batchId, items: [{ homeId, url, draft }], tapped: true }
answer: { ok, error?, batchId, results: [{ homeId, filled, sent, error? }] }
```

Before anything opens, the whole batch is checked. It is refused with a plain reason, and nothing opens, when:

- `tapped` is not exactly `true`
- there are no items, or more than 10
- a listing is not an `https` page on www.furnishedfinder.com or www.zillow.com
- a draft is empty or longer than 2,000 characters
- a home is in the batch twice, or the ask did not come from the map

Then each listing opens in its own background tab, three at a time, and its message box is filled with the draft. Text the site put in the box is replaced. Words the person typed themselves are never touched: that listing is reported as not filled.

### The send setting

Whether the extension presses Send is its own setting, kept in the browser (`chrome.storage.local`). It is off until a person turns it on.

- To change it: Chrome, Extensions, Nova Havens Messenger Bridge, Details, Extension options. Tick or untick "Press Send for me when I use Send all on the map".
- Nothing else can change it. The map cannot, a listing page cannot, and no message to the extension can.
- **Off (the default):** the boxes are filled, the tabs stay open, and the person presses Send in each one. Every item comes back `sent: false`.
- **On:** the extension presses the site's Send button once per listing. It reports `sent: true` only when the page then shows that the message went (a "message sent" note, or the draft showing in the thread with the box emptied). Those tabs are closed. Any other tab stays open for the person to finish.

It never presses Send when it is not sure: no button whose words are plainly "Send" inside the message form, more than one such button, a box that changed since it was filled, or a page on another site. The setting is read again at the moment of each press, so turning it off stops a batch that is already running.

### Asking twice

The map gives every tap on Send its own `batchId` (the claim, its homes, and a part that is new on each tap). So a person who closed the tabs without sending can tap again and the listings open again. Two rules keep that safe:

- **The same `batchId` again** gets the first answer back. Nothing opens and nothing is pressed. This still holds after the browser restarts. A batch that was started but never finished (the browser closed halfway) is refused the second time, with a note to check the tabs it opened.
- **The same home again, under a new `batchId`**, is where a second send is stopped. The extension remembers each home it pressed Send for:
  - the same home and the same draft, and the message went: it is reported as sent again, and nothing opens;
  - Send was pressed but the page never confirmed it: the listing is opened and filled only, with a note to check the sent messages first;
  - the first batch is still waiting on that listing: nothing opens for it, and the answer says it is still open from the last Send all;
  - the home was only filled in before (the setting was off): it opens and is filled again.

The extension never presses Send twice for the same home and draft. What it cannot know is a Send the person pressed by hand: the map covers that with its "I sent it" button, after which the home is left out of the next batch.

### What a result means

| `filled` | `sent` | Meaning |
| --- | --- | --- |
| true | true | Send was pressed and the page showed the message went. The tab was closed. |
| true | false | The box holds the draft. The tab is open for the person to press Send. `error` says why when the setting was on. |
| false | false | The box was not filled. `error` says why (box not found, the page did not answer in time, the tab was closed). |

A listing gets up to 60 seconds. If its page has not shown a message box by then, the tab stays open and the draft drops in when the person opens the message form.

## Selectors are a first guess

Furnished Finder refused the cloud browser (Cloudflare), and the message boxes sit behind each site's sign-in, so nothing here could be checked against the real sites. That goes for the message box, the thread, **the Send button and the "message sent" note** alike.

Before the send setting is turned on for anyone, check each site once in a signed-in Chrome and adjust `SITES`, `SEND_LABEL` and `SENT_TEXT` in `content.js`:

1. Leave the setting off. Use Send all on a test claim and see that the box is filled on Furnished Finder and on Zillow.
2. Look at the Send button: it must sit in the same form (or dialog) as the box and read "Send", "Send message" or similar. Look at what the page shows after a message goes.
3. Only then turn the setting on, send one message to a listing you control, and see that the result comes back as sent.

If the box isn't found on the one-listing path, the extension puts the draft on the clipboard and tells the person to paste it, so that path still works while selectors are tuned. A wrong Send selector fails safe: nothing is pressed and the tab stays open.

## Files

- `manifest.json`: permissions and which sites it runs on. No site was added for Send all.
- `background.js`: checks a batch, opens tabs, decides whether a press is allowed, remembers what was done.
- `content.js`: runs on the listing page. Fills the box, presses Send when allowed, reads whether it went.
- `options.html`, `options.js`: the one setting.

## Try it

Chrome, Extensions, Developer mode, Load unpacked, pick this folder. Don't publish it to the Chrome Web Store without the owner's go-ahead.

## Tests

No browser and no listing site is used: the tests run on jsdom pages and a stand-in for Chrome (`fake-chrome.cjs`). They need jsdom, as `nearsite-agent/scripts/verify_all.sh` installs it.

```
JSDOM_DIR=/tmp/nearsite-test-deps node --test nearsite-agent/extension/content.test.cjs
JSDOM_DIR=/tmp/nearsite-test-deps node --test nearsite-agent/extension/background.test.cjs
```

- `content.test.cjs`: finds the box, falls back safely, never overwrites typed text, presses Send zero times with the setting off and exactly once with it on, and reports sent only on the page's word.
- `background.test.cjs`: every refusal opens nothing, a repeated batch opens nothing, the setting can only be changed on the options page, and the one-listing path is as it was.
