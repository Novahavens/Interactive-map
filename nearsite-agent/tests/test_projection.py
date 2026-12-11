"""What the agent writes for the map, and how the map's rows find their claim.

    one id             every store keeps a claim under '<source>:<ref>'; a bare id is a Nearsite request
    old folders        state saved under a bare id is read as it is and written back in the new form
    the short row      what agent_state holds for the map (harness.projection): every field it had, plus what the
                       cockpit reads; built in one place for the file store, the Supabase store and the runtime
    site message       a home that can only be reached through its listing site is shown as `site_message`; the
                       graph has no such node
    no landlord data   the row never holds the landlord's number (only its last four digits), name or email
    the inbox          the router takes a Send all row (person_action site_message_sent) like the other stores

The walk is the one tests/db/cockpit_contract.test.mjs hands to the map's own SQL (tests/db/cockpit_fixture.py).
Everything runs on a temp folder, a local SQLite file or a stand-in: no network and no real database.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from nearsite_core import config
from nearsite_core import graph as G
from nearsite_core import harness as H
from nearsite_core import messages
from nearsite_core import pricing

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "db"))
import cockpit_fixture as FX  # noqa: E402

try:
    from nearsite_core import router as Rt, runtime as R
except ImportError:      # LangGraph is not installed: the runtime's tests are skipped, the others still run
    Rt = R = None
needs_runtime = pytest.mark.skipif(R is None, reason="LangGraph is not installed")

KEY, BARE = FX.KEY, FX.KEY.split(":", 1)[1]
OPEN = ("queued", "held_switch_off", "in_progress")
SEND_ALL = {"id": 9, "claim_id": KEY, "home_key": "ff-1", "type": "person_action", "payload": {"action": "site_message_sent"},
            "created_by": FX.SEARCHER, "created_at": FX.iso(15)}


@pytest.fixture(scope="module")
def c():
    return FX.cfg()


@pytest.fixture(scope="module")
def walked(c, tmp_path_factory):
    """The made-up claim walked through every store, once. Read only: a test that changes a store makes its own."""
    td = tmp_path_factory.mktemp("walk")
    return {"file": FX.file_store(td / "file", c), "supabase": FX.supabase_store(c), "runtime": FX.runtime_store(td / "runtime.db", c)}


def rows(walked):
    return {name: s["row"] for name, s in walked.items() if s}


def old_form(state: dict) -> dict:
    """The same state as it was kept before the one-id rule: the claim and its work under the bare request number."""
    old = json.loads(json.dumps(state))
    old["claims"] = {BARE: old["claims"][KEY]}
    old["work"] = {BARE + wid[len(KEY):]: {**w, "id": BARE + wid[len(KEY):], "claim_id": BARE} for wid, w in old["work"].items()}
    return old


# ================================================================ one id for a claim
def test_a_claim_has_one_id_and_a_bare_id_is_a_nearsite_request():
    assert H.claim_key("90003") == H.claim_key("nearsite:90003") == H.claim_key(90003) == "nearsite:90003"
    assert H.claim_key("monday:7001") == "monday:7001"
    assert H.claim_key({"nearsite_claim_id": "90003"}) == "nearsite:90003"
    assert H.claim_key({"claim_source": "email", "claim_ref": "EX-100", "nearsite_claim_id": "1"}) == "email:EX-100"
    assert H.claim_key({"claim_ref": "EX-100"}) == "nearsite:EX-100"          # no source named: a Nearsite request
    if R is not None:
        assert R.claim_key is H.claim_key and Rt.claim_key is H.claim_key        # one rule, not three


def test_every_store_keeps_the_claim_its_work_its_log_and_its_assignment_under_that_id(walked):
    f = walked["file"]["store"].load()
    assert list(f["claims"]) == [KEY]
    assert f["work"] and all(wid.startswith(KEY + ":") and w["id"] == wid and w["claim_id"] == KEY for wid, w in f["work"].items())
    assert list(walked["file"]["store"].assignments()) == [KEY]

    t = walked["supabase"]["rest"].tables
    assert sorted(t["agent_state"]) == sorted([H.META, H.KEPT + KEY, KEY])
    assert t["agent_work"] and all(wid.startswith(KEY + ":") and w["claim_id"] == KEY and w["item"]["id"] == wid for wid, w in t["agent_work"].items())
    assert list(t["agent_assignments"]) == [KEY]
    assert {e["claim_id"] for e in t["agent_events"] if e["claim_id"]} == {KEY}

    for name, s in walked.items():
        if s:
            assert s["row"]["claim_id"] == KEY and s["assignment"]["claim_id"] == KEY, name
            assert s["comms"] and {r["claim_id"] for r in s["comms"]} == {KEY}, name
            assert all(wid.startswith(KEY + ":") for wid in s["row"]["state"]["held"]), name
    if walked["runtime"]:
        assert all(wid.startswith(KEY + ":") for wid in walked["runtime"]["runtime"].status(BARE)["work"])


def test_a_bare_id_and_the_full_id_find_the_same_claim(c, tmp_path):
    store = FX.file_store(tmp_path / "s", c)["store"]
    for said in (BARE, KEY):
        H.ingest(store, {"type": "call_attempt", "claim": said, "home": "ours-1"}, FX.at(30), c, FX.OFF)
        assert H.explain(store, said)["claim"] == KEY
    state = store.load()
    assert list(state["claims"]) == [KEY] and state["claims"][KEY]["homes"]["ours-1"]["facts"]["call_attempts"] == 2
    assert [r["claim_id"] for r in store.comms(BARE)] == [r["claim_id"] for r in store.comms(KEY)] != []
    # The same request arriving again is the same claim, however its id is written.
    H.ingest(store, {"type": "claim_new", "claim_record": FX.record()}, FX.at(31), c, FX.OFF)
    assert list(store.load()["claims"]) == [KEY]
    with pytest.raises(KeyError, match="unknown claim nearsite:404"):
        H.explain(store, "404")


def test_a_claim_from_another_origin_keeps_its_origin_in_its_id(c, tmp_path):
    store = H.LocalStore(tmp_path / "s")
    rec = {k: v for k, v in FX.record().items() if k != "nearsite_claim_id"} | {"claim_source": "email", "claim_ref": "EX-100", "source": "email"}
    H.ingest(store, {"type": "claim_new", "claim_record": rec}, FX.at(0), c, FX.OFF)
    assert list(store.load()["claims"]) == ["email:EX-100"]
    H.ingest(store, {"type": "searcher", "claim": "email:EX-100", "searcher": FX.SEARCHER, "by": FX.LEAD}, FX.at(0), c, FX.OFF)
    H.tick(store, c, FX.at(1), env=FX.OFF)
    assert store.assignments()["email:EX-100"]["source"] == "email"
    assert [r["claim_id"] for r in H.state_rows(store.load(), c)] == ["email:EX-100"]
    # A bare id is never guessed to be this claim: it means a Nearsite request, and there is none.
    with pytest.raises(KeyError, match="unknown claim nearsite:EX-100"):
        H.ingest(store, {"type": "searcher", "claim": "EX-100", "searcher": "Kim Example", "by": FX.LEAD}, FX.at(2), c, FX.OFF)


def test_a_new_claim_with_no_id_is_refused(c, tmp_path):
    store = H.LocalStore(tmp_path / "s")
    for rec in ({}, {"city": "Exampleburg"}, {"claim_source": "email"}, {"nearsite_claim_id": ""}):
        with pytest.raises(ValueError, match="a new claim needs an id"):
            H.ingest(store, {"type": "claim_new", "claim_record": rec}, FX.at(0), c, FX.OFF)
    assert store.load()["claims"] == {}


def test_an_inbox_row_from_the_map_finds_its_claim_in_the_file_and_supabase_stores(c, tmp_path):
    """The map writes agent_inbox.claim_id = agent_state.claim_id. Both forms of the id reach the claim."""
    for make in (lambda: FX.file_store(tmp_path / "s", c), lambda: FX.supabase_store(c)):
        s = make()
        marks: dict = {}
        out = H.consume_inbox(s["store"], [SEND_ALL, {**SEND_ALL, "id": 10, "claim_id": BARE, "home_key": "ff-2"},
                                           {**SEND_ALL, "id": 11, "claim_id": "nearsite:404"}], marks.__setitem__, FX.at(FX.AFTER), c, FX.OFF)
        assert out == {"applied": 1, "refused": 2}
        assert marks[9] is None and "there is a number for the landlord" in marks[10] and "unknown claim nearsite:404" in marks[11]
        home = s["store"].load()["claims"][KEY]["homes"]["ff-1"]
        assert home["facts"]["site_message_sent"] is True and home["facts"]["site_message_sent_by"] == FX.SEARCHER


def test_a_folder_kept_under_a_bare_id_is_read_as_it_is_and_written_back_under_the_one_id(c, tmp_path):
    store = FX.file_store(tmp_path / "s", c)["store"]
    new, log = store.load(), store.comms()
    store.state_path.write_text(json.dumps(old_form(new)))
    assert list(json.loads(store.state_path.read_text())["claims"]) == [BARE]      # the old form really is on disk
    assert store.load() == new                                                      # read: nothing lost, nothing renamed twice

    marks: dict = {}
    assert H.consume_inbox(store, [SEND_ALL], marks.__setitem__, FX.at(FX.AFTER), c, FX.OFF) == {"applied": 1, "refused": 0}
    on_disk = json.loads(store.state_path.read_text())
    assert list(on_disk["claims"]) == [KEY]                                          # written back in the new form
    assert sorted(on_disk["work"]) == sorted(new["work"])                            # each step once, under the one id
    assert all(w["id"] == wid and w["claim_id"] == KEY for wid, w in on_disk["work"].items())
    H.tick(store, c, FX.at(FX.AFTER + 1), env=FX.OFF)
    assert sorted(store.load()["work"]) == sorted(new["work"])                      # the walk queued nothing a second time
    assert [r["summary"] for r in store.comms()[len(log):]] == ["Site message sent with Send all"]   # and logged nothing twice


def test_a_claim_kept_under_both_forms_gets_one_row_for_the_map(c, tmp_path):
    """State built by hand could hold a claim twice. Nothing is thrown away, and the map still gets one row."""
    store = FX.file_store(tmp_path / "s", c)["store"]
    state = store.load()
    state["claims"][BARE] = json.loads(json.dumps(state["claims"][KEY]))
    assert H._one_id(state) == {} and sorted(state["claims"]) == sorted([BARE, KEY])
    assert [r["claim_id"] for r in H.state_rows(state, c)] == [KEY]


# ================================================================ the Supabase store
def test_supabase_keeps_its_whole_copy_apart_from_the_short_row_the_map_reads(c, walked):
    s = walked["supabase"]
    t = s["rest"].tables["agent_state"]
    assert t[KEY]["state"] == walked["file"]["row"]["state"] and t[KEY]["stage"] == "verifying"
    kept = t[H.KEPT + KEY]
    assert kept["stage"] == "kept" and kept["state"]["claim"]["nearsite_claim_id"] == BARE
    assert kept["state"]["homes"]["ours-1"]["facts"]["landlord_phone"] == FX.NUMBERS[0]   # the store's memory is whole
    # The map's claim lookup gives '<source>:<ref>' for a source it knows, so it cannot be handed the copy.
    assert not H.KEPT.split(":")[0].isalnum()

    # A new process reads the same claim back from the copy, and never takes a short row for a claim.
    rest = FX.Rest()
    rest.tables = json.loads(json.dumps(s["rest"].tables))
    rest.tables["agent_state"]["nearsite:1"] = {"claim_id": "nearsite:1", "stage": "outreach", "graph_version": G.GRAPH_VERSION,
                                               "state": H.projection({"stage": "outreach"})}       # e.g. written by the runtime
    state = FX.writing_store(rest, c).load()
    assert list(state["claims"]) == [KEY] and state["claims"][KEY] == kept["state"]
    assert sorted(state["work"]) == sorted(k for k, w in rest.tables["agent_work"].items() if w["status"] in OPEN)


def test_supabase_rows_kept_under_a_bare_id_are_taken_over_once_and_closed(c, walked):
    now = walked["supabase"]["rest"].tables
    old = old_form({"claims": {KEY: now["agent_state"][H.KEPT + KEY]["state"]}, "work": {k: w["item"] for k, w in now["agent_work"].items()}})
    rest = FX.Rest()
    rest.tables.update(json.loads(json.dumps({k: now[k] for k in ("agent_comms", "agent_assignments", "agent_events")})))
    # The table as the store wrote it before: the whole claim under the bare id, and its work under bare ids.
    rest.tables["agent_state"] = {BARE: {"claim_id": BARE, "stage": "verifying", "state": old["claims"][BARE], "graph_version": G.GRAPH_VERSION},
                                  H.META: json.loads(json.dumps(now["agent_state"][H.META]))}
    rest.tables["agent_work"] = {wid: {"id": wid, "status": w["status"], "kind": w["kind"], "claim_id": BARE, "item": w} for wid, w in old["work"].items()}
    was_open = sorted(wid for wid, w in old["work"].items() if w["status"] in OPEN)
    assert was_open

    store = FX.writing_store(rest, c)
    read = store.load()
    assert list(read["claims"]) == [KEY] and sorted(read["work"]) == sorted(KEY + wid[len(BARE):] for wid in was_open)
    H.tick(store, c, FX.at(FX.AFTER), env=FX.OFF)

    t = rest.tables["agent_state"]
    assert sorted(t) == sorted([BARE, KEY, H.KEPT + KEY, H.META])
    assert (t[BARE]["stage"], t[BARE]["state"]) == ("moved", {"moved_to": KEY})          # no second copy of the claim is left
    assert t[KEY]["state"] == walked["file"]["row"]["state"]                              # the map's row, as any store writes it
    assert t[H.KEPT + KEY]["state"]["claim"]["nearsite_claim_id"] == BARE
    w = rest.tables["agent_work"]
    for wid in was_open:                                                                  # the old step is closed, the new one is open
        moved = KEY + wid[len(BARE):]
        assert (w[wid]["status"], w[wid]["item"]) == ("done", {"id": wid, "status": "done", "moved_to": moved})
        assert w[moved]["status"] in OPEN and w[moved]["claim_id"] == KEY
    assert sorted(k for k, v in w.items() if v["status"] in OPEN) == sorted(KEY + wid[len(BARE):] for wid in was_open)
    assert len(rest.tables["agent_comms"]) == len(now["agent_comms"])                     # the same steps: not one line logged twice

    again = FX.writing_store(rest, c).load()                                              # read again: one claim, the marker is not one
    assert list(again["claims"]) == [KEY] and sorted(again["work"]) == sorted(read["work"])
    H.tick(FX.writing_store(rest, c), c, FX.at(FX.AFTER + 1), env=FX.OFF)
    assert t[BARE]["state"] == {"moved_to": KEY} and len(rest.tables["agent_comms"]) == len(now["agent_comms"])


# ================================================================ the short row
def test_every_store_writes_the_same_row(walked):
    got = rows(walked)
    assert set(got) >= {"file", "supabase"}
    assert all(r == got["file"] for r in got.values())
    assert got["file"]["claim_id"] == KEY and got["file"]["graph_version"] == G.GRAPH_VERSION


def test_the_row_keeps_every_field_it_had_and_adds_what_the_cockpit_reads(walked, c):
    s = walked["file"]["row"]["state"]
    assert sorted(s) == ["facts", "graph_version", "held", "hold", "homes", "label", "stage", "waiting_on"]
    assert (s["stage"], s["label"], s["hold"], s["graph_version"]) == ("verifying", G.CLAIM_NODES["verifying"].label, None, G.GRAPH_VERSION)
    assert s["facts"] == {"approvals": {"william": "hold"}}
    assert s["held"] == sorted(s["held"]) and len(s["held"]) == len(set(s["held"])) == 4
    assert sorted(s["homes"]) == sorted(h["home_key"] for h in FX.homes())
    for hk, h in s["homes"].items():
        assert sorted(h) == ["draft", "facts", "fit", "home", "label", "status", "waiting_on"], hk
        assert sorted(h["home"]) == ["address", "listing_url", "source", "title"], hk
        assert sorted(k for k in h["facts"] if k != "landlord_phone") == ["draft_message", "lookup_done", "site_message_sent"], hk
        assert h["draft"] == h["facts"]["draft_message"], hk
    shown = {hk: (h["status"], h["home"]["title"], h["home"]["source"], h["home"]["listing_url"], h["facts"].get("landlord_phone"),
                  h["facts"]["lookup_done"], h["facts"]["site_message_sent"], bool(h["draft"])) for hk, h in s["homes"].items()}
    assert shown == {
        "ours-1": ("ok_to_call", FX.ADDRESS, "internal", None, "***0000", False, False, False),      # no title: the address stands in
        "ours-2": ("suggested", None, "internal", None, None, False, False, False),
        "ff-1": ("site_message", "Example cottage near the school", "furnished_finder", "https://www.furnishedfinder.com/property/000001_1", None, True, False, True),
        "ff-2": ("accepted", "Example duplex", "furnished_finder", "https://www.furnishedfinder.com/property/000002_1", "***0001", False, False, True),
        "zl-1": ("messaged", "Example bungalow", "zillow", "https://www.zillow.com/homedetails/000003_zpid/", None, False, True, True),
        "other-1": ("accepted", "Example loft", "other", "https://example.invalid/listing/4", "***0002", True, False, True),
        "no-1": ("declined", "Example flat", "zillow", "https://www.zillow.com/homedetails/000005_zpid/", None, False, False, False),
    }
    assert s["homes"]["ours-1"]["home"]["address"] == FX.ADDRESS
    assert s["homes"]["ff-1"]["draft"] == messages.in_app_draft(FX.record(), {}, c)          # the in-app draft, word for word


def test_a_claim_with_nothing_on_it_yet_still_makes_a_row():
    assert H.projection({"stage": "new"}) == {"stage": "new", "label": G.CLAIM_NODES["new"].label, "waiting_on": None, "hold": None,
                                              "facts": {"approvals": {}}, "homes": {}, "held": [], "graph_version": G.GRAPH_VERSION}
    h = {"status": "accepted"}                                                               # a home with nothing known about it
    assert H.projection({"stage": "outreach", "homes": {"h1": h}})["homes"]["h1"] == {
        "status": "accepted", "label": G.HOME_NODES["accepted"].label, "waiting_on": None, "draft": None,
        "home": {"title": None, "address": None, "source": "internal", "listing_url": None},
        "facts": {"lookup_done": False, "site_message_sent": False, "draft_message": None}, "fit": {}}


# ================================================================ what the cockpit shows beside a home's name
def fit_of(home_held: dict, facts: dict | None = None, cfg=None, claim: dict | None = None, status: str = "accepted") -> dict:
    c = {"stage": "outreach", "claim": claim or FX.record(), "homes": {"h1": {"status": status, "home": home_held, "facts": facts or {}}}}
    return H.projection(c, None, cfg)["homes"]["h1"]["fit"]


def test_each_home_carries_what_the_cockpit_shows_beside_its_name_the_same_in_every_store(walked, c):
    rate = lambda owner: pricing.quote(FX.record(), {"owner_monthly": owner}, c).quote_per_day  # noqa: E731
    assert rate(2000) > 0 and rate(2150) > rate(2000)
    want = {
        # the landlord's own yes is the newest word on availability
        "ours-1": {"rank": 2, "score": 88, "bedrooms": 3, "bathrooms": 2, "distance_mi": 3.2, "rate_per_day": rate(2000), "owner_monthly": 2000,
                   "pets": "ok", "availability": "Yes, the landlord confirmed it"},
        # nobody picked it: the cockpit does not list it, so it has no place in the order
        "ours-2": {"score": 79, "bedrooms": 2, "bathrooms": 2, "distance_mi": 5.6, "rate_per_day": rate(2000), "owner_monthly": 2000, "pets": "ok"},
        "ff-1": {"rank": 1, "score": 91.5, "bedrooms": 2, "bathrooms": 1.5, "distance_mi": 4.1, "rate_per_day": rate(2150), "owner_monthly": 2150,
                 "pets": "ok", "availability": "Available now"},
        "ff-2": {"rank": 3, "score": 84, "bedrooms": 2, "bathrooms": 2, "distance_mi": 4.4, "rate_per_day": rate(2000), "owner_monthly": 2000,
                 "pets": "ok", "availability": "From 1 Dec 2026 to 31 Mar 2027"},
        # the same score as ff-2: the order the agent listed them in decides; pets are not known, so nothing is said
        "zl-1": {"rank": 4, "score": 84, "bedrooms": 2, "bathrooms": 2, "distance_mi": 6, "rate_per_day": rate(2000), "owner_monthly": 2000},
        # the top score, with something against it: last
        "other-1": {"rank": 5, "score": 95, "bedrooms": 2, "bathrooms": 2, "distance_mi": 7.5, "rate_per_day": rate(2000), "owner_monthly": 2000, "pets": "no"},
        # declined and never scored: no place, no score
        "no-1": {"bedrooms": 2, "bathrooms": 2, "distance_mi": 9.9, "rate_per_day": rate(2000), "owner_monthly": 2000, "pets": "ok"},
    }
    got = rows(walked)
    assert len(got) >= 2
    for name, row in got.items():
        assert {hk: h["fit"] for hk, h in row["state"]["homes"].items()} == want, name


def test_what_the_agent_does_not_hold_is_left_out_of_fit_and_never_guessed(c):
    assert fit_of({}) == fit_of({}, cfg=c) == {}                                                 # nothing known: nothing said
    assert H.FIT_KEYS == ("rank", "score", "bedrooms", "bathrooms", "distance_mi", "rate_per_day", "owner_monthly", "pets", "availability")
    for junk in (None, "", "three", True, False, float("nan"), float("inf"), -1, [], {}, "1e999"):
        held = {"score": junk, "bedrooms": junk, "bathrooms": junk, "distance_mi": junk, "owner_monthly": junk, "monthly_rate": junk,
                "pets_ok": junk if not isinstance(junk, bool) else None, "pets": junk if not isinstance(junk, str) else "", "availability": junk if not isinstance(junk, str) else ""}
        assert fit_of(held, {"bedrooms": junk, "available_from": junk if not isinstance(junk, str) else ""}, cfg=c) == {}, junk
    assert fit_of({"score": 100.01}) == fit_of({"score": 140}) == fit_of({"score": -0.5}) == {}  # not a score: left out, never pulled into range
    assert fit_of({"score": 0}) == {"rank": 1, "score": 0} and fit_of({"score": "71.5"}) == {"rank": 1, "score": 71.5}
    assert fit_of({"bedrooms": 0, "bathrooms": "1.5", "distance_mi": 0}) == {"bedrooms": 0, "bathrooms": 1.5, "distance_mi": 0}   # a studio, a home next door
    assert fit_of({"distance_mi": 4.8349}) == {"distance_mi": 4.83}
    # Pets: the agent's yes or no, else the words it holds, else nothing. It never writes "unknown".
    assert fit_of({"pets_ok": True}) == {"pets": "ok"} and fit_of({"pets_ok": False}) == {"pets": "no"}
    assert fit_of({"pets": " Cats only,\n by request "}) == {"pets": "Cats only, by request"}
    assert fit_of({"pets_ok": None}) == fit_of({"pets_ok": "yes"}) == {}
    assert fit_of({"pets_ok": False}, {"pets_ok": True}) == {"pets": "ok"}                       # what the landlord confirmed wins
    # Availability: the dates, else the landlord's yes or no, else the listing's words.
    assert fit_of({"availability": "Available now"}) == {"availability": "Available now"}
    assert fit_of({"availability": "Available now"}, {"available": False}) == {"availability": "No, the landlord says it is not free"}
    assert fit_of({"availability": "Available now"}, {"available": True, "available_from": "2026-12-05"}) == {"availability": "From 5 Dec 2026"}
    # the listing's dates are older than the landlord's no, so they never hide it; the landlord's own dates still show
    assert fit_of({"available_from": "2026-12-01", "available_to": "2027-03-31"}, {"available": False}) == {"availability": "No, the landlord says it is not free"}
    assert fit_of({"available_from": "2026-12-01"}, {"available": False, "available_from": "2027-01-15"}) == {"availability": "From 15 Jan 2027"}
    assert fit_of({"available_from": "2026-12-01", "available_to": "2027-03-31"}, {"available": True}) == {"availability": "From 1 Dec 2026 to 31 Mar 2027"}
    assert fit_of({"available_to": "2027-02-28T00:00:00"}) == {"availability": "Until 28 Feb 2027"}
    assert fit_of({"available_from": "early December"}) == {"availability": "From early December"}
    assert fit_of({"availability": "x" * 300})["availability"] == "x" * 80
    # The landlord's own word on size and rent is newer than the listing's.
    assert fit_of({"bedrooms": 2, "owner_monthly": 2000}, {"bedrooms": 3, "owner_monthly": 2100}) == {"bedrooms": 3, "owner_monthly": 2100}
    assert fit_of({"monthly_rate": 1900}) == {"owner_monthly": 1900}


def test_the_rate_to_the_family_is_only_there_with_real_pricing_and_a_known_rent(c):
    example = config.load(config.CONFIG_PATH)
    assert example["pricing"]["_example"] is True and "_example" not in c["pricing"]
    held = {"owner_monthly": 2000, "bedrooms": 2}
    quoted = pricing.quote(FX.record(), held, c)
    assert fit_of(held, cfg=c) == {"bedrooms": 2, "rate_per_day": quoted.quote_per_day, "owner_monthly": 2000}
    assert fit_of(held, {"owner_monthly": 2100}, cfg=c)["rate_per_day"] == pricing.quote(FX.record(), {"owner_monthly": 2100}, c).quote_per_day
    for no_rate in (fit_of(held, cfg=example), fit_of(held), fit_of({"bedrooms": 2}, cfg=c), fit_of(held, cfg={**c, "pricing": None}),
                    fit_of(held, cfg={**c, "pricing": {}}), fit_of(held, cfg={**c, "pricing": {**c["pricing"], "month_days": 0}})):
        assert "rate_per_day" not in no_rate, no_rate
    # Only the daily rate comes out of the quote: not the margin, not what is kept after fees, not the monthly figure.
    text = json.dumps(fit_of(held, cfg=c))
    for inside in (quoted.markup_monthly, quoted.net_monthly, quoted.quote_monthly, quoted.one_time_markup):
        assert inside not in (quoted.quote_per_day, 2000, 2) and str(inside) not in text, inside


def test_rank_is_the_agents_own_order_among_the_homes_the_cockpit_lists():
    h = lambda status, score=None, **kept: {"status": status, "home": {"score": score, "listing_phone": "+15550100009", **kept}, "facts": {}}  # noqa: E731
    homes = {"a": h("accepted", 70), "b": h("suggested", 99), "c": h("messaged", 90), "d": h("declined", 95), "e": h("verified", 90),
             "f": h("ready", 99, blockers=["a made-up reason"]), "g": h("accepted"), "i": h("needs_person", "81.5"), "j": h("dropped", 60)}
    c = {"stage": "outreach", "homes": homes}
    assert H.ranks(c) == {"c": 1, "e": 2, "i": 3, "a": 4, "j": 5, "f": 6}
    shown = {k: v["fit"].get("rank") for k, v in H.projection(c)["homes"].items()}
    assert shown == {"a": 4, "b": None, "c": 1, "d": None, "e": 2, "f": 6, "g": None, "i": 3, "j": 5}
    assert H.ranks({"stage": "new"}) == H.ranks({"stage": "new", "homes": {}}) == {}
    homes["b"]["status"] = "accepted"                                                             # a person picks it: it takes its place
    assert H.ranks(c) == {"b": 1, "c": 2, "e": 3, "i": 4, "a": 5, "j": 6, "f": 7}


def test_nothing_private_gets_into_fit(walked, c):
    notes = "Made-up private note: gate code 0000, ask for the back door key."
    stuffed = {"score": 80, "bedrooms": 2, "owner_monthly": 2000, "pets": "Small dogs", "availability": "Available now",
               "landlord_name": FX.LANDLORD, "landlord_email": FX.EMAIL, "landlord_phone": "+15550100011", "listing_phone": "+15550100012",
               "notes": notes, "description": notes, "host_name": FX.LANDLORD, "reasons": [notes], "blockers": [notes], "to_confirm": [notes],
               "markup_monthly": 123456, "net_monthly": 234567, "margin": 345678, "owner_deposit": 456789, "address": FX.ADDRESS}
    facts = {"landlord_name": FX.LANDLORD, "landlord_email": FX.EMAIL, "landlord_phone": "+15550100014", "found_phone": "+15550100015",
             "notes": notes, "call_summary": notes, "markup_monthly": 123456, "management_ok_markup": True, "available": True}
    fit = fit_of(stuffed, facts, cfg=c)
    assert sorted(fit) == sorted(["rank", "score", "bedrooms", "rate_per_day", "owner_monthly", "pets", "availability"])
    text = json.dumps(fit)
    for hidden in (FX.LANDLORD, FX.EMAIL, "555010", "note", "gate", "123456", "234567", "345678", "456789", "Example Pine"):
        assert hidden not in text, hidden
    # In every store's row: fit holds only its own keys, each a plain number or a short line of text.
    for name, row in rows(walked).items():
        for hk, h in row["state"]["homes"].items():
            assert set(h["fit"]) <= set(H.FIT_KEYS), (name, hk)
            for k, v in h["fit"].items():
                assert (isinstance(v, str) and 0 < len(v) <= 80) if k in ("pets", "availability") else (type(v) in (int, float)), (name, hk, k)


@pytest.mark.parametrize("held, shown", [
    (None, "internal"), ("", "internal"), ("internal", "internal"), ("property_db", "internal"), ("ours", "internal"),
    ("furnished_finder", "furnished_finder"), ("Furnished Finder", "furnished_finder"), ("furnished-finder", "furnished_finder"),
    ("furnishedfinder", "furnished_finder"), ("zillow", "zillow"), (" Zillow ", "zillow"),
    ("airbnb", "other"), ("vrbo", "other"), ("something new", "other"), (7, "other")])
def test_where_a_home_came_from_is_one_of_four_words(held, shown):
    assert H.home_source({"source": held} if held is not None else {}) == shown


def test_approvals_are_shown_by_the_approvers_key_in_the_config(c):
    claim = lambda got: {"stage": "awaiting_approval", "facts": {"approvals": got}}  # noqa: E731
    shown = lambda got, cfg=c: H.projection(claim(got), None, cfg)["facts"]["approvals"]  # noqa: E731
    assert list(c["approvals"]["people"]) and "william" in c["approvals"]["people"]
    assert shown({}) == shown(None) == shown("yes") == {"william": "waiting"}                # nobody has answered: still on the list
    for word in ("approved", "hold", "reject"):
        assert shown({"william": word}) == {"william": word}
    for junk in ("APPROVED", "yes", True, None, 1, {"state": "approved"}):
        assert shown({"william": junk}) == {"william": "waiting"}                             # anything else is not a yes
    assert shown({"william": "approved", "mallory": "approved"}) == {"william": "approved"}   # nobody the config does not name
    assert H.projection(claim({"william": "approved", "sam": "later"}))["facts"]["approvals"] == {"william": "approved", "sam": "waiting"}


# ================================================================ the site-message step
def test_a_site_message_home_is_shown_as_its_own_step_and_the_graph_is_as_it_was(walked, c):
    assert H.SITE_MESSAGE == "site_message" and H.SITE_MESSAGE not in G.HOME_NODES
    assert G.GRAPH_VERSION == "2026-12-02.1" and G.validate() == []
    on_graph = walked["file"]["store"].load()["claims"][KEY]["homes"]["ff-1"]
    assert on_graph["status"] == "accepted" and H.site_message_problem(on_graph) is None
    for name, row in rows(walked).items():
        h = row["state"]["homes"]["ff-1"]
        assert (h["status"], h["label"]) == ("site_message", "Site message ready"), name
        assert h["waiting_on"] == "a person to send it from the listing site (Send all in the map)", name
        assert h["draft"] == h["facts"]["draft_message"] == messages.in_app_draft(FX.record(), {}, c), name
        assert "landlord_phone" not in h["facts"], name


def home(status="accepted", facts=None, **kept):
    return {"status": status, "home": {"listing_url": "https://www.furnishedfinder.com/property/000009_1", **kept}, "facts": dict(facts or {})}


@pytest.mark.parametrize("where, key", [("facts", "landlord_phone"), ("facts", "found_phone"), ("home", "landlord_phone"), ("home", "listing_phone")])
def test_a_home_with_a_number_never_reads_site_message(where, key, c):
    h = home()
    assert H.shown_step(h) == "site_message"
    h[where][key] = "+15550100009"
    assert H.shown_step(h) == "accepted"
    p = H.projection({"stage": "outreach", "claim": FX.record(), "homes": {"h1": h}}, None, c)["homes"]["h1"]
    assert (p["status"], p["label"], p["facts"]["landlord_phone"]) == ("accepted", G.HOME_NODES["accepted"].label, "***0009")
    assert "+15550100009" not in json.dumps(p) and "5550100009" not in json.dumps(p)


def test_only_an_accepted_home_with_a_listing_page_and_no_first_message_reads_site_message():
    assert H.shown_step(home()) == "site_message"
    assert H.shown_step({"status": "accepted", "home": {"url": "https://example.invalid/l/1"}, "facts": {}}) == "site_message"
    assert H.shown_step({"status": "accepted", "home": {}, "facts": {}}) == "accepted"            # no listing page to message through
    assert H.shown_step(home(facts={"messages_sent": 1})) == "accepted"                           # a first message is recorded
    for status in ("suggested", "declined", "messaged", "answers_in", "ok_to_call", "called", "verified", "ready", "submitted", "dropped", "needs_person"):
        assert H.shown_step(home(status)) == status


def test_once_a_person_sent_the_site_message_the_home_reads_messaged(c, tmp_path):
    sent = home(facts={"site_message_sent": True})
    assert H.shown_step(sent) == "messaged"                                                       # at once, before the graph's next pass
    p = H.projection({"stage": "outreach", "claim": FX.record(), "homes": {"h1": sent}}, None, c)["homes"]["h1"]
    assert (p["status"], p["label"], p["facts"]["site_message_sent"]) == ("messaged", G.HOME_NODES["messaged"].label, True)

    s = FX.file_store(tmp_path / "s", c)
    store = s["store"]
    H.consume_inbox(store, [SEND_ALL], lambda i, e: None, FX.at(FX.AFTER), c, FX.OFF)
    row = lambda: next(r for r in H.state_rows(store.load(), c) if r["claim_id"] == KEY)["state"]["homes"]["ff-1"]  # noqa: E731
    assert store.load()["claims"][KEY]["homes"]["ff-1"]["status"] == "accepted"
    assert (row()["status"], row()["facts"]["site_message_sent"], row()["waiting_on"]) == ("messaged", True, None)
    H.tick(store, c, FX.at(FX.AFTER + 1), env=FX.OFF)                                              # the graph catches up: same step shown
    assert store.load()["claims"][KEY]["homes"]["ff-1"]["status"] == "messaged"
    assert (row()["status"], row()["facts"]["site_message_sent"]) == ("messaged", True) and row()["waiting_on"]


# ================================================================ no landlord details
@pytest.mark.parametrize("number, shown", [
    ("+15550100000", "***0000"), ("(555) 010-0001", "***0001"), (15550100003, "***0003"),
    # an extension is not part of the number: the four digits shown are the main number's
    ("555.010.0002 ext 9", "***0002"), ("+1 555 010 0004 x123", "***0004"), ("555-010-0005 Ext. 77", "***0005"),
    ("(555) 010-0006, extension 4521", "***0006"), ("5550100007#12", "***0007"), ("5550104 x12345", "***"),
    ("5550104", "***"), ("12", "***"), ("call the office", "***"), (None, None), ("", None)])
def test_a_number_is_shown_as_its_last_four_digits_or_not_at_all(number, shown):
    assert H.masked_phone({"facts": {"landlord_phone": number}}) == shown


def test_the_full_number_never_appears_in_the_row_any_store_writes(walked):
    digits = lambda n: "".join(ch for ch in n if ch.isdigit())  # noqa: E731
    hidden = [*FX.NUMBERS, *map(digits, FX.NUMBERS), *(digits(n)[-10:] for n in FX.NUMBERS), *(digits(n)[-7:] for n in FX.NUMBERS), FX.LANDLORD, FX.EMAIL]
    whole = json.dumps(walked["file"]["store"].load())
    assert all(h in whole for h in (*FX.NUMBERS, FX.LANDLORD, FX.EMAIL))             # the agent does hold them: the test can fail
    got = rows(walked)
    assert len(got) >= 2
    for name, row in got.items():
        text = json.dumps(row)
        assert [h for h in hidden if h in text] == [], name
        assert '"claim"' not in text and '"history"' not in text, name                # nor the claim record, nor how it got here
        phones = {hk: h["facts"]["landlord_phone"] for hk, h in row["state"]["homes"].items() if "landlord_phone" in h["facts"]}
        assert phones == {"ours-1": "***0000", "ff-2": "***0001", "other-1": "***0002"}, name
    # Whatever a home holds, and wherever it holds its number, only the last four digits get out.
    stuffed = {"status": "accepted", "home": {"landlord_phone": "+15550100011", "listing_phone": "+15550100012", "landlord_name": FX.LANDLORD,
                                              "landlord_email": FX.EMAIL, "owner_phone": "+15550100013"},
               "facts": {"landlord_phone": "+15550100014", "found_phone": "+15550100015", "landlord_name": FX.LANDLORD, "landlord_email": FX.EMAIL}}
    text = json.dumps(H.projection({"stage": "outreach", "claim": FX.record(), "homes": {"h1": stuffed}}, None, FX.cfg()))
    assert "555010" not in text and FX.LANDLORD not in text and FX.EMAIL not in text and '"***0014"' in text


# ================================================================ the inbox, through the router
@needs_runtime
def test_the_router_reads_an_inbox_row_as_every_store_does():
    key, ev = Rt.from_inbox(SEND_ALL)
    assert (key, ev) == H.inbox_event(SEND_ALL)
    assert key == KEY and ev == {"type": "person_action", "by": FX.SEARCHER, "inbox_id": 9, "acted_at": FX.iso(15), "home": "ff-1", "action": "site_message_sent"}
    assert Rt.from_inbox({**SEND_ALL, "claim_id": BARE, "payload": json.dumps(SEND_ALL["payload"])})[0] == KEY    # a bare id, a payload as text
    assert Rt.INBOX_TYPES == set(H.INBOX_TYPES) == {"human_pick", "submit_pressed", "person_action"}
    for action in ("teleport", "SITE_MESSAGE_SENT", "site_message_sent ", "outreach_sent", "", None):
        with pytest.raises(ValueError, match="action must be drop, resume or site_message_sent"):
            Rt.from_inbox({**SEND_ALL, "payload": {"action": action}})
    for kind in ("outreach_sent", "site_message_sent", "approvals", "search_switch"):
        with pytest.raises(ValueError, match="the map can't send"):
            Rt.from_inbox({**SEND_ALL, "type": kind})
    with pytest.raises(ValueError, match="the payload must be an object"):
        Rt.from_inbox({**SEND_ALL, "payload": ["site_message_sent"]})


@needs_runtime
def test_the_router_applies_a_send_all_row_once_and_refuses_what_it_does_not_know(c, tmp_path):
    s = FX.runtime_store(tmp_path / "rt.db", c)
    rt, seen, marks = s["runtime"], {}, {}
    rt.project = lambda key, proj: seen.__setitem__(key, proj)
    before = s["row"]["state"]["homes"]
    out = Rt.consume_inbox(rt, [SEND_ALL, {**SEND_ALL, "id": 10, "home_key": "ff-2"}, {**SEND_ALL, "id": 11, "payload": {"action": "teleport"}},
                                {**SEND_ALL, "id": 12}], marks.__setitem__, now=FX.at(FX.AFTER))
    assert out == {"applied": 1, "refused": 3}
    assert marks[9] is None and "there is a number for the landlord" in marks[10] and "action must be" in marks[11]
    assert "home ff-1 is not at the site-message step" in marks[12]                               # the same row again: nothing more
    after = seen[KEY]["homes"]
    assert (before["ff-1"]["status"], after["ff-1"]["status"], after["ff-1"]["facts"]["site_message_sent"]) == ("site_message", "messaged", True)
    assert after["ff-2"] == before["ff-2"]
    assert [(r["home_key"], r["actor"], r["direction"]) for r in s["outbox"].comms(KEY) if r["summary"] == "Site message sent with Send all"] == [
        ("zl-1", FX.SEARCHER, "out"), ("ff-1", FX.SEARCHER, "out")]


# ================================================================ with texts live, a site message is still a person's
LIVE_ENV = {"NEARSITE_AGENT_LIVE": "1"}
SITE_HELD = "held: a person sends site messages, not the agent"


class _Driver:
    """One claim in one store, with the text switch live: say a thing, let time pass, read the work and the log."""

    def __init__(self, name, folder, c):
        self.name, self.c, self.handed = name, c, []
        if name == "runtime":
            self.rt, self.ob, dq = R.local(str(folder / "rt.db"), c, LIVE_ENV)
            self.handed = dq.sent
            self.rt.start(FX.record(), FX.T0)
        else:
            self.rest = FX.Rest()
            self.store = H.LocalStore(folder / "file") if name == "file" else H.SupabaseStore(self.rest, c, env=LIVE_ENV)
            H.ingest(self.store, {"type": "claim_new", "claim_record": FX.record()}, FX.at(0), c, LIVE_ENV)

    def say(self, event, m):
        if self.name == "runtime":
            self.rt.send(KEY, {**event, "now": FX.iso(m)})
        else:
            H.ingest(self.store, {**event, "claim": KEY}, FX.at(m), self.c, LIVE_ENV)

    def tick(self, m):
        if self.name == "runtime":
            self.rt.sweep([KEY], FX.at(m))
        else:
            H.tick(self.store, self.c, FX.at(m), env=LIVE_ENV)

    def inbox(self, rows, m):
        marks: dict = {}
        if self.name == "runtime":
            R.consume_inbox(self.rt, rows, marks.__setitem__, FX.at(m))
        else:
            H.consume_inbox(self.store, rows, marks.__setitem__, FX.at(m), self.c, LIVE_ENV)
        self.tick(m + 1)
        return marks

    def work(self, home, kind):
        """{work id: status} of one home's work of one kind."""
        got = self.rt.status(KEY)["work"] if self.name == "runtime" else {k: w["status"] for k, w in self.store.load()["work"].items()}
        return {k: v for k, v in got.items() if k.startswith(f"{KEY}:{home}:{kind}:")}

    def home(self, home):
        c = self.rt.app.get_state(self.rt.config(KEY)).values["c"] if self.name == "runtime" else self.store.load()["claims"][KEY]
        return c["homes"][home]

    def log(self, home):
        rows = self.ob.comms(KEY) if self.name == "runtime" else self.store.comms(KEY) if self.name == "file" else \
            sorted(self.rest.tables["agent_comms"], key=lambda r: r["at"])
        return [(r["channel"], r["direction"], r["actor"], r["summary"]) for r in rows if r["home_key"] == home]


@pytest.mark.parametrize("name", ["file", "supabase", pytest.param("runtime", marks=needs_runtime)])
def test_with_texts_live_a_message_for_a_landlord_with_no_number_is_never_handed_to_an_agent(name, tmp_path):
    c = FX.cfg()
    c["live"].update(master=True, quo_texts=True, supabase_writes=True)
    d = _Driver(name, tmp_path, c)
    d.say({"type": "search_switch", "on": True, "by": FX.SEARCHER, "at": FX.iso(0)}, 0)
    d.say({"type": "homes_scored", "homes": FX.homes()}, 1)
    for home in ("ours-1", "ff-1"):
        d.say({"type": "human_pick", "home": home, "decision": "accept", "by": FX.SEARCHER}, 2)
    d.tick(3)
    going = "in_progress" if name == "runtime" else "queued"                    # the runtime hands queued work out at once

    # The home with a number is as before: its text goes to the outreach agent. The one without is held for a person.
    assert d.work("ours-1", "send_outreach") == {f"{KEY}:ours-1:send_outreach:0": going} and not any("held" in r[3] for r in d.log("ours-1"))
    assert d.work("ff-1", "send_outreach") == {f"{KEY}:ff-1:send_outreach:0": "held_switch_off"}
    assert d.log("ff-1") == [("site_message", "none", "agent", "First message to the landlord " + SITE_HELD)]
    assert [(w["home_key"], w["kind"]) for w in d.handed if w["kind"].startswith("send")] == ([("ours-1", "send_outreach")] if name == "runtime" else [])
    for m in (4, 5):
        d.tick(m)                                                               # and it stays held
    assert d.work("ff-1", "send_outreach") == {f"{KEY}:ff-1:send_outreach:0": "held_switch_off"} and len(d.log("ff-1")) == 1
    assert H.shown_step(d.home("ff-1")) == "site_message"

    # A person says "I sent it": the home moves to messaged, once.
    row = {**SEND_ALL, "created_at": FX.iso(6)}
    marks = d.inbox([row, {**row, "id": 10}], 7)
    assert marks[9] is None and "not at the site-message step" in marks[10]
    h = d.home("ff-1")
    assert (h["status"], h["facts"]["site_message_sent"], h["facts"]["messages_sent"]) == ("messaged", True, 1)
    assert [r for r in d.log("ff-1") if r[1] == "out"] == [("site_message", "out", FX.SEARCHER, "Site message sent with Send all")]

    # A day with no answer: the follow-up is due. It is a site message too, so no agent gets it.
    d.tick(60 * 26)
    d.tick(60 * 26 + 1)
    assert d.work("ff-1", "send_follow_up") == {f"{KEY}:ff-1:send_follow_up:1": "held_switch_off"}
    assert d.log("ff-1")[-1] == ("site_message", "none", "agent", "Follow-up to the landlord " + SITE_HELD)
    assert not [w for w in d.handed if w["home_key"] == "ff-1" and w["kind"].startswith("send")]
    assert not [r for r in d.log("ff-1") if r[2] == "agent" and r[1] == "out"]   # the agent's log never says it sent one

    # Even if an agent reported a send for that home, the log would not say the agent sent a site message.
    d.say({"type": "outreach_sent", "home": "ff-1", "message_id": "m-9", "at": FX.iso(60 * 27)}, 60 * 27)
    assert not [r for r in d.log("ff-1") if r[2] == "agent" and r[1] == "out"]


# ================================================================ the command line, and the map's own SQL
def test_the_projection_command_prints_the_row_the_map_reads(c, tmp_path):
    FX.file_store(tmp_path / "s", c)
    cli = lambda *a: subprocess.run([sys.executable, str(ROOT / "scripts" / "harness.py"), "--store", str(tmp_path / "s"), "projection", *a],  # noqa: E731
                                    capture_output=True, text=True)
    for args in ((), ("--claim", BARE), ("--claim", KEY)):
        out = cli(*args)
        assert out.returncode == 0, out.stderr
        got = json.loads(out.stdout)
        assert [r["claim_id"] for r in got] == [KEY] and got[0]["state"]["homes"]["ff-1"]["status"] == "site_message"
        assert not any(n in out.stdout for n in FX.NUMBERS) and FX.LANDLORD not in out.stdout
    assert json.loads(cli("--claim", "404").stdout) == []


def _node_deps() -> str | None:
    """The folder the node database tests take PGlite from: the one named, else the one verify_all.sh fills."""
    for d in (os.environ.get("PGLITE_DIR"), os.environ.get("NEARSITE_TEST_DEPS"), str(Path(os.environ.get("TMPDIR") or "/tmp") / "nearsite-test-deps")):
        if d and (Path(d) / "node_modules" / "@electric-sql" / "pglite").is_dir():
            return d
    return None


def test_the_maps_own_sql_reads_what_the_agent_writes():
    """Runs tests/db/cockpit_contract.test.mjs (the map's cockpit function on an in-memory Postgres, fed by this
    code) when node and PGlite are here, so this suite alone shows a drift between the agent and the map."""
    node, deps = shutil.which("node"), _node_deps()
    if not node or not deps:
        pytest.skip("node or PGlite is not installed here; tests/db/cockpit_contract.test.mjs runs where they are")
    out = subprocess.run([node, "--test", str(ROOT / "tests" / "db" / "cockpit_contract.test.mjs")], capture_output=True, text=True, timeout=600,
                         env={**os.environ, "PGLITE_DIR": deps, "PYTHON": sys.executable})
    assert out.returncode == 0 and "# fail 0" in out.stdout, out.stdout[-6000:] + out.stderr[-2000:]
    assert "# pass 0" not in out.stdout, "every test was skipped:\n" + out.stdout[-3000:]
