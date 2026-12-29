# SPDX-License-Identifier: Apache-2.0
"""dx-agent-mcp — local stdio MCP server exposing the DEEPX `.deepx/` knowledge base
and dx-agent-dev verification tools to any MCP client (Claude Code, Copilot,
Cursor, OpenCode, Codex).

Core modules (index, policy, tools/*) are pure-stdlib + PyYAML and importable on
Python 3.8. Only `server.py` needs the `mcp` SDK (Python >= 3.10).
"""
__version__ = "0.1.0"
