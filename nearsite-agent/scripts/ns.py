#!/usr/bin/env python3
"""One command line for every skill. JSON in (a file or stdin), JSON out.

    python3 scripts/ns.py live-status
    python3 scripts/ns.py shortlist   --claim claim.json --internal homes.json [--external ext.json]
    python3 scripts/ns.py message     --kind in_app|sona_text|sona_call|follow_up --claim c.json --home h.json
    python3 scripts/ns.py check-outreach --claim c.json --home h.json --message-file m.txt [--ctx ctx.json]
    python3 scripts/ns.py check-call  --claim c.json --home h.json [--ctx ctx.json]
    python3 scripts/ns.py quote       --claim c.json --home h.json
    python3 scripts/ns.py check-submit --claim c.json --home h.json [--ctx ctx.json]
    python3 scripts/ns.py nearsite-payloads --claim c.json --home h.json
    python3 scripts/ns.py email-option --claim c.json --home h.json --option 1
    python3 scripts/ns.py slack-card  --items items.json [--batch-id LABEL]
    python3 scripts/ns.py slack-post  --card card.json
    python3 scripts/ns.py issue-ticket --action nearsite_submit --claim c.json --home h.json
                                       (--approvals approvals.json | --batch-id B --batch-items card.json)
    python3 scripts/ns.py browser-plan --claim c.json --homes homes.json [--inventory inventory.json]
    python3 scripts/ns.py browser-spec --phase look [--claim c.json]
    python3 scripts/ns.py browser-spec --phase add_property|proposal --claim c.json --home h.json
                                       (--approvals approvals.json | --batch-id B --batch-items card.json)
    python3 scripts/ns.py browser-verify --spec spec.json --result result.json

One command writes to an outside service: slack-post, which posts the approval
card as the Nova Havens Claims app (only with slack_posts live; the bot token is
read from NEARSITE_SLACK_BOT_TOKEN and never printed). Post the card this way
only: a card posted through anyone's own Slack connection sends William's press
to that connection, and the approval handler never sees it. With the switches
on, issue-ticket and browser-spec read the approvals table.

slack-card: when the items hold full home records, the card is built from the
engine's own figures and the batch id is derived from them: it ends in a hash
of one digest per home. Keep the output. It is what --batch-items takes, and
the batch id it prints is the only one whose approval opens a live submit.
With summary lines and a batch id of your own the card still builds, for dry
runs; its approval opens nothing live.

issue-ticket re-runs the checker itself and refuses unless it passes; the agent
cannot hand it a pass. browser-spec does the same for a run that saves or
submits on Nearsite, and is the only place such a run is issued. When live,
both read the approval from the approvals table and require that this claim
and home, with the values they have now, are on the approved card.

What these two write (a ticket, a run record) opens nothing by itself. The
live gate builds the instruction again and checks the approval again at the
moment of the call; the ticket and the record only make a run single use. A
look has no record at all: the gate builds the look itself.
browser-plan orders the runs for a claim (homes first) and issues nothing.
browser-verify checks what a run returned.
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
from nearsite_core import approvals as A  # noqa: E402
from nearsite_core import browser_submit, checker, config, messages, payloads, pricing, scoring, slack_card, slack_post, templates, tickets  # noqa: E402

KEEP_CARD = ("Keep this output. A live submit needs it: pass the file as --batch-items and this batch id as --batch-id. "
             "The id covers exactly these homes with these values; change one and it needs a new card.")
FREE_CARD = ("This card was built from summary lines, so its batch id covers no exact values. It is for dry runs: "
             "its approval opens nothing live. For a live card, give full home records in the items.")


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


def _batch_digests(a):
    """The item digests of the approval card, read from what slack-card printed (--batch-items). None when there are none."""
    if not getattr(a, "batch_items", None):
        return None
    try:
        return A.digests_of(_j(a.batch_items))
    except (OSError, ValueError):
        return None


def _slack_card(a, cfg: dict) -> dict:
    """The approval card. From full home records: figures from the engine and a batch id derived from them."""
    items = _j(a.items)
    try:
        d = slack_card.derive(items, cfg, a.batch_id or "batch")
    except Exception as e:  # items in a shape derive cannot read: fall back to the plain card
        d = {"derived": False, "problems": [f"The items could not be read as full home records ({type(e).__name__})."]}
    if d["derived"]:
        return {**slack_card.build(d["batch_id"], d["card_items"], cfg), "derived": True, "items": d["items"], "note": KEEP_CARD}
    if not a.batch_id:
        return {"built": False, "derived": False,
                "problems": d["problems"] + ["Give full home records in --items, or a --batch-id of your own for a dry-run card."]}
    return {**slack_card.build(a.batch_id, items, cfg), "derived": False, "items": [], "note": FREE_CARD, "problems": d["problems"]}


def _issue_ticket(a, cfg: dict) -> dict:
    """One gate ticket, only when the checker passes here. Live: approvals from the table, for an approved card that covers this home."""
    c, h = _j(a.claim), _j(a.home)
    live = config.is_live("nearsite_writes", cfg) or config.is_live("email_send", cfg)
    if live:
        # Live: approvals come only from the agent_approvals table (written by the Slack
        # button handler), never from a file the agent could write.
        if not a.batch_id:
            return {"issued": False, "blockers": ["--batch-id is required in live mode"]}
        try:
            approvals = A.read(a.batch_id, cfg, seconds=15.0)
        except Exception as e:
            return {"issued": False, "blockers": [f"The approvals could not be read from the approvals table ({type(e).__name__}), so no ticket is issued."]}
        ctx = {"approvals": approvals, "batch": {"id": a.batch_id, "items": _batch_digests(a)}}
    else:
        approvals = _j(a.approvals) if a.approvals else {}
        ctx = {"approvals": approvals}
        if a.batch_items:
            ctx["batch"] = {"id": a.batch_id, "items": _batch_digests(a)}
    q = pricing.quote(c, h, cfg).to_dict()
    v = checker.check_submit(c, h, q, ctx, cfg)
    if not v.passed:
        return {"issued": False, "blockers": v.blockers}
    p = tickets.issue(a.action, c.get("nearsite_claim_id") or c.get("claim_ref"), [str(h.get("home_id"))],
                      True, approvals, cfg["approvals"]["ticket_ttl_minutes"], live=live, config_mark=config.fingerprint(cfg))
    return {"issued": True, "ticket": p.name}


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
            # A look has no record. The gate builds the look again from its own config and lets exactly that through.
            spec = browser_submit.look_spec(cfg, _j(a.claim) if a.claim else None)
            live, record = False, None
        else:
            if not a.claim or not a.home:
                return {**refused, "blockers": ["--claim and --home are required for a run that saves or submits"]}
            c, h = _j(a.claim), _j(a.home)
            digests = _batch_digests(a)
            inputs = browser_submit.run_inputs(c, h, a.batch_id, digests)
            blockers = []
            if c.get("source", "nearsite") != "nearsite":
                blockers.append("This is not a Nearsite claim, so nothing is entered on Nearsite for it.")
            live = config.is_live("nearsite_writes", cfg)
            if live:
                # Live: the same check the gate makes again at the moment of the call. The approval is read
                # from the agent_approvals table (written by the Slack button handler), never from a file,
                # and it must be for a card that covers this home with the values it has now.
                if not a.batch_id:
                    return {**refused, "blockers": ["--batch-id is required in live mode"]}
                blockers += browser_submit.recheck(inputs, cfg, seconds=15.0)
            else:
                approvals = _j(a.approvals) if a.approvals else {}
                warnings.append("Issued with the switches off: the gate will not let this run through. Issue it again once the switches are on.")
                try:
                    q = pricing.quote(c, h, cfg).to_dict()
                except (KeyError, TypeError, ValueError) as e:
                    return {**refused, "blockers": blockers + [f"No quote could be built for this home ({type(e).__name__}: {e})."]}
                ctx = {"approvals": approvals}
                if a.batch_items:
                    ctx["batch"] = {"id": a.batch_id, "items": digests}
                blockers += checker.check_submit(c, h, q, ctx, cfg).blockers
            try:
                spec = browser_submit.rebuild(phase, inputs, cfg)
            except browser_submit.SpecError as e:
                blockers += e.problems
            if blockers:
                return {**refused, "blockers": list(dict.fromkeys(blockers))}
            record = browser_submit.issue(spec, True, live, ttl, cfg=cfg, inputs=inputs)
    except (browser_submit.SpecError, PermissionError, ValueError) as e:
        return {**refused, "blockers": getattr(e, "problems", None) or [str(e)]}
    out = {"issued": True, "phase": phase, "writes": spec["writes"], "record": record.name if record else None, "live": live,
           "valid_for_minutes": ttl if record else None, "tool_input": browser_submit.tool_input(spec), "spec": spec}
    if spec["ticket_action"]:
        out["needs"] = {"ticket": spec["ticket_action"], "claim_id": spec["claim_id"], "home_id": spec["home_id"],
                        "batch_id": a.batch_id, "locks": ["live.master", "live.nearsite_writes", "NEARSITE_AGENT_LIVE=1"],
                        "note": "The gate builds this run again and checks the approval again when the call is made."}
    else:
        out["note"] = "A look has no record. The gate builds the look again from its own config and lets exactly that call through."
    if warnings:
        out["warnings"] = warnings
    return out


def _browser_verify(a, cfg: dict) -> dict:
    """Check what a run returned against its spec, and that the spec is one the gate would have let through."""
    spec = _j(a.spec)
    if isinstance(spec, dict) and isinstance(spec.get("spec"), dict):
        spec = spec["spec"]  # the whole browser-spec output was saved
    problems = browser_submit.verify_result(spec, _j(a.result))
    if isinstance(spec, dict) and spec.get("phase") == "look":
        if not any(s["digest"] == spec.get("digest") for s in browser_submit.look_candidates(cfg, {"goal": spec.get("goal")})):
            problems.insert(0, "This is not the look this config gives: it was not issued by browser-spec under this config, or it was changed.")
    elif isinstance(spec, dict) and spec.get("phase") in browser_submit.PHASES:
        status, _ = tickets.find_run(spec.get("digest"))
        if status in ("none", "bad"):
            problems.insert(0, "No record matches this spec: it was not issued by browser-spec, or it was changed.")
        elif status != "used":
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
              "--homes", "--inventory", "--spec", "--result", "--phase", "--batch-items", "--card"):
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
        out = _slack_card(a, cfg)
    elif a.cmd == "slack-post":
        out = slack_post.post_card(_j(a.card), cfg)
    elif a.cmd == "issue-ticket":
        out = _issue_ticket(a, cfg)
    elif a.cmd == "browser-plan":
        out = _browser_plan(a, cfg)
    elif a.cmd == "browser-spec":
        out = _browser_spec(a, cfg)
    elif a.cmd == "browser-verify":
        out = _browser_verify(a, cfg)
    else:
        ap.error(f"unknown command {a.cmd}")
        return 2
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
