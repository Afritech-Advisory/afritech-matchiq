import pytest

from afritech_matchdata.keyframe import Ball, KeyFrame, Player
from afritech_matchdata.telestration import (CueBudgetError, Focus, Movement, Space, Still, Structure, Time,
                                             render_sequence, render_still)


def kf():
    ps = [Player("B", x, y) for x, y in [(70, 14), (72, 26), (73, 40), (71, 54), (85, 30), (86, 40), (60, 34)]]
    ps += [Player("A", 50, 34, actor=True, name="Player A"), Player("A", 78, 30)]
    return KeyFrame("t", 1, "360", ps, Ball(50, 34), confidence="measured", team_in_possession="A").validate()


def test_budget_raises():
    f = kf()
    with pytest.raises(CueBudgetError):
        render_still(Still(f, [Space(half_space="left"), Structure(team="B")], "x"))
    with pytest.raises(CueBudgetError):
        render_still(Still(f, [Focus(player=f.players[7]), Movement(path=[(50, 34), (78, 30)])], "x"))


@pytest.mark.parametrize("fmt,size", [("carousel", (1920, 1080)), ("navy", (1920, 1080)), ("overlay", (1920, 1080))])
def test_formats_render(fmt, size):
    f = kf()
    im = render_still(Still(f, [Structure(team="B"), Movement(path=[(50, 34), (78, 30)], label="4 opponents bypassed"),
                                Time(clock="12:05")], "The pass beats the back four", headline="Lines broken",
                            tag="Lines broken", facts=[("4", "opponents bypassed")]), fmt)
    assert im.size == size
    if fmt == "overlay":
        assert im.mode == "RGBA" and im.getextrema()[3][0] == 0     # transparent background


def test_read_line_required():
    with pytest.raises(ValueError, match="READ"):
        render_still(Still(kf(), [Time(clock="1:00")], ""))


def test_sequence_one_cue_at_a_time():
    f = kf()
    imgs = render_sequence(f, [Structure(team="B"), Space(half_space="left"), Movement(path=[(50, 34), (78, 30)]),
                               Time(clock="1:00")], "Build-up", headline="Build-up")
    assert len(imgs) == 3


def test_diagram_has_no_words_but_keeps_cues():
    from afritech_matchdata.telestration import render_diagram
    f = kf()
    s = Still(f, [Space(zone=(88.5, 13.84, 105, 54.16), label="In the box"), Time(freeze=1, clock="9'")], "x: y")
    img = render_diagram(s)
    assert img.size == (960, 540)


def test_labels_never_overlap():
    from PIL import Image, ImageDraw
    from afritech_matchdata.telestration import _pill, font
    img = Image.new("RGBA", (400, 300))
    d = ImageDraw.Draw(img)
    taken = []
    a = _pill(d, (200, 150), "first label", font(15, 700), "#041448", "#FFFFFF", taken=taken)
    b = _pill(d, (205, 152), "second label", font(15, 700), "#041448", "#FFFFFF", taken=taken)
    assert not (a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3])
