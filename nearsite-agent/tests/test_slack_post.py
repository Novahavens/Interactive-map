"""The approval card is posted as the Nova Havens Claims app, so William's press reaches the approval handler."""
import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "hooks"))
import live_gate as G  # noqa: E402
from nearsite_core import config, slack_card, slack_post as SP  # noqa: E402

ON = {"NEARSITE_AGENT_LIVE": "1", SP.TOKEN_ENV: "xoxb-0000000000-example-token"}
CHANNEL = "C0EXAMPLE01"


@pytest.fixture
def cfg():
    c = copy.deepcopy(config.load(config.CONFIG_PATH))
    c["live"]["master"] = c["live"]["slack_posts"] = True
    c["approvals"]["slack_channel"] = CHANNEL
    return c


@pytest.fixture
def card(cfg):
    items = [{"claim": {"nearsite_claim_id": "90003", "company": "Example", "city": "Austin", "state": "TX", "beds": 2,
                        "move_in": "2027-01-05", "move_out": "2027-03-05"},
              "homes": [{"address": "1 Example St", "distance_mi": 2.1, "checker_passed": True,
                         "quote": {"quote_per_day": 150, "markup_monthly": 900}}]}]
    return {**slack_card.build("batch-example-abc", items, cfg), "derived": True}


class Sent:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, body, token):
        self.calls.append((body, token))
        return self.answer


def test_the_card_goes_out_as_the_app_to_the_configured_channel(card, cfg):
    send = Sent({"ok": True, "channel": CHANNEL, "ts": "1796755383.295299"})
    r = SP.post_card(card, cfg, ON, send)
    assert r == {"posted": True, "channel": CHANNEL, "ts": "1796755383.295299", "problems": []}
    (body, token), = send.calls
    assert token == ON[SP.TOKEN_ENV] and body["channel"] == CHANNEL and body["blocks"] == card["blocks"]
    assert any(b.get("block_id", "").startswith("nearsite_approval:") for b in body["blocks"])


@pytest.mark.parametrize("change,why", [
    (lambda c, e: c["live"].update(slack_posts=False), "Slack posts are switched off"),
    (lambda c, e: c["live"].update(master=False), "Slack posts are switched off"),
    (lambda c, e: e.pop("NEARSITE_AGENT_LIVE"), "Slack posts are switched off"),
    (lambda c, e: c["approvals"].pop("slack_channel"), "approvals.slack_channel is not set"),
    (lambda c, e: c["approvals"].update(slack_channel="#claims-test"), "approvals.slack_channel is not set"),
    (lambda c, e: e.pop(SP.TOKEN_ENV), "NEARSITE_SLACK_BOT_TOKEN is not set"),
    (lambda c, e: e.update({SP.TOKEN_ENV: "xoxp-a-person-token-0000"}), "NEARSITE_SLACK_BOT_TOKEN is not set"),
])
def test_nothing_is_posted_unless_every_lock_and_setting_is_there(change, why, card, cfg):
    env = dict(ON)
    change(cfg, env)
    send = Sent({"ok": True})
    r = SP.post_card(card, cfg, env, send)
    assert r["posted"] is False and send.calls == [] and any(why in p for p in r["problems"])


def test_only_a_derived_approval_card_is_posted(card, cfg):
    send = Sent({"ok": True})
    assert SP.post_card({"text": "hello", "blocks": []}, cfg, ON, send)["posted"] is False
    assert SP.post_card({**card, "derived": False}, cfg, ON, send)["posted"] is False
    assert send.calls == []


def test_a_slack_refusal_is_reported_without_the_token(card, cfg):
    r = SP.post_card(card, cfg, ON, Sent({"ok": False, "error": "not_in_channel"}))
    assert r["posted"] is False and "not_in_channel" in r["problems"][0] and "/invite" in r["problems"][0]
    assert ON[SP.TOKEN_ENV] not in repr(r)

    def down(body, token):
        raise OSError("network down " + token)
    r = SP.post_card(card, cfg, ON, down)
    assert r["posted"] is False and ON[SP.TOKEN_ENV] not in repr(r)


def test_the_gate_refuses_the_card_through_a_slack_connection(card):
    for tool, inp in (("mcp__Slack__slack_send_message", {"channel_id": CHANNEL, "message": card["text"]}),
                      ("mcp__slack__slack_send_message", {"channel": CHANNEL, "blocks": card["blocks"]})):
        d = G.decide(tool, inp, env=ON, cfg=None)
        assert d["decision"] == "deny" and "ns.py slack-post" in d["reason"]


def test_the_gate_holds_ns_slack_post_behind_the_slack_switch(tmp_path):
    d = G.decide("Bash", {"command": "python3 scripts/ns.py slack-post --card card.json"}, env={}, state_dir=tmp_path)
    assert d["decision"] == "deny" and "slack_posts is off" in d["reason"]
    d = G.decide("Bash", {"command": "python3 scripts/ns.py slack-card --items items.json"}, env={}, state_dir=tmp_path)
    assert d["decision"] == "allow"
