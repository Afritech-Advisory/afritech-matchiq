import io

import pytest

from afritech_matchdata.keyframe import Ball, KeyFrame, KeyFrameError, Player
from afritech_matchdata.tags import TagFormatError, read_tags, write_tags

V10 = """match_id,period,minute,second,team,jersey,player,event,outcome,x,y,end_x,end_y,video_time_s,notes
m1,1,12,5,Trnje,14,,pass,complete,40,50,70,45,800.5,
m1,3,95,0,Trnje,,,shot,saved,88,50,,,,
m1,2,60,30,Lok,9,,overload,,50,50,,,,
"""


def test_v10_loads_with_v11_fields_empty():
    tags = read_tags(io.StringIO(V10))
    assert len(tags) == 3
    t = tags[0]
    assert t.format_version == "1.0" and t.cutback is None and t.checked_before_receiving is None
    assert tags[1].jersey is None and tags[1].period == 3        # blank jersey, extra time
    assert tags[2].known_event is False                           # unnamed event type kept
    assert t.possession is None and t.ball_state is None


def test_roundtrip_v10_to_v11():
    tags = read_tags(io.StringIO(V10))
    tags[0].cutback = "taken"
    tags[0].checked_before_receiving = "not visible"
    tags[0].source, tags[0].confidence = "auto_video", 0.8
    buf = io.StringIO()
    write_tags(tags, buf)
    back = read_tags(io.StringIO(buf.getvalue()))
    assert back[0].format_version == "1.1" and back[0].cutback == "taken"
    assert back[0].checked_before_receiving == "not visible" and back[0].confidence == 0.8
    assert [b.match_seconds() for b in back] == [t.match_seconds() for t in tags]


@pytest.mark.parametrize("bad,msg", [
    ("match_id,period\nm,1\n", "missing required"),
    (V10.replace("m1,1,12,5", "m1,7,12,5", 1), "period"),
    (V10.replace(",40,50,70,45", ",140,50,70,45", 1), "off the Opta"),
    ("match_id,period,minute,second,team,event,cutback\nm,1,1,1,A,pass,maybe\n", "allowed"),
    ("match_id,period,minute,second,team,event,source\nm,1,1,1,A,pass,auto_video\n", "confidence"),
])
def test_bad_files_rejected_clearly(bad, msg):
    with pytest.raises(TagFormatError, match=msg):
        read_tags(io.StringIO(bad))


def kf(**kw):
    base = dict(match_id="m", period=1, source="auto_video", players=[Player("A", 50, 30, confidence=0.9)],
                ball=Ball(52, 31, confidence=0.7), confidence="estimated", team_in_possession="A")
    base.update(kw)
    return KeyFrame(**base)


def test_keyframe_roundtrip_json_and_opta():
    k = kf().validate()
    assert KeyFrame.from_json(k.to_json()).to_dict() == k.to_dict()
    back = KeyFrame.from_opta(k.to_opta())
    assert abs(back.players[0].x - 50) < 1e-6 and abs(back.players[0].y - 30) < 1e-6
    cdf = k.to_cdf()
    assert cdf["teams"][0]["players"][0]["x"] == pytest.approx(50 - 52.5)


def test_keyframe_rules():
    with pytest.raises(KeyFrameError, match="estimated"):
        kf(confidence="measured").validate()
    with pytest.raises(KeyFrameError, match="left out"):
        kf(players=[Player("A", 50, 30, confidence=0.3)]).validate()
    with pytest.raises(KeyFrameError, match="off the"):
        kf(players=[Player("A", 150, 30)]).validate()
    assert kf(ball=None).validate().ball is None
