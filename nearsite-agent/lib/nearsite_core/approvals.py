"""Who approves Nearsite submits, and reading their presses for a batch.

The approvers are data: config approvals.nearsite_required lists them and
approvals.people gives each a name and Slack id (real values in the private
overlay). Nothing else in the agent names a person; it asks this module.

Rows come from public.agent_approvals, which only the Slack button handler
(handlers/slack-approvals) writes. A row only counts when its person is in
the required list and its Slack user is the one configured for that person,
so a press from anyone else, or a row written any other way, is ignored.
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request


def required(cfg: dict) -> list[str]:
    """The people who must press Approve before a Nearsite submit (config approvals.nearsite_required)."""
    return [str(p) for p in (cfg.get("approvals", {}).get("nearsite_required") or [])]


def name(person: str, cfg: dict) -> str:
    return str((cfg.get("approvals", {}).get("people", {}).get(person) or {}).get("name") or person)


def names(cfg: dict, people: list[str] | None = None) -> str:
    """Display names joined for a sentence: "A", "A and B", "A, B and C". Defaults to the required list."""
    ns = [name(p, cfg) for p in (required(cfg) if people is None else people)]
    if len(ns) < 2:
        return ns[0] if ns else "nobody"
    return ", ".join(ns[:-1]) + " and " + ns[-1]


def setup_problems(cfg: dict) -> list[str]:
    """Fails closed: no approver configured, or one without a Slack id, means no Nearsite submit."""
    need = required(cfg)
    if not need:
        return ["No approvers are set (config approvals.nearsite_required), so nothing can be submitted on Nearsite."]
    people = cfg.get("approvals", {}).get("people", {})
    return [f"Approver '{p}' has no Slack id in config approvals.people, so their approval can't be read."
            for p in need if not (people.get(p) or {}).get("slack_user")]


def from_rows(rows: list[dict], batch_id: str, cfg: dict) -> dict:
    people, need = cfg["approvals"]["people"], required(cfg)
    latest: dict[str, str] = {}
    for r in sorted(rows, key=lambda r: str(r.get("pressed_at") or "")):
        p = r.get("person")
        if r.get("batch_id") != batch_id or p not in need or p not in people:
            continue
        if r.get("slack_user") != people[p].get("slack_user"):
            continue
        latest[p] = "approved" if r.get("action") == "approve" else str(r.get("action"))
    return {p: latest.get(p, "waiting") for p in need}


def fetch(batch_id: str, cfg: dict) -> list[dict]:
    """Read-only GET from Supabase REST. Needs SUPABASE_URL and SUPABASE_READ_KEY."""
    base, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_READ_KEY")
    if not base or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_READ_KEY are needed to read approvals")
    url = f"{base}/rest/v1/agent_approvals?batch_id=eq.{urllib.parse.quote(batch_id)}&order=pressed_at.asc"
    req = urllib.request.Request(url, headers={"apikey": key, "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())
