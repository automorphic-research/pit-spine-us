"""Bi-temporal causality and SEC EDGAR dissemination-lag auditor.

Checks fundamental or event tables for:
  1. Missing or null `available_at` provenance (fail-closed ABSTAIN / FAIL).
  2. Impossible retroactive availability (`available_at < period_end`).
  3. Direct look-ahead leakage (`signal_time < available_at`).
  4. Intraday EDGAR propagation buffer violations (SEC web availability typically lags
     filing acceptance by 1–3+ minutes; configurable buffer defaults to 5 minutes).
  5. Unversioned restatement collisions (multiple conflicting values for the same
     `(entity, period_end, metric)` at identical `available_at`).
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from automorphic_pit.schema import AuditSeverity, Finding


def _has_timezone_info(raw_series: pd.Series) -> bool:
    non_null = raw_series.dropna().astype(str).str.strip()
    if non_null.empty:
        return True
    # Date-only strings (YYYY-MM-DD) are checked separately; intraday strings should carry Z or +/-HH:MM
    intraday = non_null[non_null.str.contains(":", regex=False)]
    if intraday.empty:
        return True
    has_tz = intraday.str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$", regex=True)
    return bool(has_tz.all())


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
) -> tuple[list[Finding], dict[str, Any]]:
    """Audit a bi-temporal fundamental or event table for look-ahead bias."""
    findings: list[Finding] = []
    meta: dict[str, Any] = {
        "row_count": len(df),
        "propagation_lag_minutes": propagation_lag_minutes,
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

    # Timezone hygiene check on intraday strings before UTC normalization
    if not _has_timezone_info(df[available_at_col]):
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
        pend = pd.to_datetime(df[period_end_col], errors="coerce", utc=True)
        valid_pair = avail.notna() & pend.notna()
        retro = valid_pair & (avail < pend)
        n_retro = int(retro.sum())
        if n_retro > 0:
            sample = df.loc[retro].head(5).to_dict(orient="records")
            findings.append(
                Finding(
                    check="bitemporal",
                    severity=AuditSeverity.FAIL,
                    code="AVAILABLE_BEFORE_PERIOD_END",
                    message=(
                        f"Found {n_retro} row(s) where `{available_at_col}` precedes "
                        f"`{period_end_col}` (impossible retroactive availability)."
                    ),
                    evidence={"violation_rows": n_retro, "sample": sample},
                )
            )
    else:
        findings.append(
            Finding(
                check="bitemporal",
                severity=AuditSeverity.WARN,
                code="MISSING_PERIOD_END_COLUMN",
                message=f"Column `{period_end_col}` not present; skipped period-end monotonicity check.",
            )
        )

    # 2. signal_time < available_at look-ahead check
    if signal_time_col and signal_time_col in df.columns:
        if not _has_timezone_info(df[signal_time_col]):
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
        sig = pd.to_datetime(df[signal_time_col], errors="coerce", utc=True)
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

        # 3. EDGAR web propagation lag buffer check (acceptance != instant public web availability)
        if filing_accepted_col and filing_accepted_col in df.columns and propagation_lag_minutes > 0:
            acc = pd.to_datetime(df[filing_accepted_col], errors="coerce", utc=True)
            valid_acc = sig.notna() & acc.notna()
            lag_td = pd.Timedelta(minutes=propagation_lag_minutes)
            # Violation if signal uses filing within [0, propagation_lag_minutes) after acceptance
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
                            f"within {propagation_lag_minutes} minutes of SEC acceptance. "
                            "Per SEC EDGAR FAQ, public web availability lags acceptance by 1–3+ min."
                        ),
                        evidence={
                            "violation_rows": n_fast,
                            "required_lag_minutes": propagation_lag_minutes,
                        },
                    )
                )

    # 4. Unversioned restatement collision check
    if (
        entity_col in df.columns
        and period_end_col in df.columns
        and metric_col
        and metric_col in df.columns
        and value_col
        and value_col in df.columns
    ):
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

    if not findings:
        findings.append(
            Finding(
                check="bitemporal",
                severity=AuditSeverity.PASS,
                code="BITEMPORAL_CHECK_PASSED",
                message="All bi-temporal availability, causality, and propagation-buffer checks passed.",
            )
        )

    return findings, meta
