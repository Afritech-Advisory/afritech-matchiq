"""DuckDB access to the rating tables (same layer as afritech_matchdata.dashboard).

    con = ratings_connection()
    con.sql("SELECT team, attack, defence FROM national_ratings_latest WHERE african LIMIT 5")
"""
from __future__ import annotations

from pathlib import Path

import duckdb

from . import data, outputs

QUERY = Path(__file__).resolve().parents[1] / "queries" / "ratings.sql"


def ratings_connection(folder: Path | None = None) -> duckdb.DuckDBPyConnection:
    folder = Path(folder or data.ratings_dir())
    con = duckdb.connect(":memory:")
    for name in (outputs.LATEST, outputs.HISTORY):
        path = str(folder / f"{name}.parquet").replace("'", "''")
        con.execute(f"CREATE VIEW {name} AS SELECT * FROM read_parquet('{path}')")
    return con


def african_table(folder: Path | None = None) -> list[dict]:
    """The query in queries/ratings.sql: African sides by defence rating, settled only."""
    con = ratings_connection(folder)
    rel = con.sql(QUERY.read_text(encoding="utf-8"))
    cols = rel.columns
    return [dict(zip(cols, r)) for r in rel.fetchall()]
