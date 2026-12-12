# Worked example: the key-moment layer

The brief asked for NK Trnje v NK Lokomotiva. That footage sits on Pixellot, which this build machine
cannot reach, and no copy is in any repository, so the example runs on two lawful sources instead.

## A. Croatia 3-5 Spain, Euro 2020 round of 16 (StatsBomb Open Data 360)

`python examples/worked_example_360.py --cache <folder> --out docs/worked-example/croatia-spain-360`

* Every goal with a 360 freeze frame (7 of 8; the 20th-minute own goal has no frame and is not drawn)
  and the ten completed passes that bypassed the most opponents (one per passer, no goal kicks or
  goalkeeper distribution), each in `carousel` and `navy` format, plus one `overlay` PNG.
* `index.html`: the "Find the moment" filter over those 17 moments (open it offline).
* `players_bypassed_all_passes.json`: the read for all 1,028 completed passes with a frame.
* `VALIDATION.md`: players bypassed checked against an independent count on 10 actions, 10 of 10 agree.
* Runs in about 30 seconds on 4 CPU cores.

## B. The automatic pipeline on broadcast key frames (Japan v Nigeria, U-17 Women's World Cup final)

`AFRITECH_MODEL_DIR=<models> python examples/worked_example_auto.py --dashboard <page> --out docs/worked-example/japan-nigeria-auto`

The nine key frames already on the published dashboard go through detect, pitch calibration, team
split and pitch coordinates. `report.json` lists every frame: what was placed, what was left out and why.

* 3 of 9 frames pass the calibration bar (0.85); the other 6 are left out with their reason
  (too few pitch lines in a tight close-up, or the lines did not agree). Nothing is filled in by hand.
* Placed: 6, 10 and 14 players; 2 to 4 people per frame left out (kit not clear or below the confidence bar).
* Ball detected in 1 of the 3 kept frames. No shirt number was legible at broadcast size.
* Compute: about 5.5 s per frame on 4 CPU cores with no GPU. One frame per second of ball in play
  (about 55 minutes) is about 3,300 frames, so roughly **5 hours of CPU per match** on this machine; a
  single consumer GPU brings the detector part down by an order of magnitude.
* The three kept frames are on the match page under Goals and video, "Find the moment", in four languages.

What the automatic layer cannot replace: EPTS accuracy from one camera, players off screen,
unreadable numbers, and the broadcaster's rights in the footage (diagrams only are published).
