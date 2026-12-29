# SPDX-License-Identifier: Apache-2.0
"""`dx-agent-mcp` command line."""
from __future__ import annotations

import argparse
import json
import sys

from .clients import CLIENTS, client_config
from .index import KnowledgeIndex, find_root
from .policy import env_allow_exec


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="dx-agent-mcp", description="DEEPX dx-agent-dev local MCP server")
    ap.add_argument("--root", help="workspace root: DX-AllSuite, dx-runtime, or a single dx_app / "
                    "dx_stream / dx-compiler checkout (default: $DX_AGENT_ROOT, $DX_SUITE_ROOT, "
                    "or search upward from cwd)")
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("serve", help="run the stdio MCP server")
    s.add_argument("--allow-exec", action="store_true", help="enable dx_compile / dx_run_model")
    sub.add_parser("index", help="print index statistics (JSON)")
    sub.add_parser("detect", help="print the detected workspace layout (JSON)")
    c = sub.add_parser("client-config", help="print the MCP config snippet for a client")
    c.add_argument("client", choices=sorted(CLIENTS))
    c.add_argument("--allow-exec", action="store_true")
    c.add_argument("--command", default="dx-agent-mcp")
    t = sub.add_parser("call", help="call a tool locally without MCP (debug)")
    t.add_argument("tool")
    t.add_argument("json_args", nargs="?", default="{}")
    t.add_argument("--allow-exec", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "client-config":
        print(client_config(a.client, root=a.root or ".", command=a.command,
                            allow_exec=a.allow_exec)["content"], end="")
        return 0
    lay = find_root(a.root)
    root = lay.root
    if a.cmd == "detect":
        print(json.dumps(lay.describe(), indent=2))
        return 0
    if a.cmd == "index":
        print(json.dumps(KnowledgeIndex(root, layout=lay).stats(), indent=2))
        return 0
    if a.cmd == "call":
        from .local import call_tool
        print(json.dumps(call_tool(root, a.tool, json.loads(a.json_args),
                                   allow_exec=a.allow_exec or env_allow_exec(), layout=lay),
                         indent=2, ensure_ascii=False))
        return 0
    if a.cmd in (None, "serve"):
        try:
            from .server import serve
        except ImportError as e:  # pragma: no cover
            sys.stderr.write("dx-agent-mcp needs the MCP SDK: pip install 'mcp>=1.2' (Python>=3.10)\n%s\n" % e)
            return 2
        serve(root, allow_exec=getattr(a, "allow_exec", False) or env_allow_exec(), layout=lay)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
