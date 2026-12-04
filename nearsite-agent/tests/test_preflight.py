"""The go-live preflight (scripts/preflight.py).

    no-go   on the settings as they are committed: placeholders everywhere, no private settings file
    go      on a complete private settings file
    quiet   whatever it finds, it prints the name of what is missing and never a value

Every private settings file here is made up in a temp folder. The values are plainly fake (a phone number in
area code 000, an id spelled FAKE) so the tests can look for them in the output and find none.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "preflight.py"
_spec = importlib.util.spec_from_file_location("nearsite_preflight", SCRIPT)
PF = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(PF)

COMMITTED = json.loads((ROOT / "config" / "agent-config.json").read_text())
ALL = ["config", "overlay", "live_off", "pricing", "approvers", "outreach_number", "proposal_contact", "browser_profile", "migrations"]
NOTE = [{"id": "overlay_writable", "note": "the private settings file can be changed by the agent's own user; make it read-only for that user"}]


def complete() -> dict:
    """A private settings file with every go-live value filled in. All of it is made up."""
    return {
        "_note": "FAKE-NOTE-ZQ7 made-up settings for a test",
        "pricing": {"_example": False, "monthly_markup_target": 43210, "monthly_markup_floor": 32109, "admin_fee": 54321},
        "approvals": {"people": {"william": {"name": "Zed Fakename", "full_name": "Zed Quill Fakename", "slack_user": "UFAKE77TEST"}}},
        "outreach": {"from_number": "+10000000042"},
        "nearsite": {"proposal_contact": {"name": "Quinn Madeup", "phone": "+10000000077"}, "browser_profile_id": "prf-fake-7f3a91c2"},
    }


def leaves(d) -> list[str]:
    """Every value in a settings file, as text. Not true and false (the report's own JSON uses those words) and
    not a blank: there is nothing in a blank to print."""
    if isinstance(d, dict):
        return [x for v in d.values() for x in leaves(v)]
    if isinstance(d, list):
        return [x for v in d for x in leaves(v)]
    return [] if isinstance(d, bool) or d is None or not str(d).strip() else [str(d)]


def write(tmp_path, overlay, name="private.json") -> Path:
    p = tmp_path / name
    p.write_text(overlay if isinstance(overlay, str) else json.dumps(overlay))
    return p


def run(tmp_path, overlay, **kw) -> dict:
    return PF.run(overlay=write(tmp_path, overlay), env={}, **kw)


def failing(result) -> dict:
    return {c["id"]: c["missing"] for c in result["checks"] if not c["go"]}


def cli(*args, overlay_env=None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in ("NEARSITE_AGENT_CONFIG_LOCAL", "NEARSITE_AGENT_CONFIG", "CLAUDE_PLUGIN_ROOT")}
    if overlay_env is not None:
        env["NEARSITE_AGENT_CONFIG_LOCAL"] = str(overlay_env)
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env)


def change(d: dict, path: str, value="__drop__") -> dict:
    """A copy of `d` with one setting changed (or dropped)."""
    out = json.loads(json.dumps(d))
    keys, node = path.split("."), out
    for k in keys[:-1]:
        node = node.setdefault(k, {})
    if value == "__drop__":
        node.pop(keys[-1], None)
    else:
        node[keys[-1]] = value
    return out


# ================================================================ no-go on what is committed
def test_no_go_on_the_committed_settings_with_no_private_file(tmp_path):
    result = PF.run(env={"NEARSITE_AGENT_CONFIG_LOCAL": str(tmp_path / "not-there.json")})
    assert result["go"] is False and [c["id"] for c in result["checks"]] == ALL
    assert failing(result) == {
        "overlay": [PF.OVERLAY_NAME + " was not found"],
        "pricing": ["pricing (pricing._example is still true)"],
        "approvers": ["approvals.people.william.slack_user", "approvals.people.william.name"],
        "outreach_number": ["outreach.from_number"],
        "proposal_contact": ["nearsite.proposal_contact.name", "nearsite.proposal_contact.phone"],
        "browser_profile": ["nearsite.browser_profile_id"],
    }
    assert [c["id"] for c in result["checks"] if c["go"]] == ["config", "live_off", "migrations"]


def test_the_command_exits_non_zero_on_the_committed_settings(tmp_path):
    out = cli(overlay_env=tmp_path / "not-there.json")
    assert out.returncode == 1 and out.stderr == ""
    assert "Result: NO-GO. 6 of 9 checks need work." in out.stdout and "Result: GO" not in out.stdout
    assert out.stdout.count("NO-GO  ") == 6 and out.stdout.count("  go     ") == 3
    as_json = cli("--json", overlay_env=tmp_path / "not-there.json")
    assert as_json.returncode == 1 and json.loads(as_json.stdout)["go"] is False


def test_the_committed_placeholders_are_never_printed(tmp_path):
    """They are examples, but the rule has no exceptions: names of settings, never what they hold."""
    out = cli(overlay_env=tmp_path / "not-there.json").stdout + cli("--json", overlay_env=tmp_path / "not-there.json").stdout
    people = COMMITTED["approvals"]["people"]
    for value in (COMMITTED["outreach"]["from_number"], COMMITTED["nearsite"]["proposal_contact"]["phone"], COMMITTED["nearsite"]["proposal_contact"]["name"],
                  *(p["slack_user"] for p in people.values()), *(p["name"] for p in people.values()), str(COMMITTED["pricing"]["monthly_markup_target"])):
        assert value not in out


# ================================================================ go on a complete private file
def test_go_on_a_complete_private_file(tmp_path):
    result = run(tmp_path, complete())
    assert result == {"go": True, "checks": [{"id": c["id"], "label": c["label"], "go": True, "missing": []} for c in result["checks"]],
                      "notes": NOTE}          # a file in a temp folder can be changed by whoever runs the test: a note, and still go
    assert [c["id"] for c in result["checks"]] == ALL


def test_the_command_exits_zero_on_a_complete_private_file(tmp_path):
    path = write(tmp_path, complete())
    for out in (cli("--overlay", str(path)), cli(overlay_env=path)):               # named on the command line, or by the environment
        assert out.returncode == 0 and out.stderr == ""
        assert "Result: GO. Every check passed." in out.stdout and "NO-GO" not in out.stdout and "needs:" not in out.stdout
    as_json = cli("--json", "--overlay", str(path))
    assert as_json.returncode == 0 and json.loads(as_json.stdout) == run(tmp_path, complete())


def test_the_output_holds_none_of_the_private_values(tmp_path):
    overlay = complete()
    values = leaves(overlay)
    assert len(values) >= 10 and "+10000000042" in values and "UFAKE77TEST" in values
    path = write(tmp_path, overlay)
    shown = cli("--overlay", str(path)).stdout + cli("--json", "--overlay", str(path)).stdout + PF.table(run(tmp_path, overlay))
    for v in values:
        assert v not in shown, "a value from the private settings file was printed"
    assert "william" not in shown                                                # nothing needs work, so nobody is named at all


GAPS = {
    # one thing left undone in an otherwise complete file -> the one check that says so, and the setting it names
    "pricing still marked as the example": ("pricing._example", True, "pricing", ["pricing (pricing._example is still true)"]),
    "pricing not in the file at all": ("pricing", "__drop__", "pricing", ["pricing (pricing._example is still true)"]),
    "pricing unmarked but still the example numbers": ("pricing", {"_example": False}, "pricing", ["pricing (the values are still the example values)"]),
    "pricing is not a table": ("pricing", "ask the owner", "pricing", ["pricing (pricing._example is still true)"]),
    "approver id missing": ("approvals.people.william.slack_user", "__drop__", "approvers", ["approvals.people.william.slack_user"]),
    "approver id empty": ("approvals.people.william.slack_user", "  ", "approvers", ["approvals.people.william.slack_user"]),
    "approver id is the committed placeholder": ("approvals.people.william.slack_user", COMMITTED["approvals"]["people"]["william"]["slack_user"],
                                                 "approvers", ["approvals.people.william.slack_user"]),
    "approver id is all zeros": ("approvals.people.william.slack_user", "U0000000000", "approvers", ["approvals.people.william.slack_user"]),
    "approver name still the committed one": ("approvals.people.william.name", "__drop__", "approvers", ["approvals.people.william.name"]),
    "nobody has to approve": ("approvals.nearsite_required", [], "approvers", ["approvals.nearsite_required (no approver is set)"]),
    "the approver list is not a list": ("approvals.nearsite_required", "william", "approvers", ["approvals.nearsite_required (no approver is set)"]),
    "outreach number missing": ("outreach.from_number", "__drop__", "outreach_number", ["outreach.from_number"]),
    "outreach number empty": ("outreach.from_number", "", "outreach_number", ["outreach.from_number"]),
    "outreach number is a 555 example": ("outreach.from_number", "+15550123456", "outreach_number", ["outreach.from_number"]),
    "outreach number too short to be one": ("outreach.from_number", "0000042", "outreach_number", ["outreach.from_number"]),
    "outreach number is not text": ("outreach.from_number", 10000000042, "outreach_number", ["outreach.from_number"]),
    "proposal contact name still the committed one": ("nearsite.proposal_contact.name", "__drop__", "proposal_contact", ["nearsite.proposal_contact.name"]),
    "proposal contact phone still the committed one": ("nearsite.proposal_contact.phone", "__drop__", "proposal_contact", ["nearsite.proposal_contact.phone"]),
    "proposal contact phone is a 555 example": ("nearsite.proposal_contact.phone", "555-010-0199", "proposal_contact", ["nearsite.proposal_contact.phone"]),
    "proposal contact not in the file": ("nearsite.proposal_contact", "__drop__", "proposal_contact",
                                         ["nearsite.proposal_contact.name", "nearsite.proposal_contact.phone"]),
    "browser profile missing": ("nearsite.browser_profile_id", "__drop__", "browser_profile", ["nearsite.browser_profile_id"]),
    "browser profile empty": ("nearsite.browser_profile_id", "", "browser_profile", ["nearsite.browser_profile_id"]),
    "browser profile reads like a placeholder": ("nearsite.browser_profile_id", "PLACEHOLDER-profile-id", "browser_profile", ["nearsite.browser_profile_id"]),
    "browser profile reads like a to-do": ("nearsite.browser_profile_id", "your-profile-id-here", "browser_profile", ["nearsite.browser_profile_id"]),
    "the master switch is on": ("live.master", True, "live_off", ["live.master is on"]),
    "one switch is on": ("live.quo_texts", True, "live_off", ["live.quo_texts is on"]),
    "a switch is on by any other word": ("live.nearsite_writes", "yes", "live_off", ["live.nearsite_writes is on"]),
    "a switch this check has never heard of is on": ("live.fax_blasts", True, "live_off", ["live.<a switch this check does not know> is on"]),
    "the switches are not a table": ("live", "all off, promise", "live_off", ["live (the switches could not be read)"]),
}


@pytest.mark.parametrize("gap", sorted(GAPS))
def test_one_gap_is_a_no_go_that_names_only_the_setting(gap, tmp_path):
    path, value, check, missing = GAPS[gap]
    overlay = change(complete(), path, value)
    result = run(tmp_path, overlay)
    assert result["go"] is False and failing(result) == {check: missing}
    out = cli("--overlay", str(write(tmp_path, overlay)))
    assert out.returncode == 1 and "Result: NO-GO. 1 of 9 checks need work." in out.stdout
    shown = out.stdout + json.dumps(result)
    for m in missing:
        assert f"needs: {m}" in out.stdout
    for v in leaves(overlay):
        assert v not in shown, "a value from the private settings file was printed"


# ================================================================ a stand-in word is not a value
WORDS = ["null", "NULL", "None", "none", "nil", "TBD", "tbd", "Tbd ", "TODO", "todo", "n/a", "N/A", "changeme", "ChangeMe", "change-me", "placeholder",
         "PLACEHOLDER", "example", "Example", "xxx", "XXXX", "", "   ", "<TBD>", "[todo]", "'null'", "-", "?", None]
SETTINGS = {
    # every setting the preflight reads a value from -> the check that says so, and what it names
    "approvals.people.william.slack_user": ("approvers", ["approvals.people.william.slack_user"]),
    "approvals.people.william.name": ("approvers", ["approvals.people.william.name"]),
    "outreach.from_number": ("outreach_number", ["outreach.from_number"]),
    "nearsite.proposal_contact.name": ("proposal_contact", ["nearsite.proposal_contact.name"]),
    "nearsite.proposal_contact.phone": ("proposal_contact", ["nearsite.proposal_contact.phone"]),
    "nearsite.browser_profile_id": ("browser_profile", ["nearsite.browser_profile_id"]),
    "pricing.admin_fee": ("pricing", ["pricing.admin_fee (not a real value)"]),
    "pricing.utility_caps.2": ("pricing", ["pricing.utility_caps.2 (not a real value)"]),
}


@pytest.mark.parametrize("setting", sorted(SETTINGS))
def test_a_stand_in_word_is_not_a_value_in_any_setting(setting, tmp_path):
    check, missing = SETTINGS[setting]
    for word in WORDS:
        result = run(tmp_path, change(complete(), setting, word))
        assert result["go"] is False and failing(result) == {check: missing}, f"{word!r} was taken as a value"
    out = cli("--overlay", str(write(tmp_path, change(complete(), setting, "TBD"))))
    assert out.returncode == 1 and "Result: NO-GO. 1 of 9 checks need work." in out.stdout and f"needs: {missing[0]}" in out.stdout


def test_the_two_values_that_slipped_through_are_a_no_go_now(tmp_path):
    overlay = change(change(complete(), "approvals.people.william.slack_user", "null"), "nearsite.browser_profile_id", "TBD")
    assert failing(run(tmp_path, overlay)) == {"approvers": ["approvals.people.william.slack_user"], "browser_profile": ["nearsite.browser_profile_id"]}


def test_an_approver_who_is_a_stand_in_word_is_not_an_approver(tmp_path):
    for word in ("TBD", "null", "todo", " ", None):
        result = run(tmp_path, change(complete(), "approvals.nearsite_required", [word]))
        assert failing(result) == {"approvers": ["approvals.nearsite_required (approver 1 is not set)"]}, word
    result = run(tmp_path, change(complete(), "approvals.nearsite_required", ["william", "N/A"]))
    assert failing(result) == {"approvers": ["approvals.nearsite_required (approver 2 is not set)"]}


@pytest.mark.parametrize("word", ["tbd.", "TBD!", "todo...", "n/a.", "N.A.", "ＴＢＤ", "ｎｕｌｌ", "＜ＴＯＤＯ＞", "not set yet", "Not set", "unset", "TBA",
                                  "none yet", "x", "X", "xx", "(tbd)", "\"placeholder\".", "example:"])
def test_a_stand_in_word_is_caught_in_any_form(word, tmp_path):
    """With punctuation after it, in full-width letters, or as one of the longer ways of saying "not yet"."""
    for setting in ("approvals.people.william.slack_user", "nearsite.browser_profile_id", "pricing.admin_fee"):
        check, missing = SETTINGS[setting]
        assert failing(run(tmp_path, change(complete(), setting, word))) == {check: missing}, setting


@pytest.mark.parametrize("profile", ["prof_TODOROV_91", "bp-7xxx9replaced2", "acme_todoist_44", "prf-examples-a1", "ab12XXXcd34", "p-yourself-9",
                                     "prof_todo_91", "tbd9f3a"])
def test_a_real_id_that_only_has_those_letters_inside_it_is_a_value(profile, tmp_path):
    assert run(tmp_path, change(complete(), "nearsite.browser_profile_id", profile))["go"] is True


@pytest.mark.parametrize("profile", ["PLACEHOLDER-profile-id", "your-profile-id-here", "profile-id-TODO", "<replace-with-profile-id>", "xxx-profile",
                                     "profile_xxxx", "example_profile_1", "profile.tbd", "[changeme] profile", "profile id here"])
def test_an_id_that_starts_or_ends_with_a_stand_in_word_is_not_a_value(profile, tmp_path):
    assert failing(run(tmp_path, change(complete(), "nearsite.browser_profile_id", profile))) == {"browser_profile": ["nearsite.browser_profile_id"]}


def test_a_name_that_is_itself_a_stand_in_word_is_refused(tmp_path):
    """A known limit: a person really called Nil (or None) has to be written with a second name."""
    assert failing(run(tmp_path, change(complete(), "approvals.people.william.name", "Nil"))) == {"approvers": ["approvals.people.william.name"]}
    assert run(tmp_path, change(complete(), "approvals.people.william.name", "Nil Fakename"))["go"] is True


def test_a_real_value_that_only_has_such_a_word_in_it_is_still_a_value(tmp_path):
    overlay = complete()
    for setting, value in (("approvals.people.william.name", "Todor Nonesuch"), ("approvals.people.william.slack_user", "UTBD77NULL9"),
                           ("nearsite.proposal_contact.name", "Nil Xxxavier"), ("pricing.admin_fee", 0), ("pricing.utility_caps.2", 0)):
        overlay = change(overlay, setting, value)
    assert run(tmp_path, overlay)["go"] is True


def test_a_pricing_setting_the_committed_file_does_not_list_is_not_named(tmp_path):
    result = run(tmp_path, change(change(complete(), "pricing.zedsecretfee", "TBD"), "pricing.zedsecretcaps", {"zedinner": None}))
    assert failing(result) == {"pricing": ["pricing.<a setting this check does not know> (not a real value)",
                                           "pricing.<a setting this check does not know>.<a setting this check does not know> (not a real value)"]}
    assert "zedsecret" not in PF.table(result) + json.dumps(result) and "zedinner" not in PF.table(result) + json.dumps(result)


# ================================================================ a note is not a no-go
def test_a_private_file_the_checking_user_can_change_is_a_note_and_still_go(tmp_path, monkeypatch, capsys):
    path = write(tmp_path, complete())
    monkeypatch.setattr(PF, "_can_change", lambda p: True)
    result = PF.run(overlay=path, env={})
    assert result["go"] is True and all(c["go"] for c in result["checks"]) and result["notes"] == NOTE
    table = PF.table(result)
    assert f"  note   {NOTE[0]['note']}" in table.splitlines() and table.endswith("Result: GO. Every check passed.") and "NO-GO" not in table
    assert PF.main(["--overlay", str(path)]) == 0 and PF.main(["--json", "--overlay", str(path)]) == 0   # the exit code does not know about notes
    capsys.readouterr()
    monkeypatch.setattr(PF, "_can_change", lambda p: False)
    result = PF.run(overlay=path, env={})
    assert result["go"] is True and result["notes"] == [] and "note" not in PF.table(result)


def test_a_note_changes_nothing_about_a_no_go_either(tmp_path):
    path = write(tmp_path, change(complete(), "live.master", True))
    result = PF.run(overlay=path, env={})
    assert result["go"] is False and failing(result) == {"live_off": ["live.master is on"]} and result["notes"] == NOTE
    out, as_json = cli("--overlay", str(path)), cli("--json", "--overlay", str(path))
    assert out.returncode == as_json.returncode == 1 and "Result: NO-GO. 1 of 9 checks need work." in out.stdout   # the note is not counted
    assert json.loads(as_json.stdout)["notes"] == NOTE and out.stdout.count("  note   ") == 1
    good = cli("--json", "--overlay", str(write(tmp_path, complete())))
    assert good.returncode == 0 and json.loads(good.stdout)["go"] is True and json.loads(good.stdout)["notes"] == NOTE


@pytest.mark.parametrize("file_ok, folder_ok, noted", [(True, True, True), (True, False, True), (False, True, True), (False, False, False)])
def test_the_note_looks_at_the_file_and_at_its_folder(file_ok, folder_ok, noted, tmp_path, monkeypatch):
    """A folder that can be written lets the file be swapped for another, so it counts as much as the file."""
    path = write(tmp_path, complete())
    real, asked = os.access, []

    def access(p, mode, **kw):
        if mode == os.W_OK and str(p) in (str(path), str(tmp_path)):
            asked.append(str(p))
            return file_ok if str(p) == str(path) else folder_ok
        return real(p, mode, **kw)

    monkeypatch.setattr(PF.os, "access", access)
    result = PF.run(overlay=path, env={})
    assert result["go"] is True and result["notes"] == (NOTE if noted else []) and str(path) in asked


def test_no_private_file_at_all_has_no_note(tmp_path):
    assert PF.run(env={"NEARSITE_AGENT_CONFIG_LOCAL": str(tmp_path / "not-there.json")})["notes"] == []
    assert PF.run(overlay=tmp_path, env={})["notes"] == []                        # a folder is not a private settings file
    out = cli(overlay_env=tmp_path / "not-there.json")
    assert out.returncode == 1 and "note" not in out.stdout
    assert run(tmp_path, "{ not json")["notes"] == NOTE                           # a file that is there, even one that can't be read, can be changed


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere, so nothing here can be made read-only for it")
def test_a_private_file_made_read_only_for_the_checking_user_has_no_note(tmp_path):
    folder = tmp_path / "private"
    folder.mkdir()
    path = write(folder, complete())
    assert PF.run(overlay=path, env={})["notes"] == NOTE
    path.chmod(0o444)
    assert PF.run(overlay=path, env={})["notes"] == NOTE                          # the folder can still be written: the file could be swapped
    folder.chmod(0o555)
    try:
        result = PF.run(overlay=path, env={})
        assert result["notes"] == [] and result["go"] is True
    finally:
        folder.chmod(0o755)


def test_a_switch_missing_from_the_list_is_a_no_go(tmp_path):
    """Fail closed: a switch nobody can read is not a switch that is off."""
    committed = change(COMMITTED, "live.quo_calls")
    result = PF.run(config_path=write(tmp_path, committed, "committed.json"), overlay=write(tmp_path, complete()), env={})
    assert failing(result) == {"live_off": ["live.quo_calls is not set"]}
    result = PF.run(config_path=write(tmp_path, change(COMMITTED, "live"), "committed.json"), overlay=write(tmp_path, complete()), env={})
    assert failing(result) == {"live_off": ["live (the switches could not be read)"]}


def test_every_switch_is_checked_by_name(tmp_path):
    from nearsite_core import config as CFG
    for switch in ("master", *CFG.LIVE_SWITCHES):
        assert failing(run(tmp_path, change(complete(), f"live.{switch}", True))) == {"live_off": [f"live.{switch} is on"]}
    everything = change(complete(), "live", {k: True for k in ("master", *CFG.LIVE_SWITCHES)})
    assert len(failing(run(tmp_path, everything))["live_off"]) == 1 + len(CFG.LIVE_SWITCHES)


def test_an_approver_the_committed_settings_do_not_list_is_named_by_position_only(tmp_path):
    overlay = change(complete(), "approvals.nearsite_required", ["william", "zedsecretkey"])
    result = run(tmp_path, overlay)
    assert failing(result) == {"approvers": ["approvals.people.<approver 2>.slack_user", "approvals.people.<approver 2>.name"]}
    overlay = change(overlay, "approvals.people.zedsecretkey", {"name": "Yan Fakename", "slack_user": "UFAKE88TEST"})
    assert run(tmp_path, overlay)["go"] is True
    overlay = change(overlay, "approvals.people.zedsecretkey.slack_user", COMMITTED["approvals"]["people"]["william"]["slack_user"])
    result = run(tmp_path, overlay)                                               # somebody copied the example id across
    assert failing(result) == {"approvers": ["approvals.people.<approver 2>.slack_user"]}
    shown = PF.table(result) + json.dumps(result)
    assert "zedsecretkey" not in shown and "Yan Fakename" not in shown and "UFAKE" not in shown


@pytest.mark.parametrize("text, why", [("{ not json", "could not be read"), ("[1, 2, 3]", "could not be read"), ("", "could not be read"),
                                       ('"just a line with +10000000042 in it"', "could not be read")])
def test_a_private_file_that_cannot_be_read_is_a_no_go(text, why, tmp_path):
    result = run(tmp_path, text)
    bad = failing(result)
    assert result["go"] is False and bad["overlay"] == [f"{PF.OVERLAY_NAME} {why}"]
    assert set(bad) == {"overlay", "pricing", "approvers", "outreach_number", "proposal_contact", "browser_profile"}   # nothing was taken from it
    assert "+10000000042" not in PF.table(result) + json.dumps(result)


def test_a_folder_given_as_the_private_file_is_a_no_go(tmp_path):
    result = PF.run(overlay=tmp_path, env={})
    assert failing(result)["overlay"] == [PF.OVERLAY_NAME + " could not be read"]


def test_the_private_file_named_on_the_command_line_wins_over_the_environment(tmp_path):
    good, bad = write(tmp_path, complete(), "good.json"), write(tmp_path, change(complete(), "live.master", True), "bad.json")
    assert PF.run(overlay=good, env={"NEARSITE_AGENT_CONFIG_LOCAL": str(bad)})["go"] is True
    assert PF.run(env={"NEARSITE_AGENT_CONFIG_LOCAL": str(bad)})["go"] is False
    assert cli("--overlay", str(good), overlay_env=bad).returncode == 0 and cli(overlay_env=bad).returncode == 1


def test_a_missing_or_empty_migration_is_a_no_go(tmp_path):
    overlay = write(tmp_path, complete())
    folder = tmp_path / "migrations"
    shutil.copytree(ROOT / "migrations", folder)
    assert PF.run(overlay=overlay, env={}, migrations_dir=folder)["go"] is True
    third = next(folder.glob("003_*.sql"))
    third.write_text("")                                                          # there, but nothing in it
    assert failing(PF.run(overlay=overlay, env={}, migrations_dir=folder)) == {"migrations": ["migrations/003_*.sql"]}
    third.unlink()
    next(folder.glob("001_*.sql")).rename(folder / "001_notes.txt")               # not a migration any more
    assert failing(PF.run(overlay=overlay, env={}, migrations_dir=folder)) == {"migrations": ["migrations/001_*.sql", "migrations/003_*.sql"]}
    gone = PF.run(overlay=overlay, env={}, migrations_dir=tmp_path / "nowhere")
    assert failing(gone) == {"migrations": ["migrations/001_*.sql", "migrations/002_*.sql", "migrations/003_*.sql"]}
    out = cli("--overlay", str(overlay), "--migrations", str(tmp_path / "nowhere"))
    assert out.returncode == 1 and "needs: migrations/002_*.sql" in out.stdout


def test_the_three_migrations_are_in_the_repo():
    names = sorted(p.name for p in (ROOT / "migrations").glob("*.sql"))
    assert [n[:3] for n in names][:3] == ["001", "002", "003"] and all((ROOT / "migrations" / n).stat().st_size > 0 for n in names)


def test_committed_settings_that_cannot_be_read_are_a_no_go_all_the_way_down(tmp_path):
    result = PF.run(config_path=tmp_path / "no-such-config.json", overlay=write(tmp_path, complete()), env={})
    bad = failing(result)
    assert result["go"] is False and bad["config"] == ["config/agent-config.json"]
    assert bad["live_off"] == ["live (the switches could not be read)"] and "approvers" in bad      # nothing is taken on trust
    out = cli("--config", str(tmp_path / "no-such-config.json"), "--overlay", str(write(tmp_path, complete())))
    assert out.returncode == 1 and "Traceback" not in out.stdout + out.stderr


def test_the_table_and_the_json_say_the_same(tmp_path):
    for overlay in (complete(), change(complete(), "live.master", True), change(change(complete(), "pricing"), "outreach.from_number", "")):
        path = write(tmp_path, overlay)
        table, as_json = cli("--overlay", str(path)), cli("--json", "--overlay", str(path))
        result = json.loads(as_json.stdout)
        assert table.returncode == as_json.returncode == (0 if result["go"] else 1)
        assert set(result) == {"go", "checks", "notes"} and all(set(c) == {"id", "label", "go", "missing"} for c in result["checks"])
        assert result["go"] == all(c["go"] for c in result["checks"]) and all(set(n) == {"id", "note"} for n in result["notes"])
        assert table.stdout.rstrip("\n") == PF.table(result)                       # the table is the JSON, laid out
        lines = table.stdout.splitlines()
        assert [line for line in lines if line.startswith("  note   ")] == [f"  note   {n['note']}" for n in result["notes"]]
        for c in result["checks"]:
            assert f"  {'go   ' if c['go'] else 'NO-GO'}  {c['label']}" in lines
            assert all(f"           needs: {m}" in lines for m in c["missing"]) and c["go"] == (not c["missing"])


def test_it_reads_and_changes_nothing_else(tmp_path, monkeypatch):
    """No network, no writes: the files it is pointed at are the same afterwards, and it opens nothing by address."""
    import socket
    monkeypatch.setattr(socket, "socket", lambda *a, **k: (_ for _ in ()).throw(AssertionError("the preflight opened a connection")))
    path = write(tmp_path, complete())
    before = {p: p.read_bytes() for p in (path, ROOT / "config" / "agent-config.json", *sorted((ROOT / "migrations").glob("*.sql")))}
    seen = sorted(p.name for p in tmp_path.iterdir())
    assert PF.run(overlay=path, env={})["go"] is True and PF.main(["--json", "--overlay", str(path)]) == 0
    assert {p: p.read_bytes() for p in before} == before and sorted(p.name for p in tmp_path.iterdir()) == seen


def test_main_returns_the_exit_code_and_prints_once(tmp_path, capsys):
    assert PF.main(["--overlay", str(write(tmp_path, complete()))]) == 0
    assert capsys.readouterr().out.strip().endswith("Result: GO. Every check passed.")
    assert PF.main(["--overlay", str(tmp_path / "not-there.json")]) == 1
    out = capsys.readouterr().out
    assert "was not found" in out and out.strip().endswith("checks need work.")
