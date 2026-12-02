import io
import zipfile

from scorer import formulary

TEXT = """FORMULARY_ID|FORMULARY_VERSION|CONTRACT_YEAR|RXCUI|NDC|TIER_LEVEL_VALUE|QUANTITY_LIMIT_YN|QUANTITY_LIMIT_AMOUNT|QUANTITY_LIMIT_DAYS|PRIOR_AUTHORIZATION_YN|STEP_THERAPY_YN
F1|1|2026|111|0001|5|N|0|0|Y|N
F2|1|2026|111|0001|5|N|0|0|N|N
F3|1|2026|222|0002|5|N|0|0|Y|N
F3|1|2026|111|0001|5|N|0|0|N|N
"""


def test_pa_share_any_product_counts():
    table, n = formulary.pa_by_rxcui(TEXT)
    assert n == 3
    s = formulary.drug_share({"111", "222"}, table)
    assert s == {"formularies": 3, "pa": 2, "pa_share": round(2 / 3, 4), "rxcui_matched": 2}
    assert formulary.drug_share({"999"}, table)["pa_share"] is None


def test_finds_member_inside_nested_zip():
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr("basic drugs formulary file  20261007.txt", TEXT)
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w") as z:
        z.writestr("plan information.zip", b"x" * 0)
        z.writestr("basic drugs formulary file.zip", inner.getvalue())
    name, data = formulary.find_member(zipfile.ZipFile(outer), r"basic.?drugs.?formulary")
    assert name.endswith(".txt") and data.decode().startswith("FORMULARY_ID")


def test_clean_brand():
    assert formulary.clean_brand("Humira(Cf) Pen") == "Humira"
    assert formulary.clean_brand("Stelara") == "Stelara"
