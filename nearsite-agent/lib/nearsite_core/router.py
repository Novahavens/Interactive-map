"""Turns outside events into resumes of the right claim thread.

    map tick / X / Submit / send back   agent_inbox row          -> human_pick / submit_pressed / person_action
    map Send all (a person sent it)     agent_inbox row          -> person_action site_message_sent
    Slack Approve (approvers in config) agent_approvals rows     -> approvals, then submission_approvals rows
    Quo message from a landlord          webhook payload          -> landlord_message (STOP honoured at once)
    Nearsite feed / expiry               scheduled sweep          -> start / tick

Everything here is plumbing: the graph decides what each event means.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Callable, Iterable

from . import approvals as A
from . import harness as H
from . import runtime as R
from .runtime import Runtime, claim_key  # noqa: F401  (claim_key: the one id of a claim, kept here for callers)

INBOX_TYPES = set(H.INBOX_TYPES)


def _when(v) -> str | None:
    """The time a person acted (an ISO timestamp from the row), kept on the event as `acted_at` for the record.
    It is never the runtime's clock: expiry and every outward step are judged at the time the row is processed,
    so an action queued before a request expired can't send outreach after it (Vercel review, 1 Dec 2026).
    Anything that isn't a timestamp is ignored."""
    if not v:
        return None
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).isoformat()


def from_inbox(row: dict) -> tuple[str, dict]:
    """One agent_inbox row -> (claim key, event). Refuses anything the map may not send.

    The reading is the harness's own (harness.inbox_event), so the runtime takes exactly the rows the file and
    Supabase stores take: a tick or X, Submit, and a person's drop, send-back or `site_message_sent` (they sent
    a listing-site message with the map's Send all). Any other action is refused, and so is any other type."""
    return H.inbox_event(row)


def consume_inbox(rt: Runtime, rows: Iterable[dict], mark: Callable[[int, str | None], None],
                  now: datetime | None = None) -> dict:
    """Applies each unprocessed inbox row once, oldest first. `mark(id, error)` records it as done: a refused
    row gets the reason as its error and changes nothing. `now` is the processing time (the wall clock unless
    a caller or test fixes it). One implementation, in the runtime."""
    return R.consume_inbox(rt, rows, mark, now)


def on_approvals(rt: Runtime, batch: dict, rows: list[dict], cfg: dict, now: datetime | None = None) -> dict:
    """batch: {"batch_id", "claims": [claim keys]}. Resumes each claim with the approval state.
    Only rows from a configured approver with their configured Slack id count (approvals.from_rows)."""
    ap = A.from_rows(rows, batch["batch_id"], cfg)
    times = [w for w in (_when(r.get("pressed_at")) for r in rows) if w]
    ev = {"type": "approvals", "approvals": ap, "batch_id": batch["batch_id"]}
    if times:
        ev["acted_at"] = max(times)
    if now:
        ev["now"] = now.isoformat()
    out = {}
    for key in batch["claims"]:
        out[key] = rt.send(key, dict(ev))["stage"]
    return {"approvals": ap, "claims": out}


STOP_WORDS = {"stop", "stop all", "unsubscribe", "cancel", "end", "quit"}


def from_quo_message(payload: dict, find_home: Callable[[str], tuple[str, str] | None]) -> tuple[str, dict] | None:
    """Quo 'message.received' webhook -> landlord_message for the home whose landlord texted.
    `find_home(phone)` returns (claim key, home key) for an open outreach thread, or None.

    The message's own id goes along as `message_id`, so a webhook Quo sends again is applied once (the harness
    takes an event with its own id once)."""
    if payload.get("type") != "message.received":
        return None
    obj = (payload.get("data") or {}).get("object") or {}
    phone, text = obj.get("from"), str(obj.get("text") or obj.get("body") or "")
    hit = find_home(phone) if phone else None
    if not hit:
        return None
    key, home = hit
    ev = {"type": "landlord_message", "home": home, "text": text, "at": obj.get("createdAt")}
    if obj.get("id") not in (None, ""):
        ev["message_id"] = str(obj["id"])
    if text.strip().lower() in STOP_WORDS:
        ev["stop"] = True
    return key, ev


def sweep(rt: Runtime, open_claims: Iterable[str], now: datetime | None = None) -> dict:
    return rt.sweep(list(open_claims), now or datetime.now(timezone.utc))


def pg_projector(conn) -> Callable[[str, dict], None]:
    """Writes each claim's projection to agent_state under the claim's one id ('<source>:<ref>'), which the map
    reads (map_agent_state for the claim's panel, map_agent_cockpit for the cockpit)."""
    def project(key: str, proj: dict) -> None:
        with conn.cursor() as cur:
            cur.execute("""insert into agent_state (claim_id, stage, state, graph_version, updated_at)
                           values (%s, %s, %s, %s, now())
                           on conflict (claim_id) do update set stage = excluded.stage, state = excluded.state,
                             graph_version = excluded.graph_version, updated_at = now()""",
                        (key, proj["stage"], json.dumps(proj), proj["graph_version"]))
        conn.commit()
    return project
