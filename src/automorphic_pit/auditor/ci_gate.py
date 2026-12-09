"""Unified audit suite runner and Fail-Closed CI gate."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from automorphic_pit.auditor.bitemporal import audit_bitemporal
from automorphic_pit.auditor.identity_clash import audit_identity_clash
from automorphic_pit.auditor.survivorship import audit_survivorship
from automorphic_pit.schema import (
    AuditReport,
    AuditSeverity,
    load_table,
    sha256_dataframe,
    worst_severity,
)


class PITIntegrityError(RuntimeError):
    """Raised by `assert_pit_integrity` when a fail-closed audit gate fails."""

    def __init__(self, report: AuditReport) -> None:
        self.report = report
        super().__init__(
            f"PIT integrity gate blocked with status={report.overall_status.value} "
            f"(FAIL={report.counts['FAIL']}, ABSTAIN={report.counts['ABSTAIN']})"
        )


def bundled_evidence_path() -> Path:
    return Path(__file__).resolve().parent.parent / "data" / "us_sec_evidence.csv"


def load_bundled_evidence() -> tuple[pd.DataFrame, str]:
    p = bundled_evidence_path()
    if not p.exists():
        return pd.DataFrame(), ""
    return load_table(p)


def run_price_panel_audit(
    prices: pd.DataFrame | str | Path,
    *,
    entity_map: pd.DataFrame | str | Path | None = None,
    evidence: pd.DataFrame | str | Path | None = None,
    use_bundled_evidence: bool = True,
    reference_universe: pd.DataFrame | str | Path | None = None,
    ticker_col: str = "ticker",
    date_col: str = "date",
    entity_col: str = "cik",
    grace_days: int = 30,
) -> AuditReport:
    """Run identity-clash + survivorship audits and return a deterministic AuditReport."""
    fingerprints: dict[str, str] = {}

    if isinstance(prices, (str, Path)):
        prices_df, fp = load_table(prices)
        fingerprints["prices"] = fp
    else:
        prices_df = prices
        fingerprints["prices"] = sha256_dataframe(prices_df)

    entity_map_df: pd.DataFrame | None = None
    if entity_map is not None:
        if isinstance(entity_map, (str, Path)):
            entity_map_df, fp = load_table(entity_map)
            fingerprints["entity_map"] = fp
        else:
            entity_map_df = entity_map
            fingerprints["entity_map"] = sha256_dataframe(entity_map_df)

    evidence_df: pd.DataFrame | None = None
    if evidence is not None:
        if isinstance(evidence, (str, Path)):
            evidence_df, fp = load_table(evidence)
            fingerprints["evidence"] = fp
        else:
            evidence_df = evidence
            fingerprints["evidence"] = sha256_dataframe(evidence_df)
    elif use_bundled_evidence:
        ev_df, ev_fp = load_bundled_evidence()
        if not ev_df.empty:
            evidence_df = ev_df
            fingerprints["bundled_sec_evidence"] = ev_fp

    ref_df: pd.DataFrame | None = None
    if reference_universe is not None:
        if isinstance(reference_universe, (str, Path)):
            ref_df, fp = load_table(reference_universe)
            fingerprints["reference_universe"] = fp
        else:
            ref_df = reference_universe
            fingerprints["reference_universe"] = sha256_dataframe(ref_df)

    id_findings, id_meta = audit_identity_clash(
        prices_df,
        entity_map_df=entity_map_df,
        evidence_df=evidence_df,
        ticker_col=ticker_col,
        date_col=date_col,
        entity_col=entity_col,
    )
    surv_findings, surv_meta = audit_survivorship(
        prices_df,
        evidence_df=evidence_df,
        reference_universe_df=ref_df,
        ticker_col=ticker_col,
        date_col=date_col,
        grace_days=grace_days,
    )

    all_findings = id_findings + surv_findings
    meta: dict[str, Any] = {}
    meta.update(id_meta)
    meta.update(surv_meta)

    return AuditReport(
        audit_type="price_panel",
        overall_status=worst_severity(all_findings),
        findings=all_findings,
        metadata=meta,
        input_fingerprints=fingerprints,
    )


def run_bitemporal_audit(
    table: pd.DataFrame | str | Path,
    *,
    entity_col: str = "cik",
    period_end_col: str = "period_end",
    available_at_col: str = "available_at",
    signal_time_col: str | None = "signal_time",
    filing_accepted_col: str | None = "filing_accepted_at",
    metric_col: str | None = "metric",
    value_col: str | None = "value",
    propagation_lag_minutes: int = 5,
) -> AuditReport:
    """Run bi-temporal causality checks and return a deterministic AuditReport."""
    fingerprints: dict[str, str] = {}
    if isinstance(table, (str, Path)):
        df, fp = load_table(table)
        fingerprints["bitemporal_table"] = fp
    else:
        df = table
        fingerprints["bitemporal_table"] = sha256_dataframe(df)

    findings, meta = audit_bitemporal(
        df,
        entity_col=entity_col,
        period_end_col=period_end_col,
        available_at_col=available_at_col,
        signal_time_col=signal_time_col,
        filing_accepted_col=filing_accepted_col,
        metric_col=metric_col,
        value_col=value_col,
        propagation_lag_minutes=propagation_lag_minutes,
    )
    return AuditReport(
        audit_type="bitemporal",
        overall_status=worst_severity(findings),
        findings=findings,
        metadata=meta,
        input_fingerprints=fingerprints,
    )


def assert_pit_integrity(report: AuditReport, *, fail_on_abstain: bool = True) -> AuditReport:
    """Fail-closed CI gate: raises PITIntegrityError on FAIL (and ABSTAIN by default)."""
    if report.overall_status == AuditSeverity.FAIL:
        raise PITIntegrityError(report)
    if fail_on_abstain and report.overall_status == AuditSeverity.ABSTAIN:
        raise PITIntegrityError(report)
    return report
