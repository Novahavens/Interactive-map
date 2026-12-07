#!/usr/bin/env python3
"""Prints the scores the film shows. They come from the agent's own rubric, run on a made-up claim and three made-up homes.

    python3 scores.py
"""
import json
import pathlib
import sys

AGENT = pathlib.Path(__file__).resolve().parent.parent / "nearsite-agent"
sys.path.insert(0, str(AGENT / "lib"))
from nearsite_core import config, rubric  # noqa: E402

claim = next(c for c in json.loads((AGENT / "fixtures/claims.json").read_text())["claims"] if c["nearsite_claim_id"] == "90003")
HOMES = [
    dict(home_id="A", title="12 Example Oak Ln", distance_mi=2.1, bedrooms=2, bathrooms=2, owner_monthly=2000, pets_ok=True,
         availability="Available", landlord_phone="+15550100001"),
    dict(home_id="B", title="123 Example Pine Ct", distance_mi=3.3, bedrooms=3, bathrooms=3, owner_monthly=2450, pets_ok=True,
         availability="Available", landlord_phone="+15550100000"),
    dict(home_id="C", title="8 Example Birch Rd", distance_mi=7.9, bedrooms=2, bathrooms=2, owner_monthly=1900, pets_ok=True,
         availability="", source="furnished_finder"),
]
if __name__ == "__main__":
    cfg = config.load()
    print("weights", rubric.WEIGHTS)
    for i, s in enumerate(rubric.rank(claim, HOMES, cfg), 1):
        h = next(h for h in HOMES if h["home_id"] == s.home_id)
        print(i, h["title"], s.score, s.parts, s.blockers)
