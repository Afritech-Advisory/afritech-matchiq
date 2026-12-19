-- National-team ratings in DuckDB. ratings_connection() creates two views over
-- data/ratings/*.parquet (national_ratings_latest, national_ratings_history).
-- Example: the current African table by defence rating, settled sides only.
SELECT team, attack, defence, goals_for, goals_against, matches_4y,
       rank_africa_attack, rank_africa_defence, rank_world_defence
FROM national_ratings_latest
WHERE african AND settled
ORDER BY rank_africa_defence;
