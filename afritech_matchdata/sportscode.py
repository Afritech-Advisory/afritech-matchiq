"""Hudl Sportscode XML timeline (period-aware), now also exporting key-frame moments as codes.

Each code is placed in video time: period_video_start_s[period] + seconds since that period's
kick-off. Codes never cross a period: each instance carries a Period label. kloppy cannot write
Sportscode XML from events, hence this helper.
"""
from __future__ import annotations

from xml.sax.saxutils import escape

PERIOD_START_MIN = {1: 0, 2: 45, 3: 90, 4: 105, 5: 120}


def _sec_in_period(period: int, minute: int, second: int) -> int:
    return max(0, (minute - PERIOD_START_MIN.get(period, 0)) * 60 + second)


def instance(i: int, start: float, end: float, code: str, labels: dict[str, str]) -> str:
    lab = "".join(f"<label><group>{escape(g)}</group><text>{escape(str(t))}</text></label>" for g, t in labels.items())
    return (f"<instance><ID>{i}</ID><start>{start:.2f}</start><end>{end:.2f}</end>"
            f"<code>{escape(code)}</code>{lab}</instance>")


def build_xml(items: list[dict], period_video_start_s: dict[int, float], pre: float = 5.0, post: float = 5.0) -> str:
    """items: dicts with period, minute, second, code and optional labels.

    period_video_start_s gives where each period's kick-off sits in the video file.
    """
    rows = []
    for i, it in enumerate(sorted(items, key=lambda d: (d["period"], d["minute"], d["second"])), start=1):
        p = int(it["period"])
        if p not in period_video_start_s:
            raise ValueError(f"no kick-off time in the video for period {p}: add it to period_video_start_s")
        t = period_video_start_s[p] + _sec_in_period(p, int(it["minute"]), int(it["second"]))
        labels = {"Period": str(p), **(it.get("labels") or {})}
        rows.append(instance(i, max(0.0, t - pre), t + post, it["code"], labels))
    return ('<?xml version="1.0" encoding="utf-8"?>\n<file><ALL_INSTANCES>' + "".join(rows) +
            "</ALL_INSTANCES></file>\n")


def tags_to_items(tags) -> list[dict]:
    return [{"period": t.period, "minute": t.minute, "second": t.second,
             "code": f"{t.team} {t.event}", "labels": {k: v for k, v in {
                 "Player": t.player or (f"#{t.jersey}" if t.jersey is not None else None),
                 "Outcome": t.outcome}.items() if v}} for t in tags]


def keyframe_moments_to_items(moments: list[dict]) -> list[dict]:
    """Moments from the "Find the moment" table (moments.sql) as Sportscode codes."""
    out = []
    for m in moments:
        mi, se = (int(v) for v in str(m["game_clock"]).split(":"))
        labels = {"Phase": m.get("phase"), "Opponents bypassed": m.get("opponents_bypassed"),
                  "Cutback": m.get("cutback"), "Checked before receiving": m.get("checked_before_receiving"),
                  "Source": m.get("source_label")}
        out.append({"period": m["period"], "minute": mi, "second": se, "code": f"Key moment: {m['title']}",
                    "labels": {k: v for k, v in labels.items() if v not in (None, "")}})
    return out
