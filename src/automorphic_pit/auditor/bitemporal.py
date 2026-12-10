"""Bi-temporal causality and SEC EDGAR dissemination-lag auditor.

Checks fundamental or event tables fail-closed for:
  1. Missing, null, date-only, or timezone-naive `available_at` provenance (ABSTAIN / FAIL).
  2. Impossible retroactive availability (`available_at < period_end`).
  3. Direct look-ahead leakage (`signal_time < available_at` and `signal_time < filing_accepted_at`).
  4. Configurable policy EDGAR propagation buffer violations (defaults to 5 minutes;
     policy heuristic motivated by SEC Webmaster FAQ 1-3+ min web dissemination lag).
  5. Unversioned restatement collisions (multiple conflicting values for the same
     `(entity, period_end, metric)` at identical `available_at`).
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from automorphic_pit.schema import AuditSeverity, Finding


def _inspect_timestamp_hygiene(raw_series: pd.Series) -> tuple[bool, bool]:
    """Return (has_naive_intraday, has_date_only) on non-null timestamp strings."""
    non_null = raw_series.dropna().astype(str).str.strip()
    non_null = non_null[non_null != ""]
    if non_null.empty:
        return False, False
    intraday = non_null[non_null.str.contains(":", regex=False)]
    date_only = non_null[~non_null.str.contains(":", regex=False)]
    has_naive_intraday = False
    if not intraday.empty:
        has_tz = intraday.str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$", regex=True)
        has_naive_intraday = not bool(has_tz.all())
    has_date_only = not date_only.empty
    return has_naive_intraday, has_date_only


def audit_bitemporal(
    df: pd.DataFrame,
    *,
    entity_col: str = "cik",
    period_end_col: str = "period_end",
    available_at_col: str = "available_at",
    signal_time_col: str | None = "signal_time",
    filing_accepted_col: str | None = "filing_accepted_at",
    metric_col: str | None = "metric",
    value_col: str | None = "value",
    propagation_lag_minutes: int = 5,
    allow_date_only_available_at: bool = False,
) -> tuple[list[Finding], dict[str, Any]]:
    """Audit a bi-temporal fundamental or event table for look-ahead bias (fail-closed)."""
    findings: list[Finding] = []
    checks_executed: list[str] = []
    checks_skipped: list[str] = []
    meta: dict[str, Any] = {
        "row_count": len(df),
        "propagation_lag_minutes": propagation_lag_minutes,
        "checks_executed": checks_executed,
        "checks_skipped": checks_skipped,
    }

    if df.empty:
        findings.append(
            Finding(
                check="bitemporal",
                severity=AuditSeverity.ABSTAIN,
                code="EMPTY_BITEMPORAL_TABLE",
                message="Bi-temporal input table is empty.",
            )
        )
        return findings, meta

    if available_at_col not in df.columns:
        findings.append(
            Finding(
                check="bitemporal",
                severity=AuditSeverity.ABSTAIN,
                code="MISSING_AVAILABLE_AT_COLUMN",
                message=(
                    f"Required availability timestamp column `{available_at_col}` is missing; "
                    "cannot certify point-in-time causality (fail-closed abstention)."
                ),
            )
        )
        return findings, meta

    # Timestamp hygiene check before UTC normalization
    naive_avail, date_only_avail = _inspect_timestamp_hygiene(df[available_at_col])
    checks_executed.append("available_at_timestamp_hygiene")
    if naive_avail:
        findings.append(
            Finding(
                check="bitemporal",
                severity=AuditSeverity.ABSTAIN,
                code="NAIVE_INTRADAY_TIMESTAMP",
                message=(
                    f"Column `{available_at_col}` contains timezone-naive intraday timestamps; "
                    "explicit UTC/offset timezone is required to prevent ET/UTC alignment leaks."
                ),
            )
        )
    if date_only_avail and not allow_date_only_available_at:
        findings.append(
            Finding(
                check="bitemporal",
                severity=AuditSeverity.ABSTAIN,
                code="DATE_ONLY_AVAILABLE_AT",
                message=(
                    f"Column `{available_at_col}` contains date-only values (YYYY-MM-DD) without "
                    "intraday time or timezone; parsing date-only values as 00:00:00Z risks "
                    "same-day look-ahead leakage (fail-closed abstention)."
                ),
            )
        )

    avail = pd.to_datetime(df[available_at_col], errors="coerce", utc=True)
    null_avail = int(avail.isna().sum())
    if null_avail > 0:
        findings.append(
            Finding(
                check="bitemporal",
                severity=AuditSeverity.FAIL,
                code="NULL_OR_INVALID_AVAILABLE_AT",
                message=f"Found {null_avail} row(s) with null or unparseable `{available_at_col}`.",
                evidence={"null_rows": null_avail},
            )
        )

    # 1. available_at < period_end check
    if period_end_col in df.columns:
        checks_executed.append("period_end_monotonicity")
        pend = pd.to_datetime(df[period_end_col], errors="coerce", utc=True)
        valid_pair = avail.notna() & pend.notna()
        retro = valid_pair & (avail < pend)
        n_retro = int(retro.sum())
        if n_retro > 0:
            # Redacted evidence: row indices only (no raw proprietary payload values)
            bad_indices = [str(i) for i in df.index[retro][:5]]
            findings.append(
                Finding(
                    check="bitemporal",
                    severity=AuditSeverity.FAIL,
                    code="AVAILABLE_BEFORE_PERIOD_END",
                    message=(
                        f"Found {n_retro} row(s) where `{available_at_col}` precedes "
                        f"`{period_end_col}` (impossible retroactive availability)."
                    ),
                    evidence={"violation_rows": n_retro, "sample_row_indices": bad_indices},
                )
            )
    else:
        checks_skipped.append("period_end_monotonicity")
        findings.append(
            Finding(
                check="bitemporal",
                severity=AuditSeverity.ABSTAIN,
                code="MISSING_PERIOD_END_COLUMN",
                message=(
                    f"Column `{period_end_col}` not present; skipped period-end monotonicity check "
                    "(fail-closed abstention)."
                ),
            )
        )

    # 2. signal_time causality & EDGAR acceptance checks
    if signal_time_col and signal_time_col in df.columns:
        checks_executed.append("signal_vs_available_causality")
        naive_sig, date_only_sig = _inspect_timestamp_hygiene(df[signal_time_col])
        if naive_sig:
            findings.append(
                Finding(
                    check="bitemporal",
                    severity=AuditSeverity.ABSTAIN,
                    code="NAIVE_SIGNAL_TIMESTAMP",
                    message=(
                        f"Column `{signal_time_col}` contains timezone-naive intraday timestamps; "
                        "cannot safely compare against UTC availability timestamps."
                    ),
                )
            )
        if date_only_sig and not allow_date_only_available_at:
            findings.append(
                Finding(
                    check="bitemporal",
                    severity=AuditSeverity.ABSTAIN,
                    code="DATE_ONLY_SIGNAL_TIME",
                    message=(
                        f"Column `{signal_time_col}` contains date-only values without timezone; "
                        "cannot certify intraday ordering against availability."
                    ),
                )
            )
        sig = pd.to_datetime(df[signal_time_col], errors="coerce", utc=True)
        null_sig = int(sig.isna().sum())
        if null_sig > 0:
            findings.append(
                Finding(
                    check="bitemporal",
                    severity=AuditSeverity.ABSTAIN,
                    code="NULL_OR_INVALID_SIGNAL_TIME",
                    message=(
                        f"Found {null_sig} row(s) with null or unparseable `{signal_time_col}`; "
                        "cannot certify causality on unchecked rows (fail-closed abstention)."
                    ),
                    evidence={"null_signal_rows": null_sig},
                )
            )
        valid_sig = sig.notna() & avail.notna()
        leaks = valid_sig & (sig < avail)
        n_leaks = int(leaks.sum())
        if n_leaks > 0:
            worst_delta = (avail[leaks] - sig[leaks]).max()
            findings.append(
                Finding(
                    check="bitemporal",
                    severity=AuditSeverity.FAIL,
                    code="LOOKAHEAD_SIGNAL_BEFORE_AVAILABLE",
                    message=(
                        f"Found {n_leaks} row(s) where `{signal_time_col}` precedes "
                        f"`{available_at_col}` (max look-ahead: {worst_delta})."
                    ),
                    evidence={"leak_rows": n_leaks, "max_lookahead": str(worst_delta)},
                )
            )

        # 3. Direct acceptance causality & policy EDGAR propagation buffer check
        if filing_accepted_col and filing_accepted_col in df.columns:
            checks_executed.append("filing_acceptance_and_propagation_buffer")
            acc = pd.to_datetime(df[filing_accepted_col], errors="coerce", utc=True)
            valid_acc = sig.notna() & acc.notna()

            # 3a. Direct look-ahead BEFORE SEC even accepted the filing!
            before_acc = valid_acc & (sig < acc)
            n_before_acc = int(before_acc.sum())
            if n_before_acc > 0:
                worst_acc_leak = (acc[before_acc] - sig[before_acc]).max()
                findings.append(
                    Finding(
                        check="bitemporal",
                        severity=AuditSeverity.FAIL,
                        code="LOOKAHEAD_SIGNAL_BEFORE_FILING_ACCEPTANCE",
                        message=(
                            f"Found {n_before_acc} row(s) where `{signal_time_col}` precedes "
                            f"`{filing_accepted_col}` (max look-ahead: {worst_acc_leak})."
                        ),
                        evidence={
                            "violation_rows": n_before_acc,
                            "max_lookahead": str(worst_acc_leak),
                        },
                    )
                )

            # 3b. Policy propagation buffer after acceptance (e.g., 5 minutes)
            if propagation_lag_minutes > 0:
                lag_td = pd.Timedelta(minutes=propagation_lag_minutes)
                too_fast = valid_acc & (sig >= acc) & ((sig - acc) < lag_td)
                n_fast = int(too_fast.sum())
                if n_fast > 0:
                    findings.append(
                        Finding(
                            check="bitemporal",
                            severity=AuditSeverity.FAIL,
                            code="INSUFFICIENT_EDGAR_PROPAGATION_BUFFER",
                            message=(
                                f"Found {n_fast} intraday row(s) consuming `{filing_accepted_col}` "
                                f"within the {propagation_lag_minutes}-minute policy buffer after SEC "
                                "acceptance (SEC FAQ notes 1-3+ min web dissemination lag)."
                            ),
                            evidence={
                                "violation_rows": n_fast,
                                "required_lag_minutes": propagation_lag_minutes,
                            },
                        )
                    )
        else:
            checks_skipped.append("filing_acceptance_and_propagation_buffer")
    else:
        checks_skipped.append("signal_vs_available_causality")

    # 4. Unversioned restatement collision check (fail-closed if entity key missing!)
    if entity_col not in df.columns:
        checks_skipped.append("unversioned_restatement_collision")
        findings.append(
            Finding(
                check="bitemporal",
                severity=AuditSeverity.ABSTAIN,
                code="MISSING_ENTITY_KEY_FOR_RESTATEMENT_CHECK",
                message=(
                    f"Required entity key column `{entity_col}` is missing; cannot run "
                    "unversioned restatement collision check (fail-closed abstention)."
                ),
            )
        )
    elif (
        period_end_col in df.columns
        and metric_col
        and metric_col in df.columns
        and value_col
        and value_col in df.columns
    ):
        checks_executed.append("unversioned_restatement_collision")
        tmp = df[[entity_col, period_end_col, metric_col, value_col]].copy()
        tmp["_avail"] = avail
        grp = tmp.groupby([entity_col, period_end_col, metric_col, "_avail"], dropna=False)[
            value_col
        ].nunique(dropna=False)
        collisions = grp[grp > 1]
        if not collisions.empty:
            findings.append(
                Finding(
                    check="bitemporal",
                    severity=AuditSeverity.FAIL,
                    code="UNVERSIONED_RESTATEMENT_COLLISION",
                    message=(
                        f"Found {len(collisions)} `(entity, period_end, metric, available_at)` "
                        "key(s) with multiple conflicting values at the exact same availability "
                        "timestamp (likely unversioned restatement overwrite)."
                    ),
                    evidence={"collision_keys": len(collisions)},
                )
            )
    else:
        checks_skipped.append("unversioned_restatement_collision")

    if not findings:
        findings.append(
            Finding(
                check="bitemporal",
                severity=AuditSeverity.PASS,
                code="BITEMPORAL_CHECK_PASSED",
                message=(
                    f"Executed bi-temporal checks passed ({', '.join(checks_executed)})."
                    + (f" Skipped optional checks: {', '.join(checks_skipped)}." if checks_skipped else "")
                ),
            )
        )

    return findings, meta
