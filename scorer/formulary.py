"""Prior-authorization share per drug from the CMS Part D formulary file (SPUF), matched through RxNorm."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections import defaultdict

KEEP_TTY = {"SBD", "SCD", "BPCK", "GPCK"}


def clean_brand(name: str) -> str:
    """CMS brand names carry packaging notes: 'Humira(Cf) Pen' -> 'Humira'."""
    name = re.sub(r"\(.*?\)", " ", name)
    name = re.sub(r"\b(pen|pen-?injector|syringe|auto-?injector|vial|kit|starter|pack|sensoready|clickject|"
                  r"prefilled|single-dose|er|xr|cr|sr|dr|odt|hcl)\b", " ", name, flags=re.I)
    return re.sub(r"\s+", " ", name).strip()


def find_member(z: zipfile.ZipFile, pattern: str):
    """Return the bytes of the first member matching pattern, looking inside nested zips too."""
    for info in z.infolist():
        n = info.filename
        if re.search(pattern, n, re.I) and not n.lower().endswith(".zip"):
            return n, z.read(info)
    for info in z.infolist():
        if info.filename.lower().endswith(".zip"):
            try:
                inner = zipfile.ZipFile(io.BytesIO(z.read(info)))
            except zipfile.BadZipFile:
                continue
            hit = find_member(inner, pattern)
            if hit:
                return hit
    return None


def pa_by_rxcui(text: str) -> tuple[dict, int]:
    """From the basic drugs formulary file text: rxcui -> (formularies listing it, formularies requiring PA)."""
    listed, pa = defaultdict(set), defaultdict(set)
    rd = csv.reader(io.StringIO(text), delimiter="|")
    head = [h.strip().upper() for h in next(rd)]
    fi, ri, pi = head.index("FORMULARY_ID"), head.index("RXCUI"), head.index("PRIOR_AUTHORIZATION_YN")
    formularies = set()
    for row in rd:
        if len(row) <= max(fi, ri, pi):
            continue
        f, rx = row[fi].strip(), row[ri].strip()
        formularies.add(f)
        listed[rx].add(f)
        if row[pi].strip().upper() == "Y":
            pa[rx].add(f)
    return {rx: (listed[rx], pa.get(rx, set())) for rx in listed}, len(formularies)


def drug_share(rxcuis: set[str], table: dict) -> dict:
    """A formulary counts as requiring PA for the drug if any listed product of it needs PA there."""
    listed, need = set(), set()
    for rx in rxcuis:
        if rx in table:
            listed |= table[rx][0]
            need |= table[rx][1]
    return {"formularies": len(listed), "pa": len(need), "pa_share": round(len(need) / len(listed), 4) if listed else None,
            "rxcui_matched": len([r for r in rxcuis if r in table])}
