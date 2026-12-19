"""Data ingest for the national-team ratings: martj42/international_results (CC0).

The two source files (results.csv, former_names.csv) are pinned to one commit of
github.com/martj42/international_results. The commit SHA and a SHA-256 of each file live in
``data/ratings/source.lock.json``; a copy of the pinned files lives in ``data/ratings/source/`` so
tests and ``validate`` run offline.

The files are untrusted input. They are parsed as CSV data only (no eval, no formulas), every field
is type-checked, rows that fail are dropped and counted, and team names that a spreadsheet could read
as a formula (leading = + - @) are refused.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

REPO = "martj42/international_results"
BRANCH = "master"
FILES = ("results.csv", "former_names.csv", "LICENSE")
RAW_URL = "https://raw.githubusercontent.com/{repo}/{sha}/{name}"
API_URL = "https://api.github.com/repos/{repo}/commits/{branch}"
MAX_BYTES = 50_000_000          # a results file far beyond today's 3.8 MB is refused, not parsed
UNSAFE_LEAD = ("=", "+", "-", "@")


def ratings_dir() -> Path:
    """``data/ratings`` in the repository (override with AFRITECH_RATINGS_DIR)."""
    env = os.environ.get("AFRITECH_RATINGS_DIR")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2] / "data" / "ratings"


def source_dir() -> Path:
    return ratings_dir() / "source"


def lock_path() -> Path:
    return ratings_dir() / "source.lock.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_lock() -> dict:
    return json.loads(lock_path().read_text(encoding="utf-8"))


def write_lock(sha: str, committed: str | None = None) -> dict:
    lock = {
        "repository": f"github.com/{REPO}",
        "licence": "CC0-1.0",
        "commit": sha,
        "commit_date": committed,
        "files": {name: {"sha256": sha256_file(source_dir() / name)} for name in FILES},
    }
    lock_path().write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    return lock


def verify(lock: dict | None = None) -> None:
    """Raise ValueError when a pinned file is missing or its SHA-256 does not match the lock."""
    lock = lock or read_lock()
    for name, meta in lock["files"].items():
        path = source_dir() / name
        if not path.exists():
            raise ValueError(f"{name} missing from {source_dir()}")
        got = sha256_file(path)
        if got != meta["sha256"]:
            raise ValueError(f"{name}: sha256 {got} does not match the lock ({meta['sha256']})")


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "afritech-matchdata-ratings"})
    with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310 (https only, fixed host)
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError(f"{url} is larger than {MAX_BYTES} bytes; refused")
    return data


def _check_sha(sha: str) -> str:
    if len(sha) != 40 or any(c not in "0123456789abcdef" for c in sha):
        raise ValueError("unexpected commit id from GitHub")
    return sha


def latest_commit() -> tuple[str, str | None]:
    """(sha, ISO date or None) of the newest commit on the source repository's default branch.

    Uses ``git ls-remote`` (no API token needed); falls back to the GitHub REST API.
    """
    try:
        out = subprocess.run(["git", "ls-remote", f"https://github.com/{REPO}", f"refs/heads/{BRANCH}"],
                             capture_output=True, text=True, timeout=60, check=True).stdout.split()
        if out:
            return _check_sha(out[0]), None
    except (OSError, subprocess.SubprocessError):
        pass
    meta = json.loads(_get(API_URL.format(repo=REPO, branch=BRANCH)))
    return _check_sha(str(meta["sha"])), str(meta["commit"]["committer"]["date"])


def download(sha: str) -> None:
    source_dir().mkdir(parents=True, exist_ok=True)
    for name in FILES:
        (source_dir() / name).write_bytes(_get(RAW_URL.format(repo=REPO, sha=sha, name=name)))


@dataclass
class LoadReport:
    rows_read: int
    rows_kept: int
    dropped_missing_score: int
    dropped_bad_field: int
    renamed: int


def _clean_name(s: pd.Series) -> pd.Series:
    s = s.astype("string").str.strip()
    bad = s.isna() | (s.str.len() == 0) | (s.str.len() > 80) | s.str[0].isin(UNSAFE_LEAD)
    return s.mask(bad)


def load_former_names(path: Path | None = None) -> pd.DataFrame:
    path = path or source_dir() / "former_names.csv"
    f = pd.read_csv(path, dtype=str, keep_default_na=False)
    f = f[["current", "former", "start_date", "end_date"]].copy()
    f["current"] = _clean_name(f["current"])
    f["former"] = _clean_name(f["former"])
    f["start_date"] = pd.to_datetime(f["start_date"], errors="coerce", format="%Y-%m-%d")
    f["end_date"] = pd.to_datetime(f["end_date"], errors="coerce", format="%Y-%m-%d")
    return f.dropna().reset_index(drop=True)


def map_former_names(df: pd.DataFrame, former: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Replace a former name by the current one (Zaïre -> DR Congo, Dahomey -> Benin, ...).

    A former name is replaced whatever the match date: in this file each former name belongs to one
    team only, and a match a few days outside the listed window is still that team. Returns the new
    frame and the number of name cells changed.
    """
    mapping = dict(zip(former["former"], former["current"]))
    # follow chains (a former name of a former name) to the end, guarding against loops
    for k in list(mapping):
        seen, v = {k}, mapping[k]
        while v in mapping and v not in seen:
            seen.add(v)
            v = mapping[v]
        mapping[k] = v
    out = df.copy()
    changed = 0
    for col in ("home_team", "away_team"):
        hit = out[col].isin(mapping.keys())
        changed += int(hit.sum())
        out.loc[hit, col] = out.loc[hit, col].map(mapping)
    return out, changed


def load_results(path: Path | None = None, former_path: Path | None = None,
                 cutoff: str | None = None) -> tuple[pd.DataFrame, LoadReport]:
    """Parse results.csv as data, map former names, drop rows with missing scores.

    Columns out: date (datetime64), home_team, away_team, home_score, away_score (int),
    tournament, neutral (bool). Sorted by date, original order kept within a day.
    """
    path = path or source_dir() / "results.csv"
    if path.stat().st_size > MAX_BYTES:
        raise ValueError(f"{path} is larger than {MAX_BYTES} bytes; refused")
    raw = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    need = ["date", "home_team", "away_team", "home_score", "away_score", "tournament", "neutral"]
    missing = [c for c in need if c not in raw.columns]
    if missing:
        raise ValueError(f"results.csv lacks columns {missing}")
    n = len(raw)
    df = pd.DataFrame({
        "date": pd.to_datetime(raw["date"], errors="coerce", format="%Y-%m-%d"),
        "home_team": _clean_name(raw["home_team"]),
        "away_team": _clean_name(raw["away_team"]),
        "home_score": pd.to_numeric(raw["home_score"], errors="coerce"),
        "away_score": pd.to_numeric(raw["away_score"], errors="coerce"),
        "tournament": raw["tournament"].astype("string").str.strip(),
        "neutral": raw["neutral"].astype("string").str.strip().str.upper().map({"TRUE": True, "FALSE": False}),
    })
    no_score = df["home_score"].isna() | df["away_score"].isna()
    df = df[~no_score]
    ok = df.notna().all(axis=1) & (df["home_score"] >= 0) & (df["away_score"] >= 0) \
        & (df["home_score"] % 1 == 0) & (df["away_score"] % 1 == 0) & (df["home_team"] != df["away_team"])
    bad = int((~ok).sum())
    df = df[ok].copy()
    df["home_score"] = df["home_score"].astype(int)
    df["away_score"] = df["away_score"].astype(int)
    df["neutral"] = df["neutral"].astype(bool)
    df["tournament"] = df["tournament"].astype(str)
    df["home_team"] = df["home_team"].astype(str)
    df["away_team"] = df["away_team"].astype(str)
    if cutoff is not None:
        df = df[df["date"] <= pd.Timestamp(cutoff)]
    df, renamed = map_former_names(df, load_former_names(former_path))
    df = df.sort_values("date", kind="stable").reset_index(drop=True)
    return df, LoadReport(n, len(df), int(no_score.sum()), bad, renamed)
