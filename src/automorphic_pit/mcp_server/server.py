"""Stdlib JSON-RPC 2.0 read-only MCP server for Automorphic PIT.

Allows AI coding and research agents (Claude Code, Codex CLI, Cursor, etc.) to
run deterministic, fail-closed PIT and identity-clash audits locally.

Honest boundary:
  - The MCP transport uses Python stdlib only (package runtime depends on pandas).
  - The server makes no outbound network calls itself, but returns structured audit JSON
    to the connected AI client/host (which may transmit tool outputs to a remote LLM).
  - Violation evidence is redacted by default; validate workflows on public/synthetic
    fixtures before pointing an external LLM host at proprietary local tables.
  - Cannot prevent look-ahead leakage originating from an LLM's own pretraining memory.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from automorphic_pit.auditor.ci_gate import (
    load_bundled_evidence,
    run_bitemporal_audit,
    run_price_panel_audit,
)
from automorphic_pit.schema import normalize_ticker

SERVER_NAME = "automorphic-pit"
SERVER_VERSION = "0.1.1"
PROTOCOL_VERSION = "2024-11-05"

TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "audit_price_panel",
        "description": (
            "Run fail-closed US equity identity-clash (ticker reuse vs. legitimate rename) "
            "and survivorship bias audits on a local CSV or Parquet price panel. Read-only."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prices_path": {
                    "type": "string",
                    "description": "Local path to CSV/Parquet table with ticker and date columns.",
                },
                "entity_map_path": {
                    "type": "string",
                    "description": (
                        "Optional local path to entity validity map "
                        "(ticker, cik, effective_start, effective_end)."
                    ),
                },
                "reference_universe_path": {
                    "type": "string",
                    "description": "Optional local path to PIT reference universe (as_of_date, ticker).",
                },
                "ticker_col": {"type": "string", "default": "ticker"},
                "date_col": {"type": "string", "default": "date"},
                "entity_col": {"type": "string", "default": "cik"},
                "grace_days": {"type": "integer", "default": 30},
            },
            "required": ["prices_path"],
        },
    },
    {
        "name": "audit_bitemporal_table",
        "description": (
            "Audit a local CSV/Parquet fundamental or event table for missing available_at, "
            "retroactive availability, look-ahead leakage, EDGAR propagation-lag violations, "
            "and unversioned restatement collisions. Read-only."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "table_path": {
                    "type": "string",
                    "description": "Local path to CSV/Parquet bi-temporal table.",
                },
                "entity_col": {"type": "string", "default": "cik"},
                "period_end_col": {"type": "string", "default": "period_end"},
                "available_at_col": {"type": "string", "default": "available_at"},
                "signal_time_col": {"type": "string", "default": "signal_time"},
                "filing_accepted_col": {"type": "string", "default": "filing_accepted_at"},
                "propagation_lag_minutes": {"type": "integer", "default": 5},
            },
            "required": ["table_path"],
        },
    },
    {
        "name": "lookup_ticker_evidence",
        "description": (
            "Query the bundled clean-room SEC EDGAR evidence registry for a US ticker "
            "(returns verified CIKs, Form 25/15/8-K accession numbers, and reuse/rename classification)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "US ticker symbol, e.g. BBBY, DELL, ARM, META."}
            },
            "required": ["ticker"],
        },
    },
    {
        "name": "list_evidence_cases",
        "description": (
            "List curated clean-room SEC EDGAR evidence cases bundled in automorphic-pit, "
            "optionally filtered by case_type (ticker_reuse_clash, "
            "deregistration_termination, legitimate_rename_control)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "case_type": {
                    "type": "string",
                    "enum": [
                        "ticker_reuse_clash",
                        "deregistration_termination",
                        "legitimate_rename_control",
                    ],
                }
            },
        },
    },
]


class MCPServer:
    """Stateless JSON-RPC 2.0 handler for read-only Automorphic PIT tools."""

    def _tool_audit_price_panel(self, args: dict[str, Any]) -> dict[str, Any]:
        report = run_price_panel_audit(
            args["prices_path"],
            entity_map=args.get("entity_map_path"),
            reference_universe=args.get("reference_universe_path"),
            ticker_col=args.get("ticker_col", "ticker"),
            date_col=args.get("date_col", "date"),
            entity_col=args.get("entity_col", "cik"),
            grace_days=int(args.get("grace_days", 30)),
        )
        return report.to_dict()

    def _tool_audit_bitemporal_table(self, args: dict[str, Any]) -> dict[str, Any]:
        report = run_bitemporal_audit(
            args["table_path"],
            entity_col=args.get("entity_col", "cik"),
            period_end_col=args.get("period_end_col", "period_end"),
            available_at_col=args.get("available_at_col", "available_at"),
            signal_time_col=args.get("signal_time_col", "signal_time"),
            filing_accepted_col=args.get("filing_accepted_col", "filing_accepted_at"),
            propagation_lag_minutes=int(args.get("propagation_lag_minutes", 5)),
        )
        return report.to_dict()

    def _tool_lookup_ticker_evidence(self, args: dict[str, Any]) -> dict[str, Any]:
        target = normalize_ticker(args["ticker"])
        df, digest = load_bundled_evidence()
        if df.empty:
            return {"ticker": target, "matches": [], "note": "Bundled SEC evidence table is empty."}
        matched = df[df["ticker"].map(normalize_ticker) == target]
        return {
            "ticker": target,
            "evidence_sha256": digest,
            "match_count": len(matched),
            "matches": matched.fillna("").to_dict(orient="records"),
        }

    def _tool_list_evidence_cases(self, args: dict[str, Any]) -> dict[str, Any]:
        df, digest = load_bundled_evidence()
        if df.empty:
            return {"case_count": 0, "cases": []}
        case_type = args.get("case_type")
        if case_type:
            df = df[df["case_type"] == case_type]
        return {
            "evidence_sha256": digest,
            "case_count": len(df),
            "cases": df.fillna("").to_dict(orient="records"),
        }

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        dispatch = {
            "audit_price_panel": self._tool_audit_price_panel,
            "audit_bitemporal_table": self._tool_audit_bitemporal_table,
            "lookup_ticker_evidence": self._tool_lookup_ticker_evidence,
            "list_evidence_cases": self._tool_list_evidence_cases,
        }
        if name not in dispatch:
            raise ValueError(f"Unknown MCP tool: {name!r}")
        return dispatch[name](arguments or {})

    def handle_request(self, req: dict[str, Any]) -> dict[str, Any] | None:
        method = req.get("method")
        req_id = req.get("id")
        params = req.get("params") or {}

        # Notifications carry no id and expect no response
        if req_id is None and method in {"notifications/initialized", "notifications/cancelled"}:
            return None

        try:
            if method == "initialize":
                result = {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS_SPEC}
            elif method == "tools/call":
                tool_name = params.get("name", "")
                tool_args = params.get("arguments") or {}
                payload = self.call_tool(tool_name, tool_args)
                result = {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(payload, ensure_ascii=False, indent=2),
                        }
                    ],
                    "isError": False,
                }
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }
            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except Exception as exc:
            if method == "tools/call":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"ERROR: {exc}"}],
                        "isError": True,
                    },
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32603, "message": str(exc)},
            }


def serve_stdio() -> None:
    """Run newline-delimited JSON-RPC 2.0 MCP server over stdin/stdout."""
    server = MCPServer()
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue

        resp = server.handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
