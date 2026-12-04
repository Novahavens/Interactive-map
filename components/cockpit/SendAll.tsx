"use client";

import { Send } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  createTeller, readSendAllReply, sendAllItem, sendAllNote, untoldNote, type AgentTold, type PostAgentEvent, type SendAllResult,
} from "@/lib/agent-graph";
import { sendAllBatch, sendAllTapId, type CockpitHome } from "@/lib/cockpit";
import { NAME_KEY, tidyName } from "@/lib/mine";
import { cn } from "@/lib/utils";

/** The Nova Havens messenger extension's id (set once the extension is installed on searchers' Chrome). */
const EXTENSION_ID = process.env.NEXT_PUBLIC_NH_EXTENSION_ID ?? "";

type ChromeRuntime = { sendMessage: (id: string, msg: unknown, cb: (r: unknown) => void) => void; lastError?: unknown };
const runtime = (): ChromeRuntime | null =>
  (typeof window !== "undefined" && (window as unknown as { chrome?: { runtime?: ChromeRuntime } }).chrome?.runtime) || null;

/** The name this device remembers (the one the search switch and Edit use). "" when there is none. */
function readName(): string {
  try {
    return tidyName(localStorage.getItem(NAME_KEY) ?? "");
  } catch {
    return "";
  }
}

/** Records a person's action for the agent, the way the property panel does (POST /api/claim/:claimId/agent/event). */
const postEvent: PostAgentEvent = async (claimId, body) => {
  try {
    const res = await fetch(`/api/claim/${encodeURIComponent(claimId)}/agent/event`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    return res.ok;
  } catch {
    return false;
  }
};

const SMALL_BUTTON = "h-8 rounded-md border border-line bg-surface px-3 text-[13px] disabled:cursor-not-allowed disabled:opacity-50";

/**
 * Send all (Fuzz, 1 Dec 2026: one tap per batch): listings with no phone number anywhere get a drafted site message.
 * The searcher reviews the batch and confirms once; the extension sends each one from their own signed-in account.
 * Nothing is sent from here: this only hands the batch to the extension, and the extension only fills the boxes
 * until its own send setting is turned on after go-live.
 *
 * The agent is told about every message that went, so the home moves on from the site-message step: at once for a
 * listing the extension reports as sent, and for a listing it only filled in, when the person presses "I sent it"
 * for that one home. Then the panel reloads. The parent mounts this once per claim (`key={claimId}`), so what was
 * told is remembered for as long as the claim stays open.
 */
export default function SendAll({ claimId, homes, onSent, className }: { claimId: string; homes: CockpitHome[]; onSent?: () => void; className?: string }) {
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<"idle" | "sending" | "done" | "error">("idle");
  const [note, setNote] = useState("");
  /** The batch that was handed over and what came of each listing; the list keeps showing it while the panel reloads. */
  const [worked, setWorked] = useState<{ items: { homeId: string; url: string; draft: string }[]; results: Record<string, SendAllResult> } | null>(null);
  /** Posts each home once and remembers it. `told` mirrors it: every home whose message went, and whether the agent knows. */
  const [teller] = useState(() => createTeller(claimId, postEvent, readName));
  const [told, setTold] = useState<ReadonlyMap<string, AgentTold>>(() => new Map());
  /** Homes being told again after a failed post (the note stays up meanwhile). */
  const [retrying, setRetrying] = useState<string[]>([]);
  const alive = useRef(true);
  /** True from the tap until the extension answers, so two quick taps hand over one batch. */
  const handing = useRef(false);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);

  // A home whose message went is not offered again, even before the reloaded panel says so.
  const batch = sendAllBatch(claimId, homes.map((h) => (told.has(h.homeKey) ? { ...h, siteMessageSent: true } : h)));
  const n = batch.items.length;
  const titles = Object.fromEntries(homes.map((h) => [h.homeKey, h.title]));
  const rt = runtime();
  const ready = Boolean(EXTENSION_ID && rt);
  const items = worked?.items ?? batch.items;
  /** Homes whose message went but the agent could not be told about. */
  const untold = [...new Set([...retrying, ...[...told].filter(([, t]) => t === "untold").map(([k]) => k)])];

  /** Tells the agent these messages went, then reloads the panel when something was recorded (or `always`). */
  const tell = async (homeKeys: string[], always = false) => {
    const { told: recorded } = await teller.tell(homeKeys, () => { if (alive.current) setTold(teller.state()); });
    if (alive.current && (always || recorded.length > 0)) onSent?.();
  };

  const tellAgain = async () => {
    const keys = untold;
    setRetrying(keys);
    await tell(keys);
    if (alive.current) setRetrying([]);
  };

  const confirm = () => {
    if (!rt || !EXTENSION_ID || !n || handing.current) return;
    handing.current = true;
    const sending = batch.items;
    // Every tap is a batch of its own: the extension never works the same id twice.
    const batchId = sendAllTapId(batch.batchId, Date.now(), Math.random());
    setState("sending");
    rt.sendMessage(EXTENSION_ID, { type: "send-batch", batchId, items: sending, tapped: true }, (r) => {
      void rt.lastError; // read, so Chrome does not log an unanswered message as an error
      handing.current = false;
      if (!alive.current) return;
      const res = readSendAllReply(r, sending.map((i) => i.homeId));
      if (!res.ok) { setState("error"); setNote(res.error ?? "The Nova Havens extension didn't answer."); return; }
      setState("done");
      setWorked({ items: sending, results: Object.fromEntries(res.results.map((x) => [x.homeId, x])) });
      setNote(sendAllNote(res.sent.length, sending.length));
      void tell(res.sent, true);
    });
  };

  return (
    <div className={cn("flex flex-col gap-2", className)}>
      <button type="button" disabled={!n} onClick={() => { setOpen(true); setState("idle"); setNote(""); setWorked(null); }}
              className="inline-flex h-8 w-fit items-center gap-1.5 rounded-md border border-line bg-surface px-3 text-[13px] font-medium disabled:cursor-not-allowed disabled:opacity-50">
        <Send className="h-3.5 w-3.5" aria-hidden="true" />
        {n ? `Send all site messages (${n})` : "No site messages to send"}
      </button>
      {open && (
        <div role="dialog" aria-label="Send all site messages" className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-3">
          <p className="m-0 text-[13px]">
            These listings show no phone number, and none was found online. Each message goes from your own signed-in account.
            Replies come back to this claim.
          </p>
          <ul className="m-0 flex list-none flex-col gap-2 p-0">
            {items.map((it) => {
              const result = worked?.results[it.homeId];
              const title = titles[it.homeId] ?? it.homeId;
              const view = result ? sendAllItem(result, told.get(it.homeId)) : null;
              return (
                <li key={it.homeId} className="rounded-md border border-line p-2">
                  <div className="text-[12px] font-medium text-muted">{title}</div>
                  <p className="m-0 mt-1 whitespace-pre-wrap break-words text-[12.5px]">{it.draft}</p>
                  {view && (
                    <div className="mt-1 flex flex-wrap items-center justify-between gap-2">
                      <p data-send-result={view.state} className={cn("m-0 min-w-0 flex-1 text-[12px]", view.state === "sent" || view.state === "recorded" ? "text-ok-ink" : "text-amber-ink")}>
                        {view.line}
                      </p>
                      {(view.canSay || view.saying) && (
                        <button type="button" data-send-mine onClick={() => void tell([it.homeId])} disabled={view.saying} className={SMALL_BUTTON}>
                          {view.saying ? "Recording…" : <>I sent it<span className="sr-only">: {title}</span></>}
                        </button>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          {!worked && batch.skipped.length > 0 && <p className="m-0 text-[12px] text-muted">Left out: {batch.skipped.map((s) => `${titles[s.homeKey] ?? s.homeKey} (${s.reason})`).join("; ")}</p>}
          {!ready && <p className="m-0 text-[12px] text-amber-ink">Install the Nova Havens extension in Chrome to send from here.</p>}
          {note && <p role="status" className={cn("m-0 text-[12.5px]", state === "error" ? "text-bad-ink" : "text-ok-ink")}>{note}</p>}
          {untold.length > 0 && (
            <div data-send-untold className="flex flex-wrap items-center gap-2">
              <p role="alert" className="m-0 min-w-0 flex-1 text-[12.5px] text-bad-ink">{untoldNote(untold.map((k) => titles[k] ?? k))}</p>
              <button type="button" onClick={() => void tellAgain()} disabled={retrying.length > 0} className={SMALL_BUTTON}>
                {retrying.length > 0 ? "Telling the agent…" : "Tell the agent again"}
              </button>
            </div>
          )}
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" onClick={() => setOpen(false)} className="h-8 rounded-md border border-line bg-surface px-3 text-[13px]">
              {state === "done" ? "Close" : "Cancel"}
            </button>
            {state !== "done" && (
              <button type="button" onClick={confirm} disabled={!ready || !n || state === "sending"}
                      className="h-8 rounded-md bg-ink px-3 text-[13px] font-medium text-bg disabled:cursor-not-allowed disabled:opacity-50">
                {state === "sending" ? "Sending…" : `Send ${n} message${n === 1 ? "" : "s"}`}
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
