"""Share of Medicare Part D formularies that require prior authorization for each high-cost drug.

    python scripts/fetch_formulary.py

Downloads the newest CMS "Quarterly Prescription Drug Plan Formulary, Pharmacy Network, and Pricing
Information" file, reads its basic drugs formulary file (FORMULARY_ID, RXCUI, PRIOR_AUTHORIZATION_YN),
and matches each high-cost Part D drug to RxNorm product codes with the NLM RxNav API.
Writes data/pa_share.csv and adds the source to data/sources.json.
"""

from __future__ import annotations

import csv
import json
import sys
import urllib.parse
import zipfile
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scorer import cms, formulary  # noqa: E402

RXNAV = "https://rxnav.nlm.nih.gov/REST/drugs.json?name="


def rxcuis(name: str) -> set[str]:
    if not name:
        return set()
    try:
        j = cms.get(RXNAV + urllib.parse.quote(name), tries=3)
    except Exception:
        return set()
    out = set()
    for g in (j.get("drugGroup", {}).get("conceptGroup") or []):
        if g.get("tty") in formulary.KEEP_TTY:
            out |= {p["rxcui"] for p in g.get("conceptProperties") or []}
    return out


def main() -> None:
    t, url = cms.latest_download("Quarterly Prescription Drug Plan Formulary, Pharmacy Network, and Pricing Information")
    print("dataset:", t, url, flush=True)
    blob = cms.get(url, raw=True)
    hit = formulary.find_member(zipfile.ZipFile(io.BytesIO(blob)), r"basic.?drugs.?formulary")
    if not hit:
        raise SystemExit("basic drugs formulary file not found in the SPUF zip")
    name, data = hit
    print("member:", name, f"{len(data) / 1e6:.0f} MB", flush=True)
    table, n_form = formulary.pa_by_rxcui(data.decode("latin-1"))
    print(f"  {n_form} formularies, {len(table)} RxCUIs", flush=True)

    with (ROOT / "data" / "drugs_partd.csv").open(encoding="utf-8") as f:
        hc = [r for r in csv.DictReader(f) if r["high_cost"] == "True"]

    def match(d):
        codes = rxcuis(formulary.clean_brand(d["brand"])) | rxcuis(d["generic"])
        return d, formulary.drug_share(codes, table)

    rows = []
    with ThreadPoolExecutor(8) as ex:
        for d, s in ex.map(match, hc):
            rows.append({"brand": d["brand"], "generic": d["generic"], **s})
    with (ROOT / "data" / "pa_share.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["brand", "generic", "formularies", "pa", "pa_share", "rxcui_matched"])
        w.writeheader()
        w.writerows(rows)
    matched = sum(1 for r in rows if r["pa_share"] is not None)
    print(f"  matched {matched}/{len(rows)} high-cost Part D drugs to formularies", flush=True)
    src = json.loads((ROOT / "data" / "sources.json").read_text())
    src["formulary"] = {"dataset": t, "url": url, "member": name, "formularies": n_form, "drugs_matched": matched,
                        "drugs": len(rows), "fetched": date.today().isoformat()}
    (ROOT / "data" / "sources.json").write_text(json.dumps(src, indent=1))


if __name__ == "__main__":
    main()
