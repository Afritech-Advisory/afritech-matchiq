"""afritech_matchdata: the Afritech Sports key-moment layer.

KeyFrame schema v1, tag format v1.1, pitch geometry (players bypassed, lines, half-spaces,
reach maps), the five-layer telestration renderer, the automatic key-frame pipeline and the
"Find the moment" dashboard filter. BSD-3-Clause, see LICENSE.

Every automatic output carries a confidence value and the source label SOURCE_LABEL.
Nothing in this package asks a person to place a player or tag a moment.
"""
__version__ = "1.0.0"
SOURCE_LABEL = "Estimated automatically from match video by Afritech Sports"
PITCH_LENGTH = 105.0
PITCH_WIDTH = 68.0
