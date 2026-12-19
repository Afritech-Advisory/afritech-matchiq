"""CLI: python -m afritech_matchdata.ratings {refresh,validate,check-library}

refresh        download the newest results file, verify it against the lock (same commit) or update
               the lock (new commit), rebuild data/ratings/*. --offline rebuilds from the pinned copy.
validate       rerun the held-out test and print the table; exit 1 when a log loss is more than 0.002
               from the brief's reference (on the reference cut-off 2026-11-17). When the file runs
               past the cut-off, the latest numbers are printed separately.
check-library  compare with the author's library, multielo-football (needs
               pip install --no-deps -r requirements-ratings-check.txt).
"""
from __future__ import annotations

import argparse
import sys

from . import data, evaluate as E, models, outputs


def _refresh(args) -> int:
    if not args.offline:
        sha, when = data.latest_commit()
        old = data.read_lock() if data.lock_path().exists() else None
        data.download(sha)
        if old and old["commit"] == sha:
            data.verify(old)
            print(f"source unchanged at {sha}; hashes verified")
        else:
            data.write_lock(sha, when)
            print(f"lock updated: {old['commit'] if old else 'none'} -> {sha}")
    else:
        data.verify()
        print(f"offline: pinned files verified at {data.read_lock()['commit']}")
    df, rep = data.load_results()
    print(f"rows read {rep.rows_read:,}, kept {rep.rows_kept:,}, missing score {rep.dropped_missing_score}, "
          f"bad field {rep.dropped_bad_field}, former names mapped {rep.renamed}")
    for k, p in outputs.build(df, args.variant).items():
        print(f"wrote {k}: {p}")
    return 0


def _run_table(df, variant: str):
    single = E.fit_single(df)
    split = E.fit_split(df, variant)
    return E.table(df, single, split)


def _validate(args) -> int:
    data.verify()
    lock = data.read_lock()
    print(f"source commit {lock['commit']}")
    df_ref, _ = data.load_results(cutoff=E.REFERENCE_CUTOFF)
    print(f"reference run: file to {E.REFERENCE_CUTOFF}, {len(df_ref):,} matches, model {args.variant}")
    t = _run_table(df_ref, args.variant)
    print(E.format_table(t))
    status = 0
    if args.variant == models.DEFAULT_VARIANT:
        problems = E.check_reference(t)
        if problems:
            print("OUTSIDE TOLERANCE:\n  " + "\n  ".join(problems))
            status = 1
        else:
            print(f"all log losses within +-{E.TOLERANCE} of the brief's reference table")
    df_all, _ = data.load_results()
    if df_all["date"].max() > df_ref["date"].max():
        print(f"\nlatest run: file to {df_all['date'].max().date()}, {len(df_all):,} matches")
        print(E.format_table(_run_table(df_all, args.variant)))
    return status


def _check_library(args) -> int:
    from . import library_check
    df, _ = data.load_results(cutoff=E.REFERENCE_CUTOFF)
    print(library_check.format_report(library_check.run(df)))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m afritech_matchdata.ratings")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("refresh")
    r.add_argument("--offline", action="store_true", help="rebuild from the pinned copy, no download")
    for p in (r, sub.add_parser("validate")):
        p.add_argument("--variant", default=models.DEFAULT_VARIANT, choices=models.VARIANTS)
    sub.add_parser("check-library")
    args = ap.parse_args(argv)
    return {"refresh": _refresh, "validate": _validate, "check-library": _check_library}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
