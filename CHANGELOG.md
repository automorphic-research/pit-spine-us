# Changelog

All notable changes to `automorphic-pit` (`pit-spine-us`) will be documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and Semantic Versioning.

## [0.1.1] - 2026-12-10

### Fixed (Fail-Closed Audit Hardening)
- **Identity Clash Auditor (`audit_identity_clash`)**:
  - Single-entity rows in `entity_map` now strictly validate `cik` assignment (`ENTITY_ID_MAP_MISMATCH`) and `[effective_start, effective_end]` bounds (`ENTITY_MAP_DATE_OUT_OF_BOUNDS`) instead of skipping validation.
  - Price panels containing a `cik` column no longer bypass bundled SEC reuse registry verification; unrecognized CIKs (`UNRECOGNIZED_ENTITY_FOR_KNOWN_REUSED_TICKER`), single-CIK spans across reuse boundaries (`SINGLE_ENTITY_SPANS_KNOWN_REUSE_BOUNDARY`), and predecessor/successor era contradictions (`ENTITY_ERA_CONTRADICTION`) now emit `FAIL` (exit code `1`).
- **Survivorship Auditor (`audit_survivorship`)**:
  - Empty or unparseable `reference_universe` tables now return `ABSTAIN` (`EMPTY_REFERENCE_UNIVERSE`) and set `coverage_completeness = "unverified_empty_reference_universe"` instead of falsely claiming verified coverage.
  - Reference universe recall upgraded from ticker `[min, max]` span checks to exact date-level `(as_of_date, ticker)` membership checks (`verified_exact_date_ticker_against_reference_universe`).
- **Bi-Temporal Auditor (`audit_bitemporal`)**:
  - Added explicit check for `signal_time < filing_accepted_at` (`LOOKAHEAD_SIGNAL_BEFORE_FILING_ACCEPTANCE`, `FAIL`) prior to evaluating the post-acceptance policy buffer.
  - Date-only `available_at` / `signal_time` strings (`DATE_ONLY_AVAILABLE_AT`, `DATE_ONLY_SIGNAL_TIME`), null/unparseable `signal_time` (`NULL_OR_INVALID_SIGNAL_TIME`), and missing `entity_col` / `period_end_col` columns now fail closed with `ABSTAIN` (exit code `2`).
  - Redacted `AVAILABLE_BEFORE_PERIOD_END` finding evidence to row indices only (no raw customer payload leakage) and added explicit `checks_executed` / `checks_skipped` metadata.

### Added
- **`automorphic-pit demo` CLI command**: Zero-setup built-in fixture demo illustrating `BBBY` reuse (`FAIL`, exit `1`), legitimate `FB -> META` same-CIK rename (`PASS`, exit `0`), and date-only `available_at` (`ABSTAIN`, exit `2`).
- **Regression suite (`tests/test_codex_audit_regressions.py`)**: Locks down all 6 fail-closed counterexamples surfaced during independent cross-family code review.
- **Documentation & Scope Clarifications**: Separated BBBY's corporate rename date (`2025-08-18`), Item 5.03 8-K filing date (`2025-08-22`), expected ticker switch (`2025-08-29`), and 2026 `NXH` rename filing; clarified policy propagation buffer semantics, MCP data-flow boundaries, and `PASS` scope guarantees.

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
