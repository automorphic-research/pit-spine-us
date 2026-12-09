"""Regression tests for ticker reuse vs. legitimate corporate rename auditing."""

from __future__ import annotations

import pandas as pd

from automorphic_pit import AuditSeverity, audit_identity_clash, run_price_panel_audit


def test_bare_ticker_cross_entity_stitch_fails() -> None:
    """Synthetic bare-ticker join stitching two distinct entities must FAIL."""
    prices = pd.DataFrame(
        {
            "date": ["2020-01-02", "2021-06-01", "2024-02-01", "2025-03-01"],
            "ticker": ["ZETA", "ZETA", "ZETA", "ZETA"],
            "close": [15.0, 2.0, 40.0, 48.0],
        }
    )
    entity_map = pd.DataFrame(
        {
            "ticker": ["ZETA", "ZETA"],
            "cik": ["0000001001", "0000002002"],
            "effective_start": ["2015-01-01", "2024-01-01"],
            "effective_end": ["2022-06-30", "2026-12-31"],
        }
    )
    findings, _ = audit_identity_clash(prices, entity_map_df=entity_map)
    codes = {f.code for f in findings}
    assert "BARE_TICKER_CROSS_ENTITY_STITCH" in codes
    assert any(f.severity == AuditSeverity.FAIL for f in findings)
    stitch = next(f for f in findings if f.code == "BARE_TICKER_CROSS_ENTITY_STITCH")
    assert set(stitch.entity_ids) == {"0000001001", "0000002002"}


def test_legitimate_corporate_rename_does_not_false_positive() -> None:
    """Same legal entity (CIK) renaming ticker OLDX -> NEWX must PASS."""
    prices = pd.DataFrame(
        {
            "date": ["2021-01-04", "2022-05-02", "2022-07-01", "2024-01-02"],
            "ticker": ["OLDX", "OLDX", "NEWX", "NEWX"],
            "close": [100.0, 110.0, 112.0, 150.0],
        }
    )
    entity_map = pd.DataFrame(
        {
            "ticker": ["OLDX", "NEWX"],
            "cik": ["0000009999", "0000009999"],
            "effective_start": ["2018-01-01", "2022-06-01"],
            "effective_end": ["2022-05-31", "2026-12-31"],
        }
    )
    findings, meta = audit_identity_clash(prices, entity_map_df=entity_map)
    assert all(f.severity == AuditSeverity.PASS for f in findings)
    assert len(meta["legitimate_renames_observed"]) == 1


def test_ambiguous_boundary_gap_abstains_fail_closed() -> None:
    """Reused ticker with observations in unmapped gap between two entities must ABSTAIN."""
    prices = pd.DataFrame(
        {
            "date": ["2023-03-01", "2023-09-01"],
            "ticker": ["ZETA", "ZETA"],
            "close": [1.0, 12.0],
        }
    )
    entity_map = pd.DataFrame(
        {
            "ticker": ["ZETA", "ZETA"],
            "cik": ["0000001001", "0000002002"],
            "effective_start": ["2015-01-01", "2024-01-01"],
            "effective_end": ["2022-06-30", "2026-12-31"],
        }
    )
    findings, _ = audit_identity_clash(prices, entity_map_df=entity_map)
    assert any(f.severity == AuditSeverity.ABSTAIN for f in findings)


def test_disambiguated_cik_column_passes() -> None:
    """Panel with valid entity `cik` column disambiguating reused ticker must PASS."""
    prices = pd.DataFrame(
        {
            "date": ["2020-01-02", "2021-06-01", "2024-02-01", "2025-03-01"],
            "ticker": ["ZETA", "ZETA", "ZETA", "ZETA"],
            "cik": ["0000001001", "0000001001", "0000002002", "0000002002"],
            "close": [15.0, 2.0, 40.0, 48.0],
        }
    )
    entity_map = pd.DataFrame(
        {
            "ticker": ["ZETA", "ZETA"],
            "cik": ["0000001001", "0000002002"],
            "effective_start": ["2015-01-01", "2024-01-01"],
            "effective_end": ["2022-06-30", "2026-12-31"],
        }
    )
    findings, _ = audit_identity_clash(prices, entity_map_df=entity_map)
    assert all(f.severity == AuditSeverity.PASS for f in findings)


def test_bundled_sec_evidence_catches_bbby_and_dell_reuse_and_passes_meta() -> None:
    """Bundled clean-room SEC registry must catch bare BBBY/DELL stitch and pass META."""
    prices = pd.DataFrame(
        {
            "date": [
                "2021-01-04",
                "2025-10-15",
                "2012-01-03",
                "2020-06-01",
                "2022-01-03",
                "2025-01-02",
            ],
            "ticker": ["BBBY", "BBBY", "DELL", "DELL", "META", "META"],
            "close": [20.0, 9.0, 14.0, 50.0, 330.0, 600.0],
        }
    )
    report = run_price_panel_audit(prices, use_bundled_evidence=True)
    assert report.overall_status == AuditSeverity.FAIL
    flagged = {f.ticker for f in report.findings if f.code == "KNOWN_US_TICKER_REUSE_CLASH"}
    assert "BBBY" in flagged
    assert "DELL" in flagged
    assert "META" not in flagged
