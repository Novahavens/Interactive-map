"""The agentic harness: a loop that walks the state graph and remembers where it is.

Each tick:
  1. load every claim and home from the store (so a crash or restart resumes where it left off)
  2. for each claim and home, try the graph edges out of its current node, in order
  3. an edge whose guard passes either moves the thing (and records why) or, if it needs
     work, queues one work item for an agent (never twice; held if its live switch is off)
  4. save state, events and the work queue

Agents pick up work items, do them with their own tools behind the live gate, and report
back with `ingest(event)`. The next tick sees the new facts and moves on. Nothing here
sends, posts or calls anything.

Search switch (search_switch.py): while a person has not turned on "Search furnished homes"
for a claim, every piece of work for it is held and the claim reads `waiting_for_switch`.

Comms log and assignments (comms.py, migration 003): each thing that is said or done for a claim
becomes one row of the claim's comms log, and each claim has one row saying who works it. The
harness only says what happened: the rows wait in `state["comms"]` and `state["assignments"]`
until a store writes them. Every row's key is made from its event, so a replay writes nothing
twice. A row about a text, a call or a submit says "sent" only when that step's live switch is on
at that moment; otherwise it says the step was held.

Stores:
  LocalStore     JSON files in a folder (dry runs, tests)
  SupabaseStore  agent_state / agent_events / agent_work / agent_comms / agent_assignments tables
                 (migrations 002 and 003); writes only when the supabase_writes switch is live
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import time as _time
from datetime import datetime, time, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import quote

from . import approvals as A
from . import comms as CM
from . import config as CFG
from . import graph as G
from . import search_switch as SW

MAX_MOVES_PER_TICK = 8
COMMS_WAIT_MAX = 500   # comms rows kept waiting while a store can't take them; older ones are let go
TERMINAL_HOME = {n for n, v in G.HOME_NODES.items() if v.kind == "terminal"}
TERMINAL_CLAIM = {n for n, v in G.CLAIM_NODES.items() if v.kind == "terminal"}


def _iso(now: datetime) -> str:
    return now.astimezone(timezone.utc).isoformat()


# ================================================================ stores
class LocalStore:
    def __init__(self, folder: str | Path):
        self.dir = Path(folder)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.dir / "state.json"
        self.events_path = self.dir / "events.jsonl"
        self.comms_path = self.dir / "comms.jsonl"
        self.assignments_path = self.dir / "assignments.json"

    @contextlib.contextmanager
    def lock(self):
        """One writer at a time: a tick and agents reporting results must not overwrite each other."""
        with open(self.dir / ".lock", "w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    def load(self) -> dict:
        if self.state_path.exists():
            return json.loads(self.state_path.read_text())
        return {"graph_version": G.GRAPH_VERSION, "claims": {}, "work": {}, "ticks": 0}

    def save(self, state: dict) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1, default=str))
        tmp.replace(self.state_path)  # atomic: a crash never leaves half a state

    def append_events(self, events: list[dict]) -> None:
        with self.events_path.open("a") as f:
            for e in events:
                f.write(json.dumps(e, default=str) + "\n")

    def events(self) -> list[dict]:
        if not self.events_path.exists():
            return []
        return [json.loads(l) for l in self.events_path.read_text().splitlines() if l.strip()]

    def append_comms(self, rows: list[dict]) -> int:
        """Adds comms rows to the log. A row whose key is already there is skipped. Returns how many were new.
        Every row is checked first: a bad one raises and nothing is written."""
        rows = [CM.validate(r) for r in rows]
        seen = {r["key"] for r in self.comms()}
        new = []
        for r in rows:
            if r["key"] not in seen:
                seen.add(r["key"])
                new.append(r)
        if new:
            with self.comms_path.open("a") as f:
                for r in new:
                    f.write(json.dumps(r) + "\n")
        return len(new)

    def comms(self, claim_id: str | None = None) -> list[dict]:
        """The comms log, oldest first (one claim's when `claim_id` is given, as '<source>:<ref>' or a bare id)."""
        if not self.comms_path.exists():
            return []
        rows = [json.loads(l) for l in self.comms_path.read_text().splitlines() if l.strip()]
        if claim_id is not None:
            rows = [r for r in rows if r["claim_id"] == SW.key_of(claim_id)]
        return sorted(rows, key=lambda r: r["at"])   # stable: rows of one moment keep the order they were written in

    def save_assignments(self, rows: list[dict]) -> None:
        """One row per claim: a claim that already has a row gets the new one."""
        rows = [CM.validate_assignment(r) for r in rows]
        have = self.assignments()
        have.update({r["claim_id"]: r for r in rows})
        tmp = self.assignments_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(have, indent=1))
        tmp.replace(self.assignments_path)

    def assignments(self) -> dict:
        return json.loads(self.assignments_path.read_text()) if self.assignments_path.exists() else {}


class SupabaseStore:
    """Same interface, backed by Supabase REST. `http(method, path, body)` is injected so it
    can be tested without a network; writes refuse unless supabase_writes is live."""

    def __init__(self, http: Callable[[str, str, object], object], cfg: dict, env: dict | None = None):
        self.http, self.cfg, self.env = http, cfg, env

    def lock(self):
        # The LangGraph runtime (runtime.py) serialises each claim with a Postgres advisory lock.
        return contextlib.nullcontext()

    def _writable(self):
        if not CFG.is_live("supabase_writes", self.cfg, self.env):
            raise PermissionError("supabase_writes is off: the harness state is not saved to Supabase")

    def load(self) -> dict:
        rows = self.http("GET", "/rest/v1/agent_state?select=claim_id,state", None) or []
        work = self.http("GET", "/rest/v1/agent_work?select=id,item&status=in.(queued,held_switch_off,in_progress)", None) or []
        meta = self.http("GET", "/rest/v1/agent_state?claim_id=eq.__meta__&select=state", None) or []
        st = {"graph_version": G.GRAPH_VERSION, "claims": {}, "work": {}, "ticks": 0}
        for r in rows:
            if r["claim_id"] != "__meta__":
                st["claims"][r["claim_id"]] = r["state"]
        for w in work:
            st["work"][w["id"]] = w["item"]
        if meta:
            st["ticks"] = meta[0]["state"].get("ticks", 0)
            for k in ("comms", "assignments", "comms_note"):   # rows a write could not take last time: tried again on this pass
                if meta[0]["state"].get(k):
                    st[k] = meta[0]["state"][k]
        return st

    def save(self, state: dict) -> None:
        self._writable()
        rows = [{"claim_id": cid, "stage": c["stage"], "state": c, "graph_version": state["graph_version"]} for cid, c in state["claims"].items()]
        meta = {"ticks": state["ticks"], **{k: state[k] for k in ("comms", "assignments", "comms_note") if state.get(k)}}
        rows.append({"claim_id": "__meta__", "stage": "meta", "state": meta, "graph_version": state["graph_version"]})
        self.http("POST", "/rest/v1/agent_state?on_conflict=claim_id", rows)
        wk = [{"id": k, "status": v["status"], "kind": v["kind"], "claim_id": v["claim_id"], "item": v} for k, v in state["work"].items()]
        if wk:
            self.http("POST", "/rest/v1/agent_work?on_conflict=id", wk)

    def append_events(self, events: list[dict]) -> None:
        self._writable()
        if events:
            self.http("POST", "/rest/v1/agent_events", [{"claim_id": e.get("claim"), "home_key": e.get("home"), "kind": e["kind"], "event": e} for e in events])

    def append_comms(self, rows: list[dict]) -> int:
        """Adds comms rows to agent_comms. Keys already in the table are left out, so a replay adds nothing
        (the table also refuses a second row with the same key). Returns how many were new."""
        self._writable()
        rows = list({r["key"]: r for r in (CM.validate(r) for r in rows)}.values())
        have: set = set()
        for i in range(0, len(rows), 100):
            ids = ",".join('"' + r["key"] + '"' for r in rows[i:i + 100])
            have |= {x["key"] for x in (self.http("GET", f"/rest/v1/agent_comms?select=key&key=in.({quote(ids, safe='')})", None) or [])}
        new = [r for r in rows if r["key"] not in have]
        if new:
            self.http("POST", "/rest/v1/agent_comms", new)
        return len(new)

    def save_assignments(self, rows: list[dict]) -> None:
        self._writable()
        rows = [CM.validate_assignment(r) for r in rows]
        if rows:
            self.http("POST", "/rest/v1/agent_assignments?on_conflict=claim_id", rows)

    def search_switches(self, keys: list) -> list[dict]:
        """The map's claim_search_switch rows for these claims. A read: it needs no live switch, and the
        store never writes that table (a person turns the switch on in the map)."""
        return SW.rest_reader(self.http)(keys)


# ================================================================ state helpers
def _claim_view(c: dict) -> dict:
    """What guards see: the claim fields, its facts, and its homes with their status."""
    homes = [{**h["home"], **h["facts"], "home_key": k, "status": h["status"]} for k, h in c["homes"].items()]
    return {**c["claim"], "_facts": c["facts"], "_homes": homes}


def _home_facts(h: dict) -> dict:
    f = dict(h["facts"])
    lt = f.get("landlord_local_time")
    if isinstance(lt, str):
        f["landlord_local_time_obj"] = time.fromisoformat(lt)
    return f


def _record(c_or_h: dict, frm: str, to: str, label: str, reason: str, now: datetime) -> dict:
    entry = {"at": _iso(now), "from": frm, "to": to, "edge": label, "why": reason}
    c_or_h.setdefault("history", []).append(entry)
    return entry


WORK_WORDS = {"parse_reply": "reading the landlord's reply", "source_homes": "finding homes", "send_outreach": "the first message to the landlord",
              "send_follow_up": "the follow-up to the landlord", "place_call": "the verification call", "submit_claim": "the Nearsite submission"}
SWITCH_WORDS = {"send_outreach": "texts", "send_follow_up": "texts", "place_call": "calls", "submit_claim": "Nearsite saves"}


def _work_wait(kind: str, status: str, held_by: str | None = None) -> str:
    """What a person reads on the map while work waits (no internal names)."""
    what = WORK_WORDS.get(kind, kind.replace("_", " "))
    if status == "held_switch_off" and held_by == SW.HELD_BY:
        return f"{what}: waiting for {SW.WAIT_WORDS}"
    if status == "held_switch_off":
        return f"{what}: ready, held because {SWITCH_WORDS.get(kind, 'this step')} are switched off"
    if status == "blocked_by_checker":
        return f"{what}: stopped by the checker"
    return f"{what} ({status.replace('_', ' ')})"


WORK_AGENT = {"parse_reply": "outreach-agent", "source_homes": "sourcing-agent", "send_outreach": "outreach-agent", "send_follow_up": "outreach-agent",
              "place_call": "verification-agent", "submit_claim": "nearsite-agent"}


def _work_id(claim_id: str, home_key: str | None, kind: str, seq: int) -> str:
    return f"{claim_id}:{home_key or '-'}:{kind}:{seq}"


def _queue(state: dict, claim_id: str, home_key: str | None, edge: G.Edge, reason: str, seq: int, cfg: dict, env, now, events):
    wid = _work_id(claim_id, home_key, edge.work, seq)
    live = (edge.switch is None) or CFG.is_live(edge.switch, cfg, env)
    # No work of any kind while a person has not turned on "Search furnished homes" for this claim.
    searching = SW.is_on(state["claims"][claim_id], cfg)
    want = "queued" if live and searching else "held_switch_off"
    held_by = None if searching else SW.HELD_BY
    item = state["work"].get(wid)
    if item and (item["status"] in ("in_progress", "done") or (item["status"], item.get("held_by")) == (want, held_by)):
        return item  # running or finished work is never re-queued; same status needs no change
    # new work, or a switch changed since it was queued: (re)set its status
    item = {"id": wid, "kind": edge.work, "claim_id": claim_id, "home_key": home_key, "status": want,
            "switch": edge.switch, "why": reason, "created_at": item["created_at"] if item else _iso(now),
            "agent": WORK_AGENT.get(edge.work)}
    if held_by:
        item["held_by"] = held_by
    if edge.work == "submit_claim" and state["claims"][claim_id]["claim"].get("source", "nearsite") != "nearsite":
        item["agent"] = "email-submission-agent"
    state["work"][wid] = item
    events.append({"at": _iso(now), "kind": "work_" + (SW.WAITING if held_by else want), "claim": claim_id, "home": home_key, "work": wid, "why": reason})
    if want == "held_switch_off" and edge.work in HELD_WHAT:
        # A text, call or submit that is ready but may not go out: the comms log says it was held, and why.
        _log_built(state, events, now, lambda: held_row(state["claims"][claim_id], claim_id, home_key, edge.work, seq,
                                                        "search" if live else "live", now))
    return item


# ================================================================ comms log and assignments
PERSON_ACTIONS = ("drop", "resume", "site_message_sent")
HELD_WHAT = {"send_outreach": "First message to the landlord", "send_follow_up": "Follow-up to the landlord",
             "place_call": "Verification call", "submit_claim": "Nearsite submission"}
WORK_CHANNEL = {"send_outreach": "quo_text", "send_follow_up": "quo_text", "place_call": "sona_call", "submit_claim": "submit"}
ID_KEYS = ("event_id", "message_id", "call_id", "inbox_id")
ANSWERS = ("approved", "hold", "reject")
ANSWER_WORDS = {"approved": "approved", "hold": "put this on hold", "reject": "turned this down", "waiting": "took back their answer"}


def _log(state: dict, row: dict) -> None:
    """Puts one comms row in line for the store. A row whose key is already waiting is not added twice."""
    waiting = state.setdefault("comms", [])
    if all(r["key"] != row["key"] for r in waiting):
        waiting.append(row)


def _log_built(state: dict, events: list, now: datetime, build: Callable[[], dict]) -> None:
    """Builds a row during a walk and puts it in line. A row that can't be built is refused out loud (an event
    says why) and the walk goes on: one bad id must not stop every other claim and home."""
    try:
        _log(state, build())
    except CM.BadRow as e:
        events.append({"at": _iso(now), "kind": "comms_row_refused", "why": str(e)})


def _live(switch: str | None, cfg: dict | None, env) -> bool:
    """Is this step's live switch on right now? Anything that can't be read counts as off."""
    try:
        return bool(switch) and CFG.is_live(switch, cfg, env)
    except Exception:
        return False


def _cfg_or_load(cfg: dict | None) -> dict:
    """The config given, else the one on disk. A config that can't be read is an empty one: every switch off."""
    if cfg is not None:
        return cfg
    try:
        return CFG.load()
    except Exception:
        return {}


def _at(event: dict, now: datetime) -> str:
    """When the thing happened: the event's own time when it gives one that can be read, else when it was handled."""
    for k in ("at", "acted_at"):
        v = event.get(k)
        if not v:
            continue
        try:
            t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        except ValueError:
            continue
        return _iso(t if t.tzinfo else t.replace(tzinfo=timezone.utc))
    return _iso(now)


def _occurrence(event: dict):
    """What makes an event this one event, for its row's key: its own id when it carries one, else everything
    it says. The time it was handled is left out, so the same event handled twice gets the same key."""
    for k in ID_KEYS:
        if event.get(k) not in (None, ""):
            return {k: str(event[k])}
    return {k: v for k, v in event.items() if k not in ("claim", "now", SW.FACT)}


def _person(v) -> str:
    """A person's name, for a row's actor. "agent" and "landlord" are the log's own words for who did a thing,
    so nobody is logged under them: a person with no name, or with one of those, reads "a person"."""
    name = CM.one_line(v, CM.MAX_ACTOR) if isinstance(v, str) and v.strip() else ""
    return name if name and name.casefold() not in (CM.AGENT, CM.LANDLORD) else "a person"


def _homes_word(n: int) -> str:
    return "1 home" if n == 1 else f"{n} homes"


def _is_nearsite(c: dict) -> bool:
    return c["claim"].get("source", "nearsite") == "nearsite"


def held_row(c: dict, cid: str, hk: str | None, kind: str, seq: int, why: str, now_or_at) -> dict:
    """The row for a text, call or submit that was ready but did not go out. `why` is "live" (that step's live
    switch is off) or "search" (nobody has turned on Search furnished homes). One row per step and reason: the key
    is the step itself, so a step that is held again, or reported while held, adds nothing."""
    what = HELD_WHAT[kind] if kind != "submit_claim" or _is_nearsite(c) else "Email submission"
    if why == "search":
        words = f"waiting for {SW.WAIT_WORDS}"
    elif kind == "submit_claim" and not _is_nearsite(c):
        words = "submitting is switched off"
    else:
        words = f"{SWITCH_WORDS[kind]} are switched off"
    return CM.row(claim_id=SW.key_of(cid), home_key=hk, what="work_held", occurrence=[kind, seq, why],
                  at=now_or_at if isinstance(now_or_at, str) else _iso(now_or_at), channel=_channel(c, hk, kind),
                  direction="none", actor=CM.AGENT, summary=f"{what} held: {words}")


def _channel(c: dict, hk: str | None, kind: str) -> str:
    """The channel a step's row carries. A first message or follow-up to a landlord with no number can only go
    through the listing site, so it is a site message, not a text."""
    h = (c.get("homes") or {}).get(hk) if hk else None
    if kind in ("send_outreach", "send_follow_up") and h is not None and not _has_phone(h):
        return "site_message"
    return WORK_CHANNEL[kind]


def _outward(state: dict, c: dict, cid: str, hk: str | None, kind: str, seq: int, switch: str, event: dict, at: str,
             cfg, env, summary: str, body: str | None = None, actor: str = CM.AGENT) -> None:
    """The row for a text, a call or a submit that an agent reports. It says the thing went out only while that
    step's live switch is on. With the switch off nothing can have gone out, so the row says it was held."""
    if _live(switch, cfg, env):
        _log(state, CM.row(claim_id=SW.key_of(cid), home_key=hk, what=event["type"], occurrence=_occurrence(event), at=at,
                           channel=_channel(c, hk, kind), direction="out", actor=actor, summary=summary, body=body))
    else:
        _log(state, held_row(c, cid, hk, kind, seq, "live", at))


def _has_phone(h: dict) -> bool:
    """Is there a number for this landlord? The same four places the map's cockpit looks."""
    f, home = h.get("facts") or {}, h.get("home") or {}
    return any(v not in (None, "") for v in (f.get("landlord_phone"), f.get("found_phone"), home.get("landlord_phone"), home.get("listing_phone")))


def site_message_problem(h: dict) -> str | None:
    """None when a home is at the site-message step, else why it is not.

    The step: a person accepted the home, there is no number to text, the home has a listing page, and no first
    message has gone out yet. Such a home can only be reached through the listing site's own messages, which a
    person sends from their own account (the map's Send all)."""
    f, home = h.get("facts") or {}, h.get("home") or {}
    if h.get("status") != "accepted":
        return f"it is at '{h.get('status')}', not waiting for a first message"
    if f.get("site_message_sent") or f.get("messages_sent", 0) >= 1:
        return "a first message was already recorded"
    if _has_phone(h):
        return "there is a number for the landlord, so the first message is a text"
    if not (home.get("listing_url") or home.get("url")):
        return "it has no listing page to message through"
    return None


def _searcher(c: dict) -> str | None:
    """Who works the claim: what a `searcher` event last said, else what the claim record says."""
    facts, claim = c.get("facts") or {}, c.get("claim") or {}
    cands = [facts["searcher"]] if "searcher" in facts else [claim.get("searcher"), claim.get("assigned_to")]
    for v in cands:
        if isinstance(v, str) and v.strip():
            return CM.one_line(v, CM.MAX_ACTOR)
    return None


def _assign(state: dict, cid: str, c: dict, now: datetime) -> None:
    """Keeps the claim's agent_assignments row in step: one is put in line for the store the first time the
    claim is worked, and again whenever its searcher (or where it came from) changes."""
    ck = SW.key_of(cid)
    source = CM.one_line(c["claim"].get("source") or ck.split(":", 1)[0], CM.MAX_ACTOR)
    who, was = _searcher(c), c.get("assignment")
    if isinstance(was, dict) and was.get("source") == source and was.get("searcher") == who:
        return
    same_person = isinstance(was, dict) and who is not None and was.get("searcher") == who and was.get("assigned_at")
    row = CM.assignment(claim_id=ck, source=source, searcher=who, updated_at=_iso(now),
                        assigned_at=None if who is None else (was["assigned_at"] if same_person else _iso(now)))
    c["assignment"] = {"source": source, "searcher": who, "assigned_at": row["assigned_at"]}
    state.setdefault("assignments", {})[ck] = row


def _flush(store, state: dict) -> dict:
    """Hands the waiting comms rows and assignment rows to the store, before the state is saved.

    What the store can't take right now (the tables aren't there yet, writes are off, the database is away) stays
    in the state and is tried again on the next pass, and the answer says why. A row that is not a good row is
    never written: it is refused, and the answer says so."""
    out: dict = {"written": 0, "assignments": 0}
    rows, asg, refused = [], {}, []
    for r in state.get("comms") or []:
        try:
            rows.append(CM.validate(r))
        except CM.BadRow as e:   # a row that went bad while it waited: refused out loud, so it can't block the rest
            refused.append(str(e))
    for k, r in (state.get("assignments") or {}).items():
        try:
            asg[k] = CM.validate_assignment(r)
        except CM.BadRow as e:
            refused.append(str(e))
    state["comms"], state["assignments"] = rows, asg
    if refused:
        out["refused"] = refused
    try:
        if rows:
            out["written"] = store.append_comms(rows)
            state["comms"] = []
        if asg:
            store.save_assignments(list(asg.values()))
            out["assignments"] = len(asg)
            state["assignments"] = {}
    except Exception as e:
        out["why"] = f"the comms log could not be written ({type(e).__name__})"
    left = state.get("comms") or []
    if len(left) > COMMS_WAIT_MAX:
        out["let_go"] = len(left) - COMMS_WAIT_MAX
        state["comms"] = left[-COMMS_WAIT_MAX:]
    out["waiting"] = len(state.get("comms") or []) + len(state.get("assignments") or {})
    for k in ("comms", "assignments"):
        if not state.get(k):
            state.pop(k, None)
    return out


# ================================================================ tick
def tick(store, cfg: dict | None = None, now: datetime | None = None, env: dict | None = None,
         switch_reader: SW.Reader | None = None) -> dict:
    """One pass. `switch_reader` reads the map's search switches (search_switch.pg_reader / rest_reader); a
    store that can read them itself (SupabaseStore.search_switches) is used when none is given. With neither,
    a claim's switch changes only through a `search_switch` event (dry runs and tests)."""
    with store.lock():
        return _tick(store, cfg, now, env, switch_reader)


def _tick(store, cfg, now, env, switch_reader=None) -> dict:
    cfg = cfg or CFG.load()
    now = now or datetime.now(timezone.utc)
    env = os.environ if env is None else env
    state = store.load()
    state["ticks"] = state.get("ticks", 0) + 1
    reader = switch_reader or getattr(store, "search_switches", None)
    events = []
    if reader and SW.required(cfg):
        # Read before every pass, so a switch a person just turned off holds this pass's work.
        events = SW.refresh({k: c for k, c in state["claims"].items() if c["stage"] not in TERMINAL_CLAIM}, reader, now)
    events += advance(state, cfg, now, env)
    state["graph_version"] = G.GRAPH_VERSION
    state["last_tick_at"] = _iso(now)
    wrote = _write_comms(store, state, events, now)
    store.save(state)
    store.append_events(events)
    return {"tick": state["ticks"], "events": events, "summary": summary(state), "comms": wrote}


def _write_comms(store, state: dict, events: list, now: datetime) -> dict:
    """Writes the waiting comms and assignment rows, and says so in the event log when that stops or starts
    working (once per change, not on every pass)."""
    wrote = _flush(store, state)
    events += [{"at": _iso(now), "kind": "comms_row_refused", "why": w} for w in wrote.get("refused", [])]
    why = wrote.get("why")
    if why != state.get("comms_note"):
        events.append({"at": _iso(now), "kind": "comms_not_written" if why else "comms_written_again",
                       **({"why": why, "waiting": wrote["waiting"]} if why else {})})
    if why:
        state["comms_note"] = why
    else:
        state.pop("comms_note", None)
    return wrote


def _walk(kind: str, node_of: Callable[[], str], set_node: Callable[[str], None], rec_target: dict, view_fn, home: dict,
          facts_fn, cid: str, hk: str | None, state: dict, cfg: dict, now: datetime, env, events: list, terminal: set,
          seq_fn: Callable[[G.Edge, dict], int]) -> None:
    """Moves one claim or home along the graph as far as the guards allow this tick."""
    moves = 0
    while node_of() not in terminal and moves < MAX_MOVES_PER_TICK:
        view, facts = view_fn(), facts_fn()
        fired, waiting = None, None
        for e in G.edges_from(kind, node_of()):
            if e.work:
                done, _ = e.done(view, home, facts, cfg, now)
                if done and e.src != e.dst:
                    fired = (e, f"{e.work} done")
                    break
                ok, why = e.guard(view, home, facts, cfg, now)
                if ok and not done:
                    item = _queue(state, cid, hk, e, why, seq_fn(e, facts), cfg, env, now, events)
                    waiting = waiting or _work_wait(e.work, item["status"], item.get("held_by"))
                    if e.src == e.dst:
                        continue
                    break
                if not ok and why and waiting is None:
                    waiting = why
                continue
            ok, why = e.guard(view, home, facts, cfg, now)
            if ok:
                fired = (e, why)
                break
            if why and waiting is None:
                waiting = why
        if fired:
            e, why = fired
            frm = node_of()
            set_node(e.dst)
            if kind == "home" and e.dst == "verified":
                rec_target["facts"]["checked_once"] = False
            ent = _record(rec_target, frm, e.dst, e.label, why, now)
            events.append({"kind": f"{kind}_moved", "claim": cid, "home": hk, **ent})
            if kind == "home" and e.dst == "needs_person":
                # Keyed by which move of this home it is, so walking the same state again adds nothing.
                _log_built(state, events, now, lambda: CM.row(
                    claim_id=SW.key_of(cid), home_key=hk, what="needs_person", occurrence=len(rec_target["history"]), at=_iso(now),
                    channel="system", direction="none", actor=CM.AGENT, summary=CM.one_line(f"Needs a person: {why}")))
            rec_target["waiting_on"] = None
            moves += 1
            continue
        if kind == "home" and node_of() == "verified":
            rec_target["facts"]["checked_once"] = True  # a check still failing next tick goes to a person
        if kind == "home" and node_of() == "needs_person":
            # Say why it needs a person (the reason it got here), not what the exits are waiting for.
            hist = rec_target.get("history") or []
            waiting = f"a person: {hist[-1]['why']}" if hist and hist[-1].get("to") == "needs_person" else "a person to look at it"
        rec_target["waiting_on"] = waiting
        break


def advance(state: dict, cfg: dict, now: datetime, env) -> list[dict]:
    """Walks every claim and home in `state` ({"claims": {...}, "work": {...}}) as far as the graph
    allows right now. No I/O: it only changes `state`. The file-store loop and the LangGraph runtime
    both call it, so both follow exactly the same graph."""
    events: list[dict] = []
    for cid, c in state["claims"].items():
        for hk, h in c["homes"].items():   # homes first, so the claim sees this tick's home moves
            _walk("home", lambda h=h: h["status"], lambda v, h=h: h.__setitem__("status", v), h,
                  lambda c=c: _claim_view(c), {**h["home"], "home_key": hk}, lambda h=h: _home_facts(h),
                  cid, hk, state, cfg, now, env, events, TERMINAL_HOME,
                  lambda e, f: f.get("messages_sent", 0) if e.work.startswith("send")
                  else len(f.get("parse_log", [])) + len(f.get("unparsed_messages", [])) if e.work == "parse_reply"
                  else f.get("call_attempts", 0))
        _walk("claim", lambda c=c: c["stage"], lambda v, c=c: c.__setitem__("stage", v), c,
              lambda c=c: _claim_view(c), {}, lambda c=c: c["facts"],
              cid, None, state, cfg, now, env, events, TERMINAL_CLAIM,
              lambda e, f: f.get("sourcing_rounds", 0) if e.work == "source_homes" else f.get("submit_attempts", 0))
        # The search switch: an unfinished claim nobody has turned on (or someone turned off) says so.
        if c["stage"] not in TERMINAL_CLAIM and not SW.is_on(c, cfg):
            c["hold"], c["waiting_on"] = SW.WAITING, SW.WAIT_WORDS
        else:
            c.pop("hold", None)
        try:
            _assign(state, cid, c, now)   # who works the claim: written the first time it is walked, and on a change
        except CM.BadRow as e:
            events.append({"at": _iso(now), "kind": "comms_row_refused", "claim": cid, "why": str(e)})

    # work queued before the search switch went off is held too, whether or not its edge was tried again
    for w in state["work"].values():
        c = state["claims"].get(w["claim_id"])
        if w["status"] == "queued" and c and not SW.is_on(c, cfg):
            w["status"], w["held_by"] = "held_switch_off", SW.HELD_BY
            events.append({"at": _iso(now), "kind": "work_" + SW.WAITING, "claim": w["claim_id"], "home": w["home_key"], "work": w["id"]})
            if w["kind"] in HELD_WHAT:
                _log_built(state, events, now, lambda w=w, c=c: held_row(c, w["claim_id"], w["home_key"], w["kind"],
                                                                         int(w["id"].rsplit(":", 1)[1]), "search", now))

    # mark work done once the thing it was for has moved on
    for w in state["work"].values():
        if w["status"] not in ("queued", "held_switch_off", "in_progress"):
            continue
        c = state["claims"].get(w["claim_id"])
        if not c:
            continue
        seq = int(w["id"].rsplit(":", 1)[1])
        if w["home_key"]:
            h = c["homes"].get(w["home_key"], {})
            f = h.get("facts", {})
            finished = (w["kind"] == "parse_reply" and not f.get("unparsed_messages")) or \
                       (w["kind"] == "send_outreach" and f.get("messages_sent", 0) >= 1) or \
                       (w["kind"] == "send_follow_up" and f.get("messages_sent", 0) >= 2) or \
                       (w["kind"] == "place_call" and (f.get("call_done") or f.get("call_attempts", 0) > seq)) or \
                       h.get("status") in TERMINAL_HOME
        else:
            finished = (w["kind"] == "source_homes" and c["facts"].get("sourcing_rounds", 0) > seq) or \
                       (w["kind"] == "submit_claim" and bool(c["facts"].get("submitted_homes"))) or c["stage"] in TERMINAL_CLAIM
        if finished:
            w["status"] = "done"
            w["done_at"] = _iso(now)
    return events


# ================================================================ ingest
FACT_KEYS = {
    "landlord_reply": ("available", "landlord_name", "address", "landlord_phone", "call_consent", "opted_out", "landlord_email"),
    "call_result": None,  # every answer field is kept
}


HOME_EVENTS = {"human_pick", "outreach_sent", "landlord_reply", "landlord_message", "call_attempt", "call_result", "person_action",
               "phone_lookup"}
INBOX_TYPES = ("human_pick", "submit_pressed", "person_action")


def ingest(store, event: dict, now: datetime | None = None, cfg: dict | None = None, env: dict | None = None) -> dict:
    """Record a fact from a person, an agent or a webhook, then save. The next tick acts on it.
    The comms row the fact brings is written with it (`cfg` and `env` decide whether a row may say "sent")."""
    with store.lock():
        return _ingest(store, event, now, cfg, env)


def _ingest(store, event: dict, now: datetime | None = None, cfg: dict | None = None, env: dict | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    state = store.load()
    rec = apply_event(state, event, now, cfg, env)
    extra: list = []
    _write_comms(store, state, extra, now)
    store.save(state)
    store.append_events([rec, *extra])
    return rec


def inbox_event(row: dict) -> tuple[str, dict]:
    """One agent_inbox row -> (claim id as '<source>:<ref>', event). Refuses anything the map may not send.

    The same reading as router.from_inbox, plus the person action `site_message_sent` (a person sent a
    listing-site message from their own account). The row's id goes along as the event's own id, so the same
    row handled twice writes one comms row."""
    t = row["type"]
    if t not in INBOX_TYPES:
        raise ValueError(f"the map can't send {t}")
    p = row.get("payload") or {}
    if isinstance(p, str):
        p = json.loads(p)
    if not isinstance(p, dict):
        raise ValueError("the payload must be an object")
    ev: dict = {"type": t, "by": row.get("created_by")}
    if row.get("id") is not None:
        ev["inbox_id"] = row["id"]
    if row.get("created_at"):
        try:
            when = datetime.fromisoformat(str(row["created_at"]).replace("Z", "+00:00"))
            ev["acted_at"] = _iso(when if when.tzinfo else when.replace(tzinfo=timezone.utc))
        except ValueError:
            pass   # not a time: the action is still taken, at the time the row is handled
    if t == "human_pick":
        if p.get("decision") not in ("accept", "decline"):
            raise ValueError("decision must be accept or decline")
        ev.update(home=row["home_key"], decision=p["decision"])
    elif t == "person_action":
        if p.get("action") not in PERSON_ACTIONS:
            raise ValueError("action must be drop, resume or site_message_sent")
        ev.update(home=row["home_key"], action=p["action"])
        if p["action"] == "resume":
            ev["resume_to"] = p.get("resume_to")
    return SW.key_of(row["claim_id"]), ev


def consume_inbox(store, rows, mark: Callable[[int, str | None], None], now: datetime | None = None,
                  cfg: dict | None = None, env: dict | None = None) -> dict:
    """Applies each unprocessed inbox row once, oldest first, to a file store. `mark(id, error)` records it as
    done: a row that is refused (an unknown action, a home that is not at the step the action needs) gets the
    reason as its error and changes nothing. The same contract as router.consume_inbox has for the runtime."""
    done, failed = 0, 0
    for row in sorted(rows, key=lambda r: r["id"]):
        try:
            key, ev = inbox_event(row)
            ingest(store, {**ev, "claim": key}, now, cfg, env)
            mark(row["id"], None)
            done += 1
        except Exception as e:  # a bad row is recorded and skipped, never retried forever
            mark(row["id"], f"{type(e).__name__}: {e}")
            failed += 1
    return {"applied": done, "refused": failed}


def _known(state: dict, cid: str) -> str:
    """The id a claim is kept under. The file store keeps a Nearsite request under its bare number; the map,
    the inbox and the runtime say '<source>:<ref>'. Either finds the claim."""
    if cid in state["claims"]:
        return cid
    want = SW.key_of(cid)
    return next((k for k in state["claims"] if SW.key_of(k) == want), cid)


def apply_event(state: dict, event: dict, now: datetime, cfg: dict | None = None, env: dict | None = None) -> dict:
    """Applies one fact to `state` ({"claims": {...}}). No I/O. Returns the event record.

    The comms row the fact brings (if any) is put in line in `state["comms"]`, and a changed searcher in
    `state["assignments"]`; a store writes them. An event that is refused raises before anything is changed."""
    k, cid = event["type"], str(event.get("claim"))
    if k == "claim_new":
        cl = event["claim_record"]
        cid = str(cl.get("nearsite_claim_id") or cl.get("claim_ref"))
        if cid not in state["claims"]:
            state["claims"][cid] = {"claim": cl, "stage": "new", "facts": {}, "homes": {}, "history": [], "created_at": _iso(now)}
    cid = _known(state, cid)
    c = state["claims"].get(cid)
    if c is None:
        raise KeyError(f"unknown claim {cid}")
    hk = str(event.get("home")) if event.get("home") is not None else None
    h = c["homes"].get(hk) if hk else None
    if hk and h is None:
        raise KeyError(f"unknown home {hk} on claim {cid}")
    if k in HOME_EVENTS and h is None:
        raise KeyError(f"{k} needs a home")
    ck, at = SW.key_of(cid), _at(event, now)

    if k == "homes_scored":
        new = []
        for s in event["homes"]:
            key = str(s.get("home_key") or s.get("home_id"))
            if key not in c["homes"]:
                c["homes"][key] = {"home": s, "status": "suggested", "facts": {}, "history": []}
                new.append(key)
        c["facts"]["search_exhausted"] = bool(event.get("search_exhausted"))
        c["facts"]["sourcing_rounds"] = c["facts"].get("sourcing_rounds", 0) + 1
        if new:   # only homes the claim did not have yet: the same list reported twice adds no row
            who = _searcher(c)
            _log(state, CM.row(claim_id=ck, what="homes_assigned", occurrence=sorted(new), at=at, channel="system", direction="none",
                               actor=CM.AGENT, summary=f"{_homes_word(len(new))} assigned to {who}" if who
                               else f"{_homes_word(len(new))} assigned to this claim; no searcher is named yet"))
    elif k == "searcher":
        who = CM.one_line(event["searcher"], CM.MAX_ACTOR) if isinstance(event.get("searcher"), str) and event["searcher"].strip() else None
        was = _searcher(c)
        c["facts"]["searcher"] = who
        if who != was:
            n = len(c["homes"])
            _log(state, CM.row(claim_id=ck, what="searcher", occurrence=[_occurrence(event), was], at=at, channel="system", direction="none",
                               actor=_person(event.get("by")) if event.get("by") else CM.AGENT,
                               summary=(f"{_homes_word(n)} assigned to {who}" if n else f"Claim assigned to {who}") if who
                               else "No searcher is named for this claim now"))
        _assign(state, cid, c, now)
    elif k == "human_pick":
        h["facts"]["pick"] = event["decision"]
        h["facts"]["picked_by"] = event.get("by")
    elif k == "outreach_sent":
        before = h["facts"].get("messages_sent", 0)
        h["facts"]["messages_sent"] = before + 1
        h["facts"]["last_message_at"] = event.get("at") or _iso(now)
        h["facts"]["channel"] = event.get("channel")
        _outward(state, c, cid, hk, "send_outreach" if before == 0 else "send_follow_up", before, "quo_texts", event, at, cfg, env,
                 summary="First message sent to the landlord" if before == 0 else "Follow-up sent to the landlord",
                 body=CM.clip(event.get("text")))
    elif k == "landlord_message":
        # raw text from Quo; the outreach agent reads it and reports a landlord_reply
        h["facts"].setdefault("unparsed_messages", []).append({"at": event.get("at") or _iso(now), "text": str(event.get("text", ""))[:4000]})
        h["facts"]["last_reply_at"] = event.get("at") or _iso(now)
        if event.get("stop") or str(event.get("text", "")).strip().lower() in ("stop", "stop all", "unsubscribe", "cancel", "end", "quit"):
            h["facts"]["opted_out"] = True   # STOP is honoured at once, without waiting for an agent
    elif k == "landlord_reply":
        said = [str(m.get("text")) for m in (h["facts"].get("unparsed_messages") or []) if isinstance(m, dict) and m.get("text")]
        # A landlord we had no number for can only have answered through the listing site.
        by_site = h["facts"].get("channel") == "site_message" or not _has_phone(h)
        for key in FACT_KEYS["landlord_reply"]:
            if key in event:
                h["facts"][key] = event[key]
        h["facts"]["last_reply_at"] = event.get("at") or _iso(now)
        # Keep a count of parsed batches so the next reply gets a new parse_reply work id (found in review of PR #29).
        h["facts"].setdefault("parse_log", []).append({"at": event.get("at") or _iso(now), "messages": len(h["facts"].get("unparsed_messages") or [])})
        h["facts"]["unparsed_messages"] = []
        # What the reply said, in plain words. Never the number itself: the line is shown in the map.
        yes_no = lambda key, yes, no, unclear: [yes if event[key] is True else no if event[key] is False else unclear] if key in event else []  # noqa: E731
        bits = (["asked for no more messages"] if event.get("opted_out") else []) + \
               yes_no("available", "the home is available", "the home is not available", "dates not clear") + \
               (["gave a number"] if event.get("landlord_phone") else []) + \
               yes_no("call_consent", "OK to call", "no call", "no answer about a call yet")
        _log(state, CM.row(claim_id=ck, home_key=hk, what=k, occurrence=_occurrence(event), at=at,
                           channel="site_message" if by_site else "quo_text", direction="in", actor=CM.LANDLORD, summary="Landlord reply read" + (": " + ", ".join(bits) if bits else ""),
                           body=CM.clip(event.get("text") or "\n".join(said))))
    elif k == "call_attempt":
        before = h["facts"].get("call_attempts", 0)
        h["facts"]["call_attempts"] = before + 1
        _outward(state, c, cid, hk, "place_call", before, "quo_calls", event, at, cfg, env, summary="Call placed to the landlord")
    elif k == "call_result":
        h["facts"]["call_attempts"] = h["facts"].get("call_attempts", 0) + 1
        h["facts"]["call_done"] = True
        h["facts"].update(dict(event.get("answers", {})))
        h["facts"]["verified"] = bool(event.get("verified"))
        _log(state, CM.row(claim_id=ck, home_key=hk, what=k, occurrence=_occurrence(event), at=at, channel="sona_call", direction="in",
                           actor=CM.LANDLORD, body=CM.clip(event.get("summary")),
                           summary="Call result: the landlord confirmed the details" if event.get("verified")
                           else "Call result: the details were not confirmed"))
    elif k == "phone_lookup":
        # The owner's number was looked up for a listing that shows none. {"phone": "+1..."} when one was found.
        found = event["phone"].strip() if isinstance(event.get("phone"), str) and event["phone"].strip() else None
        h["facts"]["lookup_done"] = True
        if found:
            h["facts"]["found_phone"] = found
        _log(state, CM.row(claim_id=ck, home_key=hk, what=k, occurrence=_occurrence(event), at=at, channel="lookup", direction="none",
                           actor=_person(event.get("by")) if event.get("by") else CM.AGENT,
                           summary="Phone lookup done: a number was found" if found else "Phone lookup done: no number found"))
    elif k == "person_action":
        act = event.get("action")
        if act not in PERSON_ACTIONS:
            raise ValueError("action must be drop, resume or site_message_sent")
        if act == "site_message_sent":
            # A person sent the first message through the listing site, from their own account (the map's Send all).
            why = site_message_problem(h)
            if why:
                raise ValueError(f"home {hk} is not at the site-message step: {why}. Nothing was changed.")
            h["facts"].update(site_message_sent=True, site_message_sent_by=event.get("by"), channel="site_message", last_message_at=at,
                              messages_sent=h["facts"].get("messages_sent", 0) + 1)   # the graph's own first-message rule moves it on
            _log(state, CM.row(claim_id=ck, home_key=hk, what="site_message_sent", occurrence=_occurrence(event), at=at,
                               channel="site_message", direction="out", actor=_person(event.get("by")),
                               summary="Site message sent with Send all", body=CM.clip(event.get("text"))))
        else:
            h["facts"]["person_action"] = act
            h["facts"]["resume_to"] = event.get("resume_to")
    elif k == "submit_pressed":
        c["facts"]["submit_pressed"] = True
        c["facts"]["submit_pressed_by"] = event.get("by")
    elif k == "approvals":
        old = c["facts"].get("approvals") or {}
        c["facts"]["approvals"] = event["approvals"]
        c["facts"]["batch_id"] = event.get("batch_id")
        # One row when a required approver's answer changed. Who that is comes from the config, never from here.
        cfg_ = _cfg_or_load(cfg)
        new, need = (event["approvals"] if isinstance(event["approvals"], dict) else {}), A.required(cfg_)
        ans = lambda d, p: d.get(p) if d.get(p) in ANSWERS else "waiting"  # noqa: E731
        changed = [(p, ans(old, p), ans(new, p)) for p in need if ans(old, p) != ans(new, p)]
        if changed:
            waiting = [p for p in need if ans(new, p) == "waiting" and p not in [x[0] for x in changed]]
            _log(state, CM.row(claim_id=ck, what=k, occurrence=[_occurrence(event), changed], at=at, channel="approval", direction="none",
                               actor=CM.one_line(A.names(cfg_, [p for p, _, _ in changed]), CM.MAX_ACTOR),
                               summary=CM.one_line("; ".join(f"{A.name(p, cfg_)} {ANSWER_WORDS[v]}" for p, _, v in changed)
                                                   + (f"; waiting for {A.names(cfg_, waiting)}" if waiting else ""))))
    elif k == "submitted":
        c["facts"]["submitted_homes"] = [str(x) for x in event["homes"]]
        n, ours = _homes_word(len(c["facts"]["submitted_homes"])), _is_nearsite(c)
        _outward(state, c, cid, None, "submit_claim", c["facts"].get("submit_attempts", 0), "nearsite_writes" if ours else "email_send",
                 event, at, cfg, env, summary=f"Claim submitted on Nearsite with {n}" if ours else f"Claim submitted by email with {n}")
    elif k == "outcome":
        c["facts"]["outcome"] = event["result"]
    elif k == SW.FACT:
        # A person turned "Search furnished homes" on or off in the map: {"on": bool, "by", "at"}.
        SW.remember(c, event)
    elif k in ("claim_new", "tick"):
        pass
    else:
        raise ValueError(f"unknown event type {k}")
    return {"at": _iso(now), "kind": "ingest_" + k, "claim": cid, "home": hk,
            "data": {kk: vv for kk, vv in event.items() if kk not in ("type", "claim", "home", "claim_record", "now")}}


# ================================================================ reading it back
def summary(state: dict) -> dict:
    out = {"claims": {}, "work": {}}
    for cid, c in state["claims"].items():
        counts: dict[str, int] = {}
        for h in c["homes"].values():
            counts[h["status"]] = counts.get(h["status"], 0) + 1
        out["claims"][cid] = {"stage": c["stage"], "waiting_on": c.get("waiting_on"), "homes": counts,
                              **({"hold": c["hold"]} if c.get("hold") else {})}
    for w in state["work"].values():
        out["work"][w["status"]] = out["work"].get(w["status"], 0) + 1
    return out


def explain(store, claim_id: str) -> dict:
    """Where a claim and each home stand on the graph, how they got there, and what they wait on."""
    state = store.load()
    c = state["claims"][str(claim_id)]
    homes = {}
    for hk, h in c["homes"].items():
        homes[hk] = {"status": h["status"], "label": G.HOME_NODES[h["status"]].label, "waiting_on": h.get("waiting_on"),
                     "path": [f"{e['from']} -> {e['to']} ({e['why']})" for e in h.get("history", [])]}
    work = [w for w in state["work"].values() if w["claim_id"] == str(claim_id) and w["status"] != "done"]
    return {"claim": claim_id, "stage": c["stage"], "label": G.CLAIM_NODES[c["stage"]].label, "waiting_on": c.get("waiting_on"),
            "hold": c.get("hold"),
            "path": [f"{e['from']} -> {e['to']} ({e['why']})" for e in c.get("history", [])],
            "homes": homes, "open_work": work, "graph_version": state.get("graph_version")}


def run_loop(store, ticks: int, interval_s: float = 0, cfg: dict | None = None, env: dict | None = None,
             on_tick: Callable[[dict], None] | None = None, now_fn: Callable[[], datetime] | None = None,
             switch_reader: SW.Reader | None = None) -> list[dict]:
    """Ticks until nothing changes for two ticks in a row or `ticks` runs out."""
    results, quiet = [], 0
    for _ in range(ticks):
        r = tick(store, cfg, now_fn() if now_fn else None, env, switch_reader)
        results.append(r)
        if on_tick:
            on_tick(r)
        quiet = quiet + 1 if not r["events"] else 0
        if quiet >= 2:
            break
        if interval_s:
            _time.sleep(interval_s)
    return results
