from scorer import drugs


def row(brand, spend, benes, prior=0, mftr="Overall"):
    return {"Brnd_Name": brand, "Gnrc_Name": brand.lower(), "Mftr_Name": mftr, "Tot_Spndng_2022": str(prior),
            "Tot_Spndng_2024": str(spend), "Tot_Benes_2024": str(benes)}


def test_latest_year_and_threshold():
    rows = [row("Big", 50_000_000, 1000), row("Cheap", 50_000_000, 100_000), row("Tiny", 500_000, 10),
            row("Big", 1, 1, mftr="Maker A")]
    y, out = drugs.pick(rows, "D")
    assert y == 2024
    by = {d["brand"]: d for d in out}
    assert len(out) == 3  # manufacturer rows dropped, only "Overall"
    assert by["Big"]["high_cost"] and by["Big"]["per_bene"] == 50_000
    assert not by["Cheap"]["high_cost"]  # $500 per beneficiary
    assert not by["Tiny"]["high_cost"]  # under $1M total


def test_floor_is_twelve_specialty_tier_months():
    assert drugs.PER_BENE_FLOOR == 11_400
