"""The one-page scorecard (SCORECARD_METHOD.md section 10): scorecard.csv and scorecard.pdf.

Columns: Claude Code alone (C) and Claude Code plus Astra (A). Before stage 2 the A column reads
"after Astra's check". Layout: verdict line, Event tagging, Match story, Positions, Cost and time,
the three corrections that mattered most, the source line. Brand: Afritech navy and green on light tints.
"""
from __future__ import annotations

import os

from .schema import write_rows

PENDING = "after Astra's check"
SOURCE_LINE = ("Reference: our verified MatchIQ report for each match, and the team numbers named in its "
               "reference file. Machine outputs: estimated automatically from match video by Afritech Sports, corrected "
               "by Astra where shown.")
NAVY, GREEN, PAGE, CARD, INK = "#1B2C55", "#16843D", "#EEF1F7", "#E4EAF3", "#0E1B3F"
COLUMNS = ("match", "block", "item", "team", "period", "reference", "code", "astra", "change", "band_code",
           "band_astra", "note")


def _f(v, pct=False):
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.2f}"
    return str(v)


def rows_for(match: str, c: dict | None, a: dict | None, cost: dict | None = None) -> list[dict]:
    """Scorecard rows for one match from score_match() outputs (c = Code alone, a = after Astra or None)."""
    rows = []
    if c is None:
        rows.append({"match": match, "block": "Status", "item": "Automatic tagging", "code": "not run",
                     "astra": PENDING, "note": "no match footage reachable for this run"})
        return rows
    aa = a or {}
    ed = c.get("edited_footage")
    if ed:
        rows.append({"match": match, "block": "Status", "item": "Footage", "code": "edited film",
                     "astra": "same footage",
                     "note": (ed.get("note") or "Scored on Afritech's edited film with overlays")
                     + f"; scored only what it shows: {ed.get('key_moments_shown')} key moments"})
    if isinstance(c.get("counts"), dict):
        rows.append({"match": match, "block": "Event tagging", "item": "team totals", "code": "not scored",
                     "astra": "not scored", "note": c["counts"].get("not_scored", "")})
    elif c.get("mode") == "events":
        for et, s in sorted(c.get("events", {}).items()):
            sa = aa.get("events", {}).get(et, {})
            rows.append({"match": match, "block": "Event tagging", "item": f"F1 {et}", "reference": s["n_ref"],
                         "code": _f(s["f1"]), "astra": _f(sa.get("f1")) if a else PENDING,
                         "change": _f(sa["f1"] - s["f1"]) if a and None not in (sa.get("f1"), s["f1"]) else "",
                         "band_code": s["band"], "band_astra": sa.get("band", PENDING) if a else PENDING})
        loc = c.get("location", {})
        rows.append({"match": match, "block": "Positions", "item": "event location, median metres",
                     "code": _f(loc.get("median_m")), "astra": _f(aa.get("location", {}).get("median_m")) if a else PENDING,
                     "note": f"share within 5 m: {_f(loc.get('share_within_5m'))}; n = {loc.get('n')}"})
    else:
        for r in c.get("counts", []):
            ra = next((x for x in aa.get("counts", []) if (x["metric"], x["team"], x["period"]) ==
                       (r["metric"], r["team"], r["period"])), {})
            rows.append({"match": match, "block": "Event tagging", "item": r["metric"], "team": r["team"],
                         "period": r["period"], "reference": r["value"], "code": _f(r["machine"]),
                         "astra": _f(ra.get("machine")) if a else PENDING, "band_code": r["band"],
                         "band_astra": ra.get("band", PENDING) if a else PENDING,
                         "note": f"agreement {_f(r['agreement'])}" if r["agreement"] is not None else ""})
    km = c.get("key_moments", {})
    rows.append({"match": match, "block": "Match story", "item": "timeline recall", "reference": km.get("n"),
                 "code": _f(km.get("recall")), "astra": _f(aa.get("key_moments", {}).get("recall")) if a else PENDING,
                 "note": f"in order {_f(km.get('in_order_share'))}; score state {_f(km.get('score_state_share'))}"})
    v = c.get("verdict", {})
    rows.append({"match": match, "block": "Match story", "item": "verdict agreement (0-3)",
                 "code": _f(v.get("score")) if v.get("score") is not None else "no verdict printed",
                 "astra": _f(aa.get("verdict", {}).get("score")) if a else PENDING,
                 "note": f"machine: {v.get('machine_text') or '-'} | reference: {v.get('reference_text') or '-'}"})
    pl = c.get("plausibility")
    if pl:
        rows.append({"match": match, "block": "Positions", "item": "plausibility", "code": "pass" if pl["pass"] else "fail",
                     "note": f"over 11: {pl['teams_over_11']}; off pitch: {pl['players_off_pitch']}; "
                             f"speed: {pl['speed_over_10_5']}; goalkeeper: {pl['goalkeeper_out_of_half']}"})
    for sh in c.get("shapes", []) or []:
        rows.append({"match": match, "block": "Positions", "item": f"shape {sh['published']}", "team": sh["team"],
                     "code": sh["result"]})
    reg = (c.get("registration") or {}).get("per_period", {})
    for p, r in reg.items():
        rows.append({"match": match, "block": "Positions", "item": "reprojection error, metres", "period": p,
                     "code": f"median {_f(r['median_m'])}, p90 {_f(r['p90_m'])}", "note": f"{r['refused']} frames refused"})
    comp = c.get("compute") or {}
    rows.append({"match": match, "block": "Cost and time", "item": "Claude Code compute, minutes per match hour",
                 "code": _f(comp.get("wall_min_per_match_hour")),
                 "astra": (cost or {}).get("astra_per_match_hour", PENDING) if a else PENDING,
                 "note": (cost or {}).get("note", "")})
    return rows


def write_csv(rows: list[dict], path: str) -> None:
    write_rows(path, COLUMNS, rows)


def render_pdf(rows: list[dict], verdict: str, path: str, top_corrections: list[dict] | None = None,
               logo: str | None = None) -> None:
    """One A4 page. Tables are cut to what fits; the CSV holds every row."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    import textwrap
    for fp in _static_fonts():
        font_manager.fontManager.addfont(fp)
        plt.rcParams["font.family"] = "Montserrat"
    fig = plt.figure(figsize=(8.27, 11.69), facecolor=PAGE)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    y = 0.965
    ax.text(0.05, y, "AFRITECH SPORTS · ASTRA MATCHIQ TEST · SCORECARD", fontsize=8, color=GREEN, weight="bold")
    y -= 0.03
    lines = textwrap.wrap(verdict, 78)
    ax.text(0.05, y, "\n".join(lines), fontsize=11.5, color=NAVY, weight="bold", va="top", linespacing=1.4)
    y -= 0.03 + 0.019 * len(lines)
    for block in ("Status", "Event tagging", "Match story", "Positions", "Cost and time"):
        br = [r for r in rows if r.get("block") == block]
        if not br:
            continue
        ax.add_patch(plt.Rectangle((0.04, y - 0.004), 0.92, 0.024, color=NAVY))
        ax.text(0.05, y + 0.004, block.upper(), fontsize=8, color="white", weight="bold")
        ax.text(0.62, y + 0.004, "CLAUDE CODE", fontsize=7, color="#7FD39B", weight="bold")
        ax.text(0.78, y + 0.004, "WITH ASTRA", fontsize=7, color="#7FD39B", weight="bold")
        y -= 0.024
        for r in br[:14]:
            ax.add_patch(plt.Rectangle((0.04, y - 0.004), 0.92, 0.02, color=CARD))
            label = " · ".join(x for x in (r.get("match", ""), r.get("item", ""), r.get("team", ""),
                                            r.get("period", "")) if x)
            ax.text(0.05, y + 0.002, label[:70], fontsize=7, color=INK)
            ax.text(0.62, y + 0.002, str(r.get("code", ""))[:22], fontsize=7, color=INK, weight="bold")
            ax.text(0.78, y + 0.002, str(r.get("astra", ""))[:22], fontsize=7, color="#106A30")
            if r.get("note"):
                y -= 0.017
                ax.text(0.06, y + 0.004, str(r["note"])[:110], fontsize=6.5, color="#4A5878", style="italic")
            y -= 0.021
            if y < 0.16:
                break
        y -= 0.012
        if y < 0.16:
            break
    ax.text(0.05, 0.12, "THREE CORRECTIONS THAT MATTERED MOST", fontsize=8, color=GREEN, weight="bold")
    tc = top_corrections or []
    if not tc:
        ax.text(0.05, 0.10, "Filled in at stage 3, " + PENDING + ".", fontsize=8, color=INK)
    for i, r in enumerate(tc[:3]):
        ax.text(0.05, 0.10 - i * 0.018, f"{i + 1}. {r.get('class', '')}: {r.get('field', '')} on {r.get('tag_id', '')}"
                f" ({(r.get('reason') or '')[:80]})", fontsize=7, color=INK)
    ax.text(0.05, 0.045, "\n".join(textwrap.wrap(SOURCE_LINE, 150)), fontsize=6.3, color=INK, va="top")
    ax.text(0.05, 0.012, "Afritech Sports · andrewrukidi@gmail.com · WhatsApp +254 723 859 787 · +1 404 578 9519",
            fontsize=6.3, color=NAVY)
    if logo and os.path.exists(logo):
        import matplotlib.image as mpimg
        img = mpimg.imread(logo)
        fig.add_axes([0.83, 0.935, 0.12, 0.05]).imshow(img)
        fig.axes[-1].set_axis_off()
    fig.savefig(path, facecolor=PAGE)
    plt.close(fig)


def _static_fonts() -> list[str]:
    """Matplotlib draws a variable font at its lightest weight only, so cut static Regular and Bold once."""
    import tempfile
    src = os.path.join(os.path.dirname(__file__), "..", "assets", "fonts", "Montserrat-VF.ttf")
    if not os.path.exists(src):
        return []
    out_dir = os.path.join(tempfile.gettempdir(), "afritech-montserrat")
    os.makedirs(out_dir, exist_ok=True)
    out = []
    for name, wght in (("Regular", 400), ("Bold", 700)):
        fp = os.path.join(out_dir, f"Montserrat-{name}.ttf")
        if not os.path.exists(fp):
            try:
                from fontTools.ttLib import TTFont
                from fontTools.varLib.instancer import instantiateVariableFont
                f = instantiateVariableFont(TTFont(src), {"wght": wght})
                f["name"].setName(name, 2, 3, 1, 0x409)
                f["OS/2"].usWeightClass = wght
                f.save(fp)
            except Exception:
                return [src]
        out.append(fp)
    return out
