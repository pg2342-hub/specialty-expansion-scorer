"""Pull every prescriber of the high-cost drugs from the CMS provider-level files.

    python scripts/fetch_prescribers.py

Part D: "Medicare Part D Prescribers - by Provider and Drug", one query per generic name.
Part B: "Medicare Physician & Other Practitioners - by Provider and Service", one query per HCPCS code.
CMS hides any provider-drug pair under 11 claims (Part D) or 11 beneficiaries (Part B), so small
prescribers are missing; data/coverage.json records how much of each drug's national spend we can see.

Writes data/by_specialty.csv (drug x specialty totals), data/npi.csv.gz (per prescriber totals) and
data/coverage.json.
"""

from __future__ import annotations

import csv
import gzip
import json
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scorer import cms  # noqa: E402
from scorer.cms import num  # noqa: E402

D_COLS = ["Prscrbr_NPI", "Prscrbr_Last_Org_Name", "Prscrbr_First_Name", "Prscrbr_City", "Prscrbr_State_Abrvtn",
          "Prscrbr_Type", "Brnd_Name", "Gnrc_Name", "Tot_Clms", "Tot_Drug_Cst"]
B_COLS = ["Rndrng_NPI", "Rndrng_Prvdr_Last_Org_Name", "Rndrng_Prvdr_First_Name", "Rndrng_Prvdr_City",
          "Rndrng_Prvdr_State_Abrvtn", "Rndrng_Prvdr_Type", "HCPCS_Cd", "Place_Of_Srvc", "Tot_Benes", "Tot_Srvcs",
          "Avg_Mdcr_Pymt_Amt"]


def load(part: str) -> list[dict]:
    with (ROOT / "data" / f"drugs_part{part}.csv").open(encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r["high_cost"] == "True"]


def main() -> None:
    sources = json.loads((ROOT / "data" / "sources.json").read_text())
    spec = defaultdict(lambda: {"claims": 0.0, "cost": 0.0, "npis": 0})
    npi = {}
    coverage = {}

    def add_npi(key, name, city, state, stype, part, claims, cost, drug):
        n = npi.setdefault(key, {"npi": key, "name": name, "city": city, "state": state, "type": stype,
                                 "d_claims": 0.0, "d_cost": 0.0, "b_srvcs": 0.0, "b_paid": 0.0, "drugs": set()})
        if part == "D":
            n["d_claims"] += claims
            n["d_cost"] += cost
        else:
            n["b_srvcs"] += claims
            n["b_paid"] += cost
        n["drugs"].add(drug)

    # ---- Part D
    t, api = cms.latest("Medicare Part D Prescribers - by Provider and Drug")
    print("dataset:", t, api, flush=True)
    hc_d = load("d")
    wanted = defaultdict(set)
    for d in hc_d:
        wanted[d["generic"]].add(d["brand"])
    nat = {(d["brand"], d["generic"]): num(d["spend"]) for d in hc_d}

    def pull_d(generic):
        return generic, list(cms.rows(api, {"Gnrc_Name": generic}, D_COLS))

    seen = defaultdict(float)
    with ThreadPoolExecutor(6) as ex:
        for i, (generic, rows) in enumerate(ex.map(pull_d, sorted(wanted)), 1):
            for r in rows:
                key = (r["Brnd_Name"].strip(), r["Gnrc_Name"].strip())
                if key[0] not in wanted[generic]:
                    continue
                drug = f"D|{key[0]}|{key[1]}"
                c, cost = num(r["Tot_Clms"]), num(r["Tot_Drug_Cst"])
                s = spec[(drug, r["Prscrbr_Type"].strip())]
                s["claims"] += c
                s["cost"] += cost
                s["npis"] += 1
                seen[key] += cost
                add_npi(r["Prscrbr_NPI"], f'{r["Prscrbr_First_Name"]} {r["Prscrbr_Last_Org_Name"]}'.strip(),
                        r["Prscrbr_City"], r["Prscrbr_State_Abrvtn"], r["Prscrbr_Type"].strip(), "D", c, cost, drug)
            if i % 25 == 0:
                print(f"  Part D {i}/{len(wanted)} generics", flush=True)
    vis = sum(seen.values())
    coverage["part_d"] = {"dataset": t, "drugs": len(nat), "national_spend": round(sum(nat.values())),
                          "visible_spend": round(vis), "share_visible": round(vis / max(sum(nat.values()), 1), 4)}
    sources["prescribers_part_d"] = {"dataset": t, "api": api, "fetched": date.today().isoformat()}

    # ---- Part B
    t, api = cms.latest("Medicare Physician & Other Practitioners - by Provider and Service")
    print("dataset:", t, api, flush=True)
    hc_b = load("b")
    natb = {d["hcpcs"]: num(d["spend"]) for d in hc_b}
    names = {d["hcpcs"]: d["brand"] or d["generic"] for d in hc_b}

    def pull_b(code):
        return code, list(cms.rows(api, {"HCPCS_Cd": code}, B_COLS))

    seenb = defaultdict(float)
    with ThreadPoolExecutor(6) as ex:
        for i, (code, rows) in enumerate(ex.map(pull_b, sorted(natb)), 1):
            for r in rows:
                srv, paid = num(r["Tot_Srvcs"]), num(r["Tot_Srvcs"]) * num(r["Avg_Mdcr_Pymt_Amt"])
                drug = f"B|{code}|{names[code]}"
                s = spec[(drug, r["Rndrng_Prvdr_Type"].strip())]
                s["claims"] += srv
                s["cost"] += paid
                s["npis"] += 1
                seenb[code] += paid
                add_npi(r["Rndrng_NPI"], f'{r["Rndrng_Prvdr_First_Name"]} {r["Rndrng_Prvdr_Last_Org_Name"]}'.strip(),
                        r["Rndrng_Prvdr_City"], r["Rndrng_Prvdr_State_Abrvtn"], r["Rndrng_Prvdr_Type"].strip(), "B",
                        srv, paid, drug)
            if i % 25 == 0:
                print(f"  Part B {i}/{len(natb)} codes", flush=True)
    vis = sum(seenb.values())
    coverage["part_b"] = {"dataset": t, "drugs": len(natb), "national_spend": round(sum(natb.values())),
                          "visible_spend": round(vis), "share_visible": round(vis / max(sum(natb.values()), 1), 4),
                          "note": "Part B national spend includes hospital outpatient billing, which the practitioner file does not carry"}
    sources["providers_part_b"] = {"dataset": t, "api": api, "fetched": date.today().isoformat()}

    with (ROOT / "data" / "by_specialty.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["drug", "specialty", "claims", "cost", "npis"])
        for (drug, sp), s in sorted(spec.items()):
            w.writerow([drug, sp, round(s["claims"], 1), round(s["cost"], 2), s["npis"]])
    with gzip.open(ROOT / "data" / "npi.csv.gz", "wt", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["npi", "name", "city", "state", "type", "d_claims", "d_cost", "b_srvcs", "b_paid", "n_drugs"])
        for n in npi.values():
            w.writerow([n["npi"], n["name"], n["city"], n["state"], n["type"], round(n["d_claims"], 1),
                        round(n["d_cost"], 2), round(n["b_srvcs"], 1), round(n["b_paid"], 2), len(n["drugs"])])
    (ROOT / "data" / "coverage.json").write_text(json.dumps(coverage, indent=1))
    (ROOT / "data" / "sources.json").write_text(json.dumps(sources, indent=1))
    print("coverage:", json.dumps(coverage), flush=True)


if __name__ == "__main__":
    main()
