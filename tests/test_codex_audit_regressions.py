"""Regression suite locking down all 6 fail-closed counterexamples from Codex audit (2026-12-10)."""

from __future__ import annotations

import pandas as pd

from automorphic_pit import (
    AuditSeverity,
    audit_bitemporal,
    audit_identity_clash,
    audit_survivorship,
    run_price_panel_audit,
)


def test_codex_1_bogus_cik_on_known_reused_bbby_must_fail() -> None:
    """Assigning a bogus non-registry CIK (9999999999) to BBBY across 2021/2025 must FAIL."""
    prices = pd.DataFrame(
        {
            "date": ["2021-01-04", "2025-10-15"],
            "ticker": ["BBBY", "BBBY"],
            "cik": ["9999999999", "9999999999"],
        }
    )
    rep = run_price_panel_audit(prices, use_bundled_evidence=True)
    assert rep.overall_status == AuditSeverity.FAIL
    assert rep.exit_code() == 1
    assert any(f.code == "UNRECOGNIZED_ENTITY_FOR_KNOWN_REUSED_TICKER" for f in rep.findings)


def test_codex_2_single_cik_map_mismatch_and_out_of_bounds_must_fail() -> None:
    """Single-entity map must still fail when price CIK mismatches or date is out of bounds."""
    prices = pd.DataFrame(
        {
            "date": ["2020-01-02"],
            "ticker": ["ZZZ"],
            "cik": ["0000008888"],  # wrong CIK!
        }
    )
    entity_map = pd.DataFrame(
        {
            "ticker": ["ZZZ"],
            "cik": ["0000001111"],
            "effective_start": ["2022-01-01"],
            "effective_end": ["2025-12-31"],
        }
    )
    findings, _ = audit_identity_clash(prices, entity_map_df=entity_map)
    codes = {f.code for f in findings}
    assert "ENTITY_ID_MAP_MISMATCH" in codes
    assert "ENTITY_MAP_DATE_OUT_OF_BOUNDS" in codes


def test_codex_3_exact_date_gap_in_reference_universe_must_fail() -> None:
    """Prices on 01-02 and 01-04 missing required 01-03 reference date must FAIL."""
    prices = pd.DataFrame(
        {
            "date": ["2024-01-02", "2024-01-04"],
            "ticker": ["AAPL", "AAPL"],
        }
    )
    ref = pd.DataFrame({"as_of_date": ["2024-01-03"], "ticker": ["AAPL"]})
    findings, meta = audit_survivorship(prices, reference_universe_df=ref)
    assert any(f.code == "REFERENCE_UNIVERSE_COVERAGE_GAP" and f.severity == AuditSeverity.FAIL for f in findings)
    assert meta["reference_universe_worst_missing_pct"] == 1.0


def test_codex_4_empty_reference_universe_must_abstain_never_verified() -> None:
    """Passing an empty reference universe must ABSTAIN and NEVER claim verified completeness."""
    prices = pd.DataFrame({"date": ["2024-01-02"], "ticker": ["AAPL"]})
    empty_ref = pd.DataFrame(columns=["as_of_date", "ticker"])
    findings, meta = audit_survivorship(prices, reference_universe_df=empty_ref)
    assert any(f.code == "EMPTY_REFERENCE_UNIVERSE" and f.severity == AuditSeverity.ABSTAIN for f in findings)
    assert "unverified" in meta["coverage_completeness"]


def test_codex_5_signal_before_filing_acceptance_must_fail() -> None:
    """signal_time=12:01Z before filing_accepted_at=12:10Z must FAIL (direct look-ahead)."""
    df = pd.DataFrame(
        {
            "cik": ["0000320193"],
            "period_end": ["2024-09-28"],
            "available_at": ["2024-11-01T12:00:00Z"],
            "signal_time": ["2024-11-01T12:01:00Z"],
            "filing_accepted_at": ["2024-11-01T12:10:00Z"],
        }
    )
    findings, _ = audit_bitemporal(df, propagation_lag_minutes=5)
    assert any(
        f.code == "LOOKAHEAD_SIGNAL_BEFORE_FILING_ACCEPTANCE" and f.severity == AuditSeverity.FAIL
        for f in findings
    )


def test_codex_6_date_only_empty_signal_and_missing_entity_must_abstain() -> None:
    """Date-only available_at, null signal_time, and missing entity key must ABSTAIN (exit 2)."""
    df = pd.DataFrame(
        {
            "period_end": ["2024-09-28"],
            "available_at": ["2024-11-01"],
            "signal_time": [None],
        }
    )
    findings, _ = audit_bitemporal(df)
    codes = {f.code for f in findings}
    assert "DATE_ONLY_AVAILABLE_AT" in codes
    assert "NULL_OR_INVALID_SIGNAL_TIME" in codes
    assert "MISSING_ENTITY_KEY_FOR_RESTATEMENT_CHECK" in codes
    assert all(f.severity == AuditSeverity.ABSTAIN for f in findings)
