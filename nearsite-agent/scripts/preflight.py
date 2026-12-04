#!/usr/bin/env python3
"""Go-live preflight: a go or no-go table, to run before anything is switched on.

    python3 scripts/preflight.py           the table; exit 0 when every line is go, 1 when any line is no-go
    python3 scripts/preflight.py --json    the same, as JSON: {"go": bool, "checks": [{"id", "label", "go", "missing"}],
                                           "notes": [{"id", "note"}]}

It reads three things and nothing else: the committed settings (config/agent-config.json), the private
settings file (env NEARSITE_AGENT_CONFIG_LOCAL, else config/agent-config.local.json) and the migrations
folder. No network, no database, no writes.

What counts as "not set" is decided from the committed settings: they hold placeholders only, so a value
that is missing, empty, or still the same as the committed one has not been set. A word people write for
"not set yet" (null, none, TBD, todo, n/a, changeme, placeholder, example, xxx: see STAND_IN_VALUES), in any
case, is not a value either, for every setting checked here.

A note is not a check. It is shown in the table marked "note" and listed under "notes" in the JSON, and it
never changes go or no-go, or the exit code. There is one: the private settings file can be changed by the
user running this check.

It never prints a value. Not a secret, a phone number, an id or a name: only its own words and the names
of the settings that still need a value.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
from nearsite_core import config as CFG  # noqa: E402

OVERLAY_NAME = "the private settings file (NEARSITE_AGENT_CONFIG_LOCAL, or config/agent-config.local.json)"
MIGRATIONS = ("001", "002", "003")
# Words that mark an id as a stand-in when one is its first or last part ("PLACEHOLDER-profile-id",
# "your-profile-id-here"). Parts are split at anything that is not a letter or digit. Used for ids only, never for a
# person's name. A real id that merely has these letters inside a part ("prof_TODOROV_91") is a value.
STAND_IN_WORDS = frozenset({"placeholder", "example", "changeme", "replace", "replaceme", "todo", "tbd", "fixme", "your", "here"})
# A whole value that only holds a place, whatever setting it is in. Compared after Unicode folding (full-width
# letters count), in lower case, without the brackets or quotes around it or the punctuation after it. A value
# that merely contains one of these (a surname, a random id) is not caught by this list.
STAND_IN_VALUES = frozenset({"null", "none", "none yet", "nil", "undefined", "tbd", "tba", "tbc", "todo", "to do", "fixme", "n/a", "n.a", "#n/a",
                             "changeme", "change-me", "change_me", "change me", "replaceme", "replace-me", "replace_me", "replace me",
                             "placeholder", "example", "unknown", "unset", "not set", "not set yet"})
WRITABLE_NOTE = "the private settings file can be changed by the agent's own user; make it read-only for that user"


def _read(path: Path) -> dict | None:
    """A JSON object from a file, or None when it is missing, unreadable or not an object."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _get(d, *path):
    for k in path:
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def _text(v) -> str | None:
    return v.strip() if isinstance(v, str) and v.strip() else None


def _stand_in(v) -> bool:
    """Does this text only hold a place? Empty or spaces, no letter or digit at all (a dash, a question mark),
    one x or a run of them, or one of the words people write for "not set yet" (STAND_IN_VALUES), in any case
    and any Unicode form, with or without brackets or quotes around it or punctuation after it."""
    t = unicodedata.normalize("NFKC", str(v)).casefold().strip()
    t = t.lstrip("<[({\"'`* ").rstrip(">])}\"'`* .,;:!?…")   # "n.a." keeps its inner dot and reads "n.a"
    return not any(ch.isalnum() for ch in t) or t in STAND_IN_VALUES or re.fullmatch(r"x+", t) is not None


def _stand_in_id(v: str) -> bool:
    """Does this id read like a stand-in? Its first or last part is a stand-in word (STAND_IN_WORDS) or a run of x."""
    parts = [p for p in re.split(r"[^a-z0-9]+", unicodedata.normalize("NFKC", v).casefold()) if p]
    return any(p in STAND_IN_WORDS or re.fullmatch(r"x{3,}", p) for p in (parts[:1] + parts[-1:]))


def _unset(value, committed, stand_in_words: bool = False) -> bool:
    """Has this setting no real value yet? Missing, empty, still what the committed settings say, or a stand-in
    word (see _stand_in). With `stand_in_words` (for ids, never for a person's name), an id that starts or ends
    with a stand-in word counts too (see _stand_in_id)."""
    v = _text(value)
    return v is None or v == _text(committed) or _stand_in(v) or (stand_in_words and _stand_in_id(v))


def _holes(values, committed, path: str) -> list[str]:
    """The settings under `path` whose value only holds a place: null, or a stand-in word. Names only. A setting
    the committed settings do not list is not named: its name is the private file's own."""
    out: list[str] = []
    for k, v in values.items():
        if str(k).startswith("_"):
            continue
        known = isinstance(committed, dict) and k in committed
        name = f"{path}.{k}" if known else f"{path}.<a setting this check does not know>"
        if isinstance(v, dict):
            out += _holes(v, committed[k] if known else None, name)
        elif v is None or (isinstance(v, str) and _stand_in(v)):
            out.append(f"{name} (not a real value)")
    return out


def _stand_in_phone(v: str) -> bool:
    """A number that can't be a real line: too short, or one of the 555 numbers kept for examples."""
    digits = re.sub(r"\D", "", v)
    return len(digits) < 10 or digits.startswith(("1555", "555"))


def _stand_in_slack_id(v: str) -> bool:
    """An id that is all zeros after its first letter, like the committed example."""
    return re.fullmatch(r"[A-Za-z]0{5,}[A-Za-z0-9]*", v) is not None


def _can_change(path: Path) -> bool:
    """Can the user running this check change the file, or swap it for another one (its folder can be written)?"""
    return os.access(path, os.W_OK) or os.access(os.path.dirname(os.path.abspath(path)), os.W_OK)


def _overlay_path(overlay: Path | str | None, env: dict) -> Path | None:
    if overlay is not None:
        return Path(overlay)
    if env.get("NEARSITE_AGENT_CONFIG_LOCAL"):
        return Path(env["NEARSITE_AGENT_CONFIG_LOCAL"])
    return CFG.LOCAL_PATH if CFG.LOCAL_PATH.exists() else None


def run(config_path: Path | str | None = None, overlay: Path | str | None = None, env: dict | None = None,
        migrations_dir: Path | str | None = None) -> dict:
    """Runs every check. Returns {"go": bool, "checks": [{"id", "label", "go", "missing": [names]}],
    "notes": [{"id", "note"}]}. `missing` holds names of settings and files only, never a value.
    A note is something to put right that is not a check: it never changes "go"."""
    env = os.environ if env is None else env
    checks: list[dict] = []
    notes: list[dict] = []

    def check(id_: str, label: str, missing: list[str]) -> None:
        checks.append({"id": id_, "label": label, "go": not missing, "missing": missing})

    base = _read(Path(config_path) if config_path else CFG.CONFIG_PATH)
    check("config", "Committed settings file found and readable", [] if base is not None else ["config/agent-config.json"])
    base = base or {}

    path = _overlay_path(overlay, env)
    over = _read(path) if path is not None else None
    check("overlay", "Private settings file found and readable",
          [] if over is not None else [OVERLAY_NAME + (" could not be read" if path is not None and path.exists() else " was not found")])
    # A note, never a no-go: where the agent runs as a user that can always write (root in a container), nobody can
    # make the file read-only for it, and that alone must not block go-live. No private file at all: nothing to note.
    if path is not None and path.is_file() and _can_change(path):
        notes.append({"id": "overlay_writable", "note": WRITABLE_NOTE})
    cfg = CFG._merge(base, {k: v for k, v in (over or {}).items() if k != "_note"})

    # 1. Nothing is switched on yet. Fail closed: a switch list that can't be read is not "all off".
    live = cfg.get("live")
    if not isinstance(live, dict):
        on = ["live (the switches could not be read)"]
    else:
        known = ("master", *CFG.LIVE_SWITCHES)
        on = [f"live.{k} is on" for k in known if live.get(k)]
        on += [f"live.{k} is not set" for k in known if k not in live]
        on += ["live.<a switch this check does not know> is on" for k, v in live.items() if k not in known and v]
    check("live_off", "Every live switch is off", on)

    # 2. Real pricing. The committed numbers are examples and say so.
    pricing, committed_pricing = cfg.get("pricing"), base.get("pricing")
    numbers = lambda p: {k: v for k, v in p.items() if not k.startswith("_")} if isinstance(p, dict) else None  # noqa: E731
    missing = []
    if not isinstance(pricing, dict) or pricing.get("_example"):
        missing.append("pricing (pricing._example is still true)")
    elif not numbers(pricing) or numbers(pricing) == numbers(committed_pricing):
        missing.append("pricing (the values are still the example values)")
    else:
        missing += _holes(pricing, committed_pricing, "pricing")
    check("pricing", "Pricing is the real pricing, not the example", missing)

    # 3. Who approves. Names are config; a person the committed settings don't list is named by position only.
    need = [str(p) for p in (_get(cfg, "approvals", "nearsite_required") or [])] if isinstance(_get(cfg, "approvals", "nearsite_required"), list) else []
    committed_people = _get(base, "approvals", "people") if isinstance(_get(base, "approvals", "people"), dict) else {}
    committed_ids = {_text(_get(p, "slack_user")) for p in committed_people.values()} - {None}
    missing = [] if need else ["approvals.nearsite_required (no approver is set)"]
    for i, p in enumerate(need, 1):
        if _stand_in(p):
            missing.append(f"approvals.nearsite_required (approver {i} is not set)")
            continue
        name = f"approvals.people.{p}" if p in committed_people else f"approvals.people.<approver {i}>"
        slack = _text(_get(cfg, "approvals", "people", p, "slack_user"))
        if _unset(slack, _get(committed_people, p, "slack_user")) or slack in committed_ids or _stand_in_slack_id(slack):
            missing.append(f"{name}.slack_user")
        if _unset(_get(cfg, "approvals", "people", p, "name"), _get(committed_people, p, "name")):
            missing.append(f"{name}.name")
    check("approvers", "Each required approver has a name and a Slack id", missing)

    # 4. The line texts and calls go out from.
    number = _text(_get(cfg, "outreach", "from_number"))
    check("outreach_number", "Outreach number is set",
          ["outreach.from_number"] if _unset(number, _get(base, "outreach", "from_number")) or _stand_in_phone(number) else [])

    # 5. Who a Nearsite proposal names as the contact.
    missing = []
    if _unset(_get(cfg, "nearsite", "proposal_contact", "name"), _get(base, "nearsite", "proposal_contact", "name")):
        missing.append("nearsite.proposal_contact.name")
    phone = _text(_get(cfg, "nearsite", "proposal_contact", "phone"))
    if _unset(phone, _get(base, "nearsite", "proposal_contact", "phone")) or _stand_in_phone(phone):
        missing.append("nearsite.proposal_contact.phone")
    check("proposal_contact", "Proposal contact is set", missing)

    # 6. The saved sign-in the automated browser uses for the Nearsite submit.
    check("browser_profile", "Browser sign-in profile is set",
          ["nearsite.browser_profile_id"]
          if _unset(_get(cfg, "nearsite", "browser_profile_id"), _get(base, "nearsite", "browser_profile_id"), stand_in_words=True) else [])

    # 7. The database changes go-live applies, in order.
    folder = Path(migrations_dir) if migrations_dir else ROOT / "migrations"
    found = sorted(folder.glob("*.sql")) if folder.is_dir() else []
    check("migrations", "Migration files 001 to 003 are present",
          [f"migrations/{n}_*.sql" for n in MIGRATIONS if not any(f.name.startswith(n + "_") and f.stat().st_size > 0 for f in found)])

    return {"go": all(c["go"] for c in checks), "checks": checks, "notes": notes}


def table(result: dict) -> str:
    lines = ["Go-live preflight", ""]
    for c in result["checks"]:
        lines.append(f"  {'go   ' if c['go'] else 'NO-GO'}  {c['label']}")
        lines += [f"           needs: {m}" for m in c["missing"]]
    lines += [f"  note   {n['note']}" for n in result.get("notes") or []]   # a note is not a check: the result below ignores it
    bad = sum(1 for c in result["checks"] if not c["go"])
    lines += ["", "Result: GO. Every check passed." if result["go"] else f"Result: NO-GO. {bad} of {len(result['checks'])} checks need work."]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Go or no-go for go-live. Prints names of what is missing, never a value.")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    ap.add_argument("--config", help="the committed settings file (default: config/agent-config.json)")
    ap.add_argument("--overlay", help="the private settings file (default: NEARSITE_AGENT_CONFIG_LOCAL, else config/agent-config.local.json)")
    ap.add_argument("--migrations", help="the migrations folder (default: migrations/)")
    a = ap.parse_args(argv)
    result = run(a.config, a.overlay, None, a.migrations)
    print(json.dumps(result, indent=1) if a.json else table(result))
    return 0 if result["go"] else 1


if __name__ == "__main__":
    sys.exit(main())
