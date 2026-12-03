"use client";

import { Send } from "lucide-react";
import { useState } from "react";
import { sendAllBatch, type CockpitHome } from "@/lib/cockpit";
import { cn } from "@/lib/utils";

/** The Nova Havens messenger extension's id (set once the extension is installed on searchers' Chrome). */
const EXTENSION_ID = process.env.NEXT_PUBLIC_NH_EXTENSION_ID ?? "";

type ChromeRuntime = { sendMessage: (id: string, msg: unknown, cb: (r: unknown) => void) => void; lastError?: unknown };
const runtime = (): ChromeRuntime | null =>
  (typeof window !== "undefined" && (window as unknown as { chrome?: { runtime?: ChromeRuntime } }).chrome?.runtime) || null;

/**
 * Send all (Fuzz, 1 Dec 2026: one tap per batch): listings with no phone number anywhere get a drafted site message.
 * The searcher reviews the batch and confirms once; the extension sends each one from their own signed-in account.
 * Nothing is sent from here: this only hands the batch to the extension, and the extension only fills the boxes
 * until its own send setting is turned on after go-live.
 */
export default function SendAll({ claimId, homes, onSent, className }: { claimId: string; homes: CockpitHome[]; onSent?: () => void; className?: string }) {
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<"idle" | "sending" | "done" | "error">("idle");
  const [note, setNote] = useState("");
  const batch = sendAllBatch(claimId, homes);
  const n = batch.items.length;
  const titles = Object.fromEntries(homes.map((h) => [h.homeKey, h.title]));
  const rt = runtime();
  const ready = Boolean(EXTENSION_ID && rt);

  const confirm = () => {
    if (!rt || !EXTENSION_ID) return;
    setState("sending");
    rt.sendMessage(EXTENSION_ID, { type: "send-batch", batchId: batch.batchId, items: batch.items, tapped: true }, (r) => {
      const res = r as { ok?: boolean; error?: string; results?: { sent: boolean }[] } | undefined;
      if (!res?.ok) { setState("error"); setNote(res?.error ?? "The Nova Havens extension didn't answer."); return; }
      const sent = (res.results ?? []).filter((x) => x.sent).length;
      setState("done");
      setNote(sent === n ? `Sent ${sent} message${sent === 1 ? "" : "s"}.` : `Sent ${sent} of ${n}. The rest are open in tabs for you to finish.`);
      onSent?.();
    });
  };

  return (
    <div className={cn("flex flex-col gap-2", className)}>
      <button type="button" disabled={!n} onClick={() => { setOpen(true); setState("idle"); setNote(""); }}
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
            {batch.items.map((it) => (
              <li key={it.homeId} className="rounded-md border border-line p-2">
                <div className="text-[12px] font-medium text-muted">{titles[it.homeId] ?? it.homeId}</div>
                <p className="m-0 mt-1 whitespace-pre-wrap break-words text-[12.5px]">{it.draft}</p>
              </li>
            ))}
          </ul>
          {batch.skipped.length > 0 && <p className="m-0 text-[12px] text-muted">Left out: {batch.skipped.map((s) => `${titles[s.homeKey] ?? s.homeKey} (${s.reason})`).join("; ")}</p>}
          {!ready && <p className="m-0 text-[12px] text-amber-ink">Install the Nova Havens extension in Chrome to send from here.</p>}
          {note && <p role="status" className={cn("m-0 text-[12.5px]", state === "error" ? "text-bad-ink" : "text-ok-ink")}>{note}</p>}
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" onClick={() => setOpen(false)} className="h-8 rounded-md border border-line bg-surface px-3 text-[13px]">
              {state === "done" ? "Close" : "Cancel"}
            </button>
            {state !== "done" && (
              <button type="button" onClick={confirm} disabled={!ready || state === "sending"}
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
