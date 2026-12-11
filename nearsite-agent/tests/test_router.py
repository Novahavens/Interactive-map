import json
from datetime import datetime, timedelta, timezone

import pytest

from nearsite_core import router as Rt, runtime as R
from test_runtime import T0, at, homes, rec, walk_to_ready  # noqa: F401


class _Clock(datetime):
    """Router events carry no time of their own (they use the wall clock), so pin it just after the test's
    events: the fixture claims expire in late 2026 and a real clock would expire them mid-test."""
    @classmethod
    def now(cls, tz=None):
        return T0 + timedelta(hours=1)


@pytest.fixture
def rt(tmp_path, cfg, monkeypatch):
    monkeypatch.setattr(R, "datetime", _Clock)
    r, *_ = R.local(str(tmp_path / "rt.db"), cfg, {})
    return r


def test_inbox_rows_resume_the_right_claim_once(rt, claims):
    rt.start(rec(claims), T0)
    rt.send("90003", {"type": "homes_scored", "homes": homes(claims), "now": at(1)})
    k = homes(claims)[0]["home_key"]
    marks = {}
    rows = [{"id": 2, "claim_id": "nearsite:90003", "home_key": homes(claims)[1]["home_key"], "type": "human_pick", "payload": {"decision": "decline"}, "created_at": at(2)},
            {"id": 1, "claim_id": "nearsite:90003", "home_key": k, "type": "human_pick", "payload": json.dumps({"decision": "accept"}), "created_by": "Will", "created_at": at(2)},
            {"id": 3, "claim_id": "nearsite:90003", "home_key": k, "type": "submitted", "payload": {}},
            {"id": 4, "claim_id": "nearsite:90003", "home_key": "nope", "type": "human_pick", "payload": {"decision": "accept"}, "created_at": at(2)}]
    out = Rt.consume_inbox(rt, rows, lambda i, e: marks.__setitem__(i, e), now=T0 + timedelta(minutes=2))
    assert out == {"applied": 2, "refused": 2}
    assert marks[1] is None and marks[2] is None and "can't send submitted" in marks[3] and "unknown home" in marks[4]
    v = rt.app.get_state(rt.config("90003")).values["c"]["homes"]
    assert v[k]["status"] == "accepted" and v[homes(claims)[1]["home_key"]]["status"] == "declined"


def test_williams_press_alone_unlocks_submit_and_no_one_elses_counts(rt, claims, fx, cfg):
    walk_to_ready(rt, claims, fx)
    rt.send("90003", {"type": "submit_pressed", "now": at(6)})
    W = cfg["approvals"]["people"]["william"]["slack_user"]
    batch = {"batch_id": "b1", "claims": ["nearsite:90003"]}
    rows = [{"batch_id": "b1", "person": "former", "action": "approve", "slack_user": "U00000000B2", "pressed_at": at(7)},
            {"batch_id": "b1", "person": "william", "action": "approve", "slack_user": "UIMPOSTER", "pressed_at": at(7)}]
    r = Rt.on_approvals(rt, batch, rows, cfg, now=T0 + timedelta(minutes=7))
    assert r["approvals"] == {"william": "waiting"}
    assert "nearsite:90003:-:submit_claim:0" not in rt.status("90003")["work"]
    rows.append({"batch_id": "b1", "person": "william", "action": "approve", "slack_user": W, "pressed_at": at(8)})
    r = Rt.on_approvals(rt, batch, rows, cfg, now=T0 + timedelta(minutes=8))
    assert r["approvals"] == {"william": "approved"}
    assert rt.status("90003")["work"]["nearsite:90003:-:submit_claim:0"] == "held_switch_off"


def test_quo_stop_drops_the_home_at_once(rt, claims):
    rt.start(rec(claims), T0)
    rt.send("90003", {"type": "homes_scored", "homes": homes(claims), "now": at(1)})
    k = homes(claims)[0]["home_key"]
    rt.send("90003", {"type": "human_pick", "home": k, "decision": "accept", "now": at(2)})
    rt.send("90003", {"type": "outreach_sent", "home": k, "at": at(3), "now": at(3)})
    find = lambda phone: ("nearsite:90003", k) if phone == "+15550100000" else None  # noqa: E731
    assert Rt.from_quo_message({"type": "message.received", "data": {"object": {"from": "+19999999999", "text": "hi"}}}, find) is None
    key, ev = Rt.from_quo_message({"type": "message.received", "data": {"object": {"from": "+15550100000", "text": "STOP"}}}, find)
    rt.send(key, {**ev, "now": at(4)})
    assert rt.app.get_state(rt.config(key)).values["c"]["homes"][k]["status"] == "dropped"


def test_a_quo_webhook_sent_again_is_one_message(rt, claims):
    """Quo sends a webhook again when it gets no answer in time. The message's own id makes it one event."""
    rt.start(rec(claims), T0)
    rt.send("90003", {"type": "homes_scored", "homes": homes(claims), "now": at(1)})
    k = homes(claims)[0]["home_key"]
    rt.send("90003", {"type": "human_pick", "home": k, "decision": "accept", "now": at(2)})
    rt.send("90003", {"type": "outreach_sent", "home": k, "at": at(3), "now": at(3)})
    find = lambda phone: ("nearsite:90003", k) if phone == "+15550100000" else None  # noqa: E731
    hook = lambda id_, text: {"type": "message.received", "data": {"object": {"id": id_, "from": "+15550100000", "text": text, "createdAt": at(4)}}}  # noqa: E731
    key, ev = Rt.from_quo_message(hook("EXAMPLE-MSG-1", "Yes it is free"), find)
    assert ev == {"type": "landlord_message", "home": k, "text": "Yes it is free", "at": at(4), "message_id": "EXAMPLE-MSG-1"}
    for m in (4, 5, 6):
        rt.send(key, {**Rt.from_quo_message(hook("EXAMPLE-MSG-1", "Yes it is free"), find)[1], "now": at(m)})
    said = lambda: rt.app.get_state(rt.config(key)).values["c"]["homes"][k]["facts"]["unparsed_messages"]  # noqa: E731
    assert [x["text"] for x in said()] == ["Yes it is free"]
    rt.send(key, {**Rt.from_quo_message(hook("EXAMPLE-MSG-2", "Yes it is free"), find)[1], "now": at(7)})   # another message that says the same
    assert [x["text"] for x in said()] == ["Yes it is free", "Yes it is free"]
    assert "message_id" not in Rt.from_quo_message({"type": "message.received", "data": {"object": {"from": "+15550100000", "text": "hi"}}}, find)[1]


def test_a_normal_reply_queues_the_outreach_agent_to_read_it(rt, claims):
    rt.start(rec(claims), T0)
    rt.send("90003", {"type": "homes_scored", "homes": homes(claims), "now": at(1)})
    k = homes(claims)[0]["home_key"]
    rt.send("90003", {"type": "human_pick", "home": k, "decision": "accept", "now": at(2)})
    rt.send("90003", {"type": "outreach_sent", "home": k, "at": at(3), "now": at(3)})
    s = rt.send("90003", {"type": "landlord_message", "home": k, "text": "Yes it's free, I'm Pat, call me anytime", "now": at(4)})
    assert any(":parse_reply:" in w and st in ("in_progress", "queued") for w, st in s["work"].items())
    s = rt.send("90003", {"type": "landlord_reply", "home": k, "available": True, "landlord_name": "Pat", "address": "1 Main St",
                          "landlord_phone": "+15550100000", "call_consent": True, "now": at(5)})
    assert s["waiting_for"]["homes"][k]["status"] == "ok_to_call"
    assert all(st == "done" for w, st in s["work"].items() if ":parse_reply:" in w)


def test_projection_is_written_for_the_map(tmp_path, claims, cfg):
    seen = {}
    r, *_ = R.local(str(tmp_path / "p.db"), cfg, {})
    r.project = lambda key, proj: seen.__setitem__(key, proj)
    r.start(rec(claims), T0)
    r.send("90003", {"type": "homes_scored", "homes": homes(claims), "now": at(1)})
    p = seen["nearsite:90003"]
    assert p["stage"] == "sourcing" and len(p["homes"]) == 3 and p["homes"][homes(claims)[0]["home_key"]]["label"].startswith("Suggested")


def test_a_row_queued_before_expiry_sends_nothing_after_it(rt, claims):
    """Vercel review, 1 Dec 2026: the row's own time must not stand in for the clock, or a tick queued before the
    request expired could send outreach after it."""
    rt.start(rec(claims), T0)
    rt.send("90003", {"type": "homes_scored", "homes": homes(claims), "now": at(1)})
    k = homes(claims)[0]["home_key"]
    row = {"id": 1, "claim_id": "nearsite:90003", "home_key": k, "type": "human_pick", "payload": {"decision": "accept"}, "created_at": at(2)}
    _, ev = Rt.from_inbox(row)
    assert "now" not in ev and ev["acted_at"] == at(2)
    later = T0 + timedelta(days=60)
    Rt.consume_inbox(rt, [row], lambda i, e: None, now=later)
    st = rt.status("90003")
    assert not any(":send_outreach:" in w and v in ("queued", "in_progress", "ready") for w, v in st["work"].items())
    assert rt.app.get_state(rt.config("90003")).values["c"]["homes"][k]["status"] != "accepted"
