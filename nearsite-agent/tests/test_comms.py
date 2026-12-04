"""The comms log and who works a claim (comms.py, migration 003, the harness and the runtime).

    rows                 comms.py builds and checks a row; a bad row raises
    one row per event    homes assigned, text sent, follow-up sent, reply read, call placed, call result,
                         phone lookup, site message sent by a person, approval, submit, a home needing a person
    replay               the same event handled twice writes one row
    applied once         an event with its own id, handed over again, changes nothing: no row, no count, no move,
                         with the live switches on or off
    held                 with the live switches off a text, call or submit reads "held", never "sent"; a message
                         that can only go through a listing site says a person sends it, not that texts are off
    assignments          the claim's row is written when it is first worked and when the searcher changes
    site message sent    the inbox item moves a home on from the site-message step; any other home is refused

Everything here runs on a temp folder, a local SQLite file or a fake: no network and no real database.
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from nearsite_core import comms as CM
from nearsite_core import harness as H
from nearsite_core import runtime as R

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 11, 26, 18, tzinfo=timezone.utc)
OFF: dict = {}                                # the environment lock is off
ON = {"NEARSITE_AGENT_LIVE": "1"}
CLAIM = "nearsite:90003"
NUMBER = "+15550100000"                       # the example number; never a real one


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


def record(claims):
    return {k: v for k, v in claims["90003"].items() if k not in ("internal_homes", "external_homes")}


def three_homes(claims):
    """The first has a number, the second only a listing page, the third neither."""
    hs = [dict(h, home_key=h["home_id"]) for h in claims["90003"]["internal_homes"][:3]]
    hs[0]["landlord_phone"] = NUMBER
    hs[1]["listing_url"] = "https://example.invalid/listing/2"
    return hs


class Walk:
    """Claim 90003 on a file store, one step at a time."""

    def __init__(self, folder, claims, cfg, env=OFF, searcher="Sam Example"):
        self.store, self.cfg, self.env = H.LocalStore(folder), cfg, env
        H.ingest(self.store, {"type": "claim_new", "claim_record": record(claims)}, at(0), cfg, env)
        if searcher:
            self.say({"type": "searcher", "searcher": searcher, "by": "Lee Example"}, 0)
        hs = three_homes(claims)
        self.say({"type": "homes_scored", "homes": hs}, 1)
        self.phone, self.listing, self.bare = [h["home_key"] for h in hs]

    def say(self, event, m):
        return H.ingest(self.store, {**event, "claim": "90003"}, at(m), self.cfg, self.env)

    def tick(self, m):
        return H.tick(self.store, self.cfg, at(m), env=self.env)

    def rows(self, channel=None):
        return [r for r in self.store.comms("90003") if channel in (None, r["channel"])]

    def home(self, hk):
        return self.store.load()["claims"][CLAIM]["homes"][hk]

    def accept(self, hk, m=2):
        self.say({"type": "human_pick", "home": hk, "decision": "accept", "by": "Sam Example"}, m)
        return self.tick(m + 1)

    def to_messaged(self, text="Hello, is the home free for these dates?"):
        self.accept(self.phone)
        self.say({"type": "outreach_sent", "home": self.phone, "at": iso(4), "text": text}, 4)
        self.tick(5)

    def reply(self, m=7, consent=True):
        self.say({"type": "landlord_message", "home": self.phone, "text": "Yes it is free. I'm Pat, call me any time.", "at": iso(m - 1)}, m - 1)
        self.say({"type": "landlord_reply", "home": self.phone, "available": True, "landlord_name": "Pat", "address": "123 Example Pine Ct",
                  "landlord_phone": NUMBER, "call_consent": consent, "at": iso(m)}, m)
        self.tick(m + 1)

    def call(self, fx, m=10):
        answers = {k: v for k, v in fx["verified"]["90003:9900000140"].items() if not k.startswith("_")}
        self.say({"type": "call_result", "home": self.phone, "answers": answers, "verified": True, "at": iso(m)}, m)
        self.tick(m + 1)

    def approve(self, m=12):
        self.say({"type": "submit_pressed", "by": "Sam Example"}, m)
        self.say({"type": "approvals", "approvals": {"william": "approved"}, "batch_id": "b1", "acted_at": iso(m + 1)}, m + 1)
        self.tick(m + 2)


@pytest.fixture
def on(cfg):
    """The example config with the text, call and Nearsite switches on (search switch not required)."""
    return live(cfg, "quo_texts", "quo_calls", "nearsite_writes")


@pytest.fixture
def lw(tmp_path, claims, on):
    """A walk where the outward steps are live, so a reported text reads as sent."""
    return Walk(tmp_path / "live", claims, on, ON)


@pytest.fixture
def hw(tmp_path, claims, cfg):
    """A walk with every live switch off, as the repo ships."""
    return Walk(tmp_path / "held", claims, cfg, OFF)


def a_row(**over):
    base = dict(claim_id=CLAIM, what="note", occurrence=1, at=iso(0), channel="note", direction="none", actor="agent", summary="A plain line")
    return CM.row(**{**base, **over})


# ================================================================ comms.py: build and check a row
def test_a_row_is_built_with_every_column_and_a_utc_time():
    r = CM.row(claim_id=CLAIM, home_key="h1", what="outreach_sent", occurrence={"message_id": "m1"}, at="2026-11-26T12:00:00-06:00",
               channel="quo_text", direction="out", actor="agent", summary="First message sent to the landlord", body="Hello")
    assert tuple(r) == CM.COLUMNS
    assert r["at"] == "2026-11-26T18:00:00+00:00" and r["key"].startswith("outreach_sent:") and len(r["key"]) == len("outreach_sent:") + 32
    assert CM.values(r) == tuple(r[c] for c in CM.COLUMNS)
    assert CM.INSERT_SQL.count("%s") == len(CM.COLUMNS) and CM.ASSIGN_SQL.count("%s") == len(CM.ASSIGNMENT_COLUMNS)


def test_the_key_is_the_same_for_the_same_event_and_different_for_any_other():
    k = CM.key(CLAIM, "h1", "outreach_sent", {"at": iso(1), "home": "h1"})
    assert k == CM.key(CLAIM, "h1", "outreach_sent", {"home": "h1", "at": iso(1)})          # the order of fields does not matter
    others = [CM.key("nearsite:90004", "h1", "outreach_sent", {"at": iso(1), "home": "h1"}), CM.key(CLAIM, "h2", "outreach_sent", {"at": iso(1), "home": "h1"}),
              CM.key(CLAIM, "h1", "call_attempt", {"at": iso(1), "home": "h1"}), CM.key(CLAIM, "h1", "outreach_sent", {"at": iso(2), "home": "h1"}),
              CM.key(CLAIM, None, "outreach_sent", {"at": iso(1), "home": "h1"})]
    assert len({k, *others}) == 6
    with pytest.raises(CM.BadRow):
        CM.key(CLAIM, "h1", "not a name", 1)


@pytest.mark.parametrize("change, why", [
    ({"channel": "carrier_pigeon"}, "channel"), ({"channel": None}, "channel"), ({"direction": "sideways"}, "direction"),
    ({"body": "x" * 4001}, "longer than 4000"), ({"body": ""}, "body"), ({"body": 5}, "body"), ({"body": "a\x00b"}, "body"),
    ({"summary": ""}, "summary"), ({"summary": "   "}, "summary"), ({"summary": "two\nlines"}, "one line"), ({"summary": "x" * 241}, "longer than 240"),
    ({"summary": None}, "summary"), ({"actor": ""}, "actor"), ({"actor": "x" * 81}, "actor"), ({"actor": None}, "actor"),
    ({"claim_id": "90003"}, "claim_id"), ({"claim_id": ":90003"}, "claim_id"), ({"claim_id": "nearsite:"}, "claim_id"), ({"claim_id": None}, "claim_id"),
    ({"at": "2026-11-26T18:00:00"}, "time zone"), ({"at": "yesterday"}, "not a time"), ({"at": None}, "must be a time"), ({"at": 1764180000}, "must be a time"),
    ({"key": ""}, "key"), ({"key": "x" * 201}, "key"), ({"home_key": ""}, "home_key"), ({"home_key": 7}, "home_key"),
])
def test_a_bad_row_raises_and_is_never_handed_on(change, why, tmp_path):
    good = a_row(body="Hello")
    bad = {**good, **change}
    with pytest.raises(CM.BadRow, match=why):
        CM.validate(bad)
    with pytest.raises(CM.BadRow):
        CM.values(bad)
    store = H.LocalStore(tmp_path / "s")
    with pytest.raises(CM.BadRow):
        store.append_comms([a_row(occurrence=2), bad])            # one bad row: none of the batch is written
    assert store.comms() == []
    ob = R.Outbox(conn=sqlite3.connect(str(tmp_path / "o.db")))
    with pytest.raises(CM.BadRow):
        ob.log([a_row(occurrence=2), bad])
    assert ob.comms() == []


def test_a_row_with_the_wrong_columns_raises():
    good = a_row()
    for bad in ({k: v for k, v in good.items() if k != "body"}, {**good, "extra": 1}, [good], None):
        with pytest.raises(CM.BadRow):
            CM.validate(bad)


def test_the_longest_body_fits_and_long_text_is_cut_before_it_is_a_row():
    assert len(a_row(body="x" * 4000)["body"]) == 4000
    cut = CM.clip("y" * 5000)
    assert len(cut) == 4000 and cut.endswith("…") and a_row(body=cut)["body"] == cut
    assert CM.clip(None) is None and CM.clip("   ") is None and CM.clip("a\x00b") == "ab"
    assert CM.one_line("two\nlines\tand   gaps") == "two lines and gaps" and len(CM.one_line("z" * 500)) == 240
    assert a_row(body="line one\nline two")["body"] == "line one\nline two"             # a message keeps its line breaks


def test_an_assignment_row_is_checked_too():
    r = CM.assignment(claim_id=CLAIM, source="nearsite", searcher="Sam Example", assigned_at=iso(1), updated_at=iso(2))
    assert tuple(r) == CM.ASSIGNMENT_COLUMNS and CM.assignment_values(r) == tuple(r[c] for c in CM.ASSIGNMENT_COLUMNS)
    none_yet = CM.assignment(claim_id=CLAIM, source="nearsite", searcher=None, assigned_at=None, updated_at=iso(2))
    assert none_yet["searcher"] is None and none_yet["assigned_at"] is None
    for bad in (dict(r, searcher=None), dict(r, assigned_at=None), dict(r, source=""), dict(r, claim_id="90003"), dict(r, updated_at=None),
                dict(r, searcher="x" * 81), {k: v for k, v in r.items() if k != "source"}, dict(r, extra=1)):
        with pytest.raises(CM.BadRow):
            CM.validate_assignment(bad)


def test_the_local_log_takes_a_key_once(tmp_path):
    store = H.LocalStore(tmp_path / "s")
    one, two = a_row(occurrence=1, at=iso(2)), a_row(occurrence=2, at=iso(1), claim_id="nearsite:90004")
    assert store.append_comms([one, two, one]) == 2
    assert store.append_comms([one]) == 0 and store.append_comms([dict(one, summary="Said again, differently")]) == 0
    assert [r["key"] for r in store.comms()] == [two["key"], one["key"]]                 # oldest first
    assert [r["key"] for r in store.comms("90003")] == [one["key"]] == [r["key"] for r in store.comms(CLAIM)]
    assert H.LocalStore(tmp_path / "s").comms("90003")[0]["summary"] == "A plain line"   # the first writing stands


# ================================================================ one row per event (the live switches on)
def test_homes_assigned_to_a_searcher_is_one_row(lw):
    rows = lw.rows("system")
    assert [(r["actor"], r["summary"]) for r in rows] == [("Lee Example", "Claim assigned to Sam Example"), ("agent", "3 homes assigned to Sam Example")]
    assert rows[1]["direction"] == "none" and rows[1]["home_key"] is None and rows[1]["claim_id"] == CLAIM and rows[1]["at"] == iso(1)


def test_homes_assigned_with_no_searcher_says_so(tmp_path, claims, on):
    w = Walk(tmp_path / "w", claims, on, ON, searcher=None)
    assert [r["summary"] for r in w.rows()] == ["3 homes assigned to this claim; no searcher is named yet"]
    w.say({"type": "homes_scored", "homes": [dict(claims["90003"]["internal_homes"][3], home_key="extra-1")]}, 2)
    assert [r["summary"] for r in w.rows()][-1] == "1 home assigned to this claim; no searcher is named yet"


def test_outreach_text_sent_is_one_row(lw):
    lw.to_messaged(text="Hello, is the home free for these dates?")
    r, = lw.rows("quo_text")
    assert (r["direction"], r["actor"], r["summary"], r["home_key"]) == ("out", "agent", "First message sent to the landlord", lw.phone)
    assert r["body"] == "Hello, is the home free for these dates?" and r["at"] == iso(4)
    assert lw.home(lw.phone)["status"] == "messaged"


def test_follow_up_sent_is_one_row(lw):
    lw.to_messaged()
    lw.tick(60 * 25)                                                          # a day with no reply: the follow-up is due
    lw.say({"type": "outreach_sent", "home": lw.phone, "at": iso(60 * 26)}, 60 * 26)
    assert [r["summary"] for r in lw.rows("quo_text")] == ["First message sent to the landlord", "Follow-up sent to the landlord"]
    assert lw.rows("quo_text")[1]["direction"] == "out" and lw.rows("quo_text")[1]["body"] is None


def test_landlord_reply_read_is_one_row_and_never_shows_the_number(lw):
    lw.to_messaged()
    lw.reply()
    r, = [x for x in lw.rows() if x["direction"] == "in"]
    assert (r["channel"], r["actor"], r["home_key"]) == ("quo_text", "landlord", lw.phone)
    assert r["summary"] == "Landlord reply read: the home is available, gave a number, OK to call"
    assert r["body"] == "Yes it is free. I'm Pat, call me any time." and r["at"] == iso(7)
    assert all(NUMBER not in x["summary"] for x in lw.rows())


def test_call_placed_is_one_row(lw):
    lw.to_messaged()
    lw.reply()
    lw.say({"type": "call_attempt", "home": lw.phone, "at": iso(9)}, 9)
    r, = lw.rows("sona_call")
    assert (r["direction"], r["actor"], r["summary"], r["home_key"], r["at"]) == ("out", "agent", "Call placed to the landlord", lw.phone, iso(9))


def test_call_result_is_one_row(lw, fx):
    lw.to_messaged()
    lw.reply()
    lw.call(fx)
    r, = lw.rows("sona_call")
    assert (r["direction"], r["actor"], r["summary"]) == ("in", "landlord", "Call result: the landlord confirmed the details")
    lw.say({"type": "call_result", "home": lw.phone, "answers": {}, "verified": False, "at": iso(20), "summary": "No answer on two points."}, 20)
    assert lw.rows("sona_call")[-1]["summary"] == "Call result: the details were not confirmed"
    assert lw.rows("sona_call")[-1]["body"] == "No answer on two points."


def test_phone_lookup_done_is_one_row_and_never_shows_the_number(lw):
    lw.accept(lw.listing)
    lw.say({"type": "phone_lookup", "home": lw.listing, "at": iso(4)}, 4)
    r, = lw.rows("lookup")
    assert (r["direction"], r["actor"], r["summary"], r["home_key"]) == ("none", "agent", "Phone lookup done: no number found", lw.listing)
    f = lw.home(lw.listing)["facts"]
    assert f["lookup_done"] is True and "found_phone" not in f
    lw.say({"type": "phone_lookup", "home": lw.bare, "phone": NUMBER, "by": "Sam Example", "at": iso(5)}, 5)
    r = lw.rows("lookup")[-1]
    assert (r["actor"], r["summary"], r["body"]) == ("Sam Example", "Phone lookup done: a number was found", None)
    assert lw.home(lw.bare)["facts"]["found_phone"] == NUMBER and NUMBER not in json.dumps(lw.rows())


def test_approval_recorded_is_one_row_named_from_the_config(lw, fx, on):
    lw.to_messaged()
    lw.reply()
    lw.call(fx)
    lw.say({"type": "submit_pressed", "by": "Sam Example"}, 12)
    name = on["approvals"]["people"]["william"]["name"]
    lw.say({"type": "approvals", "approvals": {"someone_else": "approved"}, "batch_id": "b1", "acted_at": iso(13)}, 13)
    assert lw.rows("approval") == []                                           # not a required approver: nothing to record
    lw.say({"type": "approvals", "approvals": {"william": "hold"}, "batch_id": "b1", "acted_at": iso(14)}, 14)
    lw.say({"type": "approvals", "approvals": {"william": "approved"}, "batch_id": "b1", "acted_at": iso(15)}, 15)
    lw.say({"type": "approvals", "approvals": {"william": "approved"}, "batch_id": "b1", "acted_at": iso(16)}, 16)   # read again, nothing new
    rows = lw.rows("approval")
    assert [(r["actor"], r["summary"], r["direction"], r["home_key"]) for r in rows] == [
        (name, f"{name} put this on hold", "none", None), (name, f"{name} approved", "none", None)]
    assert rows[1]["at"] == iso(15)


def test_claim_submitted_is_one_row(lw, fx):
    lw.to_messaged()
    lw.reply()
    lw.call(fx)
    lw.approve()
    lw.say({"type": "submitted", "homes": [lw.phone], "at": iso(15)}, 15)
    lw.tick(16)
    r, = lw.rows("submit")
    assert (r["direction"], r["actor"], r["summary"], r["home_key"], r["at"]) == ("out", "agent", "Claim submitted on Nearsite with 1 home", None, iso(15))
    assert lw.store.load()["claims"][CLAIM]["stage"] == "submitted"


def test_a_home_needing_a_person_is_one_row(lw):
    lw.to_messaged()
    lw.reply(consent=False)                                                    # the landlord said no to a call
    assert lw.home(lw.phone)["status"] == "needs_person"
    r, = [x for x in lw.rows("system") if x["home_key"]]
    assert (r["direction"], r["actor"], r["home_key"], r["at"]) == ("none", "agent", lw.phone, iso(8))
    assert r["summary"] == "Needs a person: landlord declined a call; a person takes it from here"
    for m in (9, 10):
        lw.tick(m)
    assert len([x for x in lw.rows("system") if x["home_key"]]) == 1          # still waiting: no second row


def test_a_whole_live_walk_writes_each_row_once_in_order(lw, fx):
    lw.to_messaged()
    lw.reply()
    lw.say({"type": "call_attempt", "home": lw.phone, "at": iso(9)}, 9)
    lw.call(fx)
    lw.approve()
    lw.say({"type": "submitted", "homes": [lw.phone], "at": iso(15)}, 15)
    lw.tick(16)
    name = lw.cfg["approvals"]["people"]["william"]["name"]
    assert [(r["channel"], r["direction"], r["summary"]) for r in lw.rows()] == [
        ("system", "none", "Claim assigned to Sam Example"),
        ("system", "none", "3 homes assigned to Sam Example"),
        ("quo_text", "out", "First message sent to the landlord"),
        ("quo_text", "in", "Landlord reply read: the home is available, gave a number, OK to call"),
        ("sona_call", "out", "Call placed to the landlord"),
        ("sona_call", "in", "Call result: the landlord confirmed the details"),
        ("approval", "none", f"{name} approved"),
        ("submit", "out", "Claim submitted on Nearsite with 1 home")]
    keys = [r["key"] for r in lw.rows()]
    assert len(set(keys)) == len(keys) and all(r["claim_id"] == CLAIM for r in lw.rows())
    assert lw.store.load().get("comms") is None                              # nothing left waiting: the store took every row


# ================================================================ replay: the same event writes one row
EVENTS = {
    "outreach_sent": lambda w: {"type": "outreach_sent", "home": w.phone, "at": iso(30)},
    "landlord_reply": lambda w: {"type": "landlord_reply", "home": w.phone, "available": True, "landlord_name": "Pat", "at": iso(30)},
    "call_attempt": lambda w: {"type": "call_attempt", "home": w.phone, "at": iso(30)},
    "call_result": lambda w: {"type": "call_result", "home": w.phone, "answers": {}, "verified": False, "at": iso(30)},
    "phone_lookup": lambda w: {"type": "phone_lookup", "home": w.listing, "at": iso(30)},
    "approvals": lambda w: {"type": "approvals", "approvals": {"william": "approved"}, "batch_id": "b9", "acted_at": iso(30)},
    "submitted": lambda w: {"type": "submitted", "homes": [w.phone], "at": iso(30)},
    "homes_scored": lambda w: {"type": "homes_scored", "homes": [{"home_key": "new-1", "source": "internal"}]},
    "searcher": lambda w: {"type": "searcher", "searcher": "Kim Example", "by": "Lee Example", "at": iso(30)},
}


@pytest.mark.parametrize("kind", sorted(EVENTS))
def test_the_same_event_handled_twice_writes_one_row(kind, lw):
    lw.accept(lw.phone)
    before = len(lw.rows())
    event = EVENTS[kind](lw)
    lw.say(event, 30)
    assert len(lw.rows()) == before + 1, "the event writes its row"
    lw.say(event, 31)                                                          # delivered again, a minute later
    lw.say(dict(event), 45)
    assert len(lw.rows()) == before + 1


@pytest.mark.parametrize("kind", sorted(EVENTS))
def test_an_event_replayed_after_a_crash_writes_no_second_row(kind, lw, tmp_path):
    """The row is written, then the state is lost before it is saved (a crash). The harness starts again from the
    older state and handles the event once more: the log already holds that key, so nothing is added."""
    lw.accept(lw.phone)
    saved = tmp_path / "state-before.json"
    shutil.copy(lw.store.state_path, saved)
    event = EVENTS[kind](lw)
    lw.say(event, 30)
    rows = lw.rows()
    shutil.copy(saved, lw.store.state_path)
    lw.say(event, 30)
    assert lw.rows() == rows


def test_a_needs_person_move_replayed_after_a_crash_writes_no_second_row(lw, tmp_path):
    lw.to_messaged()
    lw.say({"type": "landlord_reply", "home": lw.phone, "available": True, "landlord_name": "Pat", "address": "123 Example Pine Ct",
            "landlord_phone": NUMBER, "call_consent": False, "at": iso(7)}, 7)
    saved = tmp_path / "state-before.json"
    shutil.copy(lw.store.state_path, saved)
    lw.tick(8)
    rows = lw.rows()
    assert rows[-1]["summary"].startswith("Needs a person")
    shutil.copy(saved, lw.store.state_path)
    lw.tick(8)
    assert lw.rows() == rows and lw.home(lw.phone)["status"] == "needs_person"


def test_an_event_with_its_own_id_is_one_row_whatever_else_it_says(lw):
    lw.accept(lw.phone)
    lw.say({"type": "outreach_sent", "home": lw.phone, "message_id": "msg-1", "at": iso(4), "text": "Hello"}, 4)
    lw.say({"type": "outreach_sent", "home": lw.phone, "message_id": "msg-1", "at": iso(5)}, 5)       # the same message, reported again
    lw.say({"type": "outreach_sent", "home": lw.phone, "message_id": "msg-2", "at": iso(6)}, 6)       # another message
    assert [(r["at"], r["body"]) for r in lw.rows("quo_text")] == [(iso(4), "Hello"), (iso(6), None)]


# ================================================================ applied once: the same event again changes nothing
SAME_AGAIN = {
    "a text, by its message id": lambda w: {"type": "outreach_sent", "home": w.phone, "message_id": "m-1", "at": iso(30), "text": "Hello"},
    "a call placed, by its call id": lambda w: {"type": "call_attempt", "home": w.phone, "call_id": "c-1", "at": iso(30)},
    "a call result, by its call id": lambda w: {"type": "call_result", "home": w.phone, "call_id": "c-1", "answers": {}, "verified": False, "at": iso(30)},
    "a landlord's message, by its message id": lambda w: {"type": "landlord_message", "home": w.phone, "message_id": "m-2", "text": "Yes", "at": iso(30)},
    "a reply read, by its event id": lambda w: {"type": "landlord_reply", "home": w.phone, "event_id": "e-1", "available": True, "at": iso(30)},
    "a submit, by its event id": lambda w: {"type": "submitted", "homes": [w.phone], "event_id": "e-2", "at": iso(30)},
    "a text with no id, by what it says and when": lambda w: {"type": "outreach_sent", "home": w.phone, "at": iso(30), "text": "Hello"},
    "a call with no id, by when it was placed": lambda w: {"type": "call_attempt", "home": w.phone, "at": iso(30)},
    "a landlord's message with no id, by what it says and when": lambda w: {"type": "landlord_message", "home": w.phone, "text": "Yes", "at": iso(30)},
}


@pytest.mark.parametrize("switches", ["every live switch off", "the live switches on"])
@pytest.mark.parametrize("case", sorted(SAME_AGAIN))
def test_the_same_event_handed_over_again_changes_nothing(case, switches, request):
    """No row, no count, no move: the whole saved state and the whole log are the same after as before."""
    w = request.getfixturevalue("hw" if switches == "every live switch off" else "lw")
    w.accept(w.phone)
    event = SAME_AGAIN[case](w)
    assert w.say(event, 30)["kind"] == "ingest_" + event["type"]
    state, rows = w.store.state_path.read_text(), w.rows()
    for m in (31, 45):
        again = w.say(dict(event), m)                                          # a webhook sent twice, a report made twice
        assert (again["kind"], again["data"]["type"]) == ("ingest_repeat", event["type"]) and "nothing was changed" in again["data"]["why"]
    assert w.store.state_path.read_text() == state and w.rows() == rows
    w.tick(46)
    after = w.rows()
    w.say(dict(event), 47)
    w.tick(48)
    assert w.rows() == after                                                   # and nothing it could have set off later


def test_with_every_live_switch_off_a_text_or_call_reported_twice_is_held_once_and_counted_once(hw):
    hw.accept(hw.phone)
    before = len(hw.rows())
    text = {"type": "outreach_sent", "home": hw.phone, "message_id": "m-1", "at": iso(30)}
    for m, said in ((30, text), (31, text), (32, {**text, "at": iso(32), "text": "Said another way"})):   # one message id: one message
        hw.say(said, m)
    assert len(hw.rows()) == before and hw.home(hw.phone)["facts"]["messages_sent"] == 1
    hw.tick(33)
    assert hw.home(hw.phone)["status"] == "messaged"
    assert [r["summary"] for r in hw.rows("quo_text")] == ["First message to the landlord held: texts are switched off"]   # no follow-up row
    call = {"type": "call_attempt", "home": hw.phone, "call_id": "c-1", "at": iso(34)}
    for m in (34, 35):
        hw.say(call, m)
    result = {"type": "call_result", "home": hw.phone, "call_id": "c-1", "answers": {}, "verified": False, "at": iso(36)}
    for m in (36, 37):
        hw.say(result, m)                                                      # the same call's result is another event, taken once too
    f = hw.home(hw.phone)["facts"]
    assert (f["call_attempts"], f["call_done"]) == (2, True)                   # one for the call placed, one for its result: as before
    assert [r["summary"] for r in hw.rows("sona_call")] == ["Verification call held: calls are switched off", "Call result: the details were not confirmed"]
    hw.say({**text, "message_id": "m-2", "at": iso(60 * 26)}, 60 * 26)         # another message is another event
    assert hw.home(hw.phone)["facts"]["messages_sent"] == 2 and said_sent(hw.rows()) == []


def test_only_an_event_that_can_be_told_apart_is_taken_once(hw):
    hw.accept(hw.phone)
    for m in (30, 31):                                                         # no id and no time: nothing tells the two apart, so both count
        assert hw.say({"type": "call_attempt", "home": hw.phone}, m)["kind"] == "ingest_call_attempt"
    assert hw.home(hw.phone)["facts"]["call_attempts"] == 2
    for decision in ("accept", "decline", "accept"):                           # how things stand, not a count: with no id the last word wins
        hw.say({"type": "human_pick", "home": hw.listing, "decision": decision, "by": "Sam Example", "at": iso(32)}, 33)
    assert hw.home(hw.listing)["facts"]["pick"] == "accept"
    for on in (True, False, True):
        hw.say({"type": "search_switch", "on": on, "by": "Sam Example", "at": iso(34)}, 35)
    assert hw.store.load()["claims"][CLAIM]["facts"]["search_switch"]["on"] is True
    assert hw.store.load()["claims"][CLAIM].get("applied", []) == []          # none of these is remembered


def test_an_event_that_was_refused_is_not_remembered_and_the_memory_is_short(hw, monkeypatch):
    sent = {"type": "person_action", "home": hw.listing, "action": "site_message_sent", "by": "Sam Example", "inbox_id": 7, "at": iso(6)}
    with pytest.raises(ValueError, match="not at the site-message step"):
        hw.say(sent, 6)                                                        # nobody accepted the home yet
    hw.accept(hw.listing, m=7)
    assert hw.say(sent, 9)["kind"] == "ingest_person_action" and hw.home(hw.listing)["facts"]["site_message_sent"] is True
    assert hw.say(sent, 10)["kind"] == "ingest_repeat" and hw.home(hw.listing)["facts"]["messages_sent"] == 1
    monkeypatch.setattr(H, "APPLIED_KEEP", 3)
    for i in range(5):
        hw.say({"type": "landlord_message", "home": hw.listing, "message_id": f"m-{i}", "text": "Hello", "at": iso(11)}, 11)
    kept = hw.store.load()["claims"][CLAIM]["applied"]
    assert len(kept) == 3 and all(k.startswith("applied:") and "m-" not in k and "Sam" not in k for k in kept)   # marks, not the events
    assert hw.say({"type": "landlord_message", "home": hw.listing, "message_id": "m-4", "text": "Hello", "at": iso(11)}, 12)["kind"] == "ingest_repeat"


def test_the_same_inbox_row_read_again_is_done_and_changes_nothing(hw):
    hw.accept(hw.listing)
    assert consume(hw, [inbox_row(hw.listing)]) == ({"applied": 1, "refused": 0}, {7: None})
    state, rows = hw.store.state_path.read_text(), hw.rows()
    assert consume(hw, [inbox_row(hw.listing)], m=30) == ({"applied": 1, "refused": 0}, {7: None})   # its mark was lost, so it came again
    assert hw.store.state_path.read_text() == state and hw.rows() == rows
    assert "a first message was already recorded" in consume(hw, [inbox_row(hw.listing, id_=8)], m=31)[1][8]   # another row for that home is refused


# ================================================================ held: never "sent" while a switch is off
def said_sent(rows):
    """The agent's rows that read as gone out."""
    return [r["summary"] for r in rows if r["actor"] == "agent" and (r["direction"] == "out" or "sent" in r["summary"].lower())]


def test_with_every_live_switch_off_a_text_is_held_not_sent(hw):
    hw.accept(hw.phone)
    r, = hw.rows("quo_text")
    assert (r["direction"], r["actor"], r["home_key"], r["body"]) == ("none", "agent", hw.phone, None)
    assert r["summary"] == "First message to the landlord held: texts are switched off"
    for m in (4, 5, 6):
        hw.tick(m)                                                             # still held: no second row
    hw.say({"type": "outreach_sent", "home": hw.phone, "at": iso(7), "text": "Hello"}, 7)    # reported all the same (a simulation)
    hw.say({"type": "outreach_sent", "home": hw.phone, "at": iso(8)}, 8)
    assert [x["summary"] for x in hw.rows("quo_text")] == ["First message to the landlord held: texts are switched off",
                                                         "Follow-up to the landlord held: texts are switched off"]
    assert said_sent(hw.rows()) == [] and all(x["body"] is None for x in hw.rows("quo_text"))


def test_a_site_message_that_is_held_names_site_messages_not_texts(hw):
    hw.accept(hw.listing)                                                      # no number: only the listing site reaches this landlord
    r, = hw.rows("site_message")
    assert (r["direction"], r["actor"], r["home_key"]) == ("none", "agent", hw.listing)
    assert r["summary"] == "First message to the landlord held: a person sends site messages, not the agent"
    assert "text" not in r["summary"] and said_sent(hw.rows()) == []
    assert hw.home(hw.listing)["waiting_on"] == "the first message to the landlord: ready, held because a person sends site messages, not the agent"
    hw.accept(hw.phone, m=4)                                                   # a landlord with a number: the reason is still the text switch
    assert [x["summary"] for x in hw.rows("quo_text")] == ["First message to the landlord held: texts are switched off"]
    assert hw.home(hw.phone)["waiting_on"] == "the first message to the landlord: ready, held because texts are switched off"
    consume(hw, [inbox_row(hw.listing)])                                       # a person sent it; a day on, the follow-up is held the same way
    hw.tick(8)
    hw.tick(60 * 25)
    assert [x["summary"] for x in hw.rows("site_message") if "held" in x["summary"]] == [
        "First message to the landlord held: a person sends site messages, not the agent",
        "Follow-up to the landlord held: a person sends site messages, not the agent"]


def test_a_site_message_waiting_for_the_search_switch_still_says_so(tmp_path, claims, switch_cfg):
    w = Walk(tmp_path / "w", claims, live(switch_cfg, "quo_texts"), ON)        # nobody turned on Search: that is the reason given
    w.accept(w.listing)
    assert [r["summary"] for r in w.rows("site_message")] == [
        "First message to the landlord held: waiting for someone to turn on Search furnished homes in the map"]
    assert w.home(w.listing)["waiting_on"] == "the first message to the landlord: waiting for someone to turn on Search furnished homes in the map"


def test_with_every_live_switch_off_a_whole_walk_holds_every_outward_step(hw, fx):
    hw.accept(hw.phone)
    hw.say({"type": "outreach_sent", "home": hw.phone, "at": iso(4)}, 4)
    hw.tick(5)
    hw.reply()
    hw.say({"type": "call_attempt", "home": hw.phone, "at": iso(9)}, 9)
    hw.call(fx)
    hw.approve()
    hw.say({"type": "submitted", "homes": [hw.phone], "at": iso(15)}, 15)
    hw.tick(16)
    held = [(r["channel"], r["direction"], r["summary"]) for r in hw.rows() if "held" in r["summary"]]
    assert held == [("quo_text", "none", "First message to the landlord held: texts are switched off"),
                    ("sona_call", "none", "Verification call held: calls are switched off"),
                    ("submit", "none", "Nearsite submission held: Nearsite saves are switched off")]
    assert said_sent(hw.rows()) == []
    assert not [r for r in hw.rows() if r["direction"] == "out"]              # nothing in the log went out
    work = hw.store.load()["work"]
    assert all(w["status"] in ("held_switch_off", "done") for w in work.values() if w["kind"] in H.HELD_WHAT)


@pytest.mark.parametrize("broken", ["env lock off", "master off", "switch off", "no live section", "live is not a table"])
def test_a_switch_that_is_off_or_cannot_be_read_holds(broken, tmp_path, claims, on):
    cfg, env = json.loads(json.dumps(on)), dict(ON)
    if broken == "env lock off":
        env = {}
    elif broken == "master off":
        cfg["live"]["master"] = False
    elif broken == "switch off":
        cfg["live"]["quo_texts"] = False
    elif broken == "no live section":
        del cfg["live"]
    else:
        cfg["live"] = "yes"
    w = Walk(tmp_path / "w", claims, cfg, env)
    w.say({"type": "human_pick", "home": w.phone, "decision": "accept"}, 2)
    w.say({"type": "outreach_sent", "home": w.phone, "at": iso(4), "text": "Hello"}, 4)
    assert [r["summary"] for r in w.rows("quo_text")] == ["First message to the landlord held: texts are switched off"]
    assert said_sent(w.rows()) == []


def test_a_step_waiting_for_the_search_switch_is_held_and_says_why(tmp_path, claims, switch_cfg):
    cfg = live(switch_cfg, "quo_texts")                                       # texts are on, but nobody turned on Search
    w = Walk(tmp_path / "w", claims, cfg, ON)
    w.accept(w.phone)
    assert [r["summary"] for r in w.rows("quo_text")] == [
        "First message to the landlord held: waiting for someone to turn on Search furnished homes in the map"]
    w.say({"type": "search_switch", "on": True, "by": "Sam Example", "at": iso(4)}, 4)
    w.tick(5)
    assert w.store.load()["work"][f"{CLAIM}:{w.phone}:send_outreach:0"]["status"] == "queued"
    w.say({"type": "outreach_sent", "home": w.phone, "at": iso(6)}, 6)
    assert [r["summary"] for r in w.rows("quo_text")][-1] == "First message sent to the landlord"


def test_a_submit_by_email_is_held_in_its_own_words(tmp_path, claims, cfg):
    store = H.LocalStore(tmp_path / "s")
    rec = {**record(claims), "source": "email", "nearsite_claim_id": None, "claim_ref": "EX-100"}
    H.ingest(store, {"type": "claim_new", "claim_record": rec}, at(0), cfg, OFF)
    H.ingest(store, {"type": "submitted", "claim": "EX-100", "homes": ["h1"], "at": iso(1)}, at(1), cfg, OFF)
    r, = store.comms("EX-100")
    assert (r["channel"], r["direction"], r["summary"]) == ("submit", "none", "Email submission held: submitting is switched off")
    H.ingest(store, {"type": "submitted", "claim": "EX-100", "homes": ["h1"], "at": iso(2)}, at(2), live(cfg, "email_send"), ON)
    assert store.comms("EX-100")[-1]["summary"] == "Claim submitted by email with 1 home"


def test_the_simulation_and_the_dry_run_never_log_a_send(tmp_path):
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "harness.py"), "--store", str(tmp_path / "sim"), "simulate"],
                         capture_output=True, text=True, check=True, env={**os.environ, "NEARSITE_AGENT_LIVE": "1"})
    sim = json.loads(out.stdout)
    assert sim["explain"]["stage"] == "submitted" and len(sim["comms"]) >= 6 and said_sent(sim["comms"]) == []
    assert [r["summary"] for r in sim["comms"] if "held" in r["summary"]] == [
        "First message to the landlord held: texts are switched off", "Verification call held: calls are switched off",
        "Nearsite submission held: Nearsite saves are switched off"]
    assert sim["assignments"][CLAIM]["searcher"] == "Example Searcher"
    shown = subprocess.run([sys.executable, str(ROOT / "scripts" / "harness.py"), "--store", str(tmp_path / "sim"), "comms", "--claim", "90003"],
                           capture_output=True, text=True, check=True)
    assert json.loads(shown.stdout) == sim["comms"]
    dry = subprocess.run([sys.executable, str(ROOT / "scripts" / "dry_run.py"), "--out", str(tmp_path / "dry")], capture_output=True, text=True)
    assert dry.returncode == 0, dry.stdout + dry.stderr
    preview = json.loads((tmp_path / "dry" / "dry_run_report.json").read_text())["comms_preview"]
    assert preview["said_sent_by_agent"] == [] and "Site message sent with Send all" in [r["summary"] for r in preview["rows"]]
    assert "held: texts are switched off" in dry.stdout
    held_site = [line for line in dry.stdout.splitlines() if "site_message" in line and "held" in line]
    assert held_site and all("a person sends site messages" in line and "texts" not in line for line in held_site)


def test_the_command_line_shows_the_log_and_takes_inbox_rows(hw, tmp_path):
    hw.accept(hw.listing)
    cli = lambda *a: subprocess.run([sys.executable, str(ROOT / "scripts" / "harness.py"), "--store", str(hw.store.dir), *a],  # noqa: E731
                                    capture_output=True, text=True, check=True, env={k: v for k, v in os.environ.items() if k != "NEARSITE_AGENT_LIVE"})
    assert json.loads(cli("comms").stdout) == hw.rows() and json.loads(cli("assignments").stdout) == hw.store.assignments()
    rows = tmp_path / "rows.json"
    rows.write_text(json.dumps([inbox_row(hw.phone, id_=1), inbox_row(hw.listing, id_=2), inbox_row(hw.listing, id_=3, action="explode")]))
    out = json.loads(cli("inbox", "--event", str(rows), "--now", iso(9)).stdout)
    assert (out["applied"], out["refused"], sorted(out["errors"])) == (1, 2, ["1", "3"])
    assert "not at the site-message step" in out["errors"]["1"] and "action must be" in out["errors"]["3"]
    assert [r["summary"] for r in json.loads(cli("comms", "--claim", "90003").stdout)][-1] == "Site message sent with Send all"
    assert hw.home(hw.listing)["facts"]["site_message_sent"] is True and "site_message_sent" not in hw.home(hw.phone)["facts"]


# ================================================================ assignments: who works a claim
def test_the_assignment_row_is_written_when_the_claim_is_first_worked(tmp_path, claims, cfg):
    store = H.LocalStore(tmp_path / "s")
    H.ingest(store, {"type": "claim_new", "claim_record": record(claims)}, at(0), cfg, OFF)
    assert store.assignments() == {}                                          # nothing has worked it yet
    H.tick(store, cfg, at(1), env=OFF)
    assert store.assignments() == {CLAIM: {"claim_id": CLAIM, "source": "nearsite", "searcher": None, "assigned_at": None, "updated_at": iso(1)}}
    for m in (2, 3):
        H.tick(store, cfg, at(m), env=OFF)
    assert store.assignments()[CLAIM]["updated_at"] == iso(1)                  # nothing changed: the row is not written again


def test_the_assignment_row_follows_the_searcher(hw):
    hw.tick(2)
    assert hw.store.assignments()[CLAIM] == {"claim_id": CLAIM, "source": "nearsite", "searcher": "Sam Example", "assigned_at": iso(0), "updated_at": iso(0)}
    hw.say({"type": "searcher", "searcher": "Sam Example", "by": "Lee Example"}, 5)        # the same person again: no change
    hw.tick(6)
    assert hw.store.assignments()[CLAIM]["updated_at"] == iso(0)
    hw.say({"type": "searcher", "searcher": "Kim Example", "by": "Lee Example"}, 7)
    assert hw.store.assignments()[CLAIM] == {"claim_id": CLAIM, "source": "nearsite", "searcher": "Kim Example", "assigned_at": iso(7), "updated_at": iso(7)}
    hw.say({"type": "searcher", "searcher": None, "by": "Lee Example"}, 9)                   # nobody works it now
    assert hw.store.assignments()[CLAIM] == {"claim_id": CLAIM, "source": "nearsite", "searcher": None, "assigned_at": None, "updated_at": iso(9)}
    assert [r["summary"] for r in hw.rows("system")] == ["Claim assigned to Sam Example", "3 homes assigned to Sam Example", "3 homes assigned to Kim Example",
                                                        "No searcher is named for this claim now"]


def test_the_searcher_and_the_source_can_come_from_the_claim_record(tmp_path, claims, cfg):
    store = H.LocalStore(tmp_path / "s")
    rec = {**record(claims), "source": "email", "nearsite_claim_id": None, "claim_ref": "EX-100", "assigned_to": "Sam Example"}
    H.ingest(store, {"type": "claim_new", "claim_record": rec}, at(0), cfg, OFF)
    H.tick(store, cfg, at(1), env=OFF)
    row = store.assignments()["nearsite:EX-100"]
    assert (row["source"], row["searcher"], row["assigned_at"]) == ("email", "Sam Example", iso(1))


# ================================================================ the inbox item site_message_sent
def inbox_row(hk, id_=7, action="site_message_sent", by="Sam Example", m=6, **payload):
    return {"id": id_, "claim_id": CLAIM, "home_key": hk, "type": "person_action", "payload": {"action": action, **payload},
            "created_by": by, "created_at": iso(m)}


def consume(w, rows, m=7):
    marks = {}
    out = H.consume_inbox(w.store, rows, lambda i, e: marks.__setitem__(i, e), at(m), w.cfg, w.env)
    return out, marks


def test_site_message_sent_moves_the_home_on_and_logs_the_person(hw):
    """Every live switch is off: the person sent it from their own account, so it is logged as sent, by them."""
    hw.accept(hw.listing)
    assert H.site_message_problem(hw.home(hw.listing)) is None and hw.home(hw.listing)["status"] == "accepted"
    out, marks = consume(hw, [inbox_row(hw.listing)])
    assert out == {"applied": 1, "refused": 0} and marks == {7: None}
    f = hw.home(hw.listing)["facts"]
    assert f["site_message_sent"] is True and f["site_message_sent_by"] == "Sam Example" and f["messages_sent"] == 1 and f["last_message_at"] == iso(6)
    r, = [x for x in hw.rows("site_message") if x["direction"] == "out"]
    assert (r["actor"], r["summary"], r["home_key"], r["at"], r["claim_id"]) == ("Sam Example", "Site message sent with Send all", hw.listing, iso(6), CLAIM)
    hw.tick(8)
    h = hw.home(hw.listing)
    assert h["status"] == "messaged" and (h["history"][-1]["from"], h["history"][-1]["to"]) == ("accepted", "messaged")   # the graph's own first-message rule
    assert hw.store.load()["work"][f"{CLAIM}:{hw.listing}:send_outreach:0"]["status"] == "done"


def test_site_message_sent_reads_a_payload_sent_as_text_and_names_nobody_it_does_not_know(hw):
    hw.accept(hw.listing)
    row = {**inbox_row(hw.listing, by=None), "payload": json.dumps({"action": "site_message_sent"})}
    assert consume(hw, [row])[1] == {7: None}
    assert [x["actor"] for x in hw.rows("site_message") if x["direction"] == "out"] == ["a person"]


@pytest.mark.parametrize("by", ["agent", "Agent", " AGENT ", "landlord", "", None, 7])
def test_nobody_is_logged_as_the_agent_for_what_a_person_did(by, hw):
    """With the switches off the agent sent nothing, and no name a row arrives with can make the log say it did."""
    hw.accept(hw.listing)
    assert consume(hw, [inbox_row(hw.listing, by=by)])[1] == {7: None}
    hw.say({"type": "phone_lookup", "home": hw.bare, "by": by, "at": iso(8)}, 8)
    hw.say({"type": "searcher", "searcher": "Kim Example", "by": by, "at": iso(9)}, 9)
    sent, = [x for x in hw.rows("site_message") if x["direction"] == "out"]
    assert sent["actor"] == "a person" and said_sent(hw.rows()) == []
    assert not [x for x in hw.rows() if x["direction"] == "out" and x["actor"] in ("agent", "landlord")]
    assert hw.rows("lookup")[-1]["actor"] in ("a person", "agent") and hw.rows("lookup")[-1]["direction"] == "none"


WRONG_STEP = {
    "it has a number, so the first message is a text": ("phone", "accept", "there is a number for the landlord"),
    "nobody accepted it yet": ("listing", None, "it is at 'suggested'"),
    "it has no listing page": ("bare", "accept", "no listing page"),
    "it was declined": ("listing", "decline", "it is at 'declined'"),
}


@pytest.mark.parametrize("case", sorted(WRONG_STEP))
def test_site_message_sent_for_a_home_not_at_that_step_is_an_error_and_changes_nothing(case, hw):
    which, pick, why = WRONG_STEP[case]
    hk = getattr(hw, which)
    if pick:
        hw.say({"type": "human_pick", "home": hk, "decision": pick}, 2)
        hw.tick(3)
    state, rows, events = hw.store.state_path.read_text(), hw.rows(), hw.store.events()
    out, marks = consume(hw, [inbox_row(hk)])
    assert out == {"applied": 0, "refused": 1}
    assert "not at the site-message step" in marks[7] and why in marks[7] and "Nothing was changed" in marks[7]
    assert hw.store.state_path.read_text() == state and hw.rows() == rows and hw.store.events() == events
    assert "site_message_sent" not in hw.home(hk)["facts"]


def test_site_message_sent_twice_is_taken_once(hw):
    hw.accept(hw.listing)
    out, marks = consume(hw, [inbox_row(hw.listing, id_=7), inbox_row(hw.listing, id_=8, m=7)])
    assert out == {"applied": 1, "refused": 1} and marks[7] is None and "a first message was already recorded" in marks[8]
    hw.tick(9)
    out, marks = consume(hw, [inbox_row(hw.listing, id_=9, m=10)], m=11)
    assert "it is at 'messaged'" in marks[9]
    assert len([x for x in hw.rows("site_message") if x["direction"] == "out"]) == 1 and hw.home(hw.listing)["facts"]["messages_sent"] == 1


def test_the_same_inbox_row_handled_again_after_a_crash_writes_no_second_row(hw, tmp_path):
    hw.accept(hw.listing)
    saved = tmp_path / "state-before.json"
    shutil.copy(hw.store.state_path, saved)
    consume(hw, [inbox_row(hw.listing)])
    rows = hw.rows()
    shutil.copy(saved, hw.store.state_path)                                    # the mark on the row was lost with the state
    assert consume(hw, [inbox_row(hw.listing)], m=30)[1] == {7: None}
    assert hw.rows() == rows and hw.home(hw.listing)["facts"]["site_message_sent"] is True


def test_the_inbox_refuses_what_the_map_may_not_send(hw):
    hw.accept(hw.listing)
    state = hw.store.state_path.read_text()
    rows = [inbox_row(hw.listing, id_=1, action="explode"), {**inbox_row(hw.listing, id_=2), "type": "submitted"},
            inbox_row("no-such-home", id_=3), {**inbox_row(hw.listing, id_=4), "claim_id": "nearsite:11111"},
            {**inbox_row(hw.listing, id_=5), "payload": "[1, 2]"}, {**inbox_row(hw.listing, id_=6), "type": "phone_lookup"}]
    out, marks = consume(hw, rows)
    assert out == {"applied": 0, "refused": 6}
    assert "action must be drop, resume or site_message_sent" in marks[1] and "can't send submitted" in marks[2]
    assert "unknown home" in marks[3] and "unknown claim" in marks[4] and "payload" in marks[5] and "can't send phone_lookup" in marks[6]
    assert hw.store.state_path.read_text() == state
    with pytest.raises(ValueError, match="action must be"):                    # the harness refuses it too, whoever sends it
        hw.say({"type": "person_action", "home": hw.listing, "action": "explode"}, 9)


def test_the_inbox_still_takes_a_pick_a_drop_and_a_send_back(hw):
    key, ev = H.inbox_event({"id": 3, "claim_id": "90003", "home_key": hw.phone, "type": "human_pick", "payload": {"decision": "accept"},
                             "created_by": "Sam Example", "created_at": iso(2)})
    assert key == CLAIM and ev == {"type": "human_pick", "by": "Sam Example", "inbox_id": 3, "acted_at": iso(2), "home": hw.phone, "decision": "accept"}
    out, marks = consume(hw, [{"id": 3, "claim_id": CLAIM, "home_key": hw.phone, "type": "human_pick", "payload": {"decision": "accept"}},
                              {"id": 4, "claim_id": CLAIM, "home_key": None, "type": "submit_pressed", "payload": {}},
                              {"id": 5, "claim_id": CLAIM, "home_key": hw.listing, "type": "human_pick", "payload": {"decision": "maybe"}}])
    assert out == {"applied": 2, "refused": 1} and "decision must be accept or decline" in marks[5]
    assert hw.home(hw.phone)["facts"]["pick"] == "accept" and hw.store.load()["claims"][CLAIM]["facts"]["submit_pressed"] is True
    _, ev = H.inbox_event({"id": 6, "claim_id": CLAIM, "home_key": hw.phone, "type": "person_action", "payload": {"action": "resume", "resume_to": "verified"}})
    assert (ev["action"], ev["resume_to"]) == ("resume", "verified")


# ================================================================ the stores
class Rest:
    """A stand-in for Supabase REST: keeps the rows it is given. `down` names tables that are not there yet."""

    def __init__(self, down=()):
        self.tables, self.calls, self.down = {"agent_state": {}, "agent_work": {}, "agent_events": [], "agent_comms": [], "agent_assignments": {}}, [], set(down)

    def __call__(self, method, path, body):
        table = path.split("/rest/v1/")[1].split("?")[0]
        self.calls.append((method, table))
        if table in self.down:
            raise RuntimeError(f"relation public.{table} does not exist")
        t = self.tables.setdefault(table, [])
        if method == "GET":
            if table == "agent_comms":
                return [{"key": r["key"]} for r in t]
            if table == "agent_state":
                rows = [{"claim_id": k, "state": v["state"]} for k, v in t.items()]
                return [r for r in rows if r["claim_id"] == "__meta__"] if "claim_id=eq.__meta__" in path else rows
            return []
        for row in body:
            if table == "agent_comms":
                assert row["key"] not in {r["key"] for r in t}, "the table refuses a second row with the same key"
                t.append(row)
            elif isinstance(t, dict):
                t[row.get("claim_id") or row["id"]] = row
            else:
                t.append(row)
        return []


def supabase_walk(rest, claims, cfg):
    st = H.SupabaseStore(rest, live(cfg, "supabase_writes"), env=ON)
    H.ingest(st, {"type": "claim_new", "claim_record": record(claims)}, at(0), cfg, OFF)
    H.ingest(st, {"type": "homes_scored", "claim": "90003", "homes": three_homes(claims)}, at(1), cfg, OFF)
    H.ingest(st, {"type": "human_pick", "claim": "90003", "home": three_homes(claims)[0]["home_key"], "decision": "accept"}, at(2), cfg, OFF)
    return st


def test_the_supabase_store_writes_the_log_and_the_assignment_once(claims, cfg):
    rest = Rest()
    st = supabase_walk(rest, claims, cfg)
    r1 = H.tick(st, cfg, at(3), env=OFF)
    assert r1["comms"] == {"written": 1, "assignments": 1, "waiting": 0}
    for m in (4, 5):
        assert H.tick(st, cfg, at(m), env=OFF)["comms"] == {"written": 0, "assignments": 0, "waiting": 0}
    assert [r["summary"] for r in rest.tables["agent_comms"]] == ["3 homes assigned to this claim; no searcher is named yet",
                                                               "First message to the landlord held: texts are switched off"]
    assert all(tuple(r) == CM.COLUMNS and r["claim_id"] == CLAIM for r in rest.tables["agent_comms"])
    assert rest.tables["agent_assignments"] == {CLAIM: {"claim_id": CLAIM, "source": "nearsite", "searcher": None, "assigned_at": None, "updated_at": iso(3)}}
    assert "comms" not in rest.tables["agent_state"]["__meta__"]["state"]     # nothing left waiting
    row = rest.tables["agent_comms"][0]
    assert st.append_comms([row, dict(row)]) == 0 and len(rest.tables["agent_comms"]) == 2   # offered again: the store leaves it out


def test_rows_wait_and_say_why_until_the_tables_are_there(claims, cfg):
    rest = Rest(down={"agent_comms", "agent_assignments"})                    # migration 003 is not applied yet
    st = supabase_walk(rest, claims, cfg)
    r1 = H.tick(st, cfg, at(3), env=OFF)
    assert r1["comms"]["why"] == "the comms log could not be written (RuntimeError)" and r1["comms"]["written"] == 0 and r1["comms"]["waiting"] == 3
    assert rest.tables["agent_state"][CLAIM]["state"]["homes"]              # the claim's state was saved all the same
    assert rest.tables["agent_state"]["__state__:" + CLAIM]["state"]["claim"]["nearsite_claim_id"] == "90003"
    meta = rest.tables["agent_state"]["__meta__"]["state"]
    assert len(meta["comms"]) == 2 and list(meta["assignments"]) == [CLAIM]
    r2 = H.tick(st, cfg, at(4), env=OFF)
    notes = [e for e in rest.tables["agent_events"] if e["kind"] == "comms_not_written"]
    assert len(notes) == 1 and r2["comms"]["waiting"] == 3                     # said once, not on every pass
    rest.down.clear()                                                         # the migration is applied
    r3 = H.tick(st, cfg, at(5), env=OFF)
    assert r3["comms"] == {"written": 2, "assignments": 1, "waiting": 0}
    assert len(rest.tables["agent_comms"]) == 2 and CLAIM in rest.tables["agent_assignments"]
    assert "comms" not in rest.tables["agent_state"]["__meta__"]["state"]
    assert [e["kind"] for e in rest.tables["agent_events"] if e["kind"].startswith("comms_")] == ["comms_not_written", "comms_written_again"]


def test_the_supabase_store_writes_no_log_while_writes_are_off(claims, cfg):
    rest = Rest()
    st = H.SupabaseStore(rest, cfg, env=OFF)
    with pytest.raises(PermissionError):
        st.append_comms([a_row()])
    with pytest.raises(PermissionError):
        st.save_assignments([CM.assignment(claim_id=CLAIM, source="nearsite", searcher=None, assigned_at=None, updated_at=iso(1))])
    assert rest.calls == [] and rest.tables["agent_comms"] == []


class Refusing:
    """A store whose log can't be reached."""

    def __init__(self, store):
        self.store = store

    def __getattr__(self, name):
        if name in ("append_comms", "save_assignments"):
            raise ConnectionError("away")
        return getattr(self.store, name)


def test_waiting_rows_are_capped_and_a_row_gone_bad_is_refused_out_loud(hw, monkeypatch):
    monkeypatch.setattr(H, "COMMS_WAIT_MAX", 5)
    away = Refusing(hw.store)
    state = hw.store.load()
    state["comms"] = [a_row(occurrence=i, at=iso(i)) for i in range(9)]
    hw.store.save(state)
    r = H.tick(away, hw.cfg, at(40), env=OFF)
    assert r["comms"]["waiting"] == 5 and r["comms"]["let_go"] >= 4 and "ConnectionError" in r["comms"]["why"]
    kept = hw.store.load()["comms"]
    assert [x["at"] for x in kept] == sorted(x["at"] for x in kept) and len(kept) == 5       # the newest are kept
    state = hw.store.load()
    state["comms"].insert(0, {"key": "k", "summary": "not a row"})
    state["comms"][-1] = dict(state["comms"][-1], channel="carrier_pigeon")
    hw.store.save(state)
    before = len(hw.store.comms())
    r = H.tick(hw.store, hw.cfg, at(41), env=OFF)
    assert len(r["comms"]["refused"]) == 2 and r["comms"]["written"] == 4 and r["comms"]["waiting"] == 0
    assert len(hw.store.comms()) == before + 4 and [e["kind"] for e in r["events"]].count("comms_row_refused") == 2
    assert all(x["channel"] in CM.CHANNELS for x in hw.store.comms())


# ================================================================ the runtime (one durable thread per claim)
def rt_walk(r, claims, fx, searcher=True):
    hs = three_homes(claims)
    k = hs[0]["home_key"]
    r.start(record(claims), T0)
    if searcher:
        r.send("90003", {"type": "searcher", "searcher": "Sam Example", "by": "Lee Example", "now": iso(0)})
    r.send("90003", {"type": "homes_scored", "homes": hs, "now": iso(1)})
    r.send("90003", {"type": "human_pick", "home": k, "decision": "accept", "now": iso(2)})
    r.send("90003", {"type": "outreach_sent", "home": k, "at": iso(3), "text": "Hello", "now": iso(3)})
    r.send("90003", {"type": "landlord_reply", "home": k, "available": True, "landlord_name": "Pat", "address": "123 Example Pine Ct",
                     "landlord_phone": NUMBER, "call_consent": True, "at": iso(4), "now": iso(4)})
    r.send("90003", {"type": "call_attempt", "home": k, "at": iso(5), "now": iso(5)})
    answers = {x: y for x, y in fx["verified"]["90003:9900000140"].items() if not x.startswith("_")}
    r.send("90003", {"type": "call_result", "home": k, "answers": answers, "verified": True, "at": iso(6), "now": iso(6)})
    r.send("90003", {"type": "submit_pressed", "now": iso(7)})
    r.send("90003", {"type": "approvals", "approvals": {"william": "approved"}, "batch_id": "b1", "acted_at": iso(8), "now": iso(8)})
    r.send("90003", {"type": "submitted", "homes": [k], "at": iso(9), "now": iso(9)})
    return hs


def test_the_runtime_writes_the_same_log_held_while_the_switches_are_off(tmp_path, claims, fx, cfg):
    r, ob, dq = R.local(str(tmp_path / "rt.db"), cfg, OFF)
    rt_walk(r, claims, fx)
    for m in (20, 21, 22):
        r.sweep(["90003"], at(m))                                              # sweeps and replays add nothing
    rows = ob.comms("90003")
    name = cfg["approvals"]["people"]["william"]["name"]
    assert [(x["channel"], x["direction"], x["summary"]) for x in rows] == [
        ("system", "none", "Claim assigned to Sam Example"),
        ("system", "none", "3 homes assigned to Sam Example"),
        ("quo_text", "none", "First message to the landlord held: texts are switched off"),
        ("quo_text", "in", "Landlord reply read: the home is available, gave a number, OK to call"),
        ("sona_call", "none", "Verification call held: calls are switched off"),
        # The runtime takes a step after every event: with one try reported and no result yet, the graph lines up
        # a second try, and that one is held too. Two tries, two rows.
        ("sona_call", "none", "Verification call held: calls are switched off"),
        ("sona_call", "in", "Call result: the landlord confirmed the details"),
        ("approval", "none", f"{name} approved"),
        ("submit", "none", "Nearsite submission held: Nearsite saves are switched off")]
    assert said_sent(rows) == [] and all(x["claim_id"] == CLAIM for x in rows) and ob.comms() == rows
    assert len({x["key"] for x in rows}) == len(rows)
    assert ob.assignments() == {CLAIM: {"claim_id": CLAIM, "source": "nearsite", "searcher": "Sam Example", "assigned_at": iso(0), "updated_at": iso(0)}}
    v = r.app.get_state(r.config("90003")).values
    assert v["comms"] == [] and v["assign"] is None and v["comms_note"] is None   # nothing left waiting
    assert [d["kind"] for d in dq.sent] == ["source_homes"]                       # and nothing outward was handed to an agent


def test_the_runtime_logs_a_send_only_when_that_switch_is_live(tmp_path, claims, fx, on):
    r, ob, _ = R.local(str(tmp_path / "rt.db"), on, ON)
    rt_walk(r, claims, fx, searcher=False)
    rows = ob.comms("90003")
    assert [(x["channel"], x["direction"], x["summary"]) for x in rows if x["direction"] == "out"] == [
        ("quo_text", "out", "First message sent to the landlord"), ("sona_call", "out", "Call placed to the landlord"),
        ("submit", "out", "Claim submitted on Nearsite with 1 home")]
    assert rows[1]["body"] == "Hello" and not [x for x in rows if "held" in x["summary"]]
    assert ob.assignments()[CLAIM]["searcher"] is None and ob.assignments()[CLAIM]["updated_at"] == T0.isoformat()


@pytest.mark.parametrize("switches", ["every live switch off", "the live switches on"])
def test_the_runtime_takes_an_event_with_its_own_id_once(switches, tmp_path, claims, cfg, on):
    r, ob, _ = R.local(str(tmp_path / "rt.db"), *((cfg, OFF) if switches == "every live switch off" else (on, ON)))
    hs = three_homes(claims)
    k = hs[0]["home_key"]
    r.start(record(claims), T0)
    r.send("90003", {"type": "homes_scored", "homes": hs, "now": iso(1)})
    r.send("90003", {"type": "human_pick", "home": k, "decision": "accept", "now": iso(2)})
    home = lambda: r.app.get_state(r.config("90003")).values["c"]["homes"][k]  # noqa: E731
    text = {"type": "outreach_sent", "home": k, "message_id": "m-1", "at": iso(3)}
    r.send("90003", {**text, "now": iso(3)})
    rows, was = ob.comms("90003"), json.dumps(home(), sort_keys=True)
    for m in (4, 5):
        r.send("90003", {**text, "now": iso(m)})                               # the same message, reported again
    assert ob.comms("90003") == rows and json.dumps(home(), sort_keys=True) == was
    assert (home()["facts"]["messages_sent"], home()["status"]) == (1, "messaged")
    assert len([x for x in rows if x["channel"] == "quo_text"]) == 1           # one line for the one message: held, or sent


def test_the_runtime_takes_site_message_sent_from_the_inbox(tmp_path, claims, cfg):
    r, ob, _ = R.local(str(tmp_path / "rt.db"), cfg, OFF)
    hs = three_homes(claims)
    phone, listing = hs[0]["home_key"], hs[1]["home_key"]
    r.start(record(claims), T0)
    r.send("90003", {"type": "homes_scored", "homes": hs, "now": iso(1)})
    for k in (phone, listing):
        r.send("90003", {"type": "human_pick", "home": k, "decision": "accept", "now": iso(2)})
    homes = lambda: r.app.get_state(r.config("90003")).values["c"]["homes"]  # noqa: E731
    before = json.dumps(homes(), sort_keys=True)
    marks = {}
    out = R.consume_inbox(r, [inbox_row(phone, id_=1), inbox_row("nope", id_=2), inbox_row(listing, id_=3, action="explode")],
                          lambda i, e: marks.__setitem__(i, e), now=at(7))
    assert out == {"applied": 0, "refused": 3} and "not at the site-message step" in marks[1] and "unknown home" in marks[2] and "action must be" in marks[3]
    assert json.dumps(homes(), sort_keys=True) == before and not [x for x in ob.comms() if x["channel"] == "site_message" and x["direction"] == "out"]
    out = R.consume_inbox(r, [inbox_row(listing, id_=4), inbox_row(listing, id_=5, m=8)], lambda i, e: marks.__setitem__(i, e), now=at(9))
    assert out == {"applied": 1, "refused": 1} and marks[4] is None and "not at the site-message step" in marks[5]
    h = homes()[listing]
    assert h["status"] == "messaged" and h["facts"]["site_message_sent"] is True and homes()[phone]["status"] == "accepted"
    sent, = [x for x in ob.comms("90003") if x["channel"] == "site_message" and x["direction"] == "out"]
    assert (sent["actor"], sent["summary"], sent["home_key"], sent["at"]) == ("Sam Example", "Site message sent with Send all", listing, iso(6))


def test_a_refused_event_never_stops_the_claims_thread(tmp_path, claims, cfg):
    """A step that fails is handed the same event again on every later resume, so a refused event must never
    fail the step. Runtime.send refuses it before the thread sees it; one that gets past is refused in the log."""
    from langgraph.types import Command
    r, ob, _ = R.local(str(tmp_path / "rt.db"), cfg, OFF)
    hs = three_homes(claims)
    phone = hs[0]["home_key"]
    r.start(record(claims), T0)
    r.send("90003", {"type": "homes_scored", "homes": hs, "now": iso(1)})
    values = lambda: r.app.get_state(r.config("90003")).values  # noqa: E731
    before, steps = json.dumps(values()["c"], sort_keys=True), len(r.timeline("90003"))
    for bad in ({"type": "human_pick", "home": "nope", "decision": "accept"}, {"type": "person_action", "home": phone, "action": "site_message_sent"},
                {"type": "person_action", "home": phone, "action": "explode"}):
        with pytest.raises((KeyError, ValueError)):
            r.send("90003", {**bad, "now": iso(2)})
    assert json.dumps(values()["c"], sort_keys=True) == before and len(r.timeline("90003")) == steps    # the thread never saw them
    r.app.invoke(Command(resume={"type": "human_pick", "home": "nope", "decision": "accept", "now": iso(3)}), r.config("90003"))   # past the door
    refused = [e for e in values()["log"] if e["kind"] == "event_refused"]
    assert len(refused) == 1 and refused[0]["event"] == "human_pick" and "unknown home" in refused[0]["why"]
    assert json.dumps(values()["c"]["homes"], sort_keys=True) == json.dumps(json.loads(before)["homes"], sort_keys=True)
    s = r.send("90003", {"type": "human_pick", "home": phone, "decision": "accept", "now": iso(4)})     # the next event is taken as usual
    assert s["stage"] == "outreach" and values()["c"]["homes"][phone]["status"] == "accepted"
    assert len([e for e in values()["log"] if e["kind"] == "event_refused"]) == 1


class Flaky(R.Outbox):
    """An outbox whose log is away for a while (the tables are not there yet)."""
    down = True

    def _write(self, sql, rows):
        if self.down and "agent_outbox" not in sql:
            raise sqlite3.OperationalError("no such table")
        return super()._write(sql, rows)


def test_the_runtime_keeps_rows_waiting_while_the_log_is_away(tmp_path, claims, cfg):
    from langgraph.checkpoint.sqlite import SqliteSaver
    path = str(tmp_path / "rt.db")
    saver = SqliteSaver(sqlite3.connect(path, check_same_thread=False))
    saver.setup()
    ob = Flaky(conn=sqlite3.connect(path, check_same_thread=False))
    r = R.Runtime(R.build(saver, ob, None, cfg, OFF), cfg=cfg)
    hs = three_homes(claims)
    r.start(record(claims), T0)
    r.send("90003", {"type": "homes_scored", "homes": hs, "now": iso(1)})
    s = r.send("90003", {"type": "human_pick", "home": hs[0]["home_key"], "decision": "accept", "now": iso(2)})
    assert s["stage"] == "outreach"                                            # the claim moves on; only the log waits
    v = r.app.get_state(r.config("90003")).values
    assert [x["summary"] for x in v["comms"]] == ["3 homes assigned to this claim; no searcher is named yet",
                                                  "First message to the landlord held: texts are switched off"]
    assert v["assign"]["claim_id"] == CLAIM and v["comms_note"] == "the comms log could not be written (OperationalError)"
    assert [e["kind"] for e in v["log"]].count("comms_not_written") == 1 and ob.comms() == []
    ob.down = False
    r.sweep(["90003"], at(3))
    v = r.app.get_state(r.config("90003")).values
    assert v["comms"] == [] and v["assign"] is None and v["comms_note"] is None and "comms_written_again" in [e["kind"] for e in v["log"]]
    assert len(ob.comms("90003")) == 2 and CLAIM in ob.assignments()
    r.sweep(["90003"], at(4))
    assert len(ob.comms("90003")) == 2


def test_the_outbox_log_takes_a_key_once(tmp_path):
    ob = R.Outbox(conn=sqlite3.connect(str(tmp_path / "o.db")))
    one, two = a_row(occurrence=1, at=iso(2)), a_row(occurrence=2, at=iso(1), home_key="h1", body="Hello")
    assert ob.log([one, two]) == 2 and ob.log([one]) == 0 and ob.log([dict(one, summary="Said again, differently"), two]) == 0
    assert ob.comms() == [two, one] and ob.comms("90003") == [two, one] and ob.comms("nearsite:1") == []
    a = CM.assignment(claim_id=CLAIM, source="nearsite", searcher=None, assigned_at=None, updated_at=iso(1))
    b = CM.assignment(claim_id=CLAIM, source="nearsite", searcher="Sam Example", assigned_at=iso(2), updated_at=iso(2))
    ob.assign(a)
    ob.assign(b)
    assert ob.assignments() == {CLAIM: b}                                      # one row per claim: the newer one stands


PG = os.environ.get("NEARSITE_TEST_PG")


@pytest.mark.skipif(not PG, reason="set NEARSITE_TEST_PG to a throwaway Postgres to run")
def test_the_outbox_log_on_real_postgres():
    """Migration 003 on a real Postgres, written through the same statements the production runtime uses."""
    import psycopg
    with psycopg.connect(PG, autocommit=True) as c:
        c.execute("drop table if exists public.agent_comms cascade")
        c.execute("drop table if exists public.agent_assignments cascade")
    ob = R.Outbox(pg=psycopg.connect(PG))
    one, two = a_row(occurrence=1, at=iso(2)), a_row(occurrence=2, at=iso(1), home_key="h1", body="Hello")
    with pytest.raises(psycopg.Error):                                         # the tables are not there yet
        ob.log([one])
    with psycopg.connect(PG, autocommit=True) as c:
        c.execute((ROOT / "migrations" / "003_comms_and_assignments.sql").read_text())
    assert ob.log([one, two]) == 2 and ob.log([one, two]) == 0                 # the failed write did not block the connection
    got = ob.comms("90003")
    assert [x["key"] for x in got] == [two["key"], one["key"]] and got[0]["body"] == "Hello"
    assert datetime.fromisoformat(got[0]["at"]) == at(1)
    b = CM.assignment(claim_id=CLAIM, source="nearsite", searcher="Sam Example", assigned_at=iso(2), updated_at=iso(2))
    ob.assign(CM.assignment(claim_id=CLAIM, source="nearsite", searcher=None, assigned_at=None, updated_at=iso(1)))
    ob.assign(b)
    assert ob.assignments()[CLAIM]["searcher"] == "Sam Example"
    with psycopg.connect(PG, autocommit=True) as c:
        for sql in ("update public.agent_comms set summary = 'x'", "delete from public.agent_comms", "truncate public.agent_comms"):
            with pytest.raises(psycopg.Error, match="append-only"):
                c.execute(sql)
