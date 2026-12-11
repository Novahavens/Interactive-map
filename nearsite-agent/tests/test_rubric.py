"""The evidence-based rubric (rubric.py) and the model switch in scoring.py. Fictional claims and homes only."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from nearsite_core import rubric as R, scoring

NOW = datetime(2026, 11, 26, 18, tzinfo=timezone.utc)

CLAIM = {"beds": 3, "baths": 2, "budget_monthly": 9000, "move_in": "2026-12-08", "move_out": "2027-02-07",
         "pets": None, "source": "email"}


def home(**kw):
    h = {"home_id": "h", "source": "internal", "distance_mi": 1.5, "bedrooms": 3, "bathrooms": 2,
         "owner_monthly": 3000, "availability": "Available Now", "pets_ok": True}
    h.update(kw)
    return h


# ---------- weights ----------
def test_weights_sum_to_100_and_price_is_the_smallest():
    assert sum(R.WEIGHTS.values()) == 100
    assert R.WEIGHTS["distance"] > R.WEIGHTS["size"] > R.WEIGHTS["speed"] > R.WEIGHTS["margin"]
    assert min(R.WEIGHTS, key=R.WEIGHTS.get) == "margin"


# ---------- sub-scores ----------
@pytest.mark.parametrize("mi,pts", [(0, 100), (2, 100), (3.5, 80), (5, 60), (10, 40), (20, 20), (35, 10), (50, 0), (90, 0)])
def test_distance_knots(mi, pts):
    assert R.distance_score(mi) == pytest.approx(pts)


def test_distance_never_rises_with_miles_and_unknown_is_low():
    pts = [R.distance_score(m / 4) for m in range(0, 400)]
    assert all(a >= b for a, b in zip(pts, pts[1:]))
    assert R.distance_score(None) == 30


def test_size_exact_beats_bigger_and_smaller_is_flagged():
    assert R.size_score(3, 2, 3, 2)[0] == 100
    assert R.size_score(3, 2, 4, 2)[0] == 60
    assert R.size_score(3, 2, 6, 3)[0] == 35
    s, smaller, _ = R.size_score(3, 2, 2, 2)
    assert smaller and s == 0
    assert R.size_score(3, 2, 3, 1)[0] == 50          # a full bathroom short
    assert R.size_score(3, 2, 3, 1.5)[0] == 80        # half a bathroom short
    assert R.size_score(3, 2, None, None)[0:3:2] == (50, True)


def test_readiness_orders_by_how_soon_it_can_go_out():
    ready = R.readiness_score(home())[0]
    check = R.readiness_score(home(availability="Available (Unverified)"))[0]
    outside = R.readiness_score(home(source="furnished_finder", listing_url="https://example.invalid/1"))[0]
    stuck = R.readiness_score(home(source="zillow"))[0]
    assert ready == 100 and check == 70 and outside == 40 and stuck == 15


def test_readiness_counts_any_way_to_reach_an_outside_host():
    # A number alone is a contact path, whatever the source called it; so is the listing page alone.
    for key in ("landlord_phone", "listing_phone", "found_phone", "host_phone"):
        assert R.readiness_score(home(source="zillow", **{key: "+15550100001"}))[0] == 40.0, key
    assert R.readiness_score(home(source="zillow", has_phone=True))[0] == 40.0
    assert R.readiness_score(home(source="furnished_finder", url="https://example.invalid/2"))[0] == 40.0
    assert R.readiness_score(home(source="zillow"))[0] == 15.0


def test_availability_against_move_in():
    assert R.availability_score(CLAIM, home())[0] == 100
    assert R.availability_score(CLAIM, home(availability="Available Soon", next_availability="2026-12-01"))[0] == 100
    assert R.availability_score(CLAIM, home(availability="Available Soon", next_availability="2026-12-10"))[0] == 80
    assert R.availability_score(CLAIM, home(availability="Available Soon", next_availability="2026-12-20"))[0] is None
    assert R.availability_score(CLAIM, home(availability="Unavailable"))[0] is None
    assert R.availability_score(CLAIM, home(availability="Unavailable", next_availability="2026-12-05"))[0] == 100
    assert R.availability_score(CLAIM, home(availability=""))[0] == 50


def test_needs_pets_and_notes():
    pets = {**CLAIM, "pets": "2 dogs", "notes": "elderly - no stairs"}
    assert R.needs_score(CLAIM, home())[0] == 100
    s, confirm, refused = R.needs_score(pets, home(pets_ok=None))
    assert s == 50 and "pets" in confirm and "no stairs" in confirm and not refused
    assert R.needs_score(pets, home(pets_ok=True, features=["no_stairs"]))[0] == 100
    assert R.needs_score(pets, home(pets_ok=False))[2] is True


def test_margin_uses_fees_target_and_floor(cfg):
    p = cfg["pricing"]
    ns = {**CLAIM, "source": "nearsite", "budget_monthly": 6000, "platform_fee_pct": 6, "referral_fee_rate": 10}
    net = 6000 * 0.84
    assert R.margin_score(ns, home(owner_monthly=net - p["monthly_markup_target"] - 1), cfg)[0] == 100
    mid = net - (p["monthly_markup_target"] + p["monthly_markup_floor"]) / 2
    assert R.margin_score(ns, home(owner_monthly=mid), cfg)[0] == pytest.approx(75)
    assert R.margin_score(ns, home(owner_monthly=net - p["monthly_markup_floor"] + 1), cfg)[0] == 0
    assert R.margin_score(ns, home(owner_monthly=net + 1), cfg)[0] is None          # we would lose money
    assert R.margin_score({**CLAIM, "budget_monthly": None}, home(), cfg) == (50, None)


def test_margin_under_the_floor_is_flagged_not_dropped(cfg):
    """About one chosen home in six would have been under the floor, so it stays in the list for management."""
    s = R.score(CLAIM, home(owner_monthly=9000 - cfg["pricing"]["monthly_markup_floor"] + 100), cfg)
    assert not s.blockers and s.parts["margin"] == 0
    assert any("management" in x for x in s.to_confirm)
    assert s.score == 95


# ---------- the whole score ----------
def test_perfect_home_scores_100_and_reports_parts(cfg):
    s = R.score(CLAIM, home(), cfg)
    assert s.score == 100 and not s.blockers
    assert set(s.parts) == set(R.WEIGHTS)
    d = s.to_dict()
    assert "sort_key" not in d and d["parts"]["distance"] == 100


def test_hard_filters(cfg):
    pets = {**CLAIM, "pets": "1 dog"}
    assert "does not take pets" in R.score(pets, home(pets_ok=False), cfg).blockers
    assert any("smaller" in b for b in R.score(CLAIM, home(bedrooms=2), cfg).blockers)
    assert any("not available" in b for b in R.score(CLAIM, home(availability="Not available"), cfg).blockers)
    assert any("after fees" in b for b in R.score(CLAIM, home(owner_monthly=9500), cfg).blockers)
    assert any("management" in b for b in R.score(CLAIM, home(title="Leasing office special"), cfg).blockers)


def test_closer_home_beats_cheaper_farther_home(cfg):
    """The evidence: when the closest and the cheapest home differ, the closest won about 3 times in 4."""
    close_pricier = home(home_id="close", distance_mi=1.0, owner_monthly=6000)    # thin but above the floor
    far_cheaper = home(home_id="far", distance_mi=7.0, owner_monthly=2000)
    ranked = R.rank(CLAIM, [far_cheaper, close_pricier], cfg)
    assert [s.home_id for s in ranked] == ["close", "far"]


def test_exact_bedrooms_beat_extra_bedrooms_at_the_same_distance(cfg):
    ranked = R.rank(CLAIM, [home(home_id="big", bedrooms=5), home(home_id="exact")], cfg)
    assert ranked[0].home_id == "exact"


def test_blocked_home_ranks_last_whatever_its_score(cfg):
    pets = {**CLAIM, "pets": "1 cat"}
    ranked = R.rank(pets, [home(home_id="no-pets", pets_ok=False), home(home_id="far", distance_mi=30)], cfg)
    assert ranked[-1].home_id == "no-pets" and ranked[0].home_id == "far"


def test_tie_breakers_closer_then_exact_beds(cfg):
    a = home(home_id="a", distance_mi=0.5)
    b = home(home_id="b", distance_mi=1.9)        # same 100 points on distance, but farther
    assert [s.home_id for s in R.rank(CLAIM, [b, a], cfg)] == ["a", "b"]


# ---------- claim urgency ----------
def test_urgency_peaks_inside_the_four_hour_window():
    c = {"received_at": (NOW - timedelta(hours=1)).isoformat()}
    u = R.claim_urgency(c, NOW)
    assert u["urgency"] == 95 and "4-hour window" in u["why"]
    assert R.claim_urgency({"received_at": (NOW - timedelta(hours=10)).isoformat()}, NOW)["urgency"] == 70
    assert R.claim_urgency({"received_at": (NOW - timedelta(days=3)).isoformat()}, NOW)["urgency"] == 60


def test_urgency_asks_for_a_backup_after_a_day():
    c = {"received_at": (NOW - timedelta(days=3)).isoformat()}
    assert R.claim_urgency(c, NOW, options_sent=1, last_sent_at=NOW - timedelta(hours=30))["urgency"] == 50
    assert R.claim_urgency(c, NOW, options_sent=1, last_sent_at=NOW - timedelta(hours=2))["urgency"] == 20
    assert R.claim_urgency(c, NOW, options_sent=3, last_sent_at=NOW - timedelta(hours=30))["urgency"] == 20


def test_urgency_bumps_claims_about_to_expire():
    c = {"received_at": (NOW - timedelta(hours=30)).isoformat(), "expires_at": (NOW + timedelta(hours=5)).isoformat()}
    u = R.claim_urgency(c, NOW)
    assert u["urgency"] == 80 and "expires" in u["why"]
    assert R.claim_urgency({"received_at": "not a date"}, NOW)["urgency"] == 100


# ---------- the model switch keeps the old interface ----------
def test_default_model_is_the_rubric_and_v1_is_still_there(cfg):
    assert scoring.model(cfg) == R.VERSION
    v1 = json.loads(json.dumps(cfg))
    v1["scoring"] = {"model": "v1"}
    h = home(distance_mi=6)
    assert scoring.score(CLAIM, h, v1).score == scoring.score_v1(CLAIM, h, cfg).score
    assert scoring.score(CLAIM, h, cfg).score == R.score(CLAIM, h, cfg).score
    assert scoring.score(CLAIM, h, v1).parts == {}


@pytest.mark.parametrize("model", ["evidence-v2", "v1"])
def test_shortlist_works_with_both_models(cfg, claims, model):
    c = json.loads(json.dumps(cfg))
    c["scoring"] = {"model": model}
    sl = scoring.shortlist(claims["90001"], claims["90001"]["internal_homes"], claims["90001"]["external_homes"], c)
    assert set(sl) == {"internal_sufficient", "used_external", "homes"}
    blocked = [s.blockers != [] for s in sl["homes"]]
    assert blocked == sorted(blocked)                 # every unblocked home before every blocked one
