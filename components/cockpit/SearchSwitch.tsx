"use client";

import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { NAME_KEY, tidyName } from "@/lib/mine";
import {
  COPY, MAX_READ, MAX_SET, bulkCopy, chunk, saveError, switchCopy, type SearchSwitchList, type SearchSwitchState, type SwitchRow,
} from "@/lib/search-switch";
import { cn } from "@/lib/utils";

// "Search furnished homes": the per-claim switch a person turns on before the agent searches or texts a landlord.
//
//   SearchSwitch        the switch for one claim (reads and saves through /api/claim/:claimId/search-switch)
//   SearchSwitchView    the same, drawn from props only (the dev preview shows every state with it)
//   SearchSwitchBadge   "Search off" on a claims-list row (nothing when on or not known)
//   SearchSwitchBulk    "Turn on search for N claims" (POST /api/claims/search-switch)
//   useSearchSwitches   the switches of a list of claims (GET /api/claims/search-switch)

const TOUCH = "[@media(pointer:coarse)]:h-[44px]";
const BTN = cn("inline-flex h-8 items-center rounded-md px-3 text-[13px] font-medium disabled:cursor-not-allowed disabled:opacity-50", TOUCH);
const PRIMARY = cn(BTN, "border border-ink bg-ink text-bg");
const PLAIN = cn(BTN, "border border-line bg-surface text-ink");

/** The name this device remembers (the one "Report bad link", Edit and Mine use). "" when there is none. */
function readName(): string {
  try {
    return tidyName(localStorage.getItem(NAME_KEY) ?? "");
  } catch {
    return "";
  }
}

const isRow = (v: unknown): v is SwitchRow => {
  const r = v as SwitchRow | null;
  return !!r && typeof r === "object" && typeof r.on === "boolean" && (r.by === null || typeof r.by === "string") && (r.at === null || typeof r.at === "string");
};
const isState = (v: unknown): v is SearchSwitchState => isRow(v) && typeof (v as SearchSwitchState).enabled === "boolean";

type Phase = "idle" | "confirm" | "saving";

export interface SearchSwitchViewProps {
  /** Null while it loads (or when it could not be read: `loadFailed`). */
  state: SearchSwitchState | null;
  phase?: Phase;
  /** The plain line after a save that did not go through. */
  error?: string | null;
  loadFailed?: boolean;
  /** The name remembered on this device; without one the switch cannot be turned on. */
  name?: string;
  onPress?: () => void;
  onStart?: () => void;
  onCancel?: () => void;
  onSaveName?: (name: string) => void;
  className?: string;
}

/** The switch, its lines and the one-step confirm, from props only. */
export function SearchSwitchView({ state, phase = "idle", error = null, loadFailed = false, name = "", onPress, onStart, onCancel, onSaveName, className }: SearchSwitchViewProps) {
  const id = useId();
  const switchRef = useRef<HTMLButtonElement>(null);
  const confirmRef = useRef<HTMLDivElement>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const [addingName, setAddingName] = useState(false);
  const [draft, setDraft] = useState("");

  const on = state?.on === true;
  const needsName = !!state?.enabled && !on && !name;
  const why = !state ? (loadFailed ? COPY.loadFailed : null) : !state.enabled ? COPY.notSetUp : needsName ? COPY.noName : null;
  const locked = !state || !state.enabled || needsName || phase === "saving";
  const copy = state?.enabled ? switchCopy(state) : null;

  // The question takes the focus when it opens, so a screen reader reads it and Tab lands on Start; focus goes back
  // to the switch when it closes. Not straight onto Start (a held Enter key would press it), and not on mount
  // (a preview drawn already open must not pull the page to it).
  const before = useRef(phase);
  useEffect(() => {
    if (phase === "confirm" && before.current !== "confirm") confirmRef.current?.focus();
    else if (phase !== "confirm" && before.current === "confirm") switchRef.current?.focus();
    before.current = phase;
  }, [phase]);

  const press = () => {
    if (!locked) onPress?.();
  };
  const confirmKeys = (e: KeyboardEvent) => {
    if (e.key !== "Escape") return;
    e.stopPropagation();
    onCancel?.();
  };
  // The name field takes focus when it appears. Done on mount, not on a timer after the press: a timer can fire
  // before the field is on the page, and then nothing is focused.
  useLayoutEffect(() => {
    if (addingName) nameRef.current?.focus();
  }, [addingName]);
  const saveName = (e: FormEvent) => {
    e.preventDefault();
    const next = tidyName(draft);
    if (!next) return nameRef.current?.focus();
    setAddingName(false);
    onSaveName?.(next);
    requestAnimationFrame(() => switchRef.current?.focus());
  };

  return (
    <section
      className={cn("flex flex-col gap-2 rounded-lg border border-line bg-surface p-3", className)}
      aria-label={COPY.label}
      data-search-switch={!state ? "loading" : !state.enabled ? "disabled" : on ? "on" : "off"}
      data-phase={phase}
    >
      <div className="flex items-center justify-between gap-3">
        <label htmlFor={`${id}-switch`} className={cn("min-w-0 text-[13.5px] font-medium text-ink", !locked && "cursor-pointer")}>
          {COPY.label}
        </label>
        <button
          id={`${id}-switch`}
          ref={switchRef}
          type="button"
          role="switch"
          aria-checked={on}
          aria-disabled={locked || undefined}
          aria-describedby={`${id}-note`}
          onClick={press}
          className={cn(
            "inline-flex h-6 w-10 shrink-0 items-center justify-center rounded-full [@media(pointer:coarse)]:h-[44px] [@media(pointer:coarse)]:w-[52px]",
            locked ? "cursor-not-allowed" : "cursor-pointer",
            (!state || !state.enabled || needsName) && "opacity-50",
          )}
        >
          <span aria-hidden="true" className={cn("relative block h-5 w-9 rounded-full transition-colors duration-150 motion-reduce:transition-none", on ? "bg-ok-ink" : "bg-line2")}>
            <span
              className={cn(
                "absolute top-0.5 left-0.5 block size-4 rounded-full bg-white shadow-[0_1px_2px_rgba(0,0,0,0.35)] transition-transform duration-150 motion-reduce:transition-none",
                on && "translate-x-4",
              )}
            />
          </span>
        </button>
      </div>

      <div id={`${id}-note`} className="flex flex-col gap-0.5 text-[12.5px] text-muted">
        {/* Times are worded in the device's time zone, which the server does not know. */}
        {copy?.status && <p className="m-0 font-medium text-ok-ink" data-search-switch-status="" suppressHydrationWarning>{copy.status}</p>}
        {copy && <p className="m-0" data-search-switch-line="" suppressHydrationWarning>{copy.line}</p>}
        {why && <p className={cn("m-0", loadFailed ? "text-bad-ink" : needsName ? "text-amber-ink" : "text-muted")} data-search-switch-why="">{why}</p>}
      </div>

      {needsName && !addingName && onSaveName && (
        <button type="button" onClick={() => { setDraft(""); setAddingName(true); }} className={cn(PLAIN, "w-fit")}>
          Add your name
        </button>
      )}
      {needsName && addingName && (
        <form onSubmit={saveName} className="flex flex-col gap-1.5" data-search-switch-name="">
          <label htmlFor={`${id}-name`} className="text-xs text-muted">Your name, as it is on Monday</label>
          <div className="flex gap-1.5">
            <input
              id={`${id}-name`}
              ref={nameRef}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              maxLength={80}
              autoComplete="name"
              className={cn("h-8 min-w-0 flex-1 rounded-md border border-line2 bg-surface px-2.5 text-[13px] text-ink [@media(pointer:coarse)]:text-base", TOUCH)}
            />
            <button type="submit" className={PRIMARY}>Save</button>
            <button type="button" onClick={() => setAddingName(false)} className={PLAIN}>Cancel</button>
          </div>
          <p className="m-0 text-xs text-muted">Remembered on this device only.</p>
        </form>
      )}

      {phase === "confirm" && (
        <div
          ref={confirmRef}
          role="group"
          tabIndex={-1}
          aria-labelledby={`${id}-ask`}
          onKeyDown={confirmKeys}
          className="flex flex-col gap-2 rounded-md border border-line bg-surface-muted p-2.5 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-focus"
          data-search-switch-confirm=""
        >
          <p id={`${id}-ask`} className="m-0 text-[13px] text-ink">{COPY.confirm}</p>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={onStart} className={PRIMARY}>{COPY.start}</button>
            <button type="button" onClick={onCancel} className={PLAIN}>{COPY.cancel}</button>
          </div>
        </div>
      )}

      {error && <p role="alert" className="m-0 text-[12.5px] text-bad-ink" data-search-switch-error="">{error}</p>}
    </section>
  );
}

export interface SearchSwitchProps {
  /** The claim's Monday item id (the id the cockpit takes). */
  claimId: string;
  /** Sample state for a dev preview. With it the API is never called: a press only changes what is drawn. */
  initial?: SearchSwitchState;
  /** Called with the saved state after each change that went through. */
  onChange?: (state: SearchSwitchState) => void;
  className?: string;
}

/**
 * The claim's "Search furnished homes" switch. Off: nothing is searched and no landlord is contacted. Turning it
 * on asks once, inline; turning it off is immediate. The change shows at once and goes back, with a plain line,
 * if the save fails. It cannot be turned on without a name on this device, or while the `cockpit` feature is off.
 */
export default function SearchSwitch({ claimId, initial, onChange, className }: SearchSwitchProps) {
  // The state is kept with the claim it belongs to, so another claim never shows (or saves to) this one's switch.
  const [loaded, setLoaded] = useState<{ claimId: string; state: SearchSwitchState | null; failed: boolean }>({ claimId, state: initial ?? null, failed: false });
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const preview = initial !== undefined;
  const sample = useRef(initial);
  sample.current = initial;
  const current = useRef(claimId);
  const busy = useRef(false);
  const saveSeq = useRef(0);

  const load = useCallback(async () => {
    if (preview || busy.current) return;
    const id = claimId;
    const failed = (was: typeof loaded) => (was.claimId === id && was.state ? was : { claimId: id, state: null, failed: true });
    try {
      const res = await fetch(`/api/claim/${encodeURIComponent(id)}/search-switch`, { cache: "no-store" });
      const body: unknown = res.ok ? await res.json() : null;
      if (current.current !== id || busy.current) return; // an answer for a claim no longer shown, or older than a change in flight
      // A read that fails after a good one keeps what is on screen; the next read tries again.
      if (isState(body)) setLoaded({ claimId: id, state: body, failed: false });
      else setLoaded(failed);
    } catch {
      if (current.current === id) setLoaded(failed);
    }
  }, [claimId, preview]);

  // A new claim starts clean (the sample state is read here, once per claim).
  useEffect(() => {
    current.current = claimId;
    saveSeq.current += 1; // a save still in flight belongs to the claim before
    busy.current = false;
    setPhase("idle");
    setError(null);
    setLoaded({ claimId, state: sample.current ?? null, failed: false });
  }, [claimId]);

  // Someone else can flip it: read again every 30 seconds and when the tab comes back.
  useEffect(() => {
    void load();
    if (preview) return;
    const t = setInterval(load, 30000);
    const seen = () => { if (document.visibilityState === "visible") void load(); };
    document.addEventListener("visibilitychange", seen);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", seen); };
  }, [load, preview]);

  // The name can change elsewhere on the page (Report bad link, Edit and Mine remember the same one).
  useEffect(() => {
    const read = () => setName(readName());
    read();
    window.addEventListener("focus", read);
    return () => window.removeEventListener("focus", read);
  }, []);

  const state = loaded.claimId === claimId ? loaded.state : null;

  async function save(next: boolean) {
    const before = state;
    if (!before?.enabled || busy.current) return;
    const by = readName();
    setName(by);
    if (next && !by) return setPhase("idle");
    const id = claimId;
    const shown: SearchSwitchState = { enabled: true, on: next, by: by || null, at: new Date().toISOString() };
    setError(null);
    setLoaded({ claimId: id, state: shown, failed: false });
    if (preview) {
      setPhase("idle");
      return onChange?.(shown);
    }
    const seq = ++saveSeq.current;
    busy.current = true;
    setPhase("saving");
    let saved: SearchSwitchState | null = null;
    let line = saveError(0);
    try {
      const res = await fetch(`/api/claim/${encodeURIComponent(id)}/search-switch`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ on: next, by }),
        cache: "no-store",
      });
      const body: unknown = await res.json().catch(() => null);
      if (res.ok && isState(body)) saved = body;
      else line = saveError(res.status, (body as { code?: string } | null)?.code);
    } catch {
      // no connection: the line above stands
    }
    if (seq !== saveSeq.current) return; // the claim changed while this was saving
    busy.current = false;
    setPhase("idle");
    if (saved?.enabled) {
      setLoaded({ claimId: id, state: saved, failed: false });
      onChange?.(saved);
    } else {
      // Back to where it was (or to "not set up" if the server says the feature is off now), with a plain line.
      setLoaded({ claimId: id, state: saved ?? before, failed: false });
      setError(line);
    }
  }

  return (
    <SearchSwitchView
      state={state}
      phase={phase}
      error={error}
      loadFailed={loaded.claimId === claimId && loaded.failed}
      name={name}
      className={className}
      onPress={() => {
        if (!state) return;
        setError(null);
        if (state.on) void save(false);
        else setPhase((p) => (p === "confirm" ? "idle" : "confirm"));
      }}
      onStart={() => void save(true)}
      onCancel={() => setPhase("idle")}
      onSaveName={(next) => {
        try {
          localStorage.setItem(NAME_KEY, next);
        } catch {
          // private browsing: the name still holds for this page
        }
        setName(next);
      }}
    />
  );
}

/** "Search off" on a claims-list row. Draws nothing when the search is on, or when the switch is not known. */
export function SearchSwitchBadge({ state, className }: { state: SwitchRow | undefined | null; className?: string }) {
  if (!state || state.on) return null;
  return (
    <span className={cn("nh-chip nh-chip--amber", className)} title={COPY.offLine} data-search-switch-badge="">
      <span>{COPY.badge}</span>
    </span>
  );
}

export interface SearchSwitches {
  /** False while the `cockpit` feature is off or the list has not been read: draw no badge and no bulk control. */
  enabled: boolean;
  /** By Monday claim item id. A claim that was not read has no entry. */
  claims: Record<string, SwitchRow>;
  /** The claims whose search is known to be off, in the order given. */
  offIds: string[];
  /** Merges new states in (after the bulk control or one claim's switch changed something). */
  apply: (claims: Record<string, SwitchRow>) => void;
  reload: () => void;
}

/** The switches of the claims in a list, read in groups of 200. Re-reads when the ids change. */
export function useSearchSwitches(claimIds: readonly string[]): SearchSwitches {
  const ids = useMemo(() => [...new Set(claimIds.filter((id) => /^\d{1,20}$/.test(id)))], [claimIds]);
  const key = ids.join(",");
  const [data, setData] = useState<{ key: string; enabled: boolean; claims: Record<string, SwitchRow> }>({ key: "", enabled: false, claims: {} });
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let live = true;
    const wanted = key ? key.split(",") : [];
    if (!wanted.length) return void setData({ key, enabled: false, claims: {} });
    void (async () => {
      const claims: Record<string, SwitchRow> = {};
      let enabled = true;
      try {
        for (const part of chunk(wanted, MAX_READ)) {
          const res = await fetch(`/api/claims/search-switch?ids=${part.join(",")}`, { cache: "no-store" });
          const body = (res.ok ? await res.json() : null) as SearchSwitchList | null;
          if (!body || body.enabled !== true || !body.claims || typeof body.claims !== "object") { enabled = false; break; }
          for (const id of part) if (isRow(body.claims[id])) claims[id] = body.claims[id];
        }
      } catch {
        enabled = false;
      }
      if (live) setData({ key, enabled, claims: enabled ? claims : {} });
    })();
    return () => { live = false; };
  }, [key, tick]);

  const apply = useCallback((next: Record<string, SwitchRow>) => setData((was) => (was.key === key ? { ...was, claims: { ...was.claims, ...next } } : was)), [key]);
  const reload = useCallback(() => setTick((n) => n + 1), []);
  const fresh = data.key === key;
  const claims = fresh ? data.claims : {};
  return { enabled: fresh && data.enabled, claims, offIds: ids.filter((id) => claims[id]?.on === false), apply, reload };
}

export interface SearchSwitchBulkProps {
  /** The claims to turn on (Monday item ids): pass the ones whose search is off. Draws nothing for none. */
  claimIds: readonly string[];
  /** Called with the new state of every claim that was saved. */
  onChange?: (claims: Record<string, SwitchRow>) => void;
  className?: string;
}

/** "Turn on search for N claims": one inline confirm, then the claims are saved in groups of 50. */
export function SearchSwitchBulk({ claimIds, onChange, className }: SearchSwitchBulkProps) {
  const ids = useMemo(() => [...new Set(claimIds)], [claimIds]);
  const [phase, setPhase] = useState<Phase>("idle");
  const [note, setNote] = useState<{ text: string; tone: "ok" | "bad" } | null>(null);
  const [name, setName] = useState("");
  const [asked, setAsked] = useState(0);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const confirmRef = useRef<HTMLDivElement>(null);
  const id = useId();

  useEffect(() => {
    const read = () => setName(readName());
    read();
    window.addEventListener("focus", read);
    return () => window.removeEventListener("focus", read);
  }, []);
  useEffect(() => {
    if (phase === "confirm") confirmRef.current?.focus();
  }, [phase]);

  // After a save the list of off claims shrinks (often to none): keep the result line on screen.
  if (!ids.length && !note) return null;
  const n = phase === "idle" ? ids.length : asked;
  const copy = bulkCopy(n);
  const locked = !name || phase === "saving";
  const close = () => {
    setPhase("idle");
    requestAnimationFrame(() => buttonRef.current?.focus());
  };

  async function start() {
    const by = readName();
    setName(by);
    if (!by) return setPhase("idle");
    const batch = ids;
    const words = bulkCopy(batch.length);
    setPhase("saving");
    setNote(null);
    const saved: Record<string, SwitchRow> = {};
    let failed: string | null = null;
    for (const part of chunk(batch, MAX_SET)) {
      try {
        const res = await fetch("/api/claims/search-switch", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ids: part, on: true, by }),
          cache: "no-store",
        });
        const body = (await res.json().catch(() => null)) as (SearchSwitchList & { code?: string }) | null;
        if (!res.ok || !body || body.enabled !== true || !body.claims) {
          failed = body && body.enabled === false ? COPY.notSetUp : res.status === 429 ? COPY.busy : words.failed;
          break;
        }
        for (const cid of part) if (isRow(body.claims[cid])) saved[cid] = body.claims[cid];
      } catch {
        failed = words.failed;
        break;
      }
    }
    const done = Object.values(saved).filter((s) => s.on).length;
    setPhase("idle");
    if (done) onChange?.(saved);
    if (!failed && done === batch.length) setNote({ text: words.done, tone: "ok" });
    else setNote({ text: done ? words.partial(done) : (failed ?? words.failed), tone: "bad" });
    requestAnimationFrame(() => buttonRef.current?.focus());
  }

  return (
    <div className={cn("flex flex-col gap-2", className)} data-search-switch-bulk={phase}>
      {ids.length > 0 && (
        <button
          ref={buttonRef}
          type="button"
          aria-disabled={locked || undefined}
          aria-describedby={!name ? `${id}-why` : undefined}
          onClick={() => {
            if (locked) return;
            setNote(null);
            setAsked(ids.length);
            setPhase((p) => (p === "confirm" ? "idle" : "confirm"));
          }}
          className={cn(PLAIN, "w-fit", locked && "cursor-not-allowed opacity-50")}
        >
          {phase === "saving" ? "Turning on…" : bulkCopy(ids.length).button}
        </button>
      )}
      {ids.length > 0 && !name && <p id={`${id}-why`} className="m-0 text-[12.5px] text-amber-ink">{COPY.noName}</p>}
      {phase === "confirm" && (
        <div
          ref={confirmRef}
          role="group"
          tabIndex={-1}
          aria-labelledby={`${id}-ask`}
          onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } }}
          className="flex flex-col gap-2 rounded-md border border-line bg-surface-muted p-2.5 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-focus"
          data-search-switch-confirm=""
        >
          <p id={`${id}-ask`} className="m-0 text-[13px] text-ink">{copy.confirm}</p>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => void start()} className={PRIMARY}>{COPY.start}</button>
            <button type="button" onClick={close} className={PLAIN}>{COPY.cancel}</button>
          </div>
        </div>
      )}
      {note && <p role={note.tone === "bad" ? "alert" : "status"} className={cn("m-0 text-[12.5px]", note.tone === "bad" ? "text-bad-ink" : "text-ok-ink")} data-search-switch-note="">{note.text}</p>}
    </div>
  );
}
