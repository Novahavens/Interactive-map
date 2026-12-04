"""Who approves Nearsite submits, reading their presses for a batch, and what one approval covers.

The approvers are data: config approvals.nearsite_required lists them and
approvals.people gives each a name and Slack id (real values in the private
overlay). Nothing else in the agent names a person; it asks this module.

Rows come from public.agent_approvals, which only the Slack button handler
(handlers/slack-approvals) writes. A row only counts when its person is in
the required list and its Slack user is the one configured for that person,
so a press from anyone else, or a row written any other way, is ignored.

What an approval covers. A press is stored under a batch id, and a batch id
alone says nothing about what was on the card. So the batch id made by
`ns.py slack-card` is derived from the card: each home on it gets a digest of
what the approver sees and what will be entered on Nearsite for it
(item_digest: the claim, the home, the property name, the rent per day, the
deposit, the fees, the dates, and whether the checker passed it), and the
batch id ends in a hash of those digests (batch_id_for). Before a live submit
the same digest is computed again from the claim and home in hand; it must be
on the batch's list, and the list must hash to the batch id (batch_problems).
Change a price or a home after the card was made and the approval no longer
covers it. A batch id of any other shape still works for dry runs, where
nothing is sent.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from . import payloads as P
from . import pricing

TEST_ALLOW_HTTP = "NEARSITE_TEST_ALLOW_HTTP"
ITEM_DIGEST = re.compile(r"[0-9a-f]{64}")
BATCH_HASH_CHARS = 40   # how much of the hash a batch id ends in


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


def pressed_time(row: dict) -> float | None:
    """When a row was pressed, as seconds since 1970. None when the row does not say, or not in a form we can read."""
    raw = str(row.get("pressed_at") or "").strip()
    if not raw:
        return None
    try:
        when = datetime.fromisoformat(raw.replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None
    return (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp()


def from_rows(rows: list[dict], batch_id: str, cfg: dict, after: float | None = None) -> dict:
    """{person: approved|hold|reject|waiting}. With `after`, only presses made later than that moment count."""
    people, need = cfg["approvals"]["people"], required(cfg)
    latest: dict[str, str] = {}
    for r in sorted(rows, key=lambda r: str(r.get("pressed_at") or "")):
        p = r.get("person")
        if r.get("batch_id") != batch_id or p not in need or p not in people:
            continue
        if after is not None and not ((pressed_time(r) or 0) > after):
            continue
        slack = people[p].get("slack_user")
        if not slack or r.get("slack_user") != slack:
            continue
        latest[p] = "approved" if r.get("action") == "approve" else str(r.get("action"))
    return {p: latest.get(p, "waiting") for p in need}


def fetch(batch_id: str, cfg: dict, env=None, timeout: float = 15.0) -> list[dict]:
    """Read-only GET from Supabase REST. Needs SUPABASE_URL and SUPABASE_READ_KEY in `env` (default: the process environment).

    The address must be https. The one exception is for tests: with NEARSITE_TEST_ALLOW_HTTP=1 in `env`,
    plain http to this machine itself is accepted. The live gate refuses a command that sets that flag.
    """
    env = os.environ if env is None else env
    base, key = env.get("SUPABASE_URL"), env.get("SUPABASE_READ_KEY")
    if not base or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_READ_KEY are needed to read approvals")
    at = urllib.parse.urlsplit(str(base))
    for_tests = env.get(TEST_ALLOW_HTTP) == "1" and at.scheme == "http" and at.hostname in ("127.0.0.1", "localhost", "::1")
    if at.scheme != "https" and not for_tests:
        raise RuntimeError("SUPABASE_URL must be an https address")
    url = f"{str(base).rstrip('/')}/rest/v1/agent_approvals?batch_id=eq.{urllib.parse.quote(str(batch_id), safe='')}&order=pressed_at.asc"
    req = urllib.request.Request(url, headers={"apikey": key, "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _within(seconds: float, fn):
    """Run fn, but give up after `seconds`: a read that hangs must not hold a decision open."""
    box: dict = {}

    def run():
        try:
            box["value"] = fn()
        except BaseException as e:  # handed back to the caller below
            box["error"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    if t.is_alive():
        raise TimeoutError(f"no answer within {seconds:g} seconds")
    if "error" in box:
        raise box["error"]
    return box["value"]


def read(batch_id: str, cfg: dict, env=None, seconds: float = 4.0, after: float | None = None) -> dict:
    """The approvals for a batch, read from the approvals table now: {person: approved|hold|reject|waiting}.

    This is the one read the live gate and `ns.py` both trust: only rows from a configured approver
    with their own Slack id count. Raises when the table cannot be read (no address or key, an
    error, no answer in time, rows that are not rows); the caller then refuses. With `after`,
    only presses made later than that moment count (the gate uses it when a run already went
    through once: the old approval is spent).
    """
    if not isinstance(batch_id, str) or not batch_id.strip():
        raise ValueError("no batch id")
    rows = _within(seconds, lambda: fetch(batch_id, cfg, env, max(1.0, seconds - 0.5)))
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
        raise ValueError("the approvals table did not answer with rows")
    return from_rows(rows, batch_id, cfg, after)


# ---------------------------------------------------------------- what one approval covers
def _canon(v):
    """Values in one fixed form, so the same home gives the same digest whichever file it was read from."""
    if isinstance(v, bool) or v is None or isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(v) if v.is_integer() else round(v, 6)
    if isinstance(v, dict):
        return {str(k): _canon(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_canon(x) for x in v]
    return " ".join(str(v).split())


def claim_id_of(claim: dict):
    return claim.get("nearsite_claim_id") or claim.get("claim_ref")


def item(claim: dict, home: dict, cfg: dict) -> dict:
    """One home on one claim as it would be approved: its digest, and the figures the card shows for it.

    The digest is one hash over everything that gets entered on Nearsite for this home: the
    engine's own Add property and proposal payloads (payloads.py, with the quote built here by
    pricing.quote), the claim, the home and the claim's dates. It also covers the checker's
    verdict on the home (with every approver counted as approved), which the card shows: an
    approval given to a home the checker blocked does not turn into one for a home it passes.
    Nothing the caller says about the price or the verdict is used. Raises when the record is
    not a full home (KeyError, TypeError, ValueError).
    """
    from . import checker  # here, not at the top: checker imports this module

    cid, hid = claim_id_of(claim), home.get("home_id")
    if cid in (None, "") or hid in (None, ""):
        raise ValueError("the claim has no id or the home has no home_id")
    quote = pricing.quote(claim, home, cfg).to_dict()
    proposal = P.proposal(claim, home, quote, cfg)
    passed = bool(checker.check_submit(claim, home, quote, {"approvals": {p: "approved" for p in required(cfg)}}, cfg).passed)
    body = {"v": 1, "claim_id": str(cid), "home_id": str(hid), "move_in": claim.get("move_in"), "move_out": claim.get("move_out"),
            "add_property": P.add_property(home, cfg), "proposal": proposal}

    def digest_with(verdict: bool) -> str:
        whole = _canon({**body, "checker_passed": verdict})
        return hashlib.sha256(json.dumps(whole, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()

    return {"claim_id": str(cid), "home_id": str(hid), "digest": digest_with(passed), "quote": quote, "checker_passed": passed,
            "digest_other_verdict": digest_with(not passed),   # the same home, had the checker said the opposite
            "shown": {"property_name": proposal.get("property_name"), "rent_per_day": proposal.get("base_rent_per_day"),
                      "deposit": proposal.get("security_deposit"),
                      "fees": sum(float(f.get("amount") or 0) for f in proposal.get("misc_fees") or []),
                      "available_from": proposal.get("available_from"), "markup_monthly": quote.get("markup_monthly")}}


def item_digest(claim: dict, home: dict, cfg: dict) -> str:
    return item(claim, home, cfg)["digest"]


def batch_hash(digests) -> str:
    return hashlib.sha256("\n".join(sorted(set(digests))).encode("ascii")).hexdigest()[:BATCH_HASH_CHARS]


def batch_id_for(digests, label: str = "batch") -> str:
    """The batch id for a card with these item digests: a short label, a dash, and a hash of the digests."""
    digests = list(digests)
    if not digests or not all(isinstance(d, str) and ITEM_DIGEST.fullmatch(d) for d in digests):
        raise ValueError("a batch needs at least one item digest")
    label = re.sub(r"[^A-Za-z0-9_.-]", "_", str(label or "batch")).strip("-")[:40] or "batch"
    return f"{label}-{batch_hash(digests)}"


def digests_of(obj) -> list | None:
    """The item digests in what `ns.py slack-card` printed (or in a plain list of them). None when it holds none."""
    if isinstance(obj, dict):
        obj = obj.get("items") if obj.get("items") is not None else obj.get("digests")
    if not isinstance(obj, (list, tuple)) or not obj:
        return None
    out = [x.get("digest") if isinstance(x, dict) else x for x in obj]
    return out if all(isinstance(d, str) and ITEM_DIGEST.fullmatch(d) for d in out) else None


def batch_problems(batch_id, digests, claim: dict, home: dict, cfg: dict) -> list[str]:
    """Why this batch's approval does not cover this claim and home as they are now. Empty when it does.

    The list of digests may come from a file: it is trusted only because it hashes to the batch id,
    and the batch id is what the approver's press is stored under.
    """
    if not isinstance(batch_id, str) or not batch_id.strip():
        return ["No approval batch was named, so no approval can be read for this home."]
    if not isinstance(digests, (list, tuple)) or not digests or not all(isinstance(d, str) and ITEM_DIGEST.fullmatch(d) for d in digests):
        return ["The list of homes on the approval card is missing or cannot be read. Give what ns.py slack-card printed."]
    label, dash, tail = batch_id.rpartition("-")
    if not dash or not label or tail != batch_hash(digests):
        return ["The batch id does not match the list of homes on its card: the id was not made by ns.py slack-card, or the list was changed."]
    try:
        mine = item(claim, home, cfg)
    except Exception as e:  # a home that cannot be worked out is one no approval covers
        return [f"What would be submitted for this home could not be worked out ({type(e).__name__}), so no approval covers it."]
    if mine["digest"] in digests:
        return []
    if mine["digest_other_verdict"] in digests:
        if mine["checker_passed"]:
            return ["This home was on the card as blocked by the checker. It passes now, so it needs a new card and a new approval."]
        return ["This home is on the approved card, but the checker passed it then and does not pass it now. "
                "Run ns.py check-submit to see why."]
    return ["This home, with the values it has now, is not on the approved card: the home, the price, the fees or the "
            "dates changed after the card was made. It needs a new card and a new approval."]
