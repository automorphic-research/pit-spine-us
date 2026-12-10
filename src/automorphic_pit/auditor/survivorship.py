"""Survivorship bias and terminated-issuer visibility auditor.

Honest scope boundary:
  - A panel-only check can prove the *absence* of dead names (dead_name_ratio == 0) and flag
    missing SEC-verified terminated benchmark issuers inside the panel's date range.
  - Without an external point-in-time reference universe, a panel-only check CANNOT enumerate
    every missing delisted US security; this boundary is reported explicitly in metadata.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from automorphic_pit.schema import AuditSeverity, Finding, normalize_ticker


def audit_survivorship(
    prices_df: pd.DataFrame,
    *,
    evidence_df: pd.DataFrame | None = None,
    reference_universe_df: pd.DataFrame | None = None,
    ticker_col: str = "ticker",
    date_col: str = "date",
    grace_days: int = 30,
    min_span_years: float = 3.0,
    min_expected_dead_ratio: float = 0.01,
    min_tickers_for_ratio_fail: int = 10,
) -> tuple[list[Finding], dict[str, Any]]:
    """Audit a US equity price panel for survivorship bias signals."""
    findings: list[Finding] = []
    meta: dict[str, Any] = {}

    missing = {ticker_col, date_col} - set(prices_df.columns)
    if missing:
        findings.append(
            Finding(
                check="survivorship",
                severity=AuditSeverity.ABSTAIN,
                code="PRICES_MISSING_COLUMNS",
                message=f"Price panel missing required columns: {sorted(missing)}",
            )
        )
        return findings, meta

    df = prices_df[[ticker_col, date_col]].copy()
    df["_ticker"] = df[ticker_col].map(normalize_ticker)
    df["_date"] = pd.to_datetime(df[date_col], errors="coerce", utc=False)
    df = df[(df["_ticker"] != "") & df["_date"].notna()]

    if df.empty:
        findings.append(
            Finding(
                check="survivorship",
                severity=AuditSeverity.ABSTAIN,
                code="EMPTY_PRICE_PANEL",
                message="Price panel contains zero valid (ticker, date) rows.",
            )
        )
        return findings, meta

    panel_start = df["_date"].min()
    panel_end = df["_date"].max()
    span_years = (panel_end - panel_start).days / 365.25

    last_dates = df.groupby("_ticker")["_date"].max()
    cutoff = panel_end - pd.Timedelta(days=grace_days)
    terminated_tickers = sorted(last_dates[last_dates < cutoff].index.tolist())
    n_tickers = len(last_dates)
    n_terminated = len(terminated_tickers)
    dead_ratio = n_terminated / n_tickers if n_tickers > 0 else 0.0

    meta.update(
        {
            "panel_start": panel_start.strftime("%Y-%m-%d"),
            "panel_end": panel_end.strftime("%Y-%m-%d"),
            "panel_span_years": round(span_years, 2),
            "n_tickers": n_tickers,
            "n_terminated": n_terminated,
            "dead_name_ratio": round(dead_ratio, 6),
            "coverage_completeness": "unverified_without_reference_universe",
        }
    )

    # 1. Dead-name ratio test on multi-year multi-ticker panels
    if span_years >= min_span_years and n_tickers >= min_tickers_for_ratio_fail:
        if n_terminated == 0:
            findings.append(
                Finding(
                    check="survivorship",
                    severity=AuditSeverity.FAIL,
                    code="ZERO_DEAD_NAMES_SURVIVOR_PANEL",
                    conflict_start=panel_start.strftime("%Y-%m-%d"),
                    conflict_end=panel_end.strftime("%Y-%m-%d"),
                    message=(
                        f"All {n_tickers} tickers survive to within {grace_days}d of panel end "
                        f"({panel_end.strftime('%Y-%m-%d')}) across a {span_years:.1f}-year span "
                        "(dead_name_ratio=0.0). Strong survivorship bias indicator."
                    ),
                    evidence={"n_tickers": n_tickers, "dead_name_ratio": 0.0},
                )
            )
        elif dead_ratio < min_expected_dead_ratio:
            findings.append(
                Finding(
                    check="survivorship",
                    severity=AuditSeverity.WARN,
                    code="LOW_DEAD_NAME_RATIO",
                    conflict_start=panel_start.strftime("%Y-%m-%d"),
                    conflict_end=panel_end.strftime("%Y-%m-%d"),
                    message=(
                        f"Only {n_terminated}/{n_tickers} tickers ({dead_ratio:.2%}) terminate "
                        f"before panel end across {span_years:.1f} years "
                        f"(threshold {min_expected_dead_ratio:.2%}). Verify delisted coverage."
                    ),
                    evidence={"n_terminated": n_terminated, "dead_name_ratio": round(dead_ratio, 6)},
                )
            )

    # 2. Check against SEC-verified terminated sentinel issuers when panel is broad enough
    if evidence_df is not None and not evidence_df.empty and n_tickers >= min_tickers_for_ratio_fail:
        ev = evidence_df.copy()
        term_ev = ev[ev["case_type"] == "deregistration_termination"].copy()
        if not term_ev.empty:
            term_ev["_ticker"] = term_ev["ticker"].map(normalize_ticker)
            term_ev["_fdate"] = pd.to_datetime(term_ev["filing_date"], errors="coerce", utc=False)
            # Sentinels whose termination filing occurred well inside the panel window
            in_window = term_ev[
                (term_ev["_fdate"] > panel_start + pd.Timedelta(days=90))
                & (term_ev["_fdate"] < panel_end - pd.Timedelta(days=grace_days))
            ]
            if not in_window.empty:
                panel_set = set(last_dates.index)
                sentinel_tickers = sorted(set(in_window["_ticker"]))
                missing_sentinels = [t for t in sentinel_tickers if t not in panel_set]
                meta["terminated_sentinels_in_window"] = sentinel_tickers
                meta["missing_terminated_sentinels"] = missing_sentinels
                if len(missing_sentinels) == len(sentinel_tickers) and len(sentinel_tickers) >= 3:
                    findings.append(
                        Finding(
                            check="survivorship",
                            severity=AuditSeverity.WARN,
                            code="ALL_TERMINATED_SENTINELS_MISSING",
                            conflict_start=panel_start.strftime("%Y-%m-%d"),
                            conflict_end=panel_end.strftime("%Y-%m-%d"),
                            message=(
                                f"0/{len(sentinel_tickers)} SEC-verified major terminated US "
                                f"sentinel tickers ({missing_sentinels}) appear in this panel. "
                                "If this panel purports to represent broad US equities, delisted "
                                "names are likely excluded."
                            ),
                            evidence={"missing_sentinels": missing_sentinels},
                        )
                    )

    # 3. Exact date-level (as_of_date, ticker) recall audit when a reference universe is provided
    if reference_universe_df is not None:
        if reference_universe_df.empty:
            meta["coverage_completeness"] = "unverified_empty_reference_universe"
            findings.append(
                Finding(
                    check="survivorship",
                    severity=AuditSeverity.ABSTAIN,
                    code="EMPTY_REFERENCE_UNIVERSE",
                    message=(
                        "Provided reference universe table is empty; cannot verify historical "
                        "constituent recall (fail-closed abstention)."
                    ),
                )
            )
        else:
            ref_cols = {"as_of_date", ticker_col}
            if not ref_cols.issubset(set(reference_universe_df.columns)):
                meta["coverage_completeness"] = "unverified_invalid_reference_universe"
                findings.append(
                    Finding(
                        check="survivorship",
                        severity=AuditSeverity.ABSTAIN,
                        code="REFERENCE_UNIVERSE_MISSING_COLUMNS",
                        message=f"Reference universe must contain columns {sorted(ref_cols)}.",
                    )
                )
            else:
                ref = reference_universe_df.copy()
                ref["_asof"] = pd.to_datetime(ref["as_of_date"], errors="coerce", utc=False)
                ref["_ticker"] = ref[ticker_col].map(normalize_ticker)
                ref = ref[ref["_asof"].notna() & (ref["_ticker"] != "")]

                if ref.empty:
                    meta["coverage_completeness"] = "unverified_empty_reference_universe"
                    findings.append(
                        Finding(
                            check="survivorship",
                            severity=AuditSeverity.ABSTAIN,
                            code="EMPTY_REFERENCE_UNIVERSE",
                            message=(
                                "Reference universe has zero valid (as_of_date, ticker) rows after "
                                "parsing; fail-closed abstention."
                            ),
                        )
                    )
                else:
                    meta["coverage_completeness"] = "verified_exact_date_ticker_against_reference_universe"
                    panel_pairs: set[tuple[pd.Timestamp, str]] = set(
                        zip(df["_date"].dt.normalize(), df["_ticker"], strict=False)
                    )
                    worst_missing_pct = 0.0
                    worst_date: str | None = None
                    worst_missing_sample: list[str] = []

                    for asof_dt, grp in ref.groupby(ref["_asof"].dt.normalize()):
                        req_tkrs = sorted(set(grp["_ticker"]))
                        missing_tkrs = [t for t in req_tkrs if (asof_dt, t) not in panel_pairs]
                        miss_pct = len(missing_tkrs) / len(req_tkrs) if req_tkrs else 0.0
                        if miss_pct > worst_missing_pct:
                            worst_missing_pct = miss_pct
                            worst_date = asof_dt.strftime("%Y-%m-%d")
                            worst_missing_sample = missing_tkrs[:15]

                    meta["reference_universe_worst_missing_pct"] = round(worst_missing_pct, 6)
                    meta["reference_universe_worst_date"] = worst_date
                    if worst_missing_pct > 0.0:
                        findings.append(
                            Finding(
                                check="survivorship",
                                severity=AuditSeverity.FAIL,
                                code="REFERENCE_UNIVERSE_COVERAGE_GAP",
                                conflict_start=worst_date,
                                conflict_end=worst_date,
                                message=(
                                    f"Panel lacks exact-date rows for {worst_missing_pct:.2%} of "
                                    f"reference universe constituents on {worst_date} "
                                    f"(sample: {worst_missing_sample})."
                                ),
                                evidence={
                                    "worst_date": worst_date,
                                    "worst_missing_pct": round(worst_missing_pct, 6),
                                    "missing_sample": worst_missing_sample,
                                },
                            )
                        )

    if not findings:
        findings.append(
            Finding(
                check="survivorship",
                severity=AuditSeverity.PASS,
                code="SURVIVORSHIP_CHECK_PASSED",
                message=(
                    f"Panel contains {n_terminated}/{n_tickers} terminated tickers "
                    f"(dead_name_ratio={dead_ratio:.2%}). Note: completeness is "
                    f"{meta['coverage_completeness']}."
                ),
            )
        )

    return findings, meta
