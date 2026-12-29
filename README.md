# `automorphic-pit` (`pit-spine-us`)

![One ticker. Two different issuers.](cover.png)

Run `pip install automorphic-pit==0.1.1` then `automorphic-pit demo`. [Explore publication timing in your browser](https://automorphic-research.github.io/daily-essence/fomc.html).

## Read the verdicts separately

The released demo above should show FAIL for bare BBBY across issuers, PASS for FB to META under one CIK, and ABSTAIN for date-only availability. These verdicts concern individual cases.

**Source checkout only.** Identity PASS covers issuer continuity within the checked scope. Inspect all findings. A declared listing code of XNYS against XNAS for the same ticker, CIK and active date produces a separate `venue_mic` FAIL (`MIC_MISMATCH`). Matching supported codes pass. Missing, conflicting or unsupported codes yield ABSTAIN (`MIC_UNKNOWN`). Only XNYS and XNAS are supported.

A `mic` or `exchange` column on either side requests the check. Supply explicit `mic` on both sides. Exchange names are never converted. With neither column the venue is unchecked. This comparison cannot verify execution venue or actual listing history.

[![CI](https://github.com/automorphic-research/pit-spine-us/actions/workflows/ci.yml/badge.svg)](https://github.com/automorphic-research/pit-spine-us/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/automorphic-pit)](https://pypi.org/project/automorphic-pit/)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25014068.svg)](https://doi.org/10.5281/zenodo.25014068)
[![Hugging Face Dataset](https://img.shields.io/badge/Hugging%20Face-us--pit--sec--evidence-ffd21e?logo=huggingface&logoColor=000)](https://huggingface.co/datasets/automorphic-research/us-pit-sec-evidence)
[![Python 3.10–3.13](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-3776ab)](https://github.com/automorphic-research/pit-spine-us/blob/main/pyproject.toml)
[![Code License: MIT](https://img.shields.io/badge/code-MIT-2ea043)](./LICENSE)
[![Data License: CC BY 4.0](https://img.shields.io/badge/data-CC%20BY%204.0-0969da)](./DATA_LICENSE)

**Fail-closed US equity point-in-time (PIT) and ticker-reuse identity auditor — with curated primary-source SEC EDGAR evidence cards and a stdlib read-only MCP server for AI research agents.**

> Built by **[Automorphic Research](https://automorphic-research.github.io)** (得一研究) · Maintained by [`alex10change`](https://github.com/alex10change) (Founder) · [GitHub Org](https://github.com/automorphic-research) · [Hugging Face Dataset](https://huggingface.co/datasets/automorphic-research/us-pit-sec-evidence)  
> **Code License**: `MIT` · **Public Evidence Compilation & Reports License**: `CC BY 4.0`

![The BBBY Double-Trap: Bare-Ticker Stitching vs Automorphic PIT](./docs/bbby_trap_diagram.svg)

---

## Try It in 15 Seconds (Zero Setup — No Own Data Required)

```bash
pip install automorphic-pit==0.1.1
automorphic-pit demo
automorphic-pit lookup BBBY
```

Expected output from `automorphic-pit demo`:

```text
=== Automorphic PIT Built-In Demo (Zero Setup, 100% Local) ===

1) Bare-ticker BBBY (2021..2025): FAIL (exit 1)
   [FAIL] KNOWN_US_TICKER_REUSE_CLASH: Bare ticker BBBY spans 2021-01-04 to 2025-10-15 without `cik` across known US SEC ticker reuse between CIKs ['0000886158', '0001130713'].

2) Legitimate same-CIK rename FB->META (CIK 0001326801): PASS (exit 0)

3) Date-only available_at (ambiguous intraday boundary): ABSTAIN (exit 2)
   [ABSTAIN] DATE_ONLY_AVAILABLE_AT: Column `available_at` contains date-only values (YYYY-MM-DD) without intraday time or timezone; parsing date-only values as 00:00:00Z risks same-day look-ahead leakage (fail-closed abstention).
```

Optional Parquet support (`pyarrow`):

```bash
pip install "automorphic-pit[parquet]==0.1.1"
```

---

## Why This Exists

Most quantitative backtests do not fail because the statistical model was too simple—they fail silently at the **data boundary**:

1. **Cross-Entity Ticker Reuse Stitching**: A bare `ticker` join silently merges two completely different legal corporations into one continuous price series—e.g., `BBBY` (**legacy Bed Bath & Beyond Inc., CIK `0000886158`, Form `25-NSE` filed `2023-07-10`** vs. **CIK `0001130713`, formerly Overstock / Beyond, which filed an Item 5.03 Form 8-K on `2025-08-22` disclosing its `2025-08-18` charter rename and expected `2025-08-29` ticker switch to `BBBY`, then later renamed to Neighborhood Intelligence, Inc. `NXH` in 2026**), `DELL` (`0000826083` → `0001571996`), and `ARM` (`0001057997` → `0001973239`).
2. **Survivorship & Coverage Gaps**: Multi-year equity panels fetched from survivor-only APIs omit bank failures (`SIVB`), take-privates (`TWTR`, `ATVI`, `VMW`, `XLNX`, `CERN`, `CTXS`, `WORK`), and bankruptcies (`WE`), inflating historical performance.
3. **Bi-Temporal & Dissemination Leakage**: Fundamental or event tables missing `available_at`, storing date-only or timezone-naive timestamps, overwriting restatements without versioning, or consuming SEC `acceptanceDateTime` prior to acceptance or inside a short web-dissemination policy window.
4. **AI Research Agent "Accidental Cheating"**: Coding and research agents (Claude Code, Codex, Cursor) readily build backtests over dirty local CSV/Parquet files unless deterministic, fail-closed data guardrails sit in their tool loop.

---

## What `PASS`, `FAIL`, and `ABSTAIN` Actually Guarantee

`automorphic-pit` is designed for CI pipelines where a **false green light** is worse than a loud error:

| Verdict | Exit Code | Exact Meaning |
|---|---:|---|
| **`PASS`** | `0` | All required inputs for the invoked mode were present and every executed rule passed. Always inspect `metadata.checks_executed`, `metadata.checks_skipped`, and `metadata.coverage_completeness` before treating a sentinel scan as full-universe verification. |
| **`WARN`** | `0` | Non-fatal heuristic risk signal (e.g., low dead-name ratio or missing terminated benchmark sentinels). |
| **`FAIL`** | `1` | Deterministic violation detected: cross-entity ticker reuse, unrecognized/mismatched `cik` against SEC registry or `entity_map`, out-of-bounds entity map dates, exact `(as_of_date, ticker)` gap vs. reference universe, direct look-ahead (`signal_time < available_at` or `signal_time < filing_accepted_at`), policy propagation buffer violation, or unversioned restatement collision. |
| **`ABSTAIN`** | `2` | Required provenance is missing, empty, or ambiguous (missing/date-only/naive `available_at`, null `signal_time`, missing `entity_col`/`period_end_col`, empty `reference_universe`, or unmapped reuse boundary). Fails closed by default; override explicitly with `--allow-abstain`. |

### Honest Engineering Scope (`v0.1.1`)
- **Identity Layer**: Audits `(ticker, cik)` continuity against supplied `entity_map` intervals and curated SEC reuse/rename evidence. Security share-class and exchange venue keys are documented conceptually in the schema but are not yet enforced as separate primary keys in `v0.1.1`.
- **Legitimate Rename Controls**: Verified against documented same-CIK controls (`FB → META`, `GPS → GAP`, `SQ → XYZ`) in our regression suite; these fixtures serve as deterministic smoke tests, not a production precision/recall benchmark.
- **Curated SEC Evidence (`CC BY 4.0`)**: Rebuilt deterministically from official `data.sec.gov` submissions JSON for 18 curated cases (not automated full-universe ticker discovery from filings). `exchange_last_trading_date` is marked `"unknown"` rather than fabricated from Form 25 filings.
- **EDGAR Propagation Buffer (`+5m` default)**: Configurable **policy parameter** motivated by SEC's Webmaster FAQ (1–3+ min typical public web lag), not observed dissemination time or a tradability guarantee.

---

## Usage (CLI, Python CI Gate & Read-Only MCP)

### 1. Audit a US Equity Price Panel

```bash
# Sentinel scan against bundled curated SEC reuse & termination evidence:
automorphic-pit audit-prices path/to/prices.csv

# Strict CI audit with explicit entity validity map & exact-date PIT reference universe:
automorphic-pit audit-prices path/to/prices.csv \
  --entity-map path/to/entity_map.csv \
  --reference-universe path/to/ref_universe.csv \
  --format json
```

### 2. Audit a Bi-Temporal Fundamental / Event Table

```bash
automorphic-pit audit-bitemporal path/to/fundamentals.csv --propagation-lag-minutes 5
```

### 3. Python CI Gate

```python
from automorphic_pit import assert_pit_integrity, run_price_panel_audit

report = run_price_panel_audit("prices.parquet", entity_map="entity_map.csv")
assert_pit_integrity(report)  # Raises PITIntegrityError on FAIL or ABSTAIN
```

### 4. Connect to AI Agents via Read-Only MCP

The MCP transport uses Python stdlib JSON-RPC 2.0 over stdio (the package itself depends on `pandas`, and optionally `pyarrow` for Parquet).

```json
{
  "mcpServers": {
    "automorphic-pit": {
      "command": "automorphic-pit",
      "args": ["mcp"]
    }
  }
}
```

Exposed read-only MCP tools: `audit_price_panel`, `audit_bitemporal_table`, `lookup_ticker_evidence`, `list_evidence_cases`.

> **Honest MCP Trust Boundary**: The MCP server performs no outbound network calls itself and redacts raw payload rows from violation evidence, **but** it returns structured JSON reports to the connected AI client/host (which may transmit tool results to a remote LLM). Test workflows on public or synthetic fixtures before pointing an external LLM host at proprietary local tables. A data guardrail also cannot prevent look-ahead knowledge originating from an LLM's own pretraining weights.

---

## Clean-Room Reproducibility & Report #001

Rebuild the curated SEC EDGAR evidence dataset live from `data.sec.gov` and verify SHA-256 hashes:

```bash
automorphic-pit build-evidence
automorphic-pit verify-manifest datasets/manifest.json
```

Read and reproduce our inaugural report:
- **[Report #001: US Equity Data Truth](reports/001-us-equity-data-truth/report.md)**
- Run `python reports/001-us-equity-data-truth/reproduce.py`

---

## Maintainer & Collaboration

Maintained by **`alex10change`** (Founder, [Automorphic Research](https://automorphic-research.github.io)).  
Open to technical exchange with institutional quantitative engineering teams and independent researchers on point-in-time data integrity, historical identifier mapping, filing lineage, and CI verification.
- Public counterexamples & bug reports: [GitHub Issues](https://github.com/automorphic-research/pit-spine-us/issues)
- Security disclosures & engineering inquiries: `automorphic.ops@gmail.com`

---

## Disclaimer

This repository provides open-source data verification tooling and public regulatory metadata indices for research and engineering purposes only. It does **not** redistribute proprietary exchange market data, does **not** provide investment advice, portfolio management, or capital solicitation, and does **not** certify trading strategy profitability.
