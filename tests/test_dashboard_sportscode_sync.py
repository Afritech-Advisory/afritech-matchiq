import itertools
import re

import pytest

from afritech_matchdata.dashboard import chip_values, js_filter_reference, moments_table, query, section_html
from afritech_matchdata.sportscode import build_xml, keyframe_moments_to_items
from afritech_matchdata.sync import SyncSkipped, sync_match, try_sync

PX = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
M = [
    dict(id="a", match_id="m", period=1, game_clock="10:00", phase="build-up", team="A", player="P1", title="t", read="r",
         opponents_bypassed=5, cutback="none", checked_before_receiving="yes", source="360", still=PX, clip=None),
    dict(id="b", match_id="m", period=2, game_clock="50:00", phase="final third", team="A", player="P2", title="t", read="r",
         opponents_bypassed=None, cutback="available", checked_before_receiving="not visible", source="auto_video", still=PX, clip=None),
    dict(id="c", match_id="m", period=3, game_clock="95:10", phase="final third", team="B", player=None, title="t", read="r",
         opponents_bypassed=2, cutback=None, checked_before_receiving=None, source="auto_video", still=PX, clip=None),
]


def test_duckdb_query_matches_page_filter():
    con = moments_table(M)
    rows = query(con)
    assert [r["id"] for r in rows] == ["a", "b", "c"]
    for phase, team, mb, cb, ck in itertools.product([None, "final third"], [None, "A"], [None, 1, 3], [None, True], [None, True]):
        sql = [r["id"] for r in query(con, phase=phase, team=team, min_bypassed=mb, cutback=cb, checked=ck)]
        assert sql == js_filter_reference(rows, phase=phase, team=team, min_bypassed=mb, cutback=cb, checked=ck)


def test_chips_hidden_without_data():
    con = moments_table([dict(M[2])])
    ch = chip_values(con)
    assert ch["cutback"] is False and ch["checked"] is False and ch["bypassed"] == [1]


def test_section_has_no_outside_requests():
    s = section_html(M)
    assert not re.search(r"(src|href)=\"https?://", s)
    assert "Find the moment" in s and "Checked before receiving" in s


def test_sportscode_period_aware():
    items = keyframe_moments_to_items([{"period": 2, "game_clock": "50:00", "title": "x", "phase": "p"}])
    xml = build_xml(items, {1: 100.0, 2: 3000.0})
    assert "<start>3295.00</start>" in xml and "<text>2</text>" in xml
    with pytest.raises(ValueError, match="period 2"):
        build_xml(items, {1: 100.0})


def test_sync_never_fabricated():
    with pytest.raises(SyncSkipped, match="never fabricate"):
        sync_match(tracking_path=None, event_path="events.json")
    game, msg = try_sync(tracking_path="t.csv", event_path=None)
    assert game is None and "no event data" in msg


def test_inject_inside_a_tab_and_replace():
    from afritech_matchdata.dashboard import inject
    page = '<body><section id="goals" class="section"><p>g</p></section><section id="sources">s</section></body>'
    one = inject(page, "<!-- ftm:start -->X<!-- ftm:end -->", inside="goals")
    assert one.index("X") < one.index('</section><section id="sources"')
    two = inject(one, "<!-- ftm:start -->Y<!-- ftm:end -->", inside="goals")
    assert "X" not in two and two.count("ftm:start") == 1


def test_clip_var_reuses_page_clips_without_a_second_copy():
    s = section_html([{**M[0], "clip": "39"}], clip_var="EMBEDDED_GOAL_MEDIA")
    assert "EMBEDDED_GOAL_MEDIA[id]" in s and 'id="ftm-clip-' not in s
    with pytest.raises(ValueError):
        section_html(M, clip_var="x;alert(1)")
