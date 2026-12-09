# Report #001: US Equity Data Truth — Entity Identity Clashes, Survivorship Gaps, and Bi-Temporal Leakage

> **Author**: Automorphic Research (得一研究)  
> **Date**: 2026-12-08  
> **License**: CC BY 4.0  
> **Reproduce**: `python reports/001-us-equity-data-truth/reproduce.py`  
> **Evidence Manifest**: `datasets/manifest.json` (`us_sec_evidence.csv` SHA-256 `f8abff4f1f1cff685bfecaa7de1db0e187c72d09a18a54dabd5611ddc6a3fa4a`)

---

## Executive Summary

Quantitative backtests over U.S. equities routinely fail out-of-sample not because of weak modeling, but because **three structural data-boundary defects** silently corrupt historical panels before a single factor is computed:

1. **Cross-Entity Ticker Reuse Stitching**: Joining prices or fundamentals by bare `ticker` silently merges unrelated legal issuers into one continuous series.
2. **Survivorship Bias**: Survivor-only price pulls omit bankruptcies, failures, and take-privates—making downside risk vanish from historical simulation.
3. **Bi-Temporal & Dissemination Leakage**: Treating period-end dates, unversioned restatements, timezone-naive timestamps, or zero-lag SEC `acceptanceDateTime` values as immediately tradable leaks future information.

Every example in this report is 100% reproducible using only official public SEC EDGAR submissions JSON (`data.sec.gov`) and self-contained test fixtures—zero proprietary vendor data required.

---

## 1. Failure Mode I: Cross-Entity Ticker Reuse (vs. Legitimate Renames)

Financial identifiers live on **three distinct layers** that naive pipelines collapse into one string:
- **Legal Registrant (`CIK`)**: An SEC filer (which can still issue multiple share classes, ADRs, ETNs, or ETF series/classes).
- **Security Instrument**: A specific tradable equity or debt instrument.
- **Ticker Symbol (`Ticker`)**: A reusable exchange venue label.

### Live SEC EDGAR Evidence: Three Iconic U.S. Ticker Reuse Clashes

| Ticker | Predecessor Legal Entity (`CIK`) | Predecessor SEC Anchor | Successor Legal Entity (`CIK`) | Successor SEC Anchor |
|---|---|---|---|---|
| **`BBBY`** | `20230930-DK-Butterfly-1, Inc.` (f/k/a Bed Bath & Beyond Inc.) · `0000886158` | Form `25-NSE` · `2023-07-10` · [`0001354457-23-000478`](https://www.sec.gov/Archives/edgar/data/886158/000135445723000478/xslF25X02/primary_doc.xml) | `NEIGHBORHOOD INTELLIGENCE, INC.` (f/k/a Bed Bath & Beyond, Inc. `2025-09..2026-08` / Beyond, Inc. / Overstock.com) · `0001130713` | Form `8-K` (Item 5.03) · `2025-08-22` · [`0001140361-25-032363`](https://www.sec.gov/Archives/edgar/data/1130713/000114036125032363/ef20054350_8k.htm) |
| **`DELL`** | `DELL INC` (pre-LBO public issuer) · `0000826083` | Form `25-NSE` · `2013-10-29` · [`0001354457-13-000201`](https://www.sec.gov/Archives/edgar/data/826083/000135445713000201/xslF25X02/primary_doc.xml) | `Dell Technologies Inc.` (Class C common stock, f/k/a Denali Holding Inc.) · `0001571996` | Form `8-A12B` · `2018-12-26` · [`0001193125-18-357325`](https://www.sec.gov/Archives/edgar/data/1571996/000119312518357325/d679300d8a12b.htm) |
| **`ARM`** | `ARM HOLDINGS PLC` (pre-SoftBank) · `0001057997` | Form `25-NSE` · `2016-09-02` · [`0001354457-16-000481`](https://www.sec.gov/Archives/edgar/data/1057997/000135445716000481/xslF25X02/primary_doc.xml) | `ARM HOLDINGS PLC /UK` (2023 IPO registrant) · `0001973239` | Form `424B4` · `2023-09-14` · [`0001193125-23-235320`](https://www.sec.gov/Archives/edgar/data/1973239/000119312523235320/d550931d424b4.htm) |

**The `BBBY` Double-Trap**: As verified directly from `data.sec.gov` on `2026-12-08`, not only did two completely separate registrants (`0000886158` and `0001130713`) share both the ticker **`BBBY`** and the corporate name **"Bed Bath & Beyond"**, by late 2026 `CIK 0001130713` had renamed yet again to `NEIGHBORHOOD INTELLIGENCE, INC.` under ticker **`NXH`**! Any pipeline relying on a static snapshot of SEC's current `company_tickers.json` cannot even see `BBBY` in the current ticker map—let alone separate the two corporations across 2023–2026.

### Negative Controls: Legitimate Corporate Renames Must NOT Trigger False Alarms

An overly aggressive ticker checker breaks production when a single legal entity simply changes its ticker symbol. Our bundled SEC negative controls verify that `automorphic-pit` preserves continuity when `CIK` is unchanged:
- **`FB → META`**: `Meta Platforms, Inc.` (`CIK 0001326801`, f/k/a `Facebook Inc`) → **`PASS`**
- **`GPS → GAP`**: `GAP INC` (`CIK 0000039911`) → **`PASS`**
- **`SQ → XYZ`**: `Block, Inc.` (`CIK 0001512673`, f/k/a `Square, Inc.`) → **`PASS`**

---

## 2. Failure Mode II: Survivorship Bias & Honest Completeness Boundaries

In our clean-room evidence table (`datasets/us_sec_evidence.csv`), we bundle 9 major U.S. Form `25-NSE` deregistration sentinels across 2021–2023 (`SIVB`, `TWTR`, `ATVI`, `VMW`, `XLNX`, `CERN`, `CTXS`, `WE`, `WORK`).

Two strict engineering rules govern our survivorship auditor:
1. **Form 25 ≠ Exchange Last Trading Day**: Per 17 CFR §240.12d2-2, Form 25 delisting generally takes effect 10 days after filing (Section 12(b) deregistration typically 90 days), while exchange trading halts often occur earlier and OTC trading may persist afterward. Therefore, `exchange_last_trading_date` is explicitly marked **`unknown`** in our SEC-only table—never fabricated.
2. **Honest Completeness Reporting**: A panel-only `dead_name_ratio == 0.0` check proves survivorship bias *presence*, but cannot prove universe *completeness* without a point-in-time historical constituent reference table. Our report explicitly sets `coverage_completeness = "unverified_without_reference_universe"` unless a historical reference universe is supplied.

---

## 3. Failure Mode III: Bi-Temporal & EDGAR Dissemination Leakage

Even when fundamental datasets store filing dates, intraday and event-driven pipelines leak future data in three subtle ways:
1. **Missing or timezone-naive `available_at`**: Silent local-time vs. UTC/ET confusion causes multi-hour intraday look-ahead leaks. `automorphic-pit` fails closed (`ABSTAIN`).
2. **Zero-lag SEC `acceptanceDateTime` assumption**: Per SEC EDGAR's Webmaster FAQ, public web availability typically lags acceptance by 1–3 minutes (and longer under load). `audit_bitemporal` enforces a configurable dissemination buffer (default: **5 minutes**).
3. **Unversioned restatement overwrites**: Two conflicting metric values at the same `(entity, period_end, metric, available_at)` key trigger `UNVERSIONED_RESTATEMENT_COLLISION` (`FAIL`).

---

## 4. Reproducing All Audits Locally

```bash
python reports/001-us-equity-data-truth/reproduce.py
```

Expected verified outcomes:
- **Demo A (Bare-Ticker Reuse Panel)**: `FAIL` — catches `BBBY`, `DELL`, and `ARM` cross-entity stitches with exact SEC Accession links while passing `META`.
- **Demo B (6-Year Survivor-Only Panel)**: `FAIL` (`ZERO_DEAD_NAMES_SURVIVOR_PANEL`, `dead_name_ratio=0.0`) + `WARN` (`ALL_TERMINATED_SENTINELS_MISSING`).
- **Demo C (Bi-Temporal Table)**: `FAIL` — catches both `INSUFFICIENT_EDGAR_PROPAGATION_BUFFER` (1 min < 5 min) and `UNVERSIONED_RESTATEMENT_COLLISION`.
