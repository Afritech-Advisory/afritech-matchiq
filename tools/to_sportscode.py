"""Hudl Sportscode XML from an Afritech tag file, period-aware.

    python tools/to_sportscode.py tags.csv out.xml --kickoff 1=451.5 --kickoff 2=4082
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from afritech_matchdata.sportscode import build_xml, tags_to_items  # noqa: E402
from afritech_matchdata.tags import read_tags  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("tags")
    ap.add_argument("out")
    ap.add_argument("--kickoff", action="append", required=True, help="period=seconds into the video")
    a = ap.parse_args()
    starts = {int(k): float(v) for k, v in (s.split("=") for s in a.kickoff)}
    open(a.out, "w", encoding="utf-8").write(build_xml(tags_to_items(read_tags(a.tags)), starts))
