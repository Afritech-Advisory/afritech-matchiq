"""National-team attack and defence ratings (senior men's internationals).

Every national side gets an attack rating, a defence rating and an overall rating (the World
Football Elo method, kept as the benchmark). MatchIQ pre-match, post-match and dossier work read
opponent strength from here:

    from afritech_matchdata.ratings import match_preview, match_vs_expectation, opponent_adjusted

Method (internal names): offensive-defensive Elo after C. Rennó-Costa, "Offensive-Defensive Elo
Ratings for Tactical Analytics in International Football", arXiv:2612.25619 (2026), whose library
github.com/cesarrennocosta/multielo-football (MIT) we check against and port two variants of.
Data: github.com/martj42/international_results (CC0), pinned in data/ratings/source.lock.json.
Client wording: "attack rating" and "defence rating" only. See README.md in this folder.
"""
from .hooks import match_preview, match_vs_expectation, opponent_adjusted, snapshot

__all__ = ["match_preview", "match_vs_expectation", "opponent_adjusted", "snapshot"]
