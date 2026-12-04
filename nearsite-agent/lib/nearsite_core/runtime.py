"""LangGraph runtime: each claim is one durable, event-driven thread.

    START -> intake -> advance -> checker_gate -> dispatch -> record -> wait --(event)--> apply -> advance ...
                                                                          \\-> END when the claim is won or lost

- The domain graph (graph.py) decides every move; `advance` walks it with the same pure code the
  file-store loop uses, so there is one definition of the process.
- `wait` is a real pause: interrupt() checkpoints the claim and returns only when an event resumes
  that claim's thread (a map tick or X, a landlord reply, a Sona call result, a Slack approval, or the
  scheduled sweep for time-based moves). People's decisions are pauses, not polling.
- `checker_gate` re-runs the checker on every outward work item at the moment it would go out.
- `dispatch` hands work to the Claude agents through an outbox keyed by an idempotency key, so a
  crash and replay can never send, call or submit twice. Work whose live switch is off is held.
- The checkpointer (SQLite locally, Postgres on Supabase in production) keeps every claim's state
  and full history; `timeline()` and `explain()` read it back.
- The search switch (search_switch.py) is read from the map's table every time a claim is started or
  resumed. While it is off the claim reads `waiting_for_switch` and no work is handed to any agent.
- `record` writes the claim's comms rows and its assignment row (comms.py, migration 003) through the same
  outbox connection. The harness builds the rows; each has a key made from its event, so a crash and
  replay writes nothing twice. Rows the database can't take yet (the tables aren't there) wait with the claim.
- An event the harness refuses (an unknown home, a site message for a home that is not at that step) never
  reaches the claim's thread: `send` raises first and nothing is changed.

Each claim's thread is resumed by one caller at a time (`ClaimLocks`; a Postgres advisory lock in
production), so concurrent webhooks can't fork a claim's history.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from . import checker, comms as CM, config as CFG, graph as G, harness as H, messages, pricing, search_switch as SW

LOG_KEEP = 300  # recent events kept in state; the checkpoint history keeps everything
OUTWARD = {"send_outreach", "send_follow_up", "place_call", "submit_claim"}


class ClaimState(TypedDict, total=False):
    claim_id: str
    c: dict            # claim, stage, facts, homes (status, facts, history), history, waiting_on
    work: dict         # work items for this claim
    now: str           # time of the event being handled (ISO)
    log: list          # event records, newest last
    comms: list        # comms rows waiting to be written (empty once `record` has written them)
    assign: dict       # the claim's assignment row waiting to be written, or None
    comms_note: str    # why the last write of those did not work, or None


# ================================================================ outbox (idempotency)
# The local copies of the two tables in migration 003, so a local run keeps the same log the database would.
_LOCAL_COMMS = ("create table if not exists agent_comms (id integer primary key autoincrement, key text unique not null, at text not null, "
                "claim_id text not null, home_key text, channel text not null, direction text not null, actor text not null, "
                "summary text not null, body text)")
_LOCAL_ASSIGNMENTS = ("create table if not exists agent_assignments (claim_id text primary key, source text not null, searcher text, "
                      "assigned_at text, updated_at text)")


def _local(sql: str) -> str:
    """One of comms.py's statements, as SQLite reads it."""
    return sql.replace("public.", "").replace("%s", "?")


class Outbox:
    """At-most-once hand-off. `claim(key)` is True only the first time a key is seen.
    The comms log goes through here too (`log`, `assign`): one row per key, however often it is offered."""

    def __init__(self, conn: sqlite3.Connection | None = None, pg=None):
        self.conn, self.pg = conn, pg
        self._lock = threading.Lock()
        if conn is not None:
            conn.execute("create table if not exists agent_outbox (key text primary key, item text not null, at text not null)")
            conn.execute(_LOCAL_COMMS)
            conn.execute(_LOCAL_ASSIGNMENTS)
            conn.commit()

    def _write(self, sql: str, rows: list[tuple]) -> int:
        """Runs one statement per row in one transaction; all of them land or none. Returns the rows added."""
        if self.pg is not None:
            try:
                n = 0
                with self.pg.cursor() as cur:
                    for v in rows:
                        cur.execute(sql, v)
                        n += max(cur.rowcount, 0)
                self.pg.commit()
                return n
            except Exception:
                self.pg.rollback()   # a failed write (the table isn't there yet) must not block the hand-offs after it
                raise
        with self._lock:
            try:
                n = sum(max(self.conn.execute(_local(sql), v).rowcount, 0) for v in rows)
                self.conn.commit()
                return n
            except Exception:
                self.conn.rollback()
                raise

    def log(self, rows: list[dict]) -> int:
        """Adds comms rows to agent_comms. A key that is already there adds nothing. Returns how many were new.
        Every row is checked first: a bad one raises and nothing is written."""
        return self._write(CM.INSERT_SQL, [CM.values(r) for r in rows])

    def assign(self, row: dict) -> None:
        """Writes the claim's agent_assignments row (one per claim: a new one replaces the old)."""
        self._write(CM.ASSIGN_SQL, [CM.assignment_values(row)])

    def _read(self, sql: str, names: tuple, args: tuple = ()) -> list[dict]:
        if self.pg is not None:
            try:
                with self.pg.cursor() as cur:
                    cur.execute(sql, args)
                    got = cur.fetchall()
            finally:
                self.pg.rollback()   # a read leaves no transaction open
        else:
            with self._lock:
                got = self.conn.execute(_local(sql), args).fetchall()
        rows = [r if isinstance(r, dict) else dict(zip(names, r)) for r in got]
        return [{k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in r.items()} for r in rows]

    def comms(self, claim_id: str | None = None) -> list[dict]:
        """The comms log, oldest first (one claim's when `claim_id` is given)."""
        cols = ", ".join(CM.COLUMNS)
        if claim_id is None:
            return self._read(f"select {cols} from public.agent_comms order by at, id", CM.COLUMNS)
        return self._read(f"select {cols} from public.agent_comms where claim_id = %s order by at, id", CM.COLUMNS, (claim_key(claim_id),))

    def assignments(self) -> dict:
        """Who works each claim: {claim id: row}."""
        rows = self._read(f"select {', '.join(CM.ASSIGNMENT_COLUMNS)} from public.agent_assignments order by claim_id", CM.ASSIGNMENT_COLUMNS)
        return {r["claim_id"]: r for r in rows}

    def claim(self, key: str, item: dict) -> bool:
        if self.pg is not None:
            with self.pg.cursor() as cur:
                cur.execute("insert into agent_outbox (key, item) values (%s, %s) on conflict (key) do nothing", (key, json.dumps(item)))
                n = cur.rowcount
            self.pg.commit()
            return n == 1
        with self._lock:
            cur = self.conn.execute("insert or ignore into agent_outbox (key, item, at) values (?, ?, ?)",
                                    (key, json.dumps(item, default=str), datetime.now(timezone.utc).isoformat()))
            self.conn.commit()
            return cur.rowcount == 1

    def all(self) -> list[dict]:
        if self.pg is not None:
            with self.pg.cursor() as cur:
                cur.execute("select key, item from agent_outbox order by key")
                return [{"key": k, **(i if isinstance(i, dict) else json.loads(i))} for k, i in cur.fetchall()]
        with self._lock:
            return [{"key": k, **json.loads(i)} for k, i in self.conn.execute("select key, item from agent_outbox order by key")]


def idempotency_key(item: dict) -> str:
    return hashlib.sha256(f"{item['id']}|{item['kind']}".encode()).hexdigest()[:24]


# ================================================================ per-claim serialisation
class ClaimLocks:
    def __init__(self, pg=None):
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self.pg = pg

    @contextmanager
    def hold(self, claim_id: str):
        with self._guard:
            lk = self._locks.setdefault(claim_id, threading.Lock())
        with lk:
            if self.pg is not None:  # across processes: a session advisory lock per claim
                with self.pg.cursor() as cur:
                    cur.execute("select pg_advisory_lock(hashtext(%s))", (claim_id,))
                try:
                    yield
                finally:
                    with self.pg.cursor() as cur:
                        cur.execute("select pg_advisory_unlock(hashtext(%s))", (claim_id,))
            else:
                yield


# ================================================================ dispatcher
class AgentQueue:
    """Hands queued work to the Claude agents. Default: records it (the agents read their queue).
    A live deployment swaps in a sender that writes agent_work rows or starts an agent session."""

    def __init__(self, send: Callable[[dict], None] | None = None):
        self.sent: list[dict] = []
        self.send = send

    def __call__(self, item: dict) -> None:
        self.sent.append(item)
        if self.send:
            self.send(item)


# ================================================================ build the graph
def build(checkpointer, outbox: Outbox, dispatcher: AgentQueue | None = None, cfg: dict | None = None,
          env: dict | None = None):
    dispatcher = dispatcher or AgentQueue()

    def _cfg():
        return cfg or CFG.load()

    def _now(state) -> datetime:
        return datetime.fromisoformat(state["now"]) if state.get("now") else datetime.now(timezone.utc)

    def intake(state: ClaimState):
        return {"work": state.get("work") or {}, "log": state.get("log") or []}

    def _waiting(state: ClaimState, rows: list | None, assignments: dict | None) -> dict:
        """The comms rows and the assignment row the harness just put in line, added to what this claim already
        has waiting. `record` writes them."""
        out: dict = {}
        if rows:
            have = list(state.get("comms") or [])
            keys = {r["key"] for r in have}
            out["comms"] = have + [r for r in rows if r["key"] not in keys]
        if assignments:
            out["assign"] = list(assignments.values())[-1]   # one claim per thread, so one row
        return out

    def advance(state: ClaimState):
        st = {"claims": {state["claim_id"]: state["c"]}, "work": dict(state["work"])}
        ev = H.advance(st, _cfg(), _now(state), env)
        return {"c": st["claims"][state["claim_id"]], "work": st["work"], "log": (state["log"] + ev)[-LOG_KEEP:],
                **_waiting(state, st.get("comms"), st.get("assignments"))}

    def checker_gate(state: ClaimState):
        """Re-check every outward item now, from the claim's current facts. A fail holds it."""
        c, work, cfg_ = state["c"], dict(state["work"]), _cfg()
        claim = {**c["claim"]}
        out_log = []
        for wid, w in work.items():
            if w["kind"] not in OUTWARD or w["status"] not in ("queued", "held_switch_off"):
                continue
            if w["home_key"]:
                h = c["homes"][w["home_key"]]
                home = {**h["home"], **h["facts"]}
                if w["kind"] in ("send_outreach", "send_follow_up"):
                    msg = messages.in_app_draft(claim, home, cfg_) if w["kind"] == "send_outreach" else messages.follow_up(claim, home, cfg_)
                    v = checker.check_outreach(claim, home, msg, {}, cfg_)
                else:
                    v = checker.check_call(claim, home, {"credits_used_this_month": c["facts"].get("credits_used_this_month", 0)}, cfg_)
            else:
                ready = [{**h["home"], **h["facts"]} for h in c["homes"].values() if h["status"] == "ready"]
                vs = [checker.check_submit(claim, r, pricing.quote(claim, r, cfg_).to_dict(),
                                           {"now": _now(state), "approvals": c["facts"].get("approvals") or {}}, cfg_) for r in ready]
                v = next((x for x in vs if not x.passed), vs[0] if vs else checker.Verdict("submit", False, ["no ready home"]))
            w = dict(w)
            w["checker"] = v.to_dict()
            if not v.passed:
                w["status"] = "blocked_by_checker"
                out_log.append({"kind": "checker_blocked", "claim": state["claim_id"], "work": wid, "why": v.blockers})
            work[wid] = w
        return {"work": work, "log": state["log"] + out_log}

    def dispatch(state: ClaimState):
        work, out_log, held = dict(state["work"]), [], []
        searching = SW.is_on(state["c"], _cfg())
        for wid, w in work.items():
            if w["status"] != "queued":
                continue
            why = None
            if not searching:
                w, why = {**w, "status": "held_switch_off", "held_by": SW.HELD_BY}, "search"   # the search switch is off: nothing is handed out
            elif w.get("switch") and not CFG.is_live(w["switch"], _cfg(), env):
                w, why = {**w, "status": "held_switch_off"}, "live"   # switch went off since it was queued
            else:
                key = idempotency_key(w)
                if outbox.claim(key, w):
                    dispatcher({**w, "idempotency_key": key})
                    out_log.append({"kind": "dispatched", "claim": state["claim_id"], "work": wid, "agent": w.get("agent")})
                w = {**w, "status": "in_progress", "idempotency_key": key}
            if why and w["kind"] in OUTWARD:
                try:   # the comms log says the step was held; the same step held twice is one row (same key)
                    held.append(H.held_row(state["c"], state["claim_id"], w["home_key"], w["kind"], int(wid.rsplit(":", 1)[1]), why, _now(state)))
                except CM.BadRow as e:
                    out_log.append({"kind": "comms_row_refused", "claim": state["claim_id"], "work": wid, "why": str(e)})
            work[wid] = w
        return {"work": work, "log": state["log"] + out_log, **_waiting(state, held, None)}

    def record(state: ClaimState):
        """Writes the comms rows and the assignment row that are waiting. What the database can't take now (the
        tables aren't there yet, it is away) stays with the claim and is tried again on its next step; the
        claim's log says why. A row that is not a good row is never written: it is refused, and the log says so."""
        rows, out_log, note = [], [], None
        for r in state.get("comms") or []:
            try:
                rows.append(CM.validate(r))
            except CM.BadRow as e:
                out_log.append({"kind": "comms_row_refused", "claim": state["claim_id"], "why": str(e)})
        asg = state.get("assign")
        if asg:
            try:
                asg = CM.validate_assignment(asg)
            except CM.BadRow as e:
                asg = None
                out_log.append({"kind": "comms_row_refused", "claim": state["claim_id"], "why": str(e)})
        try:
            if rows:
                outbox.log(rows)
                rows = []
            if asg:
                outbox.assign(asg)
                asg = None
        except Exception as e:
            note = f"the comms log could not be written ({type(e).__name__})"
        if note != state.get("comms_note"):
            out_log.append({"kind": "comms_not_written" if note else "comms_written_again", "claim": state["claim_id"],
                            **({"why": note, "waiting": len(rows) + (1 if asg else 0)} if note else {})})
        return {"comms": rows[-H.COMMS_WAIT_MAX:], "assign": asg, "comms_note": note, "log": (state["log"] + out_log)[-LOG_KEEP:]}

    def after_record(state: ClaimState):
        return END if state["c"]["stage"] in H.TERMINAL_CLAIM else "wait"

    def wait(state: ClaimState):
        c = state["c"]
        payload = {
            "claim": state["claim_id"], "stage": c["stage"], "waiting_on": c.get("waiting_on"), "hold": c.get("hold"),
            "homes": {k: {"status": h["status"], "waiting_on": h.get("waiting_on")} for k, h in c["homes"].items()
                      if h["status"] not in H.TERMINAL_HOME},
            "held": [w["id"] for w in state["work"].values() if w["status"] in ("held_switch_off", "blocked_by_checker")],
        }
        event = interrupt(payload)
        when = event.get("now") or datetime.now(timezone.utc).isoformat()
        try:
            st = applied(state["claim_id"], state["c"], event, _cfg(), env)
        except Exception as e:
            # Runtime.send refuses a bad event before it gets here. One that slips through all the same must not
            # stop the claim: a step that fails is handed the same event again on every later resume. So the
            # claim stays as it was, and its log says the event was refused and why.
            return {"now": when, "log": state["log"] + [{"kind": "event_refused", "claim": state["claim_id"], "event": event.get("type"),
                                                         "why": f"{type(e).__name__}: {e}"}]}
        return {"now": when, "log": state["log"] + [{"kind": "resumed", "event": event.get("type")}],
                "c": st["claims"][state["claim_id"]], **_waiting(state, st.get("comms"), st.get("assignments"))}

    g = StateGraph(ClaimState)
    for name, fn in (("intake", intake), ("advance", advance), ("checker_gate", checker_gate), ("dispatch", dispatch),
                     ("record", record), ("wait", wait)):
        g.add_node(name, fn)
    g.add_edge(START, "intake")
    g.add_edge("intake", "advance")
    g.add_edge("advance", "checker_gate")
    g.add_edge("checker_gate", "dispatch")
    g.add_edge("dispatch", "record")
    g.add_conditional_edges("record", after_record, ["wait", END])
    g.add_edge("wait", "advance")
    return g.compile(checkpointer=checkpointer)


# ================================================================ driving it
def claim_key(claim_record_or_id) -> str:
    """One id for a claim everywhere: '<source>:<ref>'. A bare id is a Nearsite request."""
    if isinstance(claim_record_or_id, dict):
        r = claim_record_or_id
        if r.get("claim_source") and r.get("claim_ref"):
            return f"{r['claim_source']}:{r['claim_ref']}"
        return f"nearsite:{r.get('nearsite_claim_id') or r.get('claim_ref')}"
    k = str(claim_record_or_id)
    return k if ":" in k else f"nearsite:{k}"


def applied(claim_id: str, c: dict, event: dict, cfg: dict, env) -> dict:
    """The claim after the event, worked out on a copy: {"claims": {claim_id: claim}, "comms", "assignments"}.
    An event the harness refuses raises here, before anything is kept: the claim stays as it was."""
    st = {"claims": {claim_id: json.loads(json.dumps(c))}, "work": {}}
    now = datetime.fromisoformat(event["now"]) if event.get("now") else datetime.now(timezone.utc)
    if event["type"] != "tick":
        H.apply_event(st, {**{k: v for k, v in event.items() if k != SW.FACT}, "claim": claim_id}, now, cfg, env)
    if SW.FACT in event:
        # What the map's table said when this claim was resumed. Applied last, so it has the last word.
        SW.remember(st["claims"][claim_id], event[SW.FACT])
    return st


DRAFT_STATUSES = ("accepted", "messaged")


def projection(v: dict, cfg: dict | None = None) -> dict:
    """What the map shows for a claim: stage, what it waits on, and each home's graph status.

    With cfg, a home a person accepted also carries the landlord message the agent drafted, so the map's
    Message landlord button can pre-fill it through the extension (a person still presses Send)."""
    c = v["c"]

    def draft(h):
        if cfg is None or h["status"] not in DRAFT_STATUSES:
            return None
        return messages.in_app_draft(c["claim"], {**h["home"], **h["facts"]}, cfg)

    return {"stage": c["stage"], "label": G.CLAIM_NODES[c["stage"]].label, "waiting_on": c.get("waiting_on"),
            "hold": c.get("hold"),
            "homes": {k: {"status": h["status"], "label": G.HOME_NODES[h["status"]].label, "waiting_on": h.get("waiting_on"),
                          "draft": draft(h)}
                      for k, h in c["homes"].items()},
            "held": sorted(w["id"] for w in v.get("work", {}).values() if w["status"] in ("held_switch_off", "blocked_by_checker")),
            "graph_version": G.GRAPH_VERSION}


class Runtime:
    def __init__(self, app, locks: ClaimLocks | None = None, project: Callable[[str, dict], None] | None = None,
                 cfg: dict | None = None, switches: SW.Reader | None = None):
        """`switches` reads the map's search switches (search_switch.pg_reader / rest_reader). Without it a
        claim's switch changes only through a `search_switch` event (local runs and tests)."""
        self.app, self.locks, self.project = app, locks or ClaimLocks(), project
        self._cfg_override = cfg
        self.switches = switches

    @property
    def cfg(self) -> dict:
        return self._cfg_override or CFG.load()

    @staticmethod
    def config(claim_id: str) -> dict:
        return {"configurable": {"thread_id": claim_key(claim_id)}, "recursion_limit": 50}

    def _switch(self, keys: list[str]) -> dict[str, dict]:
        """The search switch of each claim, read now. {} when there is no reader or the switch isn't required."""
        if self.switches is None or not SW.required(self.cfg):
            return {}
        return SW.read(self.switches, keys)

    def _projected(self, key: str) -> dict:
        st = self.status(key)
        if self.project:
            self.project(key, projection(self.app.get_state(self.config(key)).values, self.cfg))
        return st

    def start(self, claim_record: dict, now: datetime | None = None) -> dict:
        cid = claim_key(claim_record)
        now = now or datetime.now(timezone.utc)
        with self.locks.hold(cid):
            if self.app.get_state(self.config(cid)).values:
                return self.status(cid)  # already running: starting twice is a no-op
            c = {"claim": claim_record, "stage": "new", "facts": {}, "homes": {}, "history": [], "created_at": now.isoformat()}
            if cid in (sw := self._switch([cid])):
                SW.remember(c, sw[cid])   # a claim a person already turned on starts searching straight away
            self.app.invoke({"claim_id": cid, "c": c, "work": {}, "now": now.isoformat(), "log": []}, self.config(cid))
            return self._projected(cid)

    def send(self, claim_id: str, event: dict) -> dict:
        """Resume one claim with one event. Events for a finished claim are ignored.
        The claim's search switch is read first, so a switch a person just turned off holds this resume's work.

        An event the harness refuses (an unknown home, a site message for a home that is not at that step) raises
        here, before the claim's thread sees it: nothing is changed, and the next event is taken as usual."""
        cid = claim_key(claim_id)
        with self.locks.hold(cid):
            snap = self.app.get_state(self.config(cid))
            if not snap.values:
                raise KeyError(f"unknown claim {cid}")
            if not snap.next:
                return self.status(cid)
            applied(cid, snap.values["c"], event, self.cfg, {})   # raises if refused; the result is not kept
            if cid in (sw := self._switch([cid])):
                event = {**event, SW.FACT: sw[cid]}
            self.app.invoke(Command(resume=event), self.config(cid))
            return self._projected(cid)

    def sweep(self, claim_ids: list[str], now: datetime | None = None) -> dict:
        """Scheduled: lets time-based moves happen (follow-ups, expiry) with no outside event. It is also how a
        claim a person has just turned on starts: each claim's switch is read as the sweep reaches it."""
        now = now or datetime.now(timezone.utc)
        return {str(cid): self.send(cid, {"type": "tick", "now": now.isoformat()})["stage"] for cid in claim_ids}

    def status(self, claim_id: str) -> dict:
        claim_id = claim_key(claim_id)
        snap = self.app.get_state(self.config(claim_id))
        v = snap.values
        intr = [i.value for t in (snap.tasks or ()) for i in (t.interrupts or ())]
        return {"claim": claim_id, "stage": v["c"]["stage"], "paused": bool(snap.next), "waiting_for": intr[0] if intr else None,
                "hold": v["c"].get("hold"), "work": {k: w["status"] for k, w in v.get("work", {}).items()}}

    def explain(self, claim_id: str) -> dict:
        v = self.app.get_state(self.config(claim_id)).values
        c = v["c"]
        return {"claim": claim_id, "stage": c["stage"], "waiting_on": c.get("waiting_on"), "hold": c.get("hold"),
                "path": [f"{e['from']} -> {e['to']} ({e['why']})" for e in c.get("history", [])],
                "homes": {k: {"status": h["status"], "waiting_on": h.get("waiting_on"),
                              "path": [f"{e['from']} -> {e['to']} ({e['why']})" for e in h.get("history", [])]}
                          for k, h in c["homes"].items()},
                "graph_version": G.GRAPH_VERSION}

    def timeline(self, claim_id: str) -> list[dict]:
        """Every checkpoint for the claim, oldest first: the graph it can refer back to."""
        out = []
        for s in self.app.get_state_history(self.config(claim_id)):
            v = s.values or {}
            out.append({"checkpoint": s.config["configurable"].get("checkpoint_id"), "next": list(s.next),
                        "stage": (v.get("c") or {}).get("stage"), "at": s.created_at})
        return list(reversed(out))


def consume_inbox(rt: Runtime, rows, mark: Callable[[int, str | None], None], now: datetime | None = None) -> dict:
    """Applies each unprocessed agent_inbox row once, oldest first, to its claim's thread. `mark(id, error)`
    records it as done: a row that is refused gets the reason as its error and changes nothing.

    The same contract as router.consume_inbox, read with harness.inbox_event, so it also takes the person
    action `site_message_sent` (a person sent a listing-site message with the map's Send all)."""
    done, failed = 0, 0
    for row in sorted(rows, key=lambda r: r["id"]):
        try:
            key, ev = H.inbox_event(row)
            if now:
                ev["now"] = now.isoformat()
            rt.send(key, ev)
            mark(row["id"], None)
            done += 1
        except Exception as e:  # a bad row is recorded and skipped, never retried forever
            mark(row["id"], f"{type(e).__name__}: {e}")
            failed += 1
    return {"applied": done, "refused": failed}


def local(path: str, cfg: dict | None = None, env: dict | None = None, dispatcher: AgentQueue | None = None,
          switches: SW.Reader | None = None) -> tuple[Runtime, Outbox, AgentQueue]:
    """Durable local runtime on one SQLite file (checkpoints + outbox)."""
    from langgraph.checkpoint.sqlite import SqliteSaver
    # The checkpointer and the outbox each get their own connection: SqliteSaver manages its own
    # transactions under its own lock, and sharing its connection let an outbox commit land in the
    # middle of a checkpoint write ("cannot commit - no transaction is active").
    conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
    saver = SqliteSaver(conn)
    saver.setup()
    ob = Outbox(conn=sqlite3.connect(path, check_same_thread=False, timeout=30))
    dq = dispatcher or AgentQueue()
    return Runtime(build(saver, ob, dq, cfg, env), cfg=cfg, switches=switches), ob, dq


def postgres(conn_string: str, cfg: dict | None = None, env: dict | None = None, dispatcher: AgentQueue | None = None):
    """Production runtime on Supabase Postgres. Writes, so it needs supabase_writes to be live."""
    cfg_ = cfg or CFG.load()
    if not CFG.is_live("supabase_writes", cfg_, env):
        raise PermissionError("supabase_writes is off: the runtime can't keep its state in Supabase yet")
    import psycopg
    from psycopg.rows import dict_row
    from langgraph.checkpoint.postgres import PostgresSaver
    # the connection settings PostgresSaver expects (see its docs): autocommit, no prepared
    # statements (Supabase's pooler can't keep them), and rows as dicts
    pg = psycopg.connect(conn_string, autocommit=True, prepare_threshold=0, row_factory=dict_row)
    enc = pg.execute("show server_encoding").fetchone()["server_encoding"]
    if str(enc).upper() not in ("UTF8", "UTF-8"):
        # On a SQL_ASCII database thread ids come back as bytes and resumed checkpoints are
        # written under a different thread, so a claim silently loses its history.
        raise RuntimeError(f"database encoding is {enc}; the runtime needs UTF8 (Supabase uses UTF8)")
    saver = PostgresSaver(pg)
    saver.setup()
    side = psycopg.connect(conn_string)
    with side.cursor() as cur:
        cur.execute("create table if not exists agent_outbox (key text primary key, item jsonb not null, at timestamptz not null default now())")
    side.commit()
    dq = dispatcher or AgentQueue()
    lock_conn = psycopg.connect(conn_string, autocommit=True)
    # The map's search switches, read on their own connection (autocommit: a failed read can't poison a later
    # one). Reading needs no switch; if the table isn't there yet, every claim reads as off and waits.
    read_conn = psycopg.connect(conn_string, autocommit=True)
    return (Runtime(build(saver, Outbox(pg=side), dq, cfg, env), ClaimLocks(pg=lock_conn), cfg=cfg, switches=SW.pg_reader(read_conn)),
            Outbox(pg=side), dq)
