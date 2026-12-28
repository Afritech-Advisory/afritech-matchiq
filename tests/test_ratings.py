"""National-team ratings: updates, name mapping, probabilities, reproduction of the brief's table,
output files, DuckDB, hooks and client wording."""
import json
import math

import numpy as np
import pandas as pd
import pytest

from afritech_matchdata.ratings import data, evaluate as E, hooks, models, outputs
from afritech_matchdata.ratings.db import african_table, ratings_connection
from afritech_matchdata.ratings.probability import OrderedLogit, grid_outcome, score_grid
from afritech_matchdata.ratings.teams import CAF


def frame(rows):
    return pd.DataFrame(rows, columns=["date", "home_team", "away_team", "home_score", "away_score",
                                       "tournament", "neutral"]).assign(date=lambda d: pd.to_datetime(d["date"]))


@pytest.fixture(scope="module")
def results():
    df, _ = data.load_results(cutoff=E.REFERENCE_CUTOFF)
    return df


# --- rating updates -------------------------------------------------------------------------------

@pytest.mark.parametrize("t,k", [
    ("FIFA World Cup", 60), ("African Cup of Nations", 50), ("UEFA Euro", 50), ("Copa América", 50),
    ("AFC Asian Cup", 50), ("Gold Cup", 50), ("Oceania Nations Cup", 50), ("Confederations Cup", 50),
    ("CONCACAF Championship", 50), ("FIFA World Cup qualification", 40),
    ("African Cup of Nations qualification", 40), ("UEFA Nations League", 40), ("CONCACAF Nations League", 40),
    ("COSAFA Cup", 30), ("African Nations Championship", 30), ("Friendly", 20)])
def test_competition_k(t, k):
    assert models.competition_k(t) == k


def test_goal_multiplier():
    assert [models.goal_multiplier(m) for m in (0, 1, 2, 3, 4, -5)] == [1, 1, 1.5, 14 / 8, 15 / 8, 2.0]


def test_single_elo_one_match():
    run = models.single_elo(frame([("2020-01-01", "A", "B", 1, 0, "Friendly", False)]))
    we = 1 / (10 ** (-100 / 400) + 1)
    delta = 20 * 1.25 * (1 - we)
    final = run.final.set_index("team")["elo"]
    assert final["A"] == pytest.approx(1500 + delta)
    assert final["B"] == pytest.approx(1500 - delta)
    assert run.history["elo_dr"].iloc[0] == 100


def test_single_elo_neutral_big_win():
    run = models.single_elo(frame([("2020-01-01", "A", "B", 4, 0, "FIFA World Cup", True)]))
    delta = 60 * 1.25 * (15 / 8) * 0.5
    assert run.final.set_index("team")["elo"]["A"] == pytest.approx(1500 + delta)


def test_split_elo_one_match():
    run = models.split_elo(frame([("2020-01-01", "A", "B", 2, 0, "FIFA World Cup", True)]))
    f = run.final.set_index("team")
    w = 60 / 40
    assert run.history["xg_home"].iloc[0] == pytest.approx(1.3)
    assert f.loc["A", "attack"] == pytest.approx(8 * w * (2 - 1.3))
    assert f.loc["B", "defence"] == pytest.approx(-8 * w * (2 - 1.3))
    assert f.loc["B", "attack"] == pytest.approx(8 * w * (0 - 1.3))
    assert f.loc["A", "defence"] == pytest.approx(8 * w * 1.3)
    assert run.state["mu"] == pytest.approx(math.log(1.3) + 0.002 * ((2 - 1.3) + (0 - 1.3)) / 2)
    assert run.state["h"] == pytest.approx(0.25)          # neutral ground: home term unchanged


def test_split_elo_home_term_and_cap():
    run = models.split_elo(frame([("2020-01-01", "A", "B", 12, 0, "Friendly", False)]))
    lam = 1.3 * math.exp(0.25)
    assert run.history["xg_home"].iloc[0] == pytest.approx(lam)
    assert run.history["xg_away"].iloc[0] == pytest.approx(1.3)
    f = run.final.set_index("team")
    assert f.loc["A", "attack"] == pytest.approx(8 * 0.5 * (8 - lam))   # 12 goals count as 8
    assert run.state["h"] == pytest.approx(0.25 + 0.002 * ((8 - lam) - (0 - 1.3)) / 2)


def test_split_elo_expected_goals_follow_ratings():
    df = frame([("2020-01-01", "A", "B", 3, 0, "Friendly", True), ("2020-02-01", "A", "B", 0, 0, "Friendly", True)])
    h = models.split_elo(df).history
    assert h["xg_home"].iloc[1] > h["xg_home"].iloc[0]
    assert h["xg_away"].iloc[1] < h["xg_away"].iloc[0]


@pytest.mark.parametrize("variant", models.VARIANTS)
def test_variants_run(results, variant):
    run = models.split_elo(results.tail(500), variant)
    assert np.isfinite(run.history[["xg_home", "xg_away", "mu", "h"]].to_numpy()).all()


def test_unknown_variant():
    with pytest.raises(ValueError):
        models.split_elo(frame([("2020-01-01", "A", "B", 1, 0, "Friendly", False)]), "nope")


# --- data ingest ----------------------------------------------------------------------------------

def test_lock_verifies():
    data.verify()
    lock = data.read_lock()
    assert len(lock["commit"]) == 40 and set(lock["files"]) == set(data.FILES)


def test_former_names_mapped():
    former = data.load_former_names()
    df = frame([("1975-01-01", "Zaïre", "Dahomey", 1, 0, "Friendly", False),
                ("1960-01-01", "Upper Volta", "Gold Coast", 0, 0, "Friendly", False),
                ("2010-01-01", "Swaziland", "Kenya", 0, 0, "Friendly", False)])
    out, n = data.map_former_names(df, former)
    assert out[["home_team", "away_team"]].values.tolist() == [
        ["DR Congo", "Benin"], ["Burkina Faso", "Ghana"], ["Eswatini", "Kenya"]]
    assert n == 5


def test_former_names_chain_and_loop():
    former = pd.DataFrame({"current": ["C", "B", "X", "Y"], "former": ["B", "A", "Y", "X"],
                           "start_date": pd.Timestamp("1900-01-01"), "end_date": pd.Timestamp("1950-01-01")})
    out, _ = data.map_former_names(frame([("1920-01-01", "A", "Z", 0, 0, "Friendly", False)]), former)
    assert out["home_team"].iloc[0] == "C"
    data.map_former_names(frame([("1920-01-01", "X", "Z", 0, 0, "Friendly", False)]), former)  # no hang


def test_load_results_is_defensive(tmp_path):
    csv = tmp_path / "results.csv"
    csv.write_text(
        "date,home_team,away_team,home_score,away_score,tournament,city,country,neutral\n"
        "2020-01-01,Kenya,Uganda,1,0,Friendly,Nairobi,Kenya,FALSE\n"
        "2020-01-02,Kenya,Uganda,,,Friendly,Nairobi,Kenya,FALSE\n"
        "2020-01-03,=HYPERLINK(1),Uganda,1,0,Friendly,x,y,FALSE\n"
        "not a date,Kenya,Uganda,1,0,Friendly,x,y,FALSE\n"
        "2020-01-04,Kenya,Uganda,-1,0,Friendly,x,y,FALSE\n"
        "2020-01-05,Dahomey,Uganda,2,2,Friendly,x,y,TRUE\n", encoding="utf-8")
    df, rep = data.load_results(csv)
    assert rep.rows_read == 6 and rep.dropped_missing_score == 1 and rep.dropped_bad_field == 3
    assert df["home_team"].tolist() == ["Kenya", "Benin"] and rep.renamed == 1
    assert df["neutral"].tolist() == [False, True]


def test_source_file_shape(results):
    assert len(results) == 50093 and results["date"].max() == pd.Timestamp("2026-11-17")
    afcon = results[results["tournament"].str.startswith("African Cup of Nations")]
    assert set(afcon["home_team"]) | set(afcon["away_team"]) == CAF


# --- probabilities --------------------------------------------------------------------------------

def test_ordered_logit_rows_sum_to_one():
    p = OrderedLogit(-0.7, 0.5, 1.9).predict(np.linspace(-5, 5, 101))
    assert np.allclose(p.sum(axis=1), 1) and (p > 0).all()
    assert (np.diff(p[:, 0]) > 0).all() and (np.diff(p[:, 2]) < 0).all()


@pytest.mark.parametrize("lh,la", [(0.2, 3.5), (1.3, 1.3), (4.0, 0.4)])
def test_score_grid_sums_to_one(lh, la):
    g = score_grid(lh, la)
    assert g.sum() == pytest.approx(1) and sum(grid_outcome(g)) == pytest.approx(1)


def test_history_odds_sum_to_one():
    h = pd.read_parquet(data.ratings_dir() / f"{outputs.HISTORY}.parquet")
    for cols in (["p_home", "p_draw", "p_away"], ["p_home_overall", "p_draw_overall", "p_away_overall"]):
        assert np.allclose(h[cols].sum(axis=1), 1)


# --- reproduction of the brief's table ------------------------------------------------------------

def test_reproduces_reference_table(results):
    t = E.table(results, E.fit_single(results), E.fit_split(results, models.DEFAULT_VARIANT))
    assert E.check_reference(t) == []
    gap = t.set_index("group").loc["All internationals"]
    ref = E.REFERENCE_BOOTSTRAP["All internationals"]
    assert abs(gap["gap"] - ref[0]) <= E.TOLERANCE and gap["gap_lo"] > 0


def test_bootstrap_is_deterministic():
    a, b = np.random.default_rng(1).random(300), np.random.default_rng(2).random(300)
    assert E.bootstrap_gap(a, b, n=200) == E.bootstrap_gap(a, b, n=200)


# --- outputs and DuckDB ---------------------------------------------------------------------------

def test_committed_outputs_are_current(results, tmp_path):
    outputs.build(results, out_dir=tmp_path)
    built, kept = ([(d / name).read_text(encoding="utf-8") for name in (f"{outputs.LATEST}.csv", outputs.MODEL)]
                   for d in (tmp_path, data.ratings_dir()))
    assert built[0] == kept[0], outputs.LATEST
    _same_model(json.loads(built[1]), json.loads(kept[1]))


def _same_model(built, kept, where="model"):
    """Everything exact, but fitted numbers to one part in a million: the optimiser's last digits (from the eighth
    decimal) depend on the processor the test runs on."""
    if isinstance(kept, dict):
        assert built.keys() == kept.keys(), where
        for k in kept:
            _same_model(built[k], kept[k], f"{where}.{k}")
    elif isinstance(kept, float):
        assert built == pytest.approx(kept, rel=1e-6, abs=0), where
    else:
        assert built == kept, where


def test_a_changed_model_is_still_noticed():
    kept = json.loads((data.ratings_dir() / outputs.MODEL).read_text(encoding="utf-8"))
    for changed in ({**kept, "matches": kept["matches"] + 1}, {**kept, "as_of": "2026-01-01"},
                    {**kept, "goals_map_overall": {**kept["goals_map_overall"], "a": kept["goals_map_overall"]["a"] * 1.00001}}):
        with pytest.raises(AssertionError):
            _same_model(changed, kept)


def test_latest_table():
    t = pd.read_parquet(data.ratings_dir() / f"{outputs.LATEST}.parquet")
    assert t["team"].is_unique and t["african"].sum() == 54
    assert (t["settled"] == (t["matches_4y"] >= 25)).all()
    active = t[t["matches_4y"] > 0]
    assert active["rank_world_defence"].notna().all() and t.loc[t["matches_4y"] == 0, "rank_world_defence"].isna().all()
    assert sorted(active.loc[active["african"], "rank_africa_attack"].astype(int)) == list(range(1, 1 + active["african"].sum()))
    # goals_for rises with attack, goals_against falls with defence
    assert active["attack"].corr(active["goals_for"], method="spearman") == pytest.approx(1)
    assert active["defence"].corr(active["goals_against"], method="spearman") == pytest.approx(-1)


def test_duckdb_reads_outputs():
    con = ratings_connection()
    n, = con.execute("SELECT count(*) FROM national_ratings_history").fetchone()
    assert n == 50093
    rows = african_table()
    assert rows and all(r["team"] in CAF for r in rows)
    assert [r["rank_africa_defence"] for r in rows] == sorted(r["rank_africa_defence"] for r in rows)


# --- hooks ----------------------------------------------------------------------------------------

def test_match_preview():
    p = hooks.match_preview("Morocco", "Nigeria", "2026-12-21", neutral=True)
    assert sum(p["odds"].values()) == pytest.approx(1)
    assert p["expected_goals"]["home"] > 0 and len(p["most_likely_scores"]) == 3
    t = pd.read_parquet(data.ratings_dir() / f"{outputs.LATEST}.parquet").set_index("team")
    assert p["defence_rank_world"]["home"] == t.loc["Morocco", "rank_world_defence"]


def test_low_scoring_flag():
    t = pd.read_parquet(data.ratings_dir() / f"{outputs.LATEST}.parquet")
    top = t.sort_values("rank_world_defence")["team"].tolist()
    assert hooks.match_preview(top[0], top[1], "2026-12-21", True)["low_scoring"] is True
    low = t[t["rank_world_defence"] > 100]["team"].tolist()
    assert hooks.match_preview(top[0], low[0], "2026-12-21", True)["low_scoring"] is False


def test_preview_uses_ratings_before_the_date():
    h = pd.read_parquet(data.ratings_dir() / f"{outputs.HISTORY}.parquet")
    row = h[(h["date"] == "2026-11-17") & (h["home_team"] == "Iraq")].iloc[0]
    p = hooks.match_preview("Iraq", "Iran", "2026-11-17", neutral=bool(row["neutral"]))
    snap = hooks.snapshot("2026-11-17")
    assert snap.table.loc["Iraq", "attack"] == pytest.approx(row["attack_home"])
    assert snap.table.loc["Iran", "defence"] == pytest.approx(row["defence_away"])
    # the base rate is taken before the day's first match (about 40 matches that day), so expected
    # goals differ from the match's own only by that day's drift in the base rate
    assert snap.mu == pytest.approx(h[h["date"] == "2026-11-17"]["base_rate"].iloc[0])
    assert p["expected_goals"]["home"] == pytest.approx(row["xg_home"], rel=0.02)
    assert p["expected_goals"]["away"] == pytest.approx(row["xg_away"], rel=0.02)


def test_match_vs_expectation():
    r = hooks.match_vs_expectation("Iraq", "Iran", "2026-11-17", 1, 1)
    assert r["in_results_file"] is True
    assert r["goals_minus_expected"]["home"] == pytest.approx(1 - r["expected_goals"]["home"])
    assert 0 < r["probability_of_score"] < 1


def test_opponent_adjusted():
    r = hooks.opponent_adjusted([
        {"date": "2025-03-21", "team": "Nigeria", "opponent": "Rwanda", "goals": 1},
        {"date": "2025-03-25", "team": "Nigeria", "opponent": "Zimbabwe", "goals": 2},
        {"date": "2025-06-06", "team": "Nigeria", "opponent": "Russia", "goals": 0, "role": "defender"}])
    m, s = r["matches"], r["summary"]
    assert len(m) == 3 and s["goals"] == 3
    expected = (m["opponent_defence_rank"].iloc[0] * 1 + m["opponent_defence_rank"].iloc[1] * 2) / 3
    assert s["goal_weighted_opponent_defence_rank"] == pytest.approx(expected)


def test_unknown_team_suggests():
    with pytest.raises(ValueError, match="Nigeria"):
        hooks.match_preview("Nigria", "Ghana", "2026-12-21")


# --- client wording -------------------------------------------------------------------------------

FORBIDDEN = ("elo", "multielo", "2elood", "renn", "arxiv")


def _words(obj) -> str:
    return json.dumps(obj, default=str).lower()


def test_client_facing_outputs_say_attack_and_defence_only():
    outs = [hooks.match_preview("Ghana", "Senegal", "2026-12-21"),
            hooks.match_vs_expectation("Iraq", "Iran", "2026-11-17", 1, 1),
            hooks.opponent_adjusted([{"date": "2025-03-21", "team": "Nigeria", "opponent": "Rwanda", "goals": 1}])["summary"],
            list(hooks.opponent_adjusted([{"date": "2025-03-21", "team": "Nigeria", "opponent": "Rwanda", "goals": 1}])["matches"].columns),
            list(pd.read_csv(data.ratings_dir() / f"{outputs.LATEST}.csv", nrows=1).columns)]
    for o in outs:
        text = _words(o)
        assert not any(w in text for w in FORBIDDEN), text


def test_library_ports_match_library(results):
    pytest.importorskip("multielo")
    from afritech_matchdata.ratings import library_check
    r = library_check.run(results)
    assert r["systems"]["2eloOD"]["port_max_abs_diff"] < 1e-9
    assert r["systems"]["2eloODCac"]["port_max_abs_diff"] < 1e-9
