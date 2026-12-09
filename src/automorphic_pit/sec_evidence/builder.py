"""Clean-room SEC EDGAR public-domain evidence builder.

Rebuilds verifiable US equity identity-clash, deregistration-termination, and
legitimate-rename evidence cards exclusively from official public SEC EDGAR
submissions JSON (`https://data.sec.gov/submissions/CIK{cik}.json`).

Honest boundaries enforced by design:
  - Separates Entity (CIK) / Security / Ticker layers explicitly.
  - Records exact SEC `accession_number`, `filing_date`, `acceptance_datetime_utc`,
    and clickable `sec_filing_url`.
  - Records `exchange_last_trading_date = "unknown"` whenever an exchange-level
    last tradable date cannot be proven solely from SEC deregistration filings.
  - Zero dependence on private databases, commercial vendors, or hidden caches.
"""

from __future__ import annotations

import csv
import json
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from automorphic_pit.schema import sha256_file

DEFAULT_USER_AGENT = "AutomorphicResearch/0.1 (automorphic.ops@gmail.com)"
SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik10}.json"


@dataclass(frozen=True)
class SeedCase:
    case_id: str
    case_type: str  # ticker_reuse_clash | deregistration_termination | legitimate_rename_control
    role: str
    ticker: str
    cik: str
    preferred_forms: tuple[str, ...]
    min_date: str
    max_date: str
    security_layer_note: str
    verification_notes: str
    pick_latest: bool = False


# Clean-room curated public US SEC cases spanning ticker reuse, major terminations,
# and legitimate corporate renames (negative controls to prevent false positives).
SEED_CASES: tuple[SeedCase, ...] = (
    # --- 1. Real US Ticker Reuse Clashes (two distinct CIKs sharing one symbol) ---
    SeedCase(
        case_id="REUSE_BBBY",
        case_type="ticker_reuse_clash",
        role="predecessor_deregistration",
        ticker="BBBY",
        cik="0000886158",
        preferred_forms=("25-NSE", "25", "15-12G", "15-12B", "8-K"),
        min_date="2023-05-01",
        max_date="2023-12-31",
        security_layer_note="Common stock of legacy Bed Bath & Beyond Inc. (later 20230930-DK-Butterfly-1, Inc.)",
        verification_notes=(
            "Predecessor BBBY issuer filed Form 25-NSE deregistration in Jul 2023; "
            "exchange last trading date differs from Form 25/15 effective date."
        ),
    ),
    SeedCase(
        case_id="REUSE_BBBY",
        case_type="ticker_reuse_clash",
        role="successor_adoption",
        ticker="BBBY",
        cik="0001130713",
        preferred_forms=("8-K", "10-Q", "10-K"),
        min_date="2025-08-20",
        max_date="2025-09-30",
        security_layer_note=(
            "Common stock of CIK 0001130713 "
            "(Overstock -> Beyond -> Bed Bath & Beyond -> Neighborhood Intelligence)"
        ),
        verification_notes=(
            "Separate SEC registrant (CIK 0001130713, formerly OSTK/BYON) amended charter "
            "(Item 5.03 8-K, Aug 2025) to adopt Bed Bath & Beyond, Inc. & ticker BBBY, "
            "and subsequently renamed again to Neighborhood Intelligence, Inc. (NXH) in Aug 2026."
        ),
    ),
    SeedCase(
        case_id="REUSE_DELL",
        case_type="ticker_reuse_clash",
        role="predecessor_deregistration",
        ticker="DELL",
        cik="0000826083",
        preferred_forms=("25-NSE", "25", "15-12G", "15-12B", "8-K"),
        min_date="2013-10-01",
        max_date="2014-01-31",
        security_layer_note="Common stock of Dell Inc. (pre-LBO public entity)",
        verification_notes=(
            "Legacy Dell Inc. went private and deregistered in Oct 2013 under CIK 0000826083."
        ),
    ),
    SeedCase(
        case_id="REUSE_DELL",
        case_type="ticker_reuse_clash",
        role="successor_adoption",
        ticker="DELL",
        cik="0001571996",
        preferred_forms=("8-A12B", "8-K", "10-K"),
        min_date="2018-12-01",
        max_date="2019-01-31",
        security_layer_note="Class C common stock of Dell Technologies Inc.",
        verification_notes=(
            "Separate parent SEC registrant (CIK 0001571996) registered & listed Class C "
            "common stock under reused ticker DELL in Dec 2018."
        ),
    ),
    SeedCase(
        case_id="REUSE_ARM",
        case_type="ticker_reuse_clash",
        role="predecessor_deregistration",
        ticker="ARM",
        cik="0001057997",
        preferred_forms=("25-NSE", "25", "15F-12G", "15F-12B", "6-K"),
        min_date="2016-08-01",
        max_date="2016-12-31",
        security_layer_note="ADS/ordinary shares of legacy ARM Holdings plc (pre-SoftBank)",
        verification_notes=(
            "Legacy ARM Holdings plc deregistered following SoftBank acquisition in Sep 2016."
        ),
    ),
    SeedCase(
        case_id="REUSE_ARM",
        case_type="ticker_reuse_clash",
        role="successor_adoption",
        ticker="ARM",
        cik="0001973239",
        preferred_forms=("424B4", "F-1", "20-F", "6-K"),
        min_date="2023-09-01",
        max_date="2023-10-31",
        security_layer_note="ADS of Arm Holdings plc (2023 IPO registrant)",
        verification_notes=(
            "Separate SEC registrant CIK 0001973239 completed Nasdaq IPO under ticker ARM in Sep 2023."
        ),
    ),
    # --- 2. Major Terminated / Delisted US Issuers (Survivorship Sentinels) ---
    SeedCase(
        case_id="TERM_SIVB",
        case_type="deregistration_termination",
        role="issuer_deregistration",
        ticker="SIVB",
        cik="0000719739",
        preferred_forms=("25-NSE", "25", "15-12G", "8-K"),
        min_date="2023-03-01",
        max_date="2023-12-31",
        security_layer_note="Common stock of SVB Financial Group",
        verification_notes="Major US bank holding company failure & Nasdaq delisting filing in May 2023.",
    ),
    SeedCase(
        case_id="TERM_TWTR",
        case_type="deregistration_termination",
        role="issuer_deregistration",
        ticker="TWTR",
        cik="0001418091",
        preferred_forms=("25-NSE", "25", "15-12G", "8-K"),
        min_date="2022-10-01",
        max_date="2023-01-31",
        security_layer_note="Common stock of Twitter, Inc.",
        verification_notes="Take-private acquisition & NYSE delisting filing in Oct 2022.",
    ),
    SeedCase(
        case_id="TERM_ATVI",
        case_type="deregistration_termination",
        role="issuer_deregistration",
        ticker="ATVI",
        cik="0000718877",
        preferred_forms=("25-NSE", "25", "15-12G", "8-K"),
        min_date="2023-10-01",
        max_date="2023-12-31",
        security_layer_note="Common stock of Activision Blizzard, Inc.",
        verification_notes="Microsoft acquisition & Nasdaq delisting filing in Oct 2023.",
    ),
    SeedCase(
        case_id="TERM_VMW",
        case_type="deregistration_termination",
        role="issuer_deregistration",
        ticker="VMW",
        cik="0001124610",
        preferred_forms=("25-NSE", "25", "15-12G", "8-K"),
        min_date="2023-11-01",
        max_date="2023-12-31",
        security_layer_note="Class A common stock of VMware, Inc.",
        verification_notes="Broadcom acquisition & NYSE delisting filing in Nov 2023.",
    ),
    SeedCase(
        case_id="TERM_XLNX",
        case_type="deregistration_termination",
        role="issuer_deregistration",
        ticker="XLNX",
        cik="0000743988",
        preferred_forms=("25-NSE", "25", "15-12G", "8-K"),
        min_date="2022-02-01",
        max_date="2022-04-30",
        security_layer_note="Common stock of Xilinx, Inc.",
        verification_notes="AMD acquisition & Nasdaq delisting filing in Feb 2022.",
    ),
    SeedCase(
        case_id="TERM_CERN",
        case_type="deregistration_termination",
        role="issuer_deregistration",
        ticker="CERN",
        cik="0000804753",
        preferred_forms=("25-NSE", "25", "15-12G", "8-K"),
        min_date="2022-06-01",
        max_date="2022-08-31",
        security_layer_note="Common stock of Cerner Corporation",
        verification_notes="Oracle acquisition & Nasdaq delisting filing in Jun 2022.",
    ),
    SeedCase(
        case_id="TERM_CTXS",
        case_type="deregistration_termination",
        role="issuer_deregistration",
        ticker="CTXS",
        cik="0000877890",
        preferred_forms=("25-NSE", "25", "15-12G", "8-K"),
        min_date="2022-09-01",
        max_date="2022-11-30",
        security_layer_note="Common stock of Citrix Systems, Inc.",
        verification_notes="Take-private acquisition & Nasdaq delisting filing in Sep 2022.",
    ),
    SeedCase(
        case_id="TERM_WE",
        case_type="deregistration_termination",
        role="issuer_deregistration",
        ticker="WE",
        cik="0001813756",
        preferred_forms=("25-NSE", "25", "15-12G", "8-K"),
        min_date="2023-11-01",
        max_date="2024-01-31",
        security_layer_note="Class A common stock of WeWork Inc.",
        verification_notes="Chapter 11 restructuring & NYSE Class A common stock Form 25-NSE in Nov 2023.",
    ),
    SeedCase(
        case_id="TERM_WORK",
        case_type="deregistration_termination",
        role="issuer_deregistration",
        ticker="WORK",
        cik="0001764925",
        preferred_forms=("25-NSE", "25", "15-12G", "8-K"),
        min_date="2021-07-01",
        max_date="2021-09-30",
        security_layer_note="Class A common stock of Slack Technologies, Inc.",
        verification_notes="Salesforce acquisition & NYSE delisting filing in Jul 2021.",
    ),
    # --- 3. Legitimate Corporate Renames (Negative Controls: Same CIK!) ---
    SeedCase(
        case_id="RENAME_FB_META",
        case_type="legitimate_rename_control",
        role="same_entity_rename",
        ticker="META",
        cik="0001326801",
        preferred_forms=("10-Q", "10-K", "8-K"),
        min_date="2022-06-01",
        max_date="2022-08-31",
        security_layer_note="Class A common stock of Meta Platforms, Inc. (f/k/a FB)",
        verification_notes=(
            "Negative control: FB -> META ticker change preserved legal issuer CIK 0001326801; "
            "must NOT be flagged as cross-entity ticker reuse."
        ),
    ),
    SeedCase(
        case_id="RENAME_GPS_GAP",
        case_type="legitimate_rename_control",
        role="same_entity_rename",
        ticker="GAP",
        cik="0000039911",
        preferred_forms=("8-K", "10-Q", "10-K"),
        min_date="2024-08-01",
        max_date="2024-09-30",
        security_layer_note="Common stock of The Gap, Inc. (f/k/a GPS)",
        verification_notes=(
            "Negative control: GPS -> GAP ticker change preserved legal issuer CIK 0000039911."
        ),
    ),
    SeedCase(
        case_id="RENAME_SQ_XYZ",
        case_type="legitimate_rename_control",
        role="same_entity_rename",
        ticker="XYZ",
        cik="0001512673",
        preferred_forms=("8-K", "10-Q", "10-K"),
        min_date="2025-01-15",
        max_date="2025-02-28",
        security_layer_note="Class A common stock of Block, Inc. (f/k/a SQ)",
        verification_notes=(
            "Negative control: SQ -> XYZ ticker change preserved legal issuer CIK 0001512673."
        ),
    ),
)

CSV_FIELDS: tuple[str, ...] = (
    "case_id",
    "case_type",
    "role",
    "ticker",
    "cik",
    "entity_name",
    "sec_listed_tickers",
    "sec_former_names",
    "security_layer_note",
    "key_form",
    "accession_number",
    "filing_date",
    "acceptance_datetime_utc",
    "exchange_last_trading_date",
    "sec_filing_url",
    "verification_notes",
)


def _fetch_json(url: str, user_agent: str, timeout: int = 20) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept-Encoding": "identity",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _iter_filings_from_block(block: dict[str, Any]) -> list[dict[str, str]]:
    forms = block.get("form", [])
    accs = block.get("accessionNumber", [])
    fdates = block.get("filingDate", [])
    adts = block.get("acceptanceDateTime", [])
    pdocs = block.get("primaryDocument", [])
    out: list[dict[str, str]] = []
    for form, acc, fdate, adt, pdoc in zip(forms, accs, fdates, adts, pdocs, strict=False):
        out.append(
            {
                "form": str(form or ""),
                "accessionNumber": str(acc or ""),
                "filingDate": str(fdate or ""),
                "acceptanceDateTime": str(adt or ""),
                "primaryDocument": str(pdoc or ""),
            }
        )
    return out


def _collect_all_filings(
    sub_json: dict[str, Any], *, user_agent: str, delay_s: float, min_date: str
) -> list[dict[str, str]]:
    recent = sub_json.get("filings", {}).get("recent", {})
    all_filings = _iter_filings_from_block(recent)

    earliest_recent = min((f["filingDate"] for f in all_filings if f["filingDate"]), default="9999-12-31")
    if earliest_recent > min_date:
        for fmeta in sub_json.get("filings", {}).get("files", []):
            fname = fmeta.get("name", "")
            f_to = str(fmeta.get("filingTo", "0000-01-01"))
            if fname and f_to >= min_date:
                time.sleep(delay_s)
                archive_url = f"https://data.sec.gov/submissions/{fname}"
                arch_json = _fetch_json(archive_url, user_agent=user_agent)
                all_filings.extend(_iter_filings_from_block(arch_json))
    return all_filings


def _select_best_filing(case: SeedCase, filings: list[dict[str, str]]) -> dict[str, str] | None:
    in_window = [
        f
        for f in filings
        if f.get("filingDate") and case.min_date <= f["filingDate"] <= case.max_date
    ]
    for target_form in case.preferred_forms:
        matches = [f for f in in_window if f["form"].upper() == target_form.upper()]
        if matches:
            matches.sort(key=lambda x: (x["filingDate"], x["acceptanceDateTime"]))
            return matches[-1] if case.pick_latest else matches[0]
    return None


def _build_sec_url(cik: str, accession: str, primary_doc: str) -> str:
    cik_int = str(int(cik))
    acc_nodash = accession.replace("-", "")
    if primary_doc:
        return f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{primary_doc}"
    return f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{accession}-index.htm"


def build_sec_evidence_dataset(
    output_csv: str | Path,
    *,
    output_parquet: str | Path | None = None,
    manifest_path: str | Path | None = None,
    cases: tuple[SeedCase, ...] = SEED_CASES,
    user_agent: str = DEFAULT_USER_AGENT,
    delay_seconds: float = 0.16,
) -> list[dict[str, str]]:
    """Fetch official SEC EDGAR submissions live and emit reproducible evidence cards."""
    rows: list[dict[str, str]] = []
    cache: dict[str, dict[str, Any]] = {}

    for case in cases:
        cik10 = case.cik.zfill(10)
        if cik10 not in cache:
            url = SEC_SUBMISSIONS_URL.format(cik10=cik10)
            cache[cik10] = _fetch_json(url, user_agent=user_agent)
            time.sleep(delay_seconds)

        sub = cache[cik10]
        entity_name = str(sub.get("name", "")).strip()
        sec_tickers = ";".join(str(t) for t in sub.get("tickers", []) if t)
        former_list = [
            f"{fn.get('name', '').strip()} ({str(fn.get('from', ''))[:10]}..{str(fn.get('to', ''))[:10]})"
            for fn in sub.get("formerNames", [])[:4]
            if fn.get("name")
        ]
        sec_former_names = " | ".join(former_list)
        filings = _collect_all_filings(
            sub, user_agent=user_agent, delay_s=delay_seconds, min_date=case.min_date
        )
        chosen = _select_best_filing(case, filings)
        if chosen is None:
            raise RuntimeError(
                f"No matching SEC filing found for {case.case_id} ({case.ticker}, CIK={cik10}) "
                f"in forms={case.preferred_forms} dates={case.min_date}..{case.max_date}"
            )

        rows.append(
            {
                "case_id": case.case_id,
                "case_type": case.case_type,
                "role": case.role,
                "ticker": case.ticker.upper(),
                "cik": cik10,
                "entity_name": entity_name,
                "sec_listed_tickers": sec_tickers,
                "sec_former_names": sec_former_names,
                "security_layer_note": case.security_layer_note,
                "key_form": chosen["form"],
                "accession_number": chosen["accessionNumber"],
                "filing_date": chosen["filingDate"],
                "acceptance_datetime_utc": chosen["acceptanceDateTime"] or "unknown",
                "exchange_last_trading_date": "unknown",
                "sec_filing_url": _build_sec_url(
                    cik10, chosen["accessionNumber"], chosen["primaryDocument"]
                ),
                "verification_notes": case.verification_notes,
            }
        )

    csv_path = Path(output_csv).resolve()
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(CSV_FIELDS), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    artifacts: dict[str, dict[str, Any]] = {
        csv_path.name: {
            "bytes": csv_path.stat().st_size,
            "sha256": sha256_file(csv_path),
            "rows": len(rows),
        }
    }

    if output_parquet is not None:
        import pandas as pd

        pq_path = Path(output_parquet).resolve()
        pq_path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows).to_parquet(pq_path, index=False)
        artifacts[pq_path.name] = {
            "bytes": pq_path.stat().st_size,
            "sha256": sha256_file(pq_path),
            "rows": len(rows),
        }

    if manifest_path is not None:
        m_path = Path(manifest_path).resolve()
        m_path.parent.mkdir(parents=True, exist_ok=True)
        manifest = {
            "schema": "automorphic_sec_evidence_manifest_v1",
            "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "license": "CC BY 4.0",
            "source_authority": "U.S. SEC EDGAR Official Public Submissions API (data.sec.gov)",
            "clean_room_guarantee": (
                "Rebuilt solely from public SEC EDGAR JSON endpoints; zero third-party commercial "
                "price/exchange data included; exchange_last_trading_date explicitly marked unknown."
            ),
            "artifacts": artifacts,
        }
        m_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return rows


def verify_manifest(manifest_path: str | Path, base_dir: str | Path | None = None) -> bool:
    """Verify every artifact listed in a dataset manifest matches its SHA-256 hash."""
    mp = Path(manifest_path).resolve()
    root = Path(base_dir).resolve() if base_dir else mp.parent
    data = json.loads(mp.read_text(encoding="utf-8"))
    for name, info in data.get("artifacts", {}).items():
        fp = root / name
        if not fp.exists():
            raise FileNotFoundError(f"Manifest artifact missing: {fp}")
        actual = sha256_file(fp)
        if actual != info["sha256"]:
            raise ValueError(
                f"SHA-256 mismatch for {name}: expected {info['sha256']}, got {actual}"
            )
    return True
