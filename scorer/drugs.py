"""Pick the high-cost drugs from the CMS Part D and Part B spending files.

A drug counts as high-cost when Medicare's average spend per beneficiary in the latest year is at least
$11,400: twelve months at the $950-a-month Part D specialty-tier threshold CMS uses for 2025 and 2026.
Tiny drugs (under $1M total spend) are dropped because the prescriber files hide small counts anyway.
"""

from __future__ import annotations

import re

from .cms import num

SPECIALTY_TIER_MONTHLY = 950
PER_BENE_FLOOR = SPECIALTY_TIER_MONTHLY * 12
MIN_TOTAL = 1_000_000


def latest_year(row: dict) -> int:
    years = [int(m.group(1)) for k in row for m in [re.search(r"Tot_Spndng_(\d{4})$", k)] if m]
    if not years:
        raise ValueError("no Tot_Spndng_<year> column")
    return max(years)


def pick(rows: list[dict], part: str) -> tuple[int, list[dict]]:
    """Return (year, drugs) with one dict per drug and a high_cost flag."""
    rows = [r for r in rows if part == "B" or r.get("Mftr_Name", "Overall") == "Overall"]
    if not rows:
        return 0, []
    y = latest_year(rows[0])
    out = []
    for r in rows:
        spend, benes = num(r.get(f"Tot_Spndng_{y}")), num(r.get(f"Tot_Benes_{y}"))
        prior = num(r.get(f"Tot_Spndng_{y - 2}"))
        per_bene = spend / benes if benes else 0.0
        d = {
            "part": part,
            "hcpcs": r.get("HCPCS_Cd", ""),
            "brand": (r.get("Brnd_Name") or "").strip(),
            "generic": (r.get("Gnrc_Name") or "").strip(),
            "spend": round(spend, 2),
            "spend_prior": round(prior, 2),
            "benes": int(benes),
            "per_bene": round(per_bene, 2),
        }
        d["high_cost"] = per_bene >= PER_BENE_FLOOR and spend >= MIN_TOTAL
        out.append(d)
    return y, out
