"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import BrandLogo from "@/components/BrandLogo";
import { COCKPIT_OFF, type CockpitHome, type CockpitResponse } from "@/lib/cockpit";
import { cn } from "@/lib/utils";
import ApprovalPanel from "./ApprovalPanel";
import CommsLog from "./CommsLog";
import ContactLadder, { HomeBadge } from "./ContactLadder";
import SendAll from "./SendAll";

/** The words under a home that is not from a listing site. Zillow and Furnished Finder homes show the site's logo instead. */
const SOURCE = { internal: "Our home", other: "Outside" } as const;

/**
 * The hands-off cockpit for one claim: homes the agent assigned, where each landlord is on the contact ladder,
 * Send all for site-only listings, the comms log, and the approval. Draws nothing while the `cockpit`
 * feature is off. `initial` lets the dev preview pass fictional data instead of reading the API.
 */
export default function ClaimCockpit({ claimId, initial, className }: { claimId: string; initial?: CockpitResponse; className?: string }) {
  // Data is kept with the claim it belongs to, so a switch to another claim never shows (or sends from) the
  // previous claim's homes while the new claim loads.
  const [loaded, setLoaded] = useState<{ claimId: string; data: CockpitResponse }>({ claimId, data: initial ?? COCKPIT_OFF });
  const [tab, setTab] = useState<"homes" | "comms">("homes");
  const [pick, setPick] = useState<string | null>(null);
  const current = useRef(claimId);
  useEffect(() => { current.current = claimId; }, [claimId]);

  const load = useCallback(async () => {
    if (initial) return;
    const id = claimId;
    try {
      const r = await fetch(`/api/claim/${encodeURIComponent(id)}/cockpit`, { cache: "no-store" });
      if (!r.ok) return;
      const body = (await r.json()) as CockpitResponse;
      if (current.current === id) setLoaded({ claimId: id, data: body });   // drop answers for a claim no longer shown
    } catch { /* keep what we have; the next refresh tries again */ }
  }, [claimId, initial]);

  useEffect(() => {
    setPick(null);
    setTab("homes");
    if (initial) setLoaded({ claimId, data: initial });
  }, [claimId, initial]);

  useEffect(() => {
    void load();
    if (initial) return;
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, [load, initial]);

  const data = loaded.claimId === claimId ? loaded.data : COCKPIT_OFF;
  if (!data.enabled || !data.found) return null;
  const titles = Object.fromEntries(data.homes.map((h) => [h.homeKey, h.title]));
  const sources = Object.fromEntries(data.homes.map((h) => [h.homeKey, h.source]));
  const selected: CockpitHome | undefined = data.homes.find((h) => h.homeKey === pick) ?? data.homes[0];

  return (
    <section className={cn("flex flex-col gap-3", className)} aria-label="Agent work on this claim">
      <div className="flex flex-wrap items-center gap-2 text-[12.5px] text-muted">
        <span>{data.homes.length} home{data.homes.length === 1 ? "" : "s"} assigned</span>
        {data.searcher && <span>· {data.searcher}</span>}
      </div>
      <div role="tablist" className="inline-flex w-fit rounded-[7px] border border-line bg-surface-muted p-0.5">
        {(["homes", "comms"] as const).map((t) => (
          <button key={t} role="tab" type="button" aria-selected={tab === t} onClick={() => setTab(t)}
                  className={cn("h-7 rounded-[5px] px-2.5 text-[13px]", tab === t ? "bg-surface font-medium text-ink shadow-sm" : "text-muted")}>
            {t === "homes" ? "Homes" : "Comms log"}
          </button>
        ))}
      </div>
      {tab === "homes" ? (
        <>
          <ul className="m-0 flex list-none flex-col gap-1 p-0" aria-label="Assigned homes">
            {data.homes.map((h) => (
              <li key={h.homeKey}>
                <button type="button" onClick={() => setPick(h.homeKey)} aria-pressed={selected?.homeKey === h.homeKey}
                        className={cn("flex w-full items-center gap-2 rounded-md border px-2.5 py-2 text-left",
                                      selected?.homeKey === h.homeKey ? "border-ink bg-surface" : "border-line bg-surface hover:bg-surface-muted")}>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[13px] font-medium">{h.title}</span>
                    <span className="block text-[11.5px] text-muted">{h.source === "internal" || h.source === "other" ? SOURCE[h.source] : <BrandLogo brand={h.source} />}</span>
                  </span>
                  <HomeBadge home={h} />
                </button>
              </li>
            ))}
          </ul>
          {selected && <ContactLadder home={selected} className="rounded-lg border border-line bg-surface p-3" />}
          <SendAll key={claimId} claimId={claimId} homes={data.homes} onSent={load} />
        </>
      ) : (
        <CommsLog rows={data.comms} homeTitles={titles} homeSources={sources} />
      )}
      <ApprovalPanel data={data} />
    </section>
  );
}
