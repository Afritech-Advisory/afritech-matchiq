"""Put the "Find the moment" section into a single-file match dashboard (before its Sources).

    python tools/add_key_moments.py --moments docs/worked-example/japan-nigeria-auto/moments.json \
        --page matches/2026-11-07-japan-nigeria-u17w-final/index.html [--inside goals] [--clip goal-39=path.mp4 ... | --clip-var EMBEDDED_GOAL_MEDIA]
    python3 i18n/build.py      # then build the French, Kiswahili and Portuguese copies

Running it again replaces the section (it sits between <!-- ftm:start --> and <!-- ftm:end -->).
Clips are embedded and played in the page from a Blob URL, so the dashboard works offline.
Moment stills paths are read relative to the moments file.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from afritech_matchdata.dashboard import inject, section_html  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--moments", required=True)
    ap.add_argument("--page", required=True)
    ap.add_argument("--inside", help="id of the tab or section to put it in (default: before Sources)")
    ap.add_argument("--clip", action="append", default=[], help="clip_id=path.mp4 (moment['clip'] names the id)")
    ap.add_argument("--clip-var", help="name of a JavaScript object in the page that already holds the clips "
                    "({clip id: data URI}); use it instead of --clip to avoid a second copy")
    a = ap.parse_args(argv)
    base = os.path.dirname(os.path.abspath(a.moments))
    moments = json.load(open(a.moments, encoding="utf-8"))
    for m in moments:
        if m.get("still") and not str(m["still"]).startswith("data:") and not os.path.isabs(m["still"]):
            p = m["still"]
            m["still"] = p if os.path.exists(p) else os.path.join(base, "stills", os.path.basename(p))
    clips = dict(c.split("=", 1) for c in a.clip)
    html = open(a.page, encoding="utf-8").read()
    done = inject(html, section_html(moments, clips=clips, clip_var=a.clip_var), inside=a.inside)
    open(a.page, "w", encoding="utf-8").write(done)      # opened only once the new page is ready
    print(f"{a.page}: {len(moments)} moments, {len(clips)} clips")


if __name__ == "__main__":
    main()
