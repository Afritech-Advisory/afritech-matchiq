"""python -m afritech_matchdata.autotag run|score|pack|finish  (docs/ASTRA_TEST.md)."""
from __future__ import annotations

import argparse
import json
import os
import sys


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m afritech_matchdata.autotag")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="tag a whole match automatically (writes MATCH_DIR/auto/)")
    r.add_argument("match_dir")
    r.add_argument("--fps", type=float)
    r.add_argument("--detector", choices=("yolox_s", "yolox_m"))
    r.add_argument("--threads", type=int)
    s = sub.add_parser("score", help="stage 1: score MATCH_DIR/auto against the reference")
    s.add_argument("match_dir")
    s.add_argument("--reference", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--label")
    s.add_argument("--logo")
    p = sub.add_parser("pack", help="build the blind hand-off pack for Astra")
    p.add_argument("match_dir")
    p.add_argument("out_dir")
    p.add_argument("--music")
    p.add_argument("--brand")
    p.add_argument("--logo")
    p.add_argument("--no-media", action="store_true")
    f = sub.add_parser("finish", help="stage 3: score Astra's corrections and fill the scorecard")
    f.add_argument("--astra", required=True)
    f.add_argument("--match", required=True)
    f.add_argument("--reference", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--label")
    f.add_argument("--logo")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        from .pipeline import run
        out = run(a.match_dir, fps=a.fps, detector=a.detector, threads=a.threads)
        print(json.dumps({k: out[k] for k in ("n_tags", "n_key_moments", "coverage_min", "compute")}, indent=1))
    elif a.cmd == "score":
        from . import scorecard as card
        from .finish import _load_auto, headline
        from .score import score_match
        os.makedirs(a.out, exist_ok=True)
        if not os.path.exists(os.path.join(a.match_dir, "auto", "tags.csv")):
            label = a.label or os.path.basename(os.path.normpath(a.match_dir))
            rows = card.rows_for(label, None, None)
            card.write_csv(rows, os.path.join(a.out, "scorecard.csv"))
            line = f"{label}: not scored. The automatic run has not been made (no match footage in the folder)."
            card.render_pdf(rows, line, os.path.join(a.out, "scorecard.pdf"), logo=a.logo)
            print(line)
            return 2
        timeline, story, run_ = _load_auto(a.match_dir)
        res = score_match(os.path.join(a.match_dir, "auto", "tags.csv"), a.reference, timeline=timeline,
                          story=story, run=run_)
        json.dump(res, open(os.path.join(a.out, "score_code.json"), "w"), indent=1, default=str)
        label = a.label or res.get("match_id")
        rows = card.rows_for(label, res, None)
        card.write_csv(rows, os.path.join(a.out, "scorecard.csv"))
        card.render_pdf(rows, headline(label, res, None, None), os.path.join(a.out, "scorecard.pdf"), logo=a.logo)
        print(headline(label, res, None, None))
    elif a.cmd == "pack":
        from .pack import build
        print(json.dumps(build(a.match_dir, a.out_dir, a.music, a.brand, a.logo, media=not a.no_media)))
    elif a.cmd == "finish":
        from .finish import finish
        print(json.dumps(finish(a.astra, a.match, a.reference, a.out, a.label, a.logo), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
