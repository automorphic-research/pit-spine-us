"""Verify integrity and clean-room invariants of bundled SEC EDGAR evidence dataset."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from automorphic_pit.sec_evidence.builder import verify_manifest

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_sec_evidence_manifest_sha256_and_clean_room_invariants() -> None:
    manifest = REPO_ROOT / "datasets" / "manifest.json"
    csv_path = REPO_ROOT / "datasets" / "us_sec_evidence.csv"
    assert manifest.exists()
    assert verify_manifest(manifest)

    df = pd.read_csv(csv_path, dtype=str)
    assert len(df) >= 15
    # Every card must carry a valid 10-digit CIK, SEC accession number, and sec.gov URL
    assert df["cik"].str.match(r"^\d{10}$").all()
    assert df["accession_number"].str.match(r"^\d{10}-\d{2}-\d{6}$").all()
    assert df["sec_filing_url"].str.startswith("https://www.sec.gov/Archives/edgar/data/").all()
    # Honest boundary: exchange_last_trading_date must never be fabricated from Form 25
    assert (df["exchange_last_trading_date"] == "unknown").all()
    # Must include all 3 categories (reuse clashes, terminated sentinels, legitimate rename controls)
    assert set(df["case_type"]) == {
        "ticker_reuse_clash",
        "deregistration_termination",
        "legitimate_rename_control",
    }
