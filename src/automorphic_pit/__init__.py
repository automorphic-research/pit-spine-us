"""Automorphic PIT: fail-closed US equity point-in-time and identity integrity auditor."""

from automorphic_pit.auditor.bitemporal import audit_bitemporal
from automorphic_pit.auditor.ci_gate import (
    PITIntegrityError,
    assert_pit_integrity,
    run_bitemporal_audit,
    run_price_panel_audit,
)
from automorphic_pit.auditor.identity_clash import audit_identity_clash
from automorphic_pit.auditor.survivorship import audit_survivorship
from automorphic_pit.schema import AuditReport, AuditSeverity, Finding

__version__ = "0.1.1"

__all__ = [
    "AuditReport",
    "AuditSeverity",
    "Finding",
    "PITIntegrityError",
    "assert_pit_integrity",
    "audit_bitemporal",
    "audit_identity_clash",
    "audit_survivorship",
    "run_bitemporal_audit",
    "run_price_panel_audit",
    "__version__",
]
