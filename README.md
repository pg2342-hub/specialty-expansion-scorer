# specialty-expansion-scorer

[![ci](https://github.com/pg2342-hub/specialty-expansion-scorer/actions/workflows/ci.yml/badge.svg)](https://github.com/pg2342-hub/specialty-expansion-scorer/actions/workflows/ci.yml)

Which medical specialty should a medication-access network enter next? This build answers it with public Medicare data: where the high-cost drugs are written, how many offices write them, how often Part D plans put them behind prior authorization, and how fast that spend is growing. Then Claude writes the one-page recommendation, and a guard checks every number in it against the data.

**Demo:** https://pranavgudise.dev/specialty-expansion-scorer/

## How it works

1. **High-cost drugs.** `scripts/fetch_spending.py` reads the newest CMS Part D and Part B Spending by Drug files. A drug counts as high-cost when Medicare's average spend per beneficiary is at least $11,400 a year (twelve months at the $950 Part D specialty-tier threshold) and its total spend is at least $1M.
2. **Who writes them.** `scripts/fetch_prescribers.py` pulls every prescriber of those drugs from "Medicare Part D Prescribers by Provider and Drug" and, for physician-administered drugs, "Medicare Physician and Other Practitioners by Provider and Service". Provider types roll up to specialty families in `data/specialty_map.yaml`.
3. **Prior authorization.** `scripts/fetch_formulary.py` reads the CMS Part D formulary file (every plan formulary's PRIOR_AUTHORIZATION_YN flag by RxNorm code) and matches each drug through the NLM RxNav API. A specialty's PA share is the share of formularies requiring PA, weighted by that specialty's claims.
4. **Score.** `scripts/build_scores.py` scores each family on five metrics (weights in `data/weights.yaml`): spend, prescribers, spend per prescriber, PA share and two-year growth. Specialties already served are left out of the candidate ranking and used as a back-test: if the method is sound, they should rank near the top when everything is scored together.
5. **Memo.** `scripts/write_memo.py` gives Claude the scored table and asks for the CEO memo (pick, reasons with the metrics they rest on, runner-up, risks, first 30 days, what would change the call). `scorer/memo.py` rejects a memo if any number is not in the facts, the pick is a served specialty, or a reason cites no metric. Three runs are recorded.

```
pip install -r requirements.txt
pytest -q
python scripts/build_scores.py      # rebuild the scores from the committed data
python scripts/check_memos.py       # re-check the recorded memos, no API key needed
```

## Live runs

The CMS, RxNav and Anthropic hosts run from GitHub Actions (`.github/workflows/live.yml`, on demand). The workflow commits the pulled data, the scores, the memo runs and the rebuilt demo.

## Data note

All counts are public CMS data. CMS hides any provider and drug pair under 11 claims (Part D) or 11 beneficiaries (Part B), so small prescribers are missing; `data/coverage.json` says how much of national spend is visible. Part B national spend includes hospital outpatient billing that the practitioner file does not carry. Medicare is a proxy for the commercial market. Nothing here uses any company's internal data. The memo guard checks numbers, not comparisons: the recorded memos round oncology's $2.2M and rheumatology's $1.7M per prescriber both to $2M and call them the same.
