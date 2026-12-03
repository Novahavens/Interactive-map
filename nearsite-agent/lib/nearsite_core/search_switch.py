"""The "Search furnished homes" switch: a person decides, per claim, when the agent starts.

While a claim's switch is off the harness gives the agents no work for it: no search for homes (ours or
outside), no landlord text, follow-up or call, no reading of replies, no submission. The claim reads
`waiting_for_switch`, and what it waits on is said in plain words. Once a person turns the switch on in the
map the claim runs as before, as far as the approval step. Turning it off again holds every piece of work
that has not been handed to an agent yet.

Fail closed. A claim is on only when the last read says `is_on` is exactly true. No row, a reader that
raises, a row that isn't a row, or a value that isn't the boolean true all read as off.

The switch lives in the map's table `claim_search_switch` (supabase/migrations/20261202_claim_search_switch.sql,
NOT applied), keyed by the agent's claim id ('<source>:<ref>', as in agent_state). The agent only reads it: a
person turns it on in the map (map_search_switch_set), and the live gate refuses the agent writing it.

    state_of(row)            one table row -> {"on", "by", "at"}
    read(reader, keys)       the state of many claims; anything that goes wrong reads as off
    pg_reader(conn)          a reader over a Postgres connection (the production runtime)
    rest_reader(http)        a reader over Supabase REST (the `http` SupabaseStore is given)
    remember(c, state)       keeps the state on the claim (facts.search_switch); True when on/off changed
    refresh(claims, ...)     reads and remembers the state of every claim given; returns what changed
    is_on(c, cfg)            may the agents be given work for this claim?

Config: `require_search_switch` (default true). Only an explicit false turns the switch off as a requirement.
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable, Iterable
from urllib.parse import quote

WAITING = "waiting_for_switch"      # the claim's hold while its switch is off
HELD_BY = "search_switch"           # marks work held by this switch, not by a live switch
WAIT_WORDS = "someone to turn on Search furnished homes in the map"
FACT = "search_switch"
TABLE = "claim_search_switch"
COLUMNS = "claim_id,is_on,turned_on_by,turned_on_at,turned_off_by,turned_off_at,updated_at"
# One line on purpose: tests/db/search_switch.test.mjs runs exactly this query on the migration's table.
READ_SQL = "select claim_id, is_on, turned_on_by, turned_on_at, turned_off_by, turned_off_at, updated_at from public.claim_search_switch where claim_id = any(%s)"

Reader = Callable[[list], Iterable[dict]]


def required(cfg: dict | None) -> bool:
    """True unless the config says exactly false. A missing key means the switch is required."""
    return (cfg or {}).get("require_search_switch", True) is not False


def key_of(claim_id) -> str:
    """The id the table uses: '<source>:<ref>'. A bare id is a Nearsite request (the rule in runtime.claim_key)."""
    k = str(claim_id)
    return k if ":" in k else f"nearsite:{k}"


def _when(v) -> str | None:
    if isinstance(v, datetime):
        return v.isoformat()
    return str(v) if v else None


def off(why: str | None = None) -> dict:
    return {"on": False, "by": None, "at": None, **({"why": why} if why else {})}


def state_of(row) -> dict:
    """One claim_search_switch row -> {"on", "by", "at"}: who turned it on (or off) and when. No row is off."""
    if not isinstance(row, dict):
        return off()
    if row.get("is_on") is True:
        return {"on": True, "by": row.get("turned_on_by"), "at": _when(row.get("turned_on_at"))}
    return {"on": False, "by": row.get("turned_off_by"), "at": _when(row.get("turned_off_at"))}


def read(reader: Reader, keys: Iterable) -> dict[str, dict]:
    """The state of each claim, by the table's id. A claim with no row is off; if the read fails, every claim is."""
    ids = [key_of(k) for k in keys]
    if not ids:
        return {}
    try:
        rows = {str(r["claim_id"]): r for r in (reader(ids) or [])}
    except Exception as e:  # fail closed: an unreadable switch is an off switch
        return {k: off(f"the switch could not be read ({type(e).__name__})") for k in ids}
    return {k: state_of(rows.get(k)) for k in ids}


def pg_reader(conn) -> Reader:
    """Reads the table over a Postgres connection (psycopg). Reading needs no live switch; nothing is written."""
    def rows(keys: list) -> list[dict]:
        try:
            with conn.cursor() as cur:
                cur.execute(READ_SQL, (list(keys),))
                names = [d.name for d in cur.description]
                return [r if isinstance(r, dict) else dict(zip(names, r)) for r in cur.fetchall()]
        finally:
            if not getattr(conn, "autocommit", True):
                conn.rollback()  # a read leaves no transaction open, and a failed one doesn't poison the next
    return rows


def rest_reader(http: Callable[[str, str, object], object]) -> Reader:
    """Reads the table over Supabase REST with the same injected `http(method, path, body)` SupabaseStore uses.
    100 claims per request, so the address never gets too long."""
    def rows(keys: list) -> list[dict]:
        out: list[dict] = []
        for i in range(0, len(keys), 100):
            ids = ",".join('"' + str(k).replace("\\", "").replace('"', "") + '"' for k in keys[i:i + 100])
            out += http("GET", f"/rest/v1/{TABLE}?select={COLUMNS}&claim_id=in.({quote(ids, safe='')})", None) or []
        return out
    return rows


def _kept(c) -> dict:
    """The switch state kept on a claim, or {} when there is none or it isn't shaped like one."""
    facts = c.get("facts") if isinstance(c, dict) else None
    kept = facts.get(FACT) if isinstance(facts, dict) else None
    return kept if isinstance(kept, dict) else {}


def remember(c: dict, state: dict | None) -> bool:
    """Keeps a claim's switch state in its facts. True when it went from off to on or from on to off."""
    s = state if isinstance(state, dict) else {}
    was = _kept(c).get("on") is True
    now_on = s.get("on") is True
    kept = {"on": now_on, "by": s.get("by"), "at": _when(s.get("at"))}
    if s.get("why") and not now_on:
        kept["why"] = str(s["why"])
    c.setdefault("facts", {})[FACT] = kept
    return was != now_on


def refresh(claims: dict, reader: Reader, now: datetime) -> list[dict]:
    """Reads the switch of every claim in `claims` ({claim id: claim}) and remembers it. Returns one event per
    claim whose switch changed, for the harness's event log."""
    states = read(reader, claims.keys())
    events = []
    for cid, c in claims.items():
        s = states[key_of(cid)]
        if remember(c, s):
            events.append({"at": now.isoformat(), "kind": f"{FACT}_{'on' if s['on'] else 'off'}", "claim": cid,
                           "by": s.get("by"), **({"why": s["why"]} if s.get("why") else {})})
    return events


def is_on(c: dict, cfg: dict | None) -> bool:
    """May the agents be given work for this claim? Yes when the switch isn't required, or it is exactly on."""
    if not required(cfg):
        return True
    return _kept(c).get("on") is True
