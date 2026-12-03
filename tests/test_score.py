from pathlib import Path

from scorer import score

ROOT = Path(__file__).resolve().parent.parent


def setup():
    families, t2f, skip, _ = score.load_map(ROOT / "data" / "specialty_map.yaml")
    by_spec = [
        {"drug": "D|Stelara|Ustekinumab", "specialty": "Dermatology", "claims": "100", "cost": "2000000", "npis": "10"},
        {"drug": "D|Stelara|Ustekinumab", "specialty": "Gastroenterology", "claims": "50", "cost": "1000000", "npis": "5"},
        {"drug": "D|Xtandi|Enzalutamide", "specialty": "Urology", "claims": "200", "cost": "3000000", "npis": "20"},
        {"drug": "D|Xtandi|Enzalutamide", "specialty": "Hematology-Oncology", "claims": "300", "cost": "4500000", "npis": "30"},
        {"drug": "B|J9271|Keytruda", "specialty": "Medical Oncology", "claims": "400", "cost": "9000000", "npis": "40"},
        {"drug": "D|Xtandi|Enzalutamide", "specialty": "Nurse Practitioner", "claims": "10", "cost": "150000", "npis": "2"},
    ]
    npis = ([{"type": "Dermatology"}] * 10 + [{"type": "Gastroenterology"}] * 5 + [{"type": "Urology"}] * 20 +
            [{"type": "Hematology-Oncology"}] * 30 + [{"type": "Medical Oncology"}] * 40 + [{"type": "Nurse Practitioner"}] * 2)
    drugs = {"D|Stelara|Ustekinumab": {"spend": 100, "spend_prior": 100}, "D|Xtandi|Enzalutamide": {"spend": 150, "spend_prior": 100},
             "B|J9271|Keytruda": {"spend": 300, "spend_prior": 0}}
    pa = {"D|Stelara|Ustekinumab": 0.9, "D|Xtandi|Enzalutamide": 0.5}
    return score.roll_up(by_spec, npis, drugs, pa, families, t2f, skip)


def test_roll_up_families_and_leftovers():
    stats, left = setup()
    onc = stats["oncology"]
    assert onc["spend"] == 13_500_000 and onc["d_spend"] == 4_500_000 and onc["b_spend"] == 9_000_000
    assert onc["prescribers"] == 70
    assert onc["pa_share"] == 0.5  # only Part D claims carry a formulary PA share
    # growth: Xtandi +50% on $4.5M, Keytruda new (+100%, capped) on $9M
    assert onc["growth"] == round((4_500_000 * 0.5 + 9_000_000 * 1.0) / 13_500_000, 4)
    assert left == {"np_pa": 150000.0}
    assert stats["dermatology"]["served"] and not stats["urology"]["served"]


def test_rank_excludes_served_from_candidates():
    stats, _ = setup()
    w = {"spend": 0.3, "prescribers": 0.2, "per_prescriber": 0.15, "pa_share": 0.25, "growth": 0.1}
    r = score.rank(stats, w, min_prescribers=1)
    assert [x["family"] for x in r["candidates"]] == ["oncology", "urology"]
    assert {x["family"] for x in r["all"]} == {"oncology", "urology", "dermatology", "gastroenterology"}
    assert r["candidates"][0]["rank"] == 1


def test_min_prescribers_filter():
    stats, _ = setup()
    r = score.rank(stats, {"spend": 1}, min_prescribers=25)
    assert [x["family"] for x in r["candidates"]] == ["oncology"]


def test_normalize_log_and_missing():
    rows = [{"family": "a", "spend": 1e9, "prescribers": 10, "per_prescriber": 1, "pa_share": None, "growth": 0.1},
            {"family": "b", "spend": 1e7, "prescribers": 1000, "per_prescriber": 100, "pa_share": 0.5, "growth": 0.3}]
    n = score.normalize(rows)
    assert n["a"]["spend"] == 1.0 and n["b"]["spend"] == 0.0
    assert n["a"]["pa_share"] == 0.0  # missing counts as zero
    assert score.composite(n["b"], {"prescribers": 1}) == 1.0


def test_robustness_shares_sum_to_one():
    stats, _ = setup()
    r = score.robustness(stats, 1, samples=200)
    assert abs(sum(r["first_share"].values()) - 1) < 1e-6
    assert set(r["first_share"]) <= {"oncology", "urology"}
