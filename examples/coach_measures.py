"""Worked example: four coach's measures on Croatia 3-5 Spain (Euro 2020), against Spain's three matches
before it, by the same rules. Free data, no video: every number still opens its list of moments.

    python examples/coach_measures.py --out docs/coach-measures [--cache ~/.cache/statsbomb]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from ask_360 import build  # noqa: E402
from afritech_matchdata import measures  # noqa: E402
from afritech_matchdata import statsbomb360 as sb  # noqa: E402

MATCH = (3794686, "Croatia 3-5 Spain")
PAST = ((3788750, "Spain 0-0 Sweden"), (3788762, "Spain 1-1 Poland"), (3788775, "Slovakia 0-5 Spain"))
SET = os.path.join(os.path.dirname(__file__), "..", "docs", "coach-measures", "example-set.yaml")


def match(mid, name, cache):
    data = sb.fetch(mid, os.path.expanduser(cache))
    return {"name": name, "moments": build(data, mid, touches=True)[0], "minutes": sb.minutes_played(data["events"])}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--cache", default="~/.cache/statsbomb")
    a = ap.parse_args()
    here = match(*MATCH, a.cache)
    past = [match(*p, a.cache) for p in PAST]
    res = measures.answer_set(measures.load_set(SET), here["moments"], here["minutes"], past)
    print(measures.text(res))
    with open(os.path.join(a.out, "example-results.json"), "w", encoding="utf-8") as f:
        json.dump({"match": here["name"], "minutes": here["minutes"], "compared_with": [p["name"] for p in past],
                   "credit": sb.CREDIT, "measures": res}, f, indent=1, ensure_ascii=False)
