"use client";

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { AlertTriangle, ChevronDown, DollarSign, Images, Inbox, Moon, PawPrint, RefreshCw, Send, SlidersHorizontal, Sun } from "lucide-react";
import MapCanvas from "./MapCanvas";
import PropertyPanel from "./PropertyPanel";
import SearchBox from "./SearchBox";
import ActiveClaimsDrawer from "./ActiveClaimsDrawer";
import SummarySheet from "./SummarySheet";
import { useTheme } from "@/lib/useTheme";
import {
  BAD_LINK, type ActiveClaim, ClaimResponse, Pin, Coverage, PropertiesResponse, ApiError, AttachedPin, type PropertyDetail,
  type ClaimNeeds, type MatchScore as Score, type NearsiteClaim, type OutsideHome, type OutsideResponse, type ScoresResponse,
  type SubmitStatusResponse,
} from "@/lib/types";
import { EDIT_FIELDS } from "@/lib/listing-edit";
import { milesBetween } from "@/lib/utils";

const COST_KEYS = new Set<string>(EDIT_FIELDS.filter((f) => f.group === "costs").map((f) => f.key));
import { featuresOn, readHealth } from "./property/health";
import { NO_FEATURES, type FeatureKey } from "@/lib/feature-keys";
import { isListingId } from "@/lib/agent-chat-ui";
import { pinnableOutside } from "@/lib/outside-pins";
import { bestMatchAvailable, effectiveSort, itemId, noLocationStart, sortResults, type SortMode } from "@/lib/result-sort";
import { useAgentChat } from "@/lib/use-agent-chat";
import AgentBubble from "./AgentBubble";
import AgentChat from "./AgentChat";
import BrandLogo from "./BrandLogo";
import MatchScore from "./MatchScore";
import OutsidePanel from "./OutsidePanel";
import OutsideRow, { NoLocationDivider } from "./OutsideRow";
import SortToggle, { readSortChoice, saveSortChoice } from "./SortToggle";
import OutreachLine from "./property/OutreachLine";
import { Section } from "./property/parts";
import { useEditSession, type SavedOutcome } from "./property/edit-session";
import { PIN_ORDER, asMapStatus, passesFilters, pinStatus, type PinFilters, type PinStatus } from "@/lib/status";
import ClaimBrief, { claimGlance } from "./ClaimBrief";
import ClaimAgentLine from "./ClaimAgentLine";
import ClaimCockpit from "./cockpit/ClaimCockpit";
import SearchSwitch from "./cockpit/SearchSwitch";
import { agentClaimFor, agentPollDelay, homeStep, type AgentState } from "@/lib/agent-graph";
import ResultsSheet, { type SheetSnap } from "./ResultsSheet";
import MapKey from "./MapKey";
import ResultRow, { type HoverSource } from "./ResultRow";
import { cn, MONDAY_BOARDS, mondayItemUrl } from "@/lib/utils";

const RADII = [5, 10, 15, 20, 30] as const; // Fazal, 8 Sep
const DEFAULT_RADIUS = 10;

interface Props {
  claimId: string | null;
  apiKey: string;
  mapId: string;
}

type Center = { lat: number; lng: number; address: string; source: "claim" | "search" };
const NONE_HIDDEN: Record<PinStatus, boolean> = { green: false, yellow: false, red: false, unavailable: false };
/** Pixels the open chat window covers on the map's right edge (lg+). */
const CHAT_AVOID = { right: 384, bottom: 0 };
/** How many outside rows get the agent's "why" line. */
const WHY_ROWS = 3;

/** A Nearsite claim's needs, in the shape the panel's fit rows read. */
function nearsiteNeeds(n: NearsiteClaim): ClaimNeeds {
  return { bedrooms: n.beds, bathrooms: n.baths, pets: null, frv: n.budgetMonthly ?? n.maxRate, moveIn: n.moveIn, adults: null, children: null };
}

/** GET a JSON route; throws on a non-2xx answer. */
async function getJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, { cache: "no-store", signal });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as T;
}

// The docked rail (Tailwind's lg, 64rem and up) or the phone sheet: which panel copy is on screen. In rem, like
// Tailwind, so it follows the browser's default font size the same way the lg: classes do.
const WIDE = "(min-width: 64rem)";
const RECHECK_MS = 3000;
const isWide = () => window.matchMedia(WIDE).matches;
function subscribeWide(onChange: () => void) {
  const mq = window.matchMedia(WIDE);
  mq.addEventListener("change", onChange);
  return () => mq.removeEventListener("change", onChange);
}

export default function MapApp({ claimId: initialClaimId, apiKey, mapId }: Props) {
  const { theme, toggle } = useTheme();

  // The claim being worked: from ?claimId on load, then from the Active Claims drawer (F2).
  const [claimId, setClaimId] = useState<string | null>(initialClaimId);
  const claimIdRef = useRef(claimId);
  claimIdRef.current = claimId;
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [activeCount, setActiveCount] = useState<number | null>(null);
  const [summaryOpen, setSummaryOpen] = useState(false);

  const [claim, setClaim] = useState<ClaimResponse | null>(null);
  const [claimError, setClaimError] = useState<string | null>(null);
  const [claimLoading, setClaimLoading] = useState<boolean>(!!claimId);

  // Housing-agent features (MAP_FEATURES via /api/health, the one shared read). All off = today's screen.
  const [features, setFeatures] = useState<Record<FeatureKey, boolean>>(NO_FEATURES);
  useEffect(() => {
    let live = true;
    void featuresOn().then((f) => live && setFeatures(f));
    return () => {
      live = false;
    };
  }, []);
  // A Nearsite claim opened from the drawer (flag `nearsite`). It lives on another Monday board, so it is opened
  // from its own location and needs, and its mondayItemId is the claim id for the outside / scores / ask routes.
  const [nearsite, setNearsite] = useState<NearsiteClaim | null>(null);

  const [center, setCenter] = useState<Center | null>(null);
  const [radius, setRadius] = useState<number>(DEFAULT_RADIUS);
  const [filters, setFilters] = useState<PinFilters>({ pets: false, photos: false, priced: false, hidden: NONE_HIDDEN });
  // One open/closed state for the Filters drawer, shared by the rail and the phone sheet.
  const [filtersOpen, setFiltersOpen] = useState(false);

  const [pins, setPins] = useState<Pin[]>([]);
  const [coverage, setCoverage] = useState<Coverage | null>(null);
  const [pinsLoading, setPinsLoading] = useState(false);
  const [pinsError, setPinsError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selectedIdRef = useRef(selectedId);
  selectedIdRef.current = selectedId;

  // A saved listing edit: the list row, the map pin and the other panel mount take the new values at once.
  // `at` lets a panel mounted later ignore it (it fetches its own, fresher copy); cleared when the selection moves.
  const [editedDetail, setEditedDetail] = useState<{ detail: PropertyDetail; at: number } | null>(null);
  useEffect(() => setEditedDetail(null), [selectedId, claimId]);
  const centerRef = useRef(center);
  centerRef.current = center;
  const applyDetail = useCallback((d: PropertyDetail) => {
    setEditedDetail({ detail: d, at: Date.now() });
    const apply = <T extends object>(p: T): T => {
      const next = { ...p } as Record<string, unknown>;
      for (const { key } of EDIT_FIELDS) if (key in next && key in d) next[key] = d[key as keyof PropertyDetail];
      // The list carries next_availability under its own name.
      if ("available_from" in next && "next_availability" in d) next.available_from = d.next_availability;
      // An address edit moved the pin: the marker, the ≈ flag and the distance in the list follow.
      if ("lat" in next && "lng" in next && typeof d.lat === "number" && typeof d.lng === "number") {
        next.lat = d.lat;
        next.lng = d.lng;
        if ("approximate" in next) next.approximate = d.location_precision === "approximate";
        const c = centerRef.current;
        if (c && "distance_miles" in next) next.distance_miles = milesBetween(c, { lat: d.lat, lng: d.lng });
      }
      return next as T;
    };
    setPins((prev) => prev.map((p) => (p.monday_item_id === d.monday_item_id ? apply(p) : p)));
    setAttachedPins((prev) => prev.map((p) => (p.monday_item_id === d.monday_item_id ? apply(p) : p)));
  }, []);
  // When Monday didn't confirm every field, read the property once more a few seconds later: by then the
  // Monday webhook has brought what Monday really holds into the mirror, and the panel and list show that.
  // The fields Monday did confirm keep the save's values (an unmirrored save's are not in that read yet), and
  // a read made for an older save is dropped once a newer save of the same property has landed.
  const recheckTimers = useRef<ReturnType<typeof setTimeout>[]>([]);
  const saveSeq = useRef(new Map<string, number>());
  useEffect(() => () => recheckTimers.current.forEach(clearTimeout), []);
  const handleEdited = useCallback(
    (d: PropertyDetail, outcome: SavedOutcome) => {
      const id = d.monday_item_id;
      const seq = (saveSeq.current.get(id) ?? 0) + 1;
      saveSeq.current.set(id, seq);
      applyDetail(d);
      if (outcome.unconfirmed.length === 0 || outcome.dryRun) return;
      // Only when the mirror didn't take the confirmed fields does the refetch need them laid back over it;
      // when it did, the fresh read is the truth. The move-in total is kept only if every cost field this save
      // touched was confirmed (otherwise the fresh total is the consistent one).
      const confirmed = outcome.mirrored ? [] : outcome.keys.filter((k) => !outcome.unconfirmed.includes(k));
      const keep: Partial<PropertyDetail> = Object.fromEntries(confirmed.map((k) => [k, d[k]]));
      const costKeys = outcome.keys.filter((k) => COST_KEYS.has(k));
      if (confirmed.length && costKeys.length && costKeys.every((k) => confirmed.includes(k))) keep.move_in_total = d.move_in_total;
      const current = () => saveSeq.current.get(id) === seq;
      recheckTimers.current.push(
        setTimeout(() => {
          if (!current()) return;
          fetch(`/api/properties/${id}`, { cache: "no-store" })
            .then((r) => (r.ok ? (r.json() as Promise<PropertyDetail>) : null))
            .then((fresh) => {
              if (fresh && fresh.monday_item_id === id && current()) applyDetail({ ...fresh, ...keep });
            })
            .catch(() => undefined);
        }, RECHECK_MS),
      );
    },
    [applyDetail],
  );

  // Unsaved listing edits: one session for both panel copies. Anything that would unmount the open form (close,
  // scrim, another property, another claim, a new search) goes through `guard`, which asks "Discard N changes?"
  // first (or, while a save is in flight, runs it right after a successful save).
  const session = useEditSession(handleEdited);
  const guard = session.guard;
  const wide = useSyncExternalStore(subscribeWide, isWide, () => true);
  const dropDraft = session.drop;
  useEffect(() => {
    if (session.draft && session.draft.propertyId !== selectedId) dropDraft();
  }, [selectedId, session.draft, dropDraft]);

  // List row <-> map pin highlight. `from` decides whether the list follows (map hover) or the map pans (pointer on a row).
  const [hover, setHover] = useState<{ id: string; from: HoverSource } | null>(null);
  // Outside rows and pins carry a listing uuid, our homes a Monday id: the uuid says which layer it is.
  const hoveredId = hover && !isListingId(hover.id) ? hover.id : null;
  const hoveredOutsideId = hover && isListingId(hover.id) ? hover.id : null;
  const onHover = useCallback(
    (id: string | null, from: HoverSource = "map") =>
      setHover((prev) => (id === null ? null : prev?.id === id && prev.from === from ? prev : { id, from })),
    [],
  );
  const railRef = useRef<HTMLElement>(null);
  const sheetRef = useRef<HTMLDivElement>(null);
  const [mapError, setMapError] = useState<string | null>(null);
  const [sheetSnap, setSheetSnap] = useState<SheetSnap>("collapsed");
  const [sheetHeaderOpen, setSheetHeaderOpen] = useState(false);

  // Attached options: what the claim already carries, plus anything added this session.
  const [attachedPins, setAttachedPins] = useState<AttachedPin[]>([]);
  const attachedIds = useMemo(() => new Set(attachedPins.map((a) => a.monday_item_id)), [attachedPins]);
  // Bumped after an attach: the claims drawer reads its option counts fresh (they are cached on the server for a minute).
  const [drawerRefresh, setDrawerRefresh] = useState(0);

  // ---- 1. read the claim ----
  const loadClaim = useCallback(async () => {
    if (!claimId || nearsite) return;
    setClaimLoading(true);
    setClaimError(null);
    try {
      const res = await fetch(`/api/claim/${claimId}`, { cache: "no-store" });
      const json = (await res.json()) as ClaimResponse | ApiError;
      if (!res.ok) throw new Error((json as ApiError).error || `HTTP ${res.status}`);
      const c = json as ClaimResponse;
      if (claimIdRef.current !== claimId) return; // switched claims while this was in flight
      setClaim(c);
      setAttachedPins(c.attachedPins);
      if (c.loss) {
        setCenter({ lat: c.loss.lat, lng: c.loss.lng, address: c.loss.address, source: "claim" });
      } else {
        setClaimError("This claim has no damaged-residence address yet. Add it on the claim, or search an address below.");
      }
    } catch (e) {
      if (claimIdRef.current !== claimId) return;
      setClaimError(e instanceof Error ? e.message : "Could not read the claim");
    } finally {
      if (claimIdRef.current === claimId) setClaimLoading(false);
    }
  }, [claimId, nearsite]);

  // Switching claims: drop everything scoped to the old one before the new claim loads,
  // so nothing (selection, attached set, an in-flight add) can land on the wrong claim.
  const switchClaim = useCallback((c: ActiveClaim) => {
    claimIdRef.current = c.id;
    setClaimId(c.id);
    setNearsite(null);
    setClaim(null);
    setClaimError(null);
    setAttachedPins([]);
    setSelectedId(null);
    setCenter(c.lat != null && c.lng != null ? { lat: c.lat, lng: c.lng, address: c.lossAddress ?? "", source: "claim" } : null);
    const url = new URL(window.location.href);
    url.searchParams.set("claimId", c.id);
    window.history.replaceState(null, "", url);
  }, []);
  const selectClaim = useCallback((c: ActiveClaim) => {
    setDrawerOpen(false);
    if (c.id === claimIdRef.current) return;
    guard(() => switchClaim(c));
  }, [guard, switchClaim]);
  // Opening a Nearsite claim only opens it ("Pick up" assigns nothing): centre on it, use its needs.
  const selectNearsite = useCallback(
    (n: NearsiteClaim) => {
      setDrawerOpen(false);
      const id = n.mondayItemId;
      if (!id || id === claimIdRef.current) return;
      guard(() => {
        claimIdRef.current = id;
        setClaimId(id);
        setNearsite(n);
        setClaim(null);
        setClaimLoading(false);
        setAttachedPins([]);
        setSelectedId(null);
        setCenter(n.lat != null && n.lng != null ? { lat: n.lat, lng: n.lng, address: n.lossAddress ?? n.title, source: "claim" } : null);
        setClaimError(n.lat != null && n.lng != null ? null : "This Nearsite claim has no location yet. Search an address below.");
        const url = new URL(window.location.href);
        url.searchParams.delete("claimId"); // not a Claim Process Board item: a reload starts from the claims drawer
        window.history.replaceState(null, "", url);
      });
    },
    [guard],
  );

  // Cmd/Ctrl+K toggles the drawer.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setDrawerOpen((o) => !o);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    void loadClaim();
  }, [loadClaim]);

  // Dry-run chip: tells whoever is testing that Add to claim will not write to Monday.
  const [dryRun, setDryRun] = useState(false);
  useEffect(() => {
    let live = true;
    void readHealth().then((h) => live && setDryRun(!!h?.dryRun));
    return () => {
      live = false;
    };
  }, []);

  // ---- 1b. the claim being worked, for the housing-agent pieces: a Claim Process claim or an open Nearsite one ----
  const work = useMemo(
    () =>
      claim
        ? { id: claim.id, name: claim.name, needs: claim.needs, accountManager: claim.brief?.accountManager ?? null }
        : nearsite?.mondayItemId
          ? { id: nearsite.mondayItemId, name: nearsite.title, needs: nearsiteNeeds(nearsite), accountManager: nearsite.assignedTo }
          : null,
    [claim, nearsite],
  );
  const workId = work?.id ?? null;
  const workIdRef = useRef(workId);
  workIdRef.current = workId;

  // Outside homes (flag `outside`): read once per claim, again after the agent or an add changed them.
  const [outside, setOutside] = useState<OutsideResponse | null>(null);
  const [outsideHidden, setOutsideHidden] = useState(false);
  // A failed read keeps the last good list and shows a short message with Retry (in the list area).
  const [outsideError, setOutsideError] = useState(false);
  const loadOutside = useCallback(() => {
    const id = workIdRef.current;
    if (!features.outside || !id) return;
    getJson<OutsideResponse>(`/api/claim/${id}/outside`)
      .then((r) => {
        if (workIdRef.current !== id) return;
        setOutside(r);
        setOutsideError(false);
      })
      .catch(() => {
        if (workIdRef.current === id) setOutsideError(true);
      });
  }, [features.outside]);
  useEffect(() => {
    setOutside(null);
    setOutsideError(false);
    loadOutside();
  }, [workId, loadOutside]);
  const outsideHomes = useMemo<OutsideHome[]>(() => (features.outside && workId && outside?.enabled ? outside.homes : []), [features.outside, workId, outside]);

  // Match scores (flag `bestMatch`).
  const [scores, setScores] = useState<Score[] | null>(null);
  const [scoresLoading, setScoresLoading] = useState(false);
  const [scoresError, setScoresError] = useState(false);
  const [scoresTry, setScoresTry] = useState(0);
  useEffect(() => {
    setScores(null);
    setScoresError(false);
    if (!features.bestMatch || !workId) {
      setScoresLoading(false);
      return;
    }
    const ctrl = new AbortController();
    setScoresLoading(true);
    getJson<ScoresResponse>(`/api/claim/${workId}/scores`, ctrl.signal)
      .then((r) => setScores(r.enabled ? r.scores : []))
      .catch((e) => {
        if ((e as Error).name !== "AbortError") setScoresError(true);
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setScoresLoading(false);
      });
    return () => ctrl.abort();
  }, [features.bestMatch, workId, scoresTry]);
  const scoreFor = useCallback((propertyId: string | null | undefined) => (propertyId && scores?.find((x) => x.propertyId === propertyId)) || null, [scores]);

  // Submit status (flag `submit`): read once per claim (Claim Process claims only: Nearsite ones have no options yet).
  const [submitStatus, setSubmitStatus] = useState<SubmitStatusResponse | null>(null);
  const submitClaimId = features.submit && claim ? claim.id : null;
  const loadSubmit = useCallback(() => {
    const id = submitClaimId;
    if (!id) return;
    getJson<SubmitStatusResponse>(`/api/claim/${id}/submit-status`)
      .then((r) => workIdRef.current === id && setSubmitStatus(r.enabled ? r : null))
      .catch(() => undefined);
  }, [submitClaimId]);
  useEffect(() => {
    setSubmitStatus(null);
    loadSubmit();
  }, [loadSubmit]);
  const submitFor = useCallback(
    (propertyId: string | null | undefined) => (submitStatus && propertyId ? submitStatus.options.find((o) => o.propertyId === propertyId) ?? null : null),
    [submitStatus],
  );

  // Claims agent graph (flag `agentGraph`): where the agent has this claim, read per claim and after each decision.
  const [agentState, setAgentState] = useState<AgentState | null>(null);
  // Follows the open work item, so a Nearsite claim from the drawer gets the cockpit too.
  const agentClaimId = agentClaimFor(features.agentGraph, work);
  const agentSentAt = useRef<number | null>(null);
  const loadAgent = useCallback(() => {
    const id = agentClaimId;
    if (!id) return;
    getJson<AgentState>(`/api/claim/${id}/agent`)
      .then((r) => workIdRef.current === id && setAgentState(r.enabled ? r : null))
      .catch(() => undefined);
  }, [agentClaimId]);
  useEffect(() => {
    setAgentState(null);
    agentSentAt.current = null;
    loadAgent();
  }, [loadAgent]);
  // The agent moves the claim on its own (a reply, a call, a decision it picked up), so keep reading while the
  // claim is open: every few seconds right after a decision, then every 20 s, and at once when the tab returns.
  useEffect(() => {
    if (!agentClaimId) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const schedule = () => {
      const delay = agentPollDelay(Date.now(), agentSentAt.current, document.hidden);
      if (delay === null) return;
      timer = setTimeout(() => {
        loadAgent();
        schedule();
      }, delay);
    };
    const onVisible = () => {
      clearTimeout(timer);
      if (!document.hidden) loadAgent();
      schedule();
    };
    schedule();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [agentClaimId, loadAgent]);
  const sendAgent = useCallback(
    async (ev: Record<string, unknown>) => {
      if (!agentClaimId) return false;
      try {
        const res = await fetch(`/api/claim/${agentClaimId}/agent/event`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(ev),
        });
        if (res.ok) {
          agentSentAt.current = Date.now();
          loadAgent();
        }
        return res.ok;
      } catch {
        return false;
      }
    },
    [agentClaimId, loadAgent],
  );

  // Agent chat (flag `chat`).
  const [chatOpen, setChatOpen] = useState(false);
  const chat = useAgentChat({ claimId: features.chat ? workId : null, open: chatOpen, enabled: features.chat, onChanged: loadOutside });

  // ---- 2. pins inside the radius ----
  useEffect(() => {
    if (!center) return;
    const ctrl = new AbortController();
    setPinsLoading(true);
    setPinsError(null);
    (async () => {
      try {
        const qs = new URLSearchParams({ lat: String(center.lat), lng: String(center.lng), miles: String(radius) });
        const res = await fetch(`/api/properties?${qs}`, { signal: ctrl.signal, cache: "no-store" });
        const json = (await res.json()) as PropertiesResponse | ApiError;
        if (!res.ok) throw new Error((json as ApiError).error || `HTTP ${res.status}`);
        const data = json as PropertiesResponse;
        setPins(data.pins);
        setCoverage(data.coverage);
      } catch (e) {
        if ((e as Error).name === "AbortError") return;
        setPinsError(e instanceof Error ? e.message : "Could not load properties");
        setPins([]);
      } finally {
        if (!ctrl.signal.aborted) setPinsLoading(false);
      }
    })();
    return () => ctrl.abort();
  }, [center, radius]);

  const selectedPin = useMemo(() => pins.find((p) => p.monday_item_id === selectedId) ?? null, [pins, selectedId]);

  const handleAttached = useCallback(
    (propertyId: string) => {
      const p = pins.find((x) => x.monday_item_id === propertyId);
      setAttachedPins((prev) =>
        prev.some((a) => a.monday_item_id === propertyId)
          ? prev
          : [
              ...prev,
              {
                monday_item_id: propertyId,
                name: p?.name ?? "Property",
                lat: p?.lat ?? null,
                lng: p?.lng ?? null,
                group_title: p?.group_title ?? null,
                monthly_rate: p?.monthly_rate ?? null,
                bedrooms: p?.bedrooms ?? null,
                bathrooms: p?.bathrooms ?? null,
                map_status: asMapStatus(p?.map_status),
              },
            ],
      );
      // The option counts and the outside list (which homes are on the claim now) change with the attach.
      loadSubmit();
      loadOutside();
      setDrawerRefresh((n) => n + 1);
    },
    [pins, loadSubmit, loadOutside],
  );

  const onSelect = useCallback(
    (id: string) => {
      const go = () => {
        setSelectedId(id);
        setSheetSnap("collapsed");
      };
      if (id === selectedIdRef.current) go(); // same property: the open form stays
      else guard(go);
    },
    [guard],
  );
  const closePanel = useCallback(() => guard(() => setSelectedId(null)), [guard]);

  // Pointing at a pin on the map brings its row into view in whichever results list is showing.
  useEffect(() => {
    if (hover?.from !== "map") return;
    const rowId = `${isListingId(hover.id) ? "row-out-" : "row-"}${hover.id}`;
    const rows = [railRef, sheetRef].map((r) => r.current?.querySelector<HTMLElement>(`#${CSS.escape(rowId)}`));
    rows.find((row) => row && row.offsetParent !== null)?.scrollIntoView({ block: "nearest" });
  }, [hover]);

  // A bad-link report from the panel shows on the list straight away, without waiting for the sync.
  const handleFlagged = useCallback((propertyId: string) => {
    setPins((prev) => prev.map((p) => (p.monday_item_id === propertyId ? { ...p, link_status: BAD_LINK } : p)));
  }, []);

  const visiblePins = useMemo(() => pins.filter((p) => passesFilters(p, filters)), [pins, filters]);

  // The list: our homes, plus outside homes (flag `outside`), ordered Nearest (today's rule) or Best match (flag `bestMatch`).
  const listedOutside = features.outside && workId && !outsideHidden ? outsideHomes : null;
  const listedScores = features.bestMatch ? scores : null;
  // Outside homes that are already one of ours (on the map, filtered out, or attached) are not listed twice.
  const knownPropertyIds = useMemo(() => new Set([...attachedIds, ...pins.map((p) => p.monday_item_id)]), [attachedIds, pins]);
  const [sortChoice, setSortChoice] = useState<SortMode>("best");
  useEffect(() => {
    if (features.bestMatch) setSortChoice(readSortChoice());
  }, [features.bestMatch]);
  // Spec: while scores load the list stays Nearest; when they land it switches to Best match only if nobody has
  // scrolled the list yet (otherwise it holds Nearest until the toggle is used).
  const listScrolled = useRef(false);
  const [holdNearest, setHoldNearest] = useState(false);
  useEffect(() => {
    listScrolled.current = false;
    setHoldNearest(false);
  }, [workId]);
  useEffect(() => {
    if (!features.bestMatch) return;
    const onScroll = (e: Event) => {
      const t = e.target as HTMLElement | null;
      if (t?.matches?.('ul[aria-label="Results"]') && t.scrollTop > 0) listScrolled.current = true;
    };
    document.addEventListener("scroll", onScroll, true);
    return () => document.removeEventListener("scroll", onScroll, true);
  }, [features.bestMatch]);
  const wasScoring = useRef(false);
  useEffect(() => {
    if (wasScoring.current && !scoresLoading && listScrolled.current) setHoldNearest(true);
    wasScoring.current = scoresLoading;
  }, [scoresLoading]);
  const sortValue: SortMode = holdNearest ? "nearest" : sortChoice;
  const bestAvailable = useMemo(
    () => !!listedScores && bestMatchAvailable(sortResults({ pins: visiblePins, outside: listedOutside, scores: listedScores, mode: "nearest", knownPropertyIds })),
    [visiblePins, listedOutside, listedScores, knownPropertyIds],
  );
  const sortMode: SortMode = features.bestMatch ? effectiveSort(sortValue, bestAvailable) : "nearest";
  const items = useMemo(
    () => sortResults({ pins: visiblePins, outside: listedOutside, scores: listedScores, mode: sortMode, knownPropertyIds }),
    [visiblePins, listedOutside, listedScores, sortMode, knownPropertyIds],
  );
  const noLocation = useMemo(() => noLocationStart(items, sortMode), [items, sortMode]);
  const outsideListed = useMemo(() => items.filter((i) => i.kind === "outside").length, [items]);
  // The map key counts the same homes as the list ("71 outside"), even while outside homes are hidden: the raw
  // answer also holds homes that broke a rule or are already drawn as one of ours, which the list leaves out.
  const outsideKeyCount = useMemo(
    () =>
      features.outside && workId
        ? sortResults({ pins: visiblePins, outside: outsideHomes, scores: null, mode: "nearest", knownPropertyIds }).filter((i) => i.kind === "outside").length
        : 0,
    [features.outside, workId, visiblePins, outsideHomes, knownPropertyIds],
  );
  const changeSort = useCallback((m: SortMode) => {
    setHoldNearest(false);
    setSortChoice(m);
    saveSortChoice(m);
  }, []);

  // Outside pins: homes with coordinates that are not already drawn as one of ours (at most 50).
  const outsidePins = useMemo(
    () => (features.outside && workId ? pinnableOutside(outsideHomes, { drawnPropertyIds: knownPropertyIds }) : null),
    [features.outside, workId, outsideHomes, knownPropertyIds],
  );

  // The selected outside home (a listing uuid in selectedId). When it leaves the list, the panel closes.
  const selectedOutside = useMemo(
    () => (isListingId(selectedId) ? outsideHomes.find((h) => h.listingId === selectedId) ?? null : null),
    [selectedId, outsideHomes],
  );
  const panelOpen = !!selectedId && (!isListingId(selectedId) || !!selectedOutside);
  useEffect(() => {
    if (isListingId(selectedId) && outside && !selectedOutside) setSelectedId(null);
  }, [selectedId, outside, selectedOutside]);
  const handleOutsideAdded = useCallback(() => {
    void loadClaim();
    loadOutside();
    loadSubmit();
    setDrawerRefresh((n) => n + 1); // the option counts in the claims drawer change with an add too
  }, [loadClaim, loadOutside, loadSubmit]);

  // A hovered row or pin that filtering, the radius or an add took off the map never sends a mouseleave.
  useEffect(() => {
    if (hoveredId && !attachedIds.has(hoveredId) && !visiblePins.some((p) => p.monday_item_id === hoveredId)) setHover(null);
    if (hoveredOutsideId && (outsideHidden || !outsideHomes.some((h) => h.listingId === hoveredOutsideId))) setHover(null);
  }, [hoveredId, visiblePins, attachedIds, hoveredOutsideId, outsideHidden, outsideHomes]);

  // The legend counts what the other filters leave in view, so a hidden colour still shows its number.
  const statusCounts = useMemo(() => {
    const counts: Record<PinStatus, number> = { green: 0, yellow: 0, red: 0, unavailable: 0 };
    for (const p of pins) if (passesFilters(p, { ...filters, hidden: NONE_HIDDEN })) counts[pinStatus(p)]++;
    return counts;
  }, [pins, filters]);

  const needsMissing = useMemo(() => {
    if (!claim) return [];
    const missing: string[] = [];
    if (claim.needs.bedrooms == null) missing.push("Beds");
    if (claim.needs.bathrooms == null) missing.push("Baths");
    if (claim.needs.frv == null) missing.push("FRV");
    return missing;
  }, [claim]);

  // The pieces of the results column. Desktop lays them out as the docked rail; phones put the same pieces in <ResultsSheet>.
  // `touch` only makes the tappable controls 44px tall (phones); nothing else differs.
  const searchBlock = (
    <SearchBox
      apiKey={apiKey}
      placeholder="Loss address"
      badge={center?.source === "claim" ? "from claim" : undefined}
      value={center?.source === "claim" ? center.address : undefined}
      onPick={(loc) =>
        guard(() => {
          setSelectedId(null);
          setCenter({ ...loc, source: "search" });
        })
      }
      onClear={() => {
        if (claim?.loss) setCenter({ lat: claim.loss.lat, lng: claim.loss.lng, address: claim.loss.address, source: "claim" });
        else setCenter(null);
      }}
    />
  );
  const activeFilters = (filters.pets ? 1 : 0) + (filters.photos ? 1 : 0) + (filters.priced ? 1 : 0) + PIN_ORDER.filter((s) => filters.hidden[s]).length;
  const controlsBlock = (touch: boolean) => (
    <div className="flex flex-col gap-2.5 border-b border-line p-3">
      {searchBlock}

      <div className="flex items-center justify-between gap-2">
        <span className="text-[13px] text-muted">Radius</span>
        <div role="radiogroup" aria-label="Search radius" className="inline-flex gap-0 rounded-[7px] border border-line bg-surface-muted p-0.5">
          {RADII.map((r) => (
            <button
              key={r}
              type="button"
              role="radio"
              aria-checked={radius === r}
              onClick={() => setRadius(r)}
              className={cn(
                "whitespace-nowrap rounded-[5px] px-1.5 text-[12px] font-medium",
                touch ? "h-[44px] min-w-[44px] px-2.5 text-[13px]" : "h-7",
                radius === r ? "bg-surface text-ink shadow-[0_1px_2px_rgba(0,0,0,0.12)]" : "text-muted",
              )}
            >
              {r} mi
            </button>
          ))}
        </div>
      </div>

      {/* Filters and the colour key fold away; the summary shows how many are on. */}
      <details className="group rounded-lg border border-line bg-surface-muted" open={filtersOpen} onToggle={(e) => setFiltersOpen((e.currentTarget as HTMLDetailsElement).open)}>
        <summary className="flex min-h-[44px] cursor-pointer list-none items-center justify-between gap-2 px-2.5 text-[11px] font-medium uppercase tracking-wide text-muted">
          <span className="inline-flex items-center gap-1.5">
            <SlidersHorizontal className="h-3 w-3" aria-hidden="true" />
            Filters
            {activeFilters > 0 && (
              <span className="rounded-full bg-ink px-1.5 py-px text-[10px] font-semibold normal-case tracking-normal text-bg">{activeFilters} on</span>
            )}
          </span>
          <ChevronDown className="h-3.5 w-3.5 shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
        </summary>
        <div className="flex flex-col gap-2.5 border-t border-line px-2.5 py-2.5">
      <div className="flex flex-wrap gap-1.5" aria-label="Filters">
        <FilterPill
          touch={touch}
          icon={<PawPrint className="h-3 w-3" />}
          label="Pets allowed"
          on={filters.pets}
          onClick={() => setFilters((f) => ({ ...f, pets: !f.pets }))}
        />
        <FilterPill
          touch={touch}
          icon={<Images className="h-3 w-3" />}
          label="Has photos"
          on={filters.photos}
          onClick={() => setFilters((f) => ({ ...f, photos: !f.photos }))}
        />
        <FilterPill
          touch={touch}
          icon={<DollarSign className="h-3 w-3" />}
          label="Rent listed"
          on={filters.priced}
          onClick={() => setFilters((f) => ({ ...f, priced: !f.priced }))}
        />
      </div>

      <MapKey
        variant="rail"
        touch={touch}
        counts={statusCounts}
        hidden={filters.hidden}
        onToggle={(st) => setFilters((f) => ({ ...f, hidden: { ...f.hidden, [st]: !f.hidden[st] } }))}
        {...(outsidePins && { outsideCount: outsideKeyCount, outsideHidden, onToggleOutside: () => setOutsideHidden((h) => !h) })}
      />
        </div>
      </details>
    </div>
  );
  // The claim's place on the agent's graph, for a Claim Process claim and a Nearsite claim alike.
  const agentBlock = () =>
    features.agentGraph &&
    agentState?.claimKey && (
      <div className="border-b border-line p-3">
        <ClaimAgentLine state={agentState} send={sendAgent} />
      </div>
    );
  // Hands-off cockpit (flag `cockpit`), for the open work item. The search switch comes first: nothing is searched
  // and no landlord is contacted for the claim until a person turns it on. Under it, what the agent has done on
  // the claim (it draws nothing until the agent has the claim).
  const cockpitBlock = () =>
    features.cockpit &&
    workId && (
      <div className="flex flex-col gap-3 border-b border-line p-3" data-cockpit>
        <SearchSwitch key={workId} claimId={workId} />
        <ClaimCockpit claimId={workId} canDrop={features.agentGraph} />
      </div>
    );
  const needsBlock = (touch: boolean) =>
    claim && (
      <div className="flex flex-col gap-2 border-b border-line p-3">
        <div className="flex items-baseline justify-between gap-2">
          <span className="nh-eyebrow">The family needs</span>
          <a
            href={mondayItemUrl(MONDAY_BOARDS.claim, claim.id)}
            target="_blank"
            rel="noreferrer noopener"
            className={cn("text-xs no-underline", touch && "inline-flex min-h-[44px] items-center")}
          >
            Edit on Monday →
          </a>
        </div>
        {needsMissing.length > 0 && (
          <p
            className="inline-flex h-7 w-fit items-center rounded-md border border-dashed px-2.5 text-[13px]"
            style={{ borderColor: "var(--amber-line)", color: "var(--amber-ink)" }}
          >
            {needsMissing.join(" · ")} not on claim
          </p>
        )}
        <ClaimBrief
          name={claim.name}
          brief={claim.brief}
          hideGlance={touch}
          {...(features.submit && { submitCounts: submitStatus ? { ...submitStatus.counts, options: submitStatus.options.length } : null })}
        />
        <button
          type="button"
          disabled={attachedPins.length === 0}
          onClick={() => setSummaryOpen(true)}
          title={attachedPins.length === 0 ? "Add at least one option to the claim first" : "Preview and email the options to the relocation specialist"}
          className={cn(
            "mt-0.5 inline-flex items-center justify-center gap-2 rounded-lg text-[13px] font-medium",
            touch ? "h-[44px]" : "h-9",
            attachedPins.length === 0 ? "cursor-not-allowed border border-dashed border-line2 text-muted" : "bg-ink text-bg hover:brightness-110",
          )}
        >
          <Send className="h-3.5 w-3.5" />
          Send summary{attachedPins.length > 0 ? ` (${attachedPins.length} option${attachedPins.length === 1 ? "" : "s"})` : ""}
        </button>
      </div>
    );
  const resultRows = (
    <>
      {features.outside && workId && outsideError && !outsideHidden && (
        <li role="alert" className="mx-1 my-1 flex flex-col items-start gap-2 rounded-lg border border-dashed border-line2 p-2.5 text-[13px] text-muted">
          <span>Could not load the homes found outside our database.</span>
          <button
            type="button"
            onClick={loadOutside}
            className="inline-flex min-h-[44px] items-center rounded-md border border-line bg-surface px-3 font-medium text-ink lg:h-8 lg:min-h-0"
          >
            Retry
          </button>
        </li>
      )}
      {pinsLoading && visiblePins.length === 0 ? (
        [...Array(6)].map((_, i) => <li key={i} className="nh-skeleton m-1 h-12" />)
      ) : (
        (() => {
          let outsideSeen = 0;
          return items.map((item, i) => {
            const id = itemId(item);
            const row =
              item.kind === "ours" ? (
                <ResultRow
                  key={id}
                  pin={item.pin}
                  {...(features.bestMatch && { score: item.score })}
                  selected={selectedId === id}
                  hovered={hoveredId === id}
                  claimId={claimId}
                  onSelect={onSelect}
                  onHover={onHover}
                />
              ) : (
                <OutsideRow
                  key={id}
                  home={item.home}
                  score={item.score}
                  frv={work?.needs.frv ?? null}
                  why={outsideSeen++ < WHY_ROWS ? (item.score?.why ?? null) : null}
                  selected={selectedId === id}
                  hovered={hoveredOutsideId === id}
                  onSelect={onSelect}
                  onHover={onHover}
                />
              );
            return noLocation?.index === i ? [<NoLocationDivider key="no-location" count={noLocation.count} />, row] : row;
          });
        })()
      )}
      {outsidePins && outsidePins.capped > 0 && !outsideHidden && (
        <li className="px-1 py-2 text-xs text-muted">Showing the best 50 outside homes on the map.</li>
      )}
      {coverage && coverage.unmapped > 0 && (
        <li className="mt-1 flex flex-col gap-1 border-t border-line px-1 py-2.5 text-xs text-muted">
          <span>{coverage.unmapped.toLocaleString("en-US")} properties have no coordinates and cannot appear on any map yet.</span>
          <a href={mondayItemUrl(MONDAY_BOARDS.property)} target="_blank" rel="noreferrer noopener" className="inline-flex min-h-[44px] items-center font-medium no-underline lg:min-h-0">
            What&apos;s being done about it →
          </a>
        </li>
      )}
    </>
  );
  const countLabel = center
    ? `${visiblePins.length.toLocaleString("en-US")} within ${radius} mi${outsideListed ? ` · ${outsideListed} outside` : ""}`
    : "—";
  const sortToggle = (className: string, withCount: boolean) => (
    <SortToggle
      className={className}
      value={sortValue}
      onChange={changeSort}
      bestAvailable={bestAvailable}
      loading={scoresLoading}
      claimOpen={!!workId}
      error={scoresError}
      onRetry={() => setScoresTry((n) => n + 1)}
      {...(withCount && { countLabel })}
    />
  );
  const compactSummary = [center?.address || "Loss address", `${radius} mi`, activeFilters ? `${activeFilters} filter${activeFilters === 1 ? "" : "s"}` : "no filters"].join(" · ");

  // Desktop rail, two rows: the controls take what they need but shrink and scroll when the column is short, and the results
  // always keep at least 40% (12rem at the least). Without this the controls pushed the list down to a few pixels.
  const railContent = claim || center ? (
    <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] grid-rows-[minmax(0,auto)_minmax(max(12rem,40%),1fr)]">
      <div className="nh-scroll min-h-0 overflow-y-auto">
        {controlsBlock(false)}
        {needsBlock(false)}
        {agentBlock()}
        {cockpitBlock()}
      </div>

      <div className="flex min-h-0 flex-col">
        {features.bestMatch ? (
          sortToggle("px-3 pb-1.5 pt-2.5", true)
        ) : (
          <div className="flex items-baseline justify-between px-3 pb-1.5 pt-2.5">
            <span className="text-[13px] text-muted">{countLabel}</span>
            <span className="text-xs text-muted">green first, then nearest</span>
          </div>
        )}

        <ul aria-label="Results" className="nh-scroll flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto px-2 pb-2">
          {resultRows}
        </ul>
      </div>
    </div>
  ) : null;

  // One copy per layout; `active` says which one is on screen, and only that one shows the edit form.
  const panelFor = (rail: boolean) =>
    selectedOutside ? (
      <OutsidePanel
        key={`${workId ?? "none"}:${selectedOutside.listingId}`}
        home={selectedOutside}
        claim={claim ? { id: claim.id, name: claim.name, accountManager: claim.brief?.accountManager ?? null } : null}
        canAdd={features.addOutside}
        onAdded={handleOutsideAdded}
        onAddressSaved={loadOutside}
        onClose={closePanel}
        {...(features.bestMatch &&
          (scoresLoading || scoreFor(selectedOutside.propertyItemId)) && {
            score: <MatchScore score={scoreFor(selectedOutside.propertyItemId)} loading={scoresLoading} />,
          })}
        {...(features.submit && { submit: submitFor(selectedOutside.propertyItemId) })}
      >
        {features.templates && selectedOutside.outreach && (
          <Section title="Outreach">
            <OutreachLine enabled outreach={selectedOutside.outreach} />
          </Section>
        )}
      </OutsidePanel>
    ) : selectedId && !isListingId(selectedId) ? (
    <PropertyPanel
      key={`${claim?.id ?? "none"}:${selectedId}`}
      propertyId={selectedId}
      pin={selectedPin}
      claim={claim ? { id: claim.id, name: claim.name, accountManager: claim.brief?.accountManager ?? null } : null}
      needs={work?.needs ?? null}
      attached={attachedIds.has(selectedId)}
      onAttached={handleAttached}
      onFlagged={handleFlagged}
      edited={editedDetail}
      session={session}
      active={rail === wide}
      onClose={closePanel}
      {...(features.bestMatch && workId && { score: scoreFor(selectedId), scoreLoading: scoresLoading })}
      {...(features.submit && submitStatus && { submit: submitFor(selectedId) })}
      {...(features.findPhone && { findPhone: true })}
      {...(features.templates && { templates: true })}
      {...(features.agentGraph && agentState?.claimKey && { agent: { home: homeStep(agentState, selectedId), send: sendAgent } })}
    />
  ) : null;

  return (
    <div className="flex h-dvh flex-col overflow-hidden bg-bg">
      {/* ---------- Header ---------- */}
      <header className="z-20 flex h-12 shrink-0 items-center gap-3 border-b border-line bg-surface px-4">
        <button
          type="button"
          onClick={() => setDrawerOpen(true)}
          aria-label="Active claims"
          title="Active claims (Ctrl/⌘ K)"
          className="-ml-1.5 inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-line bg-surface px-2 text-[13px] font-medium"
        >
          <Inbox className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">Claims</span>
          {activeCount != null && (
            <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-ink px-1.5 font-mono text-[11px] text-bg">
              {activeCount}
            </span>
          )}
        </button>
        <div className="flex min-w-0 items-center gap-2 text-sm">
          <span className="hidden whitespace-nowrap font-semibold sm:inline tracking-[-0.01em]">Nova Havens</span>
          <span className="hidden text-line2 sm:inline">/</span>
          <span className="hidden whitespace-nowrap text-muted sm:inline">Claims</span>
          {claim && (
            <>
              <span className="hidden text-line2 sm:inline">/</span>
              <span className="truncate font-medium">{claim.name}</span>
              <span className="hidden shrink-0 rounded px-1.5 py-px font-mono text-[11px] text-muted sm:inline" style={{ border: "1px solid var(--line)" }}>
                {claim.id}
              </span>
            </>
          )}
          {nearsite && !claim && (
            <>
              <span className="hidden text-line2 sm:inline">/</span>
              <span className="truncate font-medium">{nearsite.title}</span>
              <span className="hidden shrink-0 items-center rounded px-1.5 py-px text-muted sm:inline-flex" style={{ border: "1px solid var(--line)" }} data-claim-source="nearsite">
                <BrandLogo brand="nearsite" size={16} />
              </span>
            </>
          )}
          {!claimId && !claim && <span className="truncate text-muted">Property map</span>}
        </div>

        <div className="ml-auto flex items-center gap-2 text-[13px]">
          {dryRun && (
            <span
              title="MONDAY_DRY_RUN=1: Add to claim logs the change instead of writing to Monday."
              className="inline-flex h-8 items-center rounded-md px-2.5 font-medium"
              style={{ color: "var(--amber-ink)", background: "var(--amber-bg)", border: "1px solid var(--amber-line)" }}
            >
              Dry run
            </span>
          )}
          {coverage && (
            <span
              title="Properties with no coordinates in the database cannot appear on any map until they are geocoded."
              className="hidden h-8 items-center gap-1.5 rounded-md px-2.5 sm:inline-flex"
              style={{ color: "var(--amber-ink)", background: "var(--amber-bg)", border: "1px solid var(--amber-line)" }}
            >
              <span className="inline-block h-1.5 w-1.5 rounded-full" style={{ background: "var(--loss)" }} />
              {Math.round((coverage.mappable / (coverage.mappable + coverage.unmapped || 1)) * 100)}% of database mappable
            </span>
          )}
          <button
            type="button"
            onClick={toggle}
            aria-label={theme === "dark" ? "Switch to light" : "Switch to dark"}
            title={theme === "dark" ? "Switch to light" : "Switch to dark"}
            className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-line bg-surface text-ink"
          >
            {theme === "dark" ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
          </button>
          {claimId && !nearsite && (
            <button
              type="button"
              onClick={() => void loadClaim()}
              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line bg-surface px-2.5 font-medium"
              title="Re-read the claim from Monday"
            >
              <RefreshCw className={cn("h-3.5 w-3.5", claimLoading && "animate-spin")} />
              <span className="hidden sm:inline">Refresh</span>
            </button>
          )}
        </div>
      </header>

      <ActiveClaimsDrawer
        open={drawerOpen}
        onOpenChange={setDrawerOpen}
        selectedId={claimId}
        onSelect={selectClaim}
        onCount={setActiveCount}
        refreshKey={drawerRefresh}
        {...(features.nearsite && { onSelectNearsite: selectNearsite })}
      />

      {claim && <SummarySheet claimId={claim.id} open={summaryOpen} onOpenChange={setSummaryOpen} />}

      {/* ---------- Workspace ---------- */}
      <div className="relative flex min-h-0 flex-1">
        {/* ---------- Left rail (docked, lg+) ---------- */}
        {center && (
          <aside ref={railRef} aria-label="Search and results" className="hidden w-80 shrink-0 flex-col border-r border-line bg-surface lg:flex">
            {railContent}
          </aside>
        )}

        {/* ---------- Map ---------- */}
        <div className="relative min-w-0 flex-1">
          {apiKey ? (
            <MapCanvas
              apiKey={apiKey}
              mapId={mapId}
              center={center}
              radiusMiles={radius}
              pins={pins}
              attachedPins={attachedPins}
              attachedIds={attachedIds}
              selectedId={isListingId(selectedId) ? null : selectedId}
              hoveredId={hoveredId}
              panToHovered={hover?.from === "list"}
              filters={filters}
              onSelect={onSelect}
              onHover={onHover}
              onError={setMapError}
              {...(outsidePins && {
                outside: outsidePins.homes,
                selectedOutsideId: selectedOutside?.listingId ?? null,
                hoveredOutsideId,
                outsideHidden,
                onSelectOutside: onSelect,
                onHoverOutside: onHover,
              })}
              {...(features.chat && { zoomTopRight: true, avoid: chatOpen && wide ? CHAT_AVOID : null })}
            />
          ) : (
            <Blocker title="Google Maps key missing" body="Set NEXT_PUBLIC_GOOGLE_MAPS_API_KEY in the deployment environment." />
          )}
          {mapError && <Blocker title="Google Maps failed to load" body={mapError} />}

          {/* Empty state: the address is the whole screen */}
          {!center && (
            <div className="absolute inset-0 z-10 flex items-center justify-center p-6" style={{ background: "var(--scrim)" }}>
              <div className="flex w-full max-w-[520px] flex-col gap-3">
                <div className="flex flex-col gap-1 px-0.5">
                  <h1 className="text-[22px] font-semibold tracking-[-0.02em]">Please enter the loss address</h1>
                  <p className="text-[13px] text-muted">
                    {claimId
                      ? claimLoading
                        ? "Loading the claim…"
                        : claimError ?? "Type the damaged-residence address."
                      : "Pick a claim from Claims (Ctrl/⌘ K) to start from its loss address, or type one."}
                  </p>
                </div>
                <SearchBox
                  apiKey={apiKey}
                  size="hero"
                  placeholder="Street, city, state"
                  onPick={(loc) =>
                    guard(() => {
                      setSelectedId(null);
                      setCenter({ ...loc, source: "search" });
                    })
                  }
                />
                <p className="px-0.5 text-xs text-muted">Suggestions by Google Places · one search is one billable session, however many keystrokes.</p>
              </div>
            </div>
          )}

          {(claimError || pinsError) && center && (
            <div
              className="pointer-events-none absolute left-3 z-10 max-w-[calc(100%-24px)] lg:top-3"
              style={{ top: "3rem" }}
            >
              <div
                className="pointer-events-auto rounded-lg px-3 py-2 text-xs shadow-sm"
                style={{ border: "1px solid var(--bad-line)", background: "var(--bad-bg)", color: "var(--bad-ink)" }}
              >
                <AlertTriangle className="mr-1 inline h-3.5 w-3.5 align-text-bottom" />
                {claimError ?? pinsError}
              </div>
            </div>
          )}

          {/* Legend */}
          {center && (
            <div className="pointer-events-none absolute bottom-3 left-3 z-10 max-w-[calc(100%-24px)] max-lg:bottom-[68px]">
              <MapKey
                variant="floating"
                attachedCount={attachedPins.length}
                loading={pinsLoading}
                {...(outsidePins && { outsideCount: outsideKeyCount, outsideHidden })}
                {...((outsidePins || features.chat) && { short: !wide })}
                {...(features.chat && { chatOpen: chatOpen && wide })}
              />
            </div>
          )}

          {/* Agent chat (flag `chat`): bubble bottom right of the map, window over the map */}
          {features.chat && (
            <>
              <AgentBubble
                open={chatOpen}
                onOpenChange={setChatOpen}
                badge={chat.badge}
                running={chat.running}
                noClaim={!work}
                sheetSnap={sheetSnap}
                hidden={panelOpen && !wide}
              />
              <AgentChat
                open={chatOpen}
                onClose={() => setChatOpen(false)}
                claim={work ? { id: work.id, name: work.name, frv: work.needs.frv } : null}
                selectedHome={
                  selectedOutside
                    ? { id: selectedOutside.listingId, name: selectedOutside.title }
                    : selectedPin
                      ? { id: selectedPin.monday_item_id, name: selectedPin.name ?? "this home" }
                      : null
                }
                messages={chat.messages}
                status={chat.status}
                canUndo={chat.canUndo}
                onSend={(t) => chat.send(t)}
                onMoreLike={chat.moreLike}
                onStop={chat.stop}
                onUndo={chat.undo}
                onRetry={chat.retry}
                onOpenClaims={() => {
                  setChatOpen(false);
                  setDrawerOpen(true);
                }}
              />
            </>
          )}

          {/* Compact: panel floats over the map */}
          {panelOpen && (
            <div className="absolute inset-0 z-30 lg:hidden">
              <div className="absolute inset-0" style={{ background: "var(--scrim)" }} onClick={closePanel} />
              <div className="absolute inset-x-3 bottom-3 top-3 flex overflow-hidden rounded-xl border border-line shadow-[0_12px_40px_rgba(0,0,0,0.25)] sm:inset-x-auto sm:right-3 sm:w-[400px]">
                {panelFor(false)}
              </div>
            </div>
          )}
        </div>

        {/* ---------- Docked panel (lg+) ---------- */}
        {panelOpen && (
          <div className="hidden w-[400px] shrink-0 border-l border-line lg:flex">
            {panelFor(true)}
          </div>
        )}

        {/* ---------- Mobile bottom sheet (below lg): peek / half / expanded ---------- */}
        {center && (
          <ResultsSheet
            sheetRef={sheetRef}
            snap={sheetSnap}
            onSnap={setSheetSnap}
            hidden={panelOpen}
            countLabel={countLabel}
            glance={claim ? claimGlance(claim.brief).join(" · ") : ""}
            headerOpen={sheetHeaderOpen}
            onHeaderOpen={setSheetHeaderOpen}
            compactSummary={compactSummary}
            header={
              <>
                {controlsBlock(true)}
                {needsBlock(true)}
                {agentBlock()}
        {cockpitBlock()}
              </>
            }
            rows={resultRows}
            {...(features.bestMatch && { listHeader: sortToggle("shrink-0 px-3 pt-1.5", false) })}
          />
        )}
      </div>
    </div>
  );
}

function FilterPill({ icon, label, on, onClick, touch }: { icon: React.ReactNode; label: string; on: boolean; onClick: () => void; touch?: boolean }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onClick}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 text-[13px]",
        touch ? "min-h-[44px] px-3" : "h-8",
        on ? "border border-ink bg-ink text-bg" : "border border-line bg-surface text-ink",
      )}
    >
      {on ? (
        <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M20 6 9 17l-5-5" />
        </svg>
      ) : (
        icon
      )}
      <span>{label}</span>
    </button>
  );
}

function Blocker({ title, body }: { title: string; body: string }) {
  return (
    <div className="absolute inset-0 z-20 flex items-center justify-center bg-surface-muted p-6">
      <div className="max-w-md rounded-lg p-4 text-sm" style={{ border: "1px solid var(--bad-line)", background: "var(--bad-bg)", color: "var(--bad-ink)" }}>
        <div className="font-semibold">{title}</div>
        <div className="mt-1 text-xs">{body}</div>
      </div>
    </div>
  );
}
