# SPDX-License-Identifier: Apache-2.0
"""Client configuration snippets for the 5 supported agent tools."""
from __future__ import annotations

import json
from typing import Dict, List

CLIENTS = {
    "claude": ".mcp.json",
    "cursor": ".cursor/mcp.json",
    "copilot": ".vscode/mcp.json",
    "opencode": "opencode.json",
    "codex": "~/.codex/config.toml",
}


def _args(allow_exec: bool) -> List[str]:
    a = ["serve"]
    if allow_exec:
        a.append("--allow-exec")
    return a


def client_config(client: str, root: str = ".", command: str = "dx-agent-mcp",
                  allow_exec: bool = False) -> Dict[str, str]:
    client = client.lower()
    if client not in CLIENTS:
        raise ValueError("client must be one of %s" % ", ".join(CLIENTS))
    args = _args(allow_exec)
    # DX_AGENT_ROOT accepts suite / dx-runtime / single-repo roots (DX_SUITE_ROOT still honored).
    env = {"DX_AGENT_ROOT": root}
    if client == "claude":
        body = json.dumps({"mcpServers": {"dx-agent": {"command": command, "args": args, "env": env}}}, indent=2)
    elif client == "cursor":
        body = json.dumps({"mcpServers": {"dx-agent": {"command": command, "args": args, "env": env}}}, indent=2)
    elif client == "copilot":
        body = json.dumps({"servers": {"dx-agent": {"type": "stdio", "command": command,
                                                    "args": args, "env": env}}}, indent=2)
    elif client == "opencode":
        body = json.dumps({"$schema": "https://opencode.ai/config.json",
                           "mcp": {"dx-agent": {"type": "local", "command": [command] + args,
                                                "enabled": True, "environment": env}}}, indent=2)
    else:
        body = ('[mcp_servers.dx-agent]\ncommand = "%s"\nargs = [%s]\nenv = { DX_AGENT_ROOT = "%s" }\n'
                % (command, ", ".join('"%s"' % a for a in args), root))
    return {"client": client, "file": CLIENTS[client], "content": body + ("" if body.endswith("\n") else "\n")}
