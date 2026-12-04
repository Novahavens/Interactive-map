"""Builds the Slack approval card for the configured approvers (Block Kit JSON).

Who must approve is config approvals.nearsite_required (see approvals.py).
Each approver gets the same card; each button press is recorded with who
pressed it, and submit unlocks only when every person in that list has
pressed Approve on the same batch id.
The card is built here and posted by the approval agent only when
live.slack_posts is on. In dry runs it is written to a file.

An approval has to cover exact values, not just a batch name. `derive` takes a
card whose homes are full home records, works out each home's figures with the
engine's own pricing, gives each a digest (approvals.item) and derives the
batch id from those digests. A live submit is accepted only for a home whose
digest, computed again at that moment, is on the approved batch's list. A card
of summaries with a batch id of any other shape still builds, for dry runs.
"""
from __future__ import annotations

from . import approvals as A

SECTION_MAX = 2800   # Slack's limit is 3000 characters of text in one section


def _home_line(h: dict) -> str:
    q = h["quote"]
    line = (f"• {h['address']} · {h.get('distance_mi', '?')} mi · ${q['quote_per_day']:,.0f}/day "
            f"(margin ${q['markup_monthly']:,.0f}/mo)")
    s = h.get("_shown")
    if s:  # worked out by the engine in derive(): the figures the item digest covers
        line = (f"• {h['address']} · {h.get('distance_mi', '?')} mi · ${float(s['rent_per_day']):,.2f}/day "
                f"(margin ${float(s['markup_monthly'] or 0):,.0f}/mo) · deposit ${float(s['deposit'] or 0):,.0f} · "
                f"one-time fees ${float(s['fees'] or 0):,.0f} · free from {s['available_from'] or '?'}")
    return f"{line} · checker {'✅' if h['checker_passed'] else '⛔'}"


def _claim_block(item: dict) -> list:
    c, homes = item["claim"], item["homes"]
    lines = [f"*Request {c.get('nearsite_claim_id')}* · {c.get('company', '')} · {c.get('city', '')}, {c.get('state', '')} · "
             f"{c.get('beds', '?')} BR · {c.get('move_in')} to {c.get('move_out')}"]
    lines += [_home_line(h) for h in homes]
    # Slack refuses a section whose text is over 3000 characters, and a 20-home claim with the full figures is
    # longer than that: the lines go into as many sections as they need.
    blocks, chunk, size = [], [], 0
    for ln in lines:
        if chunk and size + len(ln) + 1 > SECTION_MAX:
            blocks.append(chunk)
            chunk, size = [], 0
        chunk.append(ln[:SECTION_MAX])
        size += len(ln) + 1
    if chunk:
        blocks.append(chunk)
    return [{"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(c)}} for c in blocks] + [{"type": "divider"}]


def build(batch_id: str, items: list[dict], cfg: dict) -> dict:
    who = A.names(cfg)
    total = sum(len(i["homes"]) for i in items)
    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": "Claims ready to submit on Nearsite"}},
        {"type": "context", "elements": [{"type": "mrkdwn", "text": f"{len(items)} claim{'s' if len(items) != 1 else ''} · {total} proposal{'s' if total != 1 else ''} · needs {who}"}]},
    ]
    for it in items:
        blocks += _claim_block(it)
    blocks.append({
        "type": "actions",
        "block_id": f"nearsite_approval:{batch_id}",
        "elements": [
            {"type": "button", "style": "primary", "text": {"type": "plain_text", "text": "Approve all"}, "action_id": "approve", "value": batch_id},
            {"type": "button", "text": {"type": "plain_text", "text": "Hold"}, "action_id": "hold", "value": batch_id},
            {"type": "button", "style": "danger", "text": {"type": "plain_text", "text": "Reject"}, "action_id": "reject", "value": batch_id},
        ],
    })
    return {"text": f"Claims ready to submit on Nearsite ({len(items)})", "blocks": blocks, "batch_id": batch_id}


def derive(items: list[dict], cfg: dict, label: str = "batch") -> dict:
    """Work out, from full home records, what this card asks the approver to approve.

    Returns {"derived", "batch_id", "items", "card_items", "problems"}:
      derived     true when every home on the card is a full home record the engine could price
      batch_id    the derived batch id (a label, a dash, a hash of the item digests); None when not derived
      items       [{"claim_id", "home_id", "digest"}], one per home: keep this list, a live submit needs it
      card_items  the same items with the engine's own quote and checker verdict in place of anything
                  the caller wrote, so the card shows the figures the digests cover
      problems    why a home has no digest (the card is then not derived, and its approval opens nothing live)
    """
    listed, card_items, problems = [], [], []
    for it in items or []:
        if not isinstance(it, dict):
            problems.append("An item on the card is not a claim with its homes.")
            continue
        claim, homes = it.get("claim") or {}, []
        for h in it.get("homes") or []:
            if not isinstance(h, dict):
                problems.append("A home on the card is not a home record.")
                homes.append(h)
                continue
            home = {k: v for k, v in h.items() if k not in ("quote", "checker_passed", "_shown")}
            label_of = str(h.get("address") or h.get("home_id") or "a home")
            try:
                one = A.item(claim, home, cfg)
            except Exception as e:  # a summary line, or a record the engine cannot price
                problems.append(f"{label_of}: not a full home record, so it has no digest ({type(e).__name__}: {e}).")
                homes.append(h)
                continue
            listed.append({"claim_id": one["claim_id"], "home_id": one["home_id"], "digest": one["digest"]})
            homes.append({**home, "quote": one["quote"], "checker_passed": one["checker_passed"], "_shown": one["shown"]})
        card_items.append({**it, "homes": homes})
    if len({(i["claim_id"], i["home_id"]) for i in listed}) != len(listed):
        problems.append("The same home is on the card twice for one claim.")
    derived = bool(listed) and not problems
    return {"derived": derived, "batch_id": A.batch_id_for([i["digest"] for i in listed], label) if derived else None,
            "items": listed if derived else [], "card_items": card_items, "problems": problems}


def approvals_complete(presses: list[dict], batch_id: str, cfg: dict) -> dict:
    """presses: [{person, action, batch_id}]. Latest press per person wins."""
    latest = {}
    for p in presses:
        if p.get("batch_id") == batch_id:
            latest[p["person"]] = p["action"]
    need = A.required(cfg)
    status = {person: ("approved" if latest.get(person) == "approve" else latest.get(person, "waiting")) for person in need}
    return {"all_approved": bool(need) and all(v == "approved" for v in status.values()), "status": status}
