"""Reproducible empirical demonstration for Report #001: US Equity Data Truth.

Demonstrates three real, recurring failure modes in US equity backtesting pipelines
using 100% clean-room public SEC EDGAR evidence + self-contained synthetic panels:
  1. Cross-entity ticker reuse stitching (BBBY, DELL, ARM) vs. legitimate rename (META, GAP, XYZ)
  2. Multi-year survivorship-only panels vs. SEC-verified terminated issuers
  3. Bi-temporal filing look-ahead & intraday EDGAR dissemination-lag violations

Run directly:
    python reports/001-us-equity-data-truth/reproduce.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from automorphic_pit import (  # noqa: E402
    run_bitemporal_audit,
    run_price_panel_audit,
)
from automorphic_pit.sec_evidence.builder import verify_manifest  # noqa: E402


def main() -> None:
    manifest = REPO_ROOT / "datasets" / "manifest.json"
    evidence_csv = REPO_ROOT / "datasets" / "us_sec_evidence.csv"
    verify_manifest(manifest)
    ev = pd.read_csv(evidence_csv, dtype=str)

    print("=== 1. Clean-Room SEC EDGAR Evidence Manifest Verified (SHA-256 PASS) ===")
    print(f"Total verified evidence cards: {len(ev)}")
    print(ev.groupby("case_type")["case_id"].count().to_string())
    print()

    # Demo 1a: Bare-ticker panel spanning BBBY / DELL / ARM reuse clashes -> FAIL
    naive_panel = pd.DataFrame(
        {
            "date": [
                "2021-01-04",
                "2025-10-15",
                "2012-01-03",
                "2020-06-01",
                "2015-01-02",
                "2024-06-03",
            ],
            "ticker": ["BBBY", "BBBY", "DELL", "DELL", "ARM", "ARM"],
            "close": [18.5, 9.2, 14.8, 49.5, 45.0, 125.0],
        }
    )
    rep_identity = run_price_panel_audit(naive_panel, evidence=evidence_csv)
    print("=== 2. Demo A1: Bare-Ticker Reuse Audit (BBBY / DELL / ARM -> FAIL) ===")
    print(f"Overall verdict: {rep_identity.overall_status.value} | counts={rep_identity.counts}")
    for f in rep_identity.findings:
        print(f"  [{f.severity.value}] {f.code} | ticker={f.ticker} | entities={list(f.entity_ids)}")
    print()

    # Demo 1b: Genuine same-CIK corporate rename control (FB -> META, CIK 0001326801) -> PASS
    rename_panel = pd.DataFrame(
        {
            "date": ["2020-01-02", "2022-05-02", "2022-07-01", "2025-01-02"],
            "ticker": ["FB", "FB", "META", "META"],
            "cik": ["0001326801", "0001326801", "0001326801", "0001326801"],
            "close": [209.8, 211.1, 160.0, 599.2],
        }
    )
    rename_map = pd.DataFrame(
        {
            "ticker": ["FB", "META"],
            "cik": ["0001326801", "0001326801"],
            "effective_start": ["2012-05-18", "2022-06-09"],
            "effective_end": ["2022-06-08", "2026-12-31"],
        }
    )
    rep_rename = run_price_panel_audit(rename_panel, entity_map=rename_map, evidence=evidence_csv)
    print("=== 2b. Demo A2: Legitimate Same-CIK Rename Control (FB -> META -> PASS) ===")
    print(
        f"Overall verdict: {rep_rename.overall_status.value} | "
        f"renames={rep_rename.metadata.get('legitimate_renames_observed')}"
    )
    print()

    # Demo 2: Survivor-only 12-stock 6-year panel
    surv_rows = []
    for i in range(12):
        for dt in ["2019-01-02", "2021-01-04", "2023-01-03", "2025-12-31"]:
            surv_rows.append({"date": dt, "ticker": f"SURV{i:02d}", "close": 50.0 + i})
    rep_surv = run_price_panel_audit(pd.DataFrame(surv_rows), evidence=evidence_csv)
    print("=== 3. Demo B: Multi-Year Survivor-Only Panel Audit ===")
    print(
        f"Overall verdict: {rep_surv.overall_status.value} | "
        f"dead_name_ratio={rep_surv.metadata.get('dead_name_ratio')} | "
        f"completeness={rep_surv.metadata.get('coverage_completeness')}"
    )
    for f in rep_surv.findings:
        if f.check == "survivorship":
            print(f"  [{f.severity.value}] {f.code} | {f.message}")
    print()

    # Demo 3: Bi-temporal EDGAR acceptance propagation lag & restatement collision
    bt_table = pd.DataFrame(
        {
            "cik": ["0000320193", "0000320193", "0000320193"],
            "period_end": ["2024-09-28", "2024-06-29", "2024-06-29"],
            "filing_accepted_at": [
                "2024-11-01T20:01:00Z",
                "2024-08-02T20:00:00Z",
                "2024-08-02T20:00:00Z",
            ],
            "available_at": [
                "2024-11-01T20:01:30Z",
                "2024-08-02T20:05:00Z",
                "2024-08-02T20:05:00Z",
            ],
            "signal_time": [
                "2024-11-01T20:02:00Z",  # only 1 min after SEC acceptance!
                "2024-08-05T13:30:00Z",
                "2024-08-05T13:30:00Z",
            ],
            "metric": ["revenue", "revenue", "revenue"],
            "value": [94930.0, 85777.0, 85900.0],
        }
    )
    rep_bt = run_bitemporal_audit(bt_table, propagation_lag_minutes=5)
    print("=== 4. Demo C: Bi-Temporal Propagation Buffer & Restatement Collision Audit ===")
    print(f"Overall verdict: {rep_bt.overall_status.value} | counts={rep_bt.counts}")
    for f in rep_bt.findings:
        print(f"  [{f.severity.value}] {f.code} | {f.message}")


if __name__ == "__main__":
    main()
