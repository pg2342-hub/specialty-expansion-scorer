"""Build docs/index.html from data/scores.json and runs/memo_runs.json.

    python scripts/build_demo.py
"""

from __future__ import annotations

import html
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


REPO = "specialty-expansion-scorer"
E = html.escape
LABELS = {"spend": "High-cost spend", "prescribers": "Prescribers", "per_prescriber": "Spend per prescriber",
          "pa_share": "Prior-auth share", "growth": "Two-year growth"}


def money(v: float) -> str:
    if v >= 1e9:
        return f"${v / 1e9:.1f}B"
    if v >= 1e6:
        return f"${v / 1e6:.0f}M"
    if v >= 1e3:
        return f"${v / 1e3:.0f}K"
    return f"${v:,.0f}"


def pct(v) -> str:
    return "n/a" if v is None else f"{v * 100:.0f}%"


def spend_chart(rows: list[dict]) -> str:
    """Signature visual: every scored family's high-cost spend, Part D and Part B, drawn to scale; PA share as a tick."""
    rows = sorted(rows, key=lambda r: -r["spend"])
    mx = max(r["spend"] for r in rows) or 1
    W, lab, h, gap = 720, 190, 22, 8
    bw = W - lab - 110
    out = []
    for i, r in enumerate(rows):
        y = i * (h + gap)
        dw, bwid = bw * r["d_spend"] / mx, bw * r["b_spend"] / mx
        served = " (served)" if r["served"] else ""
        out.append(
            f'<text x="{lab - 10}" y="{y + 15}" text-anchor="end" class="cl{" sv" if r["served"] else ""}">{E(r["label"])}{served}</text>'
            f'<rect x="{lab}" y="{y}" width="{dw:.1f}" height="{h}" fill="var(--green)"/>'
            f'<rect x="{lab + dw:.1f}" y="{y}" width="{bwid:.1f}" height="{h}" fill="var(--green-wash)" stroke="var(--green)" stroke-width=".8"/>'
            f'<text x="{lab + dw + bwid + 8:.1f}" y="{y + 15}" class="cv">{money(r["spend"])} &middot; PA {pct(r["pa_share"])}</text>')
    H = len(rows) * (h + gap)
    return (f'<figure class="chart"><svg viewBox="0 0 {W} {H}" role="img" aria-label="Medicare high-cost drug spend by specialty, Part D and Part B">'
            f'{"".join(out)}</svg><figcaption><span><i class="kd"></i>Part D (pharmacy benefit)</span>'
            f'<span><i class="kb"></i>Part B (given in the office, buy-and-bill)</span>'
            f'<span>Bars drawn to scale. PA is the share of Part D plan formularies that require prior authorization, weighted by the specialty\'s claims.</span></figcaption></figure>')


def board_data(scores: dict) -> dict:
    """What the in-page scorer needs: raw metrics per candidate and served family."""
    fams = [s for s in scores["families"].values() if s["prescribers"] >= scores["min_prescribers"]]
    return {"weights": scores["weights"], "families": [
        {k: f[k] for k in ("family", "label", "served", "spend", "d_spend", "b_spend", "prescribers", "per_prescriber",
                           "pa_share", "growth")} | {"top": [d["drug"] for d in f["top_drugs"][:3]]} for f in fams]}


def memo_block(runs: dict | None, scores: dict) -> str:
    if not runs:
        return '<p class="note">The Claude memo runs in GitHub Actions; this section fills in after the first live run.</p>'
    rs = runs["runs"]
    labels = {f: s["label"] for f, s in scores["families"].items()}
    picks = [labels.get(r["memo"]["recommendation"], r["memo"]["recommendation"]) for r in rs]
    passed = sum(r["guard"]["passed"] for r in rs)
    nums = sum(r["guard"]["numbers_checked"] for r in rs)
    cost = sum(r["meta"]["cost_usd"] for r in rs)
    lat = sum(r["meta"]["latency_s"] for r in rs) / len(rs)
    best = next((r for r in rs if r["guard"]["passed"]), rs[0])
    m = best["memo"]
    reasons = "".join(f'<li>{E(x["text"])} <span class="tag">{E(", ".join(x["metrics"]))}</span></li>' for x in m["reasons"])
    lst = lambda xs: "".join(f"<li>{E(x)}</li>" for x in xs)  # noqa: E731
    runrows = "".join(
        f'<tr><td class="n">{r["run"]}</td><td>{E(labels.get(r["memo"]["recommendation"], r["memo"]["recommendation"]))}</td>'
        f'<td class="v {"ok" if r["guard"]["passed"] else "bad"}">{"Pass" if r["guard"]["passed"] else "Fail"}'
        + ("" if r["guard"]["passed"] else f'<div class="why">{E(", ".join(k for k, v in r["guard"]["checks"].items() if not v))}'
           f'{": " + E(", ".join(b["number"] for b in r["guard"]["bad_numbers"])) if r["guard"]["bad_numbers"] else ""}</div>')
        + f'</td><td class="n">{r["guard"]["numbers_checked"]}</td><td class="n">{r["meta"]["latency_s"]:.0f} s</td>'
          f'<td class="n">${r["meta"]["cost_usd"]:.2f}</td></tr>' for r in rs)
    agree = "all three runs" if len(set(picks)) == 1 else f"{picks.count(max(set(picks), key=picks.count))} of {len(picks)} runs"
    return (f'<p class="point">Claude read the scored table and picked <b>{E(picks[0])}</b> in {agree}. '
            f'The guard checked {nums} numbers across the three memos against the data; {passed} of {len(rs)} memos passed every check. '
            f'Total cost ${cost:.2f}, about {lat:.0f} seconds a memo.</p>'
            f'<article class="memo"><p class="ch">Memo from run {best["run"]} ({E(runs["model"])})</p><h3>{E(m["headline"])}</h3>'
            f'<h4>Why</h4><ol>{reasons}</ol><h4>Runner-up: {E(labels.get(m["runner_up"]["family"], m["runner_up"]["family"]))}</h4>'
            f'<p>{E(m["runner_up"]["why_not_first"])}</p><h4>Risks</h4><ul>{lst(m["risks"])}</ul>'
            f'<h4>First 30 days</h4><ol>{lst(m["first_30_days"])}</ol><h4>What would change the call</h4><ul>{lst(m["change_my_mind"])}</ul></article>'
            f'<div class="scroll"><table class="t"><thead><tr><th>Run</th><th>Pick</th><th>Guard</th><th>Numbers checked</th>'
            f'<th>Time</th><th>Cost</th></tr></thead><tbody>{runrows}</tbody></table></div>')


def robust_note(scores: dict) -> str:
    r = scores.get("robustness")
    if not r:
        return ""
    labels = {f: v["label"] for f, v in scores["families"].items()}
    parts = ", ".join(f"{E(labels[f])} {pct(v)}" for f, v in r["first_share"].items())
    return (f'<p class="note robust">How sure is the top spot? Across {r["samples"]:,} random sets of weights, the specialty ranked first: '
            f'<b>{parts}</b>. Cardiology wins when spend per prescriber, prior-auth share and growth carry most of the weight.</p>')


def first_try() -> str:
    p = ROOT / "runs" / "first_try" / "memo_runs.json"
    if not p.exists():
        return ""
    rs = json.loads(p.read_text())["runs"]
    passed = sum(r["guard"]["passed"] for r in rs)
    nums = [b["number"] for r in rs for b in r["guard"]["bad_numbers"]]
    keys = sorted({b["metric"] for r in rs for b in r["guard"]["bad_metrics"]})
    return ('<h3 class="sub">What the guard caught on the first runs</h3>'
            f'<p class="note">On the first three runs only {passed} of {len(rs)} memos passed. One computed a number that is not in the data '
            f'({E(", ".join(nums))}, the share of oncology spend outside the top tenth of prescribers), and two cited metrics by names the table does not have '
            f'({E(", ".join(keys[:4]))}). The prompt now lists the exact metric keys and says not to compute new numbers; '
            'after that change all three runs passed. The first runs are kept in <code>runs/first_try</code>.</p>')


def limits(scores: dict) -> str:
    cov = scores.get("coverage", {})
    nppa = dict(scores.get("unmapped_top", [])).get("np_pa", 0)
    return ('<ul class="lim">'
            '<li><b>Medicare is older than the market.</b> Dermatology and GI drugs are used heavily by younger, commercially insured patients, '
            'which is likely why GI and allergy rank low in the back-test. Commercial claims data would sharpen this.</li>'
            f'<li><b>Part B is undercounted.</b> The practitioner file carries {pct(cov.get("part_b", {}).get("share_visible"))} of national Part B spend on these drugs; '
            'the rest is billed by hospital outpatient departments. Oncology carries most of that, so its lead is if anything understated.</li>'
            f'<li><b>Nurse practitioners and physician assistants</b> write {money(nppa)} of the high-cost spend but CMS does not say which specialty they work in, so it is left out of every family.</li>'
            '<li><b>Prior-auth share</b> counts a formulary as requiring PA when any listed form of the drug needs it. Specialty drugs almost always do, '
            'so the metric mostly separates protected classes (HIV, psychiatric) from the rest.</li>'
            '<li><b>The guard checks numbers, not comparisons.</b> The recorded memos round oncology\'s $2.2M and rheumatology\'s $1.7M per prescriber both to $2M and call them the same; the scored table has the exact figures.</li></ul>')


def backtest(scores: dict) -> str:
    rows = scores["ranks"]["all"]
    n = len(rows)
    cells = "".join(f'<tr class="{"sv" if r["served"] else ""}"><td class="n">{r["rank"]}</td><td>{E(r["label"])}'
                    f'{" <span class=tag>served</span>" if r["served"] else ""}</td><td class="n">{r["score"]:.2f}</td>'
                    f'<td class="n">{money(r["spend"])}</td><td class="n">{r["prescribers"]:,}</td><td class="n">{pct(r["pa_share"])}</td></tr>'
                    for r in rows)
    served = [r for r in rows if r["served"]]
    ranks = ", ".join(f'{r["label"]} {r["rank"]}' for r in served)
    return (f'<p class="point">Scored together with every other family, the specialties already served rank: <b>{E(ranks)}</b> of {n}. '
            'This is a check on the method, not proof: a good score for where to go next should also rate highly the places the network already works.</p>'
            f'<div class="scroll"><table class="t"><thead><tr><th>Rank</th><th>Specialty</th><th>Score</th><th>Spend</th><th>Prescribers</th>'
            f'<th>PA share</th></tr></thead><tbody>{cells}</tbody></table></div>')


def targets(scores: dict) -> str:
    t = scores["targets"]
    st = "".join(f'<tr><td class="n">{E(s["state"])}</td><td class="n">{money(s["spend"])}</td><td class="n">{pct(s["share"])}</td></tr>'
                 for s in t["top_states"])
    pr = "".join(f'<tr><td class="n">{E(p["initials"])}</td><td>{E(p["city"])}, {E(p["state"])}</td><td>{E(p["type"])}</td>'
                 f'<td class="n">{money(p["spend"])}</td><td class="n">{p["drugs"]}</td></tr>' for p in t["top_prescribers"][:15])
    return (f'<p class="point">{t["prescribers"]:,} {E(t["label"].lower())} prescribers write at least one high-cost drug above the CMS floor. '
            f'The top tenth of them account for <b>{pct(t["top_decile_share"])}</b> of the spend, so a first wave can start with a short list of practices.</p>'
            '<div class="two"><div class="scroll"><table class="t"><thead><tr><th>State</th><th>Spend</th><th>Share</th></tr></thead>'
            f'<tbody>{st}</tbody></table></div><div class="scroll"><table class="t"><thead><tr><th>Prescriber</th><th>City</th><th>Type</th>'
            f'<th>Spend</th><th>Drugs</th></tr></thead><tbody>{pr}</tbody></table></div></div>'
            '<p class="note">Prescribers shown by initials. The full list is in the public CMS file; the pipeline keeps NPIs in <code>data/npi.csv.gz</code>.</p>')


def method(scores: dict) -> str:
    w = scores["weights"]
    rows = "".join(f'<tr><td>{E(LABELS[k])}</td><td class="n">{v:.2f}</td></tr>' for k, v in w.items())
    cov = scores.get("coverage", {})
    cd, cb = cov.get("part_d", {}), cov.get("part_b", {})
    src = scores["sources"]
    form = src.get("formulary", {})
    return ('<ol class="steps">'
            f'<li><b>High-cost drugs.</b> {src["spending_partd"]["high_cost"]} Part D drugs and {src["spending_partb"]["high_cost"]} Part B drugs '
            f'average at least $11,400 a year per Medicare beneficiary (twelve months at the $950 specialty-tier threshold) and have at least $1M of spend ({src["spending_partd"]["year"]} data).</li>'
            f'<li><b>Who writes them.</b> Every prescriber of those drugs, from the CMS provider-level files. CMS hides pairs under 11 claims, so the visible prescribers carry '
            f'{pct(cd.get("share_visible"))} of national Part D spend on these drugs and {pct(cb.get("share_visible"))} of Part B spend (the rest of Part B is billed by hospital outpatient departments).</li>'
            f'<li><b>Prior authorization.</b> For each Part D drug, the share of the {form.get("formularies", "")} plan formularies in the CMS formulary file that flag it for prior authorization, '
            f'matched through RxNorm ({form.get("drugs_matched", "")} of {form.get("drugs", "")} drugs matched).</li>'
            '<li><b>Score.</b> Each metric is scaled 0 to 1 across the candidates (log scale for the size metrics) and weighted. The weights below are the defaults; the tool at the top lets you change them.</li>'
            '<li><b>Memo.</b> Claude writes the recommendation from the table, and a guard rejects any number not in the data, a pick that is already served, or a reason with no metric behind it.</li></ol>'
            f'<div class="scroll"><table class="t"><thead><tr><th>Metric</th><th>Default weight</th></tr></thead><tbody>{rows}</tbody></table></div>')


CSS = """
.head h1{margin:40px 0 14px}.head .lead{max-width:40em}
.desk{display:grid;grid-template-columns:300px minmax(0,1fr);gap:0;margin:32px 0 0;border:1px solid var(--rule);border-radius:16px;background:#f7f7f5;overflow:hidden}
.knobs{padding:22px 22px;border-right:1px solid var(--rule)}
.knobs h2,.board h2{all:unset;display:block;font:300 22px/1.2 var(--serif);margin-bottom:6px}
.knobs p{margin:0 0 16px;font-size:14px;color:var(--ink-2)}
.knob{margin:0 0 14px}.knob label{display:flex;justify-content:space-between;font-size:14px}.knob label b{font:400 13px var(--mono)}
.knob input{width:100%;accent-color:var(--green)}
.knobs button{min-height:32px;padding:0 14px;border:1px solid var(--rule);border-radius:999px;background:var(--paper);font:500 13px var(--sans);cursor:pointer}
.board{padding:22px 24px;min-width:0}
.brow{display:grid;grid-template-columns:2.2em minmax(0,1fr) 9em 4.2em;gap:14px;align-items:center;padding:12px 0;border-top:1px solid var(--rule-soft)}
.brow:first-of-type{border-top:0}
.brow .rk{font:300 28px/1 var(--serif)}
.brow .nm b{display:block;font-weight:500}.brow .nm span{display:block;font-size:13px;color:var(--ink-2)}
.brow .bar{height:10px;border-radius:999px;background:var(--rule-soft);overflow:hidden}.brow .bar i{display:block;height:100%;background:var(--green)}
.brow .sc{font:300 24px/1 var(--serif);text-align:right;font-variant-numeric:tabular-nums}
.brow.top .rk,.brow.top .nm b{color:var(--green-deep)}
.layout{display:grid;grid-template-columns:minmax(0,1fr) 270px;gap:56px;align-items:start;margin-top:8px}
.side{position:sticky;top:24px;margin-top:64px;display:grid;gap:22px;font-size:14px;color:var(--ink-2)}
.side h3{margin:0 0 6px;font:500 13px/1.3 var(--sans);color:var(--ink)}.side p{margin:0}
.side nav a{display:block;padding:5px 0;color:var(--ink-2);text-decoration:none;border-bottom:1px solid var(--rule-soft)}
.side pre{font-size:12px;margin:6px 0 0;white-space:pre-wrap}
.content section{scroll-margin-top:16px}
.point{font-size:17px;max-width:42em;margin:0 0 18px}.point b{font-weight:500}
.note{color:var(--ink-2);font-size:14.5px;max-width:44em;margin-top:12px}
.n{font-family:var(--mono);font-size:13px}.tag{font:400 12px/1 var(--mono);border:1px solid var(--rule);border-radius:999px;padding:3px 7px;white-space:nowrap}
.v{white-space:nowrap;font-weight:500}.v.ok{color:var(--green)}.v.bad{color:var(--ink)}.why{font-weight:400;font-size:13px;color:var(--ink-2)}
.ch{font-size:13px;color:var(--ink-2);margin:0 0 4px}
.memo{border:1px solid var(--rule);border-radius:16px;background:#f7f7f5;padding:22px 24px;margin:0 0 18px}
.memo h3{margin:0 0 8px;font:300 24px/1.25 var(--serif)}.memo h4{margin:16px 0 6px;font:500 14px var(--sans)}
.memo ol,.memo ul{margin:0;padding-left:20px;font-size:15px}.memo li{margin-bottom:6px}.memo p{margin:0;font-size:15px}
.chart{margin:0}.chart svg{width:100%;height:auto;display:block}.chart text{font:400 12px var(--sans);fill:var(--ink)}
.chart .cv{font-family:var(--mono);font-size:11px;fill:var(--ink-2)}.chart .sv{fill:var(--ink-2)}
.chart figcaption{display:flex;flex-wrap:wrap;gap:6px 18px;font-size:13px;color:var(--ink-2);margin-top:10px}
.chart figcaption span{display:inline-flex;align-items:center;gap:8px}.chart i{width:12px;height:12px;border-radius:3px;display:inline-block}
.kd{background:var(--green)}.kb{background:var(--green-wash);border:1px solid var(--green)}
tr.sv td{color:var(--ink-2)}
.two{display:grid;grid-template-columns:minmax(0,14em) minmax(0,1fr);gap:20px}
.robust{margin:14px 0 0}.robust b{font-weight:500}
.sub{font:300 20px/1.25 var(--serif);margin:24px 0 6px}.lim{padding-left:20px;max-width:44em;font-size:15px}.lim li{margin-bottom:10px}.lim b{font-weight:500}
.steps{padding-left:20px;max-width:44em;font-size:15px}.steps li{margin-bottom:10px}
@media (max-width:1000px){.layout{grid-template-columns:minmax(0,1fr);gap:0}.side{position:static;margin-top:48px}}
@media (max-width:760px){.desk{grid-template-columns:minmax(0,1fr)}.knobs{border-right:0;border-bottom:1px solid var(--rule)}
 .two{grid-template-columns:minmax(0,1fr)}.brow{grid-template-columns:2em minmax(0,1fr) 3.6em}.brow .bar{grid-column:2/-1;grid-row:2}}
"""

JS = """
const D=JSON.parse(document.getElementById('data').textContent);
const M=['spend','prescribers','per_prescriber','pa_share','growth'],LOG={spend:1,prescribers:1,per_prescriber:1};
const fmt=v=>v>=1e9?'$'+(v/1e9).toFixed(1)+'B':v>=1e6?'$'+(v/1e6).toFixed(0)+'M':'$'+Math.round(v/1e3)+'K';
const pct=v=>v==null?'n/a':Math.round(v*100)+'%';
function norm(pool){const n={};pool.forEach(f=>n[f.family]={});M.forEach(m=>{const vals={};pool.forEach(f=>{const v=f[m];if(v==null)return;vals[f.family]=LOG[m]?Math.log10(Math.max(v,1)):v;});
 const xs=Object.values(vals);if(!xs.length)return;const lo=Math.min(...xs),hi=Math.max(...xs);pool.forEach(f=>n[f.family][m]=(f.family in vals&&hi>lo)?(vals[f.family]-lo)/(hi-lo):0);});return n;}
function draw(){const w={};M.forEach(m=>w[m]=+document.getElementById('w-'+m).value);
 M.forEach(m=>document.getElementById('o-'+m).textContent=w[m].toFixed(2));
 const tot=M.reduce((a,m)=>a+w[m],0)||1;const pool=D.families.filter(f=>!f.served);const n=norm(pool);
 const rows=pool.map(f=>({f,s:M.reduce((a,m)=>a+(n[f.family][m]||0)*w[m],0)/tot})).sort((a,b)=>b.s-a.s);
 document.getElementById('rows').innerHTML=rows.map((r,i)=>`<div class="brow${i?'':' top'}"><span class="rk">${i+1}</span><span class="nm"><b>${r.f.label}</b><span>${fmt(r.f.spend)} high-cost spend, ${r.f.prescribers.toLocaleString()} prescribers, PA ${pct(r.f.pa_share)}, growth ${pct(r.f.growth)}. Top: ${r.f.top.join(', ')}</span></span><span class="bar"><i style="width:${(r.s*100).toFixed(0)}%"></i></span><span class="sc">${r.s.toFixed(2)}</span></div>`).join('');}
M.forEach(m=>document.getElementById('w-'+m).addEventListener('input',draw));
document.getElementById('reset').addEventListener('click',()=>{M.forEach(m=>document.getElementById('w-'+m).value=D.weights[m]);draw();});
draw();
"""


def main() -> None:
    scores = json.loads((ROOT / "data" / "scores.json").read_text())
    rp = ROOT / "runs" / "memo_runs.json"
    runs = json.loads(rp.read_text()) if rp.exists() else None
    bd = board_data(scores)
    knobs = "".join(f'<div class="knob"><label for="w-{m}">{E(LABELS[m])} <b id="o-{m}"></b></label>'
                    f'<input id="w-{m}" type="range" min="0" max="1" step="0.05" value="{scores["weights"][m]}"></div>' for m in LABELS)
    scored = [s for s in scores["families"].values() if s["prescribers"] >= scores["min_prescribers"]]
    yr = scores["sources"]["spending_partd"]["year"]
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Specialty Expansion Scorer</title>
<meta name="description" content="Ranks which medical specialty an AI medication-access network should enter next, from public Medicare prescribing, drug spend and formulary prior-auth data.">
<style>{CSS}</style></head><body><main>
<div class="head"><h1>Specialty Expansion Scorer</h1>
<p class="lead">Which specialty should a network that handles prior authorization, financial assistance and pharmacy routing for high-cost drugs enter next? This ranks every specialty it does not serve yet on public Medicare data ({yr}), and Claude writes the recommendation with every number checked.</p></div>
<section class="desk" aria-label="Specialty ranking">
<div class="knobs"><h2>Weights</h2><p>Move a slider and the ranking updates. Dermatology, GI, rheumatology and allergy are left out because they are served today.</p>{knobs}
<button type="button" id="reset">Reset to defaults</button></div>
<div class="board"><h2>Where to go next</h2><div id="rows" aria-live="polite"></div></div>
</section>
{robust_note(scores)}
<div class="layout"><div class="content">
<section id="spend"><h2>Where the high-cost drugs are</h2>{spend_chart(scored)}</section>
<section id="memo"><h2>The recommendation</h2>{memo_block(runs, scores)}{first_try()}</section>
<section id="backtest"><h2>Back-test on the served specialties</h2>{backtest(scores)}</section>
<section id="targets"><h2>First wave for {E(scores["targets"]["label"].lower())}</h2>{targets(scores)}</section>
<section id="method"><h2>How the score works</h2>{method(scores)}</section>
<section id="limits"><h2>Limits</h2>{limits(scores)}</section>
</div>
<aside class="side" aria-label="About this build">
<nav aria-label="On this page"><a href="#spend">Where the drugs are</a><a href="#memo">The recommendation</a><a href="#backtest">Back-test</a><a href="#targets">First wave</a><a href="#method">How it works</a><a href="#limits">Limits</a></nav>
<div><h3>Data</h3><p>All numbers are public CMS data: Part D and Part B Spending by Drug, Part D Prescribers by Provider and Drug, Physician and Other Practitioners by Provider and Service, and the quarterly Part D formulary file, matched with NLM RxNav. Medicare is a proxy for the whole market. No company's internal data is used. Which specialties are served comes from press coverage.</p></div>
<div><h3>Run it yourself</h3><p>Python 3.12. The CMS pulls run in GitHub Actions.</p><pre>pip install -r requirements.txt
python scripts/build_scores.py
python scripts/check_memos.py</pre></div>
<div><a class="pill" href="https://github.com/pg2342-hub/{REPO}">Code on GitHub</a></div>
</aside></div>
</main>
<script type="application/json" id="data">{json.dumps(bd)}</script>
<script>{JS}</script></body></html>"""
    out = ROOT / "docs" / "index.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(page, encoding="utf-8")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "demo_chrome.py"), str(out), "--repo", REPO], check=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
