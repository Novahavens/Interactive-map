"""Evidence-based home score for a claim (0 to 100), plus a claim urgency score.

Built from six months of closed, lost and dead claims (June to November 2026). The rubric is written up
in docs/scoring-rubric.md; the figures behind it are in a private report. In short:

- Distance to the loss address and the right size (bedrooms, then bathrooms) are what the chosen home
  has that the other homes sent on the same claim do not.
- Price does not pick the winner: the chosen home was not the cheapest more often than chance. Margin is
  kept as a business rule (a hard floor) with a small weight, not as a reason a client says yes.
- Speed matters at the claim level: a first option out within 4 hours of the claim arriving helps the
  claim close. So a home that can go out now scores higher (readiness), and the claim itself gets an
  urgency score to order the work.

Each part is 0-100; the total is the weighted sum (weights sum to 100). Hard filters go in `blockers`;
a blocked home always ranks after every unblocked one, whatever its score.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timezone

from . import claims as C
from . import pricing as P

VERSION = "evidence-v2"

# Weights (sum 100). See docs/scoring-rubric.md, "Weights and why".
WEIGHTS = {
    "distance": 35,
    "size": 25,
    "speed": 15,
    "availability": 10,
    "needs": 10,
    "margin": 5,
}

SPEED_WINDOW_HOURS = 4  # a first option out within this many hours helps the claim close


@dataclass
class Scored:
    home_id: str
    source: str
    score: float
    reasons: list = field(default_factory=list)
    blockers: list = field(default_factory=list)
    to_confirm: list = field(default_factory=list)
    parts: dict = field(default_factory=dict)
    sort_key: tuple = field(default_factory=tuple, repr=False)

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("sort_key", None)
        return d


# ---------- sub-scores, each 0-100 ----------

def distance_score(mi: float | None) -> float:
    """100 within 2 mi, then down through 60 at 5 mi, 40 at 10, 20 at 20 and 0 at 50 (straight lines between)."""
    if mi is None:
        return 30.0
    d = max(0.0, float(mi))
    if d <= 2:
        return 100.0
    if d <= 5:
        return 100 - (d - 2) * 40 / 3
    if d <= 10:
        return 60 - (d - 5) * 4
    if d <= 20:
        return 40 - (d - 10) * 2
    if d <= 50:
        return 20 - (d - 20) * 2 / 3
    return 0.0


def size_score(need_beds, need_baths, beds, baths) -> tuple[float, bool, bool]:
    """Bedrooms first (exact 100, one extra 60, two or more extra 35, unknown 50), minus a bathroom
    shortfall (one or more short 50, half short 20). Returns (score, smaller_than_asked, beds_unknown)."""
    if beds is None or need_beds in (None, "", 0):
        pts = 50.0 if beds is None else 100.0
        smaller = False
    else:
        diff = float(beds) - float(need_beds)
        smaller = diff < 0
        pts = 0.0 if smaller else 100.0 if diff == 0 else 60.0 if diff <= 1 else 35.0
    if baths is not None and need_baths not in (None, "", 0):
        short = float(need_baths) - float(baths)
        if short >= 1:
            pts -= 50
        elif short > 0:
            pts -= 20
    return max(0.0, min(100.0, pts)), smaller, beds is None


_CONTACT_KEYS = ("landlord_phone", "listing_phone", "found_phone", "host_phone", "has_phone", "listing_url", "url")


def readiness_score(home: dict) -> tuple[float, str]:
    """How soon the home can go out. Our own home with availability checked and rent known: 100 (minutes).
    Our own home that still needs a check: 70 (hours). Outside listing we can reach: 40 (a landlord reply,
    usually a day). Outside listing with no way to reach the host yet: 15."""
    src = str(home.get("source") or "internal").lower()
    avail = str(home.get("availability") or "").lower()
    verified = ("now" in avail or avail == "available") and "unverified" not in avail
    rent_known = home.get("owner_monthly") is not None or home.get("monthly_rate") is not None
    if src in ("internal", "property_db", "ours"):
        return (100.0, "ready to send") if verified and rent_known else (70.0, "needs a quick check before sending")
    # Any way to reach the host counts: a number (landlord_phone is the engine's own field; the others are what
    # listing sources and lookups call it) or the listing page itself.
    if any(home.get(k) for k in _CONTACT_KEYS):
        return 40.0, "outside listing: needs the landlord's answer"
    return 15.0, "outside listing: no way to reach the host yet"


def _as_date(v) -> date | None:
    if not v:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def availability_score(claim: dict, home: dict) -> tuple[float | None, str]:
    """Free for the move-in date: 100. Free within 3 days of it: 80. Not checked: 50. Not free (or free only
    a week or more after move-in): None, which is a hard filter."""
    avail = str(home.get("availability") or "").lower()
    move_in = _as_date(claim.get("move_in"))
    nxt = _as_date(home.get("next_availability") or home.get("available_from"))
    if any(w in avail for w in ("not available", "unavailable", "listing removed", "booked")):
        if nxt and move_in and nxt <= move_in:
            return 100.0, "free by move-in"
        return None, "not available"
    if nxt and move_in:
        gap = (nxt - move_in).days
        if gap <= 0:
            return 100.0, "free by move-in"
        if gap <= 3:
            return 80.0, f"free {gap} day(s) after move-in"
        if gap >= 7:
            return None, f"not free until {nxt.isoformat()}"
        return 60.0, f"free {gap} days after move-in"
    if ("now" in avail or avail == "available") and "unverified" not in avail:
        return 100.0, "available"
    return 50.0, "availability not checked"


def needs_score(claim: dict, home: dict) -> tuple[float, list[str], bool]:
    """Pets and the needs read from the notes (no stairs, parking, washer/dryer, fenced yard, garage, school).
    Each need met 1, unknown 0.5, missing furnishing 0; score = 100 x average. No needs: 100.
    Returns (score, needs to confirm, pets refused)."""
    checks: list[float] = []
    confirm: list[str] = []
    pets_refused = False
    if C.has_pets(claim):
        ok = home.get("pets_ok")
        if ok is True:
            checks.append(1.0)
        elif ok is False:
            checks.append(0.0)
            pets_refused = True
        else:
            checks.append(0.5)
            confirm.append("pets")
    feats = set(home.get("features") or [])
    for n in sorted(C.needs(claim) - {"pets"}):
        if n in feats:
            checks.append(1.0)
        else:
            checks.append(0.5)
            confirm.append(n.replace("_", " "))
    if home.get("furnished") is False:
        checks.append(0.0)
        confirm.append("furnishing")
    return (100.0 * sum(checks) / len(checks) if checks else 100.0), confirm, pets_refused


def margin_score(claim: dict, home: dict, cfg: dict) -> tuple[float | None, float | None]:
    """What we keep after Nearsite's fees, against the configured target and floor. At or above the target:
    100. Between the floor and the target: 50 to 100. From zero up to the floor: 0 (the home stays in the
    list, flagged: management must agree, and the checker holds the submit until they do). Below zero, the
    rent is more than the client pays after fees: None (hard filter). Rent or budget unknown: 50.
    Returns (score, monthly margin in dollars)."""
    ceiling = claim.get("budget_monthly") or claim.get("frv")
    owner = home.get("owner_monthly") or home.get("monthly_rate")
    if owner is None or ceiling is None:
        return 50.0, None
    p = cfg["pricing"]
    net_ceiling = float(ceiling) * P.fee_factor(claim, cfg)
    margin = net_ceiling - float(owner)
    target, floor = float(p["monthly_markup_target"]), float(p["monthly_markup_floor"])
    if margin >= target:
        return 100.0, margin
    if margin >= floor:
        return 50 + 50 * (margin - floor) / max(target - floor, 1), margin
    if margin >= 0:
        return 0.0, margin
    return None, margin


# ---------- the home score ----------

def score(claim: dict, home: dict, cfg: dict) -> Scored:
    reasons: list[str] = []
    blockers: list[str] = []
    to_confirm: list[str] = []
    parts: dict[str, float] = {}

    dist = home.get("distance_mi")
    parts["distance"] = distance_score(dist)
    if dist is None:
        to_confirm.append("distance to the loss address")
    else:
        reasons.append(f"{float(dist):.1f} mi" + (" (far)" if float(dist) > 20 else ""))

    beds, baths = home.get("bedrooms"), home.get("bathrooms")
    s, smaller, beds_unknown = size_score(claim.get("beds"), claim.get("baths"), beds, baths)
    parts["size"] = s
    if beds_unknown:
        to_confirm.append("bedrooms")
    elif smaller:
        blockers.append(f"smaller than requested ({float(beds):g} bd for {float(claim.get('beds')):g})")
    else:
        reasons.append(f"{float(beds):g} bd" + (f" / {float(baths):g} ba" if baths is not None else ""))

    r, why = readiness_score(home)
    parts["speed"] = r
    reasons.append(why)

    a, why = availability_score(claim, home)
    if a is None:
        blockers.append(why)
        parts["availability"] = 0.0
    else:
        parts["availability"] = a
        (reasons if a >= 80 else to_confirm).append(why if a >= 80 else "availability for the dates")

    n, confirm, pets_refused = needs_score(claim, home)
    parts["needs"] = n
    to_confirm.extend(confirm)
    if pets_refused:
        blockers.append("does not take pets")
    elif C.has_pets(claim) and home.get("pets_ok") is True:
        reasons.append("pets OK")

    m, margin = margin_score(claim, home, cfg)
    floor = cfg["pricing"]["monthly_markup_floor"]
    if m is None:
        blockers.append(f"rent too high: more than the client pays after fees (${-margin:,.0f} a month short)")
        parts["margin"] = 0.0
    else:
        parts["margin"] = m
        if margin is None:
            to_confirm.append("rent")
        elif m >= 100:
            reasons.append(f"rent ${float(home.get('owner_monthly') or home.get('monthly_rate')):,.0f} leaves room")
        elif margin >= floor:
            reasons.append("thin margin")
        else:
            # Kept in the list: homes like this were chosen by clients about as often as any other (see the doc).
            to_confirm.append(f"margin: leaves under ${floor:,} a month after fees, needs management's OK")

    desc = " ".join(str(home.get(k) or "") for k in ("title", "host_name", "description")).lower()
    if any(w in desc for w in cfg["sourcing"]["avoid_keywords"]):
        blockers.append("looks like a management company (SOP: avoid unless nothing else)")

    total = sum(WEIGHTS[k] * parts[k] / 100 for k in WEIGHTS)
    exact_beds = (not beds_unknown and claim.get("beds") not in (None, "", 0)
                  and float(beds) == float(claim.get("beds")))
    home_id = str(home.get("home_id") or home.get("property_id") or home.get("id"))
    # Tie-breakers, in order: no blockers, score, closer, exact bedrooms, sendable sooner, more margin, id.
    sort_key = (len(blockers) > 0, -round(total, 1), float(dist) if dist is not None else 1e9,
                0 if exact_beds else 1, -r, -(margin or 0.0), home_id)
    return Scored(home_id=home_id, source=home.get("source") or "internal", score=round(min(total, 100), 1),
                  reasons=reasons, blockers=blockers, to_confirm=to_confirm,
                  parts={k: round(v, 1) for k, v in parts.items()}, sort_key=sort_key)


def rank(claim: dict, homes: list[dict], cfg: dict) -> list[Scored]:
    return sorted((score(claim, h, cfg) for h in homes), key=lambda s: s.sort_key)


# ---------- the claim urgency score ----------

def _as_dt(v) -> datetime | None:
    if not v:
        return None
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def claim_urgency(claim: dict, now: datetime, options_sent: int = 0, last_sent_at=None) -> dict:
    """How urgently this claim needs an option out, 0-100, with the reason. Orders the work queue; it does
    not change how homes rank against each other.

    No option yet, inside the 4-hour window: 100 falling to 80 at 4 h (the window is where speed pays).
    No option yet, 4 to 24 h: 70. No option yet, over a day: 60.
    Options out but none for 24 h or more and no backup yet: 50 (claims we closed sent the backup about a
    day after the first; claims that died waited about three days). Otherwise: 20.
    Expiring within 24 hours: plus 20 (cap 100). A claim with no received time is treated as just in.
    """
    now = _as_dt(now) or datetime.now(timezone.utc)
    received = _as_dt(claim.get("received_at") or claim.get("nearsite_created_at") or claim.get("created_at")) or now
    hours = max(0.0, (now - received).total_seconds() / 3600)
    if options_sent <= 0:
        if hours < SPEED_WINDOW_HOURS:
            u, why = 100 - 5 * hours, f"no option yet; {SPEED_WINDOW_HOURS - hours:.1f} h left in the 4-hour window"
        elif hours < 24:
            u, why = 70.0, f"no option yet, {hours:.0f} h since the claim arrived"
        else:
            u, why = 60.0, f"no option yet, {hours / 24:.1f} days since the claim arrived"
    else:
        last = _as_dt(last_sent_at)
        since = (now - last).total_seconds() / 3600 if last else hours
        if options_sent == 1 and since >= 24:
            u, why = 50.0, f"one option out {since:.0f} h ago and no backup yet"
        else:
            u, why = 20.0, f"{options_sent} option(s) out"
    exp = _as_dt(claim.get("expires_at"))
    if exp and now <= exp and (exp - now).total_seconds() <= 24 * 3600:
        u, why = min(100.0, u + 20), why + "; expires within 24 h"
    return {"urgency": round(u, 1), "hours_since_received": round(hours, 1), "why": why}
