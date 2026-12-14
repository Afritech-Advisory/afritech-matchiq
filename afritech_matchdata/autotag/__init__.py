"""afritech_matchdata.autotag: whole-match automatic tagging, scoring and the Astra hand-off (Astra MatchIQ test).

    run     full-match video -> tags, timeline, numbers, key frames, run record   (pipeline.py)
    score   tags v a verified MatchIQ reference, SCORECARD_METHOD.md v1.0        (score.py)
    pack    the blind hand-off pack Astra reads without code                     (pack.py)
    finish  stage 3: Astra's corrections scored, verified numbers, scorecard     (finish.py)
"""
