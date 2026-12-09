"""Regression tests for bi-temporal causality and EDGAR propagation-lag checks."""

from __future__ import annotations

import pandas as pd

from automorphic_pit import AuditSeverity, audit_bitemporal


def test_missing_available_at_abstains_fail_closed() -> None:
    df = pd.DataFrame(
        {
            "cik": ["0000320193"],
            "period_end": ["2024-09-28"],
            "metric": ["revenue"],
            "value": [100.0],
        }
    )
    findings, _ = audit_bitemporal(df)
    assert any(f.code == "MISSING_AVAILABLE_AT_COLUMN" and f.severity == AuditSeverity.ABSTAIN for f in findings)


def test_naive_intraday_timestamp_abstains() -> None:
    df = pd.DataFrame(
        {
            "cik": ["0000320193"],
            "period_end": ["2024-09-28"],
            "available_at": ["2024-11-01T21:05:00"],  # missing timezone!
            "signal_time": ["2024-11-01T21:15:00Z"],
        }
    )
    findings, _ = audit_bitemporal(df)
    assert any(f.code == "NAIVE_INTRADAY_TIMESTAMP" and f.severity == AuditSeverity.ABSTAIN for f in findings)


def test_lookahead_and_propagation_lag_and_restatement_collision_fail() -> None:
    df = pd.DataFrame(
        {
            "cik": ["0000320193", "0000320193", "0000320193", "0000320193"],
            "period_end": ["2024-09-28", "2024-09-28", "2024-06-29", "2024-06-29"],
            "filing_accepted_at": [
                "2024-11-01T20:01:00Z",
                "2024-11-01T20:01:00Z",
                "2024-08-02T20:00:00Z",
                "2024-08-02T20:00:00Z",
            ],
            "available_at": [
                "2024-11-01T20:06:00Z",
                "2024-11-01T20:01:30Z",
                "2024-08-02T20:06:00Z",
                "2024-08-02T20:06:00Z",
            ],
            "signal_time": [
                "2024-11-01T20:00:00Z",  # direct look-ahead!
                "2024-11-01T20:02:00Z",  # within 5-min EDGAR propagation lag!
                "2024-08-05T13:30:00Z",
                "2024-08-05T13:30:00Z",
            ],
            "metric": ["rev", "eps", "rev", "rev"],
            "value": [100.0, 1.5, 85.0, 86.2],  # conflicting restatement at same available_at!
        }
    )
    findings, _ = audit_bitemporal(df, propagation_lag_minutes=5)
    codes = {f.code for f in findings}
    assert "LOOKAHEAD_SIGNAL_BEFORE_AVAILABLE" in codes
    assert "INSUFFICIENT_EDGAR_PROPAGATION_BUFFER" in codes
    assert "UNVERSIONED_RESTATEMENT_COLLISION" in codes


def test_clean_bitemporal_table_passes() -> None:
    df = pd.DataFrame(
        {
            "cik": ["0000320193", "0000320193"],
            "period_end": ["2024-06-29", "2024-06-29"],
            "filing_accepted_at": ["2024-08-02T20:00:00Z", "2024-11-01T20:00:00Z"],
            "available_at": ["2024-08-02T20:05:00Z", "2024-11-01T20:05:00Z"],
            "signal_time": ["2024-08-05T13:30:00Z", "2024-11-04T14:30:00Z"],
            "metric": ["rev", "rev"],
            "value": [85.0, 85.2],  # properly versioned at distinct available_at timestamps!
        }
    )
    findings, _ = audit_bitemporal(df, propagation_lag_minutes=5)
    assert all(f.severity == AuditSeverity.PASS for f in findings)
