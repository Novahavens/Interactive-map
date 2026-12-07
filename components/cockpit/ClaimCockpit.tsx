"use client";

import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import BrandLogo from "@/components/BrandLogo";
import { homeActions } from "@/lib/agent-graph";
import { byRank, COCKPIT_OFF, fitLine, fitRows, fitScore, type CockpitHome, type CockpitResponse } from "@/lib/cockpit";
import { cn } from "@/lib/utils";
import ApprovalPanel from "./ApprovalPanel";
import CommsLog from "./CommsLog";
import ContactLadder, { HomeBadge } from "./ContactLadder";
import SendAll from "./SendAll";

/** The words under a home that is not from a listing site. Zillow and Furnished Finder homes show the site's logo instead. */
const SOURCE = { internal: "Our home", other: "Outside" } as const;

interface Props {
  claimId: string;
  /** Fictional data for the dev preview, instead of reading the API. */
  initial?: CockpitResponse;
  /**
   * The agent's own panel is on (feature `agentGraph`), so the event route takes a person's "drop". Only then is
   * "Drop this home" offered, and only for a home the agent handed to a person: the same rule as that panel.
   */
  canDrop?: boolean;
  className?: string;
}

/**
 * The hands-off cockpit for one claim: homes the agent assigned (in its own order, each with its size, distance,
 * rate and match score when the agent holds them), where each landlord is on the contact ladder, Send all for
 * site-only listings, the comms log, and the approval. Draws nothing while the `cockpit` feature is off.
 */
export default function ClaimCockpit({ claimId, initial, canDrop = false, className }: Props) {
  // Data is kept with the claim it belongs to, so a switch to another claim never shows (or sends from) the
  // previous claim's homes while the new claim loads.
  const [loaded, setLoaded] = useState<{ claimId: string; data: CockpitResponse }>({ claimId, data: initial ?? COCKPIT_OFF });
  const [tab, setTab] = useState<"homes" | "comms">("homes");
  const [pick, setPick] = useState<string | null>(null);
  /** Homes a person dropped from here, and the one being dropped or that failed: kept until another claim opens. */
  const [drop, setDrop] = useState<{ done: string[]; busy: string | null; failed: string | null }>({ done: [], busy: null, failed: null });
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
    setDrop({ done: [], busy: null, failed: null });
    if (initial) setLoaded({ claimId, data: initial });
  }, [claimId, initial]);

  useEffect(() => {
    void load();
    if (initial) return;
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, [load, initial]);

  /** Records "drop" for the agent the way its own panel does (POST /api/claim/:claimId/agent/event). One click. */
  const dropHome = async (homeKey: string) => {
    const id = claimId;
    setDrop((d) => ({ ...d, busy: homeKey, failed: null }));
    let ok = false;
    try {
      const res = await fetch(`/api/claim/${encodeURIComponent(id)}/agent/event`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ homeKey, type: "person_action", action: "drop" }),
      });
      ok = res.ok;
    } catch { ok = false; }
    if (current.current !== id) return;
    setDrop((d) => ({ done: ok ? [...d.done, homeKey] : d.done, busy: null, failed: ok ? null : homeKey }));
    if (ok) void load();
  };

  const data = loaded.claimId === claimId ? loaded.data : COCKPIT_OFF;
  if (!data.enabled || !data.found) return null;
  const homes = byRank(data.homes);
  const titles = Object.fromEntries(homes.map((h) => [h.homeKey, h.title]));
  const sources = Object.fromEntries(homes.map((h) => [h.homeKey, h.source]));
  const selected: CockpitHome | undefined = homes.find((h) => h.homeKey === pick) ?? homes[0];
  const about = fitRows(selected?.fit);
  const dropped = selected ? drop.done.includes(selected.homeKey) : false;
  const offerDrop = Boolean(selected && canDrop && homeActions(selected.status).sendBack);

  return (
    <section className={cn("flex flex-col gap-3", className)} aria-label="Agent work on this claim">
      <div className="flex flex-wrap items-center gap-2 text-[12.5px] text-muted">
        <span>{homes.length} home{homes.length === 1 ? "" : "s"} assigned</span>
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
            {homes.map((h) => {
              const facts = fitLine(h.fit), score = fitScore(h.fit);
              return (
                <li key={h.homeKey}>
                  <button type="button" onClick={() => setPick(h.homeKey)} aria-pressed={selected?.homeKey === h.homeKey} data-home={h.homeKey}
                          className={cn("flex w-full items-center gap-2 rounded-md border px-2.5 py-2 text-left",
                                        selected?.homeKey === h.homeKey ? "border-ink bg-surface" : "border-line bg-surface hover:bg-surface-muted")}>
                    {h.fit?.rank !== undefined && (
                      <span data-home-rank="" className="inline-flex h-5 min-w-5 shrink-0 items-center justify-center self-start rounded-full border border-line2 bg-surface-muted px-1 text-[11px] font-semibold tabular-nums text-muted">
                        <span className="sr-only">Rank </span>{h.fit.rank}
                      </span>
                    )}
                    <span className="min-w-0 flex-1">
                      {/* In the map's narrow rail the badge drops under the name instead of cutting the name short. */}
                      <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                        <span className="min-w-[7.5rem] flex-1 truncate text-[13px] font-medium" title={h.title}>{h.title}</span>
                        <HomeBadge home={h} />
                      </span>
                      {/* Where it came from, then what is known about it. On a narrow rail the facts drop to a line of their own. */}
                      <span className="mt-0.5 flex min-h-[1.5em] flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[11.5px] text-muted">
                        <span className="inline-flex items-center">{h.source === "internal" || h.source === "other" ? SOURCE[h.source] : <BrandLogo brand={h.source} />}</span>
                        {facts && <span data-home-facts="" className="tabular-nums">{facts}</span>}
                      </span>
                    </span>
                    {score !== null && (
                      <span data-home-score={score} className="flex w-9 shrink-0 flex-col items-center gap-0.5 leading-none">
                        <span className="font-mono text-[15px] font-semibold tabular-nums text-ink">{score}</span>
                        <span className="text-[10px] text-muted">match</span>
                      </span>
                    )}
                  </button>
                </li>
              );
            })}
          </ul>
          {selected && (
            <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-3" data-home-detail={selected.homeKey}>
              {about.length > 0 && (
                <div className="flex flex-col gap-1.5 border-b border-line pb-3">
                  <span className="break-words text-[13px] font-semibold">{selected.title}</span>
                  <dl aria-label="About this home" className="m-0 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-[12.5px]">
                    {about.map((r) => (
                      <Fragment key={r.label}>
                        <dt className="text-muted">{r.label}</dt>
                        <dd className="m-0 break-words text-right tabular-nums">{r.value}</dd>
                      </Fragment>
                    ))}
                  </dl>
                </div>
              )}
              <ContactLadder home={selected} />
              {(offerDrop || dropped) && (
                <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3" data-home-drop="">
                  {!dropped && (
                    <button type="button" disabled={drop.busy !== null} onClick={() => void dropHome(selected.homeKey)}
                            className="inline-flex h-8 items-center rounded-md border border-line2 bg-surface px-2.5 text-[12.5px] font-medium text-ink disabled:cursor-not-allowed disabled:opacity-50 [@media(pointer:coarse)]:h-[44px]">
                      {drop.busy === selected.homeKey ? "Dropping…" : "Drop this home"}
                    </button>
                  )}
                  {dropped && <p role="status" className="m-0 text-[12.5px] text-muted">Dropped. The agent takes it off this claim.</p>}
                  {drop.failed === selected.homeKey && <p role="alert" className="m-0 text-[12.5px] text-bad-ink">That didn&apos;t go through. Try again.</p>}
                </div>
              )}
            </div>
          )}
          <SendAll key={claimId} claimId={claimId} homes={homes} onSent={load} />
        </>
      ) : (
        <CommsLog rows={data.comms} homeTitles={titles} homeSources={sources} />
      )}
      <ApprovalPanel data={data} />
    </section>
  );
}
