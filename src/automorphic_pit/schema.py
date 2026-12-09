"""Core schemas, fail-closed verdicts, and deterministic table loaders."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

import pandas as pd


class AuditSeverity(str, Enum):
    """Fail-closed severity levels for quantitative data audits."""

    PASS = "PASS"
    WARN = "WARN"
    ABSTAIN = "ABSTAIN"
    FAIL = "FAIL"


_SEVERITY_RANK: dict[AuditSeverity, int] = {
    AuditSeverity.PASS: 0,
    AuditSeverity.WARN: 1,
    AuditSeverity.ABSTAIN: 2,
    AuditSeverity.FAIL: 3,
}


@dataclass(frozen=True)
class Finding:
    """Single structured audit finding with explicit provenance and conflict intervals."""

    check: str
    severity: AuditSeverity
    code: str
    message: str
    ticker: str | None = None
    entity_ids: tuple[str, ...] = ()
    conflict_start: str | None = None
    conflict_end: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["severity"] = self.severity.value
        d["entity_ids"] = list(self.entity_ids)
        return d


@dataclass
class AuditReport:
    """Deterministic, serializable PIT & identity audit report."""

    audit_type: str
    overall_status: AuditSeverity
    findings: list[Finding]
    metadata: dict[str, Any] = field(default_factory=dict)
    input_fingerprints: dict[str, str] = field(default_factory=dict)
    schema_version: str = "automorphic_pit_audit_v1"
    created_utc: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    @property
    def counts(self) -> dict[str, int]:
        out = {s.value: 0 for s in AuditSeverity}
        for f in self.findings:
            out[f.severity.value] += 1
        return out

    def exit_code(self, *, fail_on_abstain: bool = True) -> int:
        if self.overall_status == AuditSeverity.FAIL:
            return 1
        if self.overall_status == AuditSeverity.ABSTAIN and fail_on_abstain:
            return 2
        return 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "audit_type": self.audit_type,
            "created_utc": self.created_utc,
            "overall_status": self.overall_status.value,
            "counts": self.counts,
            "input_fingerprints": self.input_fingerprints,
            "metadata": self.metadata,
            "findings": [f.to_dict() for f in self.findings],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    def to_markdown(self) -> str:
        lines = [
            f"# Automorphic PIT Audit Report (`{self.audit_type}`)",
            "",
            f"- **Overall Verdict**: `{self.overall_status.value}`",
            f"- **Counts**: `FAIL={self.counts['FAIL']}`, `ABSTAIN={self.counts['ABSTAIN']}`, "
            f"`WARN={self.counts['WARN']}`, `PASS={self.counts['PASS']}`",
            f"- **Created (UTC)**: `{self.created_utc}`",
        ]
        if self.input_fingerprints:
            fp_str = ", ".join(f"`{k}`=`{v[:16]}...`" for k, v in self.input_fingerprints.items())
            lines.append(f"- **Input SHA-256**: {fp_str}")
        if self.metadata:
            lines.append("")
            lines.append("## Summary Metadata")
            for k, v in self.metadata.items():
                lines.append(f"- **{k}**: `{v}`")
        lines.append("")
        lines.append("## Findings")
        if not self.findings:
            lines.append("_No findings emitted._")
        else:
            lines.append("| Severity | Check | Code | Ticker | Entities | Conflict Window | Message |")
            lines.append("|---|---|---|---|---|---|---|")
            for f in self.findings:
                ents = ", ".join(f.entity_ids) if f.entity_ids else "-"
                win = (
                    f"{f.conflict_start or '?'} → {f.conflict_end or '?'}"
                    if (f.conflict_start or f.conflict_end)
                    else "-"
                )
                msg = f.message.replace("|", "\\|")
                lines.append(
                    f"| `{f.severity.value}` | `{f.check}` | `{f.code}` | "
                    f"`{f.ticker or '-'}` | `{ents}` | `{win}` | {msg} |"
                )
        return "\n".join(lines) + "\n"


def worst_severity(findings: list[Finding]) -> AuditSeverity:
    if not findings:
        return AuditSeverity.PASS
    return max((f.severity for f in findings), key=lambda s: _SEVERITY_RANK[s])


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_dataframe(df: pd.DataFrame) -> str:
    """Deterministic SHA-256 fingerprint of an in-memory DataFrame."""
    h = hashlib.sha256()
    h.update(",".join(map(str, df.columns)).encode("utf-8"))
    h.update(b"\n")
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    h.update(csv_bytes)
    return h.hexdigest()


def load_table(path: str | Path) -> tuple[pd.DataFrame, str]:
    """Load CSV or Parquet table and return (DataFrame, file_sha256)."""
    p = Path(path).resolve()
    if not p.exists():
        raise FileNotFoundError(f"Input table not found: {p}")
    digest = sha256_file(p)
    suffix = p.suffix.lower()
    if suffix == ".csv":
        df = pd.read_csv(p, dtype=str, keep_default_na=True)
    elif suffix in {".parquet", ".pq"}:
        df = pd.read_parquet(p)
    else:
        raise ValueError(f"Unsupported table format {suffix!r}; expected .csv or .parquet")
    return df, digest


def normalize_cik(value: Any) -> str:
    """Normalize CIK values to 10-digit zero-padded string when numeric."""
    if value is None or pd.isna(value):
        return ""
    s = str(value).strip()
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    if s.isdigit():
        return s.zfill(10)
    return s


def normalize_ticker(value: Any) -> str:
    if value is None or pd.isna(value):
        return ""
    return str(value).strip().upper()
