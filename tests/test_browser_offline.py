"""Offline (zero outside requests) and 390 px check of every page carrying "Find the moment",
in all four languages. Needs node and Playwright; skipped where they are not installed."""
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = [f"{p}matches/2026-11-07-japan-nigeria-u17w-final/index.html" for p in ("", "fr/", "sw/", "pt/", "hr/")] + \
        ["docs/worked-example/croatia-spain-360/index.html"]


def _node_env():
    if not shutil.which("node"):
        return None
    env = dict(os.environ)
    try:
        env["NODE_PATH"] = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip()
    except FileNotFoundError:
        pass
    ok = subprocess.run(["node", "-e", "require('playwright')"], env=env, cwd=ROOT, capture_output=True).returncode == 0
    return env if ok else None


def test_pages_offline_and_390px():
    env = _node_env()
    if env is None:
        pytest.skip("node with Playwright not installed")
    r = subprocess.run(["node", "tests/browser/check_pages.js", *PAGES], env=env, cwd=ROOT,
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
