# `automorphic-pit` (`pit-spine-us`)

[![CI](https://github.com/automorphic-research/pit-spine-us/actions/workflows/ci.yml/badge.svg)](https://github.com/automorphic-research/pit-spine-us/actions/workflows/ci.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25014069.svg)](https://doi.org/10.5281/zenodo.25014069)
[![Hugging Face Dataset](https://img.shields.io/badge/Hugging%20Face-us--pit--sec--evidence-ffd21e?logo=huggingface&logoColor=000)](https://huggingface.co/datasets/automorphic-research/us-pit-sec-evidence)
[![Python 3.10–3.13](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-3776ab)](https://github.com/automorphic-research/pit-spine-us/blob/main/pyproject.toml)
[![Code License: MIT](https://img.shields.io/badge/code-MIT-2ea043)](./LICENSE)
[![Data License: CC BY 4.0](https://img.shields.io/badge/data-CC%20BY%204.0-0969da)](./DATA_LICENSE)

**Fail-closed US equity point-in-time (PIT) and ticker-reuse identity auditor — with a clean-room SEC EDGAR public evidence registry and a zero-dependency read-only MCP server for AI research agents.**

> Built by **[Automorphic Research](https://automorphic-research.github.io)** (得一研究) · [GitHub Org](https://github.com/automorphic-research) · [Hugging Face Dataset](https://huggingface.co/datasets/automorphic-research/us-pit-sec-evidence)  
> **Code License**: `MIT` · **Public Evidence Data & Reports License**: `CC BY 4.0` (commercial & institutional use permitted with attribution)

![The BBBY Double-Trap: Bare-Ticker Stitching vs Automorphic PIT](./docs/bbby_trap_diagram.svg)

---

## Why This Exists

Most quantitative backtests do not fail because the statistical model was too simple—they fail silently at the **data boundary**:

1. **Cross-Entity Ticker Reuse Stitching**: A bare `ticker` join silently stitches two completely different legal corporations into one continuous price series—e.g., `BBBY` (**legacy Bed Bath & Beyond Inc., CIK `0000886158`, Form `25-NSE` 2023-07-10** vs. **CIK `0001130713`, formerly Overstock / Beyond, which adopted `BBBY` via Item 5.03 8-K on 2025-08-22 and subsequently renamed to Neighborhood Intelligence, Inc. `NXH` in Aug 2026**), `DELL` (`0000826083` → `0001571996`), and `ARM` (`0001057997` → `0001973239`).
2. **Survivorship Bias**: Multi-year equity panels fetched from survivor-only APIs omit bank failures (`SIVB`), take-privates (`TWTR`, `ATVI`, `VMW`, `XLNX`, `CERN`, `CTXS`, `WORK`), and bankruptcies (`WE`), inflating historical performance.
3. **Bi-Temporal & Dissemination Leakage**: Fundamental or event tables missing `available_at`, using timezone-naive intraday timestamps, overwriting restatements without versioning, or consuming SEC `acceptanceDateTime` with zero web propagation lag (SEC EDGAR public web availability lags acceptance by 1–3+ minutes).
4. **AI Research Agent "Accidental Cheating"**: Coding and research agents (Claude Code, Codex, Cursor) readily build backtests over dirty local CSV/Parquet files unless deterministic, fail-closed data guardrails sit in their tool loop.

---

## What Makes `automorphic-pit` Different

- **Explicit Three-Layer Identity Separation**: Distinguishes Legal Issuer (`CIK`), Security, and mutable Ticker—catching bare-ticker cross-entity stitching while passing **legitimate corporate renames** (`FB → META`, `GPS → GAP`, `SQ → XYZ`) with zero false positives.
- **Fail-Closed Abstention (`ABSTAIN`)**: When required provenance (`available_at`, persistent entity IDs, or reference universe bounds) is missing or ambiguous, the auditor refuses to issue a silent `PASS` (exit code `2` in CI).
- **100% Clean-Room SEC EDGAR Evidence (`CC BY 4.0`)**: Every bundled evidence card is rebuilt from scratch solely from official `data.sec.gov` submissions JSON, carries a clickable SEC Accession link and SHA-256 manifest, and explicitly marks `exchange_last_trading_date = "unknown"` rather than fabricating exchange trading endpoints from Form 25 filings.
- **Zero-Dependency Read-Only MCP Server**: Built purely on Python stdlib JSON-RPC 2.0 over stdio—plug directly into Claude Code, Codex CLI, or Cursor with zero outbound telemetry.

---

## Quick Start (30 Seconds)

```bash
pip install automorphic-pit
# Optional Parquet support:
pip install "automorphic-pit[parquet]"
```

### 1. Audit a US Equity Price Panel (CLI / CI Gate)

```bash
# Audit bare price panel against bundled clean-room SEC reuse & termination evidence:
automorphic-pit audit-prices path/to/prices.csv

# Audit with an explicit entity validity map (ticker, cik, effective_start, effective_end):
automorphic-pit audit-prices path/to/prices.csv --entity-map path/to/entity_map.csv --format json
```

Exit codes (designed for GitHub Actions / CI pipelines):
- `0` = `PASS` / `WARN`
- `1` = `FAIL` (detected identity clash, survivorship failure, or look-ahead leakage)
- `2` = `ABSTAIN` (missing/ambiguous provenance; fail-closed by default, override with `--allow-abstain`)

### 2. Audit a Bi-Temporal Fundamental / Event Table

```bash
automorphic-pit audit-bitemporal path/to/fundamentals.csv --propagation-lag-minutes 5
```

### 3. Look Up Clean-Room SEC Evidence Cards

```bash
automorphic-pit lookup BBBY
```

### 4. Python CI Gate

```python
from automorphic_pit import assert_pit_integrity, run_price_panel_audit

report = run_price_panel_audit("prices.parquet", entity_map="entity_map.csv")
assert_pit_integrity(report)  # Raises PITIntegrityError on FAIL or ABSTAIN
```

### 5. Connect to AI Agents via Read-Only MCP

Add to your Claude Code / Codex / Cursor MCP configuration:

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

Exposed read-only MCP tools:
- `audit_price_panel`
- `audit_bitemporal_table`
- `lookup_ticker_evidence`
- `list_evidence_cases`

> **Honest Guardrail Boundary**: An MCP data guardrail deterministically blocks data-layer leakage on local files; it cannot prevent look-ahead knowledge originating from an LLM's own pretraining weights.

---

## Clean-Room Reproducibility & Report #001

Rebuild the entire SEC EDGAR evidence dataset live from `data.sec.gov` and verify SHA-256 hashes:

```bash
automorphic-pit build-evidence
automorphic-pit verify-manifest datasets/manifest.json
```

Read and reproduce our inaugural report:
- **[Report #001: US Equity Data Truth](reports/001-us-equity-data-truth/report.md)**
- Run `python reports/001-us-equity-data-truth/reproduce.py`

---

## Disclaimer

This repository provides open-source data verification tooling and public-domain regulatory metadata indices for research and engineering purposes only. It does **not** redistribute proprietary exchange market data, does **not** constitute investment advice, and does **not** certify investment strategy profitability.
