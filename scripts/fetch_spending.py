"""Pull the newest Medicare Part D and Part B Spending by Drug files and flag the high-cost drugs.

    python scripts/fetch_spending.py

Writes data/drugs_partd.csv, data/drugs_partb.csv and data/sources.json (dataset titles and URLs).
"""

from __future__ import annotations

import csv
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scorer import cms, drugs  # noqa: E402

FIELDS = ["part", "hcpcs", "brand", "generic", "spend", "spend_prior", "benes", "per_bene", "high_cost"]


def write(path: Path, items: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(items)


def main() -> None:
    src_path = ROOT / "data" / "sources.json"
    sources = json.loads(src_path.read_text()) if src_path.exists() else {}
    for part, title in (("D", "Medicare Part D Spending by Drug"), ("B", "Medicare Part B Spending by Drug")):
        t, api = cms.latest(title)
        print("dataset:", t, api, flush=True)
        rows = list(cms.rows(api))
        year, items = drugs.pick(rows, part)
        hc = [d for d in items if d["high_cost"]]
        print(f"  Part {part} {year}: {len(items)} drugs, {len(hc)} high-cost", flush=True)
        write(ROOT / "data" / f"drugs_part{part.lower()}.csv", items)
        sources[f"spending_part{part.lower()}"] = {"dataset": t, "api": api, "year": year, "drugs": len(items),
                                                  "high_cost": len(hc), "fetched": date.today().isoformat()}
    src_path.write_text(json.dumps(sources, indent=1))


if __name__ == "__main__":
    main()
