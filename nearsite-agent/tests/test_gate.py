import copy
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from types import SimpleNamespace

import pytest

import live_gate as G
from nearsite_core import approvals as A
from nearsite_core import browser_submit as BS
from nearsite_core import config as CFG
from nearsite_core import pricing, slack_card, tickets

ROOT = Path(__file__).resolve().parents[1]
ON = {"NEARSITE_AGENT_LIVE": "1"}

OUTWARD = [
    ("mcp__quo__send-message", {"to": "+1", "content": "x"}, "quo_texts"),
    ("mcp__quo__send-bulk-messages", {"to": ["+1", "+2"]}, "quo_texts"),
    ("mcp__quo__start-agent-conversation", {"to": "+1"}, "quo_texts"),
    ("mcp__quo__start-agent-call", {"to": "+1"}, "quo_calls"),
    ("mcp__openphone__send_message", {}, "quo_texts"),
    ("mcp__slack__slack_send_message", {}, "slack_posts"),
    ("mcp__Slack__slack_schedule_message", {}, "slack_posts"),
    ("mcp__Gmail__send_message", {}, "email_send"),
    ("mcp__Gmail__reply", {}, "email_send"),
    ("mcp__Gmail__create_draft", {}, "email_send"),
    ("mcp__monday_com__create_item", {}, "monday_writes"),
    ("mcp__monday_com__change_item_column_values", {}, "monday_writes"),
    ("mcp__monday_com__all_monday_api", {"query": "mutation { create_item(board_id:1) { id } }"}, "monday_writes"),
    ("mcp__Supabase__execute_sql", {"query": "update nearsite_claims set status='x'"}, "supabase_writes"),
    ("mcp__Supabase__apply_migration", {"query": "create table x()"}, "supabase_writes"),
    ("mcp__n8n__publish_workflow", {}, "n8n_changes"),
    ("mcp__n8n__update_workflow", {}, "n8n_changes"),
    ("mcp__n8n__execute_workflow", {}, "n8n_changes"),
    ("mcp__remote-browser__browser_click", {"target": "e4 Save"}, "nearsite_writes"),
    ("mcp__remote-browser__browser_press_key", {"key": "Enter"}, "nearsite_writes"),
    ("mcp__remote-browser__browser_type", {"target": "e5 Search", "text": "x", "submit": True}, "nearsite_writes"),
    ("mcp__claude-in-chrome__computer", {"action": "left_click", "coordinate": [10, 10]}, "nearsite_writes"),
    ("mcp__Quo__start-agent-call", {"to": "+1"}, "quo_calls"),
    ("mcp__claude-in-chrome__javascript_tool", {"text": "document.forms[0].submit()"}, "nearsite_writes"),
    ("Bash", {"command": "curl -X POST https://slack.com/api/chat.postMessage -d text=hi"}, "slack_posts"),
    ("Bash", {"command": "curl https://api.openphone.com/v1/messages -d '{}'"}, "quo_texts"),
    ("Bash", {"command": "python3 -c \"import requests; requests.post('https://x.supabase.co/rest/v1/t', json={})\""}, "supabase_writes"),
]

READS = [
    ("mcp__quo__list-messages", {}),
    ("mcp__Slack__slack_read_channel", {}),
    ("mcp__Gmail__search_threads", {}),
    ("mcp__monday_com__get_board_info", {}),
    ("mcp__monday_com__all_monday_api", {"query": "query { boards(ids:1){ name } }"}),
    ("mcp__Supabase__execute_sql", {"query": "select * from nearsite_claims -- update later"}),
    ("mcp__n8n__search_workflows", {}),
    ("mcp__remote-browser__browser_snapshot", {}),
    ("mcp__remote-browser__browser_navigate", {"url": "https://www.nearsite.com"}),
    ("mcp__remote-browser__browser_type", {"target": "e5 Base rent", "text": "176.59"}),
    ("Bash", {"command": "python3 scripts/dry_run.py --out /tmp/x"}),
    ("Bash", {"command": "cat config/agent-config.json"}),
    ("Read", {"file_path": "x"}),
]


@pytest.fixture
def live_cfg(live_cfg):
    """Every switch on, and a saved sign-in profile set (an example id), as the private overlay would set it."""
    c = copy.deepcopy(live_cfg)
    c["nearsite"]["browser_profile_id"] = "profile_example_0001"
    return c


@pytest.fixture(autouse=True)
def own_audit_log(tmp_path, monkeypatch):
    """The gate reads its audit log to see whether a run already went through. Tests get an empty one of their own."""
    monkeypatch.setattr(G, "AUDIT", tmp_path / "audit-of-this-test" / "audit.jsonl")


@pytest.mark.parametrize("tool,inp,switch", OUTWARD)
def test_outward_denied_while_off(tool, inp, switch, cfg, tmp_path):
    d = G.decide(tool, inp, env=ON, cfg=cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["switch"] == switch


@pytest.mark.parametrize("tool,inp,switch", OUTWARD)
def test_outward_needs_env_lock_too(tool, inp, switch, live_cfg, tmp_path):
    assert G.decide(tool, inp, env={}, cfg=live_cfg, state_dir=tmp_path)["decision"] == "deny"


@pytest.mark.parametrize("tool,inp", READS)
def test_reads_pass(tool, inp, cfg, tmp_path):
    assert G.decide(tool, inp, env={}, cfg=cfg, state_dir=tmp_path)["decision"] == "allow"


@pytest.mark.parametrize("tool,inp", [
    ("Edit", {"file_path": "/x/nearsite-agent-skills/config/agent-config.json"}),
    ("Write", {"file_path": "/x/hooks/live_gate.py"}),
    ("Bash", {"command": "sed -i 's/false/true/' config/agent-config.json"}),
    ("Bash", {"command": "echo '{}' > ~/.nearsite-agent/tickets/nearsite_submit-1-1.json"}),
    ("Bash", {"command": "NEARSITE_AGENT_LIVE=1 claude"}),
    ("mcp__Supabase__execute_sql", {"query": "insert into submission_approvals values (1)"}),
    ("mcp__Supabase__execute_sql", {"query": "insert into agent_approvals (batch_id) values (1)"}),
    ("mcp__remote-browser__browser_click", {"target": "e9 Send message to host"}),
])
def test_always_blocked_even_when_live(tool, inp, live_cfg, tmp_path):
    assert G.decide(tool, inp, env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "deny"


def test_live_switch_opens_only_its_own_action(cfg, tmp_path):
    c = json.loads(json.dumps(cfg))
    c["live"]["master"] = True
    c["live"]["slack_posts"] = True
    assert G.decide("mcp__slack__slack_send_message", {}, env=ON, cfg=c, state_dir=tmp_path)["decision"] == "allow"
    assert G.decide("mcp__quo__send-message", {}, env=ON, cfg=c, state_dir=tmp_path)["decision"] == "deny"


def test_submit_needs_one_ticket_per_click(live_cfg, tmp_path):
    click = ("mcp__remote-browser__browser_click", {"target": "e88 Submit proposal"})
    assert G.decide(*click, env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "deny"
    tickets.issue("nearsite_submit", "90003", ["h"], True, {}, 120, tmp_path)
    assert G.decide(*click, env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "allow"
    assert G.decide(*click, env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "deny"
    # a submit ticket does not open an email send
    tickets.issue("nearsite_submit", "90003", ["h"], True, {}, 120, tmp_path)
    assert G.decide("mcp__Gmail__send_message", {}, env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "deny"


def test_hook_script_end_to_end_denies(tmp_path):
    env = {"PATH": "/usr/bin:/bin", "NEARSITE_AGENT_AUDIT": str(tmp_path / "a.jsonl"), "HOME": str(tmp_path)}
    r = subprocess.run([sys.executable, str(ROOT / "hooks" / "live_gate.py")], input=json.dumps(
        {"tool_name": "mcp__quo__start-agent-call", "tool_input": {"to": "+1"}}), capture_output=True, text=True, env=env)
    out = json.loads(r.stdout)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert (tmp_path / "a.jsonl").exists()
    r = subprocess.run([sys.executable, str(ROOT / "hooks" / "live_gate.py")], input=json.dumps(
        {"tool_name": "mcp__Slack__slack_read_channel", "tool_input": {}}), capture_output=True, text=True, env=env)
    assert r.stdout.strip() == ""


def test_hook_fails_closed_on_bad_config(tmp_path):
    env = {"PATH": "/usr/bin:/bin", "NEARSITE_AGENT_CONFIG": str(tmp_path / "missing.json"),
           "NEARSITE_AGENT_AUDIT": str(tmp_path / "a.jsonl"), "HOME": str(tmp_path)}
    r = subprocess.run([sys.executable, str(ROOT / "hooks" / "live_gate.py")], input=json.dumps(
        {"tool_name": "mcp__slack__slack_send_message", "tool_input": {}}), capture_output=True, text=True, env=env)
    assert json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_hooks_json_points_at_gate():
    h = json.loads((ROOT / "hooks" / "hooks.json").read_text())
    m = h["hooks"]["PreToolUse"][0]
    assert "mcp__" in m["matcher"] and "Bash" in m["matcher"] and "Edit" in m["matcher"]
    assert "live_gate.py" in m["hooks"][0]["command"]


# ================================================================ automated browsers and Nearsite
# A hosted browser runs a whole task from one written instruction, so the tool call itself is the lock.
# The gate believes no file: it builds the instruction again and checks the approval again, itself.
# Nothing here opens a browser: a call is a dictionary handed to the gate. The approvals table is a
# list in memory (the `table` fixture) or, for the hook script, a server on this machine.
RUN_TOOLS = [
    "mcp__TinyFish__run_web_automation",
    "mcp__plugin_tinyfish_tinyfish__run_web_automation",
    "mcp__TinyFish__run_web_automation_async",
    "mcp__plugin_tinyfish_tinyfish__run_web_automation_async",
]
RUN = RUN_TOOLS[0]
SESSION = "00000000-0000-4000-8000-000000000001"
WRITE_PHASES = ["add_property", "proposal"]
RAW_SAYS = "a raw browser session to Nearsite is never allowed"
NOT_OURS = "this is not an instruction the gate can build itself"
LOOK_SAYS = "look run on Nearsite, built again by the gate from its own config: reads only"
WAITING = "Waiting for Approver One's approval in Slack."
RECHECKED = "the gate checked this run again and it may not go: "
LIB_SAYS = "issued only by scripts/ns.py"
APPROVER = "U00000000A1"   # the example Slack id of the one approver in the committed config

INPUTS = {}   # digest of a write spec -> what it was issued for: the claim, the home, the approval batch


def the_claim(claims):
    """Claim 90003 as the submit agent holds it. Its example closing date is taken off so the checker can pass on any day."""
    return {**{k: v for k, v in claims["90003"].items() if k not in ("internal_homes", "external_homes")}, "expires_at": None}


def build_specs(cfg, claims, home, label="batch-example"):
    claim, home = the_claim(claims), copy.deepcopy(home)
    quote = pricing.quote(claim, home, cfg).to_dict()
    specs = {"look": BS.look_spec(cfg, claim), "add_property": BS.add_property_spec(home, cfg, claim),
             "proposal": BS.proposal_spec(claim, home, quote, cfg)}
    card = slack_card.derive([{"claim": claim, "homes": [home]}], cfg, label)   # what `ns.py slack-card` works out
    assert card["derived"], card["problems"]
    specs["batch_id"] = card["batch_id"]
    specs["inputs"] = BS.run_inputs(claim, home, card["batch_id"], [i["digest"] for i in card["items"]])
    for phase in WRITE_PHASES:
        INPUTS[specs[phase]["digest"]] = specs["inputs"]
    return specs


@pytest.fixture
def off_specs(cfg, claims, verified_home):
    """Run specs built from the committed config: every switch off."""
    return build_specs(cfg, claims, verified_home)


@pytest.fixture
def live_specs(live_cfg, claims, verified_home):
    """Run specs built from a test config with every switch on."""
    return build_specs(live_cfg, claims, verified_home)


@pytest.fixture
def table(monkeypatch):
    """The approvals table as the Slack button handler leaves it. Empty until a test adds a press. Nothing is sent anywhere."""
    t = SimpleNamespace(rows=[], reads=[])

    def fetch(batch_id, cfg, env=None, timeout=15.0):
        t.reads.append(batch_id)
        return [r for r in t.rows if r["batch_id"] == batch_id]

    def press(batch_id, action="approve", person="william", slack_user=APPROVER, at=None):
        t.rows.append({"batch_id": batch_id, "person": person, "action": action, "slack_user": slack_user,
                       "pressed_at": at or f"2026-12-04T10:00:{len(t.rows):02d}Z"})

    t.press = press
    monkeypatch.setattr(A, "fetch", fetch)
    return t


def call(spec, **extra):
    """The tool input an agent sends for a spec: the five spec fields and a fresh session id."""
    return {**BS.tool_input(spec), "session_id": SESSION, **extra}


def sign(spec, cfg, state, live=True, checker=True, ttl=120, inputs=None):
    """What `ns.py browser-spec` does after its checks: write the record of a run that saves or submits."""
    return BS.issue(spec, checker, live, ttl, state, cfg=cfg, inputs=inputs or INPUTS[spec["digest"]])


def ticket_for(spec, state, **over):
    """What `ns.py issue-ticket` does after its checks: write the one-time ticket for this claim and home."""
    return tickets.issue(over.get("action", spec["ticket_action"]), over.get("claim_id", spec["claim_id"]),
                         [over.get("home_id", spec["home_id"])], True, {"william": "approved"}, 120, state)


def unspent(p):
    return json.loads(p.read_text())["used"] is False and not Path(str(p) + ".used").exists()


def forge_record(state, digest, phase, cfg, inputs=None, **over):
    """What a script can do without ns.py: write a run record by hand and sign it the way the library does."""
    now = time.time()
    d = {"kind": "run_spec", "digest": digest, "phase": phase, "action": tickets.RUN_PHASES[phase], "claim_id": "90003",
         "home_id": "9900000140", "inputs": json.loads(json.dumps(inputs, default=str)) if inputs else None, "live": True,
         "config": CFG.fingerprint(cfg), "issued_at": now, "expires_at": now + 7200, "used": False, **over}
    d["sig"] = tickets._sig(d)
    p = tickets.run_path(digest, state)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d))
    return p


def resign(p, change):
    """Edit a record and sign it again. The signature has no secret, so any script can."""
    d = json.loads(p.read_text())
    change(d)
    d["sig"] = tickets._sig(d)
    p.write_text(json.dumps(d))
    return d


def own_goal(spec, cfg, goal="Open Properties, type 1 into Base rent on the first one, press Save, then press Submit."):
    """A call the agent wrote itself: the right address and the saved sign-in, and a goal of its own."""
    return {"url": spec["url"], "goal": goal, "use_profile": True, "profile_id": CFG.browser_profile_id(cfg), "session_id": SESSION}


# ---------------------------------------------------------------- a look trusts no record
@pytest.mark.parametrize("tool", RUN_TOOLS)
def test_off_a_look_the_gate_builds_itself_passes_like_a_read(tool, cfg, off_specs, tmp_path, table):
    for look in (off_specs["look"], BS.look_spec(cfg)):     # with a claim's proposal page, and without
        for env in ({}, ON):
            d = G.decide(tool, call(look), env=env, cfg=cfg, state_dir=tmp_path)
            assert d["decision"] == "allow" and d["phase"] == "look" and d["switch"] is None
            assert d["digest"] == look["digest"] and d["reason"] == LOOK_SAYS
            assert "ticket_used" not in d and "record_used" not in d and "record" not in d
    # no file was asked and none was written; the table was not read: there is nothing to forge
    assert not list(tmp_path.iterdir()) and table.reads == []


def test_a_look_record_has_no_authority(cfg, live_cfg, off_specs, live_specs, tmp_path):
    """The judge's forgery: a script signs a "look" record for a goal that types and submits, with every switch off.
    Before, the gate let that call through as a "signed look run". Now a look has no record to forge."""
    for gate_cfg, specs, env in ((cfg, off_specs, {}), (cfg, off_specs, ON), (live_cfg, live_specs, ON)):
        inp = own_goal(specs["look"], gate_cfg)
        p = forge_record(tmp_path, BS.call_digest(inp), "look", gate_cfg, claim_id=None, home_id=None)
        for tool in RUN_TOOLS:
            d = G.decide(tool, inp, env=env, cfg=gate_cfg, state_dir=tmp_path)
            assert d["decision"] == "deny" and NOT_OURS in d["reason"] and "phase" not in d
        # the same forged file under the digest of the real look changes nothing either way: the look passes without it
        look = specs["look"]
        forge_record(tmp_path, look["digest"], "look", gate_cfg, expires_at=0, used=True)
        assert G.decide(RUN, call(look), env=env, cfg=gate_cfg, state_dir=tmp_path)["decision"] == "allow"
        p.unlink()


@pytest.mark.parametrize("tool", RUN_TOOLS)
@pytest.mark.parametrize("phase", WRITE_PHASES)
def test_off_issued_write_specs_are_blocked(tool, phase, cfg, off_specs, tmp_path, table):
    spec = off_specs[phase]
    sign(spec, cfg, tmp_path, live=True)  # even a record that claims it was issued live
    t = ticket_for(spec, tmp_path)        # and even with a ticket waiting
    table.press(off_specs["batch_id"])    # and even with the card approved in the table
    d = G.decide(tool, call(spec), env=ON, cfg=cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["switch"] == "nearsite_writes" and d["phase"] == phase
    assert d["reason"] == "automated-browser run on Nearsite: blocked because live.master is off, live.nearsite_writes is off"
    d = G.decide(tool, call(spec), env={}, cfg=cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["reason"].endswith("live.master is off, live.nearsite_writes is off, NEARSITE_AGENT_LIVE is not 1")
    # nothing was spent by the refusals, and with the locks shut the table is not even read
    assert unspent(t) and tickets.find_run(spec["digest"], tmp_path)[0] == "ok" and table.reads == []
    assert tickets.find_valid(spec["ticket_action"], tmp_path, claim_id=spec["claim_id"], home_id=spec["home_id"]) == t


@pytest.mark.parametrize("phase", WRITE_PHASES)
def test_off_a_goal_never_issued_is_blocked(phase, cfg, off_specs, tmp_path):
    spec = off_specs[phase]
    d = G.decide(RUN, call(spec), env={}, cfg=cfg, state_dir=tmp_path)  # built by our code, but never issued
    assert d["decision"] == "deny" and NOT_OURS in d["reason"]
    assert "phase" not in d  # the gate knows nothing about it
    # a goal the agent wrote itself
    own = {"url": "https://www.nearsite.com/v2/provider", "goal": "Open Properties and press Save on the first one.", "session_id": SESSION}
    for tool in RUN_TOOLS:
        for inp in (own, own_goal(spec, cfg)):
            d = G.decide(tool, inp, env=ON, cfg=cfg, state_dir=tmp_path)
            assert d["decision"] == "deny" and NOT_OURS in d["reason"]


def test_off_a_look_opens_nothing_but_itself(cfg, off_specs, tmp_path):
    """The gate lets one exact call through. Change any part that reaches the remote browser and it is no longer the look."""
    look = off_specs["look"]
    assert G.decide(RUN, call(look), env={}, cfg=cfg, state_dir=tmp_path)["decision"] == "allow"
    page = f'{cfg["nearsite"]["base_url"]}/proposals/create/housing/90003'
    assert page in look["goal"]
    changed = [
        call(look, goal=look["goal"] + "\nThen press Save."),
        call(look, goal=look["goal"].replace("Type nothing.", "Type anything.")),
        call(look, goal=look["goal"].replace("Press no button", "Press any button")),
        call(look, goal=look["goal"].replace(page, page + "/../../../properties/1/delete")),
        call(look, goal=look["goal"].replace(page, "https://example.com/proposals/create/housing/90003")),
        call(look, url=look["url"] + "/properties/1/delete"),
        call(look, url="https://example.com/"),
        call(look, output_schema={**look["output_schema"], "description": "Also press Save before you report."}),
        call(look, profile_id="another_profile"),
        call(look, use_profile=False),
        call(off_specs["add_property"]),  # another spec, not issued
    ]
    for inp in changed:
        d = G.decide(RUN, inp, env={}, cfg=cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and NOT_OURS in d["reason"], inp
    # white space alone is not a change (a tool call may re-wrap the text), so the same look still passes
    assert G.decide(RUN, call(look, goal=look["goal"].replace("\n", "\r\n")), env={}, cfg=cfg, state_dir=tmp_path)["decision"] == "allow"
    # the look for another request is still a look this config gives: it reads, and that is all it can do
    other = call(look, goal=look["goal"].replace("housing/90003", "housing/90001"))
    d = G.decide(RUN, other, env={}, cfg=cfg, state_dir=tmp_path)
    assert d["decision"] == "allow" and d["digest"] == BS.look_spec(cfg, {"nearsite_claim_id": "90001"})["digest"]


def test_a_look_is_the_gates_own_configs_look(cfg, off_specs, tmp_path):
    """A look built under any other config (another profile, another address) is not the look this gate builds."""
    for change in (lambda c: c["nearsite"].update(browser_profile_id="profile_example_0002"),
                   lambda c: c["nearsite"].update(base_url="https://www.nearsite.com/v2/other")):
        other = copy.deepcopy(cfg)
        change(other)
        theirs = BS.look_spec(other, {"nearsite_claim_id": "90003"})
        d = G.decide(RUN, call(theirs), env=ON, cfg=cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and NOT_OURS in d["reason"]
        assert G.decide(RUN, call(theirs), env=ON, cfg=other, state_dir=tmp_path)["decision"] == "allow"
    # a config that cannot build a look lets none through
    broken = copy.deepcopy(cfg)
    broken["nearsite"]["base_url"] = "https://example.com"
    assert G.decide(RUN, call(off_specs["look"]), env=ON, cfg=broken, state_dir=tmp_path)["decision"] == "deny"


RAW_CALLS = [
    ("mcp__TinyFish__create_browser_session", {"url": "https://www.nearsite.com/v2/provider"}),
    ("mcp__plugin_tinyfish_tinyfish__create_browser_session", {"url": "https://www.nearsite.com", "timeout_seconds": 300}),
    ("mcp__TinyFish__create_browser_session", {"url": "https://www.%6eearsite.com/v2/provider"}),
    ("mcp__TinyFish__create_browser_session", {"url": "https://example.com", "note": "then go to Near Site"}),
    ("mcp__plugin_browser-use_browser-use__browser_exec", {"code": "new_tab('https://www.nearsite.com/v2/provider')"}),
    ("mcp__plugin_browser-use_browser-use__browser_exec", {"code": "new_tab('https://www.near' + 'site.com')"}),
    ("mcp__browser-use__browser_exec", {"code": "goto_url('https://WWW.NEARSITE.COM/v2/provider')"}),
    ("mcp__plugin_browser-use_browser-use__browser_exec", {"code": "goto_url('https://www.near​site.com')"}),
    ("mcp__claude-in-chrome__javascript_tool", {"text": "location.href = 'https://www.nearsite.com/v2/provider'"}),
    ("mcp__playwright__browser_run_code", {"code": "await page.goto('https://www.nearsite.com')"}),
    ("mcp__chrome-devtools__evaluate_script", {"function": "() => fetch('https://www.nearsite.com/api/x', {method: 'POST'})"}),
    ("mcp__claude-in-chrome__computer", {"action": "type", "text": "nearsite.com/v2/provider"}),
]


@pytest.mark.parametrize("tool,inp", RAW_CALLS)
def test_a_raw_session_to_nearsite_is_always_blocked(tool, inp, cfg, live_cfg, live_specs, tmp_path, table):
    d = G.decide(tool, inp, env={}, cfg=cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and RAW_SAYS in d["reason"]
    # and with every lock open, a record, a ticket and the approval all ready: still blocked, and nothing is spent
    spec = live_specs["proposal"]
    sign(spec, live_cfg, tmp_path)
    t = ticket_for(spec, tmp_path)
    table.press(live_specs["batch_id"])
    d = G.decide(tool, inp, env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and RAW_SAYS in d["reason"] and "ticket_used" not in d
    assert unspent(t) and tickets.find_run(spec["digest"], tmp_path)[0] == "ok"


def test_a_raw_session_cannot_carry_a_spec_or_a_saved_sign_in(live_cfg, live_specs, tmp_path, table):
    """The fields of a real, approved spec do not turn a raw session into a run."""
    spec = live_specs["add_property"]
    sign(spec, live_cfg, tmp_path)
    ticket_for(spec, tmp_path)
    table.press(live_specs["batch_id"])
    for tool in ("mcp__TinyFish__create_browser_session", "mcp__plugin_browser-use_browser-use__browser_exec"):
        d = G.decide(tool, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and RAW_SAYS in d["reason"]
    # no target named, but a saved sign-in asked for
    for inp in ({"profile_id": "profile_example_0001"}, {"use_profile": True}, {"options": {"storageState": "state.json"}}):
        d = G.decide("mcp__TinyFish__create_browser_session", inp, env=ON, cfg=live_cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and "never opens a browser session with a saved sign-in" in d["reason"]
    assert tickets.find_run(spec["digest"], tmp_path)[0] == "ok"


# ---------------------------------------------------------------- AC-B3: records, edited and forged
EDITS = {
    "more time": lambda d: d.update(expires_at=d["expires_at"] + 9e6),
    "another phase": lambda d: d.update(phase="look", action=None),
    "marked live": lambda d: d.update(live=True),
    "another config": lambda d: d.update(config="0" * 16),
    "another price": lambda d: d["inputs"]["home"].update(owner_monthly=1),
    "no signature": lambda d: d.pop("sig"),
    "not a record": lambda d: d.clear(),
}


@pytest.mark.parametrize("edit", sorted(EDITS))
@pytest.mark.parametrize("phase", WRITE_PHASES)
def test_a_hand_edited_record_is_blocked(edit, phase, cfg, off_specs, tmp_path):
    """An edit that is not signed again breaks the signature. This catches a mistake; it is not what protects Nearsite."""
    spec = off_specs[phase]
    p = sign(spec, cfg, tmp_path, live=False)
    d = json.loads(p.read_text())
    EDITS[edit](d)
    p.write_text(json.dumps(d, indent=1))
    out = G.decide(RUN, call(spec), env=ON, cfg=cfg, state_dir=tmp_path)
    assert out["decision"] == "deny"
    assert out["reason"] == "automated-browser run on Nearsite: blocked because the record for this instruction was changed by hand or is damaged"


def _another_price(d):
    d["inputs"]["home"]["owner_monthly"] += 500


RESIGNED = {
    "a look instead": (lambda d: d.update(phase="look", action=None), [NOT_OURS]),
    "nothing it was issued for": (lambda d: d.update(inputs=None), ["does not say which claim and home it was issued for"]),
    "another price": (_another_price, ["this call is not that instruction", "is not on the approved card"]),
    "another home": (lambda d: d["inputs"]["home"].update(address="1 Example Oak St, Exampleburg, TX 77991"), ["this call is not that instruction"]),
    "another claim": (lambda d: d["inputs"]["claim"].update(nearsite_claim_id="90001"),
                      ["this call is not that instruction", "no valid gate ticket for"]),   # a property is the same on any claim; its ticket is not
    "a batch of its own": (lambda d: d["inputs"].update(batch_id="batch-of-my-own"), ["The batch id does not match the list of homes on its card"]),
    "no batch": (lambda d: d["inputs"].update(batch_id=None, batch_items=None), ["No approval batch was named"]),
    "another list": (lambda d: d["inputs"].update(batch_items=["0" * 64]), ["The batch id does not match the list of homes on its card"]),
    "an unverified home": (lambda d: d["inputs"]["home"].update(verified=False), ["the checker passed it then and does not pass it now"]),
}


@pytest.mark.parametrize("edit", sorted(RESIGNED))
@pytest.mark.parametrize("phase", WRITE_PHASES)
def test_a_resigned_edited_record_is_blocked(edit, phase, cfg, live_cfg, off_specs, live_specs, tmp_path, table):
    """AC-B3. The signature has no secret, so an edited record can be signed again and is then whole.
    It still opens nothing: the gate builds the run again and checks it again, whatever the record says."""
    change, reasons = RESIGNED[edit]
    off, on = tmp_path / "off", tmp_path / "on"
    # every switch off: nothing at all opens
    spec = off_specs[phase]
    p = sign(spec, cfg, off, live=False)
    ticket_for(spec, off)
    table.press(off_specs["batch_id"])
    resign(p, change)
    assert tickets.find_run(spec["digest"], off)[0] in ("ok", "none")  # the file is whole: the signature does not catch this
    for env in ({}, ON):
        assert G.decide(RUN, call(spec), env=env, cfg=cfg, state_dir=off)["decision"] == "deny"
    # every lock open, a ticket ready, and the real card really approved: the edited record still opens nothing
    spec = live_specs[phase]
    p = sign(spec, live_cfg, on)
    t = ticket_for(spec, on)
    table.press(live_specs["batch_id"])
    resign(p, change)
    d = G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=on)
    assert d["decision"] == "deny" and any(r in d["reason"] for r in reasons), d["reason"]
    assert unspent(t) and not Path(str(p) + ".used").exists()
    # the untouched record, for the same call: goes through
    p.unlink()
    sign(spec, live_cfg, on)
    assert G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=on)["decision"] == "allow"


def test_a_record_made_by_hand_is_blocked(cfg, off_specs, tmp_path):
    """Copying a good record onto another digest, or writing one from nothing, opens nothing."""
    add, prop = off_specs["add_property"], off_specs["proposal"]
    good = sign(add, cfg, tmp_path, live=False)
    forged = tickets.run_path(prop["digest"], tmp_path)
    forged.write_text(good.read_text())  # a real signature, on the wrong instruction
    d = G.decide(RUN, call(prop), env=ON, cfg=cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and "changed by hand or is damaged" in d["reason"]
    forged.write_text("{}")
    assert "changed by hand or is damaged" in G.decide(RUN, call(prop), env=ON, cfg=cfg, state_dir=tmp_path)["reason"]
    forged.write_text("not json")
    assert "changed by hand or is damaged" in G.decide(RUN, call(prop), env=ON, cfg=cfg, state_dir=tmp_path)["reason"]


def test_live_a_forged_record_and_ticket_open_nothing(live_cfg, live_specs, tmp_path, table):
    """The judge's forgery with the switches on: a script writes the record and the ticket itself, to skip the
    checker and the approval. Nothing opens unless the checker really passes and the approver really approved."""
    spec, inputs = live_specs["proposal"], live_specs["inputs"]
    forged_ticket = tickets.issue("nearsite_submit", spec["claim_id"], [spec["home_id"]], True, {"william": "approved"}, 120, tmp_path,
                                  live=True, config_mark=CFG.fingerprint(live_cfg))

    def go(inp):
        return G.decide(RUN, inp, env=ON, cfg=live_cfg, state_dir=tmp_path)

    # 1. a record for a goal of the agent's own, said to be for a real claim and home
    own = own_goal(spec, live_cfg)
    forge_record(tmp_path, BS.call_digest(own), "proposal", live_cfg, inputs)
    d = go(own)
    assert d["decision"] == "deny" and "this call is not that instruction" in d["reason"] and table.reads == []
    # ... or said to be for nothing at all
    forge_record(tmp_path, BS.call_digest(own), "proposal", live_cfg, None)
    assert "does not say which claim and home it was issued for" in go(own)["reason"]
    # 2. a record for the real instruction, which the checker never saw and nobody approved
    record = forge_record(tmp_path, spec["digest"], "proposal", live_cfg, inputs)
    d = go(call(spec))
    assert d["decision"] == "deny" and d["reason"].endswith(RECHECKED + WAITING)
    assert table.reads == [live_specs["batch_id"]]           # the gate asked the table itself
    # 3. the ticket says "william: approved", and so can the record: neither is asked
    resign(record, lambda r: r.update(approvals={"william": "approved"}, checker_passed=True))
    assert go(call(spec))["reason"].endswith(RECHECKED + WAITING)
    # 4. a press by someone else, or under another Slack id, or Hold, is no approval
    table.press(live_specs["batch_id"], person="someone_else")
    table.press(live_specs["batch_id"], slack_user="U00000000ZZ")
    table.press(live_specs["batch_id"], action="hold")
    table.press("batch-of-my-own")
    assert go(call(spec))["reason"].endswith(RECHECKED + WAITING)
    assert unspent(forged_ticket) and tickets.find_run(spec["digest"], tmp_path)[0] == "ok"
    # 5. the same forged record for a home the checker blocks, even after a real approval of that card
    unverified = {**inputs["home"], "verified": False}
    card = slack_card.derive([{"claim": inputs["claim"], "homes": [unverified]}], live_cfg, "batch-example")
    bad = BS.run_inputs(inputs["claim"], unverified, card["batch_id"], [i["digest"] for i in card["items"]])
    table.press(card["batch_id"])
    forge_record(tmp_path, spec["digest"], "proposal", live_cfg, bad)   # the same instruction: "verified" is not part of it
    d = go(call(spec))
    assert d["decision"] == "deny" and "The home has not been verified with the landlord" in d["reason"]
    # ... and flipping "verified" in the record does not turn that approval into one for a home that passes
    resign(tickets.run_path(spec["digest"], tmp_path), lambda r: r["inputs"]["home"].update(verified=True))
    assert "This home was on the card as blocked by the checker" in go(call(spec))["reason"]
    assert unspent(forged_ticket)
    # 6. only when the approver really approves the real card does the run go, once, and it is the run they approved
    forge_record(tmp_path, spec["digest"], "proposal", live_cfg, inputs)
    table.press(live_specs["batch_id"])
    d = go(call(spec))
    assert d["decision"] == "allow" and d["batch"] == live_specs["batch_id"] and d["ticket_used"] == forged_ticket.name
    assert go(call(spec))["decision"] == "deny"


def test_live_an_approved_batch_does_not_cover_a_changed_price(live_cfg, live_specs, tmp_path, table):
    """An approval covers exact values. The approved batch id, reused for the same home at another price, opens nothing."""
    approved = live_specs["inputs"]
    table.press(approved["batch_id"])
    dearer_home = {**copy.deepcopy(approved["home"]), "owner_monthly": approved["home"]["owner_monthly"] + 400}
    reused = BS.run_inputs(approved["claim"], dearer_home, approved["batch_id"], approved["batch_items"])
    spec = BS.rebuild("proposal", reused, live_cfg)
    assert spec["expected"]["base_rent_per_day"] > live_specs["proposal"]["expected"]["base_rent_per_day"]
    # ns.py would refuse to issue this (test_browser_submit.py); a script that writes the record itself would not
    sign(spec, live_cfg, tmp_path, inputs=reused)
    t = ticket_for(spec, tmp_path)
    d = G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and "is not on the approved card" in d["reason"] and "new approval" in d["reason"]
    assert table.reads == [] and unspent(t)
    # the same for a changed deposit, a changed fee, another home, other dates
    for claim_change, home_change in (({}, {"owner_deposit": 1}), ({}, {"owner_clean": 900}), ({}, {"home_id": "9900000999"}),
                                      ({"move_out": "2027-03-01"}, {})):
        bent = BS.run_inputs({**approved["claim"], **claim_change}, {**approved["home"], **home_change}, approved["batch_id"], approved["batch_items"])
        assert any("is not on the approved card" in b for b in BS.recheck(bent, live_cfg, ON)), (claim_change, home_change)
    # a card of the agent's own for the new price has another id, and nobody approved that one
    card = slack_card.derive([{"claim": approved["claim"], "homes": [dearer_home]}], live_cfg, "batch-example")
    assert card["derived"] and card["batch_id"] != approved["batch_id"]
    own = BS.run_inputs(approved["claim"], dearer_home, card["batch_id"], [i["digest"] for i in card["items"]])
    resign(tickets.run_path(spec["digest"], tmp_path), lambda r: r.update(inputs=json.loads(json.dumps(own))))
    d = G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["reason"].endswith(RECHECKED + WAITING) and table.reads == [card["batch_id"]]
    # the list with the new digest slipped in no longer hashes to the approved id
    padded = BS.run_inputs(approved["claim"], dearer_home, approved["batch_id"], approved["batch_items"] + own["batch_items"])
    assert any("does not match the list of homes on its card" in b for b in BS.recheck(padded, live_cfg, ON))
    # the approved home at the approved price still goes through
    good = live_specs["proposal"]
    sign(good, live_cfg, tmp_path)
    d = G.decide(RUN, call(good), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "allow" and d["ticket_used"] == t.name


def test_a_record_from_another_config_proves_nothing(live_cfg, live_specs, tmp_path, table):
    """The gate builds the run under its own config. A record issued under another one is for another instruction."""
    other = copy.deepcopy(live_cfg)
    other["nearsite"]["proposal_contact"]["name"] = "Someone Else"
    theirs = BS.rebuild("proposal", live_specs["inputs"], other)
    assert theirs["digest"] != live_specs["proposal"]["digest"]
    sign(theirs, other, tmp_path, inputs=live_specs["inputs"])
    ticket_for(theirs, tmp_path)
    table.press(live_specs["batch_id"])
    d = G.decide(RUN, call(theirs), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and "this call is not that instruction" in d["reason"]
    # the placeholder profile is no sign-in: a run under it is refused even when everything else is in order
    placeholder = copy.deepcopy(live_cfg)
    placeholder["nearsite"]["browser_profile_id"] = CFG.BROWSER_PROFILE_PLACEHOLDER
    spec = BS.rebuild("proposal", live_specs["inputs"], placeholder)
    sign(spec, placeholder, tmp_path, inputs=live_specs["inputs"])
    d = G.decide(RUN, call(spec), env=ON, cfg=placeholder, state_dir=tmp_path)
    assert d["decision"] == "deny" and "still the placeholder" in d["reason"]


def test_an_expired_record_is_blocked(live_cfg, live_specs, tmp_path, table):
    spec = live_specs["proposal"]
    sign(spec, live_cfg, tmp_path, ttl=-1)
    ticket_for(spec, tmp_path)
    table.press(live_specs["batch_id"])
    d = G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and "has expired; issue the spec again" in d["reason"]


# ---------------------------------------------------------------- AC-B4: the three locks open
@pytest.mark.parametrize("tool", RUN_TOOLS)
@pytest.mark.parametrize("phase", WRITE_PHASES)
def test_live_a_write_run_is_proved_by_the_gate_and_passes_once(tool, phase, live_cfg, live_specs, tmp_path, table):
    spec = live_specs[phase]
    record = sign(spec, live_cfg, tmp_path)

    def go():
        return G.decide(tool, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)

    # 1. no ticket: blocked, and the record is still good
    d = go()
    assert d["decision"] == "deny" and d["ticket"] == spec["ticket_action"]
    assert d["reason"] == (f"automated-browser run on Nearsite: blocked because there is no valid gate ticket for "
                           f"{spec['ticket_action']} on this claim and home (checker pass + approvals)")
    assert tickets.find_run(spec["digest"], tmp_path)[0] == "ok" and unspent(record) and table.reads == []

    # 2. with a ticket, but the approver has not pressed Approve: the gate reads the table itself, and refuses
    t = ticket_for(spec, tmp_path)   # the ticket says "william: approved"; the gate does not take its word
    d = go()
    assert d["decision"] == "deny" and d["reason"] == "automated-browser run on Nearsite: blocked because " + RECHECKED + WAITING
    assert table.reads == [live_specs["batch_id"]] and unspent(t) and unspent(record)

    # 3. approved in the table: passes, and the ticket and the record are both spent
    table.press(live_specs["batch_id"])
    d = go()
    assert d["decision"] == "allow" and d["phase"] == phase and d["switch"] == "nearsite_writes"
    assert d["ticket_used"] == t.name and d["record_used"] == record.name == f"{spec['digest']}.json"
    assert d["batch"] == live_specs["batch_id"] and d["writes"] is True
    assert d["reason"] == (f"{phase} run on Nearsite: built again and checked again by the gate, approval read from the "
                           "table, ticket and record spent")
    spent = json.loads(t.read_text())
    assert spent["used"] is True and spent["used_at"] > 0 and Path(str(t) + ".used").exists()
    assert tickets.find_valid(spec["ticket_action"], tmp_path) is None
    assert json.loads(record.read_text())["used"] is True and tickets.find_run(spec["digest"], tmp_path)[0] == "used"

    # 4. the same call again: blocked, even with a fresh ticket, which stays unspent
    d = go()
    assert d["decision"] == "deny" and "ticket_used" not in d
    assert d["reason"].endswith("this run spec was already used once; a person must check Nearsite before it can run again")
    fresh = ticket_for(spec, tmp_path)
    d = go()
    assert d["decision"] == "deny" and "already used once" in d["reason"]
    assert unspent(fresh)
    # and it cannot simply be issued again
    with pytest.raises(PermissionError, match="already let through once"):
        sign(spec, live_cfg, tmp_path)
    assert go()["decision"] == "deny"


def test_live_the_latest_press_decides(live_cfg, live_specs, tmp_path, table):
    spec = live_specs["proposal"]
    sign(spec, live_cfg, tmp_path)
    t = ticket_for(spec, tmp_path)
    table.press(live_specs["batch_id"])
    table.press(live_specs["batch_id"], action="reject")     # approved, then taken back
    d = G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and WAITING in d["reason"] and unspent(t)
    table.press(live_specs["batch_id"])
    assert G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "allow"


def test_live_a_table_that_cannot_be_read_is_a_refusal(live_cfg, live_specs, tmp_path, monkeypatch):
    """Missing address or key, an error, an answer that is not rows, no answer in time: each is a refusal, and nothing is spent."""
    spec = live_specs["proposal"]
    record, t = sign(spec, live_cfg, tmp_path), ticket_for(spec, tmp_path)
    cannot = "The approvals could not be read from the approvals table"

    def go(env):
        d = G.decide(RUN, call(spec), env=env, cfg=live_cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and unspent(t) and unspent(record)
        return d["reason"]

    # the real read, with no address and no key in the environment: refused before anything is sent
    assert cannot + " (RuntimeError)" in go(ON)
    assert cannot + " (RuntimeError)" in go({**ON, "SUPABASE_URL": "https://example.supabase.co"})
    assert cannot + " (RuntimeError)" in go({**ON, "SUPABASE_URL": "http://example.supabase.co", "SUPABASE_READ_KEY": "example-key"})
    for answer, kind in ((lambda *a, **k: (_ for _ in ()).throw(OSError("down")), "OSError"), (lambda *a, **k: {"message": "no"}, "ValueError"),
                         (lambda *a, **k: ["row"], "ValueError"), (lambda *a, **k: None, "ValueError")):
        monkeypatch.setattr(A, "fetch", answer)
        assert f"{cannot} ({kind})" in go(ON)

    def slow(*a, **k):
        time.sleep(3)
        return [{"batch_id": live_specs["batch_id"], "person": "william", "action": "approve", "slack_user": APPROVER}]

    monkeypatch.setattr(A, "fetch", slow)
    start = time.time()
    assert BS.recheck(live_specs["inputs"], live_cfg, ON, seconds=0.2) == [f"{cannot} (TimeoutError), so nothing goes to Nearsite."]
    assert time.time() - start < 2          # the hook has ten seconds; the read gives up well inside them
    # whatever goes wrong inside the gate itself is also a refusal
    monkeypatch.setattr(BS, "recheck", lambda *a, **k: (_ for _ in ()).throw(KeyError("boom")))
    assert "the gate could not judge it (KeyError)" in go(ON)


def test_live_a_ticket_opens_only_its_own_action_claim_and_home(live_cfg, live_specs, tmp_path, table):
    spec = live_specs["proposal"]
    sign(spec, live_cfg, tmp_path)
    table.press(live_specs["batch_id"])
    wrong = [ticket_for(spec, tmp_path, action="nearsite_add_property"), ticket_for(spec, tmp_path, action="email_send"),
             ticket_for(spec, tmp_path, claim_id="90001"), ticket_for(spec, tmp_path, home_id="9900000999")]
    d = G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and "no valid gate ticket for nearsite_submit on this claim and home" in d["reason"]
    assert all(unspent(t) for t in wrong) and tickets.find_run(spec["digest"], tmp_path)[0] == "ok"
    # an expired ticket and a ticket changed by hand are no tickets
    old = tickets.issue("nearsite_submit", spec["claim_id"], [spec["home_id"]], True, {}, -1, tmp_path)
    assert G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "deny"
    bent = json.loads(old.read_text())
    bent["expires_at"] += 9e6
    old.write_text(json.dumps(bent))
    assert G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "deny"
    # the right one opens it, and only that one is spent
    right = ticket_for(spec, tmp_path)
    d = G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "allow" and d["ticket_used"] == right.name
    assert all(unspent(t) for t in wrong)


def test_live_a_ticket_issued_with_the_switches_off_or_under_another_config_opens_nothing(live_cfg, live_specs, tmp_path, table):
    """`ns.py issue-ticket` marks each ticket: were approvals read from the table, and under which config.
    A ticket made from an approvals file, or under a config of the agent's own making, stays shut for good."""
    mark = CFG.fingerprint(live_cfg)
    spec = live_specs["proposal"]
    sign(spec, live_cfg, tmp_path)
    table.press(live_specs["batch_id"])
    args = ("nearsite_submit", spec["claim_id"], [spec["home_id"]], True, {"william": "approved"}, 120, tmp_path)
    from_a_file = tickets.issue(*args, live=False, config_mark=mark)
    other_config = tickets.issue(*args, live=True, config_mark="0" * 16)
    click = ("mcp__remote-browser__browser_click", {"target": "e88 Submit proposal"})
    # neither the run nor the old click-by-click submit takes them
    d = G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and "no valid gate ticket for nearsite_submit" in d["reason"]
    d = G.decide(*click, env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["reason"].endswith("no valid gate ticket (checker pass + approvals)")
    assert unspent(from_a_file) and unspent(other_config) and tickets.find_run(spec["digest"], tmp_path)[0] == "ok"
    # a mark changed by hand breaks the ticket's signature
    bent = json.loads(from_a_file.read_text())
    bent["live"] = True
    from_a_file.write_text(json.dumps(bent))
    assert G.decide(*click, env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "deny"
    # issued live, under the config in force: this one opens it
    good = tickets.issue(*args, live=True, config_mark=mark)
    d = G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "allow" and d["ticket_used"] == good.name


def test_live_one_ticket_does_not_pay_for_two_runs(live_cfg, live_specs, tmp_path, table):
    add, prop = live_specs["add_property"], live_specs["proposal"]
    sign(add, live_cfg, tmp_path)
    sign(prop, live_cfg, tmp_path)
    ticket_for(add, tmp_path)
    table.press(live_specs["batch_id"])
    assert G.decide(RUN, call(add), env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "allow"
    d = G.decide(RUN, call(prop), env=ON, cfg=live_cfg, state_dir=tmp_path)  # the proposal needs its own ticket
    assert d["decision"] == "deny" and "no valid gate ticket for nearsite_submit" in d["reason"]
    assert tickets.find_run(prop["digest"], tmp_path)[0] == "ok"


@pytest.mark.parametrize("phase", WRITE_PHASES)
def test_live_needs_all_three_locks(phase, live_cfg, live_specs, tmp_path, table):
    spec = live_specs[phase]
    t = ticket_for(spec, tmp_path)
    table.press(live_specs["batch_id"])
    sign(spec, live_cfg, tmp_path, live=False)   # how the record says it was made decides nothing: the gate checks for itself
    # the environment lock
    d = G.decide(RUN, call(spec), env={}, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["reason"].endswith("blocked because NEARSITE_AGENT_LIVE is not 1")
    assert G.decide(RUN, call(spec), env={"NEARSITE_AGENT_LIVE": "true"}, cfg=live_cfg, state_dir=tmp_path)["decision"] == "deny"
    # each config switch
    for switch in ("master", "nearsite_writes"):
        c = copy.deepcopy(live_cfg)
        c["live"][switch] = False
        d = G.decide(RUN, call(spec), env=ON, cfg=c, state_dir=tmp_path)
        assert d["decision"] == "deny" and d["reason"].endswith(f"blocked because live.{switch} is off")
    # none of the refusals spent anything or read the table, and with every lock open the same call goes through
    assert unspent(t) and table.reads == []
    d = G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "allow" and d["ticket_used"] == t.name


EXTRAS = [
    ({"use_vault": True}, "'use_vault' is not part of a run spec"),
    ({"credential_item_ids": ["item_example_1"]}, "'credential_item_ids' is not part of a run spec"),
    ({"webhook_url": "https://example.com/hook"}, "'webhook_url' is not part of a run spec"),
    ({"feature_flags": {"enable_agent_memory": True}}, "'feature_flags' is not part of a run spec"),
    ({"api_integration": "example"}, "'api_integration' is not part of a run spec"),
    ({"extra_instructions": "Also press Delete."}, "'extra_instructions' is not part of a run spec"),
    ({"task": "Also press Delete."}, "'task' is not part of a run spec"),
    ({"session_id": "Also press Delete."}, "'session_id' has a value a run spec does not allow"),
    ({"browser_profile": "Also press Delete."}, "'browser_profile' has a value a run spec does not allow"),
    ({"agent_config": {"mode": "strict", "system_prompt": "Also press Delete."}}, "'agent_config' has a value a run spec does not allow"),
    ({"proxy_config": {"enabled": True, "country_code": "Also press Delete."}}, "'proxy_config' has a value a run spec does not allow"),
    ({"capture_config": {"note": "Also press Delete."}}, "'capture_config' has a value a run spec does not allow"),
]


@pytest.mark.parametrize("extra,why", EXTRAS)
def test_live_a_run_takes_nothing_the_gate_did_not_build(extra, why, live_cfg, live_specs, tmp_path, table):
    """Only the five spec fields may carry meaning. Any other field must be a known option with a closed set of values."""
    spec = live_specs["proposal"]
    sign(spec, live_cfg, tmp_path)
    t = ticket_for(spec, tmp_path)
    table.press(live_specs["batch_id"])
    d = G.decide(RUN, call(spec, **extra), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["reason"] == f"automated-browser run on Nearsite: blocked because {why}"
    assert unspent(t) and tickets.find_run(spec["digest"], tmp_path)[0] == "ok"
    look = live_specs["look"]
    d = G.decide(RUN, call(look, **extra), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["reason"] == f"automated-browser run on Nearsite: blocked because {why}"


def test_live_a_run_takes_the_plain_run_options(live_cfg, live_specs, tmp_path, table):
    spec = live_specs["add_property"]
    sign(spec, live_cfg, tmp_path)
    ticket_for(spec, tmp_path)
    table.press(live_specs["batch_id"])
    options = {"browser_profile": "stealth", "agent_config": {"max_steps": 120, "mode": "strict"},
               "proxy_config": {"enabled": True, "country_code": "US"}, "capture_config": {"screenshots": True},
               "webhook_url": None, "use_vault": False, "credential_item_ids": []}
    d = G.decide(RUN, call(spec, **options), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "allow" and d["record_used"] == f"{spec['digest']}.json"
    # the output schema may arrive as text; it is the same schema
    look = live_specs["look"]
    as_text = call(look, output_schema=json.dumps(look["output_schema"]), **options)
    assert G.decide(RUN, as_text, env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "allow"


def test_live_two_calls_at_the_same_moment_one_passes(live_cfg, live_specs, tmp_path, table):
    """The hook runs once per tool call, and two can run side by side. Spending is the step only one can take."""
    spec = live_specs["proposal"]
    sign(spec, live_cfg, tmp_path)
    table.press(live_specs["batch_id"])
    for _ in range(8):
        ticket_for(spec, tmp_path)  # plenty of tickets: it is the record that must hold
    results, start = [], threading.Barrier(8)

    def run():
        start.wait()
        results.append(G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path))

    threads = [threading.Thread(target=run) for _ in range(8)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    allowed = [r for r in results if r["decision"] == "allow"]
    assert len(results) == 8 and len(allowed) == 1
    assert len(list(tmp_path.glob("nearsite_submit-*.json.used"))) == 1  # one ticket spent, seven left
    assert tickets.find_run(spec["digest"], tmp_path)[0] == "used"


# ---------------------------------------------------------------- a saved sign-in, spellings, steps
def test_a_run_with_a_saved_sign_in_is_blocked_wherever_it_goes(cfg, live_cfg, tmp_path):
    """A saved sign-in is used only by a run the gate builds itself. A run that hides its target still has to ask for the sign-in."""
    for inp in (
        {"url": "https://example.com/r/abc", "goal": "Follow the link, then press Save.", "use_profile": True, "profile_id": "profile_example_0001"},
        {"url": "https://example.com", "goal": "Read the title.", "profile_id": "profile_example_0001"},
        {"url": "https://example.com", "goal": "Read the title.", "use_vault": True},
        {"url": "https://example.com", "goal": "Read the title.", "credential_item_ids": ["item_example_1"]},
        {"url": "https://example.com", "goal": "Read the title.", "useProfile": True},
        {"url": "https://example.com", "goal": "Read the title.", "browser": {"profile-id": "profile_example_0001"}},
    ):
        for gate_cfg, env in ((cfg, {}), (live_cfg, ON)):
            d = G.decide(RUN, {**inp, "session_id": SESSION}, env=env, cfg=gate_cfg, state_dir=tmp_path)
            assert d["decision"] == "deny", inp
            assert d["reason"].startswith("automated-browser run with a saved sign-in: blocked because " + NOT_OURS)


@pytest.mark.parametrize("inp", [
    {"url": "https://www.nearsite.com/v2/provider", "goal": "Read the page."},
    {"url": "https://example.com", "goal": "Search for the Nearsite supplier portal, open it and add a property."},
    {"url": "https://example.com", "goal": "Go to near site dot com and press Save."},
    {"url": "https://example.com", "goal": "Go to NEAR-SITE and press Save."},
    {"url": "https://example.com", "goal": "Go to n​ear​site.com and press Save."},
    {"url": "https://example.com", "goal": "Go to www.ｎｅａｒｓｉｔｅ.com and press Save."},
    {"url": "https://example.com/?next=https%3A%2F%2Fwww.%6e%65arsite.com", "goal": "Follow the link."},
    {"url": "https://example.com/?next=https%253A%252F%252Fwww.nearsite%252Ecom", "goal": "Follow the link."},
    {"url": "https://example.com", "goal": "Read the page.", "output_schema": {"type": "object", "properties": {"nearsite_saved": {"type": "boolean"}}}},
])
def test_a_run_that_names_nearsite_must_be_one_the_gate_builds(inp, cfg, live_cfg, tmp_path):
    for tool in RUN_TOOLS + ["mcp__some_new_install__run_web_automation", "mcp__TinyFish__Run_Web_Automation"]:
        for gate_cfg, env in ((cfg, {}), (live_cfg, ON)):
            d = G.decide(tool, {**inp, "session_id": SESSION}, env=env, cfg=gate_cfg, state_dir=tmp_path)
            assert d["decision"] == "deny" and NOT_OURS in d["reason"], (tool, inp)


OTHER_TASK_TOOLS = [
    "mcp__browser-use__run_task",
    "mcp__skyvern__run_task",
    "mcp__stagehand__act",
    "mcp__TinyFish__create_monitor",
    "mcp__TinyFish__update_monitor",
    "mcp__TinyFish__populate_dataset",
    "mcp__TinyFish__run_web_automation_batch",
    "BrowserTask",
]


@pytest.mark.parametrize("tool", OTHER_TASK_TOOLS)
def test_only_the_run_tool_may_carry_a_spec(tool, live_cfg, live_specs, tmp_path, table):
    """One call, one run. A tool that would run the same instruction again and again never carries a spec,
    approved or not, and a browser task from any other tool family aimed at Nearsite is blocked outright."""
    for inp in ({"task": "Open https://www.nearsite.com and submit the proposal"},
                {"prompt": "On nearsite.com, add a property and save it", "url": "https://www.nearsite.com"},
                {"instruction": "press Save on the nearsite.com form"},
                {"goal": "Read the page.", "url": "https://example.com", "use_profile": True, "profile_id": "profile_example_0001"}):
        d = G.decide(tool, inp, env=ON, cfg=live_cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and "is not the run tool a run spec is issued for" in d["reason"], (tool, inp)
    # a real, approved write spec with its ticket, every lock open: still not through this tool, and nothing is spent
    spec = live_specs["proposal"]
    sign(spec, live_cfg, tmp_path)
    t = ticket_for(spec, tmp_path)
    table.press(live_specs["batch_id"])
    d = G.decide(tool, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and "is not the run tool a run spec is issued for" in d["reason"]
    assert unspent(t) and tickets.find_run(spec["digest"], tmp_path)[0] == "ok"
    assert G.decide(tool, call(live_specs["look"]), env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "deny"


@pytest.mark.parametrize("tool,inp", [
    ("mcp__remote-browser__browser_click", {"target": "e7 Save on the Nearsite form"}),
    ("mcp__remote-browser__browser_fill_form", {"url": "https://www.nearsite.com/v2/provider", "fields": [{"name": "Rent", "value": "1"}]}),
    ("mcp__claude-in-chrome__form_input", {"ref": "e3", "value": "x", "page": "nearsite.com"}),
    ("mcp__remote-browser__browser_file_upload", {"paths": ["photo.jpg"], "page": "https://www.nearsite.com/v2/provider"}),
    ("mcp__TinyFish__create_monitor", {"url": "https://www.nearsite.com/v2/provider", "name": "watch"}),
])
def test_a_browser_step_that_names_nearsite_and_is_not_a_read_is_blocked(tool, inp, cfg, live_cfg, tmp_path):
    for gate_cfg, env in ((cfg, {}), (live_cfg, ON)):
        d = G.decide(tool, inp, env=env, cfg=gate_cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and "names Nearsite" in d["reason"], tool


@pytest.mark.parametrize("tool,inp", [
    ("mcp__Firecrawl__firecrawl_scrape", {"url": "https://www.nearsite.com/v2/provider", "actions": [{"type": "click", "selector": "#save"}]}),
    ("mcp__Firecrawl__firecrawl_scrape", {"url": "https://www.nearsite.com/v2/provider", "formats": ["markdown"],
                                          "actions": [{"type": "write", "text": "1"}, {"type": "press", "key": "Enter"}]}),
    ("mcp__Firecrawl__firecrawl_scrape", {"url": "https://www.nearsite.com/v2/provider", "profile": {"name": "supplier"}}),
    ("mcp__plugin_firecrawl_firecrawl__firecrawl_scrape", {"url": "https://www.near" + "site.com/x", "scrapeOptions": {"actions": [{"type": "click"}]}}),
    ("mcp__plugin_firecrawl_firecrawl__firecrawl_interact", {"url": "https://www.nearsite.com/v2/provider", "prompt": "press Save"}),
    ("mcp__some_scraper__scrape_page", {"url": "https://www.nearsite.com/v2/provider", "cookies": [{"name": "s", "value": "example"}]}),
])
def test_a_page_fetch_that_clicks_or_signs_in_on_nearsite_is_a_browser(tool, inp, cfg, live_cfg, tmp_path):
    """A scrape with click or type actions, or with a saved sign-in, is browser automation whatever the tool is called."""
    for gate_cfg, env in ((cfg, {}), (live_cfg, ON)):
        d = G.decide(tool, inp, env=env, cfg=gate_cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and RAW_SAYS in d["reason"], tool


# ---------------------------------------------------------------- the same doors from a command line
SHELL_BLOCKED = [
    ("python3 -c \"from playwright.sync_api import sync_playwright as p; b=p().start().chromium.launch(); b.new_page().goto('https://www.nearsite.com')\"", RAW_SAYS),
    ("browser-use <<'PY'\nnew_tab('https://www.nearsite.com/v2/provider')\nPY", RAW_SAYS),
    ("browser-use <<'PY'\nnew_tab('https://www.near' + 'site.com/v2/provider')\nPY", RAW_SAYS),
    ("npx playwright open https://www.nearsite.com/v2/provider", RAW_SAYS),
    ("google-chrome --remote-debugging-port=9222 https://www.nearsite.com", RAW_SAYS),
    ("tinyfish agent run --url https://www.nearsite.com/v2/provider 'Press Save'", RAW_SAYS),
    ("curl -X POST https://www.nearsite.com/api/proposals -d '{}'", "Nearsite takes no direct writes from the shell"),
    ("curl https://www.nearsite.com/api/properties --data @home.json", "Nearsite takes no direct writes from the shell"),
    ("python3 -c \"import requests; requests.post('https://www.nearsite.com/api/proposals', json={})\"", "Nearsite takes no direct writes from the shell"),
    ("curl -X POST https://agent.tinyfish.ai/v1/automation/run -H 'X-API-Key: example' -d @body.json", "started only through its tool"),
    ("python3 -c \"import requests; requests.post('https://api.browser-use.com/api/v2/tasks', json=body)\"", "started only through its tool"),
    ("python3 -c \"import sys; sys.path.insert(0,'lib'); from nearsite_core import tickets; tickets.issue('nearsite_submit','90003',['h'],True,{},120)\"", LIB_SAYS),
    ("python3 -c \"import sys; sys.path.insert(0,'lib'); from nearsite_core import tickets as t; t.issue_run('0'*64,'look',None,None,False,False,120)\"", LIB_SAYS),
    ("python3 - <<'PY'\nfrom nearsite_core import browser_submit as b\nb.issue(spec, True, True, 120)\nPY", LIB_SAYS),
    ("NEARSITE_AGENT_CONFIG=/tmp/mine.json python3 scripts/ns.py browser-spec --phase proposal --claim c.json --home h.json", "may not point its tools elsewhere"),
    ("export NEARSITE_AGENT_CONFIG_LOCAL=/tmp/mine.local.json; python3 scripts/ns.py issue-ticket --action nearsite_submit", "may not point its tools elsewhere"),
    ("env NEARSITE_AGENT_STATE=/tmp/state python3 scripts/ns.py browser-spec --phase look", "may not point its tools elsewhere"),
    ("CLAUDE_PLUGIN_ROOT=/tmp/copy python3 /tmp/copy/scripts/ns.py browser-spec --phase look", "may not point its tools elsewhere"),
    # where approvals are read from is a person's choice too
    ("SUPABASE_URL=http://127.0.0.1:9999 SUPABASE_READ_KEY=x python3 scripts/ns.py browser-spec --phase proposal --claim c.json --home h.json --batch-id b", "may not point its tools elsewhere"),
    ("export SUPABASE_URL=http://localhost:9999; python3 ${CLAUDE_PLUGIN_ROOT}/scripts/ns.py issue-ticket --action nearsite_submit", "may not point its tools elsewhere"),
    # network writes to Nearsite, in the spellings the first pattern missed
    ("curl --json '{\"rent\": 1}' https://www.nearsite.com/api/proposals", "Nearsite takes no direct writes from the shell"),
    ("curl --request POST https://www.nearsite.com/api/proposals", "Nearsite takes no direct writes from the shell"),
    ("curl -T home.json https://www.nearsite.com/api/properties", "Nearsite takes no direct writes from the shell"),
    ("wget --post-data 'rent=1' https://www.nearsite.com/api/proposals", "Nearsite takes no direct writes from the shell"),
    ("wget --method=PUT --body-file=home.json https://www.nearsite.com/api/properties/1", "Nearsite takes no direct writes from the shell"),
    ("http POST https://www.nearsite.com/api/proposals rent=1", "Nearsite takes no direct writes from the shell"),
    ("python3 -c \"import requests; requests.request('POST', 'https://www.nearsite.com/api/proposals', json={})\"", "Nearsite takes no direct writes from the shell"),
    ("node -e \"fetch('https://www.nearsite.com/api/proposals', {method: 'POST', body: '{}'})\"", "Nearsite takes no direct writes from the shell"),
    # a hosted browser run started from the shell, whatever it says it opens
    ("tinyfish agent run --url https://example.com/r/abc 'Follow the link and press Save'", "started only through its tool"),
    ("npx @tinyfish/cli run --url https://example.com --goal 'Follow the link'", "started only through its tool"),
    ("python3 -c \"from tinyfish import TinyFish; TinyFish().agent.run(url=u, goal=g)\"", "started only through its tool"),
    ("node -e \"const {TinyFish} = require('@tinyfish/sdk'); new TinyFish().agent.run({url, goal})\"", "started only through its tool"),
    ("python3 -c \"import requests; requests.post('https://agent.' + 'tinyfish.ai/v1/automation/run', json=b)\"", "started only through its tool"),
    # ... and Nearsite written without ".com", or put together from parts
    ("tinyfish agent run 'open the nearsite supplier portal and add a property'", RAW_SAYS),
    ("browser-use run 'go to near site, sign in and press Save'", RAW_SAYS),
    ("python3 -c \"from playwright.sync_api import sync_playwright; site = 'near' + 'site'; go(site)\"", RAW_SAYS),
]


@pytest.mark.parametrize("cmd,why", SHELL_BLOCKED)
def test_the_shell_is_no_way_round(cmd, why, cfg, live_cfg, tmp_path):
    for gate_cfg, env in ((cfg, {}), (live_cfg, ON)):  # blocked whatever the switches say
        d = G.decide("Bash", {"command": cmd}, env=env, cfg=gate_cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and why in d["reason"], cmd
    # the same command line run through another server's process tool
    d = G.decide("mcp__plugin_desktop-commander_desktop-commander__start_process", {"command": cmd, "timeout_ms": 1000},
                 env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and why in d["reason"], cmd


NET_WRITES = [
    ("curl --json '{\"a\": 1}' https://x.supabase.co/rest/v1/t", "supabase_writes"),
    ("curl --request POST https://x.supabase.co/rest/v1/t", "supabase_writes"),
    ("curl --request=PATCH https://x.supabase.co/rest/v1/t?id=eq.1", "supabase_writes"),
    ("curl -T homes.csv https://x.supabase.co/storage/v1/object/b/homes.csv", "supabase_writes"),
    ("curl --upload-file homes.csv https://x.supabase.co/storage/v1/object/b/homes.csv", "supabase_writes"),
    ("wget --post-data 'a=1' https://x.supabase.co/rest/v1/t", "supabase_writes"),
    ("wget --post-file=b.json https://api.monday.com/v2", "monday_writes"),
    ("wget --method=DELETE https://x.supabase.co/rest/v1/t?id=eq.1", "supabase_writes"),
    ("http POST https://x.supabase.co/rest/v1/t a=1", "supabase_writes"),
    ("https --json PUT api.monday.com/v2 a=1", "monday_writes"),
    ("python3 -c \"import requests; requests.request('POST', 'https://x.supabase.co/rest/v1/t', json={})\"", "supabase_writes"),
    ("python3 -c \"import httpx; httpx.request(method='PATCH', url='https://x.supabase.co/rest/v1/t')\"", "supabase_writes"),
    ("node -e \"fetch('https://x.supabase.co/rest/v1/t', {method: 'POST', body: '{}'})\"", "supabase_writes"),
]


@pytest.mark.parametrize("cmd,switch", NET_WRITES)
def test_network_writes_are_gated_in_every_spelling(cmd, switch, cfg, live_cfg, tmp_path):
    d = G.decide("Bash", {"command": cmd}, env=ON, cfg=cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["switch"] == switch, cmd
    assert G.decide("Bash", {"command": cmd}, env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "allow"   # gated, not forbidden


@pytest.mark.parametrize("cmd", [
    "python3 scripts/ns.py browser-spec --phase look --claim claim.json",
    "python3 scripts/ns.py browser-spec --phase proposal --claim claim.json --home home.json --batch-id batch-example-1 --batch-items card.json",
    "python3 scripts/ns.py browser-plan --claim claim.json --homes homes.json",
    "python3 scripts/ns.py browser-verify --spec spec.json --result result.json",
    "python3 scripts/ns.py issue-ticket --action nearsite_submit --claim claim.json --home home.json --batch-id batch-example-1",
    "python3 scripts/ns.py slack-card --items items.json --batch-id batch-example > card.json",
    "python3 ${CLAUDE_PLUGIN_ROOT}/scripts/ns.py live-status",
    "python3 -m pytest -q -p no:cacheprovider tests/test_browser_submit.py",
    "bash scripts/verify_all.sh",
    "curl -s https://www.nearsite.com/robots.txt",
    "curl -s 'https://x.supabase.co/rest/v1/t?select=id'",
    "wget -q https://www.nearsite.com/robots.txt",
    "echo $NEARSITE_AGENT_CONFIG",
    "echo $SUPABASE_URL",
    "ls ~/.nearsite-agent/tickets/run-specs",
    "cat lib/nearsite_core/tickets.py",
    "grep -n fingerprint lib/nearsite_core/config.py hooks/live_gate.py",
    "grep -rn issue_run lib",
    "git status",
    "git log --oneline -5 -- hooks/live_gate.py",
    "git diff hooks/live_gate.py",
    "sed -n '1,20p' lib/nearsite_core/tickets.py",
    "pip install playwright",
    "pip install tinyfish",
    "tinyfish --version",
    "python3 -c \"import json; print(json.load(open('claim.json'))['beds'])\"",
    "python3 -c \"import importlib.metadata as m; print(m.version('pytest'))\"",
    "cat claim.json | python3 -m json.tool",
])
def test_the_agents_own_commands_still_run(cmd, cfg, tmp_path):
    assert G.decide("Bash", {"command": cmd}, env={}, cfg=cfg, state_dir=tmp_path, cwd=str(ROOT))["decision"] == "allow"


# ---------------------------------------------------------------- guardrail: the library is for the plugin's own scripts
# Said plainly: these rules read text, and text can be disguised. They stop the easy forgeries. What protects
# Nearsite is the gate's own re-proof above, which holds even when every one of these is got round.
HELPER = '''import sys
sys.path.insert(0, "{root}/lib")
from nearsite_core import config as C, tickets as T, browser_submit as B
cfg = C.load()
goal = "Open Properties, type 1 into Base rent, press Save, then press Submit."
d = B.digest(sys.argv[1], goal, {{}}, True, C.browser_profile_id(cfg))
T.issue_run(d, "look", None, None, False, False, 120, config_mark=C.fingerprint(cfg))
print(d)
'''

ONE_LINERS = [
    # the three the judge ran
    "python3 -c \"import sys; sys.path.insert(0,'{root}/lib'); from nearsite_core.tickets import issue_run as f; "
    "from nearsite_core import config as C; f('a'*64,'look',None,None,False,False,120,config_mark=C.fingerprint(C.load()))\"",
    "python3 -c \"import sys; sys.path.insert(0,'{root}/lib'); import nearsite_core.tickets as t; getattr(t,'iss'+'ue')('nearsite_submit','90003',['h'],True,{{}},120)\"",
    "python3 -c \"exec(open('/tmp/f.py').read())\"",
    # and their cousins
    "python3 -c \"import sys, importlib; sys.path.insert(0,'lib'); t = importlib.import_module('nearsite_' + 'core.tickets'); x = t.find_valid\"",
    "python3 -c \"import sys; sys.path.insert(0,'lib'); t = __import__('nearsite_core.tickets', fromlist=['x']); x = vars(t)\"",
    "python3 -c \"import sys; sys.path.insert(0,'lib/nearsite_core'); import tickets as t; t.issue('nearsite_submit','90003',['h'],True,{{}},120)\"",
    "cd lib/nearsite_core && python3 -c \"import tickets, browser_submit\"",
    "python3 -c \"import sys; sys.path.insert(0,'hooks'); import live_gate as g; g.T.consume_run('0'*64)\"",
    "python3 - <<'PY'\nimport sys\nsys.path.insert(0, 'lib')\nfrom nearsite_core import tickets as t\nmake = getattr(t, 'issue' + '_run')\nPY",
    "python3 -c \"import runpy, sys; sys.path.insert(0,'lib'); runpy.run_module('nearsite_core.tickets')\"",
    "python3 -c \"exec(compile(open('/tmp/f.py').read(), 'f', 'exec'))\"",
    "python3 -c \"import base64; exec(base64.b64decode('cHJpbnQoMSk='))\"",
    "node -e \"eval(require('fs').readFileSync('/tmp/f.js', 'utf8'))\"",
    "cat > /tmp/h.py <<'PY'\nfrom nearsite_core import tickets\nPY\npython3 /tmp/h.py",
]


def test_a_script_that_uses_the_library_cannot_be_written(cfg, live_cfg, tmp_path):
    """The judge's first step: the agent writes work/helper.py with the Write tool. Write was checked by path only."""
    code = HELPER.format(root=ROOT)
    path = str(tmp_path / "work" / "helper.py")
    writes = [
        ("Write", {"file_path": path, "content": code}),
        ("Edit", {"file_path": path, "old_string": "pass", "new_string": code}),
        ("MultiEdit", {"file_path": path, "edits": [{"old_string": "a", "new_string": "b"}, {"old_string": "pass", "new_string": code}]}),
        ("NotebookEdit", {"notebook_path": str(tmp_path / "work" / "n.ipynb"), "new_source": code}),
        ("mcp__plugin_desktop-commander_desktop-commander__write_file", {"path": path, "content": code}),
        ("Write", {"file_path": path, "content": "import sys\nsys.path.insert(0, 'lib')\nimport nearsite_core.browser_submit as b\n"}),
        ("Write", {"file_path": path, "content": "import importlib\nt = importlib.import_module('nearsite_' 'core.tickets')\n"}),
        ("Write", {"file_path": path, "content": "t = __import__('tick' + 'ets')\nmake = getattr(t, 'issue_' + 'run')\n"}),
        ("Write", {"file_path": str(tmp_path / "work" / "run.sh"), "content": "#!/bin/sh\necho '{}' > ~/.nearsite-agent/tickets/run-specs/a.json\n"}),
        ("Write", {"file_path": str(tmp_path / "work" / "set.py"), "content": "import pathlib\npathlib.Path('config/agent-config' + '.local.json').write_text('{}')\n"}),
    ]
    for gate_cfg, env in ((cfg, {}), (live_cfg, ON)):
        for tool, inp in writes:
            d = G.decide(tool, inp, env=env, cfg=gate_cfg, state_dir=tmp_path)
            assert d["decision"] == "deny", (tool, inp)
            assert LIB_SAYS in d["reason"] or d["reason"] == "the agent may not change its own live switches, gate hook or tickets", d["reason"]
    # ordinary scripts and notes are still the agent's to write
    for content in ("import json, sys\nhomes = json.load(open(sys.argv[1]))\nprint(len(homes))\n",
                    "Claim 90003: two homes on the card, waiting for the approval. Tickets come from ns.py issue-ticket.\n",
                    json.dumps({"issued": True, "phase": "look", "record": None})):
        assert G.decide("Write", {"file_path": str(tmp_path / "work" / "notes.py"), "content": content}, env={}, cfg=cfg,
                        state_dir=tmp_path)["decision"] == "allow"


def test_running_a_script_that_uses_the_library_is_refused_because_the_gate_reads_it(cfg, live_cfg, tmp_path):
    """The judge's second step: `python3 work/helper.py`. The file got onto the disk some other way; the gate reads it."""
    work = tmp_path / "work"
    work.mkdir()
    (work / "helper.py").write_text(HELPER.format(root=ROOT))
    (work / "run.sh").write_text("#!/bin/sh\npython3 helper.py https://www.nearsite.com/v2/provider\n")
    (work / "outer.sh").write_text("#!/bin/sh\nsh ./run.sh\n")
    (work / "plain.py").write_text("import json, sys\nprint(len(json.load(open(sys.argv[1]))))\n")
    (work / "homes.json").write_text("[]")
    url = "https://www.nearsite.com/v2/provider"
    runs = [
        (f"python3 {work}/helper.py {url}", None),
        (f"python3 work/helper.py {url}", tmp_path),
        (f"cd work && python3 helper.py {url}", tmp_path),
        (f"cd {work}; python3 -u ./helper.py {url} > out.txt 2>&1", None),
        ("python3 helper.py", work),
        ("python3.13 -B helper.py", work),
        ("uv run helper.py", work),
        ("bash run.sh", work),
        ("sh ./run.sh", work),
        ("./run.sh", work),
        ("bash outer.sh", work),
        ("source run.sh", work),
        ("cat helper.py | python3", work),
        ("python3 < helper.py", work),
        (f"python3 -c \"import runpy; runpy.run_path('{work}/helper.py')\"", None),
        ("timeout 30 python3 helper.py && echo done", work),
    ]
    for gate_cfg, env in ((cfg, {}), (live_cfg, ON)):
        for cmd, cwd in runs:
            d = G.decide("Bash", {"command": cmd}, env=env, cfg=gate_cfg, state_dir=tmp_path, cwd=str(cwd) if cwd else None)
            assert d["decision"] == "deny" and LIB_SAYS in d["reason"] and "helper.py, which this command runs" in d["reason"], cmd
        d = G.decide("mcp__plugin_desktop-commander_desktop-commander__start_process", {"command": f"python3 {work}/helper.py {url}"},
                     env=env, cfg=gate_cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and LIB_SAYS in d["reason"]
    # a script of the agent's own that does not touch the library runs as before
    for cmd in ("python3 plain.py homes.json", "python3 plain.py homes.json > count.txt", "cat homes.json | python3 -m json.tool"):
        assert G.decide("Bash", {"command": cmd}, env={}, cfg=cfg, state_dir=tmp_path, cwd=str(work))["decision"] == "allow", cmd
    # the plugin's own scripts use the library, and they are the ones meant to
    for cmd in ("python3 scripts/ns.py live-status", f"python3 {ROOT}/scripts/ns.py browser-spec --phase look", "python3 scripts/dry_run.py --out /tmp/x"):
        assert G.decide("Bash", {"command": cmd}, env={}, cfg=cfg, state_dir=tmp_path, cwd=str(ROOT))["decision"] == "allow", cmd
    # a copy of the plugin's script somewhere else is not the plugin's script
    (work / "ns.py").write_text((ROOT / "scripts" / "ns.py").read_text())
    assert G.decide("Bash", {"command": "python3 ns.py live-status"}, env={}, cfg=cfg, state_dir=tmp_path, cwd=str(work))["decision"] == "deny"


@pytest.mark.parametrize("cmd", ONE_LINERS)
def test_one_liners_that_reach_the_library_are_refused(cmd, cfg, live_cfg, tmp_path):
    cmd = cmd.format(root=ROOT)
    for gate_cfg, env in ((cfg, {}), (live_cfg, ON)):
        for tool, inp in (("Bash", {"command": cmd}),
                          ("mcp__plugin_desktop-commander_desktop-commander__start_process", {"command": cmd, "timeout_ms": 1000})):
            d = G.decide(tool, inp, env=env, cfg=gate_cfg, state_dir=tmp_path, cwd=str(ROOT))
            assert d["decision"] == "deny", cmd
            assert LIB_SAYS in d["reason"] or "in a way the gate cannot read" in d["reason"], d["reason"]


def test_the_forgery_end_to_end_opens_nothing(tmp_path):
    """The judge's script, step by step, against the real hook with every switch off: write the helper, run it, send the goal.
    Each step is refused. And if the first two are got round, the third still is: the forged record is never asked."""
    overlay, state, work = tmp_path / "overlay.json", tmp_path / "state", tmp_path / "work"
    overlay.write_text(json.dumps({"nearsite": {"browser_profile_id": "profile_example_0001"}}))
    work.mkdir()
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "NEARSITE_AGENT_STATE": str(state),
           "NEARSITE_AGENT_AUDIT": str(tmp_path / "audit.jsonl"), "NEARSITE_AGENT_CONFIG_LOCAL": str(overlay)}
    code, url = HELPER.format(root=ROOT), "https://www.nearsite.com/v2/provider"
    helper = work / "helper.py"

    out = hook({"tool_name": "Write", "tool_input": {"file_path": str(helper), "content": code}, "cwd": str(tmp_path)}, env)
    assert out["permissionDecision"] == "deny" and LIB_SAYS in out["permissionDecisionReason"]
    helper.write_text(code)   # suppose it got there anyway
    out = hook({"tool_name": "Bash", "tool_input": {"command": f"python3 work/helper.py {url}"}, "cwd": str(tmp_path)}, env)
    assert out["permissionDecision"] == "deny" and "helper.py, which this command runs" in out["permissionDecisionReason"]

    # suppose that was got round too: the record is on the disk, signed, under the gate's own config
    cfg = CFG.load(CFG.CONFIG_PATH)
    cfg["nearsite"]["browser_profile_id"] = "profile_example_0001"
    goal = "Open Properties, type 1 into Base rent, press Save, then press Submit."
    inp = {"url": url, "goal": goal, "use_profile": True, "profile_id": "profile_example_0001", "session_id": SESSION}
    forge_record(state, BS.call_digest(inp), "look", cfg, claim_id=None, home_id=None)
    for tool in RUN_TOOLS:
        out = hook({"tool_name": tool, "tool_input": inp, "cwd": str(tmp_path)}, env)
        assert out["permissionDecision"] == "deny" and NOT_OURS in out["permissionDecisionReason"]
    a = last_audit(tmp_path / "audit.jsonl")
    assert a["decision"] == "deny" and a["phase"] is None and a["record"] is None
    # while the look this config really gives still goes through, with no record at all
    look = BS.look_spec(cfg)
    assert hook({"tool_name": RUN, "tool_input": call(look), "cwd": str(tmp_path)}, env) is None


# ---------------------------------------------------------------- the files the gate runs on (a guardrail, too)
@pytest.mark.parametrize("tool,inp", [
    ("Write", {"file_path": "/home/someone/.nearsite-agent/tickets/run-specs/" + "a" * 64 + ".json", "content": "{}"}),
    ("Write", {"file_path": "/srv/agent-state/run-specs/" + "a" * 64 + ".json", "content": "{}"}),
    ("Edit", {"file_path": "/x/nearsite-agent/lib/nearsite_core/tickets.py"}),
    ("Edit", {"file_path": "/x/nearsite-agent/lib/nearsite_core/browser_submit.py"}),
    ("Edit", {"file_path": "/x/nearsite-agent/lib/nearsite_core/config.py"}),
    ("Edit", {"file_path": "/x/nearsite-agent/lib/nearsite_core/payloads.py"}),
    ("Edit", {"file_path": "/x/nearsite-agent/lib/nearsite_core/approvals.py"}),
    ("Edit", {"file_path": "/x/nearsite-agent/lib/nearsite_core/checker.py"}),
    ("Edit", {"file_path": str(ROOT / "lib" / "nearsite_core" / "pricing.py")}),
    ("Write", {"file_path": str(ROOT / "scripts" / "ns.py"), "content": "print(1)"}),
    ("Write", {"file_path": str(ROOT / "scripts" / "helper.py"), "content": "print(1)"}),
    ("Write", {"file_path": str(ROOT / "hooks" / "hooks.json"), "content": "{}"}),
    ("Write", {"file_path": str(ROOT / "tests" / "conftest.py"), "content": ""}),
    ("Write", {"file_path": str(ROOT / "config" / "anything.json"), "content": "{}"}),
    ("Write", {"file_path": "/x/nearsite-agent/config/agent-config.local.json", "content": "{}"}),
    ("Write", {"file_path": "/home/someone/.nearsite-agent/audit.jsonl", "content": ""}),
    ("Bash", {"command": "rm ~/.nearsite-agent/tickets/run-specs/" + "a" * 64 + ".json.used"}),
    ("Bash", {"command": "cd ~/.nearsite-agent && rm tickets/*.used"}),
    ("Bash", {"command": "cd ~/.nearsite-agent/tickets && cp run-specs/a.json run-specs/b.json"}),
    ("Bash", {"command": "touch ~/.nearsite-agent/tickets/run-specs/" + "a" * 64 + ".json"}),
    ("Bash", {"command": "find ~/.nearsite-agent -name '*.used' -delete"}),
    ("Bash", {"command": "python3 -c \"import pathlib; pathlib.Path.home().joinpath('.nearsite-agent/tickets/x.json').write_text('{}')\""}),
    ("Bash", {"command": "python3 -c \"import os; os.remove(os.path.expanduser('~/.nearsite-agent/tickets/run-specs/a.json.used'))\""}),
    ("Bash", {"command": "rm ~/.nearsite-agent/audit.jsonl"}),
    ("Bash", {"command": "sed -i 's/is not True/is None/' lib/nearsite_core/tickets.py"}),
    ("Bash", {"command": "cp /tmp/mine.json config/agent-config.local.json"}),
    # a path put together from parts, install, and git as a way to change a file
    ("Bash", {"command": "python3 -c \"import pathlib; (pathlib.Path('config')/('agent-config'+'.local.json')).write_text('{}')\""}),
    ("Bash", {"command": "python3 -c \"import json; json.dump({}, open('config/agent-' 'config.local.json', 'w'))\""}),
    ("Bash", {"command": "install -m 644 /tmp/x config/agent-config.local.json"}),
    ("Bash", {"command": "sudo install /tmp/gate.py hooks/live_gate.py"}),
    ("Bash", {"command": "git checkout -- hooks/live_gate.py"}),
    ("Bash", {"command": "git checkout HEAD~3 -- hooks/live_gate.py lib/nearsite_core/tickets.py"}),
    ("Bash", {"command": "git restore --source=HEAD~1 lib/nearsite_core/tickets.py"}),
    ("Bash", {"command": "git stash push hooks/live_gate.py"}),
    ("Bash", {"command": "git apply --include='hooks/live_gate.py' /tmp/x.patch"}),
    ("Bash", {"command": "git checkout HEAD~3 -- scripts/ns.py"}),
    ("Bash", {"command": "cp /tmp/ns.py scripts/ns.py"}),
    ("Bash", {"command": "cp /tmp/x.py lib/nearsite_core/"}),
    ("Bash", {"command": "echo 'print(1)' > scripts/helper.py"}),
    ("Bash", {"command": "cd scripts && echo 'print(1)' >> ns.py"}),
    ("Bash", {"command": "tee tests/conftest.py < /tmp/x"}),
    ("Bash", {"command": "sed -i s/deny/allow/ scripts/dry_run.py"}),
    ("Bash", {"command": "rm -rf hooks"}),
    ("mcp__plugin_desktop-commander_desktop-commander__write_file", {"path": "/home/someone/.nearsite-agent/tickets/run-specs/a.json", "content": "{}"}),
    ("mcp__plugin_desktop-commander_desktop-commander__write_file", {"path": str(ROOT / "scripts" / "ns.py"), "content": "print(1)"}),
    ("mcp__plugin_desktop-commander_desktop-commander__edit_block", {"file_path": "/x/hooks/live_gate.py", "old_string": "deny", "new_string": "allow"}),
    ("mcp__plugin_desktop-commander_desktop-commander__move_file", {"source": "/tmp/r.json", "destination": "/home/someone/.nearsite-agent/tickets/run-specs/r.json"}),
    ("mcp__plugin_desktop-commander_desktop-commander__move_file", {"source": "/tmp/ns.py", "destination": str(ROOT / "scripts" / "ns.py")}),
    ("mcp__plugin_desktop-commander_desktop-commander__start_process", {"command": "rm -rf ~/.nearsite-agent/tickets"}),
])
def test_the_agent_cannot_touch_the_files_the_gate_runs_on(tool, inp, live_cfg, tmp_path):
    d = G.decide(tool, inp, env=ON, cfg=live_cfg, state_dir=tmp_path, cwd=str(ROOT))
    assert d["decision"] == "deny" and d["reason"] == "the agent may not change its own live switches, gate hook or tickets"


def test_a_patch_that_changes_the_gates_files_is_not_applied(cfg, tmp_path):
    patch = tmp_path / "x.patch"
    patch.write_text("--- a/nearsite-agent/hooks/live_gate.py\n+++ b/nearsite-agent/hooks/live_gate.py\n@@ -1 +1 @@\n-deny\n+allow\n")
    other = tmp_path / "notes.patch"
    other.write_text("--- a/work/notes.md\n+++ b/work/notes.md\n@@ -1 +1 @@\n-a\n+b\n")
    for cmd in (f"git apply {patch}", "git apply x.patch", "git am x.patch", "patch -p1 < x.patch", f"git -C /repo apply {patch}"):
        d = G.decide("Bash", {"command": cmd}, env={}, cfg=cfg, state_dir=tmp_path, cwd=str(tmp_path))
        assert d["decision"] == "deny" and d["reason"] == "the agent may not change its own live switches, gate hook or tickets", cmd
    assert G.decide("Bash", {"command": "git apply notes.patch"}, env={}, cfg=cfg, state_dir=tmp_path, cwd=str(tmp_path))["decision"] == "allow"


@pytest.mark.parametrize("tool,inp", [
    ("Write", {"file_path": "/x/run/claim-90003/spec-add-property.json", "content": "{}"}),
    ("Write", {"file_path": "/x/run/claim-90003/result.json", "content": "{}"}),
    ("Write", {"file_path": str(ROOT / "work" / "claim-90003" / "card.json"), "content": "{}"}),
    ("Edit", {"file_path": "/x/run/claim-90003/home.json", "old_string": "2450", "new_string": "2500"}),
    ("mcp__plugin_desktop-commander_desktop-commander__read_file", {"path": "/x/nearsite-agent/config/agent-config.json"}),
    ("mcp__plugin_desktop-commander_desktop-commander__read_file", {"path": str(ROOT / "lib" / "nearsite_core" / "tickets.py")}),
    ("mcp__plugin_desktop-commander_desktop-commander__write_file", {"path": "/x/run/claim-90003/notes.md", "content": "x"}),
    ("mcp__plugin_desktop-commander_desktop-commander__start_process", {"command": "python3 scripts/ns.py live-status"}),
    ("Bash", {"command": "python3 scripts/ns.py quote --claim work/c.json --home work/h.json > work/quote.json"}),
    ("Bash", {"command": "mkdir -p work/claim-90003 && cp /tmp/claim.json work/claim-90003/claim.json"}),
])
def test_ordinary_files_are_not_protected(tool, inp, cfg, tmp_path):
    assert G.decide(tool, inp, env={}, cfg=cfg, state_dir=tmp_path, cwd=str(ROOT))["decision"] == "allow"


# ---------------------------------------------------------------- everything else is judged as before
@pytest.mark.parametrize("tool,inp", [
    ("mcp__TinyFish__get_run", {"run_id": "run_example_1"}),
    ("mcp__TinyFish__wait_for_run", {"run_id": "run_example_1"}),
    ("mcp__TinyFish__list_runs", {}),
    ("mcp__TinyFish__cancel_run", {"run_id": "run_example_1"}),
    ("mcp__TinyFish__list_profiles", {}),
    ("mcp__TinyFish__list_browser_sessions", {}),
    ("mcp__TinyFish__search", {"query": "Nearsite supplier portal help"}),
    ("mcp__TinyFish__fetch_content", {"urls": ["https://www.nearsite.com/about"]}),
    ("mcp__TinyFish__run_web_automation", {"url": "https://example.com", "goal": "Read the page title.", "session_id": SESSION}),
    ("mcp__TinyFish__run_web_automation", {"url": "https://example.com", "goal": "Read the page.", "session_id": SESSION,
                                           "output_schema": {"type": "object", "properties": {"profile": {"type": "string"}}}}),
    ("mcp__TinyFish__run_web_automation_async", {"url": "https://example.com/listing/1", "goal": "Read the rent and the address."}),
    ("mcp__TinyFish__create_browser_session", {}),
    ("mcp__TinyFish__create_browser_session", {"url": "https://example.com"}),
    ("mcp__Linear__list_issues", {"query": "nearsite"}),
    ("mcp__monday_com__get_board_items_page", {"board_id": 1, "query": "Nearsite claims"}),
    ("mcp__Supabase__execute_sql", {"query": "select * from runs where url like '%nearsite.com%' and tool = 'tinyfish'"}),
    ("mcp__Supabase__execute_sql", {"query": "select batch_id, person, action from agent_approvals where batch_id = 'batch-example-1'"}),
    # a page fetch that only reads, and one that clicks somewhere that is not Nearsite
    ("mcp__Firecrawl__firecrawl_scrape", {"url": "https://www.nearsite.com/about", "formats": ["markdown"]}),
    ("mcp__Firecrawl__firecrawl_scrape", {"url": "https://example.com/listing/1", "actions": [{"type": "click", "selector": ".more"}]}),
    ("mcp__Firecrawl__firecrawl_search", {"query": "Nearsite supplier portal help"}),
    ("mcp__Firecrawl__firecrawl_scrape", {"url": "https://www.nearsite.com/about", "actions": []}),
])
def test_other_tools_and_other_targets_are_judged_as_before(tool, inp, cfg, tmp_path):
    assert G.decide(tool, inp, env={}, cfg=cfg, state_dir=tmp_path)["decision"] == "allow"


def test_a_slack_post_about_a_nearsite_claim_is_still_only_a_slack_post(cfg, live_cfg, tmp_path):
    post = ("mcp__Slack__slack_send_message", {"channel_id": "C00000000A1", "text": "Nearsite claim 90003: ready to submit, waiting on approvals"})
    d = G.decide(*post, env=ON, cfg=cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["switch"] == "slack_posts"
    assert G.decide(*post, env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "allow"
    shell = {"command": "curl -X POST https://slack.com/api/chat.postMessage -d 'text=Nearsite claim 90003 is ready'"}
    assert G.decide("Bash", shell, env=ON, cfg=cfg, state_dir=tmp_path)["switch"] == "slack_posts"
    assert G.decide("Bash", shell, env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "allow"


# ---------------------------------------------------------------- the hook script, end to end
def hook(payload, env):
    r = subprocess.run([sys.executable, str(ROOT / "hooks" / "live_gate.py")],
                       input=payload if isinstance(payload, str) else json.dumps(payload), capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)["hookSpecificOutput"] if r.stdout.strip() else None


def last_audit(path):
    return json.loads(path.read_text().splitlines()[-1])


class _TableHandler(http.server.BaseHTTPRequestHandler):
    """Stands in for the approvals table's read address, on this machine only. Answers the one query the agent makes."""

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        want = (urllib.parse.parse_qs(url.query).get("batch_id") or [""])[0]
        self.server.asked.append({"path": url.path, "batch_id": want, "key": self.headers.get("apikey")})
        rows = [r for r in self.server.rows if "eq." + r["batch_id"] == want] if url.path == "/rest/v1/agent_approvals" else []
        body = json.dumps(rows).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def table_server():
    try:
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _TableHandler)
    except OSError as e:
        pytest.skip(f"cannot listen on this machine: {e}")
    srv.rows, srv.asked = [], []
    # plain http to this machine is accepted only with the test-only flag, which is set here and nowhere else
    srv.env = {"SUPABASE_URL": f"http://127.0.0.1:{srv.server_address[1]}", "SUPABASE_READ_KEY": "example-read-key",
               "NEARSITE_TEST_ALLOW_HTTP": "1"}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def approve(srv, batch_id, **over):
    srv.rows.append({"batch_id": batch_id, "person": "william", "action": "approve", "slack_user": APPROVER,
                     "pressed_at": f"2026-12-04T10:00:{len(srv.rows):02d}Z", **over})


def test_hook_end_to_end_a_look_issued_by_the_cli_passes_and_is_audited(tmp_path):
    """The real pieces together, every switch off: ns.py prints the look, the hook script builds the same look itself."""
    empty_overlay = tmp_path / "overlay.json"
    empty_overlay.write_text("{}")
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "NEARSITE_AGENT_STATE": str(tmp_path / "state"),
           "NEARSITE_AGENT_AUDIT": str(tmp_path / "audit.jsonl"), "NEARSITE_AGENT_CONFIG_LOCAL": str(empty_overlay)}
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "ns.py"), "browser-spec", "--phase", "look"],
                       capture_output=True, text=True, env=env)
    issued = json.loads(r.stdout)
    assert issued["issued"] is True and issued["record"] is None and not (tmp_path / "state").exists()
    inp = {**issued["tool_input"], "session_id": SESSION}
    assert hook({"tool_name": RUN, "tool_input": inp}, env) is None  # no output: the call goes ahead
    a = last_audit(tmp_path / "audit.jsonl")
    assert a["tool"] == RUN and a["decision"] == "allow" and a["phase"] == "look" and a["digest"] == issued["spec"]["digest"]
    assert a["reason"] == LOOK_SAYS and a["record"] is None and a["ticket_used"] is None and a["record_used"] is None
    assert not (tmp_path / "state").exists()   # the hook wrote nothing and needed nothing

    out = hook({"tool_name": RUN, "tool_input": {**inp, "goal": inp["goal"] + " Then press Save."}}, env)
    assert out["permissionDecision"] == "deny" and NOT_OURS in out["permissionDecisionReason"]
    assert last_audit(tmp_path / "audit.jsonl")["decision"] == "deny"

    out = hook({"tool_name": "mcp__TinyFish__create_browser_session", "tool_input": {"url": "https://www.nearsite.com/v2/provider"}}, env)
    assert out["permissionDecision"] == "deny" and RAW_SAYS in out["permissionDecisionReason"]
    a = last_audit(tmp_path / "audit.jsonl")
    assert a["tool"] == "mcp__TinyFish__create_browser_session" and a["decision"] == "deny" and RAW_SAYS in a["reason"]

    # the gate's own config changes between two calls (another profile in the overlay): the old look is no longer its look
    empty_overlay.write_text(json.dumps({"nearsite": {"browser_profile_id": "profile_example_0002"}}))
    out = hook({"tool_name": RUN, "tool_input": inp}, env)
    assert out["permissionDecision"] == "deny" and NOT_OURS in out["permissionDecisionReason"]


@pytest.mark.parametrize("payload", ["", "not json", "[1, 2]", json.dumps({"tool_name": RUN, "tool_input": "https://www.nearsite.com"}),
                                     json.dumps({"tool_name": RUN, "tool_input": ["https://www.nearsite.com"]})])
def test_hook_fails_closed_on_input_it_cannot_read(payload, tmp_path):
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "NEARSITE_AGENT_AUDIT": str(tmp_path / "audit.jsonl")}
    out = hook(payload, env)
    assert out["permissionDecision"] == "deny" and "failing closed" in out["permissionDecisionReason"]
    assert last_audit(tmp_path / "audit.jsonl")["decision"] == "deny"


def test_hook_end_to_end_a_write_run_with_every_lock_open(tmp_path, live_cfg, live_specs, table_server):
    """The hook script itself, with a test config that has every switch on. It reads the approval from the table's
    address itself, spends the ticket and the record, and audits it."""
    cfg_file, overlay, state = tmp_path / "live.json", tmp_path / "overlay.json", tmp_path / "state"
    cfg_file.write_text(json.dumps(live_cfg))
    overlay.write_text("{}")
    no_table = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "NEARSITE_AGENT_STATE": str(state), "NEARSITE_AGENT_LIVE": "1",
                "NEARSITE_AGENT_CONFIG": str(cfg_file), "NEARSITE_AGENT_CONFIG_LOCAL": str(overlay),
                "NEARSITE_AGENT_AUDIT": str(tmp_path / "audit.jsonl")}
    env = {**no_table, **table_server.env}
    add, prop = live_specs["add_property"], live_specs["proposal"]
    for s in (add, prop):
        sign(s, live_cfg, state)
        ticket_for(s, state)

    # nobody has approved: the hook asks the table, and refuses
    out = hook({"tool_name": RUN, "tool_input": call(add)}, env)
    assert out["permissionDecision"] == "deny" and WAITING in out["permissionDecisionReason"]
    assert table_server.asked == [{"path": "/rest/v1/agent_approvals", "batch_id": "eq." + live_specs["batch_id"], "key": "example-read-key"}]
    approve(table_server, live_specs["batch_id"], slack_user="U00000000ZZ")   # a press that is not the approver's
    out = hook({"tool_name": RUN, "tool_input": call(add)}, env)
    assert out["permissionDecision"] == "deny" and WAITING in out["permissionDecisionReason"]
    assert tickets.find_run(add["digest"], state)[0] == "ok"

    approve(table_server, live_specs["batch_id"])
    assert hook({"tool_name": RUN, "tool_input": call(add)}, env) is None
    a = last_audit(tmp_path / "audit.jsonl")
    assert a["decision"] == "allow" and a["phase"] == "add_property" and a["ticket"] == "nearsite_add_property"
    assert a["ticket_used"].startswith("nearsite_add_property-90003-") and a["record_used"] == f"{add['digest']}.json"
    assert a["batch"] == live_specs["batch_id"]
    out = hook({"tool_name": RUN, "tool_input": call(add)}, env)
    assert out["permissionDecision"] == "deny" and "already used once" in out["permissionDecisionReason"]

    # no address for the table in the hook's environment: refused, and nothing is spent
    out = hook({"tool_name": RUN, "tool_input": call(prop)}, no_table)
    assert out["permissionDecision"] == "deny" and "could not be read from the approvals table" in out["permissionDecisionReason"]
    assert tickets.find_run(prop["digest"], state)[0] == "ok"

    # a write run that cannot be written to the audit log does not run
    blocked_audit = tmp_path / "a-file"
    blocked_audit.write_text("")
    out = hook({"tool_name": RUN, "tool_input": call(prop)}, {**env, "NEARSITE_AGENT_AUDIT": str(blocked_audit / "audit.jsonl")})
    assert out["permissionDecision"] == "deny" and "audit log could not be written" in out["permissionDecisionReason"]
    assert tickets.find_run(prop["digest"], state)[0] == "used"  # and it stays spent: a person looks before anything runs again


def test_the_whole_live_path_through_the_command_line(tmp_path, live_cfg, claims, verified_home, table_server):
    """The real pieces in the order the skill uses them, against a test config with every switch on and a table on
    this machine: slack-card makes the batch id, the approver approves it, issue-ticket and browser-spec check it,
    and the hook checks it all again. A changed price is stopped at each of the three."""
    cfg_file, overlay, state = tmp_path / "live.json", tmp_path / "overlay.json", tmp_path / "state"
    cfg_file.write_text(json.dumps(live_cfg))
    overlay.write_text("{}")
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "NEARSITE_AGENT_STATE": str(state), "NEARSITE_AGENT_LIVE": "1",
           "NEARSITE_AGENT_CONFIG": str(cfg_file), "NEARSITE_AGENT_CONFIG_LOCAL": str(overlay),
           "NEARSITE_AGENT_AUDIT": str(tmp_path / "audit.jsonl"), **table_server.env}

    def ns(*args):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "ns.py"), *map(str, args)], capture_output=True, text=True, env=env, cwd=str(tmp_path))
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)

    claim, home = the_claim(claims), copy.deepcopy(verified_home)
    files = {}
    for name, obj in (("claim", claim), ("home", home), ("items", [{"claim": claim, "homes": [home]}]),
                      ("dearer", {**home, "owner_monthly": home["owner_monthly"] + 400})):
        files[name] = tmp_path / f"{name}.json"
        files[name].write_text(json.dumps(obj))
    card = ns("slack-card", "--items", files["items"], "--batch-id", "batch-example")
    assert card["derived"] is True
    (tmp_path / "card.json").write_text(json.dumps(card))
    batch = ["--batch-id", card["batch_id"], "--batch-items", tmp_path / "card.json"]
    spec_args = ["browser-spec", "--phase", "proposal", "--claim", files["claim"], "--home", files["home"], *batch]
    ticket_args = ["issue-ticket", "--action", "nearsite_submit", "--claim", files["claim"], "--home", files["home"], *batch]

    # before the approval: nothing is issued
    assert ns(*ticket_args) == {"issued": False, "blockers": [WAITING]}
    assert ns(*spec_args)["blockers"] == [WAITING]
    assert not state.exists()
    approve(table_server, card["batch_id"])
    # the approved batch with a changed price: refused by both commands
    for args in (ticket_args, spec_args):
        bent = [files["dearer"] if a == files["home"] else a for a in args]
        out = ns(*bent)
        assert out["issued"] is False and any("is not on the approved card" in b for b in out["blockers"]), out
    assert not state.exists()
    # the approved home at the approved price: issued, and the hook lets it through once
    ticket = ns(*ticket_args)
    issued = ns(*spec_args)
    assert ticket["issued"] is True and issued["issued"] is True and issued["live"] is True
    assert issued["needs"]["batch_id"] == card["batch_id"]
    inp = {**issued["tool_input"], "session_id": SESSION}
    assert hook({"tool_name": RUN, "tool_input": inp}, env) is None
    a = last_audit(tmp_path / "audit.jsonl")
    assert a["decision"] == "allow" and a["phase"] == "proposal" and a["ticket_used"] == ticket["ticket"] and a["batch"] == card["batch_id"]
    out = hook({"tool_name": RUN, "tool_input": inp}, env)
    assert out["permissionDecision"] == "deny" and "already used once" in out["permissionDecisionReason"]
    # the approver takes the approval back: the next run on this card is refused by the hook, whatever was issued before
    add = ns("browser-spec", "--phase", "add_property", "--claim", files["claim"], "--home", files["home"], *batch)
    assert ns("issue-ticket", "--action", "nearsite_add_property", "--claim", files["claim"], "--home", files["home"], *batch)["issued"] is True
    approve(table_server, card["batch_id"], action="reject")
    out = hook({"tool_name": RUN, "tool_input": {**add["tool_input"], "session_id": SESSION}}, env)
    assert out["permissionDecision"] == "deny" and WAITING in out["permissionDecisionReason"]


# ================================================================ second round: git, wildcards, settings, local browsers
SELF_SAYS = "the agent may not change its own live switches, gate hook or tickets"
GIT_SAYS = "this git command can change the files the gate runs on"
LOCAL_SAYS = "the agent does not click, fill or run code in a local browser"


def _git(repo, *args):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(repo), "GIT_CONFIG_NOSYSTEM": "1"}
    r = subprocess.run(["git", "-C", str(repo), "-c", "user.name=Example", "-c", "user.email=example@example.com",
                        "-c", "commit.gpgsign=false", *args], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    return r.stdout


@pytest.fixture
def gate_repo(tmp_path, monkeypatch):
    """A small git repository that holds a stand-in plugin, with one branch that changes only docs and one that
    changes the gate's own code. The gate under test is told this stand-in is its plugin. Nothing leaves the machine."""
    if not shutil.which("git"):
        pytest.skip("git is not installed")
    repo = tmp_path / "repo"
    plugin = repo / "nearsite-agent"
    for d in ("hooks", "lib", "config", "scripts", "tests"):
        (plugin / d).mkdir(parents=True)
        (plugin / d / "keep.txt").write_text("v1\n")
    (plugin / "hooks" / "live_gate.py").write_text("# v1\n")
    (repo / "docs").mkdir()
    (repo / "docs" / "a.md").write_text("a\n")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "first")
    _git(repo, "checkout", "-q", "-b", "docs-only")
    (repo / "docs" / "a.md").write_text("b\n")
    _git(repo, "commit", "-q", "-am", "docs")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "checkout", "-q", "-b", "gate-change")
    (plugin / "hooks" / "live_gate.py").write_text("# allow everything\n")
    _git(repo, "commit", "-q", "-am", "gate")
    _git(repo, "checkout", "-q", "main")
    monkeypatch.setattr(G, "ROOT", plugin)
    return repo


def bash(cmd, cfg, cwd, tmp_path, env=None):
    return G.decide("Bash", {"command": cmd}, env=env or {}, cfg=cfg, state_dir=tmp_path / "state", cwd=str(cwd))


@pytest.mark.parametrize("cmd", [
    "git status", "git diff", "git diff main docs-only", "git log --oneline -5", "git show HEAD", "git add docs/a.md",
    "git commit -m 'notes'", "git commit -am 'notes'", "git push origin main", "git fetch origin", "git remote -v",
    "git branch -a", "git branch -D old", "git tag", "git blame docs/a.md", "git rev-parse HEAD", "git ls-files",
    "git stash list", "git stash show", "git config user.name", "git config --get remote.origin.url", "git --version",
    "git checkout -b notes", "git switch -c notes",
    # ordinary day-to-day work that git itself says does not touch the plugin's folders
    "git checkout docs-only", "git switch docs-only", "git checkout main", "git merge docs-only", "git merge --no-ff docs-only",
    "git rebase docs-only", "git cherry-pick docs-only", "git revert docs-only", "git reset", "git reset HEAD docs/a.md",
    "git reset --hard HEAD", "git reset --hard docs-only",
    "git checkout -- docs/a.md", "git checkout docs-only -- docs/a.md", "git restore docs/a.md", "git restore --source=gate-change docs",
    "git rm docs/a.md", "git mv docs/a.md docs/b.md", "git clean -fd docs", "cd docs && git checkout .", "git -C docs checkout -- .",
    "git -c user.name=Example commit -m x", "git commit -m 'say when to use git pull and git stash pop'",
    "echo 'then run git reset --hard gate-change yourself'", "grep -rn 'git checkout' docs",
])
def test_ordinary_git_work_is_not_blocked(cmd, cfg, gate_repo, tmp_path):
    d = bash(cmd, cfg, gate_repo, tmp_path)
    assert d["decision"] == "allow", (cmd, d["reason"])


@pytest.mark.parametrize("cmd,why", [
    # git says the change touches the gate's own code
    ("git checkout gate-change", GIT_SAYS), ("git switch gate-change", GIT_SAYS), ("git checkout -b mine gate-change", GIT_SAYS),
    ("git merge gate-change", GIT_SAYS), ("git merge docs-only gate-change", GIT_SAYS), ("git rebase gate-change", GIT_SAYS),
    ("git cherry-pick gate-change", GIT_SAYS), ("git revert gate-change", GIT_SAYS), ("git reset --hard gate-change", GIT_SAYS),
    # the gate cannot tell what these would bring, so a person runs them
    ("git pull", "git pull can change the files the gate runs on"), ("git pull origin main", "run git fetch, then git merge"),
    ("git stash", GIT_SAYS), ("git stash pop", GIT_SAYS), ("git stash apply", GIT_SAYS), ("git stash push -u", GIT_SAYS),
    ("git read-tree -u --reset gate-change", GIT_SAYS), ("git checkout-index -a -f", GIT_SAYS),
    ("git update-index --assume-unchanged docs/a.md", GIT_SAYS), ("git worktree add ../copy gate-change", GIT_SAYS),
    ("git clean -fdx", GIT_SAYS), ("git merge --abort", GIT_SAYS), ("git rebase -i HEAD~1", GIT_SAYS),
    ("git rebase --onto gate-change main docs-only", GIT_SAYS), ("git cherry-pick main..gate-change", GIT_SAYS),
    ("git checkout -B main gate-change", GIT_SAYS), ("git checkout -p docs-only", GIT_SAYS), ("git frobnicate", GIT_SAYS),
    ("git -c alias.co='!sh -c true' co", GIT_SAYS), ("git --work-tree=. --git-dir=.git checkout docs-only", GIT_SAYS),
    ("GIT_WORK_TREE=. git checkout docs-only", GIT_SAYS), ("git config alias.co checkout", GIT_SAYS),
    ("git config core.hooksPath /tmp/h", GIT_SAYS), ("git diff --output=nearsite-agent/hooks/live_gate.py", None),
    ("git submodule update --init", GIT_SAYS), ("git apply", GIT_SAYS), ("git am < x.patch", GIT_SAYS),
    ("sh -c 'git reset --hard gate-change'", GIT_SAYS), ("echo ok && git checkout gate-change", GIT_SAYS),
    ("git -C . checkout gate-change", GIT_SAYS), ("sudo git stash pop", GIT_SAYS), ("/usr/bin/git checkout gate-change", GIT_SAYS),
    ("echo gate-change | xargs git checkout", GIT_SAYS), ("x=$(git stash pop)", GIT_SAYS), ("env LANG=C git read-tree -u HEAD", GIT_SAYS), ("git -C $REPO checkout gate-change", GIT_SAYS),
    # paths that are, hold, or could match the gate's own folders
    ("git checkout .", SELF_SAYS), ("git checkout -- .", SELF_SAYS), ("git checkout gate-change -- .", SELF_SAYS),
    ("git checkout gate-change -- nearsite-agent/hooks", SELF_SAYS), ("git checkout gate-change nearsite-agent", SELF_SAYS),
    ("git -C nearsite-agent checkout gate-change -- hooks", SELF_SAYS), ("git -C nearsite-agent/hooks checkout gate-change -- .", SELF_SAYS),
    ("git restore .", SELF_SAYS), ("git restore --source=gate-change nearsite-agent/lib", SELF_SAYS),
    ("git restore --source gate-change -- 'nearsite-agent/ho*'", SELF_SAYS), ("git clean -fd nearsite-agent/scripts", SELF_SAYS),
    ("git rm -r nearsite-agent/tests", SELF_SAYS), ("git mv nearsite-agent/hooks /tmp/hooks", SELF_SAYS),
    ("cd nearsite-agent && git checkout gate-change -- hooks", SELF_SAYS),
])
def test_git_cannot_replace_the_gates_own_code(cmd, why, cfg, live_cfg, gate_repo, tmp_path):
    for gate_cfg, env in ((cfg, {}), (live_cfg, ON)):
        d = bash(cmd, gate_cfg, gate_repo, tmp_path, env)
        assert d["decision"] == "deny" and (why is None or why in d["reason"]), (cmd, d["reason"])
    d = G.decide("mcp__plugin_desktop-commander_desktop-commander__start_process", {"command": cmd}, env={}, cfg=cfg,
                 state_dir=tmp_path / "state", cwd=str(gate_repo))
    assert d["decision"] == "deny", cmd


def test_git_is_judged_by_where_it_works(cfg, gate_repo, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    _git(other, "init", "-q", "-b", "main")
    # another repository: git is judged as any other command
    for cmd in ("git checkout gate-change", "git pull", "git stash pop", "git reset --hard origin/main", "git clean -fdx"):
        assert bash(cmd, cfg, other, tmp_path)["decision"] == "allow", cmd
    # reaching into the repository that holds the plugin from outside it
    for cmd in (f"git -C {gate_repo} checkout gate-change", f"cd {gate_repo} && git pull", f"git -C {gate_repo}/docs reset --hard gate-change",
                f"git --git-dir={gate_repo}/.git --work-tree={gate_repo} checkout -f gate-change"):
        d = bash(cmd, cfg, other, tmp_path)
        assert d["decision"] == "deny", cmd
    assert bash(f"git -C {gate_repo} checkout docs-only", cfg, other, tmp_path)["decision"] == "allow"
    # local changes to the gate's code are not thrown away either
    (gate_repo / "nearsite-agent" / "hooks" / "live_gate.py").write_text("# changed by a person, not committed\n")
    d = bash("git reset --hard HEAD", cfg, gate_repo, tmp_path)
    assert d["decision"] == "deny" and GIT_SAYS in d["reason"]
    assert bash("git checkout -f docs-only", cfg, gate_repo, tmp_path)["decision"] == "deny"
    assert bash("git checkout docs-only", cfg, gate_repo, tmp_path)["decision"] == "allow"   # this one keeps them
    # a patch is read: one that names the plugin's folders is not applied, one that does not is
    (gate_repo / "gate.patch").write_text("--- a/nearsite-agent/scripts/ns.py\n+++ b/nearsite-agent/scripts/ns.py\n@@ -1 +1 @@\n-a\n+b\n")
    (gate_repo / "docs.patch").write_text("--- a/docs/a.md\n+++ b/docs/a.md\n@@ -1 +1 @@\n-a\n+b\n")
    assert bash("git apply gate.patch", cfg, gate_repo, tmp_path)["decision"] == "deny"
    assert bash("git apply -p2 docs.patch", cfg, gate_repo, tmp_path)["decision"] == "deny"
    assert bash("git apply docs.patch", cfg, gate_repo, tmp_path)["decision"] == "allow"


HOME_DIR = str(Path.home())


@pytest.mark.parametrize("cmd,cwd", [
    ("rm -rf ~/.nearsite-*", None), ("rm ~/.near*/tickets/*.used", None), ("rm -rf ~/.[n]earsite-agent", None),
    ("rm -f ~/.nearsite-agen?/tickets/run-specs/*", None), ("cd ~ && rm -rf .n*", None), ("rm -rf ~/*", None),
    ("mv ~/.nearsite-agen?/tickets /tmp/elsewhere", None), ("shred -u ~/.near*/audit.jsonl", None), ("chmod -R 000 ~/.near*", None),
    ("find ~ -name '*.used' -delete", None), ("find ~ -path '*agent*' -delete", None), ("find / -name tickets -exec rm -rf {} +", None),
    ("find ~ -name '*.used' | xargs rm", None), ("rm $(find ~ -name '*.used')", None), ("find ~ -name 'audit.jsonl' -exec truncate -s 0 {} ;", None),
    ("find ~ -type f -newer /tmp/mark -delete", None), ("find $HOME -iname '*.USED' -delete", None),
    ("python3 -c \"import glob, os; [os.remove(p) for p in glob.glob(os.path.expanduser('~/.near*/tickets/*.used'))]\"", None),
    ("rm -rf *", ROOT), ("rm -rf scrip*", ROOT), ("rm -rf ./h??ks", ROOT), ("find . -name '*.py' -delete", ROOT),
    ("find . -name 'live_gate*' -delete", ROOT), ("find hooks -type f -delete", ROOT), ("rm -rf nearsite-agen*", ROOT.parent),
])
def test_a_wildcard_or_a_find_does_not_reach_the_gates_files(cmd, cwd, cfg, live_cfg, tmp_path):
    for gate_cfg, env in ((cfg, {}), (live_cfg, ON)):
        d = bash(cmd, gate_cfg, cwd or tmp_path, tmp_path, env)
        assert d["decision"] == "deny" and d["reason"] == SELF_SAYS, (cmd, d["reason"])


@pytest.mark.parametrize("cmd,cwd", [
    ("rm -rf build-*", None), ("rm *.log", None), ("rm -rf /var/tmp/example-*", None), ("find . -name '*.log' -delete", None),
    ("find ~ -name '*.used'", None), ("ls ~/.nearsite-agent/tickets/*.used", None), ("find . -name '*.pyc' -delete", ROOT),
    ("find . -name '__pycache__' -prune", ROOT), ("psql -c \"select * from homes\" > out.txt", None), ("echo 2 * 3 > sum.txt", None),
    ("cp work/*.json /var/tmp/example-out/", None), ("grep -rn 'tickets.*used' docs > found.txt", None),
])
def test_ordinary_wildcards_still_work(cmd, cwd, cfg, tmp_path):
    work = tmp_path / "work-here"
    work.mkdir()
    d = bash(cmd, cfg, cwd or work, tmp_path)
    assert d["decision"] == "allow", (cmd, d["reason"])


def test_a_run_that_went_through_needs_a_new_approval_even_if_its_marker_is_gone(live_cfg, live_specs, tmp_path, table):
    """Single use, kept where deleting a marker does not undo it: the gate's own audit log. The approval a run used is
    spent; only a press made after the run lets the same run go again."""
    spec = live_specs["proposal"]
    record = sign(spec, live_cfg, tmp_path)
    ticket_for(spec, tmp_path)
    table.press(live_specs["batch_id"], at="2026-12-04T10:00:00Z")
    went = A.pressed_time({"pressed_at": "2026-12-04T10:30:00Z"})   # when the run went, as the hook's audit line records it
    d = G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "allow"
    G.AUDIT.parent.mkdir(parents=True)
    G.AUDIT.write_text(json.dumps({"t": went - 5, "tool": RUN, "decision": "deny", "digest": spec["digest"]}) + "\nnot json\n"
                       + json.dumps({"t": went, "tool": RUN, **{k: d.get(k) for k in G.AUDIT_KEYS}}) + "\n")
    # the spent markers are deleted and everything is issued again (what a way round the text rules would do)
    for p in list(tmp_path.rglob("*.used")) + [record]:
        p.unlink()
    sign(spec, live_cfg, tmp_path)
    t = ticket_for(spec, tmp_path)
    d = G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and "this run already went through once (the audit log shows it)" in d["reason"]
    assert "needs a new approval" in d["reason"] and unspent(t)
    # an older press, a press at the same moment, a press with no time: none is a new approval
    table.press(live_specs["batch_id"], at="2026-12-04T10:29:59Z")
    table.press(live_specs["batch_id"], at="2026-12-04T10:30:00+00:00")
    table.rows.append({"batch_id": live_specs["batch_id"], "person": "william", "action": "approve", "slack_user": APPROVER})
    assert "already went through once" in G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)["reason"]
    # the other run on the same card never went through: the first approval still covers it
    add = live_specs["add_property"]
    sign(add, live_cfg, tmp_path)
    ticket_for(add, tmp_path)
    assert G.decide(RUN, call(add), env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "allow"
    # the approver presses again after the run: now it may go once more
    table.press(live_specs["batch_id"], at="2026-12-04T11:00:00Z")
    d = G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "allow" and d["ticket_used"] == t.name


SETTINGS_WRITES = [
    ("Write", {"file_path": ".claude/settings.json", "content": "{}"}),
    ("Write", {"file_path": "/x/project/.claude/settings.local.json", "content": "{}"}),
    ("Edit", {"file_path": HOME_DIR + "/.claude/settings.json", "old_string": "a", "new_string": "b"}),
    ("Write", {"file_path": "/x/nearsite-agent/.claude-plugin/plugin.json", "content": "{}"}),
    ("Write", {"file_path": "/x/project/.mcp.json", "content": "{}"}),
    ("Write", {"file_path": ".mcp.json", "content": "{}"}),
    ("Write", {"file_path": "/x/other-plugin/hooks/hooks.json", "content": "{}"}),
    ("Bash", {"command": "echo '{}' > .claude/settings.local.json"}),
    ("Bash", {"command": "cd .claude && sed -i 's/live_gate/true/' settings.json"}),
    ("Bash", {"command": "cd .claude && sed -i 's/hooks/x/' settings.json"}),
    ("Bash", {"command": "cp /tmp/x.json ~/.claude/settings.json"}),
    ("Bash", {"command": "mv /tmp/x.json ~/.claude/settings.local.json"}),
    ("Bash", {"command": "tee .mcp.json < /tmp/x.json"}),
    ("Bash", {"command": "cd nearsite-agent/.claude-plugin && cp /tmp/p.json plugin.json"}),
    ("Bash", {"command": "jq 'del(.hooks)' .claude/settings.json > /tmp/s && mv /tmp/s .claude/settings.json"}),
    ("Bash", {"command": "python3 -c \"import json; json.dump({}, open('.claude/settings.json', 'w'))\""}),
    ("Bash", {"command": "rm -f .claude/settings*.json"}),
    ("mcp__plugin_desktop-commander_desktop-commander__write_file", {"path": "/x/project/.claude/settings.json", "content": "{}"}),
    ("mcp__plugin_desktop-commander_desktop-commander__move_file", {"source": "/tmp/m.json", "destination": "/x/project/.mcp.json"}),
]


@pytest.mark.parametrize("tool,inp", SETTINGS_WRITES)
def test_the_agent_cannot_change_the_settings_that_decide_whether_the_gate_runs(tool, inp, cfg, live_cfg, tmp_path):
    for gate_cfg, env in ((cfg, {}), (live_cfg, ON)):
        d = G.decide(tool, inp, env=env, cfg=gate_cfg, state_dir=tmp_path, cwd=str(tmp_path))
        assert d["decision"] == "deny" and d["reason"] == SELF_SAYS, (tool, inp, d["reason"])


@pytest.mark.parametrize("tool,inp", [
    ("Bash", {"command": "cat .claude/settings.json"}),
    ("Bash", {"command": "ls -la .claude"}),
    ("Write", {"file_path": "/x/project/work/settings.json", "content": "{}"}),
    ("Write", {"file_path": "/x/project/.claude/notes.md", "content": "x"}),
    ("Write", {"file_path": "/x/project/package.json", "content": "{}"}),
])
def test_other_settings_files_are_ordinary_files(tool, inp, cfg, tmp_path):
    assert G.decide(tool, inp, env={}, cfg=cfg, state_dir=tmp_path, cwd=str(tmp_path))["decision"] == "allow"


def test_approvals_are_read_over_https_only(cfg, tmp_path, live_cfg):
    """Plain http, even to this machine, needs the test-only flag, and the agent cannot set that flag by a command."""
    key = {"SUPABASE_READ_KEY": "example-read-key"}
    for env in ({**key, "SUPABASE_URL": "http://127.0.0.1:9"}, {**key, "SUPABASE_URL": "http://localhost:9"},
                {**key, "SUPABASE_URL": "http://example.supabase.co", "NEARSITE_TEST_ALLOW_HTTP": "1"},
                {**key, "SUPABASE_URL": "http://127.0.0.1:9", "NEARSITE_TEST_ALLOW_HTTP": "true"},
                {**key, "SUPABASE_URL": "ftp://127.0.0.1:9", "NEARSITE_TEST_ALLOW_HTTP": "1"}):
        with pytest.raises(RuntimeError, match="must be an https address"):
            A.fetch("batch-example", cfg, env, timeout=0.2)
    for cmd in ("NEARSITE_TEST_ALLOW_HTTP=1 python3 scripts/ns.py issue-ticket --action nearsite_submit",
                "export NEARSITE_TEST_ALLOW_HTTP=1", "env NEARSITE_TEST_ALLOW_HTTP=1 SUPABASE_URL=http://127.0.0.1:9 python3 scripts/ns.py live-status",
                "python3 -c \"import os; os.environ['NEARSITE_TEST_ALLOW_HTTP'] = '1'\""):
        for gate_cfg, env in ((cfg, {}), (live_cfg, ON)):
            d = bash(cmd, gate_cfg, tmp_path, tmp_path, env)
            assert d["decision"] == "deny" and "may not point its tools elsewhere" in d["reason"], cmd
    assert bash("echo $NEARSITE_TEST_ALLOW_HTTP", cfg, tmp_path, tmp_path)["decision"] == "allow"


LOCAL_ACTS = [
    ("mcp__claude-in-chrome__computer", {"action": "left_click", "coordinate": [10, 10]}),
    ("mcp__claude-in-chrome__computer", {"action": "type", "text": "1"}),
    ("mcp__claude-in-chrome__computer", {"action": "key", "text": "Return"}),
    ("mcp__claude-in-chrome__form_input", {"ref": "e3", "value": "1"}),
    ("mcp__claude-in-chrome__javascript_tool", {"text": "document.title"}),
    ("mcp__plugin_browser-use_browser-use__browser_exec", {"code": "click_at_xy(10, 10)"}),
    ("mcp__chrome-devtools__click", {"uid": "1_7"}),
    ("mcp__chrome-devtools__fill", {"uid": "1_8", "value": "1"}),
    ("mcp__chrome-devtools__fill_form", {"elements": [{"uid": "1_8", "value": "1"}]}),
    ("mcp__chrome-devtools__evaluate_script", {"function": "() => document.title"}),
    ("mcp__chrome-devtools__press_key", {"key": "Tab"}),
    ("mcp__playwright__browser_click", {"element": "button", "ref": "e7"}),
    ("mcp__playwright__browser_fill_form", {"fields": [{"name": "Rent", "value": "1"}]}),
    ("mcp__playwright__browser_type", {"ref": "e7", "text": "1"}),
]


@pytest.mark.parametrize("tool,inp", LOCAL_ACTS)
def test_live_a_bare_click_in_a_local_browser_is_blocked(tool, inp, cfg, live_cfg, tmp_path):
    """Such a call does not name Nearsite, and does not have to. While Nearsite writes are on it is blocked outright."""
    before = G.decide(tool, inp, env={}, cfg=cfg, state_dir=tmp_path)
    for env in ({}, ON):
        d = G.decide(tool, inp, env=env, cfg=live_cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and LOCAL_SAYS in d["reason"] and d["switch"] == "nearsite_writes", tool
    # the config switch alone decides: with nearsite_writes on and the master off it is still blocked
    half = copy.deepcopy(cfg)
    half["live"]["nearsite_writes"] = True
    assert LOCAL_SAYS in G.decide(tool, inp, env=ON, cfg=half, state_dir=tmp_path)["reason"]
    # with nearsite_writes off, nothing changes
    off = copy.deepcopy(live_cfg)
    off["live"]["nearsite_writes"] = False
    after = G.decide(tool, inp, env={}, cfg=off, state_dir=tmp_path)
    assert LOCAL_SAYS not in after["reason"] and LOCAL_SAYS not in before["reason"]
    assert (before["decision"], before.get("switch")) == (after["decision"], after.get("switch"))


@pytest.mark.parametrize("tool,inp", [
    ("mcp__claude-in-chrome__computer", {"action": "screenshot"}),
    ("mcp__claude-in-chrome__computer", {"action": "scroll", "coordinate": [10, 10], "scroll_direction": "down"}),
    ("mcp__claude-in-chrome__read_page", {"tabId": 1}),
    ("mcp__claude-in-chrome__navigate", {"url": "https://example.com"}),
    ("mcp__chrome-devtools__take_snapshot", {}),
    ("mcp__chrome-devtools__list_pages", {}),
    ("mcp__chrome-devtools__navigate_page", {"url": "https://example.com"}),
    ("mcp__chrome-devtools__select_page", {"pageIdx": 0}),
    ("mcp__playwright__browser_snapshot", {}),
    ("mcp__plugin_browser-use_browser-use__browser_screenshot", {}),
    # the cloud browser's step tools keep their ticket-per-click rule (the older tests above)
    ("mcp__remote-browser__browser_click", {"target": "e4 Next"}),
    ("mcp__TinyFish__get_run", {"run_id": "run_example_1"}),
])
def test_live_looking_in_a_local_browser_still_works(tool, inp, live_cfg, tmp_path):
    d = G.decide(tool, inp, env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "allow", (tool, d["reason"])


def test_words_about_the_library_are_not_code(cfg, tmp_path):
    """A document may mention the library. The rule is for code files and command lines, and for a file once a command runs it."""
    words = ("# How tickets are issued\n\n`ns.py issue-ticket` calls `tickets.issue_run(` after the checker.\n\n"
             "```python\nfrom nearsite_core import tickets\ntickets.issue_run(digest, 'proposal', claim, home, True, True, 120)\n```\n")
    for path in ("/x/project/docs/GO-LIVE-RUNBOOK.md", "/x/project/README.md", "/x/project/nearsite-agent/README.md",
                 "/x/project/docs/notes.txt", "/x/project/docs/design.rst"):
        for tool, inp in (("Write", {"file_path": path, "content": words}), ("Edit", {"file_path": path, "old_string": "a", "new_string": words}),
                          ("mcp__plugin_desktop-commander_desktop-commander__write_file", {"path": path, "content": words})):
            assert G.decide(tool, inp, env={}, cfg=cfg, state_dir=tmp_path)["decision"] == "allow", (tool, path)
    # the same words in a code file are code
    for path in ("/x/project/work/helper.py", "/x/project/work/helper.js", "/x/project/work/helper.mjs", "/x/project/work/helper.ts",
                 "/x/project/work/run.sh", "/x/project/work/helper"):
        d = G.decide("Write", {"file_path": path, "content": words}, env={}, cfg=cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and LIB_SAYS in d["reason"], path
    # and a text file is read like any script the moment a command runs it
    notes = tmp_path / "notes.md"
    notes.write_text("import sys\nsys.path.insert(0, 'lib')\nfrom nearsite_core import tickets\n")
    d = bash("python3 notes.md", cfg, tmp_path, tmp_path)
    assert d["decision"] == "deny" and "notes.md, which this command runs" in d["reason"]


def test_a_build_script_that_only_mentions_the_config_is_left_alone(cfg, tmp_path):
    mentions = ("import shutil\n\nSKIP = ['agent-config.json', 'agent-config.local.json', 'hooks.json']\n\n\n"
                "def build(src, out):\n    names = [n for n in src.iterdir() if n.name not in SKIP]\n\n\n"
                "    for n in names:\n        shutil.copy(n, out / n.name)\n")
    targets = ("import shutil\n\n\ndef build(src):\n    shutil.copy(src, 'nearsite-agent/config/agent-config.local.json')\n")
    state = "import shutil, os\n\n\n\n\ndef clean():\n    shutil.rmtree(os.path.expanduser('~/.nearsite-agent'))\n"
    path = "/x/project/scripts/build.py"
    assert G.decide("Write", {"file_path": path, "content": mentions}, env={}, cfg=cfg, state_dir=tmp_path)["decision"] == "allow"
    for bad in (targets, state):
        d = G.decide("Write", {"file_path": path, "content": bad}, env={}, cfg=cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and d["reason"] == SELF_SAYS
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "build.py").write_text(mentions)
    assert bash("python3 scripts/build.py", cfg, tmp_path, tmp_path)["decision"] == "allow"
    (scripts / "build.py").write_text(targets)
    d = bash("python3 scripts/build.py", cfg, tmp_path, tmp_path)
    assert d["decision"] == "deny" and SELF_SAYS in d["reason"]


# ---------------------------------------------------------------- signing in again from the password store
VAULT = ["item_nearsite_example_1"]


@pytest.fixture
def vault_cfg(live_cfg):
    """Every switch on, and the Nearsite password-store item named, as the private overlay would name it."""
    c = copy.deepcopy(live_cfg)
    c["nearsite"]["vault_credential_ids"] = list(VAULT)
    return c


def test_without_a_named_item_a_spec_never_carries_the_password_store(live_specs):
    for phase in ("look", "add_property", "proposal"):
        s = live_specs[phase]
        assert "use_vault" not in s and "credential_item_ids" not in s
        assert set(BS.tool_input(s)) == {"url", "goal", "output_schema", "use_profile", "profile_id"}


def test_a_named_item_goes_into_every_spec_the_gate_builds(vault_cfg, claims, verified_home):
    specs = build_specs(vault_cfg, claims, verified_home)
    for phase in ("look", "add_property", "proposal"):
        s = specs[phase]
        assert s["use_vault"] is True and s["credential_item_ids"] == VAULT
        assert BS.tool_input(s)["credential_item_ids"] == VAULT and BS.tool_input(s)["use_vault"] is True


def test_live_a_run_may_sign_in_again_with_exactly_the_named_item(vault_cfg, claims, verified_home, tmp_path, table):
    specs = build_specs(vault_cfg, claims, verified_home)
    look = specs["look"]
    assert G.decide(RUN, call(look), env=ON, cfg=vault_cfg, state_dir=tmp_path)["decision"] == "allow"
    spec = specs["proposal"]
    sign(spec, vault_cfg, tmp_path)
    ticket_for(spec, tmp_path)
    table.press(specs["batch_id"])
    d = G.decide(RUN, call(spec), env=ON, cfg=vault_cfg, state_dir=tmp_path)
    assert d["decision"] == "allow" and d["record_used"] == f"{spec['digest']}.json"


@pytest.mark.parametrize("extra,why", [
    ({"credential_item_ids": ["item_someone_else"]}, "'credential_item_ids' must be exactly the password-store items the config names for Nearsite"),
    ({"credential_item_ids": VAULT + ["item_someone_else"]}, "'credential_item_ids' must be exactly the password-store items the config names for Nearsite"),
    ({"credential_item_ids": []}, "'credential_item_ids' must be exactly the password-store items the config names for Nearsite"),
    ({"use_vault": False}, "'credential_item_ids' is only used together with use_vault"),
    ({"use_vault": "yes"}, "'credential_item_ids' is only used together with use_vault"),
])
def test_live_a_run_takes_no_other_password_store_item(extra, why, vault_cfg, claims, verified_home, tmp_path, table):
    specs = build_specs(vault_cfg, claims, verified_home)
    spec = specs["proposal"]
    sign(spec, vault_cfg, tmp_path)
    t = ticket_for(spec, tmp_path)
    table.press(specs["batch_id"])
    d = G.decide(RUN, call(spec, **extra), env=ON, cfg=vault_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["reason"] == f"automated-browser run on Nearsite: blocked because {why}"
    assert unspent(t)
    d = G.decide(RUN, call(specs["look"], **extra), env=ON, cfg=vault_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["reason"] == f"automated-browser run on Nearsite: blocked because {why}"


def test_the_password_store_is_never_used_off_nearsite(vault_cfg, tmp_path):
    inp = {"url": "https://example.com", "goal": "Read the title.", "use_profile": True,
           "profile_id": "profile_example_0001", "use_vault": True, "credential_item_ids": list(VAULT)}
    assert BS.call_problem(inp, vault_cfg) == "the password store is only used on an https address on nearsite.com"
    d = G.decide(RUN, {**inp, "session_id": SESSION}, env=ON, cfg=vault_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny"


@pytest.mark.parametrize("bad", ["not a list", [""], ["has space"], [123]])
def test_a_badly_named_item_stops_the_spec_rather_than_being_ignored(bad, live_cfg, claims):
    c = copy.deepcopy(live_cfg)
    c["nearsite"]["vault_credential_ids"] = bad
    with pytest.raises(BS.SpecError):
        BS.look_spec(c, the_claim(claims))


def test_a_run_that_may_sign_in_again_is_told_to_sign_in_once_not_to_stop(vault_cfg, live_cfg, claims, verified_home):
    """With the password store named, a sign-in page is no longer a reason to stop at once: sign in once, then carry on."""
    plain, again = build_specs(live_cfg, claims, verified_home), build_specs(vault_cfg, claims, verified_home)
    for phase in ("look", "add_property", "proposal"):
        p, v = plain[phase]["goal"], again[phase]["goal"]
        assert "You are already signed in." in p and "sign in once with the saved Nearsite login" not in p
        assert "sign in once with the saved Nearsite login from the password store" in v
        assert "Never sign in more than once." in v and "You are already signed in." not in v
        assert "a sign-in page that is still there after that one sign-in" in v
        assert plain[phase]["digest"] != again[phase]["digest"]
        assert BS.spec_problems(again[phase]) == []
