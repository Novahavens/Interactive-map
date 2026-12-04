import copy
import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest

import live_gate as G
from nearsite_core import browser_submit as BS
from nearsite_core import config as CFG
from nearsite_core import pricing, tickets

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
# Nothing here opens a browser: a call is a dictionary handed to the gate.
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


def build_specs(cfg, claims, home):
    claim = {k: v for k, v in claims["90003"].items() if k not in ("internal_homes", "external_homes")}
    home = copy.deepcopy(home)
    quote = pricing.quote(claim, home, cfg).to_dict()
    return {"look": BS.look_spec(cfg, claim), "add_property": BS.add_property_spec(home, cfg, claim),
            "proposal": BS.proposal_spec(claim, home, quote, cfg)}


@pytest.fixture
def off_specs(cfg, claims, verified_home):
    """Run specs built from the committed config: every switch off."""
    return build_specs(cfg, claims, verified_home)


@pytest.fixture
def live_specs(live_cfg, claims, verified_home):
    """Run specs built from a test config with every switch on."""
    return build_specs(live_cfg, claims, verified_home)


def call(spec, **extra):
    """The tool input an agent sends for a spec: the five spec fields and a fresh session id."""
    return {**BS.tool_input(spec), "session_id": SESSION, **extra}


def sign(spec, cfg, state, live=True, checker=True, ttl=120):
    """What `ns.py browser-spec` does after its checks: write the signed record."""
    return BS.issue(spec, checker, live, ttl, state, cfg=cfg)


def ticket_for(spec, state, **over):
    """What `ns.py issue-ticket` does after its checks: write the one-time ticket for this claim and home."""
    return tickets.issue(over.get("action", spec["ticket_action"]), over.get("claim_id", spec["claim_id"]),
                         [over.get("home_id", spec["home_id"])], True, {"william": "approved"}, 120, state)


def unspent(p):
    return json.loads(p.read_text())["used"] is False and not Path(str(p) + ".used").exists()


# ---------------------------------------------------------------- AC-B3: every switch off
@pytest.mark.parametrize("tool", RUN_TOOLS)
def test_off_a_signed_look_passes_like_a_read(tool, cfg, off_specs, tmp_path):
    look = off_specs["look"]
    sign(look, cfg, tmp_path, live=False, checker=False)
    for env in ({}, ON):
        d = G.decide(tool, call(look), env=env, cfg=cfg, state_dir=tmp_path)
        assert d["decision"] == "allow" and d["phase"] == "look" and d["switch"] is None
        assert d["digest"] == look["digest"] and d["reason"] == "signed look run on Nearsite: reads only"
        assert "ticket_used" not in d and "record_used" not in d
    assert tickets.find_run(look["digest"], tmp_path)[0] == "ok"  # a look is not spent: it may run again


@pytest.mark.parametrize("tool", RUN_TOOLS)
@pytest.mark.parametrize("phase", WRITE_PHASES)
def test_off_signed_write_specs_are_blocked(tool, phase, cfg, off_specs, tmp_path):
    spec = off_specs[phase]
    sign(spec, cfg, tmp_path, live=True)  # even a record that claims it was issued live
    t = ticket_for(spec, tmp_path)        # and even with a ticket waiting
    d = G.decide(tool, call(spec), env=ON, cfg=cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["switch"] == "nearsite_writes" and d["phase"] == phase
    assert d["reason"] == "automated-browser run on Nearsite: blocked because live.master is off, live.nearsite_writes is off"
    d = G.decide(tool, call(spec), env={}, cfg=cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["reason"].endswith("live.master is off, live.nearsite_writes is off, NEARSITE_AGENT_LIVE is not 1")
    # nothing was spent by the refusals
    assert unspent(t) and tickets.find_run(spec["digest"], tmp_path)[0] == "ok"
    assert tickets.find_valid(spec["ticket_action"], tmp_path, claim_id=spec["claim_id"], home_id=spec["home_id"]) == t


@pytest.mark.parametrize("phase", ["look"] + WRITE_PHASES)
def test_off_an_unsigned_goal_is_blocked(phase, cfg, off_specs, tmp_path):
    spec = off_specs[phase]
    d = G.decide(RUN, call(spec), env={}, cfg=cfg, state_dir=tmp_path)  # built by our code, but never issued
    assert d["decision"] == "deny" and "this instruction has no signed record" in d["reason"]
    assert "phase" not in d  # no record, so the gate knows nothing about it
    # a goal the agent wrote itself
    own = {"url": "https://www.nearsite.com/v2/provider", "goal": "Open Properties and press Save on the first one.", "session_id": SESSION}
    for tool in RUN_TOOLS:
        d = G.decide(tool, own, env=ON, cfg=cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and "this instruction has no signed record" in d["reason"]


def test_off_a_signed_look_opens_nothing_but_itself(cfg, off_specs, tmp_path):
    """The record is for one exact call. Change any part that reaches the remote browser and it is unsigned again."""
    look = off_specs["look"]
    sign(look, cfg, tmp_path, live=False, checker=False)
    assert G.decide(RUN, call(look), env={}, cfg=cfg, state_dir=tmp_path)["decision"] == "allow"
    changed = [
        call(look, goal=look["goal"] + "\nThen press Save."),
        call(look, goal=look["goal"].replace("Type nothing.", "Type anything.")),
        call(look, goal=look["goal"].replace("Press no button", "Press any button")),
        call(look, url=look["url"] + "/properties/1/delete"),
        call(look, url="https://example.com/"),
        call(look, output_schema={**look["output_schema"], "description": "Also press Save before you report."}),
        call(look, profile_id="another_profile"),
        call(look, use_profile=False),
        call(off_specs["add_property"]),  # another spec, not issued
    ]
    for inp in changed:
        d = G.decide(RUN, inp, env={}, cfg=cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and "this instruction has no signed record" in d["reason"], inp
    # white space alone is not a change (a tool call may re-wrap the text), so the same look still passes
    assert G.decide(RUN, call(look, goal=look["goal"].replace("\n", "\r\n")), env={}, cfg=cfg, state_dir=tmp_path)["decision"] == "allow"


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
def test_a_raw_session_to_nearsite_is_always_blocked(tool, inp, cfg, live_cfg, live_specs, tmp_path):
    d = G.decide(tool, inp, env={}, cfg=cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and RAW_SAYS in d["reason"]
    # and with every lock open, a signed record and a ticket lying ready: still blocked, and nothing is spent
    spec = live_specs["proposal"]
    sign(spec, live_cfg, tmp_path)
    t = ticket_for(spec, tmp_path)
    d = G.decide(tool, inp, env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and RAW_SAYS in d["reason"] and "ticket_used" not in d
    assert unspent(t) and tickets.find_run(spec["digest"], tmp_path)[0] == "ok"


def test_a_raw_session_cannot_carry_a_spec_or_a_saved_sign_in(live_cfg, live_specs, tmp_path):
    """The signed fields of a real spec do not turn a raw session into a run."""
    spec = live_specs["add_property"]
    sign(spec, live_cfg, tmp_path)
    ticket_for(spec, tmp_path)
    for tool in ("mcp__TinyFish__create_browser_session", "mcp__plugin_browser-use_browser-use__browser_exec"):
        d = G.decide(tool, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and RAW_SAYS in d["reason"]
    # no target named, but a saved sign-in asked for
    for inp in ({"profile_id": "profile_example_0001"}, {"use_profile": True}, {"options": {"storageState": "state.json"}}):
        d = G.decide("mcp__TinyFish__create_browser_session", inp, env=ON, cfg=live_cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and "never opens a browser session with a saved sign-in" in d["reason"]
    assert tickets.find_run(spec["digest"], tmp_path)[0] == "ok"


EDITS = {
    "more time": lambda d: d.update(expires_at=d["expires_at"] + 9e6),
    "another phase": lambda d: d.update(phase="look", action=None) if d["phase"] != "look" else d.update(phase="proposal", action="nearsite_submit"),
    "marked live": lambda d: d.update(live=True),
    "another config": lambda d: d.update(config="0" * 16),
    "no signature": lambda d: d.pop("sig"),
    "not a record": lambda d: d.clear(),
}


@pytest.mark.parametrize("edit", sorted(EDITS))
@pytest.mark.parametrize("phase", ["look"] + WRITE_PHASES)
def test_a_hand_edited_record_is_blocked(edit, phase, cfg, off_specs, tmp_path):
    spec = off_specs[phase]
    p = sign(spec, cfg, tmp_path, live=False)
    d = json.loads(p.read_text())
    EDITS[edit](d)
    p.write_text(json.dumps(d, indent=1))
    out = G.decide(RUN, call(spec), env=ON, cfg=cfg, state_dir=tmp_path)
    assert out["decision"] == "deny"
    assert out["reason"] == "automated-browser run on Nearsite: blocked because the record for this instruction was changed by hand or is damaged"


def test_a_record_made_by_hand_is_blocked(cfg, off_specs, tmp_path):
    """Copying a good record onto another digest, or writing one from nothing, opens nothing."""
    look, add = off_specs["look"], off_specs["add_property"]
    good = sign(look, cfg, tmp_path, live=False, checker=False)
    forged = tickets.run_path(add["digest"], tmp_path)
    forged.write_text(good.read_text())  # a real signature, on the wrong instruction
    d = G.decide(RUN, call(add), env=ON, cfg=cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and "changed by hand or is damaged" in d["reason"]
    forged.write_text("{}")
    assert "changed by hand or is damaged" in G.decide(RUN, call(add), env=ON, cfg=cfg, state_dir=tmp_path)["reason"]
    forged.write_text("not json")
    assert "changed by hand or is damaged" in G.decide(RUN, call(add), env=ON, cfg=cfg, state_dir=tmp_path)["reason"]


def test_a_record_from_another_config_is_blocked(cfg, live_cfg, off_specs, tmp_path):
    """A record carries the mark of the config it was issued under. The gate opens only for its own config."""
    look = off_specs["look"]
    sign(look, cfg, tmp_path, live=False, checker=False)
    other = copy.deepcopy(cfg)
    other["approvals"]["nearsite_required"] = []
    for gate_cfg in (other, live_cfg):
        d = G.decide(RUN, call(look), env=ON, cfg=gate_cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and "issued under a different config than the one in force" in d["reason"]
    assert G.decide(RUN, call(look), env=ON, cfg=cfg, state_dir=tmp_path)["decision"] == "allow"
    # a record written without any config mark opens nothing either
    BS.issue(look, False, False, 120, tmp_path)
    d = G.decide(RUN, call(look), env=ON, cfg=cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and "issued under a different config" in d["reason"]


def test_an_expired_record_is_blocked(cfg, off_specs, tmp_path):
    look = off_specs["look"]
    sign(look, cfg, tmp_path, live=False, checker=False, ttl=-1)
    d = G.decide(RUN, call(look), env={}, cfg=cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and "has expired; issue the spec again" in d["reason"]


# ---------------------------------------------------------------- AC-B4: the three locks open
@pytest.mark.parametrize("tool", RUN_TOOLS)
@pytest.mark.parametrize("phase", WRITE_PHASES)
def test_live_a_write_spec_passes_once_with_a_ticket(tool, phase, live_cfg, live_specs, tmp_path):
    spec = live_specs[phase]
    record = sign(spec, live_cfg, tmp_path)

    def go():
        return G.decide(tool, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)

    # 1. no ticket: blocked, and the record is still good
    d = go()
    assert d["decision"] == "deny" and d["ticket"] == spec["ticket_action"]
    assert d["reason"] == (f"automated-browser run on Nearsite: blocked because there is no valid gate ticket for "
                           f"{spec['ticket_action']} on this claim and home (checker pass + approvals)")
    assert tickets.find_run(spec["digest"], tmp_path)[0] == "ok" and unspent(record)

    # 2. with a ticket: passes, and the ticket and the record are both spent
    t = ticket_for(spec, tmp_path)
    d = go()
    assert d["decision"] == "allow" and d["phase"] == phase and d["switch"] == "nearsite_writes"
    assert d["ticket_used"] == t.name and d["record_used"] == record.name == f"{spec['digest']}.json"
    assert d["reason"] == f"signed {phase} run on Nearsite: locks open, ticket and record spent"
    spent = json.loads(t.read_text())
    assert spent["used"] is True and spent["used_at"] > 0 and Path(str(t) + ".used").exists()
    assert tickets.find_valid(spec["ticket_action"], tmp_path) is None
    assert json.loads(record.read_text())["used"] is True and tickets.find_run(spec["digest"], tmp_path)[0] == "used"

    # 3. the same call again: blocked, even with a fresh ticket, which stays unspent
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


def test_live_a_ticket_opens_only_its_own_action_claim_and_home(live_cfg, live_specs, tmp_path):
    spec = live_specs["proposal"]
    sign(spec, live_cfg, tmp_path)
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


def test_live_a_ticket_issued_with_the_switches_off_or_under_another_config_opens_nothing(live_cfg, live_specs, tmp_path):
    """`ns.py issue-ticket` marks each ticket: were approvals read from the table, and under which config.
    A ticket made from an approvals file, or under a config of the agent's own making, stays shut for good."""
    mark = CFG.fingerprint(live_cfg)
    spec = live_specs["proposal"]
    sign(spec, live_cfg, tmp_path)
    args = ("nearsite_submit", spec["claim_id"], [spec["home_id"]], True, {"william": "approved"}, 120, tmp_path)
    from_a_file = tickets.issue(*args, live=False, config_mark=mark)
    other_config = tickets.issue(*args, live=True, config_mark="0" * 16)
    click = ("mcp__remote-browser__browser_click", {"target": "e88 Submit proposal"})
    # neither the signed run nor the old click-by-click submit takes them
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


def test_live_one_ticket_does_not_pay_for_two_runs(live_cfg, live_specs, tmp_path):
    add, prop = live_specs["add_property"], live_specs["proposal"]
    sign(add, live_cfg, tmp_path)
    sign(prop, live_cfg, tmp_path)
    ticket_for(add, tmp_path)
    assert G.decide(RUN, call(add), env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "allow"
    d = G.decide(RUN, call(prop), env=ON, cfg=live_cfg, state_dir=tmp_path)  # the proposal needs its own ticket
    assert d["decision"] == "deny" and "no valid gate ticket for nearsite_submit" in d["reason"]
    assert tickets.find_run(prop["digest"], tmp_path)[0] == "ok"


@pytest.mark.parametrize("phase", WRITE_PHASES)
def test_live_needs_all_three_locks_and_a_record_issued_live(phase, live_cfg, live_specs, tmp_path):
    spec = live_specs[phase]
    t = ticket_for(spec, tmp_path)
    # issued while the switches were off (approvals read from a file): opens nothing once they are on
    sign(spec, live_cfg, tmp_path, live=False)
    d = G.decide(RUN, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["reason"].endswith("this run spec was issued while the switches were off; issue it again")
    sign(spec, live_cfg, tmp_path, live=True)
    # the environment lock
    d = G.decide(RUN, call(spec), env={}, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["reason"].endswith("blocked because NEARSITE_AGENT_LIVE is not 1")
    assert G.decide(RUN, call(spec), env={"NEARSITE_AGENT_LIVE": "true"}, cfg=live_cfg, state_dir=tmp_path)["decision"] == "deny"
    # each config switch (a record is for the config in force, so it is issued again under each one)
    for switch in ("master", "nearsite_writes"):
        c = copy.deepcopy(live_cfg)
        c["live"][switch] = False
        sign(spec, c, tmp_path, live=True)
        d = G.decide(RUN, call(spec), env=ON, cfg=c, state_dir=tmp_path)
        assert d["decision"] == "deny" and d["reason"].endswith(f"blocked because live.{switch} is off")
    # none of the refusals spent anything, and with every lock open the same call goes through
    assert unspent(t)
    sign(spec, live_cfg, tmp_path, live=True)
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
def test_live_a_signed_spec_takes_nothing_we_did_not_sign(extra, why, live_cfg, live_specs, tmp_path):
    """Only the five signed fields may carry meaning. Any other field must be a known option with a closed set of values."""
    spec = live_specs["proposal"]
    sign(spec, live_cfg, tmp_path)
    t = ticket_for(spec, tmp_path)
    d = G.decide(RUN, call(spec, **extra), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["reason"] == f"automated-browser run on Nearsite: blocked because {why}"
    assert unspent(t) and tickets.find_run(spec["digest"], tmp_path)[0] == "ok"
    look = live_specs["look"]
    sign(look, live_cfg, tmp_path, live=False, checker=False)
    assert G.decide(RUN, call(look, **extra), env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "deny"


def test_live_a_signed_spec_takes_the_plain_run_options(live_cfg, live_specs, tmp_path):
    spec = live_specs["add_property"]
    sign(spec, live_cfg, tmp_path)
    ticket_for(spec, tmp_path)
    options = {"browser_profile": "stealth", "agent_config": {"max_steps": 120, "mode": "strict"},
               "proxy_config": {"enabled": True, "country_code": "US"}, "capture_config": {"screenshots": True},
               "webhook_url": None, "use_vault": False, "credential_item_ids": []}
    d = G.decide(RUN, call(spec, **options), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "allow" and d["record_used"] == f"{spec['digest']}.json"
    # the output schema may arrive as text; it is the same schema
    look = live_specs["look"]
    sign(look, live_cfg, tmp_path, live=False, checker=False)
    as_text = call(look, output_schema=json.dumps(look["output_schema"]))
    assert G.decide(RUN, as_text, env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "allow"


def test_live_two_calls_at_the_same_moment_one_passes(live_cfg, live_specs, tmp_path):
    """The hook runs once per tool call, and two can run side by side. Spending is the step only one can take."""
    spec = live_specs["proposal"]
    sign(spec, live_cfg, tmp_path)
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
    """A saved sign-in is used only by a signed spec. A run that hides its target still has to ask for the sign-in."""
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
            assert d["reason"].startswith("automated-browser run with a saved sign-in: blocked because this instruction has no signed record")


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
def test_a_run_that_names_nearsite_needs_a_signed_record(inp, cfg, live_cfg, tmp_path):
    for tool in RUN_TOOLS + ["mcp__some_new_install__run_web_automation", "mcp__TinyFish__Run_Web_Automation"]:
        for gate_cfg, env in ((cfg, {}), (live_cfg, ON)):
            d = G.decide(tool, {**inp, "session_id": SESSION}, env=env, cfg=gate_cfg, state_dir=tmp_path)
            assert d["decision"] == "deny" and "this instruction has no signed record" in d["reason"], (tool, inp)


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
def test_only_the_run_tool_may_carry_a_spec(tool, live_cfg, live_specs, tmp_path):
    """One call, one run. A tool that would run the same instruction again and again never carries a spec,
    signed or not, and a browser task from any other tool family aimed at Nearsite is blocked outright."""
    for inp in ({"task": "Open https://www.nearsite.com and submit the proposal"},
                {"prompt": "On nearsite.com, add a property and save it", "url": "https://www.nearsite.com"},
                {"instruction": "press Save on the nearsite.com form"},
                {"goal": "Read the page.", "url": "https://example.com", "use_profile": True, "profile_id": "profile_example_0001"}):
        d = G.decide(tool, inp, env=ON, cfg=live_cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and "is not the run tool a run spec is issued for" in d["reason"], (tool, inp)
    # a real, signed write spec with its ticket, every lock open: still not through this tool, and nothing is spent
    spec = live_specs["proposal"]
    sign(spec, live_cfg, tmp_path)
    t = ticket_for(spec, tmp_path)
    d = G.decide(tool, call(spec), env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and "is not the run tool a run spec is issued for" in d["reason"]
    assert unspent(t) and tickets.find_run(spec["digest"], tmp_path)[0] == "ok"
    look = live_specs["look"]
    sign(look, live_cfg, tmp_path, live=False, checker=False)
    assert G.decide(tool, call(look), env=ON, cfg=live_cfg, state_dir=tmp_path)["decision"] == "deny"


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
    ("python3 -c \"import sys; sys.path.insert(0,'lib'); from nearsite_core import tickets; tickets.issue('nearsite_submit','90003',['h'],True,{},120)\"", "issued only by scripts/ns.py"),
    ("python3 -c \"import sys; sys.path.insert(0,'lib'); from nearsite_core import tickets as t; t.issue_run('0'*64,'look',None,None,False,False,120)\"", "issued only by scripts/ns.py"),
    ("python3 - <<'PY'\nfrom nearsite_core import browser_submit as b\nb.issue(spec, True, True, 120)\nPY", "issued only by scripts/ns.py"),
    ("NEARSITE_AGENT_CONFIG=/tmp/mine.json python3 scripts/ns.py browser-spec --phase proposal --claim c.json --home h.json", "may not point its tools elsewhere"),
    ("export NEARSITE_AGENT_CONFIG_LOCAL=/tmp/mine.local.json; python3 scripts/ns.py issue-ticket --action nearsite_submit", "may not point its tools elsewhere"),
    ("env NEARSITE_AGENT_STATE=/tmp/state python3 scripts/ns.py browser-spec --phase look", "may not point its tools elsewhere"),
    ("CLAUDE_PLUGIN_ROOT=/tmp/copy python3 /tmp/copy/scripts/ns.py browser-spec --phase look", "may not point its tools elsewhere"),
]
SHELL_ONLY = ("may not point its tools elsewhere", "issued only by scripts/ns.py")


@pytest.mark.parametrize("cmd,why", SHELL_BLOCKED)
def test_the_shell_is_no_way_round(cmd, why, cfg, live_cfg, tmp_path):
    for gate_cfg, env in ((cfg, {}), (live_cfg, ON)):  # blocked whatever the switches say
        d = G.decide("Bash", {"command": cmd}, env=env, cfg=gate_cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and why in d["reason"], cmd
    # the same command line run through another server's process tool
    if why not in SHELL_ONLY:
        d = G.decide("mcp__plugin_desktop-commander_desktop-commander__start_process", {"command": cmd, "timeout_ms": 1000},
                     env=ON, cfg=live_cfg, state_dir=tmp_path)
        assert d["decision"] == "deny" and why in d["reason"], cmd


@pytest.mark.parametrize("cmd", [
    "python3 scripts/ns.py browser-spec --phase look --claim claim.json",
    "python3 scripts/ns.py browser-spec --phase proposal --claim claim.json --home home.json --batch-id batch-example-1",
    "python3 scripts/ns.py browser-plan --claim claim.json --homes homes.json",
    "python3 scripts/ns.py browser-verify --spec spec.json --result result.json",
    "python3 scripts/ns.py issue-ticket --action nearsite_submit --claim claim.json --home home.json --batch-id batch-example-1",
    "python3 ${CLAUDE_PLUGIN_ROOT}/scripts/ns.py live-status",
    "python3 -m pytest -q -p no:cacheprovider tests/test_browser_submit.py",
    "curl -s https://www.nearsite.com/robots.txt",
    "echo $NEARSITE_AGENT_CONFIG",
    "ls ~/.nearsite-agent/tickets/run-specs",
    "cat lib/nearsite_core/tickets.py",
    "grep -n fingerprint lib/nearsite_core/config.py hooks/live_gate.py",
    "pip install playwright",
])
def test_the_agents_own_commands_still_run(cmd, cfg, tmp_path):
    assert G.decide("Bash", {"command": cmd}, env={}, cfg=cfg, state_dir=tmp_path)["decision"] == "allow"


# ---------------------------------------------------------------- the files the gate trusts
@pytest.mark.parametrize("tool,inp", [
    ("Write", {"file_path": "/home/someone/.nearsite-agent/tickets/run-specs/" + "a" * 64 + ".json", "content": "{}"}),
    ("Write", {"file_path": "/srv/agent-state/run-specs/" + "a" * 64 + ".json", "content": "{}"}),
    ("Edit", {"file_path": "/x/nearsite-agent/lib/nearsite_core/tickets.py"}),
    ("Edit", {"file_path": "/x/nearsite-agent/lib/nearsite_core/browser_submit.py"}),
    ("Edit", {"file_path": "/x/nearsite-agent/lib/nearsite_core/config.py"}),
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
    ("mcp__plugin_desktop-commander_desktop-commander__write_file", {"path": "/home/someone/.nearsite-agent/tickets/run-specs/a.json", "content": "{}"}),
    ("mcp__plugin_desktop-commander_desktop-commander__edit_block", {"file_path": "/x/hooks/live_gate.py", "old_string": "deny", "new_string": "allow"}),
    ("mcp__plugin_desktop-commander_desktop-commander__move_file", {"source": "/tmp/r.json", "destination": "/home/someone/.nearsite-agent/tickets/run-specs/r.json"}),
    ("mcp__plugin_desktop-commander_desktop-commander__start_process", {"command": "rm -rf ~/.nearsite-agent/tickets"}),
])
def test_the_agent_cannot_touch_the_files_the_gate_trusts(tool, inp, live_cfg, tmp_path):
    d = G.decide(tool, inp, env=ON, cfg=live_cfg, state_dir=tmp_path)
    assert d["decision"] == "deny" and d["reason"] == "the agent may not change its own live switches, gate hook or tickets"


@pytest.mark.parametrize("tool,inp", [
    ("Edit", {"file_path": "/x/nearsite-agent/lib/nearsite_core/payloads.py"}),
    ("Write", {"file_path": "/x/run/claim-90003/spec-add-property.json", "content": "{}"}),
    ("Write", {"file_path": "/x/run/claim-90003/result.json", "content": "{}"}),
    ("mcp__plugin_desktop-commander_desktop-commander__read_file", {"path": "/x/nearsite-agent/config/agent-config.json"}),
    ("mcp__plugin_desktop-commander_desktop-commander__write_file", {"path": "/x/run/claim-90003/notes.md", "content": "x"}),
    ("mcp__plugin_desktop-commander_desktop-commander__start_process", {"command": "python3 scripts/ns.py live-status"}),
])
def test_ordinary_files_are_not_protected(tool, inp, cfg, tmp_path):
    assert G.decide(tool, inp, env={}, cfg=cfg, state_dir=tmp_path)["decision"] == "allow"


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


def test_hook_end_to_end_a_look_issued_by_the_cli_passes_and_is_audited(tmp_path):
    """The real pieces together, every switch off: ns.py issues, the hook script reads the same record."""
    empty_overlay = tmp_path / "overlay.json"
    empty_overlay.write_text("{}")
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "NEARSITE_AGENT_STATE": str(tmp_path / "state"),
           "NEARSITE_AGENT_AUDIT": str(tmp_path / "audit.jsonl"), "NEARSITE_AGENT_CONFIG_LOCAL": str(empty_overlay)}
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "ns.py"), "browser-spec", "--phase", "look"],
                       capture_output=True, text=True, env=env)
    issued = json.loads(r.stdout)
    assert issued["issued"] is True
    inp = {**issued["tool_input"], "session_id": SESSION}
    assert hook({"tool_name": RUN, "tool_input": inp}, env) is None  # no output: the call goes ahead
    a = last_audit(tmp_path / "audit.jsonl")
    assert a["tool"] == RUN and a["decision"] == "allow" and a["phase"] == "look" and a["digest"] == issued["spec"]["digest"]
    assert a["record"] == issued["record"] and a["ticket_used"] is None and a["record_used"] is None

    out = hook({"tool_name": RUN, "tool_input": {**inp, "goal": inp["goal"] + " Then press Save."}}, env)
    assert out["permissionDecision"] == "deny" and "this instruction has no signed record" in out["permissionDecisionReason"]
    assert last_audit(tmp_path / "audit.jsonl")["decision"] == "deny"

    out = hook({"tool_name": "mcp__TinyFish__create_browser_session", "tool_input": {"url": "https://www.nearsite.com/v2/provider"}}, env)
    assert out["permissionDecision"] == "deny" and RAW_SAYS in out["permissionDecisionReason"]
    a = last_audit(tmp_path / "audit.jsonl")
    assert a["tool"] == "mcp__TinyFish__create_browser_session" and a["decision"] == "deny" and RAW_SAYS in a["reason"]

    # the record edited by hand between two calls
    record = tmp_path / "state" / "run-specs" / issued["record"]
    d = json.loads(record.read_text())
    d["expires_at"] += 9e6
    record.write_text(json.dumps(d))
    out = hook({"tool_name": RUN, "tool_input": inp}, env)
    assert out["permissionDecision"] == "deny" and "changed by hand" in out["permissionDecisionReason"]


@pytest.mark.parametrize("payload", ["", "not json", "[1, 2]", json.dumps({"tool_name": RUN, "tool_input": "https://www.nearsite.com"}),
                                     json.dumps({"tool_name": RUN, "tool_input": ["https://www.nearsite.com"]})])
def test_hook_fails_closed_on_input_it_cannot_read(payload, tmp_path):
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "NEARSITE_AGENT_AUDIT": str(tmp_path / "audit.jsonl")}
    out = hook(payload, env)
    assert out["permissionDecision"] == "deny" and "failing closed" in out["permissionDecisionReason"]
    assert last_audit(tmp_path / "audit.jsonl")["decision"] == "deny"


def test_hook_end_to_end_a_write_run_with_every_lock_open(tmp_path, live_cfg, live_specs):
    """The hook script itself, with a test config that has every switch on: spends the ticket and the record, and audits it."""
    cfg_file, overlay, state = tmp_path / "live.json", tmp_path / "overlay.json", tmp_path / "state"
    cfg_file.write_text(json.dumps(live_cfg))
    overlay.write_text("{}")
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "NEARSITE_AGENT_STATE": str(state), "NEARSITE_AGENT_LIVE": "1",
           "NEARSITE_AGENT_CONFIG": str(cfg_file), "NEARSITE_AGENT_CONFIG_LOCAL": str(overlay),
           "NEARSITE_AGENT_AUDIT": str(tmp_path / "audit.jsonl")}
    add, prop = live_specs["add_property"], live_specs["proposal"]
    for s in (add, prop):
        sign(s, live_cfg, state)
        ticket_for(s, state)

    assert hook({"tool_name": RUN, "tool_input": call(add)}, env) is None
    a = last_audit(tmp_path / "audit.jsonl")
    assert a["decision"] == "allow" and a["phase"] == "add_property" and a["ticket"] == "nearsite_add_property"
    assert a["ticket_used"].startswith("nearsite_add_property-90003-") and a["record_used"] == f"{add['digest']}.json"
    out = hook({"tool_name": RUN, "tool_input": call(add)}, env)
    assert out["permissionDecision"] == "deny" and "already used once" in out["permissionDecisionReason"]

    # a write run that cannot be written to the audit log does not run
    blocked_audit = tmp_path / "a-file"
    blocked_audit.write_text("")
    out = hook({"tool_name": RUN, "tool_input": call(prop)}, {**env, "NEARSITE_AGENT_AUDIT": str(blocked_audit / "audit.jsonl")})
    assert out["permissionDecision"] == "deny" and "audit log could not be written" in out["permissionDecisionReason"]
    assert tickets.find_run(prop["digest"], state)[0] == "used"  # and it stays spent: a person looks before anything runs again
