"""Gate tickets and run records: what makes a final submit single use.

A ticket is written after the checker passes AND (for Nearsite) every approver
in config approvals.nearsite_required has approved. The hook consumes one
ticket per final submit click, automated-browser write run, or email send.
No ticket, expired ticket, or a ticket for another action means the hook
blocks the tool call.

A run record is written by `ns.py browser-spec` for an automated-browser run
that saves or submits on Nearsite (lib/nearsite_core/browser_submit.py). It
holds the digest of the instruction and what the run was issued for: the
claim, the home and the approval batch. The hook finds it by the digest of
the call, and spends it when the call is let through.

Neither is the authority. A file on this machine can be written by anything
that runs on this machine, and the signature has no secret (none is possible:
whatever ns.py can read, a script can read). So the live gate does not take a
record's word for anything:
  - a look has no record at all: the gate rebuilds the look itself;
  - for a run that saves or submits, the gate rebuilds the instruction from the
    claim and home in the record, re-runs the checker, and reads the approval
    from the approvals table itself. A record made by hand opens nothing
    unless the checker really passes and the approver really approved.
What records and tickets do is make a run single use: each is spent once, and
the marker of a spent one cannot be made twice. The signature catches a file
damaged or edited by mistake; it is a guardrail, as is the folder protection
in the hook.

A ticket also says how it was made: whether approvals were read from the
approvals table ("live") and under which config ("config", see
config.fingerprint). One made from an approvals file while the switches were
off, or under another config, is not taken.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

STATE_DIR = Path(os.environ.get("NEARSITE_AGENT_STATE") or Path.home() / ".nearsite-agent" / "tickets")
ACTIONS = ("nearsite_submit", "nearsite_add_property", "email_send")

# Automated-browser run records: <state folder>/run-specs/<digest>.json
RUN_DIR_NAME = "run-specs"
# phase -> the ticket action a run of that phase spends (None: the run only reads, and has no record)
RUN_PHASES = {"look": None, "add_property": "nearsite_add_property", "proposal": "nearsite_submit"}
_DIGEST = re.compile(r"[0-9a-f]{64}")


def _sig(d: dict) -> str:
    core = {k: d[k] for k in sorted(d) if k != "sig"}
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()[:16]


def _marker(p: Path) -> Path:
    """Sits next to a used ticket or record. Creating it is the one step that cannot happen twice."""
    return p.with_name(p.name + ".used")


def _spend(p: Path) -> bool:
    """Mark a ticket or record used. True for the one caller that spent it, False for anyone after.

    Two hook processes can look at the same file at the same moment; only one may win, so the
    marker is created with O_EXCL (the file system refuses the second one).
    """
    try:
        fd = os.open(str(_marker(p)), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w") as f:
        f.write(str(time.time()))
    d = json.loads(p.read_text())
    d["used"] = True
    d["used_at"] = time.time()
    d["sig"] = _sig(d)  # re-signed, so setting "used" back by hand breaks the signature
    p.write_text(json.dumps(d, indent=1))
    return True


def issue(action: str, claim_id: str, home_ids: list[str], checker_passed: bool, approvals: dict,
          ttl_minutes: int, state_dir: Path | None = None, live: bool | None = None,
          config_mark: str | None = None) -> Path:
    """Write one ticket. `ns.py issue-ticket` also marks it:

    live         whether the approvals were read from the approvals table (true) or from a file while
                 the switches were off (false). A ticket marked false opens nothing, ever.
    config_mark  config.fingerprint() of the config the checker ran under. The gate takes a marked
                 ticket only when the mark equals its own config's.
    """
    if action not in ACTIONS:
        raise ValueError(f"unknown action {action}")
    if not checker_passed:
        raise PermissionError("checker did not pass; no ticket")
    d = {
        "action": action,
        "claim_id": str(claim_id),
        "home_ids": [str(h) for h in home_ids],
        "approvals": approvals,
        "issued_at": time.time(),
        "expires_at": time.time() + ttl_minutes * 60,
        "used": False,
    }
    if live is not None:
        d["live"] = bool(live)
    if config_mark is not None:
        d["config"] = str(config_mark)
    d["sig"] = _sig(d)
    sd = state_dir or STATE_DIR
    sd.mkdir(parents=True, exist_ok=True)
    stem = f"{action}-{re.sub(r'[^A-Za-z0-9_.-]', '_', str(claim_id))}-{int(d['issued_at'])}"
    p, n = sd / f"{stem}.json", 1
    while p.exists():  # two tickets for one claim in the same second each keep their own file
        n += 1
        p = sd / f"{stem}-{n}.json"
    p.write_text(json.dumps(d, indent=1))
    return p


def find_valid(action: str, state_dir: Path | None = None, claim_id: str | None = None,
               home_id: str | None = None, config_mark: str | None = None) -> Path | None:
    """The oldest unused, unexpired, untouched ticket for this action.

    With claim_id and home_id, only a ticket issued for that claim and that home counts.
    A ticket marked as issued while the switches were off never counts. With config_mark, a ticket
    that carries the mark of another config does not count.
    """
    sd = state_dir or STATE_DIR
    if not sd.exists():
        return None
    now = time.time()
    for p in sorted(sd.glob(f"{action}-*.json")):
        try:
            d = json.loads(p.read_text())
        except Exception:
            continue
        if not isinstance(d, dict) or d.get("action") != action:
            continue
        if d.get("used") or _marker(p).exists() or d.get("expires_at", 0) < now or d.get("sig") != _sig(d):
            continue
        if "live" in d and d["live"] is not True:
            continue
        if config_mark is not None and "config" in d and d["config"] != config_mark:
            continue
        if claim_id is not None and str(d.get("claim_id")) != str(claim_id):
            continue
        if home_id is not None and str(home_id) not in [str(h) for h in d.get("home_ids") or []]:
            continue
        return p
    return None


def consume(p: Path) -> bool:
    """Spend a ticket. True when this call spent it; False when it was already spent."""
    return _spend(p)


# ---------------------------------------------------------------- run records
def run_dir(state_dir: Path | None = None) -> Path:
    return (state_dir or STATE_DIR) / RUN_DIR_NAME


def run_path(digest: str, state_dir: Path | None = None) -> Path:
    if not _DIGEST.fullmatch(str(digest or "")):
        raise ValueError("a run digest is 64 hex characters")
    return run_dir(state_dir) / f"{digest}.json"


def find_run(digest: str, state_dir: Path | None = None) -> tuple[str, dict | None]:
    """Look up the record of a run that saves or submits. Returns (status, record).

    status: "none"    no record for this digest (a look never has one, and a record that says "look" is not one)
            "bad"     the file is damaged or was changed by hand
            "used"    already let through once
            "expired" too old
            "ok"      readable, in date and unused

    "ok" says the file is whole, nothing more: the live gate still rebuilds and re-checks the run itself.
    """
    try:
        p = run_path(digest, state_dir)
    except ValueError:
        return "none", None
    if not p.exists():
        return "none", None
    try:
        d = json.loads(p.read_text())
    except Exception:
        return "bad", None
    if not isinstance(d, dict) or d.get("sig") != _sig(d):
        return "bad", None
    if d.get("kind") != "run_spec" or d.get("digest") != digest or d.get("phase") not in RUN_PHASES:
        return "bad", None
    if RUN_PHASES[d["phase"]] is None:
        return "none", None
    if d.get("action") != RUN_PHASES[d["phase"]]:
        return "bad", None
    if d.get("used") or _marker(p).exists():
        return "used", d
    if not isinstance(d.get("expires_at"), (int, float)) or d["expires_at"] < time.time():
        return "expired", d
    return "ok", d


def issue_run(digest: str, phase: str, claim_id: str | None, home_id: str | None, checker_passed: bool,
              live: bool, ttl_minutes: int, state_dir: Path | None = None, config_mark: str | None = None,
              inputs: dict | None = None) -> Path:
    """Write the record for one issued run that saves or submits. A look has no record.

    `inputs` is what the run was issued for: {"claim", "home", "batch_id", "batch_items"}. The live
    gate rebuilds the instruction from it and re-checks it, so a record without it opens nothing.
    A run can be issued only once: after the gate has let it through, the same instruction is
    refused until a person has looked at Nearsite and removed the used record by hand. That is
    what stops a retry from submitting twice.
    `live` and `config_mark` say how the record was made (approvals read from the table or from a
    file, and under which config). They are kept for the audit trail; the gate decides nothing by them.
    """
    if phase not in RUN_PHASES:
        raise ValueError(f"unknown phase {phase}")
    if RUN_PHASES[phase] is None:
        raise ValueError("a look has no record: the live gate rebuilds a look itself")
    p = run_path(digest, state_dir)
    if not checker_passed:
        raise PermissionError("checker did not pass; no run spec")
    if not claim_id or not home_id:
        raise ValueError("a run that saves or submits needs its claim and its home")
    if _marker(p).exists() or find_run(digest, state_dir)[0] == "used":
        raise PermissionError("this exact run was already let through once; a person must check Nearsite before it can run again")
    now = time.time()
    d = {
        "kind": "run_spec",
        "digest": digest,
        "phase": phase,
        "action": RUN_PHASES[phase],
        "claim_id": str(claim_id),
        "home_id": str(home_id),
        "inputs": json.loads(json.dumps(inputs, default=str)) if isinstance(inputs, dict) else None,
        "live": bool(live),
        "config": None if config_mark is None else str(config_mark),
        "issued_at": now,
        "expires_at": now + ttl_minutes * 60,
        "used": False,
    }
    d["sig"] = _sig(d)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1))
    try:
        os.chmod(p, 0o600)  # the record holds the claim and the home: for this user only
    except OSError:
        pass
    return p


def consume_run(digest: str, state_dir: Path | None = None) -> bool:
    """Spend the record of a save or submit run. True only for the one call that spent it."""
    status, _ = find_run(digest, state_dir)
    if status != "ok":
        return False
    return _spend(run_path(digest, state_dir))
