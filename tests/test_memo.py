from scorer import memo

FACTS = """CANDIDATES (not yet served), ranked by the composite score:
- oncology (Oncology and hematology): score 0.81; spend $12.4B (Part D $5.1B, Part B $7.3B); prescribers 21,450; per_prescriber $578,089; pa_share 71%; growth 18%; top_drugs Keytruda
- neurology (Neurology): score 0.55; spend $3.2B (Part D $2.9B, Part B $310M); prescribers 9,800; per_prescriber $326,531; pa_share 64%; growth 22%; top_drugs Ocrevus
"""


def good():
    return {"recommendation": "oncology", "headline": "Enter oncology next: $12.4B of high-cost spend and 71% prior auth.",
            "reasons": [{"text": "21,450 prescribers write high-cost drugs.", "metrics": ["prescribers"]}],
            "runner_up": {"family": "neurology", "why_not_first": "Smaller at $3.2B."},
            "risks": ["Part B is $7.3B of it, which is buy-and-bill work."],
            "first_30_days": ["Pick 3 practices in the first 30 days."],
            "change_my_mind": ["If oncology prior auth turned out to be handled by the pharmacies, the case would weaken."]}


def test_good_memo_passes():
    g = memo.check(good(), FACTS, {"oncology", "neurology"})
    assert g["passed"], g


def test_invented_number_fails():
    m = good()
    m["reasons"][0]["text"] = "Oncology offices spend 14 hours a week on prior auth."
    g = memo.check(m, FACTS, {"oncology", "neurology"})
    assert not g["checks"]["every_number_sourced"] and g["bad_numbers"][0]["number"] == "14"


def test_served_pick_and_bad_metric_fail():
    m = good()
    m["recommendation"] = "dermatology"
    m["reasons"][0]["metrics"] = ["vibes"]
    g = memo.check(m, FACTS, {"oncology", "neurology"})
    assert not g["checks"]["pick_is_candidate"] and not g["checks"]["reasons_cite_metrics"]


def test_rounding_tolerance_and_units():
    assert memo.ok_number(12.4e9, "$", memo.allowed(FACTS))
    assert not memo.ok_number(71, "$", memo.allowed(FACTS))  # 71% is not $71
    assert memo.ok_number(71, "%", memo.allowed(FACTS))


def test_dash_check():
    m = good()
    m["headline"] = "Oncology — next"
    assert not memo.check(m, FACTS, {"oncology", "neurology"})["checks"]["no_dashes"]
