"use client";

// Dev-only preview of the "Search furnished homes" switch (never ships: 404 in production). All data is fictional.
//
//   /dev/search-switch     every state, the live switch, and the claims list with its badge and bulk control
//   ?net=1                 don't answer the two routes here (the browser test mocks them itself)
//
// "Every state" is drawn from fixed data, with no requests. "Live" uses the real components against the two
// routes, answered on this page from a small in-memory list (claim 9900000103 never saves, 9900000104 is a
// server with the feature off, 9900000105 cannot be read).
import { notFound } from "next/navigation";
import { useEffect, useState } from "react";
import SearchSwitch, { SearchSwitchBadge, SearchSwitchBulk, SearchSwitchView, useSearchSwitches } from "@/components/cockpit/SearchSwitch";
import { COPY, saveError, type SearchSwitchState, type SwitchRow } from "@/lib/search-switch";

const NAME = "Dana Whitfield";
const OFF: SearchSwitchState = { enabled: true, on: false, by: null, at: null };
const ON: SearchSwitchState = { enabled: true, on: true, by: NAME, at: "2026-12-02T14:04:00Z" };
const PAUSED: SearchSwitchState = { enabled: true, on: false, by: "Theo Brandt", at: "2026-12-02T20:14:00Z" };
const NOT_SET_UP: SearchSwitchState = { enabled: false, on: false, by: null, at: null };

const VIEWS: { id: string; tag: string; props: Parameters<typeof SearchSwitchView>[0] }[] = [
  { id: "off", tag: "Off", props: { state: OFF, name: NAME } },
  { id: "confirm", tag: "Confirm", props: { state: OFF, name: NAME, phase: "confirm" } },
  { id: "on", tag: "On", props: { state: ON, name: NAME } },
  { id: "save-failed", tag: "Saving failed", props: { state: OFF, name: NAME, error: saveError(502) } },
  { id: "paused", tag: "Turned off by someone", props: { state: PAUSED, name: NAME } },
  { id: "no-name", tag: "No name on this device", props: { state: OFF, name: "", onSaveName: () => {} } },
  { id: "not-set-up", tag: "Feature off", props: { state: NOT_SET_UP, name: NAME } },
  { id: "load-failed", tag: "Could not load", props: { state: null, name: NAME, loadFailed: true } },
];

const LIVE: { id: string; tag: string }[] = [
  { id: "9900000101", tag: "off" },
  { id: "9900000102", tag: "on" },
  { id: "9900000103", tag: "never-saves" },
  { id: "9900000104", tag: "feature-off" },
  { id: "9900000105", tag: "cannot-load" },
];

const LIST: { id: string; name: string; where: string }[] = [
  { id: "9900000201", name: "Ramirez family", where: "2207 Cedar Hollow Rd, Tulsa, OK" },
  { id: "9900000202", name: "Okafor household", where: "88 Quarry Bend Dr, Broken Arrow, OK" },
  { id: "9900000203", name: "Lindqvist, Ada", where: "410 Peach Orchard Way, Owasso, OK" },
  { id: "9900000204", name: "Tran / Nguyen", where: "19 Harbor Mill Ct, Jenks, OK" },
];

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

/** Answers the two search-switch routes from a small in-memory list. Must be in place before the first effect. */
function installRoutes() {
  const w = window as typeof window & { __nhSwitchRoutes?: boolean };
  if (w.__nhSwitchRoutes || new URLSearchParams(location.search).get("net") === "1") return;
  w.__nhSwitchRoutes = true;
  const rows = new Map<string, SwitchRow>([["9900000102", ON], ["9900000203", { on: true, by: "Theo Brandt", at: "2026-12-01T15:30:00Z" }]]);
  const row = (id: string): SwitchRow => { const r = rows.get(id); return r ? { on: r.on, by: r.by, at: r.at } : { on: false, by: null, at: null }; };
  const set = (id: string, on: boolean, by: string) => {
    if (row(id).on !== on) rows.set(id, { on, by: by || null, at: new Date().toISOString() });
  };
  const real = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url, location.href);
    const one = /^\/api\/claim\/(\d+)\/search-switch$/.exec(url.pathname);
    const body = (init?.method === "POST" && typeof init.body === "string" ? JSON.parse(init.body) : {}) as { ids?: string[]; on?: boolean; by?: string };
    if (one) {
      const id = one[1];
      await new Promise((r) => setTimeout(r, 250));
      if (id === "9900000104") return json(NOT_SET_UP);
      if (id === "9900000105") return json({ error: "Database query failed", code: "db_error" }, 502);
      if (init?.method === "POST") {
        if (id === "9900000103") return json({ error: "Database query failed", code: "db_error" }, 502);
        set(id, body.on === true, body.by ?? "");
      }
      return json({ enabled: true, ...row(id) });
    }
    if (url.pathname === "/api/claims/search-switch") {
      const ids = init?.method === "POST" ? (body.ids ?? []) : (url.searchParams.get("ids") ?? "").split(",").filter(Boolean);
      if (init?.method === "POST") {
        await new Promise((r) => setTimeout(r, 250));
        for (const id of ids) set(id, body.on === true, body.by ?? "");
      }
      return json({ enabled: true, claims: Object.fromEntries(ids.map((id) => [id, row(id)])) });
    }
    return real(input, init);
  };
}

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="w-full max-w-[388px]">
      <h2 className="nh-eyebrow mb-2">{title}</h2>
      <div className="flex flex-col gap-4">{children}</div>
    </section>
  );
}

function Case({ tag, id, children }: { tag: string; id: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5" data-case={id}>
      <span className="text-xs text-muted">{tag}</span>
      {children}
    </div>
  );
}

/** A claims list the way the drawer would use the pieces: a badge per row and one bulk control. */
function ClaimsList() {
  const switches = useSearchSwitches(LIST.map((c) => c.id));
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-3" data-case="list">
      {switches.enabled && <SearchSwitchBulk claimIds={switches.offIds} onChange={switches.apply} />}
      <ul className="m-0 flex list-none flex-col p-0">
        {LIST.map((c) => (
          <li key={c.id} className="flex items-start justify-between gap-2 border-t border-line py-2 first:border-t-0" data-claim={c.id}>
            <span className="flex min-w-0 flex-col leading-tight">
              <span className="truncate text-[13px] font-medium text-ink">{c.name}</span>
              <span className="truncate text-xs text-muted">{c.where}</span>
            </span>
            <SearchSwitchBadge state={switches.claims[c.id]} className="shrink-0" />
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function SearchSwitchPreview() {
  if (process.env.NODE_ENV === "production") notFound();

  // The routes are answered from this page and times are worded in the device's time zone: draw after mount.
  const [ready, setReady] = useState(false);
  const [name, setName] = useState("");
  const [log, setLog] = useState<string[]>([]);
  useEffect(() => {
    installRoutes();
    setName(localStorage.getItem("nh-reporter-name") ?? "");
    setReady(true);
  }, []);
  if (!ready) return null;

  const remember = (value: string | null) => {
    if (value) localStorage.setItem("nh-reporter-name", value);
    else localStorage.removeItem("nh-reporter-name");
    location.reload();
  };
  const flipTheme = () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("nh-theme", next);
  };
  const btn = "inline-flex h-8 items-center rounded-md border border-line bg-surface px-2.5 text-[13px] font-medium text-ink";

  return (
    <main className="h-dvh overflow-y-auto bg-bg p-4 text-sm text-ink">
      <h1 className="m-0 text-[15px] font-semibold">{COPY.label} · switch preview</h1>
      <p className="mt-1 text-xs text-muted">Dev preview. Fictional data. Name on this device: {name ? <b className="font-medium text-ink">{name}</b> : "none"}.</p>
      <div className="mt-3 flex flex-wrap gap-1.5">
        <button type="button" className={btn} onClick={flipTheme}>Theme</button>
        <button type="button" className={btn} onClick={() => remember(NAME)}>Remember “{NAME}”</button>
        <button type="button" className={btn} onClick={() => remember(null)}>Forget the name</button>
      </div>

      <div className="mt-5 flex flex-wrap items-start gap-x-8 gap-y-6">
        <Card title="Every state">
          {VIEWS.map((v) => (
            <Case key={v.id} tag={v.tag} id={`view-${v.id}`}>
              <SearchSwitchView {...v.props} />
            </Case>
          ))}
        </Card>

        <Card title="Live (the real switch)">
          {LIVE.map((c) => (
            <Case key={c.id} tag={`Claim ${c.id} · ${c.tag}`} id={`live-${c.tag}`}>
              <SearchSwitch claimId={c.id} onChange={(s) => setLog((l) => [...l, `${c.id} ${s.on ? "on" : "off"} by ${s.by ?? "nobody"}`])} />
            </Case>
          ))}
          <Case tag="Sample state (initial): never calls the API" id="live-sample">
            <SearchSwitch claimId="9900000106" initial={ON} onChange={(s) => setLog((l) => [...l, `9900000106 ${s.on ? "on" : "off"} (sample)`])} />
          </Case>
          <div>
            <span className="text-xs text-muted">What onChange was told</span>
            <ol className="mt-1 min-h-6 list-decimal pl-5 font-mono text-xs" data-testid="log">
              {log.map((l, i) => <li key={i}>{l}</li>)}
            </ol>
          </div>
        </Card>

        <Card title="Claims list: badge and bulk control">
          <ClaimsList />
        </Card>
      </div>
    </main>
  );
}
