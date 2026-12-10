"""Command-line interface for automorphic-pit."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from automorphic_pit.auditor.ci_gate import (
    load_bundled_evidence,
    run_bitemporal_audit,
    run_price_panel_audit,
)
from automorphic_pit.mcp_server.server import serve_stdio
from automorphic_pit.schema import AuditReport, normalize_ticker
from automorphic_pit.sec_evidence.builder import (
    DEFAULT_USER_AGENT,
    build_sec_evidence_dataset,
    verify_manifest,
)


def _emit_report(report: AuditReport, *, fmt: str, out_path: str | None) -> None:
    text = report.to_json() if fmt == "json" else report.to_markdown()
    if out_path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
        if not text.endswith("\n"):
            sys.stdout.write("\n")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        prog="automorphic-pit",
        description="Fail-closed US equity PIT & ticker-reuse auditor (Automorphic Research).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # 1. audit-prices
    p_pr = sub.add_parser("audit-prices", help="Audit a US equity price CSV/Parquet panel.")
    p_pr.add_argument("prices", help="Path to CSV/Parquet price panel.")
    p_pr.add_argument("--entity-map", help="Optional entity validity map CSV/Parquet.")
    p_pr.add_argument("--evidence", help="Optional custom SEC evidence CSV/Parquet.")
    p_pr.add_argument("--no-bundled-evidence", action="store_true")
    p_pr.add_argument("--reference-universe", help="Optional PIT reference universe CSV/Parquet.")
    p_pr.add_argument("--ticker-col", default="ticker")
    p_pr.add_argument("--date-col", default="date")
    p_pr.add_argument("--entity-col", default="cik")
    p_pr.add_argument("--grace-days", type=int, default=30)
    p_pr.add_argument("--format", choices=("markdown", "json"), default="markdown")
    p_pr.add_argument("-o", "--out", help="Optional file path to write report.")
    p_pr.add_argument(
        "--allow-abstain",
        action="store_true",
        help="Return exit code 0 on ABSTAIN instead of fail-closed exit code 2.",
    )

    # 2. audit-bitemporal
    p_bt = sub.add_parser("audit-bitemporal", help="Audit a bi-temporal fundamental/event table.")
    p_bt.add_argument("table", help="Path to CSV/Parquet bi-temporal table.")
    p_bt.add_argument("--entity-col", default="cik")
    p_bt.add_argument("--period-end-col", default="period_end")
    p_bt.add_argument("--available-at-col", default="available_at")
    p_bt.add_argument("--signal-time-col", default="signal_time")
    p_bt.add_argument("--filing-accepted-col", default="filing_accepted_at")
    p_bt.add_argument("--propagation-lag-minutes", type=int, default=5)
    p_bt.add_argument("--format", choices=("markdown", "json"), default="markdown")
    p_bt.add_argument("-o", "--out", help="Optional file path to write report.")
    p_bt.add_argument("--allow-abstain", action="store_true")

    # 3. lookup
    p_lu = sub.add_parser("lookup", help="Look up a ticker in the bundled SEC evidence registry.")
    p_lu.add_argument("ticker", help="Ticker symbol (e.g. BBBY, DELL, ARM, META).")

    # 4. build-evidence
    p_be = sub.add_parser(
        "build-evidence",
        help="Rebuild the clean-room SEC EDGAR evidence dataset live from data.sec.gov.",
    )
    p_be.add_argument("--out-csv", default="datasets/us_sec_evidence.csv")
    p_be.add_argument("--out-parquet", default="datasets/us_sec_evidence.parquet")
    p_be.add_argument("--manifest", default="datasets/manifest.json")
    p_be.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    p_be.add_argument("--delay-seconds", type=float, default=0.16)

    # 5. verify-manifest
    p_vm = sub.add_parser("verify-manifest", help="Verify SHA-256 integrity of dataset manifest.")
    p_vm.add_argument("manifest", default="datasets/manifest.json", nargs="?")

    # 6. mcp
    sub.add_parser("mcp", help="Start the read-only stdio MCP server for AI agents.")

    # 7. demo (zero-setup built-in fixture demo for first-time visitors)
    sub.add_parser(
        "demo",
        help="Run a zero-setup demo (BBBY FAIL, FB->META PASS, date-only available_at ABSTAIN).",
    )

    args = parser.parse_args(argv)

    if args.command == "audit-prices":
        report = run_price_panel_audit(
            args.prices,
            entity_map=args.entity_map,
            evidence=args.evidence,
            use_bundled_evidence=not args.no_bundled_evidence,
            reference_universe=args.reference_universe,
            ticker_col=args.ticker_col,
            date_col=args.date_col,
            entity_col=args.entity_col,
            grace_days=args.grace_days,
        )
        _emit_report(report, fmt=args.format, out_path=args.out)
        return report.exit_code(fail_on_abstain=not args.allow_abstain)

    if args.command == "audit-bitemporal":
        report = run_bitemporal_audit(
            args.table,
            entity_col=args.entity_col,
            period_end_col=args.period_end_col,
            available_at_col=args.available_at_col,
            signal_time_col=args.signal_time_col,
            filing_accepted_col=args.filing_accepted_col,
            propagation_lag_minutes=args.propagation_lag_minutes,
        )
        _emit_report(report, fmt=args.format, out_path=args.out)
        return report.exit_code(fail_on_abstain=not args.allow_abstain)

    if args.command == "lookup":
        tkr = normalize_ticker(args.ticker)
        df, digest = load_bundled_evidence()
        matched = df[df["ticker"].map(normalize_ticker) == tkr] if not df.empty else df
        out = {
            "ticker": tkr,
            "evidence_sha256": digest,
            "matches": matched.fillna("").to_dict(orient="records") if not matched.empty else [],
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    if args.command == "build-evidence":
        rows = build_sec_evidence_dataset(
            args.out_csv,
            output_parquet=args.out_parquet,
            manifest_path=args.manifest,
            user_agent=args.user_agent,
            delay_seconds=args.delay_seconds,
        )
        print(f"Built {len(rows)} clean-room SEC EDGAR evidence cards -> {args.out_csv}")
        return 0

    if args.command == "verify-manifest":
        verify_manifest(args.manifest)
        print(f"OK: SHA-256 verified for {args.manifest}")
        return 0

    if args.command == "mcp":
        serve_stdio()
        return 0

    if args.command == "demo":
        import pandas as pd

        print("=== Automorphic PIT Built-In Demo (Zero Setup, 100% Local) ===\n")
        # 1. BBBY reuse clash -> FAIL (exit 1)
        bbby_df = pd.DataFrame(
            {"date": ["2021-01-04", "2025-10-15"], "ticker": ["BBBY", "BBBY"], "close": [18.5, 9.2]}
        )
        r_fail = run_price_panel_audit(bbby_df, use_bundled_evidence=True)
        print(f"1) Bare-ticker BBBY (2021..2025): {r_fail.overall_status.value} (exit {r_fail.exit_code()})")
        for f in r_fail.findings:
            if f.check == "identity_clash":
                print(f"   [{f.severity.value}] {f.code}: {f.message}")

        # 2. Legitimate same-CIK rename FB -> META -> PASS (exit 0)
        rename_df = pd.DataFrame(
            {
                "date": ["2020-01-02", "2024-01-02"],
                "ticker": ["FB", "META"],
                "cik": ["0001326801", "0001326801"],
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
        r_pass = run_price_panel_audit(rename_df, entity_map=rename_map, use_bundled_evidence=True)
        print(
            f"\n2) Legitimate same-CIK rename FB->META (CIK 0001326801): "
            f"{r_pass.overall_status.value} (exit {r_pass.exit_code()})"
        )

        # 3. Date-only available_at -> ABSTAIN (exit 2)
        bt_df = pd.DataFrame(
            {
                "cik": ["0000320193"],
                "period_end": ["2024-09-28"],
                "available_at": ["2024-11-01"],
                "signal_time": ["2024-11-01T14:00:00Z"],
            }
        )
        r_abstain = run_bitemporal_audit(bt_df)
        print(
            f"\n3) Date-only available_at (ambiguous intraday boundary): "
            f"{r_abstain.overall_status.value} (exit {r_abstain.exit_code()})"
        )
        for f in r_abstain.findings:
            if f.severity.value != "PASS":
                print(f"   [{f.severity.value}] {f.code}: {f.message}")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
