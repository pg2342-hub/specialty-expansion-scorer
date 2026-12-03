"""Score every specialty family and write data/scores.json (plus the target list for the top pick).

    python scripts/build_scores.py
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scorer import score  # noqa: E402

D = ROOT / "data"


def main() -> None:
    families, type_to_fam, skip, min_p = score.load_map(D / "specialty_map.yaml")
    weights = yaml.safe_load((D / "weights.yaml").read_text())
    drugs = {}
    for r in score.read_csv(D / "drugs_partd.csv"):
        drugs[f"D|{r['brand']}|{r['generic']}"] = {"spend": float(r["spend"]), "spend_prior": float(r["spend_prior"])}
    for r in score.read_csv(D / "drugs_partb.csv"):
        drugs[f"B|{r['hcpcs']}|{r['brand'] or r['generic']}"] = {"spend": float(r["spend"]), "spend_prior": float(r["spend_prior"])}
    pa = {}
    if (D / "pa_share.csv").exists():
        for r in score.read_csv(D / "pa_share.csv"):
            if r["pa_share"] not in ("", "None"):
                pa[f"D|{r['brand']}|{r['generic']}"] = float(r["pa_share"])
    by_spec = score.read_csv(D / "by_specialty.csv")
    npis = score.read_csv(D / "npi.csv.gz")
    stats, left = score.roll_up(by_spec, npis, drugs, pa, families, type_to_fam, skip)
    ranks = score.rank(stats, weights, min_p)

    top = ranks["candidates"][0]["family"]
    types = {t.lower() for t in families[top]["types"]}
    fam_npis = [n for n in npis if n["type"].strip().lower() in types]
    for n in fam_npis:
        n["spend"] = float(n["d_cost"]) + float(n["b_paid"])
    fam_npis.sort(key=lambda n: -n["spend"])
    total = sum(n["spend"] for n in fam_npis) or 1
    k10 = max(1, len(fam_npis) // 10)
    states = Counter()
    for n in fam_npis:
        states[n["state"]] += n["spend"]
    targets = {
        "family": top,
        "label": families[top]["label"],
        "prescribers": len(fam_npis),
        "top_decile_share": round(sum(n["spend"] for n in fam_npis[:k10]) / total, 4),
        "top_states": [{"state": s, "spend": round(v), "share": round(v / total, 4)} for s, v in states.most_common(10)],
        "top_prescribers": [{"initials": "".join(w[0] for w in n["name"].split() if w)[:3].upper(), "city": n["city"].title(),
                             "state": n["state"], "type": n["type"], "spend": round(n["spend"]), "drugs": int(n["n_drugs"])}
                            for n in fam_npis[:25]],
    }
    unmapped = sorted(((k, round(v)) for k, v in left.items()), key=lambda kv: -kv[1])
    robust = score.robustness(stats, min_p)
    out = {"robustness": robust, "weights": weights, "min_prescribers": min_p, "families": stats, "ranks": ranks, "targets": targets,
           "unmapped_top": unmapped[:15], "unmapped_total": round(sum(left.values())),
           "sources": json.loads((D / "sources.json").read_text()),
           "coverage": json.loads((D / "coverage.json").read_text()) if (D / "coverage.json").exists() else {}}
    (D / "scores.json").write_text(json.dumps(out, indent=1))
    print("robustness:", robust)
    print("candidates:", [(r["label"], r["score"]) for r in ranks["candidates"][:6]])
    print("all (back-test):", [(r["label"], r["score"], "served" if r["served"] else "") for r in ranks["all"][:8]])


if __name__ == "__main__":
    main()
