# Changelog

All notable changes to `automorphic-pit` (`pit-spine-us`) will be documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and Semantic Versioning.

## [0.1.0] - 2026-12-09

### Added
- **Identity Clash Auditor (`audit_identity_clash`)**: Explicit three-layer separation (Legal Entity `CIK` / Security / Ticker); catches bare-ticker cross-entity reuse stitching (`BBBY`, `DELL`, `ARM`), audits explicit entity validity maps, enforces fail-closed `ABSTAIN` on ambiguity, and passes legitimate same-CIK renames (`FB → META`, `GPS → GAP`, `SQ → XYZ`) with zero false positives.
- **Survivorship Bias Auditor (`audit_survivorship`)**: Flags zero-dead-name survivor-only panels, cross-checks 9 SEC Form `25-NSE` major US deregistration sentinels, optionally computes recall gaps against a PIT reference universe, and explicitly sets `coverage_completeness = "unverified_without_reference_universe"` when no reference universe is supplied.
- **Bi-Temporal & EDGAR Lag Auditor (`audit_bitemporal`)**: Catches missing/null/timezone-naive `available_at`, retroactive availability, direct look-ahead leakage, 5-minute EDGAR dissemination lag violations, and unversioned restatement collisions.
- **Clean-Room SEC EDGAR Evidence Builder (`sec_evidence/builder.py`)**: Rebuilds 18 primary-source evidence cards exclusively from official `data.sec.gov` submissions JSON with deterministic LF-normalized SHA-256 manifests (`datasets/manifest.json`) and honest `exchange_last_trading_date = "unknown"` labeling.
- **Zero-Dependency Read-Only MCP Server (`mcp_server/server.py`)**: Pure Python stdlib JSON-RPC 2.0 stdio server exposing `audit_price_panel`, `audit_bitemporal_table`, `lookup_ticker_evidence`, and `list_evidence_cases`.
- **CLI & Python CI Gate (`cli.py`, `ci_gate.py`)**: Deterministic exit codes (`0` PASS/WARN, `1` FAIL, `2` ABSTAIN) and `assert_pit_integrity()`.
- **Inaugural Report #001**: `reports/001-us-equity-data-truth/report.md` and `reproduce.py`.
- **Cross-Platform CI & OIDC Publishing**: GitHub Actions Python 3.10–3.13 verification matrix (`ci.yml`), `.gitattributes` LF enforcement, and PyPI OIDC Trusted Publishing workflow (`publish.yml`).
