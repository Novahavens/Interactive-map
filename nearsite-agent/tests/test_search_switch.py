"""The "Search furnished homes" switch: nothing is searched and no landlord is contacted for a claim until a
person turns it on in the map; on, the claim runs to the approval step; off again, it pauses; unreadable is off."""
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import live_gate as G
from nearsite_core import config as CFG, harness as H, runtime as R, search_switch as SW
from test_harness import _walk_to_called
from test_runtime import homes, rec, walk_to_ready

T0 = datetime(2026, 11, 26, 18, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
ON = {"NEARSITE_AGENT_LIVE": "1"}
KEY = "nearsite:90003"


def at(m):
    return T0 + timedelta(minutes=m)


def iso(m):
    return at(m).isoformat()


def live(cfg, *switches):
    c = json.loads(json.dumps(cfg))
    c["live"]["master"] = True
    for s in switches:
        c["live"][s] = True
    return c


def turn(on, by="Dana", m=0):
    return {"type": "search_switch", "on": on, "by": by, "at": iso(m)}


def row(on=True, claim_id=KEY, **over):
    return {"claim_id": claim_id, "is_on": on, "turned_on_by": "Dana", "turned_on_at": iso(0), "turned_off_by": None,
            "turned_off_at": None, "updated_at": iso(0), **over}


class Table:
    """Stands in for claim_search_switch: what a reader would find, and what it was asked."""

    def __init__(self, *rows):
        self.rows, self.asked, self.broken = {r["claim_id"]: r for r in rows}, [], None

    def __call__(self, keys):
        self.asked.append(list(keys))
        if self.broken:
            raise self.broken
        return [self.rows[k] for k in keys if k in self.rows]

    def set(self, on, claim_id=KEY, by="Dana"):
        self.rows[claim_id] = row(on, claim_id, turned_off_by=None if on else by)


@pytest.fixture
def store(tmp_path):
    return H.LocalStore(tmp_path / "st")


def new_claim(store, claims, cid="90003"):
    H.ingest(store, {"type": "claim_new", "claim_record": rec(claims, cid)}, at(0))


def work(store, kind):
    return [w for w in store.load()["work"].values() if w["kind"] == kind]


def claim(store, cid="90003"):
    return store.load()["claims"][H.claim_key(cid)]   # every store keeps a claim under its one id


# ================================================================ the rule itself
def test_the_committed_config_requires_the_switch():
    assert CFG.load(CFG.CONFIG_PATH)["require_search_switch"] is True


def test_required_unless_the_config_says_exactly_false():
    assert SW.required({}) and SW.required(None) and SW.required({"require_search_switch": True})
    for odd in ("false", 0, None, "no", []):
        assert SW.required({"require_search_switch": odd}), odd   # only the boolean false turns it off
    assert not SW.required({"require_search_switch": False})


def test_on_only_when_the_last_read_says_exactly_true(switch_cfg):
    assert not SW.is_on({}, switch_cfg) and not SW.is_on({"facts": {}}, switch_cfg)
    for odd in ("true", 1, "on", "t", None, {"on": True}):
        assert not SW.is_on({"facts": {"search_switch": {"on": odd}}}, switch_cfg), odd
    for odd in ({"facts": {"search_switch": "on"}}, {"facts": {"search_switch": True}}, {"facts": "on"}, {"facts": None}, None, "on"):
        assert not SW.is_on(odd, switch_cfg), odd              # a state that isn't shaped right is off, never an error
    assert SW.is_on({"facts": {"search_switch": {"on": True}}}, switch_cfg)
    assert SW.is_on({}, {"require_search_switch": False})


def test_a_row_reads_strictly_and_no_row_is_off():
    assert SW.state_of(row()) == {"on": True, "by": "Dana", "at": iso(0)}
    assert SW.state_of(row(False, turned_off_by="Theo", turned_off_at=at(9))) == {"on": False, "by": "Theo", "at": iso(9)}
    for odd in (None, "on", 1, [row()], {"is_on": "true"}, {"is_on": 1}, {"on": True}, {}):
        assert SW.state_of(odd)["on"] is False, odd


def test_read_is_off_for_missing_rows_and_for_everything_when_the_read_fails():
    t = Table(row(), row(False, "nearsite:90002"))
    assert SW.read(t, ["90003", "nearsite:90002", "monday:7"]) == {
        KEY: {"on": True, "by": "Dana", "at": iso(0)}, "nearsite:90002": {"on": False, "by": None, "at": None},
        "monday:7": {"on": False, "by": None, "at": None}}
    assert t.asked == [[KEY, "nearsite:90002", "monday:7"]]          # a bare id is a Nearsite request
    assert SW.read(t, []) == {} and len(t.asked) == 1                # nothing to ask
    for broken in (RuntimeError("connection lost"), KeyError("claim_id"), TimeoutError()):
        t.broken = broken
        out = SW.read(t, ["90003"])
        assert out[KEY]["on"] is False and "could not be read" in out[KEY]["why"]
    assert SW.read(lambda keys: None, ["90003"])[KEY]["on"] is False
    assert SW.read(lambda keys: [{"no_claim_id": 1}], ["90003"])[KEY]["on"] is False   # rows it can't place: off
    assert SW.read(lambda keys: "rows", ["90003"])[KEY]["on"] is False


def test_the_table_key_is_the_runtime_claim_key():
    for cid in ("90003", "nearsite:90003", "monday:1234567890", 90003):
        assert SW.key_of(cid) == R.claim_key(cid)


# ================================================================ off blocks sourcing
def test_off_blocks_sourcing(store, claims, switch_cfg):
    new_claim(store, claims)
    for m in (1, 2, 3):
        H.tick(store, switch_cfg, at(m), env={})
    c, w = claim(store), work(store, "source_homes")
    assert c["stage"] == "new" and c["hold"] == "waiting_for_switch"
    assert c["waiting_on"] == "someone to turn on Search furnished homes in the map"
    assert len(w) == 1 and w[0]["status"] == "held_switch_off" and w[0]["held_by"] == "search_switch"
    assert not [x for x in store.load()["work"].values() if x["status"] in ("queued", "in_progress")]
    assert [e["kind"] for e in store.events() if e["kind"].startswith("work_")] == ["work_waiting_for_switch"]   # said once
    assert H.explain(store, "90003")["hold"] == "waiting_for_switch"
    assert H.summary(store.load())["claims"]["nearsite:90003"]["hold"] == "waiting_for_switch"


def test_off_blocks_everything_even_with_every_live_switch_on(store, claims, live_cfg):
    cfg = {**live_cfg, "require_search_switch": True}
    new_claim(store, claims)
    hs = homes(claims)
    H.ingest(store, {"type": "homes_scored", "claim": "90003", "homes": hs}, at(1))   # homes turned up some other way
    H.ingest(store, {"type": "human_pick", "claim": "90003", "home": hs[0]["home_key"], "decision": "accept"}, at(2))
    H.tick(store, cfg, at(3), env=ON)
    st = store.load()
    assert st["work"] and all(w["status"] == "held_switch_off" and w["held_by"] == "search_switch" for w in st["work"].values())
    assert "waiting for someone to turn on Search furnished homes" in st["claims"]["nearsite:90003"]["homes"][hs[0]["home_key"]]["waiting_on"]
    assert st["claims"]["nearsite:90003"]["hold"] == "waiting_for_switch"


def test_turning_it_on_starts_the_search_and_says_who(store, claims, switch_cfg):
    new_claim(store, claims)
    H.tick(store, switch_cfg, at(1), env={})
    H.ingest(store, {**turn(True, "Dana Whitfield", 2), "claim": "90003"}, at(2))
    H.tick(store, switch_cfg, at(3), env={})
    c, w = claim(store), work(store, "source_homes")
    assert "hold" not in c and c["waiting_on"] == "no homes scored yet"
    assert c["facts"]["search_switch"] == {"on": True, "by": "Dana Whitfield", "at": iso(2)}
    assert len(w) == 1 and w[0]["status"] == "queued" and "held_by" not in w[0]   # reading needs no live switch


def test_not_required_runs_as_before(store, claims, cfg):
    new_claim(store, claims)
    H.tick(store, cfg, at(1), env={})
    assert work(store, "source_homes")[0]["status"] == "queued" and "hold" not in claim(store)


# ================================================================ on runs to the approval step
def test_on_runs_to_the_approval_step_and_stops_there(store, claims, fx, switch_cfg):
    new_claim(store, claims)
    H.ingest(store, {**turn(True), "claim": "90003"}, at(0))
    hs = [dict(h, home_key=h["home_id"]) for h in claims["90003"]["internal_homes"][:3]]
    hs[0]["landlord_phone"] = "+15550100000"
    H.ingest(store, {"type": "homes_scored", "claim": "90003", "homes": hs}, at(1))
    hk = _walk_to_called(store, [h["home_key"] for h in hs], fx, switch_cfg)
    H.tick(store, switch_cfg, at(7), env={})
    c = claim(store)
    assert c["stage"] == "ready" and c["homes"][hk]["status"] == "ready" and "hold" not in c
    assert "Submit" in c["waiting_on"]                       # it waits for people here; nothing is submitted
    assert not work(store, "submit_claim")
    assert all(w.get("held_by") != "search_switch" for w in store.load()["work"].values())


def test_runtime_on_runs_to_the_approval_step(tmp_path, claims, fx, switch_cfg):
    t = Table(row())
    r, ob, dq = R.local(str(tmp_path / "rt.db"), switch_cfg, {}, switches=t)
    k, s = walk_to_ready(r, claims, fx)
    assert s["stage"] == "ready" and s["paused"] and s["hold"] is None
    assert "Submit" in s["waiting_for"]["waiting_on"]
    assert not any(":submit_claim:" in w for w in s["work"])
    assert [d["kind"] for d in dq.sent] == ["source_homes"]   # texts and calls are still held by their own live switches


# ================================================================ off mid-way pauses
def test_off_midway_holds_the_next_step_and_on_releases_it(store, claims, switch_cfg):
    cfg = live(switch_cfg, "quo_texts", "quo_calls")
    new_claim(store, claims)
    H.ingest(store, {**turn(True), "claim": "90003"}, at(0))
    hs = homes(claims)
    k = hs[0]["home_key"]
    H.ingest(store, {"type": "homes_scored", "claim": "90003", "homes": hs}, at(1))
    H.ingest(store, {"type": "human_pick", "claim": "90003", "home": k, "decision": "accept"}, at(2))
    H.tick(store, cfg, at(3), env=ON)
    assert work(store, "send_outreach")[0]["status"] == "queued"

    H.ingest(store, {**turn(False, "Theo", 4), "claim": "90003"}, at(4))          # a person pauses the claim
    H.tick(store, cfg, at(5), env=ON)
    w = work(store, "send_outreach")[0]
    assert (w["status"], w["held_by"]) == ("held_switch_off", "search_switch")
    c = claim(store)
    assert c["hold"] == "waiting_for_switch" and c["stage"] == "outreach"
    assert c["facts"]["search_switch"] == {"on": False, "by": "Theo", "at": iso(4)}

    # The landlord says yes to a call while it is paused: the answer is kept, the call is not placed.
    H.ingest(store, {"type": "outreach_sent", "claim": "90003", "home": k, "at": iso(6)}, at(6))
    H.ingest(store, {"type": "landlord_reply", "claim": "90003", "home": k, "available": True, "landlord_name": "A", "address": "1 Main St",
                     "landlord_phone": "+15550100000", "call_consent": True}, at(7))
    H.tick(store, cfg, at(8), env=ON)
    call = work(store, "place_call")
    assert claim(store)["homes"][k]["status"] == "ok_to_call"
    assert len(call) == 1 and (call[0]["status"], call[0]["held_by"]) == ("held_switch_off", "search_switch")

    H.ingest(store, {**turn(True, "Dana", 9), "claim": "90003"}, at(9))            # and turns it back on
    H.tick(store, cfg, at(10), env=ON)
    call = work(store, "place_call")
    assert len(call) == 1 and call[0]["status"] == "queued" and "held_by" not in call[0]
    assert "hold" not in claim(store)


def test_off_holds_the_follow_up_and_a_landlords_stop_is_still_honoured(store, claims, switch_cfg):
    cfg = live(switch_cfg, "quo_texts")
    new_claim(store, claims)
    H.ingest(store, {**turn(True), "claim": "90003"}, at(0))
    hs = homes(claims)
    k = hs[0]["home_key"]
    H.ingest(store, {"type": "homes_scored", "claim": "90003", "homes": hs}, at(1))
    H.ingest(store, {"type": "human_pick", "claim": "90003", "home": k, "decision": "accept"}, at(2))
    H.ingest(store, {"type": "outreach_sent", "claim": "90003", "home": k, "at": iso(3)}, at(3))
    H.tick(store, cfg, at(4), env=ON)
    H.ingest(store, {**turn(False), "claim": "90003"}, at(5))
    H.tick(store, cfg, at(60 * 25), env=ON)                    # the follow-up is due, the switch is off
    fu = work(store, "send_follow_up")
    assert len(fu) == 1 and fu[0]["held_by"] == "search_switch" and fu[0]["status"] == "held_switch_off"
    H.ingest(store, {"type": "landlord_message", "claim": "90003", "home": k, "text": "STOP"}, at(60 * 26))
    H.tick(store, cfg, at(60 * 26 + 1), env=ON)
    assert claim(store)["homes"][k]["status"] == "dropped"     # pausing never keeps a landlord on the list


def test_off_holds_the_submission_too(store, claims, fx, switch_cfg):
    cfg = live(switch_cfg, "nearsite_writes")
    cfg["nearsite"]["proposal_contact"] = {"name": "Test", "phone": "000"}
    new_claim(store, claims)
    H.ingest(store, {**turn(True), "claim": "90003"}, at(0))
    hs = [dict(h, home_key=h["home_id"]) for h in claims["90003"]["internal_homes"][:3]]
    hs[0]["landlord_phone"] = "+15550100000"
    H.ingest(store, {"type": "homes_scored", "claim": "90003", "homes": hs}, at(1))
    _walk_to_called(store, [h["home_key"] for h in hs], fx, cfg)
    H.tick(store, cfg, at(7), env=ON)
    H.ingest(store, {**turn(False), "claim": "90003"}, at(8))
    H.ingest(store, {"type": "submit_pressed", "claim": "90003"}, at(8))
    H.ingest(store, {"type": "approvals", "claim": "90003", "approvals": {p: "approved" for p in cfg["approvals"]["nearsite_required"]}}, at(8))
    H.tick(store, cfg, at(9), env=ON)
    sub = work(store, "submit_claim")
    assert len(sub) == 1 and (sub[0]["status"], sub[0]["held_by"]) == ("held_switch_off", "search_switch")
    H.ingest(store, {**turn(True), "claim": "90003"}, at(10))
    H.tick(store, cfg, at(11), env=ON)
    assert work(store, "submit_claim")[0]["status"] == "queued"


def test_runtime_off_midway_pauses_before_the_next_outward_step(tmp_path, claims, switch_cfg):
    t = Table(row())
    r, ob, dq = R.local(str(tmp_path / "rt.db"), live(switch_cfg, "quo_texts", "quo_calls"), ON, switches=t)
    hs = homes(claims)
    k = hs[0]["home_key"]
    r.start(rec(claims), T0)
    r.send("90003", {"type": "homes_scored", "homes": hs, "now": iso(1)})
    r.send("90003", {"type": "human_pick", "home": k, "decision": "accept", "now": iso(2)})
    assert [d["kind"] for d in dq.sent] == ["source_homes", "send_outreach"]
    r.send("90003", {"type": "outreach_sent", "home": k, "at": iso(3), "now": iso(3)})

    t.set(False, by="Theo")                                   # a person turns it off in the map
    s = r.send("90003", {"type": "landlord_reply", "home": k, "available": True, "landlord_name": "A", "address": "1 Main St",
                         "landlord_phone": "+15550100000", "call_consent": True, "now": iso(4)})
    assert s["hold"] == "waiting_for_switch" and s["waiting_for"]["hold"] == "waiting_for_switch"
    assert s["waiting_for"]["waiting_on"] == "someone to turn on Search furnished homes in the map"
    call = [w for w in s["work"] if ":place_call:" in w]
    assert len(call) == 1 and s["work"][call[0]] == "held_switch_off" and call[0] in s["waiting_for"]["held"]
    assert [d["kind"] for d in dq.sent] == ["source_homes", "send_outreach"]      # the call was never handed out
    for m in (5, 6):
        r.sweep(["90003"], at(m))
    assert [d["kind"] for d in dq.sent] == ["source_homes", "send_outreach"]

    t.set(True)
    assert r.sweep(["90003"], at(7)) == {"90003": "verifying"}
    assert [d["kind"] for d in dq.sent] == ["source_homes", "send_outreach", "place_call"]
    r.sweep(["90003"], at(8))
    assert sum(1 for d in dq.sent if d["kind"] == "place_call") == 1 and r.status("90003")["hold"] is None


# ================================================================ unreadable blocks
def test_unreadable_state_blocks(tmp_path, claims, switch_cfg):
    t = Table(row())
    t.broken = RuntimeError("relation claim_search_switch does not exist")      # the migration is not applied yet
    r, ob, dq = R.local(str(tmp_path / "rt.db"), live(switch_cfg, "quo_texts", "quo_calls"), ON, switches=t)
    s = r.start(rec(claims), T0)
    assert s["stage"] == "new" and s["hold"] == "waiting_for_switch" and dq.sent == []
    assert s["work"] == {"nearsite:90003:-:source_homes:0": "held_switch_off"}
    for m in (1, 2):
        r.sweep(["90003"], at(m))
    assert dq.sent == [] and r.status("90003")["stage"] == "new"
    fact = r.app.get_state(r.config("90003")).values["c"]["facts"]["search_switch"]
    assert fact["on"] is False and "could not be read" in fact["why"]

    t.broken = None                                            # readable again, and on
    r.sweep(["90003"], at(3))
    assert [d["kind"] for d in dq.sent] == ["source_homes"] and r.status("90003")["hold"] is None

    t.broken = TimeoutError()                                  # and it fails closed again the moment it can't be read
    hs = homes(claims)
    r.send("90003", {"type": "homes_scored", "homes": hs, "now": iso(4)})
    s = r.send("90003", {"type": "human_pick", "home": hs[0]["home_key"], "decision": "accept", "now": iso(5)})
    assert s["hold"] == "waiting_for_switch" and [d["kind"] for d in dq.sent] == ["source_homes"]


def test_tick_reads_the_switch_and_fails_closed(store, claims, switch_cfg):
    t = Table()
    new_claim(store, claims)
    H.tick(store, switch_cfg, at(1), env={}, switch_reader=t)
    assert t.asked == [[KEY]] and claim(store)["hold"] == "waiting_for_switch"      # no row: off
    t.set(True)
    H.tick(store, switch_cfg, at(2), env={}, switch_reader=t)
    assert "hold" not in claim(store) and work(store, "source_homes")[0]["status"] == "queued"
    t.broken = OSError("network")
    H.tick(store, switch_cfg, at(3), env={}, switch_reader=t)
    c = claim(store)
    assert c["hold"] == "waiting_for_switch" and work(store, "source_homes")[0]["held_by"] == "search_switch"
    assert "could not be read" in c["facts"]["search_switch"]["why"]
    kinds = [e["kind"] for e in store.events() if e["kind"].startswith("search_switch")]
    assert kinds == ["search_switch_on", "search_switch_off"]                       # each change is in the event log


def test_runtime_reads_at_start_and_at_every_resume_and_the_table_has_the_last_word(tmp_path, claims, switch_cfg):
    t = Table(row())                                           # turned on before the agent first saw the claim
    r, ob, dq = R.local(str(tmp_path / "rt.db"), switch_cfg, {}, switches=t)
    s = r.start(rec(claims), T0)
    assert s["hold"] is None and [d["kind"] for d in dq.sent] == ["source_homes"]
    assert t.asked == [[KEY]]
    r.sweep(["90003"], at(1))
    assert t.asked == [[KEY], [KEY]]                           # one read per sweep, for every claim swept
    # An event that claims the switch is on cannot outvote the table.
    t.set(False)
    s = r.send("90003", {**turn(True, "the agent"), "now": iso(2)})
    assert s["hold"] == "waiting_for_switch"
    assert r.app.get_state(r.config("90003")).values["c"]["facts"]["search_switch"]["on"] is False


def test_runtime_without_a_reader_waits_for_the_event(tmp_path, claims, switch_cfg):
    r, ob, dq = R.local(str(tmp_path / "rt.db"), switch_cfg, {})
    seen = {}
    r.project = lambda key, proj: seen.__setitem__(key, proj)
    s = r.start(rec(claims), T0)
    assert s["hold"] == "waiting_for_switch" and dq.sent == []
    assert seen[KEY]["hold"] == "waiting_for_switch" and seen[KEY]["held"] == ["nearsite:90003:-:source_homes:0"]   # what the map reads
    s = r.send("90003", {**turn(True), "now": iso(1)})
    assert s["hold"] is None and [d["kind"] for d in dq.sent] == ["source_homes"] and seen[KEY]["hold"] is None
    assert r.explain("90003")["hold"] is None


def test_the_reader_is_not_asked_when_the_switch_is_not_required(tmp_path, claims, cfg):
    t = Table()
    r, ob, dq = R.local(str(tmp_path / "rt.db"), cfg, {}, switches=t)
    r.start(rec(claims), T0)
    r.sweep(["90003"], at(1))
    assert t.asked == [] and [d["kind"] for d in dq.sent] == ["source_homes"]


# ================================================================ the readers
class FakeCursor:
    def __init__(self, conn):
        self.conn, self.description = conn, [type("Col", (), {"name": n})() for n in SW.COLUMNS.split(",")]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params):
        self.conn.ran.append((sql, params))
        if self.conn.fail:
            raise RuntimeError("relation does not exist")

    def fetchall(self):
        return self.conn.rows


class FakeConn:
    def __init__(self, rows, autocommit=False, fail=False):
        self.rows, self.autocommit, self.fail, self.ran, self.rollbacks = rows, autocommit, fail, [], 0

    def cursor(self):
        return FakeCursor(self)

    def rollback(self):
        self.rollbacks += 1


def test_pg_reader_only_reads_and_leaves_no_transaction_open():
    as_tuple = tuple(row()[c] for c in SW.COLUMNS.split(","))
    conn = FakeConn([as_tuple, row(False, "monday:7")])                 # tuple rows and dict rows both read
    out = SW.read(SW.pg_reader(conn), ["90003", "monday:7"])
    assert out[KEY]["on"] is True and out["monday:7"]["on"] is False
    assert conn.ran == [(SW.READ_SQL, ([KEY, "monday:7"],))] and conn.rollbacks == 1
    assert SW.READ_SQL.lower().startswith("select ") and not re.search(r"\b(insert|update|delete|set)\b", SW.READ_SQL, re.I)
    broken = FakeConn([], fail=True)
    assert SW.read(SW.pg_reader(broken), ["90003"])[KEY]["on"] is False and broken.rollbacks == 1   # the next read starts clean
    auto = FakeConn([row()], autocommit=True)
    SW.read(SW.pg_reader(auto), ["90003"])
    assert auto.rollbacks == 0


def test_supabase_store_reads_the_switch_over_rest_and_never_writes_it(claims, switch_cfg):
    calls = []

    def http(method, path, body):
        calls.append((method, path, body))
        return [row()] if "claim_search_switch" in path else []

    st = H.SupabaseStore(http, switch_cfg, env={})                       # every live switch off: reads still work
    assert SW.read(st.search_switches, ["90003", 'monday:7"x'])[KEY]["on"] is True
    method, path, body = calls[-1]
    assert method == "GET" and body is None
    assert path == ("/rest/v1/claim_search_switch?select=claim_id,is_on,turned_on_by,turned_on_at,turned_off_by,turned_off_at,updated_at"
                    "&claim_id=in.(%22nearsite%3A90003%22%2C%22monday%3A7x%22)")
    calls.clear()
    assert len(SW.read(st.search_switches, [f"nearsite:{n}" for n in range(250)])) == 250
    assert [p.count("%22nearsite") for _, p, _ in calls] == [100, 100, 50]     # 100 claims per request
    # A tick on that store reads the switch by itself (and can't save while supabase_writes is off).
    calls.clear()
    with pytest.raises(PermissionError):
        H.tick(st, switch_cfg, at(1), env={})
    assert all(m == "GET" for m, _, _ in calls)


# ================================================================ only a person turns it on
@pytest.mark.parametrize("tool,inp", [
    ("mcp__Supabase__execute_sql", {"query": "insert into claim_search_switch (claim_id, is_on) values ('nearsite:90003', true)"}),
    ("mcp__Supabase__execute_sql", {"query": "update public.claim_search_switch set is_on = true"}),
    ("mcp__Supabase__execute_sql", {"query": "delete from claim_search_switch"}),
    ("mcp__Supabase__execute_sql", {"query": "select public.map_search_switch_set(k, array['1'], true, 'Agent') from (select value k from sync_config) s"}),
    ("mcp__Supabase__execute_sql", {"query": "SELECT MAP_SEARCH_SWITCH_SET('x', '{1}', true, 'a')"}),
    ("Bash", {"command": "curl -X POST https://x.supabase.co/rest/v1/rpc/map_search_switch_set -d '{\"p_on\":true}'"}),
    ("Bash", {"command": "curl -X PATCH 'https://x.supabase.co/rest/v1/claim_search_switch?claim_id=eq.nearsite:90003' -d '{\"is_on\":true}'"}),
    ("Bash", {"command": "psql -c \"update claim_search_switch set is_on = true\""}),
])
def test_the_agent_can_never_flip_the_switch_itself(tool, inp, live_cfg, tmp_path):
    d = G.decide(tool, inp, env=ON, cfg=live_cfg, state_dir=tmp_path)       # every live switch on, and still no
    assert d["decision"] == "deny" and "a person turns Search furnished homes" in d["reason"]


@pytest.mark.parametrize("tool,inp", [
    ("mcp__Supabase__execute_sql", {"query": "select claim_id, is_on from claim_search_switch where claim_id = 'nearsite:90003'"}),
    ("Bash", {"command": "curl 'https://x.supabase.co/rest/v1/claim_search_switch?select=claim_id,is_on'"}),
])
def test_the_agent_may_read_the_switch(tool, inp, cfg, tmp_path):
    assert G.decide(tool, inp, env={}, cfg=cfg, state_dir=tmp_path)["decision"] == "allow"


# ================================================================ on a real Postgres, with the real migration
PG = os.environ.get("NEARSITE_TEST_PG")
STUB = """
do $$ begin create role anon; exception when duplicate_object then null; end $$;
do $$ begin create role authenticated; exception when duplicate_object then null; end $$;
do $$ begin create role service_role; exception when duplicate_object then null; end $$;
drop table if exists public.claim_search_switch cascade;
create table if not exists public.sync_config (key text primary key, value text);
insert into public.sync_config values ('MAP_EDIT_KEY', 'test-map-key') on conflict (key) do update set value = excluded.value;
create or replace function public.listing_edit_key_ok(p_secret text) returns boolean language sql stable security definer set search_path to 'public' as $f$
  select coalesce(p_secret is not null and p_secret = (select value from public.sync_config where key = 'MAP_EDIT_KEY'), false) $f$;
create table if not exists public.nearsite_claims (nearsite_claim_id text primary key, monday_item_id text unique, old_monday_item_id text,
  handoff_state text, handoff_detail jsonb);
create table if not exists public.search_claims (claim_source text not null, claim_ref text not null, board_id text);
insert into public.nearsite_claims values ('90003', '5003', null, null, null) on conflict do nothing;
"""
CLEAN = """
drop function if exists public.map_search_switch_set(text, text[], boolean, text);
drop function if exists public.map_search_switch_get(text, text[]);
drop function if exists public.claim_search_switch_ids(text, text[]);
drop function if exists public.map_claim_refs(text, text);
drop function if exists public.listing_edit_key_ok(text);
drop table if exists public.claim_search_switch, public.nearsite_claims, public.search_claims, public.sync_config;
"""


@pytest.mark.skipif(not PG, reason="set NEARSITE_TEST_PG to a throwaway Postgres to run")
def test_on_real_postgres_the_maps_function_turns_it_on_and_the_agent_reads_it(claims, switch_cfg):
    """The map's migration as written, the map's own function to flip the switch, the agent's reader, the runtime."""
    import psycopg
    refs = re.search(r"create or replace function public\.map_claim_refs[\s\S]*?\n\$\$;", (REPO / "supabase/migrations/20261126_map_agent.sql").read_text()).group(0)
    migration = (REPO / "supabase/migrations/20261202_claim_search_switch.sql").read_text()
    with psycopg.connect(PG, autocommit=True) as c:
        for t in ("checkpoints", "checkpoint_blobs", "checkpoint_writes", "checkpoint_migrations", "agent_outbox"):
            c.execute(f"drop table if exists {t} cascade")
        c.execute(STUB)
        c.execute(refs)
        c.execute(migration)
        try:
            flip = lambda on, by: c.execute("select public.map_search_switch_set('test-map-key', array['5003'], %s, %s)", (on, by)).fetchone()[0]  # noqa: E731
            r, ob, dq = R.postgres(PG, live(switch_cfg, "supabase_writes"), ON)
            assert r.start(rec(claims), T0)["hold"] == "waiting_for_switch" and dq.sent == []     # no row yet: off
            assert flip(True, "Dana Whitfield")["claims"] [0]["on"] is True                        # a person, through the map
            assert SW.read(r.switches, ["90003"])[KEY]["by"] == "Dana Whitfield"
            assert r.sweep(["90003"], at(1)) == {"90003": "new"}
            assert [d["kind"] for d in dq.sent] == ["source_homes"] and r.status("90003")["hold"] is None
            flip(False, "Theo")
            assert r.sweep(["90003"], at(2)) == {"90003": "new"} and r.status("90003")["hold"] == "waiting_for_switch"
            flip(True, "Dana Whitfield")
            c.execute("drop table public.claim_search_switch cascade")                               # the table is gone: off, not an error
            hs = homes(claims)
            r.send("90003", {"type": "homes_scored", "homes": hs, "now": iso(3)})
            s = r.send("90003", {"type": "human_pick", "home": hs[0]["home_key"], "decision": "accept", "now": iso(4)})
            assert s["hold"] == "waiting_for_switch" and [d["kind"] for d in dq.sent] == ["source_homes"]
            assert "could not be read" in r.app.get_state(r.config("90003")).values["c"]["facts"]["search_switch"]["why"]
        finally:
            c.execute(CLEAN)
