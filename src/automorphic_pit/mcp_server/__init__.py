"""Zero-dependency read-only Model Context Protocol (MCP) stdio server."""

from automorphic_pit.mcp_server.server import MCPServer, serve_stdio

__all__ = ["MCPServer", "serve_stdio"]
