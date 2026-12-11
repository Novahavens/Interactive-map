#!/usr/bin/env python3
"""One made-up claim, walked through every store, printed as JSON: the row each store writes to agent_state for
the map, the claim's comms log, and who works it.

    python3 tests/db/cockpit_fixture.py [inbox-rows.json]

tests/db/cockpit_contract.test.mjs runs this and hands what it prints to the map's own SQL (map_agent_cockpit and
map_agent_state) on an in-memory Postgres. The rows come from the agent's real code at test time, so what the
agent writes and what the map reads cannot drift apart. tests/test_projection.py uses the same walk.

With a file of inbox rows (a list, as the map's map_agent_event writes them) the rows are applied in every store
after the walk, the way each store takes its inbox.

The stores: `file` (LocalStore), `supabase` (SupabaseStore on a stand-in for REST that keeps rows in memory) and
`runtime` (the LangGraph runtime on a temporary SQLite file; left out when LangGraph is not installed).

Everything here is made up: the claim, the homes, the people, the numbers. Every live switch is off, nothing is
sent, and nothing is written outside a temporary folder.
"""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib"))
from nearsite_core import approvals as A, config, harness as H, messages  # noqa: E402

T0 = datetime(2026, 11, 26, 18, tzinfo=timezone.utc)
KEY = "nearsite:90003"                 # the claim's one id; the map knows it as a Monday item
SEARCHER, LEAD, LANDLORD, EMAIL = "Sam Example", "Lee Example", "Pat Example", "pat@example.invalid"
ADDRESS = "123 Example Pine Ct, Exampleburg, TX 77991"
NUMBERS = ["+15550100000", "+15550100001", "+15550100002"]   # example numbers; never real ones
OFF: dict = {}                         # the environment lock is off: nothing here can read as sent by the agent
TICK = {"type": "tick"}


def at(m: int) -> datetime:
    return T0 + timedelta(minutes=m)


def iso(m: int) -> str:
    return at(m).isoformat()


def cfg() -> dict:
    """The committed example config, never a private overlay. The example pricing mark is taken off so the walk
    can be made; every live switch stays off, and a person still has to turn on Search furnished homes."""
    c = config.load(config.CONFIG_PATH)
    c["pricing"].pop("_example", None)
    return c


def record() -> dict:
    fx = json.loads((ROOT / "fixtures" / "claims.json").read_text())
    claim = next(c for c in fx["claims"] if c["nearsite_claim_id"] == "90003")
    return {k: v for k, v in claim.items() if k not in ("internal_homes", "external_homes")}


def homes() -> list[dict]:
    """Ours first, then listing sites. What each is for is said beside it. Each also carries what the sourcing
    agent reports for a scored home (its score, its size, how far it is, the owner's rent, pets, availability),
    so the row has something to show beside the home's name."""
    base = {"bedrooms": 2, "bathrooms": 2, "owner_monthly": 2000, "pets_ok": True, "availability": ""}
    rows = [
        {"home_key": "ours-1", "source": "internal", "distance_mi": 3.2, "landlord_phone": NUMBERS[0],                # texted; the landlord answers with a number
         "score": 88, "bedrooms": 3},
        {"home_key": "ours-2", "source": "internal", "distance_mi": 5.6, "score": 79},                                # nobody picks it: the cockpit leaves it out
        {"home_key": "ff-1", "source": "furnished_finder", "distance_mi": 4.1, "title": "Example cottage near the school",
         "listing_url": "https://www.furnishedfinder.com/property/000001_1",                                          # no number: a site message, not sent yet
         "score": 91.5, "bathrooms": 1.5, "owner_monthly": 2150, "availability": "Available now"},
        {"home_key": "ff-2", "source": "furnished_finder", "distance_mi": 4.4, "title": "Example duplex",
         "listing_url": "https://www.furnishedfinder.com/property/000002_1", "listing_phone": NUMBERS[1],             # the listing shows a number: a text
         "score": 84, "available_from": "2026-12-01", "available_to": "2027-03-31"},
        {"home_key": "zl-1", "source": "zillow", "distance_mi": 6.0, "title": "Example bungalow",
         "listing_url": "https://www.zillow.com/homedetails/000003_zpid/",                                            # no number: a person sends the site message
         "score": 84, "pets_ok": None},                                                                               # ties with ff-2; pets are not known
        {"home_key": "other-1", "source": "airbnb", "distance_mi": 7.5, "title": "Example loft",
         "listing_url": "https://example.invalid/listing/4",                                                          # another site; a lookup finds a number
         "score": 95, "blockers": ["a made-up reason against it"], "pets_ok": False},                                 # the top score, ranked last: something is against it
        {"home_key": "no-1", "source": "zillow", "distance_mi": 9.9, "title": "Example flat",
         "listing_url": "https://www.zillow.com/homedetails/000005_zpid/"},                                           # a person says no: left out; it was never scored
    ]
    return [{**base, "home_id": h["home_key"], **h} for h in rows]


PICKS = [("ours-1", "accept"), ("ff-1", "accept"), ("ff-2", "accept"), ("zl-1", "accept"), ("other-1", "accept"), ("no-1", "decline")]


def steps(c: dict) -> list[tuple[int, dict]]:
    """The walk: (minute, event). The same list is played into every store."""
    approver = A.required(c)[0]
    return [
        (0, {"type": "searcher", "searcher": SEARCHER, "by": LEAD}),
        (0, {"type": "search_switch", "on": True, "by": SEARCHER, "at": iso(0)}),
        (1, {"type": "homes_scored", "homes": homes()}),
        *[(2, {"type": "human_pick", "home": hk, "decision": d, "by": SEARCHER}) for hk, d in PICKS],
        (3, TICK),
        (4, {"type": "phone_lookup", "home": "ff-1", "at": iso(4)}),                              # nothing found
        (4, {"type": "phone_lookup", "home": "other-1", "phone": NUMBERS[2], "at": iso(4)}),
        (5, {"type": "person_action", "home": "zl-1", "action": "site_message_sent", "by": SEARCHER, "inbox_id": 1, "acted_at": iso(5)}),
        (6, TICK),
        (7, {"type": "outreach_sent", "home": "ours-1", "at": iso(7), "text": "Hello, is the home free for these dates?"}),
        (8, TICK),
        (9, {"type": "landlord_message", "home": "ours-1", "text": "Yes, it is free. Call me any time.", "at": iso(9)}),
        (10, {"type": "landlord_reply", "home": "ours-1", "available": True, "landlord_name": LANDLORD, "address": ADDRESS,
              "landlord_phone": NUMBERS[0], "landlord_email": EMAIL, "call_consent": True, "at": iso(10)}),
        (11, TICK),
        (12, {"type": "approvals", "approvals": {approver: "hold"}, "batch_id": "b1", "acted_at": iso(12)}),
        (13, TICK),
    ]


AFTER = 20   # the minute inbox rows are handled at


class Rest:
    """A stand-in for Supabase REST: keeps the rows it is given, in memory. Nothing leaves the process.
    `switch_on` names who turned on Search furnished homes for the claim in the map's table (the store reads it)."""
    KEYS = {"agent_state": "claim_id", "agent_work": "id", "agent_assignments": "claim_id"}   # each table's own key

    def __init__(self, switch_on: str | None = SEARCHER):
        self.tables: dict = {"agent_state": {}, "agent_work": {}, "agent_events": [], "agent_comms": [], "agent_assignments": {}, "claim_search_switch": []}
        self.calls: list = []
        if switch_on:
            self.tables["claim_search_switch"].append({"claim_id": KEY, "is_on": True, "turned_on_by": switch_on, "turned_on_at": iso(0),
                                                       "turned_off_by": None, "turned_off_at": None, "updated_at": iso(0)})

    def __call__(self, method: str, path: str, body):
        table = path.split("/rest/v1/")[1].split("?")[0]
        self.calls.append((method, table))
        t = self.tables.setdefault(table, [])
        if method == "GET":
            if table == "agent_comms":
                return [{"key": r["key"]} for r in t]
            if table == "agent_state":
                rows = [{"claim_id": k, "state": v["state"]} for k, v in t.items()]
                return [r for r in rows if r["claim_id"] == H.META] if f"claim_id=eq.{H.META}" in path else rows
            if table == "agent_work":
                return [{"id": k, "item": v["item"]} for k, v in t.items() if v["status"] in ("queued", "held_switch_off", "in_progress")]
            return json.loads(json.dumps(t)) if isinstance(t, list) else []
        for row in body:
            row = json.loads(json.dumps(row))   # a copy, as a database keeps one
            if table in self.KEYS:
                t[row[self.KEYS[table]]] = row
            else:
                t.append(row)
        return []


def _marks(out: dict, marks: dict) -> dict:
    return {**out, "errors": {str(k): v for k, v in marks.items() if v}}


def harness_walk(store, c: dict, inbox: list | None) -> dict | None:
    """Plays the walk into a harness store (file or Supabase). Returns what the inbox rows did, if any were given."""
    H.ingest(store, {"type": "claim_new", "claim_record": record()}, at(0), c, OFF)
    for m, ev in steps(c):
        if ev is TICK:
            H.tick(store, c, at(m), env=OFF)
        else:
            H.ingest(store, {**ev, "claim": KEY}, at(m), c, OFF)
    if not inbox:
        return None
    marks: dict = {}
    return _marks(H.consume_inbox(store, inbox, lambda i, e: marks.__setitem__(i, e), at(AFTER), c, OFF), marks)


def file_store(folder: Path, c: dict, inbox: list | None = None) -> dict:
    store = H.LocalStore(folder)
    took = harness_walk(store, c, inbox)
    row = next(r for r in H.state_rows(store.load(), c) if r["claim_id"] == KEY)
    return {"row": row, "comms": store.comms(KEY), "assignment": store.assignments().get(KEY), "inbox": took, "store": store}


def writing_store(rest: Rest, c: dict) -> H.SupabaseStore:
    """A Supabase store that may write: to this stand-in, and to nothing else."""
    writes_on = json.loads(json.dumps(c))   # a copy: the config the walk itself uses keeps every switch off
    writes_on["live"].update(master=True, supabase_writes=True)
    return H.SupabaseStore(rest, writes_on, env={"NEARSITE_AGENT_LIVE": "1"})


def supabase_store(c: dict, inbox: list | None = None, rest: Rest | None = None) -> dict:
    rest = rest or Rest()
    store = writing_store(rest, c)
    took = harness_walk(store, c, inbox)
    return {"row": rest.tables["agent_state"][KEY], "comms": [r for r in rest.tables["agent_comms"] if r["claim_id"] == KEY],
            "assignment": rest.tables["agent_assignments"].get(KEY), "inbox": took, "store": store, "rest": rest}


def runtime_store(path: Path, c: dict, inbox: list | None = None) -> dict | None:
    try:
        from nearsite_core import runtime as R
    except ImportError:
        return None   # LangGraph is not installed here: the other two stores still show what is written
    seen: dict = {}
    rt, ob, _ = R.local(str(path), c, OFF)
    rt.project = lambda key, proj: seen.__setitem__(key, proj)   # what router.pg_projector is handed
    rt.start(record(), T0)
    for m, ev in steps(c):
        if ev is TICK:
            rt.sweep([KEY], at(m))
        else:
            rt.send(KEY, {**ev, "now": iso(m)})
    took = None
    if inbox:
        marks: dict = {}
        took = _marks(R.consume_inbox(rt, inbox, lambda i, e: marks.__setitem__(i, e), at(AFTER)), marks)
    proj = seen[KEY]
    # The row router.pg_projector writes: the key, the stage, the projection and its graph version.
    return {"row": {"claim_id": KEY, "stage": proj["stage"], "state": proj, "graph_version": proj["graph_version"]},
            "comms": ob.comms(KEY), "assignment": ob.assignments().get(KEY), "inbox": took, "runtime": rt, "outbox": ob}


def build(folder: Path, inbox: list | None = None) -> dict:
    c = cfg()
    stores = {"file": file_store(folder / "file", c, inbox), "supabase": supabase_store(c, inbox),
              "runtime": runtime_store(folder / "runtime.db", c, inbox)}
    keep = ("row", "comms", "assignment", "inbox")
    return {"claim_id": KEY, "approver": A.required(c)[0], "searcher": SEARCHER, "numbers": NUMBERS, "landlord": [LANDLORD, EMAIL],
            "draft": messages.in_app_draft(record(), {}, c),   # the first message, written without the code under test
            "stores": {name: ({k: s[k] for k in keep} if s else None) for name, s in stores.items()}}


def main(argv: list[str]) -> int:
    inbox = json.loads(Path(argv[0]).read_text()) if argv else None
    with tempfile.TemporaryDirectory() as td:
        print(json.dumps(build(Path(td), inbox), default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
