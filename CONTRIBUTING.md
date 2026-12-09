# Contributing to `pit-spine-us` (`automorphic-pit`)

Thank you for helping raise empirical data-integrity standards in quantitative research!

## Clean-Room & Provenance Iron Rules

Every pull request and evidence submission **must** satisfy three strict standards:

1. **Public Primary Sources Only**: New US equity reuse, deregistration, or legitimate-rename evidence cases must be backed exclusively by verifiable public-domain filings (e.g., official `data.sec.gov` CIK & Accession numbers). **Never** submit scraped proprietary vendor tables (CRSP, Compustat, Bloomberg, Refinitiv, OPRA, etc.) or commercial price histories.
2. **Honest Boundaries**: Do not fabricate `exchange_last_trading_date` from SEC Form 25/15 filing dates; leave it `"unknown"` unless backed by an independently permitted primary exchange notice.
3. **Deterministic Tests & LF Line Endings**:
   - Add regression tests in `tests/` covering both positive detections and negative controls (no false positives on legitimate same-CIK renames).
   - Keep `.csv` and `.json` files LF-normalized (`\n`) so SHA-256 verification passes identically across Windows, macOS, and Linux.

## Local Development Check

```bash
pip install -e ".[dev]"
ruff check src tests reports
pytest -v
automorphic-pit verify-manifest datasets/manifest.json
python reports/001-us-equity-data-truth/reproduce.py
```

## Contributing Fellows

Substantive merged contributions—verified edge-case SEC cases, reproducible falsification notebooks, or auditor improvements—qualify for recognition under Automorphic Research's open-source [Fellows charter](https://github.com/automorphic-research/.github/blob/main/FELLOWS.md).
