# SPDX-License-Identifier: Apache-2.0
"""MCP protocol tests (in-memory client + a real stdio subprocess). Skipped when the
`mcp` SDK is not installed (e.g. the Python 3.8 GHES runner)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

mcp = pytest.importorskip("mcp")
anyio = pytest.importorskip("anyio")

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402
from mcp.shared.memory import create_connected_server_and_client_session  # noqa: E402

from dx_agent_mcp.server import build_server  # noqa: E402

EXPECTED = {"dx_kb_search", "dx_skill_get", "dx_model_resolve", "dx_version_check",
            "dx_device_status", "dx_session_create", "dx_session_list", "dx_validate",
            "dx_compile", "dx_run_model", "dx_server_info"}


def _payload(res):
    if getattr(res, "structuredContent", None):
        sc = res.structuredContent
        return sc.get("result", sc)
    return json.loads(res.content[0].text)


def test_inmemory_tools_resources_prompts(mini_suite):
    srv = build_server(mini_suite)

    async def go():
        async with create_connected_server_and_client_session(srv._mcp_server) as c:
            tools = {t.name for t in (await c.list_tools()).tools}
            assert EXPECTED <= tools
            r = _payload(await c.call_tool("dx_model_resolve", {"name": "yolov8n"}))
            assert r["results"][0]["dxnn_file"] == "yolov8-n_640x640.dxnn"
            r = _payload(await c.call_tool("dx_compile", {"onnx_path": "a.onnx",
                         "session_dir": "dx-compiler/dx-agent-dev/20261106-070000_claude_x"}))
            assert r["error"] == "policy"
            r = _payload(await c.call_tool("dx_session_create", {"agent": "claude",
                         "coding_model": "opus46", "target_model": "yolov8n", "task": "det"}))
            assert r["created"][0]["repo"] == "dx_app"
            idx = await c.read_resource("deepx://index")
            assert "deepx://compiler/skills/dx-agent-compiler-compile/SKILL.md" in idx.contents[0].text
            doc = await c.read_resource("deepx://compiler/skills/dx-agent-compiler-compile/SKILL.md")
            assert "calibration_num" in doc.contents[0].text
            prompts = {p.name for p in (await c.list_prompts()).prompts}
            assert "dx-skill-router" in prompts
            pr = await c.get_prompt("dx-skill-router", {"task": "hello"})
            assert "Use skills." in pr.messages[0].content.text
    anyio.run(go)


def test_stdio_subprocess(mini_suite):
    src = str(Path(__file__).resolve().parents[2] / "src")
    params = StdioServerParameters(command=sys.executable, args=["-m", "dx_agent_mcp", "--root",
                                   str(mini_suite), "serve"],
                                   env={**os.environ, "PYTHONPATH": src})

    async def go():
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as c:
                init = await c.initialize()
                assert init.serverInfo.name == "dx-agent"
                info = _payload(await c.call_tool("dx_server_info", {}))
                assert info["policy"]["allow_exec"] is False
                res = _payload(await c.call_tool("dx_kb_search", {"query": "calibration_num"}))
                assert res["results"][0]["repo"] == "compiler"
    anyio.run(go)
