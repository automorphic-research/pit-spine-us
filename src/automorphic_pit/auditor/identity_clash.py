"""Ticker reuse and cross-entity identity clash auditor.

Explicitly separates three financial identity layers:
  1. Legal issuer / SEC registrant (CIK or persistent entity_id)
  2. Security instrument
  3. Mutable, reusable trading ticker symbol

Guarantees:
  - Flags bare-ticker joins that stitch two distinct legal entities under one symbol.
  - Emits ABSTAIN (fail-closed) when a known reused ticker lacks entity-level disambiguation
    or spans an uncertain transition window.
  - Zero false positives on legitimate corporate renames (same entity_id across distinct tickers).
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from automorphic_pit.schema import AuditSeverity, Finding, normalize_cik, normalize_ticker


def _parse_dates(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, errors="coerce", utc=False)


def _fmt_date(ts: pd.Timestamp | None) -> str | None:
    if ts is None or pd.isna(ts):
        return None
    return ts.strftime("%Y-%m-%d")


def _audit_with_entity_map(
    prices: pd.DataFrame,
    entity_map: pd.DataFrame,
    *,
    ticker_col: str,
    date_col: str,
    entity_col: str,
    start_col: str,
    end_col: str,
) -> tuple[list[Finding], dict[str, Any]]:
    findings: list[Finding] = []
    meta: dict[str, Any] = {
        "entity_map_checked": True,
        "legitimate_renames_observed": [],
    }

    required_map_cols = {ticker_col, entity_col}
    missing = required_map_cols - set(entity_map.columns)
    if missing:
        findings.append(
            Finding(
                check="identity_clash",
                severity=AuditSeverity.ABSTAIN,
                code="ENTITY_MAP_MISSING_COLUMNS",
                message=f"Entity map missing required columns: {sorted(missing)}",
            )
        )
        return findings, meta

    emap = entity_map.copy()
    emap["_ticker"] = emap[ticker_col].map(normalize_ticker)
    emap["_entity"] = emap[entity_col].map(normalize_cik)
    emap = emap[(emap["_ticker"] != "") & (emap["_entity"] != "")]

    has_intervals = start_col in emap.columns and end_col in emap.columns
    if has_intervals:
        emap["_start"] = _parse_dates(emap[start_col])
        emap["_end"] = _parse_dates(emap[end_col])

    prices_has_entity = entity_col in prices.columns
    price_tickers = set(prices["_ticker"].unique())

    # 1. Detect legitimate corporate renames (same entity_id with >1 distinct ticker)
    for ent, grp in emap.groupby("_entity"):
        tickers = sorted(set(grp["_ticker"]))
        if len(tickers) > 1:
            meta["legitimate_renames_observed"].append({"entity_id": ent, "tickers": tickers})

    # 2. Validate ALL tickers present in entity_map (including single-entity mappings!)
    for tkr, grp in emap.groupby("_ticker"):
        entities = sorted(set(grp["_entity"]))
        tkr_prices = prices[prices["_ticker"] == tkr]
        if tkr_prices.empty:
            continue

        p_min = tkr_prices["_date"].min()
        p_max = tkr_prices["_date"].max()

        # Single-entity map still MUST validate entity_col match and [effective_start, effective_end]
        if len(entities) == 1:
            expected_ent = entities[0]
            if prices_has_entity:
                tkr_prices_ent = tkr_prices[entity_col].map(normalize_cik)
                if (tkr_prices_ent == "").any():
                    findings.append(
                        Finding(
                            check="identity_clash",
                            severity=AuditSeverity.ABSTAIN,
                            code="MISSING_ENTITY_ID_ON_MAPPED_TICKER",
                            ticker=tkr,
                            entity_ids=(expected_ent,),
                            conflict_start=_fmt_date(p_min),
                            conflict_end=_fmt_date(p_max),
                            message=(
                                f"Mapped ticker {tkr} contains blank `{entity_col}` values in prices; "
                                "cannot verify entity assignment."
                            ),
                        )
                    )
                else:
                    bad_ent = int((tkr_prices_ent != expected_ent).sum())
                    if bad_ent > 0:
                        findings.append(
                            Finding(
                                check="identity_clash",
                                severity=AuditSeverity.FAIL,
                                code="ENTITY_ID_MAP_MISMATCH",
                                ticker=tkr,
                                entity_ids=(expected_ent,),
                                conflict_start=_fmt_date(p_min),
                                conflict_end=_fmt_date(p_max),
                                message=(
                                    f"Ticker {tkr} has {bad_ent} price row(s) whose `{entity_col}` "
                                    f"contradicts entity map assignment {expected_ent}."
                                ),
                                evidence={"mismatch_rows": bad_ent},
                            )
                        )
            if has_intervals:
                interval_records = grp.sort_values(by=["_start", "_end"], na_position="last").to_dict(
                    orient="records"
                )
                out_of_bounds: list[pd.Timestamp] = []
                for dt in tkr_prices["_date"].dropna():
                    in_any = any(
                        (pd.isna(rec["_start"]) or dt >= rec["_start"])
                        and (pd.isna(rec["_end"]) or dt <= rec["_end"])
                        for rec in interval_records
                    )
                    if not in_any:
                        out_of_bounds.append(dt)
                if out_of_bounds:
                    findings.append(
                        Finding(
                            check="identity_clash",
                            severity=AuditSeverity.FAIL,
                            code="ENTITY_MAP_DATE_OUT_OF_BOUNDS",
                            ticker=tkr,
                            entity_ids=(expected_ent,),
                            conflict_start=_fmt_date(min(out_of_bounds)),
                            conflict_end=_fmt_date(max(out_of_bounds)),
                            message=(
                                f"Ticker {tkr} has {len(out_of_bounds)} observation date(s) outside "
                                f"the entity map validity interval(s) for {expected_ent}."
                            ),
                            evidence={"out_of_bounds_rows": len(out_of_bounds)},
                        )
                    )
            continue

        # Case 2a: Entity map has no validity intervals -> bare ticker join is unbounded!
        if not has_intervals:
            findings.append(
                Finding(
                    check="identity_clash",
                    severity=AuditSeverity.FAIL,
                    code="TICKER_REUSE_UNBOUNDED_MAP",
                    ticker=tkr,
                    entity_ids=tuple(entities),
                    conflict_start=_fmt_date(p_min),
                    conflict_end=_fmt_date(p_max),
                    message=(
                        f"Ticker {tkr} maps to {len(entities)} distinct entities {entities} "
                        f"without [{start_col}, {end_col}] validity intervals; bare ticker join "
                        "cannot preserve entity identity."
                    ),
                )
            )
            continue

        # Sort validity intervals for this ticker
        rows = grp.sort_values(by=["_start", "_end"], na_position="last")
        # Check for overlapping intervals between DIFFERENT entities in entity_map itself
        interval_records = rows.to_dict(orient="records")
        for i in range(len(interval_records)):
            r1 = interval_records[i]
            s1, e1 = r1["_start"], r1["_end"]
            if pd.isna(s1):
                findings.append(
                    Finding(
                        check="identity_clash",
                        severity=AuditSeverity.ABSTAIN,
                        code="ENTITY_MAP_OPEN_START",
                        ticker=tkr,
                        entity_ids=tuple(entities),
                        conflict_start=_fmt_date(p_min),
                        conflict_end=_fmt_date(p_max),
                        message=(
                            f"Reused ticker {tkr} has missing/unparseable `{start_col}` for "
                            f"entity {r1['_entity']}; abstaining from identity assignment."
                        ),
                    )
                )
                break
            for j in range(i + 1, len(interval_records)):
                r2 = interval_records[j]
                if r1["_entity"] == r2["_entity"]:
                    continue
                s2, e2 = r2["_start"], r2["_end"]
                if pd.isna(s2):
                    continue
                # Overlap if e1 is NaT (still open!) or e1 >= s2
                if pd.isna(e1) or e1 >= s2:
                    overlap_end = e2 if pd.isna(e1) else (e1 if pd.isna(e2) else min(e1, e2))
                    findings.append(
                        Finding(
                            check="identity_clash",
                            severity=AuditSeverity.FAIL,
                            code="ENTITY_MAP_OVERLAPPING_ENTITIES",
                            ticker=tkr,
                            entity_ids=(r1["_entity"], r2["_entity"]),
                            conflict_start=_fmt_date(max(s1, s2)),
                            conflict_end=_fmt_date(overlap_end),
                            message=(
                                f"Entity map assigns ticker {tkr} concurrently to {r1['_entity']} "
                                f"and {r2['_entity']}; overlapping intervals invalidate PIT joins."
                            ),
                        )
                    )

        # Case 2b: Check if price rows for this ticker span multiple entities without entity_col
        matched_entities: set[str] = set()
        ambiguous_dates: list[pd.Timestamp] = []

        if prices_has_entity:
            # Verify each price row's entity_id matches the interval for that date
            tkr_prices_ent = tkr_prices[entity_col].map(normalize_cik)
            if (tkr_prices_ent == "").any():
                findings.append(
                    Finding(
                        check="identity_clash",
                        severity=AuditSeverity.ABSTAIN,
                        code="MISSING_ENTITY_ID_ON_REUSED_TICKER",
                        ticker=tkr,
                        entity_ids=tuple(entities),
                        conflict_start=_fmt_date(p_min),
                        conflict_end=_fmt_date(p_max),
                        message=(
                            f"Reused ticker {tkr} contains blank `{entity_col}` values in prices; "
                            "cannot verify entity continuity."
                        ),
                    )
                )
                continue
            # Check mismatches against intervals
            mismatches = 0
            for dt, row_ent in zip(tkr_prices["_date"], tkr_prices_ent, strict=False):
                valid_ents = []
                for rec in interval_records:
                    if pd.notna(rec["_start"]) and dt >= rec["_start"]:
                        if pd.isna(rec["_end"]) or dt <= rec["_end"]:
                            valid_ents.append(rec["_entity"])
                if len(valid_ents) == 1 and row_ent != valid_ents[0]:
                    mismatches += 1
                elif len(valid_ents) == 0:
                    ambiguous_dates.append(dt)
            if mismatches > 0:
                findings.append(
                    Finding(
                        check="identity_clash",
                        severity=AuditSeverity.FAIL,
                        code="ENTITY_ID_INTERVAL_MISMATCH",
                        ticker=tkr,
                        entity_ids=tuple(entities),
                        conflict_start=_fmt_date(p_min),
                        conflict_end=_fmt_date(p_max),
                        message=(
                            f"Ticker {tkr} has {mismatches} price row(s) whose `{entity_col}` "
                            "contradicts the entity validity intervals."
                        ),
                        evidence={"mismatch_rows": mismatches},
                    )
                )
            if ambiguous_dates:
                findings.append(
                    Finding(
                        check="identity_clash",
                        severity=AuditSeverity.ABSTAIN,
                        code="UNMAPPED_DATES_ON_REUSED_TICKER",
                        ticker=tkr,
                        entity_ids=tuple(entities),
                        conflict_start=_fmt_date(min(ambiguous_dates)),
                        conflict_end=_fmt_date(max(ambiguous_dates)),
                        message=(
                            f"Reused ticker {tkr} has {len(ambiguous_dates)} observation date(s) "
                            "falling outside known entity validity intervals; abstaining."
                        ),
                    )
                )
            continue

        # Bare-ticker price table (no entity_col): inspect which entities the price dates hit
        for dt in tkr_prices["_date"].dropna():
            hits = []
            for rec in interval_records:
                if pd.notna(rec["_start"]) and dt >= rec["_start"]:
                    if pd.isna(rec["_end"]) or dt <= rec["_end"]:
                        hits.append(rec["_entity"])
            if len(hits) == 1:
                matched_entities.add(hits[0])
            else:
                ambiguous_dates.append(dt)

        if len(matched_entities) > 1:
            findings.append(
                Finding(
                    check="identity_clash",
                    severity=AuditSeverity.FAIL,
                    code="BARE_TICKER_CROSS_ENTITY_STITCH",
                    ticker=tkr,
                    entity_ids=tuple(sorted(matched_entities)),
                    conflict_start=_fmt_date(p_min),
                    conflict_end=_fmt_date(p_max),
                    message=(
                        f"Bare ticker {tkr} in price panel lacks `{entity_col}` and stitches "
                        f"distinct legal entities {sorted(matched_entities)} across "
                        f"{_fmt_date(p_min)} to {_fmt_date(p_max)}."
                    ),
                    evidence={"matched_entities": sorted(matched_entities)},
                )
            )
        elif ambiguous_dates:
            findings.append(
                Finding(
                    check="identity_clash",
                    severity=AuditSeverity.ABSTAIN,
                    code="AMBIGUOUS_REUSE_BOUNDARY",
                    ticker=tkr,
                    entity_ids=tuple(entities),
                    conflict_start=_fmt_date(min(ambiguous_dates)),
                    conflict_end=_fmt_date(max(ambiguous_dates)),
                    message=(
                        f"Bare ticker {tkr} has {len(ambiguous_dates)} date(s) in an ambiguous "
                        "gap/boundary between distinct entities without entity disambiguation."
                    ),
                )
            )

    meta["checked_price_tickers"] = len(price_tickers)
    return findings, meta


def _audit_with_sec_evidence(
    prices: pd.DataFrame,
    evidence: pd.DataFrame,
    *,
    entity_col: str,
) -> tuple[list[Finding], dict[str, Any]]:
    findings: list[Finding] = []
    meta: dict[str, Any] = {
        "sec_evidence_checked": True,
        "matched_reuse_registry_tickers": [],
        "legitimate_rename_controls_passed": [],
    }
    if evidence.empty:
        return findings, meta

    ev = evidence.copy()
    ev["_ticker"] = ev["ticker"].map(normalize_ticker)
    ev["_cik"] = ev["cik"].map(normalize_cik)
    ev["_filing_date"] = _parse_dates(ev["filing_date"])

    prices_has_entity = entity_col in prices.columns
    price_tickers = set(prices["_ticker"].unique())

    # 1. Check known ticker_reuse_clash registry cases
    reuse_ev = ev[ev["case_type"] == "ticker_reuse_clash"]
    for tkr, grp in reuse_ev.groupby("_ticker"):
        if tkr not in price_tickers:
            continue
        meta["matched_reuse_registry_tickers"].append(tkr)
        ciks = sorted(set(grp["_cik"]))
        tkr_prices = prices[prices["_ticker"] == tkr]
        p_min = tkr_prices["_date"].min()
        p_max = tkr_prices["_date"].max()

        # Parse predecessor termination anchor & successor anchor from evidence
        pred_rows = grp[grp["role"].isin(["predecessor_deregistration", "predecessor_termination"])]
        succ_rows = grp[grp["role"].isin(["successor_adoption", "successor_filing"])]
        pred_date = pred_rows["_filing_date"].min() if not pred_rows.empty else pd.NaT
        succ_date = succ_rows["_filing_date"].min() if not succ_rows.empty else pd.NaT
        pred_ciks = set(pred_rows["_cik"])
        succ_ciks = set(succ_rows["_cik"])
        known_ciks = set(ciks)

        citations = [
            {
                "cik": r["_cik"],
                "entity_name": r.get("entity_name", ""),
                "role": r.get("role", ""),
                "key_form": r.get("key_form", ""),
                "filing_date": _fmt_date(r["_filing_date"]),
                "accession_number": r.get("accession_number", ""),
                "sec_filing_url": r.get("sec_filing_url", ""),
            }
            for r in grp.to_dict(orient="records")
        ]

        spans_clash = (
            pd.notna(pred_date)
            and pd.notna(succ_date)
            and p_min <= pred_date
            and p_max >= succ_date
        )

        # If prices include entity_col, NEVER blindly trust it: verify CIKs against SEC registry & eras!
        if prices_has_entity:
            norm_ents = tkr_prices[entity_col].map(normalize_cik)
            if (norm_ents == "").any():
                findings.append(
                    Finding(
                        check="identity_clash",
                        severity=AuditSeverity.ABSTAIN,
                        code="REUSED_TICKER_BLANK_ENTITY_ID",
                        ticker=tkr,
                        entity_ids=tuple(ciks),
                        conflict_start=_fmt_date(p_min),
                        conflict_end=_fmt_date(p_max),
                        message=(
                            f"Known reused US ticker {tkr} contains blank `{entity_col}` values; "
                            "cannot verify entity separation."
                        ),
                        evidence={"sec_citations": citations},
                    )
                )
                continue

            panel_ciks = set(norm_ents.unique())
            unknown_ciks = sorted(panel_ciks - known_ciks)
            if unknown_ciks:
                findings.append(
                    Finding(
                        check="identity_clash",
                        severity=AuditSeverity.FAIL,
                        code="UNRECOGNIZED_ENTITY_FOR_KNOWN_REUSED_TICKER",
                        ticker=tkr,
                        entity_ids=tuple(ciks),
                        conflict_start=_fmt_date(p_min),
                        conflict_end=_fmt_date(p_max),
                        message=(
                            f"Known reused ticker {tkr} carries `{entity_col}` value(s) "
                            f"{unknown_ciks} not present in SEC reuse registry {ciks}."
                        ),
                        evidence={"unknown_ciks": unknown_ciks, "sec_citations": citations},
                    )
                )
                continue

            if spans_clash and len(panel_ciks) == 1:
                only_cik = next(iter(panel_ciks))
                findings.append(
                    Finding(
                        check="identity_clash",
                        severity=AuditSeverity.FAIL,
                        code="SINGLE_ENTITY_SPANS_KNOWN_REUSE_BOUNDARY",
                        ticker=tkr,
                        entity_ids=tuple(ciks),
                        conflict_start=_fmt_date(pred_date),
                        conflict_end=_fmt_date(succ_date),
                        message=(
                            f"Known reused ticker {tkr} assigns a single `{entity_col}` ({only_cik}) "
                            f"across both predecessor (<= {_fmt_date(pred_date)}) and successor "
                            f"(>= {_fmt_date(succ_date)}) eras."
                        ),
                        evidence={"assigned_cik": only_cik, "sec_citations": citations},
                    )
                )
                continue

            # Also verify predecessor CIK does not appear well after successor adoption, or vice versa
            era_violation = False
            if pd.notna(succ_date) and pred_ciks:
                if ((norm_ents.isin(pred_ciks)) & (tkr_prices["_date"] >= succ_date)).any():
                    era_violation = True
            if pd.notna(pred_date) and succ_ciks:
                if ((norm_ents.isin(succ_ciks)) & (tkr_prices["_date"] <= pred_date)).any():
                    era_violation = True
            if era_violation:
                findings.append(
                    Finding(
                        check="identity_clash",
                        severity=AuditSeverity.FAIL,
                        code="ENTITY_ERA_CONTRADICTION",
                        ticker=tkr,
                        entity_ids=tuple(ciks),
                        conflict_start=_fmt_date(p_min),
                        conflict_end=_fmt_date(p_max),
                        message=(
                            f"Known reused ticker {tkr} assigns predecessor/successor `{entity_col}` "
                            "to dates contradicting SEC filing anchors."
                        ),
                        evidence={"sec_citations": citations},
                    )
                )
            continue

        # Clear cross-entity stitch: bare-ticker panel spans before predecessor anchor AND after successor
        if spans_clash:
            findings.append(
                Finding(
                    check="identity_clash",
                    severity=AuditSeverity.FAIL,
                    code="KNOWN_US_TICKER_REUSE_CLASH",
                    ticker=tkr,
                    entity_ids=tuple(ciks),
                    conflict_start=_fmt_date(pred_date),
                    conflict_end=_fmt_date(succ_date),
                    message=(
                        f"Bare ticker {tkr} spans {_fmt_date(p_min)} to {_fmt_date(p_max)} without "
                        f"`{entity_col}` across known US SEC ticker reuse between CIKs {ciks}."
                    ),
                    evidence={"sec_citations": citations},
                )
            )
        else:
            # Known reused ticker without entity_col -> fail-closed ABSTAIN past transition anchor
            boundary = pred_date if pd.notna(pred_date) else succ_date
            if pd.notna(boundary) and p_max >= boundary:
                findings.append(
                    Finding(
                        check="identity_clash",
                        severity=AuditSeverity.ABSTAIN,
                        code="REUSED_TICKER_MISSING_ENTITY_ID",
                        ticker=tkr,
                        entity_ids=tuple(ciks),
                        conflict_start=_fmt_date(p_min),
                        conflict_end=_fmt_date(p_max),
                        message=(
                            f"Known reused US ticker {tkr} appears without `{entity_col}` "
                            f"covering {_fmt_date(p_min)}..{_fmt_date(p_max)} (SEC transition "
                            f"anchor {_fmt_date(boundary)}); supply persistent entity ID to verify."
                        ),
                        evidence={"sec_citations": citations},
                    )
                )

    # 2. Record legitimate rename controls observed (explicitly PASS, never flag!)
    rename_ev = ev[ev["case_type"] == "legitimate_rename_control"]
    for cik, grp in rename_ev.groupby("_cik"):
        tkrs = sorted(set(grp["_ticker"]))
        hit_tkrs = [t for t in tkrs if t in price_tickers]
        if hit_tkrs:
            meta["legitimate_rename_controls_passed"].append(
                {"cik": cik, "tickers_in_panel": hit_tkrs}
            )

    return findings, meta


def _venue_findings(prices, mapping, ticker, entity, start, end):
    """Compare explicit listing MICs only. Never infer MIC from an exchange name."""
    def result(level, code, message):
        return Finding(check="venue_mic", severity=level, code=code, message=message)

    unknown = result(AuditSeverity.ABSTAIN, "MIC_UNKNOWN", "Missing or ambiguous listing MIC.")
    if mapping is None or not {ticker, entity, start, end, "mic"} <= set(mapping):
        return [unknown]
    if not {entity, "mic"} <= set(prices):
        return [unknown]
    # Narrow supported set for this pilot. Unrecognized codes cannot prove a match.
    supported = {"XNYS", "XNAS"}
    ref = mapping.copy()
    ref["_ticker"] = ref[ticker].map(normalize_ticker)
    ref["_entity"] = ref[entity].map(normalize_cik)
    ref["_start"] = _parse_dates(ref[start])
    ref["_end"] = _parse_dates(ref[end])
    groups = {key: group for key, group in ref.groupby(["_ticker", "_entity"])}
    findings = {}
    for symbol, cik, day, raw in prices[["_ticker", entity, "_date", "mic"]].itertuples(
        index=False, name=None
    ):
        key = normalize_cik(cik)
        group = groups.get((symbol, key))
        actual = str(raw).strip().upper()
        if not key or group is None or actual not in supported:
            findings["unknown"] = unknown
            continue
        if group[["_start", "_end"]].isna().any().any() or (group["_start"] > group["_end"]).any():
            findings["unknown"] = unknown
            continue
        active = group[(group["_start"] <= day) & (day <= group["_end"])]
        expected = {str(x).strip().upper() for x in active["mic"]}
        if len(expected) != 1 or not expected <= supported:
            findings["unknown"] = unknown
        elif actual not in expected:
            findings["mismatch"] = result(
                AuditSeverity.FAIL, "MIC_MISMATCH",
                f"{symbol} {day.date()} listing MIC {actual} differs from {next(iter(expected))}.",
            )
    return list(findings.values()) or [
        result(AuditSeverity.PASS, "MIC_MATCH", "All checked listing MICs agree.")
    ]


def audit_identity_clash(
    prices_df: pd.DataFrame,
    *,
    entity_map_df: pd.DataFrame | None = None,
    evidence_df: pd.DataFrame | None = None,
    ticker_col: str = "ticker",
    date_col: str = "date",
    entity_col: str = "cik",
    start_col: str = "effective_start",
    end_col: str = "effective_end",
) -> tuple[list[Finding], dict[str, Any]]:
    """Run fail-closed US equity identity and ticker-reuse checks on a price panel."""
    findings: list[Finding] = []
    meta: dict[str, Any] = {}

    missing = {ticker_col, date_col} - set(prices_df.columns)
    if missing:
        findings.append(
            Finding(
                check="identity_clash",
                severity=AuditSeverity.ABSTAIN,
                code="PRICES_MISSING_COLUMNS",
                message=f"Price panel missing required columns: {sorted(missing)}",
            )
        )
        return findings, meta

    prices = prices_df.copy()
    prices["_ticker"] = prices[ticker_col].map(normalize_ticker)
    prices["_date"] = _parse_dates(prices[date_col])

    bad_dates = int(prices["_date"].isna().sum())
    if bad_dates > 0:
        findings.append(
            Finding(
                check="identity_clash",
                severity=AuditSeverity.FAIL,
                code="UNPARSEABLE_PRICE_DATES",
                message=f"Found {bad_dates} row(s) with unparseable `{date_col}` values.",
            )
        )

    prices = prices[(prices["_ticker"] != "") & prices["_date"].notna()]
    if prices.empty:
        findings.append(
            Finding(
                check="identity_clash",
                severity=AuditSeverity.ABSTAIN,
                code="EMPTY_PRICE_PANEL",
                message="Price panel has zero valid (ticker, date) rows after parsing.",
            )
        )
        return findings, meta

    if entity_map_df is None and (evidence_df is None or evidence_df.empty):
        findings.append(
            Finding(
                check="identity_clash",
                severity=AuditSeverity.ABSTAIN,
                code="NO_IDENTITY_REFERENCE_PROVIDED",
                message=(
                    "Neither `entity_map_df` nor SEC `evidence_df` was provided; cannot verify "
                    "ticker reuse integrity (fail-closed abstention)."
                ),
            )
        )
        return findings, meta

    if entity_map_df is not None:
        em_findings, em_meta = _audit_with_entity_map(
            prices,
            entity_map_df,
            ticker_col=ticker_col,
            date_col=date_col,
            entity_col=entity_col,
            start_col=start_col,
            end_col=end_col,
        )
        findings.extend(em_findings)
        meta.update(em_meta)

    if evidence_df is not None and not evidence_df.empty:
        ev_findings, ev_meta = _audit_with_sec_evidence(
            prices,
            evidence_df,
            entity_col=entity_col,
        )
        findings.extend(ev_findings)
        meta.update(ev_meta)

    if not findings:
        findings.append(
            Finding(
                check="identity_clash",
                severity=AuditSeverity.PASS,
                code="IDENTITY_CHECK_PASSED",
                message=(
                    "No ticker-reuse clashes or entity mapping conflicts detected "
                    "within checked scope. Identity does not certify venue."
                ),
            )
        )

    requested = any(
        frame is not None and {"mic", "exchange"}.intersection(frame.columns)
        for frame in (prices, entity_map_df)
    )
    meta["venue_mic"] = "NOT_CHECKED"
    if requested:
        venue = _venue_findings(
            prices, entity_map_df, ticker_col, entity_col, start_col, end_col
        )
        meta["venue_mic"] = [item.code for item in venue]
        findings.extend(venue)
    return findings, meta
