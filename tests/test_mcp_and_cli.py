"""Tests for CLI fail-closed exit codes, CI gate exception, and stdio MCP server."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from automorphic_pit import PITIntegrityError, assert_pit_integrity, run_price_panel_audit
from automorphic_pit.cli import main as cli_main
from automorphic_pit.mcp_server.server import MCPServer


def test_cli_exit_codes_and_ci_gate(tmp_path: Path) -> None:
    bad_csv = tmp_path / "bad_prices.csv"
    pd.DataFrame(
        {
            "date": ["2021-01-04", "2025-10-15"],
            "ticker": ["BBBY", "BBBY"],
            "close": [20.0, 9.0],
        }
    ).to_csv(bad_csv, index=False)

    rc = cli_main(["audit-prices", str(bad_csv), "--format", "json"])
    assert rc == 1

    report = run_price_panel_audit(bad_csv)
    with pytest.raises(PITIntegrityError):
        assert_pit_integrity(report)

    missing_avail = tmp_path / "no_avail.csv"
    pd.DataFrame({"cik": ["0000320193"], "period_end": ["2024-09-28"]}).to_csv(
        missing_avail, index=False
    )
    assert cli_main(["audit-bitemporal", str(missing_avail), "--format", "json"]) == 2
    assert cli_main(["audit-bitemporal", str(missing_avail), "--allow-abstain"]) == 0
    assert cli_main(["demo"]) == 0


def test_mcp_server_protocol_and_tools(tmp_path: Path) -> None:
    srv = MCPServer()

    init_resp = srv.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "automorphic-pit"

    list_resp = srv.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    assert list_resp is not None
    tool_names = {t["name"] for t in list_resp["result"]["tools"]}
    expected_tools = {
        "audit_price_panel",
        "audit_bitemporal_table",
        "lookup_ticker_evidence",
        "list_evidence_cases",
    }
    assert expected_tools <= tool_names

    lu_resp = srv.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "lookup_ticker_evidence", "arguments": {"ticker": "BBBY"}},
        }
    )
    assert lu_resp is not None and lu_resp["result"]["isError"] is False
    payload = json.loads(lu_resp["result"]["content"][0]["text"])
    assert payload["match_count"] == 2
    ciks = {m["cik"] for m in payload["matches"]}
    assert ciks == {"0000886158", "0001130713"}

    # Audit a CSV via MCP tool
    csv_path = tmp_path / "panel.csv"
    pd.DataFrame(
        {"date": ["2021-01-04", "2025-10-15"], "ticker": ["BBBY", "BBBY"]}
    ).to_csv(csv_path, index=False)
    audit_resp = srv.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "audit_price_panel", "arguments": {"prices_path": str(csv_path)}},
        }
    )
    assert audit_resp is not None and audit_resp["result"]["isError"] is False
    audit_data = json.loads(audit_resp["result"]["content"][0]["text"])
    assert audit_data["overall_status"] == "FAIL"
