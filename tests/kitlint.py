"""Lint a feed the way the deploy publishes it: the kit's history step fills last_change (required at contract
revision 2.2) into a copy, with an empty history folder of its own, and the linter reads that copy."""
import os
import shutil
import subprocess
import sys
import tempfile

from tic_doctrine import lint

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def lint_filled(path):
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, "feed.geojson")
        shutil.copyfile(path, copy)
        run = subprocess.run([sys.executable, os.path.join(ROOT, "doctrine", "kit", "tic.py"), "history", copy,
                              "--dir", os.path.join(tmp, "history"), "--fill-last-change"],
                             cwd=ROOT, capture_output=True, text=True, timeout=120)
        assert run.returncode == 0, run.stdout[-2000:] + run.stderr[-2000:]
        return lint.lint_files([copy], os.path.join(ROOT, "doctrine"))
