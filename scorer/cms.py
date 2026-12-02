"""Small client for the data.cms.gov catalog and data API (standard library only)."""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

UA = {"User-Agent": "specialty-expansion-scorer/0.1 (public data research)"}
PAGE = 5000


def get(url: str, tries: int = 6, raw: bool = False):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
                body = r.read()
                return body if raw else json.loads(body)
        except Exception as exc:  # CMS returns 503s under load; back off and retry
            if k == tries - 1:
                raise
            print(f"  retry {k + 1} after {type(exc).__name__}: {exc}", flush=True)
            time.sleep(8 * (k + 1))


_CATALOG: dict | None = None


def catalog() -> dict:
    global _CATALOG
    if _CATALOG is None:
        _CATALOG = get("https://data.cms.gov/data.json")
    return _CATALOG


def latest(title_prefix: str) -> tuple[str, str]:
    """Newest dataset version whose title starts with title_prefix: (title, data API url)."""
    best = None
    for ds in catalog()["dataset"]:
        t = ds.get("title", "")
        if not t.startswith(title_prefix + " :"):
            continue
        for dist in ds.get("distribution", []):
            url = dist.get("accessURL") or ""
            if "/data-api/v1/dataset/" in url and url.endswith("/data"):
                if best is None or t > best[0]:
                    best = (t, url)
    if not best:
        raise SystemExit(f"{title_prefix!r} not found in the CMS catalog")
    return best


def latest_download(title_prefix: str, suffix: str = ".zip") -> tuple[str, str]:
    best = None
    for ds in catalog()["dataset"]:
        t = ds.get("title", "")
        if not t.startswith(title_prefix + " :"):
            continue
        for dist in ds.get("distribution", []):
            url = dist.get("downloadURL") or ""
            if url.lower().endswith(suffix) and (best is None or t > best[0]):
                best = (t, url)
    if not best:
        raise SystemExit(f"{title_prefix!r} download not found in the CMS catalog")
    return best


def rows(api: str, filters: dict | None = None, columns: list[str] | None = None):
    """Yield every row of a dataset (optionally filtered), paging 5,000 at a time."""
    offset = 0
    while True:
        q = {"size": PAGE, "offset": offset}
        for k, v in (filters or {}).items():
            q[f"filter[{k}]"] = v
        if columns:
            q["column"] = ",".join(columns)
        page = get(f"{api}?{urllib.parse.urlencode(q)}")
        yield from page
        if len(page) < PAGE:
            return
        offset += PAGE


def num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0
