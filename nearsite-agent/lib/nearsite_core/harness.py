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

Applied once (`_once`): an event that carries its own id (a message id, a call id, an inbox row's id) is
applied one time. Handed over again it changes nothing: no row, no count, no move, with the live switches on
or off. A text, a call or a reply reported with no id is told apart by what it says and when it happened.
Two known limits: a claim remembers its last 400 applied events (APPLIED_KEEP), so a repeat that comes after 400
newer ones is applied again; and two reports with no id that say the same thing at the same time are taken as
one. An agent that reports with the message's or call's own id avoids both.

A message that can only go through a listing site (the landlord has no number) is a person's to send, from the
map's Send all. It is never queued for an agent or handed to one, whatever the live switches say: it is held,
and its row says a person sends site messages.

One id for a claim (`claim_key`): '<source>:<ref>', and a bare id is a Nearsite request. Every store keeps a
claim under it, and the inbox, the comms log, the assignment rows and the map's search switch use the same
form, so a row the map writes finds its claim in any store. State kept under a bare id before that rule is read
as it is and written back in the new form.

What the map reads (`projection`, `state_rows`): one short row per claim in agent_state, built here for every
store and for the LangGraph runtime. It carries what the map's panel and cockpit show and nothing more: the
landlord's number is never in it, only the last four digits.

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
import re
import time as _time
from datetime import datetime, time, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import quote

from . import approvals as A
from . import comms as CM
from . import config as CFG
from . import graph as G
from . import messages as MSG
from . import pricing as P
from . import search_switch as SW

MAX_MOVES_PER_TICK = 8
COMMS_WAIT_MAX = 500   # comms rows kept waiting while a store can't take them; older ones are let go
TERMINAL_HOME = {n for n, v in G.HOME_NODES.items() if v.kind == "terminal"}
TERMINAL_CLAIM = {n for n, v in G.CLAIM_NODES.items() if v.kind == "terminal"}


def _iso(now: datetime) -> str:
    return now.astimezone(timezone.utc).isoformat()


# ================================================================ one id for a claim
def claim_key(claim_record_or_id) -> str:
    """One id for a claim everywhere: '<source>:<ref>'. A bare id is a Nearsite request."""
    if isinstance(claim_record_or_id, dict):
        r = claim_record_or_id
        if r.get("claim_source") and r.get("claim_ref"):
            return f"{r['claim_source']}:{r['claim_ref']}"
        return f"nearsite:{r.get('nearsite_claim_id') or r.get('claim_ref')}"
    return SW.key_of(claim_record_or_id)


def _own_key(kept_under, c) -> str:
    """The one id of a claim that is kept under `kept_under`: that key when it already has the form, else the
    id its own record gives when that is the same claim, else the bare id read as a Nearsite request."""
    if ":" in str(kept_under):
        return str(kept_under)
    rec = c.get("claim") if isinstance(c, dict) else None
    by_record = claim_key(rec) if isinstance(rec, dict) else None
    return by_record if by_record and by_record.split(":", 1)[1] == str(kept_under) else claim_key(kept_under)


def _one_id(state: dict) -> dict:
    """Puts every claim in `state`, and its work, under the claim's one id. Returns the work ids it changed
    ({old id: new id}).

    State saved before that rule kept a Nearsite request under its bare number. It is read as it is and
    written back in the new form: nothing is lost, and nothing is kept twice."""
    claims, work = state.get("claims") or {}, state.get("work") or {}
    new_id: dict = {}
    for old, c in claims.items():
        new = _own_key(old, c)
        if new != old and new not in claims and new not in new_id.values():   # never on top of a claim that is already there
            new_id[old] = new
    if new_id:
        state["claims"] = claims = {new_id.get(k, k): c for k, c in claims.items()}
    moved, plan = {}, []
    for wid, w in work.items():
        cid = w.get("claim_id") if isinstance(w, dict) else None
        to = new_id.get(cid) or (claim_key(cid) if cid is not None and cid not in claims and claim_key(cid) in claims else None)
        if to and str(wid).startswith(f"{cid}:"):
            moved[wid] = to + str(wid)[len(str(cid)):]
            plan.append((moved[wid], {**w, "id": moved[wid], "claim_id": to}, True))
        else:
            plan.append((wid, w, False))
    if moved:
        stay = {wid for wid, _, was_moved in plan if not was_moved}
        state["work"] = {wid: w for wid, w, was_moved in plan if not (was_moved and wid in stay)}   # the new form wins if both are there
    return moved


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
            state = json.loads(self.state_path.read_text())
            _one_id(state)   # a folder from before the one-id rule: read as it is, written back in the new form
            return state
        return {"graph_version": G.GRAPH_VERSION, "claims": {}, "work": {}, "ticks": 0}

    def save(self, state: dict) -> None:
        _one_id(state)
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


META = "__meta__"       # the store's own counters, and the rows a write could not take yet
KEPT = "__state__:"     # put in front of a claim's one id: this store's own copy of the whole claim


class SupabaseStore:
    """Same interface, backed by Supabase REST. `http(method, path, body)` is injected so it
    can be tested without a network; writes refuse unless supabase_writes is live.

    agent_state holds two rows for a claim. '<source>:<ref>' is the short row the map reads (`projection`):
    it has no landlord number and nothing the map does not show. '__state__:<source>:<ref>' is this store's own
    copy of the whole claim. The map's functions reach a row only through the claim lookup, which gives
    '<source>:<ref>', so they can never be handed the copy."""

    def __init__(self, http: Callable[[str, str, object], object], cfg: dict, env: dict | None = None):
        self.http, self.cfg, self.env = http, cfg, env
        self._old: dict = {}   # rows read in the form used before the one-id rule; the next save closes them

    def lock(self):
        # The LangGraph runtime (runtime.py) serialises each claim with a Postgres advisory lock.
        return contextlib.nullcontext()

    def _writable(self):
        if not CFG.is_live("supabase_writes", self.cfg, self.env):
            raise PermissionError("supabase_writes is off: the harness state is not saved to Supabase")

    def load(self) -> dict:
        rows = self.http("GET", "/rest/v1/agent_state?select=claim_id,state", None) or []
        work = self.http("GET", "/rest/v1/agent_work?select=id,item&status=in.(queued,held_switch_off,in_progress)", None) or []
        meta = self.http("GET", f"/rest/v1/agent_state?claim_id=eq.{META}&select=state", None) or []
        st = {"graph_version": G.GRAPH_VERSION, "claims": {}, "work": {}, "ticks": 0}
        whole: dict = {}
        for r in rows:
            cid, s = str(r["claim_id"]), r["state"]
            if cid.startswith(KEPT):
                st["claims"][cid[len(KEPT):]] = s
            elif cid != META and isinstance(s, dict) and isinstance(s.get("claim"), dict):
                whole[cid] = s   # a whole claim under its own id, as this store kept it before the one-id rule
            # anything else is a short row for the map (this store's or the runtime's): never read back as a claim
        taken, closed = set(st["claims"]), {}
        for cid in sorted(whole, key=lambda k: ":" not in k):   # one already under its one id comes first
            key = _own_key(cid, whole[cid])
            if key not in taken:
                taken.add(key)
                st["claims"][cid] = whole[cid]    # taken over once; _one_id moves it to its one id
            if cid != key:
                closed[cid] = key
        for w in work:
            st["work"][w["id"]] = w["item"]
        if meta:
            st["ticks"] = meta[0]["state"].get("ticks", 0)
            for k in ("comms", "assignments", "comms_note"):   # rows a write could not take last time: tried again on this pass
                if meta[0]["state"].get(k):
                    st[k] = meta[0]["state"][k]
        self._old = {"state": closed, "work": _one_id(st)}
        return st

    def save(self, state: dict) -> None:
        self._writable()
        _one_id(state)
        gv = state["graph_version"]
        rows = state_rows(state, self.cfg)   # what the map reads
        rows += [{"claim_id": KEPT + cid, "stage": "kept", "state": c, "graph_version": gv} for cid, c in state["claims"].items()]
        # A row from before the one-id rule is not left holding a second copy of the claim: it says where the claim went.
        rows += [{"claim_id": old, "stage": "moved", "state": {"moved_to": new}, "graph_version": gv}
                 for old, new in (self._old.get("state") or {}).items()]
        meta = {"ticks": state["ticks"], **{k: state[k] for k in ("comms", "assignments", "comms_note") if state.get(k)}}
        rows.append({"claim_id": META, "stage": "meta", "state": meta, "graph_version": gv})
        self.http("POST", "/rest/v1/agent_state?on_conflict=claim_id", rows)
        wk = [{"id": k, "status": v["status"], "kind": v["kind"], "claim_id": v["claim_id"], "item": v} for k, v in state["work"].items()]
        # Work kept under an old id is closed, so no agent picks the same step up twice.
        wk += [{"id": old, "status": "done", "kind": state["work"][new]["kind"], "claim_id": state["work"][new]["claim_id"],
                "item": {"id": old, "status": "done", "moved_to": new}}
               for old, new in (self._old.get("work") or {}).items() if new in state["work"]]
        if wk:
            self.http("POST", "/rest/v1/agent_work?on_conflict=id", wk)
        self._old = {}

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
SITE_WORDS = "a person sends site messages, not the agent"   # why a message through a listing site is held


def _work_wait(kind: str, status: str, held_by: str | None = None, site: bool = False) -> str:
    """What a person reads on the map while work waits (no internal names). `site`: the message can only go
    through the listing site (the landlord has no number), so the reason names site messages, not texts."""
    what = WORK_WORDS.get(kind, kind.replace("_", " "))
    if status == "held_switch_off" and held_by == SW.HELD_BY:
        return f"{what}: waiting for {SW.WAIT_WORDS}"
    if status == "held_switch_off" and site:
        return f"{what}: ready, held because {SITE_WORDS}"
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
    # A message that can only go through the listing site is a person's to send (Send all in the map). It is
    # never queued for an agent, whatever the switches say: it is held, and its row says a person sends it.
    site = is_site_message(state["claims"][claim_id], home_key, edge.work)
    live = live and not site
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
                                                        "search" if live or (site and not searching) else "live", now))
    return item


# ================================================================ comms log and assignments
PERSON_ACTIONS = ("drop", "resume", "site_message_sent")
HELD_WHAT = {"send_outreach": "First message to the landlord", "send_follow_up": "Follow-up to the landlord",
             "place_call": "Verification call", "submit_claim": "Nearsite submission"}
WORK_CHANNEL = {"send_outreach": "quo_text", "send_follow_up": "quo_text", "place_call": "sona_call", "submit_claim": "submit"}
ID_KEYS = ("event_id", "message_id", "call_id", "inbox_id")
APPLIED_KEEP = 400     # how many applied events a claim remembers (newest last), so the same one again is seen
COUNTED = ("homes_scored", "outreach_sent", "landlord_message", "landlord_reply", "call_attempt", "call_result")   # twice would count twice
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


def _once(ck: str, hk: str | None, event: dict) -> str | None:
    """The mark of an event that can be told from every other one, else None.

    An event with a mark is applied once: handed over again (a webhook sent twice, a report made twice, a row
    read twice) it changes nothing: no row, no count, no move, whether the live switches are on or off.

    An event is told apart by its own id (a message id, a call id, an inbox row's id). The kind of event is part
    of the mark, so a call placed and that call's result, which share a call id, are two events. A report that is
    counted (COUNTED: a message, a call, a reply, a list of homes) and has no id is told apart by everything it
    says, when it says when it happened (`at`). Any other event without an id has no mark and is applied each
    time: one that says how things stand (a pick, a switch, an approval) has the last word, and a counted report
    with no id and no time can't be told from a second one like it. The mark is a hash and says nothing itself."""
    if event["type"] in ("claim_new", "tick"):
        return None
    own = any(event.get(k) not in (None, "") for k in ID_KEYS)
    if not own and not (event["type"] in COUNTED and event.get("at")):
        return None
    return CM.key(ck, hk, "applied", [str(event["type"]), _occurrence(event)])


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
    is the step itself, so a step that is held again, or reported while held, adds nothing.

    A message to a landlord with no number can only go through the listing site. Its reason names site messages,
    not texts: a person sends those, whatever the text switch says."""
    what = HELD_WHAT[kind] if kind != "submit_claim" or _is_nearsite(c) else "Email submission"
    channel = _channel(c, hk, kind)
    if why == "search":
        words = f"waiting for {SW.WAIT_WORDS}"
    elif channel == "site_message":
        words = SITE_WORDS
    elif kind == "submit_claim" and not _is_nearsite(c):
        words = "submitting is switched off"
    else:
        words = f"{SWITCH_WORDS[kind]} are switched off"
    return CM.row(claim_id=SW.key_of(cid), home_key=hk, what="work_held", occurrence=[kind, seq, why],
                  at=now_or_at if isinstance(now_or_at, str) else _iso(now_or_at), channel=channel,
                  direction="none", actor=CM.AGENT, summary=f"{what} held: {words}")


def _channel(c: dict, hk: str | None, kind: str) -> str:
    """The channel a step's row carries. A first message or follow-up to a landlord with no number can only go
    through the listing site, so it is a site message, not a text."""
    h = (c.get("homes") or {}).get(hk) if hk else None
    if kind in ("send_outreach", "send_follow_up") and h is not None and not _has_phone(h):
        return "site_message"
    return WORK_CHANNEL[kind]


def is_site_message(c: dict, hk: str | None, kind: str) -> bool:
    """Is this piece of work a first message or follow-up that can only go through the listing site (the landlord
    has no number)? A person sends those from their own account. No agent is ever handed one."""
    return kind in ("send_outreach", "send_follow_up") and _channel(c, hk, kind) == "site_message"


def _outward(state: dict, c: dict, cid: str, hk: str | None, kind: str, seq: int, switch: str, event: dict, at: str,
             cfg, env, summary: str, body: str | None = None, actor: str = CM.AGENT) -> None:
    """The row for a text, a call or a submit that an agent reports. It says the thing went out only while that
    step's live switch is on. With the switch off nothing can have gone out, so the row says it was held.
    An agent never sends a listing-site message, so a report of one never reads as sent by the agent either."""
    if _live(switch, cfg, env) and not is_site_message(c, hk, kind):
        _log(state, CM.row(claim_id=SW.key_of(cid), home_key=hk, what=event["type"], occurrence=_occurrence(event), at=at,
                           channel=_channel(c, hk, kind), direction="out", actor=actor, summary=summary, body=body))
    else:
        _log(state, held_row(c, cid, hk, kind, seq, "live", at))


def _phone(h: dict):
    """The number for this landlord, or None. The same four places the map's cockpit looks, in its order."""
    f, home = h.get("facts") or {}, h.get("home") or {}
    return next((v for v in (f.get("landlord_phone"), f.get("found_phone"), home.get("landlord_phone"), home.get("listing_phone"))
                 if v not in (None, "")), None)


def _has_phone(h: dict) -> bool:
    return _phone(h) is not None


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
                    waiting = waiting or _work_wait(e.work, item["status"], item.get("held_by"),
                                                    site=e.work in WORK_CHANNEL and _channel(state["claims"][cid], hk, e.work) == "site_message")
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
    """One agent_inbox row -> (the claim's one id, event). Refuses anything the map may not send.

    The one reading of an inbox row: the file store, the Supabase store and the runtime's router all use it.
    A person's actions are drop, resume and `site_message_sent` (they sent a listing-site message from their own
    account). The row's id goes along as the event's own id, so the same row handled twice is applied once: the
    second time changes nothing and is not an error.
    The time on the row is kept as `acted_at`, for the record; it is never the clock the claim is judged by."""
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
    return claim_key(str(row["claim_id"])), ev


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
    """The id a claim is kept under in `state`. A claim is kept under its one id, '<source>:<ref>', which is what
    the map, the inbox and the runtime say. A bare id (a person at the command line, an agent's report, state
    built by hand) is a Nearsite request and finds the same claim."""
    if cid in state["claims"]:
        return cid
    want = claim_key(cid)
    return next((k for k in state["claims"] if claim_key(k) == want), want)


def apply_event(state: dict, event: dict, now: datetime, cfg: dict | None = None, env: dict | None = None) -> dict:
    """Applies one fact to `state` ({"claims": {...}}). No I/O. Returns the event record.

    The comms row the fact brings (if any) is put in line in `state["comms"]`, and a changed searcher in
    `state["assignments"]`; a store writes them. An event that is refused raises before anything is changed."""
    k, cid = event["type"], str(event.get("claim"))
    if k == "claim_new":
        cl = event["claim_record"]
        if not (cl.get("nearsite_claim_id") or cl.get("claim_ref")):
            raise ValueError("a new claim needs an id (nearsite_claim_id, or claim_source and claim_ref)")
        cid = _known(state, claim_key(cl))   # kept under its one id, '<source>:<ref>', in every store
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
    once = _once(ck, hk, event)
    if once and once in (c.get("applied") or ()):
        # The same event again: it was applied the first time, so nothing is changed now.
        return {"at": _iso(now), "kind": "ingest_repeat", "claim": cid, "home": hk,
                "data": {"type": k, "why": "the same event was already applied; nothing was changed"}}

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
    if once:   # only now: an event that was refused above is not remembered
        c["applied"] = [*(c.get("applied") or []), once][-APPLIED_KEEP:]
    return {"at": _iso(now), "kind": "ingest_" + k, "claim": cid, "home": hk,
            "data": {kk: vv for kk, vv in event.items() if kk not in ("type", "claim", "home", "claim_record", "now")}}


# ================================================================ what the map reads
# One short picture of a claim for agent_state, the table the map reads (map_agent_state for the claim's panel,
# map_agent_cockpit for the cockpit). Every store and the LangGraph runtime build it here, so there is one
# definition of it. tests/db/cockpit_contract.test.mjs runs the map's own function on what this code writes.
SITE_MESSAGE = "site_message"     # how a home at the site-message step is shown. Shown only: it is not a node of the graph
SITE_MESSAGE_LABEL = "Site message ready"
SITE_MESSAGE_WAIT = "a person to send it from the listing site (Send all in the map)"
DRAFT_STEPS = ("accepted", SITE_MESSAGE, "messaged")
HOME_SOURCES = {"internal": "internal", "property_db": "internal", "ours": "internal",
                "furnished_finder": "furnished_finder", "furnishedfinder": "furnished_finder", "zillow": "zillow"}


def _text(v, limit: int) -> str | None:
    """A piece of text for the map: cut to `limit`. Anything that is not text, or is blank, is left out."""
    return v.strip()[:limit] if isinstance(v, str) and v.strip() else None


def masked_phone(h: dict) -> str | None:
    """The landlord's number as the map may see it: '***' and the last four digits, or None when there is no
    number. The map only needs to know there is one. A number too short to hide shows no digits at all."""
    v = _phone(h)
    if v is None:
        return None
    main = re.sub(r"[\s,;]*(?:x|ext|extension|#)[\s.:]*\d+\s*$", "", str(v), flags=re.IGNORECASE)   # an extension is not the number
    digits = "".join(ch for ch in main if ch in "0123456789")
    return "***" + (digits[-4:] if len(digits) >= 8 else "")


def home_source(home: dict) -> str:
    """Where a home came from, in the map's words: internal, furnished_finder, zillow, or other.
    A home that names no source is one of ours (the rule scoring uses)."""
    src = home.get("source")
    if src in (None, ""):
        return "internal"
    return HOME_SOURCES.get(str(src).strip().lower().replace("-", "_").replace(" ", "_"), "other")


def shown_step(h: dict) -> str:
    """The step a home is shown at. It is the home's node on the graph, except for a home that can only be
    reached through its listing site:

    - at the site-message step (accepted, no number, a listing page, no first message yet) it reads
      `site_message`: a person sends that message, from their own account;
    - once a person has sent it, it reads `messaged` straight away. The graph's own first-message rule moves it
      there on its next pass.

    A home with a number never reads `site_message`: its first message is a text."""
    if site_message_problem(h) is None:
        return SITE_MESSAGE
    if h.get("status") == "accepted" and (h.get("facts") or {}).get("site_message_sent") is True:
        return "messaged"
    return h["status"]


def approvals_shown(c: dict, cfg: dict | None = None) -> dict:
    """Where each approver stands, by the approver's key in config approvals.people: approved, waiting, hold or
    reject. With a config, every approver a submit needs is there (waiting until they answer), and an answer
    from anyone the config does not name is left out."""
    got = (c.get("facts") or {}).get("approvals")
    got = got if isinstance(got, dict) else {}
    word = lambda v: v if isinstance(v, str) and v in ANSWERS else "waiting"  # noqa: E731
    if cfg is None:
        return {k: word(v) for k, v in got.items() if isinstance(k, str)}
    people, need = (cfg.get("approvals") or {}).get("people") or {}, A.required(cfg)
    return {k: word(got.get(k)) for k in need + sorted(k for k in got if isinstance(k, str) and k in people and k not in need)}


FIT_KEYS = ("rank", "score", "bedrooms", "bathrooms", "distance_mi", "rate_per_day", "owner_monthly", "pets", "availability")
NOT_RANKED = ("suggested", "declined")   # homes the cockpit does not list (map_agent_cockpit leaves them out)


def _number(v, lo: float, hi: float):
    """A real number from `lo` to `hi`, whole when it is whole, else to two places. Anything else is None:
    true and false, text that is not a number, a number out of range."""
    if isinstance(v, bool) or v in (None, ""):
        return None
    try:
        n = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    if n != n or not lo <= n <= hi:
        return None
    return int(n) if n.is_integer() else round(n, 2)


def _line(v, limit: int) -> str | None:
    """A short line of text for the cockpit: one line, spaces tidied, cut to `limit`. Not text, or blank: None."""
    return _text(" ".join(v.split()), limit) if isinstance(v, str) else None


def _day(v) -> str | None:
    """A date as a person reads it ('30 Nov 2026'). Text that is not a date is kept as it is, cut short."""
    t = _line(v, 40)
    if not t:
        return None
    try:
        d = datetime.fromisoformat(t[:10])
    except ValueError:
        return t
    return f"{d.day} {d.strftime('%b %Y')}"


def _availability(home: dict, f: dict) -> str | None:
    """When the home is free, in words, from what the agent holds: the dates the landlord gave, else the
    landlord's no, else the dates on the listing, else the landlord's yes, else the words on the listing.
    None when it holds nothing. A landlord's no is newer than the listing, so the listing's dates never hide it."""
    if f.get("available") is False and not (_day(f.get("available_from")) or _day(f.get("available_to"))):
        return "No, the landlord says it is not free"
    start, end = _day(f.get("available_from") or home.get("available_from")), _day(f.get("available_to") or home.get("available_to"))
    if start or end:
        return f"From {start} to {end}" if start and end else f"From {start}" if start else f"Until {end}"
    if f.get("available") is True:
        return "Yes, the landlord confirmed it"
    return _line(home.get("availability"), 80)


def home_fit(c: dict, h: dict, cfg: dict | None, rank: int | None = None) -> dict:
    """The few things about a home the cockpit shows beside its name: FIT_KEYS, and nothing else.

    Each one is taken from what the agent already holds (the scored home, then what the landlord confirmed, which
    wins). One the agent does not hold is left out: nothing is guessed. `rate_per_day` is what the family is
    quoted, from the pricing rules; it is there only with a config whose pricing is not the example, and only
    when the owner's rent is known. No landlord detail and no margin is ever here."""
    home, f = h.get("home") or {}, h.get("facts") or {}
    held = lambda k: f.get(k) if f.get(k) not in (None, "") else home.get(k)  # noqa: E731
    owner = _number(held("owner_monthly") if held("owner_monthly") not in (None, "") else home.get("monthly_rate"), 0.01, 10_000_000)
    rate = None
    if cfg is not None and owner is not None and isinstance(cfg.get("pricing"), dict) and not CFG.pricing_is_example(cfg):
        try:
            rate = _number(P.quote(c.get("claim") or {}, {**home, **f, "owner_monthly": owner}, cfg).quote_per_day, 0.01, 1_000_000)
        except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError):
            rate = None   # no quote can be made from this config and this home: no rate is shown
    pets_ok = held("pets_ok")
    fit = {"rank": rank,
           "score": _number(home.get("score"), 0, 100),
           "bedrooms": _number(held("bedrooms"), 0, 50),
           "bathrooms": _number(held("bathrooms"), 0, 50),
           "distance_mi": _number(home.get("distance_mi"), 0, 10_000),
           "rate_per_day": rate,
           "owner_monthly": owner,
           "pets": "ok" if pets_ok is True else "no" if pets_ok is False else _line(home.get("pets"), 60),
           "availability": _availability(home, f)}
    return {k: fit[k] for k in FIT_KEYS if fit[k] is not None}


def ranks(c: dict) -> dict:
    """{home key: 1, 2, 3...}: the agent's own order among the homes the cockpit lists. The order is the one
    scoring uses: a home with nothing against it comes before one with a blocker, then the higher score first;
    homes that tie keep the order the agent listed them in. A home with no score has no rank."""
    scored = [(k, h) for k, h in (c.get("homes") or {}).items()
              if shown_step(h) not in NOT_RANKED and _number((h.get("home") or {}).get("score"), 0, 100) is not None]
    scored.sort(key=lambda kh: (bool((kh[1].get("home") or {}).get("blockers")), -float(kh[1]["home"]["score"])))
    return {k: i for i, (k, _) in enumerate(scored, 1)}


def _home_shown(c: dict, h: dict, cfg: dict | None, rank: int | None = None) -> dict:
    home, f, step = h.get("home") or {}, h.get("facts") or {}, shown_step(h)
    draft = None
    if cfg is not None and step in DRAFT_STEPS:
        try:
            draft = MSG.in_app_draft(c.get("claim") or {}, {**home, **f}, cfg)
        except (KeyError, TypeError, ValueError):
            draft = None   # no message can be written from this config: the home shows none, and nothing is sent
    address = _text(f.get("address"), 300) or _text(home.get("address"), 300)
    facts = {"lookup_done": f.get("lookup_done") is True, "site_message_sent": f.get("site_message_sent") is True, "draft_message": draft}
    if _has_phone(h):
        facts["landlord_phone"] = masked_phone(h)   # never the number itself
    as_on_graph = step == h["status"]
    return {"status": step,
            "label": SITE_MESSAGE_LABEL if step == SITE_MESSAGE else G.HOME_NODES[step].label if step in G.HOME_NODES else step,
            "waiting_on": h.get("waiting_on") if as_on_graph else SITE_MESSAGE_WAIT if step == SITE_MESSAGE else None,
            "draft": draft,
            "home": {"title": _text(home.get("title"), 200) or address, "address": address, "source": home_source(home),
                     "listing_url": _text(home.get("listing_url"), 2000) or _text(home.get("url"), 2000)},
            "facts": facts,
            "fit": home_fit(c, h, cfg, rank)}


def projection(c: dict, work=None, cfg: dict | None = None) -> dict:
    """What the map shows for a claim: its stage, what it waits on, where each approver stands, and each home.

    `c` is the claim as the harness keeps it; `work` its work items (a dict or a list). For a home: the step it
    is shown at (`shown_step`), its label and what it waits on, the landlord message drafted for it (with a
    config, while the home is waiting for or just had its first message), where it came from, the few facts
    the cockpit reads, and `fit`: what the cockpit shows beside the home's name (`home_fit`: its rank and score,
    bedrooms and bathrooms, distance, the rate to the family, the owner's rent, pets, availability; each only
    when the agent holds it). The landlord's number is never here, only its last four digits, and no other
    detail of the landlord is."""
    items = work.values() if isinstance(work, dict) else (work or [])
    stage = c["stage"]
    rank = ranks(c)
    return {"stage": stage, "label": G.CLAIM_NODES[stage].label if stage in G.CLAIM_NODES else stage,
            "waiting_on": c.get("waiting_on"), "hold": c.get("hold"),
            "facts": {"approvals": approvals_shown(c, cfg)},
            "homes": {k: _home_shown(c, h, cfg, rank.get(k)) for k, h in (c.get("homes") or {}).items()},
            "held": sorted(w["id"] for w in items if w.get("status") in ("held_switch_off", "blocked_by_checker")),
            "graph_version": G.GRAPH_VERSION}


def state_rows(state: dict, cfg: dict | None = None) -> list[dict]:
    """The agent_state rows the map reads: one for each claim in `state`, under the claim's one id.
    Never two rows with one id: a claim kept under a bare id beside the same claim under its one id is left out."""
    gv = state.get("graph_version") or G.GRAPH_VERSION
    claims, work = state.get("claims") or {}, list((state.get("work") or {}).values())
    return [{"claim_id": _own_key(cid, c), "stage": c["stage"], "graph_version": gv,
             "state": projection(c, [w for w in work if w.get("claim_id") == cid], cfg)}
            for cid, c in claims.items() if _own_key(cid, c) == cid or _own_key(cid, c) not in claims]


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
    """Where a claim and each home stand on the graph, how they got there, and what they wait on.
    `claim_id` is the claim's one id ('<source>:<ref>') or, for a Nearsite request, its bare number."""
    state = store.load()
    cid = _known(state, str(claim_id))
    if cid not in state["claims"]:
        raise KeyError(f"unknown claim {cid}")
    c = state["claims"][cid]
    homes = {}
    for hk, h in c["homes"].items():
        homes[hk] = {"status": h["status"], "label": G.HOME_NODES[h["status"]].label, "waiting_on": h.get("waiting_on"),
                     "path": [f"{e['from']} -> {e['to']} ({e['why']})" for e in h.get("history", [])]}
    work = [w for w in state["work"].values() if w["claim_id"] == cid and w["status"] != "done"]
    return {"claim": cid, "stage": c["stage"], "label": G.CLAIM_NODES[c["stage"]].label, "waiting_on": c.get("waiting_on"),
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
