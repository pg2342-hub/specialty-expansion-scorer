"""Have Claude write the CEO memo three times from data/scores.json and check each run with the guard.

    ANTHROPIC_API_KEY=... python scripts/write_memo.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scorer import memo  # noqa: E402


def main(runs: int = 3) -> None:
    scores = json.loads((ROOT / "data" / "scores.json").read_text())
    fact_text = memo.facts(scores)
    cands = {r["family"] for r in scores["ranks"]["candidates"]}
    out_dir = ROOT / "runs"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "facts.txt").write_text(fact_text)
    results = []
    for i in range(1, runs + 1):
        m, meta = memo.write(fact_text)
        g = memo.check(m, fact_text, cands)
        results.append({"run": i, "memo": m, "meta": meta, "guard": g})
        print(f"run {i}: pick={m['recommendation']} guard={'PASS' if g['passed'] else 'FAIL'} "
              f"{meta['latency_s']}s ${meta['cost_usd']}", flush=True)
        if not g["passed"]:
            print("   failed:", [k for k, v in g["checks"].items() if not v], g["bad_numbers"], g["bad_metrics"], flush=True)
    (out_dir / "memo_runs.json").write_text(json.dumps({"model": memo.MODEL, "runs": results}, indent=1))


if __name__ == "__main__":
    main()
