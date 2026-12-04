#!/usr/bin/env python3
"""One command line for every skill. JSON in (a file or stdin), JSON out. No network.

    python3 scripts/ns.py live-status
    python3 scripts/ns.py shortlist   --claim claim.json --internal homes.json [--external ext.json]
    python3 scripts/ns.py message     --kind in_app|sona_text|sona_call|follow_up --claim c.json --home h.json
    python3 scripts/ns.py check-outreach --claim c.json --home h.json --message-file m.txt [--ctx ctx.json]
    python3 scripts/ns.py check-call  --claim c.json --home h.json [--ctx ctx.json]
    python3 scripts/ns.py quote       --claim c.json --home h.json
    python3 scripts/ns.py check-submit --claim c.json --home h.json [--ctx ctx.json]
    python3 scripts/ns.py nearsite-payloads --claim c.json --home h.json
    python3 scripts/ns.py email-option --claim c.json --home h.json --option 1
    python3 scripts/ns.py slack-card  --batch-id B --items items.json
    python3 scripts/ns.py issue-ticket --action nearsite_submit --claim c.json --home h.json --approvals approvals.json
    python3 scripts/ns.py browser-plan --claim c.json --homes homes.json [--inventory inventory.json]
    python3 scripts/ns.py browser-spec --phase look [--claim c.json]
    python3 scripts/ns.py browser-spec --phase add_property|proposal --claim c.json --home h.json [--approvals approvals.json | --batch-id B]
    python3 scripts/ns.py browser-verify --spec spec.json --result result.json

issue-ticket re-runs the checker itself and refuses unless it passes; the agent
cannot hand it a pass. browser-spec does the same for a run that saves or
submits on Nearsite, and is the only place a run spec is issued: it signs a
record of the spec's digest, and the live gate lets an automated browser reach
Nearsite only with that record. browser-plan orders the runs for a claim (homes
first) and issues nothing. browser-verify checks what a run returned.
Each command prints JSON; exit code 0 means it ran, and "passed" or "issued"
inside says whether a check passed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
from nearsite_core import browser_submit, checker, config, messages, payloads, pricing, scoring, slack_card, templates, tickets  # noqa: E402


def _j(path):
    if path in (None, "-"):
        return json.load(sys.stdin)
    return json.loads(Path(path).read_text())


def _ctx(a):
    ctx = _j(a.ctx) if getattr(a, "ctx", None) else {}
    if "landlord_local_time" in ctx and isinstance(ctx["landlord_local_time"], str):
        from datetime import time
        ctx["landlord_local_time"] = time.fromisoformat(ctx["landlord_local_time"])
    if "now" in ctx and isinstance(ctx["now"], str):
        from datetime import datetime
        ctx["now"] = datetime.fromisoformat(ctx["now"])
    return ctx


def _browser_plan(a, cfg: dict) -> dict:
    """The order of automated-browser runs for a claim: homes first, then proposals. Issues nothing."""
    homes = _j(a.homes) if a.homes else ([_j(a.home)] if a.home else [])
    try:
        runs = browser_submit.plan(_j(a.claim), homes, _j(a.inventory) if a.inventory else [], cfg)
    except browser_submit.SpecError as e:
        return {"planned": False, "problems": e.problems}
    return {"planned": True, "max_at_once": config.browser_max_concurrent(cfg),
            "note": "A plan issues nothing. Issue each run with browser-spec when its turn comes, and verify it before the runs that come after it.",
            "runs": [{"step": r["step"], "wave": r["wave"], "after": r["after"], "phase": r["phase"], "writes": r["writes"],
                      "home_id": r["home_id"], "property_name": r["expected"].get("property_name"),
                      "ticket_action": r["ticket_action"], "digest": r["digest"]} for r in runs]}


def _browser_spec(a, cfg: dict) -> dict:
    """Issue one run spec. A run that saves or submits is refused unless the checker passes, as issue-ticket is."""
    phase = a.phase
    if phase not in browser_submit.PHASES:
        return {"issued": False, "blockers": [f"--phase must be one of: {', '.join(browser_submit.PHASES)}"]}
    ttl = cfg["approvals"]["ticket_ttl_minutes"]
    placeholder = config.browser_profile_is_placeholder(cfg)
    warnings = ["Config nearsite.browser_profile_id is still the placeholder, so this run would not be signed in."] if placeholder else []
    refused = {"issued": False, "phase": phase}
    try:
        if phase == "look":
            spec = browser_submit.look_spec(cfg, _j(a.claim) if a.claim else None)
            live, record = False, browser_submit.issue(spec, False, False, ttl, cfg=cfg)
        else:
            if not a.claim or not a.home:
                return {**refused, "blockers": ["--claim and --home are required for a run that saves or submits"]}
            c, h = _j(a.claim), _j(a.home)
            blockers = []
            if c.get("source", "nearsite") != "nearsite":
                blockers.append("This is not a Nearsite claim, so nothing is entered on Nearsite for it.")
            live = config.is_live("nearsite_writes", cfg)
            if live:
                # Live: approvals come only from the agent_approvals table (written by the Slack
                # button handler), never from a file the agent could write.
                if not a.batch_id:
                    return {**refused, "blockers": ["--batch-id is required in live mode"]}
                from nearsite_core import approvals as A
                try:
                    approvals = A.from_rows(A.fetch(a.batch_id, cfg), a.batch_id, cfg)
                except Exception as e:
                    return {**refused, "blockers": [f"The approvals could not be read ({type(e).__name__}), so nothing is issued."]}
                if placeholder:
                    blockers.append("Config nearsite.browser_profile_id is still the placeholder. Set the saved sign-in profile in the private overlay first.")
            else:
                approvals = _j(a.approvals) if a.approvals else {}
                warnings.append("Issued with the switches off: the gate will not let this run through. Issue it again once the switches are on.")
            try:
                q = pricing.quote(c, h, cfg).to_dict()
            except (KeyError, TypeError, ValueError) as e:
                return {**refused, "blockers": blockers + [f"No quote could be built for this home ({type(e).__name__}: {e})."]}
            blockers += checker.check_submit(c, h, q, {"approvals": approvals}, cfg).blockers
            try:
                spec = browser_submit.add_property_spec(h, cfg, c) if phase == "add_property" else browser_submit.proposal_spec(c, h, q, cfg)
            except browser_submit.SpecError as e:
                blockers += e.problems
            if blockers:
                return {**refused, "blockers": blockers}
            record = browser_submit.issue(spec, True, live, ttl, cfg=cfg)
    except (browser_submit.SpecError, PermissionError, ValueError) as e:
        return {**refused, "blockers": getattr(e, "problems", None) or [str(e)]}
    out = {"issued": True, "phase": phase, "writes": spec["writes"], "record": record.name, "live": live,
           "valid_for_minutes": ttl, "tool_input": browser_submit.tool_input(spec), "spec": spec}
    if spec["ticket_action"]:
        out["needs"] = {"ticket": spec["ticket_action"], "claim_id": spec["claim_id"], "home_id": spec["home_id"],
                        "locks": ["live.master", "live.nearsite_writes", "NEARSITE_AGENT_LIVE=1"]}
    if warnings:
        out["warnings"] = warnings
    return out


def _browser_verify(a) -> dict:
    """Check what a run returned against its spec, and that the spec is one the gate knows."""
    spec = _j(a.spec)
    if isinstance(spec, dict) and isinstance(spec.get("spec"), dict):
        spec = spec["spec"]  # the whole browser-spec output was saved
    problems = browser_submit.verify_result(spec, _j(a.result))
    if isinstance(spec, dict) and spec.get("phase") in browser_submit.PHASES:
        status, _ = tickets.find_run(spec.get("digest"))
        if status in ("none", "bad"):
            problems.insert(0, "No signed record matches this spec: it was not issued by browser-spec, or it was changed.")
        elif spec.get("writes") != "none" and status != "used":
            problems.insert(0, "The gate has not let this run through, so this result cannot come from it.")
    phase = spec.get("phase") if isinstance(spec, dict) else None
    if problems:
        nxt = "Do not run it again. Mark the home as needing a person and report these problems."
    else:
        nxt = {"look": "Compare what the look read with skills/nearsite-submit/references/forms.md and report every difference.",
               "add_property": "The property is saved. Its proposal run may be issued now.",
               "proposal": "The proposal is submitted. Record the home as submitted."}.get(phase, "")
    return {"passed": not problems, "phase": phase, "claim_id": spec.get("claim_id") if isinstance(spec, dict) else None,
            "home_id": spec.get("home_id") if isinstance(spec, dict) else None, "problems": problems, "next": nxt}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd")
    for f in ("--claim", "--home", "--internal", "--external", "--ctx", "--message-file", "--items", "--approvals",
              "--homes", "--inventory", "--spec", "--result", "--phase"):
        ap.add_argument(f)
    ap.add_argument("--kind", default="in_app")
    ap.add_argument("--option", type=int, default=1)
    ap.add_argument("--batch-id")
    ap.add_argument("--action")
    a = ap.parse_args()
    cfg = config.load()
    out: object

    if a.cmd == "live-status":
        out = {"live": cfg["live"], "env_lock": __import__("os").environ.get("NEARSITE_AGENT_LIVE") == "1",
               "effective": config.live_report(cfg)}
    elif a.cmd == "shortlist":
        r = scoring.shortlist(_j(a.claim), _j(a.internal), _j(a.external) if a.external else [], cfg)
        out = {**r, "homes": [h.to_dict() | {"tick": not h.blockers} for h in r["homes"]]}
    elif a.cmd == "message":
        fn = {"in_app": messages.in_app_draft, "sona_text": messages.sona_text_task,
              "sona_call": messages.sona_call_task, "follow_up": messages.follow_up}[a.kind]
        out = {"kind": a.kind, "text": fn(_j(a.claim), _j(a.home) if a.home else {}, cfg)}
    elif a.cmd == "check-outreach":
        out = checker.check_outreach(_j(a.claim), _j(a.home), Path(a.message_file).read_text(), _ctx(a), cfg).to_dict()
    elif a.cmd == "check-call":
        out = checker.check_call(_j(a.claim), _j(a.home), _ctx(a), cfg).to_dict()
    elif a.cmd == "quote":
        out = pricing.quote(_j(a.claim), _j(a.home), cfg).to_dict()
    elif a.cmd == "check-submit":
        c, h = _j(a.claim), _j(a.home)
        q = pricing.quote(c, h, cfg).to_dict()
        out = {"quote": q, **checker.check_submit(c, h, q, _ctx(a), cfg).to_dict()}
    elif a.cmd == "nearsite-payloads":
        c, h = _j(a.claim), _j(a.home)
        q = pricing.quote(c, h, cfg).to_dict()
        out = {"add_property": payloads.add_property(h, cfg), "proposal": payloads.proposal(c, h, q, cfg)}
    elif a.cmd == "email-option":
        c, h = _j(a.claim), _j(a.home)
        q = pricing.quote({**c, "source": c.get("source", "email")}, h, cfg).to_dict()
        out = templates.fill(a.option, c, h, q, cfg)
    elif a.cmd == "slack-card":
        out = slack_card.build(a.batch_id, _j(a.items), cfg)
    elif a.cmd == "issue-ticket":
        c, h = _j(a.claim), _j(a.home)
        live = config.is_live("nearsite_writes", cfg) or config.is_live("email_send", cfg)
        if live:
            # Live: approvals come only from the agent_approvals table (written by the Slack
            # button handler), never from a file the agent could write.
            if not a.batch_id:
                print(json.dumps({"issued": False, "blockers": ["--batch-id is required in live mode"]}))
                return 0
            from nearsite_core import approvals as A
            approvals = A.from_rows(A.fetch(a.batch_id, cfg), a.batch_id, cfg)
        else:
            approvals = _j(a.approvals) if a.approvals else {}
        q = pricing.quote(c, h, cfg).to_dict()
        v = checker.check_submit(c, h, q, {"approvals": approvals}, cfg)
        if not v.passed:
            out = {"issued": False, "blockers": v.blockers}
        else:
            p = tickets.issue(a.action, c.get("nearsite_claim_id") or c.get("claim_ref"), [str(h.get("home_id"))],
                              True, approvals, cfg["approvals"]["ticket_ttl_minutes"],
                              live=live, config_mark=config.fingerprint(cfg))
            out = {"issued": True, "ticket": p.name}
    elif a.cmd == "browser-plan":
        out = _browser_plan(a, cfg)
    elif a.cmd == "browser-spec":
        out = _browser_spec(a, cfg)
    elif a.cmd == "browser-verify":
        out = _browser_verify(a)
    else:
        ap.error(f"unknown command {a.cmd}")
        return 2
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
