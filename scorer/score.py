"""Roll drug x provider-type totals up to specialty families and score them."""

from __future__ import annotations

import csv
import gzip
import math
from collections import defaultdict
from pathlib import Path

import yaml

METRICS = ["spend", "prescribers", "per_prescriber", "pa_share", "growth"]
LOG = {"spend", "prescribers", "per_prescriber"}
GROWTH_CAP = 1.0  # a drug's two-year growth counts at most +100%; new drugs (no prior spend) count as +100%


def load_map(path: Path) -> tuple[dict, dict, set, int]:
    m = yaml.safe_load(path.read_text())
    type_to_fam = {}
    for fam, v in m["families"].items():
        for t in v["types"]:
            type_to_fam[t.lower()] = fam
    skip = {t.lower() for ts in m.get("not_scored", {}).values() for t in ts}
    return m["families"], type_to_fam, skip, int(m.get("min_prescribers", 0))


def drug_growth(spend: float, prior: float) -> float:
    if prior <= 0:
        return GROWTH_CAP
    return max(-1.0, min(GROWTH_CAP, spend / prior - 1))


def roll_up(by_specialty: list[dict], npis: list[dict], drugs: dict, pa: dict, families: dict, type_to_fam: dict,
            skip: set) -> tuple[dict, dict]:
    """Return (family stats, leftovers) where leftovers sums spend that maps to no family."""
    fam = defaultdict(lambda: {"spend": 0.0, "d_spend": 0.0, "b_spend": 0.0, "d_claims": 0.0, "pa_num": 0.0,
                               "pa_den": 0.0, "g_num": 0.0, "drugs": defaultdict(float)})
    left = defaultdict(float)
    for r in by_specialty:
        t = r["specialty"].strip().lower()
        cost, claims = float(r["cost"]), float(r["claims"])
        f = type_to_fam.get(t)
        if not f:
            left["np_pa" if t in skip else r["specialty"]] += cost
            continue
        s = fam[f]
        part, *rest = r["drug"].split("|")
        s["spend"] += cost
        s["drugs"][r["drug"]] += cost
        d = drugs.get(r["drug"], {})
        s["g_num"] += cost * drug_growth(d.get("spend", 0.0), d.get("spend_prior", 0.0))
        if part == "D":
            s["d_spend"] += cost
            s["d_claims"] += claims
            share = pa.get(r["drug"])
            if share is not None:
                s["pa_num"] += claims * share
                s["pa_den"] += claims
        else:
            s["b_spend"] += cost
    prescribers = defaultdict(int)
    for n in npis:
        f = type_to_fam.get(n["type"].strip().lower())
        if f:
            prescribers[f] += 1
    out = {}
    for f, s in fam.items():
        p = prescribers.get(f, 0)
        top = sorted(s["drugs"].items(), key=lambda kv: -kv[1])[:5]
        out[f] = {
            "family": f,
            "label": families[f]["label"],
            "served": bool(families[f].get("served")),
            "spend": round(s["spend"]),
            "d_spend": round(s["d_spend"]),
            "b_spend": round(s["b_spend"]),
            "prescribers": p,
            "per_prescriber": round(s["spend"] / p) if p else 0,
            "pa_share": round(s["pa_num"] / s["pa_den"], 4) if s["pa_den"] else None,
            "pa_claims_covered": round(s["pa_den"] / s["d_claims"], 4) if s["d_claims"] else None,
            "growth": round(s["g_num"] / s["spend"], 4) if s["spend"] else 0.0,
            "top_drugs": [{"drug": k.split("|")[1] if k.startswith("D|") else k.split("|")[2],
                           "part": k.split("|")[0], "spend": round(v)} for k, v in top],
        }
    return out, dict(left)


def normalize(stats: list[dict]) -> dict[str, dict[str, float]]:
    """Min-max each metric across the given families (log scale for the size metrics). Missing -> 0."""
    norm = {s["family"]: {} for s in stats}
    for m in METRICS:
        vals = {}
        for s in stats:
            v = s[m]
            if v is None:
                continue
            vals[s["family"]] = math.log10(max(v, 1)) if m in LOG else float(v)
        if not vals:
            continue
        lo, hi = min(vals.values()), max(vals.values())
        for f in norm:
            norm[f][m] = round((vals[f] - lo) / (hi - lo), 4) if f in vals and hi > lo else 0.0
    return norm


def composite(norm: dict[str, float], weights: dict[str, float]) -> float:
    total = sum(weights.values()) or 1
    return round(sum(norm.get(m, 0.0) * w for m, w in weights.items()) / total, 4)


def rank(stats: dict, weights: dict, min_prescribers: int) -> dict:
    """Two rankings: candidates (not yet served) and a back-test over every family."""
    eligible = [s for s in stats.values() if s["prescribers"] >= min_prescribers]
    out = {}
    for name, pool in (("candidates", [s for s in eligible if not s["served"]]), ("all", eligible)):
        n = normalize(pool)
        rows = [{**s, "norm": n[s["family"]], "score": composite(n[s["family"]], weights)} for s in pool]
        rows.sort(key=lambda r: -r["score"])
        for i, r in enumerate(rows, 1):
            r["rank"] = i
        out[name] = rows
    return out


def read_csv(path: Path) -> list[dict]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def robustness(stats: dict, min_prescribers: int, samples: int = 2000, seed: int = 7) -> dict:
    """How often each candidate ranks first when the five weights are drawn at random (uniform on the simplex)."""
    import random

    rnd = random.Random(seed)
    pool = [s for s in stats.values() if s["prescribers"] >= min_prescribers and not s["served"]]
    n = normalize(pool)
    wins = {s["family"]: 0 for s in pool}
    for _ in range(samples):
        e = [rnd.expovariate(1.0) for _ in METRICS]
        w = dict(zip(METRICS, e))
        best = max(pool, key=lambda s: composite(n[s["family"]], w))
        wins[best["family"]] += 1
    return {"samples": samples, "first_share": {f: round(v / samples, 4) for f, v in sorted(wins.items(), key=lambda kv: -kv[1]) if v}}
