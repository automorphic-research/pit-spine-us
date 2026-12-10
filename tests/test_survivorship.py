"""Regression tests for survivorship bias and reference universe coverage auditing."""

from __future__ import annotations

import pandas as pd

from automorphic_pit import AuditSeverity, audit_survivorship


def test_zero_dead_names_multiyear_panel_fails() -> None:
    """Multi-year 12-ticker panel where every stock survives to end date must FAIL."""
    rows = []
    for i in range(12):
        tkr = f"ALIVE{i:02d}"
        for dt in ["2019-01-02", "2021-01-04", "2023-01-03", "2025-12-31"]:
            rows.append({"date": dt, "ticker": tkr, "close": 100.0 + i})
    df = pd.DataFrame(rows)
    findings, meta = audit_survivorship(df)
    assert meta["dead_name_ratio"] == 0.0
    assert meta["coverage_completeness"] == "unverified_without_reference_universe"
    assert any(f.code == "ZERO_DEAD_NAMES_SURVIVOR_PANEL" and f.severity == AuditSeverity.FAIL for f in findings)


def test_reference_universe_gap_fails_with_exact_date() -> None:
    """Missing a constituent on an as_of reference universe date must FAIL."""
    prices = pd.DataFrame(
        {
            "date": ["2020-01-02", "2025-12-31", "2020-01-02", "2022-05-01"],
            "ticker": ["AAPL", "AAPL", "DEAD1", "DEAD1"],
        }
    )
    ref_universe = pd.DataFrame(
        {
            "as_of_date": ["2021-06-30", "2021-06-30", "2021-06-30"],
            "ticker": ["AAPL", "DEAD1", "MISSING_DELISTED"],
        }
    )
    findings, meta = audit_survivorship(prices, reference_universe_df=ref_universe)
    assert meta["coverage_completeness"] == "verified_exact_date_ticker_against_reference_universe"
    assert any(f.code == "REFERENCE_UNIVERSE_COVERAGE_GAP" and f.severity == AuditSeverity.FAIL for f in findings)


def test_complete_panel_with_terminated_names_passes() -> None:
    prices = pd.DataFrame(
        {
            "date": ["2020-01-02", "2021-06-30", "2025-12-31", "2020-01-02", "2021-06-30", "2022-05-01"],
            "ticker": ["AAPL", "AAPL", "AAPL", "DEAD1", "DEAD1", "DEAD1"],
        }
    )
    ref_universe = pd.DataFrame(
        {
            "as_of_date": ["2021-06-30", "2021-06-30"],
            "ticker": ["AAPL", "DEAD1"],
        }
    )
    findings, _ = audit_survivorship(prices, reference_universe_df=ref_universe)
    assert all(f.severity == AuditSeverity.PASS for f in findings)
