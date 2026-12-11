"""The claim's comms log: one row per thing that was said or done, and who works the claim.

Two tables (migrations/003_comms_and_assignments.sql, NOT applied), both read by the map's cockpit:

    agent_comms         append-only, one row per event, idempotent on `key`
    agent_assignments   one row per claim: where it came from and who works it

This module only builds and checks rows. It writes nothing and decides nothing: the harness says what
happened (harness.py), and the stores write the rows (LocalStore, SupabaseStore, the runtime's Outbox).

    key(claim, home, what, occurrence)   the idempotency key: the same event always gets the same key
    row(...)                             one checked agent_comms row
    validate(row)                        raises BadRow on anything the table would refuse or the map misread
    assignment(...)                      one checked agent_assignments row
    clip(text) / one_line(text)          cut a message text or a summary to what a row may hold

A bad row raises. It is never written, and never quietly repaired here.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

CHANNELS = ("quo_text", "sona_call", "site_message", "lookup", "note", "approval", "submit", "system")
DIRECTIONS = ("in", "out", "none")
MAX_BODY = 4000        # the table's limit for a message text
MAX_SUMMARY = 240      # one line the cockpit shows whole
MAX_ACTOR = 80         # a person's name, as the map's search switch allows
MAX_ID = 200           # claim ids and home keys
AGENT = "agent"
LANDLORD = "landlord"

COLUMNS = ("key", "at", "claim_id", "home_key", "channel", "direction", "actor", "summary", "body")
ASSIGNMENT_COLUMNS = ("claim_id", "source", "searcher", "assigned_at", "updated_at")
# One line each on purpose: tests/db/comms.test.mjs runs exactly these statements on the migration's tables.
INSERT_SQL = "insert into public.agent_comms (key, at, claim_id, home_key, channel, direction, actor, summary, body) values (%s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict (key) do nothing"
ASSIGN_SQL = "insert into public.agent_assignments (claim_id, source, searcher, assigned_at, updated_at) values (%s, %s, %s, %s, %s) on conflict (claim_id) do update set source = excluded.source, searcher = excluded.searcher, assigned_at = excluded.assigned_at, updated_at = excluded.updated_at"


class BadRow(ValueError):
    """A row the log must not take."""


def _text(v, name: str, limit: int, optional: bool = False) -> str | None:
    if v is None and optional:
        return None
    if not isinstance(v, str) or not v.strip():
        raise BadRow(f"{name} must be text and not empty")
    if len(v) > limit:
        raise BadRow(f"{name} is longer than {limit} characters")
    if any(ord(ch) < 32 for ch in v):
        raise BadRow(f"{name} must be one line")
    return v


def _claim_id(v) -> str:
    v = _text(v, "claim_id", MAX_ID)
    source, _, ref = v.partition(":")
    if not source or not ref:
        raise BadRow("claim_id must read '<source>:<ref>', the way agent_state keeps it")
    return v


def _when(v, name: str, optional: bool = False) -> str | None:
    """A time with a zone, as UTC ISO text. A time with no zone is refused: the log is read across zones."""
    if v is None and optional:
        return None
    if isinstance(v, datetime):
        t = v
    elif isinstance(v, str) and v.strip():
        try:
            t = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
        except ValueError:
            raise BadRow(f"{name} is not a time") from None
    else:
        raise BadRow(f"{name} must be a time")
    if t.tzinfo is None:
        raise BadRow(f"{name} has no time zone")
    return t.astimezone(timezone.utc).isoformat()


def key(claim_id: str, home_key: str | None, what: str, occurrence) -> str:
    """The idempotency key of one event: '<what>:<32 hex>'.

    `what` names the kind of event and `occurrence` is whatever makes this one this one (the event's own
    fields, a work id, the number of a move). The same four values always give the same key, so writing the
    row again changes nothing. Nothing about the moment of writing may go in."""
    if not isinstance(what, str) or not what or not all(ch.isalnum() or ch == "_" for ch in what):
        raise BadRow("what must be a short name (letters, digits, _)")
    canon = json.dumps([claim_id, home_key, what, occurrence], sort_keys=True, separators=(",", ":"), default=str)
    return f"{what}:{hashlib.sha256(canon.encode()).hexdigest()[:32]}"


def validate(row: dict) -> dict:
    """Checks one agent_comms row and returns it with its time as UTC ISO text. Raises BadRow."""
    if not isinstance(row, dict):
        raise BadRow("a comms row is a dict")
    extra, missing = sorted(set(row) - set(COLUMNS)), [c for c in COLUMNS if c not in row]
    if extra or missing:
        raise BadRow(f"wrong columns (unknown: {extra}, missing: {missing})")
    if row["channel"] not in CHANNELS:
        raise BadRow(f"channel must be one of {', '.join(CHANNELS)}")
    if row["direction"] not in DIRECTIONS:
        raise BadRow(f"direction must be one of {', '.join(DIRECTIONS)}")
    body = row["body"]
    if body is not None:
        if not isinstance(body, str) or not body:
            raise BadRow("body must be the message text, or None when there is none")
        if len(body) > MAX_BODY:
            raise BadRow(f"body is longer than {MAX_BODY} characters")
        if "\x00" in body:
            raise BadRow("body holds a character the table can't keep")
    return {
        "key": _text(row["key"], "key", MAX_ID),
        "at": _when(row["at"], "at"),
        "claim_id": _claim_id(row["claim_id"]),
        "home_key": _text(row["home_key"], "home_key", MAX_ID, optional=True),
        "channel": row["channel"],
        "direction": row["direction"],
        "actor": _text(row["actor"], "actor", MAX_ACTOR),
        "summary": _text(row["summary"], "summary", MAX_SUMMARY),
        "body": body,
    }


def row(*, claim_id: str, what: str, occurrence, at, channel: str, direction: str, actor: str, summary: str,
        home_key: str | None = None, body: str | None = None) -> dict:
    """Builds one checked agent_comms row. `what` and `occurrence` make its key (see key())."""
    return validate({"key": key(claim_id, home_key, what, occurrence), "at": at, "claim_id": claim_id, "home_key": home_key,
                     "channel": channel, "direction": direction, "actor": actor, "summary": summary, "body": body})


def values(r: dict) -> tuple:
    """A checked row as the parameters of INSERT_SQL."""
    r = validate(r)
    return tuple(r[c] for c in COLUMNS)


def assignment(*, claim_id: str, source: str, searcher: str | None, assigned_at, updated_at) -> dict:
    """One checked agent_assignments row. A claim with no searcher has no assigned_at."""
    out = {"claim_id": _claim_id(claim_id), "source": _text(source, "source", MAX_ACTOR),
           "searcher": _text(searcher, "searcher", MAX_ACTOR, optional=True),
           "assigned_at": _when(assigned_at, "assigned_at", optional=True), "updated_at": _when(updated_at, "updated_at")}
    if (out["searcher"] is None) != (out["assigned_at"] is None):
        raise BadRow("assigned_at goes with a searcher: both, or neither")
    return out


def validate_assignment(r: dict) -> dict:
    if not isinstance(r, dict) or set(r) != set(ASSIGNMENT_COLUMNS):
        raise BadRow("an assignment row has exactly: " + ", ".join(ASSIGNMENT_COLUMNS))
    return assignment(**r)


def assignment_values(r: dict) -> tuple:
    """A checked assignment as the parameters of ASSIGN_SQL."""
    r = validate_assignment(r)
    return tuple(r[c] for c in ASSIGNMENT_COLUMNS)


def clip(text, limit: int = MAX_BODY) -> str | None:
    """A message text cut to what a row may hold; None when there is no text."""
    t = "" if text is None else str(text).replace("\x00", "")
    if not t.strip():
        return None
    return t if len(t) <= limit else t[:limit - 1] + "…"


def one_line(text, limit: int = MAX_SUMMARY) -> str:
    """Any text as one line of at most `limit` characters (for a summary or a name)."""
    t = " ".join("".join(ch if ord(ch) >= 32 else " " for ch in str(text)).split())
    return t if len(t) <= limit else t[:limit - 1] + "…"
