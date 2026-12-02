"""Re-check the recorded Claude memos against the guard (no API key needed). Exits 1 if no run passes."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scorer import memo  # noqa: E402

scores = json.loads((ROOT / "data" / "scores.json").read_text())
runs = json.loads((ROOT / "runs" / "memo_runs.json").read_text())["runs"]
fact_text = (ROOT / "runs" / "facts.txt").read_text()
cands = {r["family"] for r in scores["ranks"]["candidates"]}
passed = 0
for r in runs:
    g = memo.check(r["memo"], fact_text, cands)
    passed += g["passed"]
    print(f"run {r['run']}: {'PASS' if g['passed'] else 'FAIL'} pick={r['memo']['recommendation']} {g['bad_numbers']}")
sys.exit(0 if passed else 1)
