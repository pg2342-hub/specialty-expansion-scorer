"""Claude writes the CEO memo from the scored table; a guard checks every number against the facts."""

from __future__ import annotations

import json
import os
import re
import time

MODEL = os.environ.get("SCORER_MODEL", "claude-opus-5-5")
PRICE_IN, PRICE_OUT = 4.0 / 1e6, 20.0 / 1e6  # USD per token, list price used for the cost column
FREE_INTS = {30, 60, 90}  # plan horizons may appear without a source

SYSTEM = """You write for the CEO of a company whose AI agents handle prior authorization, financial assistance and
pharmacy routing for high-cost prescriptions. Doctors use it free; drug makers pay. It already serves the specialties
marked served. Recommend which NOT-yet-served specialty to enter next, using only the facts given.
Rules:
- Every number you write must appear in the facts, written the same way. Do not compute new numbers: no differences,
  ratios, multiples ("three times"), remainders or percentages of your own. Compare in words instead.
- Never invent a number, customer, payer or drug.
- Each reason lists the metric keys it rests on, using only these exact keys: spend, d_spend, b_spend, prescribers,
  per_prescriber, pa_share, growth, score, rank, top_decile_share, top_states, top_drugs.
- Plain, direct sentences, no hype, no em dashes."""

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["recommendation", "headline", "reasons", "runner_up", "risks", "first_30_days", "change_my_mind"],
    "properties": {
        "recommendation": {"type": "string", "description": "family key of the specialty to enter next"},
        "headline": {"type": "string"},
        "reasons": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                "required": ["text", "metrics"],
                                                "properties": {"text": {"type": "string"},
                                                               "metrics": {"type": "array", "items": {"type": "string"}}}}},
        "runner_up": {"type": "object", "additionalProperties": False, "required": ["family", "why_not_first"],
                      "properties": {"family": {"type": "string"}, "why_not_first": {"type": "string"}}},
        "risks": {"type": "array", "items": {"type": "string"}},
        "first_30_days": {"type": "array", "items": {"type": "string"}},
        "change_my_mind": {"type": "array", "items": {"type": "string"}},
    },
}

METRIC_KEYS = {"spend", "d_spend", "b_spend", "prescribers", "per_prescriber", "pa_share", "growth", "score", "rank",
               "top_decile_share", "top_states", "top_drugs"}


def money(v: float) -> str:
    if v >= 1e9:
        return f"${v / 1e9:.1f}B"
    if v >= 1e6:
        return f"${v / 1e6:.0f}M"
    return f"${v:,.0f}"


def pct(v) -> str:
    return "n/a" if v is None else f"{v * 100:.0f}%"


def facts(scores: dict, n: int = 6) -> str:
    lines = ["CANDIDATES (not yet served), ranked by the composite score:"]
    for r in scores["ranks"]["candidates"][:n]:
        drugs = ", ".join(d["drug"] for d in r["top_drugs"][:3])
        lines.append(f"- {r['family']} ({r['label']}): score {r['score']:.2f}; spend {money(r['spend'])} "
                     f"(Part D {money(r['d_spend'])}, Part B {money(r['b_spend'])}); prescribers {r['prescribers']:,}; "
                     f"per_prescriber {money(r['per_prescriber'])}; pa_share {pct(r['pa_share'])}; "
                     f"growth {pct(r['growth'])}; top_drugs {drugs}")
    lines.append("SERVED TODAY (benchmark):")
    for r in scores["ranks"]["all"]:
        if r["served"]:
            lines.append(f"- {r['family']} ({r['label']}): spend {money(r['spend'])}; prescribers {r['prescribers']:,}; "
                         f"per_prescriber {money(r['per_prescriber'])}; pa_share {pct(r['pa_share'])}; "
                         f"rank {r['rank']} of {len(scores['ranks']['all'])} in the back-test over all families")
    t = scores["targets"]
    lines.append(f"TOP CANDIDATE DETAIL ({t['family']}): top_decile_share {pct(t['top_decile_share'])} of spend sits with "
                 f"the top tenth of prescribers; top_states " +
                 ", ".join(f"{s['state']} {pct(s['share'])}" for s in t["top_states"][:5]))
    return "\n".join(lines)


# ---- guard
NUM = re.compile(r"\$?\d[\d,]*(?:\.\d+)?\s*(?:%|[BMK]\b|billion|million)?", re.I)


def value(tok: str) -> tuple[float, str]:
    t = tok.strip().lower().replace(",", "")
    unit = "%" if t.endswith("%") else ("$" if t.startswith("$") else "")
    mult = 1.0
    for suf, m in (("billion", 1e9), ("million", 1e6), ("b", 1e9), ("m", 1e6), ("k", 1e3)):
        if t.endswith(suf):
            mult, t = m, t[: -len(suf)].strip()
            break
    t = t.strip("$% ")
    return float(t) * mult, unit


def numbers(text: str) -> list[tuple[str, float, str]]:
    return [(m.group(0).strip(), *value(m.group(0))) for m in NUM.finditer(text)]


def allowed(fact_text: str) -> list[tuple[float, str]]:
    return [(v, u) for _, v, u in numbers(fact_text)]


def ok_number(v: float, unit: str, pool: list[tuple[float, str]]) -> bool:
    if unit == "" and v in FREE_INTS:
        return True
    if unit == "" and v <= 10 and float(v).is_integer():
        return True  # counts like "three steps" written as digits
    for a, u in pool:
        if u == unit or (unit == "" and u != "%"):
            if a == v or (a and abs(a - v) / abs(a) <= 0.01):
                return True
    return False


def check(memo: dict, fact_text: str, candidates: set[str]) -> dict:
    pool = allowed(fact_text)
    texts = [("headline", memo["headline"])]
    texts += [(f"reason {i + 1}", r["text"]) for i, r in enumerate(memo["reasons"])]
    texts += [("runner_up", memo["runner_up"]["why_not_first"])]
    texts += [(f"risk {i + 1}", t) for i, t in enumerate(memo["risks"])]
    texts += [(f"day30 {i + 1}", t) for i, t in enumerate(memo["first_30_days"])]
    texts += [(f"change {i + 1}", t) for i, t in enumerate(memo["change_my_mind"])]
    bad_numbers = [{"where": w, "number": tok} for w, t in texts for tok, v, u in numbers(t) if not ok_number(v, u, pool)]
    bad_metrics = [{"reason": i + 1, "metric": m} for i, r in enumerate(memo["reasons"]) for m in r["metrics"]
                   if m not in METRIC_KEYS]
    dashes = [w for w, t in texts if "—" in t or "–" in t]
    checks = {
        "pick_is_candidate": memo["recommendation"] in candidates,
        "runner_up_is_candidate": memo["runner_up"]["family"] in candidates and memo["runner_up"]["family"] != memo["recommendation"],
        "every_number_sourced": not bad_numbers,
        "reasons_cite_metrics": all(r["metrics"] for r in memo["reasons"]) and not bad_metrics,
        "no_dashes": not dashes,
    }
    return {"passed": all(checks.values()), "checks": checks, "bad_numbers": bad_numbers, "bad_metrics": bad_metrics,
            "numbers_checked": sum(len(numbers(t)) for _, t in texts)}


def write(fact_text: str, client=None) -> tuple[dict, dict]:
    import anthropic

    client = client or anthropic.Anthropic()
    t0 = time.time()
    msg = client.beta.messages.create(
        model=MODEL,
        max_tokens=6000,
        system=SYSTEM,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": "FACTS\n" + fact_text + "\n\nWrite the memo as JSON."}],
    )
    latency = time.time() - t0
    if msg.stop_reason == "refusal":
        raise RuntimeError("model declined the request")
    text = next(b.text for b in msg.content if b.type == "text")
    cost = msg.usage.input_tokens * PRICE_IN + msg.usage.output_tokens * PRICE_OUT
    return json.loads(text), {"model": msg.model, "latency_s": round(latency, 2), "cost_usd": round(cost, 4),
                              "input_tokens": msg.usage.input_tokens, "output_tokens": msg.usage.output_tokens}
