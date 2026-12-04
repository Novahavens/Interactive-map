"use client";

import { Send } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  readSendAllReply, reportSiteMessagesSent, sendAllLine, sendAllNote, untoldNote, type PostAgentEvent, type SendAllResult,
} from "@/lib/agent-graph";
import { sendAllBatch, type CockpitHome } from "@/lib/cockpit";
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

/**
 * Send all (Fuzz, 1 Dec 2026: one tap per batch): listings with no phone number anywhere get a drafted site message.
 * The searcher reviews the batch and confirms once; the extension sends each one from their own signed-in account.
 * Nothing is sent from here: this only hands the batch to the extension, and the extension only fills the boxes
 * until its own send setting is turned on after go-live. For every listing the extension reports as sent, the agent
 * is told (so the home moves on from the site-message step), and then the panel reloads.
 */
export default function SendAll({ claimId, homes, onSent, className }: { claimId: string; homes: CockpitHome[]; onSent?: () => void; className?: string }) {
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<"idle" | "sending" | "done" | "error">("idle");
  const [note, setNote] = useState("");
  /** The batch that was handed over and what came of each listing; the list keeps showing it while the panel reloads. */
  const [worked, setWorked] = useState<{ items: { homeId: string; url: string; draft: string }[]; results: Record<string, SendAllResult> } | null>(null);
  /** Homes whose message went but the agent could not be told about. */
  const [untold, setUntold] = useState<string[]>([]);
  const [telling, setTelling] = useState(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);

  const batch = sendAllBatch(claimId, homes);
  const n = batch.items.length;
  const titles = Object.fromEntries(homes.map((h) => [h.homeKey, h.title]));
  const rt = runtime();
  const ready = Boolean(EXTENSION_ID && rt);
  const items = worked?.items ?? batch.items;

  /** Tells the agent about each sent message, then reloads the panel. A message that went stays shown as sent. */
  const tell = async (homeKeys: string[]) => {
    if (homeKeys.length) {
      setTelling(true);
      const failed = await reportSiteMessagesSent(claimId, homeKeys, postEvent, readName());
      if (!alive.current) return;
      setTelling(false);
      setUntold(failed);
    }
    onSent?.();
  };

  const confirm = () => {
    if (!rt || !EXTENSION_ID) return;
    const sending = batch.items;
    setState("sending");
    rt.sendMessage(EXTENSION_ID, { type: "send-batch", batchId: batch.batchId, items: sending, tapped: true }, (r) => {
      void rt.lastError; // read, so Chrome does not log an unanswered message as an error
      if (!alive.current) return;
      const res = readSendAllReply(r, sending.map((i) => i.homeId));
      if (!res.ok) { setState("error"); setNote(res.error ?? "The Nova Havens extension didn't answer."); return; }
      setState("done");
      setWorked({ items: sending, results: Object.fromEntries(res.results.map((x) => [x.homeId, x])) });
      setNote(sendAllNote(res.sent.length, sending.length));
      void tell(res.sent);
    });
  };

  return (
    <div className={cn("flex flex-col gap-2", className)}>
      <button type="button" disabled={!n} onClick={() => { setOpen(true); setState("idle"); setNote(""); setWorked(null); setUntold([]); }}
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
              return (
                <li key={it.homeId} className="rounded-md border border-line p-2">
                  <div className="text-[12px] font-medium text-muted">{titles[it.homeId] ?? it.homeId}</div>
                  <p className="m-0 mt-1 whitespace-pre-wrap break-words text-[12.5px]">{it.draft}</p>
                  {result && (
                    <p data-send-result={result.sent ? "sent" : "open"} className={cn("m-0 mt-1 text-[12px]", result.sent ? "text-ok-ink" : "text-amber-ink")}>
                      {sendAllLine(result)}
                    </p>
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
              <button type="button" onClick={() => void tell(untold)} disabled={telling} className="h-8 rounded-md border border-line bg-surface px-3 text-[13px] disabled:cursor-not-allowed disabled:opacity-50">
                {telling ? "Telling the agent…" : "Tell the agent again"}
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
