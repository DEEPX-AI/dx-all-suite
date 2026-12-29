#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""End-to-end smoke test of the dx-agent-mcp stdio server against a real DX-AllSuite
checkout, through the official MCP client (same path an IDE agent uses).

    python .deepx/tools/scripts/dx_agent_mcp_smoke.py [--root .] [--keep]
    python .deepx/tools/scripts/dx_agent_mcp_smoke.py --exec ONNX:CONFIG [--exec ...]

Prints one PASS/FAIL/SKIP line per check and exits non-zero on any FAIL.
Sessions it creates are removed afterwards unless --keep is given.

--exec (real device): restarts the server with --allow-exec and, per model, runs
dx_session_create -> dx_compile -> dx_run_model -> dx_validate. Needs `dxcom` and
`run_model` on PATH and a READY DX-M1; otherwise those checks are SKIP, not FAIL.
ONNX / CONFIG are paths relative to --root (e.g. the official samples from
dx-compiler/example/1-download_sample_models.sh)."""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SRC = Path(__file__).resolve().parents[1] / "src"


def payload(res):
    sc = getattr(res, "structuredContent", None)
    if sc:
        return sc.get("result", sc)
    return json.loads(res.content[0].text)


def server_params(root: Path, allow_exec: bool = False) -> StdioServerParameters:
    env = dict(os.environ, PYTHONPATH=str(SRC) + os.pathsep + os.environ.get("PYTHONPATH", ""))
    args = ["-m", "dx_agent_mcp", "--root", str(root), "serve"] + (["--allow-exec"] if allow_exec else [])
    return StdioServerParameters(command=sys.executable, args=args, env=env)


async def exec_checks(root: Path, specs, rec, created) -> None:
    """Real-device path: compile each ONNX with DX-COM and benchmark it with DX-RT."""
    missing = [t for t in ("dxcom", "run_model") if not shutil.which(t)]
    async with stdio_client(server_params(root, allow_exec=True)) as (r, w):
        async with ClientSession(r, w) as c:
            await c.initialize()
            pol = payload(await c.call_tool("dx_server_info", {}))["policy"]
            rec("exec: --allow-exec", "PASS" if pol["allow_exec"] else "FAIL")
            dev = payload(await c.call_tool("dx_device_status", {}))["state"]
            if missing or dev != "READY":
                rec("exec: prerequisites", "SKIP", "missing=%s device=%s" % (missing, dev))
                return
            for spec in specs:
                onnx, cfg = spec.split(":", 1)
                name = Path(onnx).stem.lower().replace("_", "-")
                sc = payload(await c.call_tool("dx_session_create", {
                    "agent": "claude", "coding_model": "smoke", "target_model": name,
                    "task": "mcp-exec", "repo": "compiler"}))
                sd = sc["created"][0]["path"]
                created.append(sd)
                cp = payload(await c.call_tool("dx_compile", {"onnx_path": onnx, "session_dir": sd,
                                                              "config_path": cfg}))
                ok = cp.get("state") == "OK"
                rec("exec: dx_compile %s" % name, "PASS" if ok else "FAIL",
                    ", ".join(cp.get("dxnn") or []) or cp.get("reason") or (cp.get("log_tail") or "")[-300:])
                if not ok:
                    continue
                rm = payload(await c.call_tool("dx_run_model", {"dxnn_path": cp["dxnn"][0], "seconds": 5,
                                                                "session_dir": sd}))
                rec("exec: dx_run_model %s" % name, "PASS" if rm.get("state") == "OK" and rm.get("fps") else "FAIL",
                    "fps=%s latency=%s npu=%s" % (rm.get("fps"), rm.get("latency"), rm.get("npu_time"))
                    if rm.get("fps") else "%s | %s" % (rm.get("error") or rm.get("state"), rm.get("hint", "")))
                val = payload(await c.call_tool("dx_validate", {"session_path": sd}))
                rec("exec: dx_validate %s" % name, "PASS" if val.get("errors") == 0 else "FAIL",
                    "verdict=%s errors=%s warnings=%s" % (val.get("verdict"), val.get("errors"), val.get("warnings")))


async def main(root: Path, keep: bool, exec_specs=()) -> int:
    params = server_params(root)
    results = []

    def rec(name, state, detail=""):
        results.append((name, state))
        print("%-5s %-28s %s" % (state, name, detail))

    created = []
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as c:
            init = await c.initialize()
            rec("initialize", "PASS", "%s %s" % (init.serverInfo.name, init.protocolVersion))
            tools = {t.name for t in (await c.list_tools()).tools}
            rec("tools/list", "PASS" if len(tools) >= 11 else "FAIL", "%d tools" % len(tools))
            res = (await c.list_resources()).resources
            rec("resources/list", "PASS" if len(res) > 50 else "FAIL", "%d resources" % len(res))
            pr = (await c.list_prompts()).prompts
            rec("prompts/list", "PASS" if pr else "FAIL", ",".join(p.name for p in pr))

            info = payload(await c.call_tool("dx_server_info", {}))
            repos = sorted(info["index"]["repos"])
            rec("dx_server_info", "PASS" if len(repos) == 5 else "FAIL", "repos=%s" % repos)

            k = payload(await c.call_tool("dx_kb_search", {"query": "model_registry postprocessor", "limit": 3}))
            top = k["results"][0] if k["results"] else {}
            rec("dx_kb_search", "PASS" if top.get("repo") == "dx_app" else "FAIL",
                "%s:%s" % (top.get("repo"), top.get("file")))

            s = payload(await c.call_tool("dx_skill_get", {"name": "dx-agent-compiler-compile"}))
            rec("dx_skill_get", "PASS" if s.get("found") and s.get("repo") == "compiler" else "FAIL",
                "%s (%d chars)" % (s.get("path"), len(s.get("content", ""))))

            m = payload(await c.call_tool("dx_model_resolve", {"name": "yolov8n"}))
            mz = (m["results"][0].get("modelzoo") or {}) if m["results"] else {}
            rec("dx_model_resolve", "PASS" if mz.get("dxnn_url") else "FAIL", mz.get("dxnn_url", ""))

            v = payload(await c.call_tool("dx_version_check", {}))
            rec("dx_version_check", "PASS" if v["verdict"] in ("OK", "MISMATCH") else "FAIL",
                "%s vs %s (%d components)" % (v["verdict"], (v.get("best_match") or {}).get("release_date"),
                                               len(v["checks"])))

            d = payload(await c.call_tool("dx_device_status", {}))
            rec("dx_device_status", "PASS" if d["state"] == "READY" else "SKIP", d["state"])

            sc = payload(await c.call_tool("dx_session_create", {
                "agent": "claude", "coding_model": "opus46", "target_model": "yolov8n",
                "task": "mcp-smoke", "cross_project": True}))
            ok = "created" in sc and len(sc["created"]) == 2
            created = [x["path"] for x in sc.get("created", [])]
            rec("dx_session_create", "PASS" if ok else "FAIL", ", ".join(created) or str(sc))

            if created:
                val = payload(await c.call_tool("dx_validate", {"session_path": created[1]}))
                rec("dx_validate", "PASS" if val["verdict"] in ("PASS", "FAIL") and val["checks"] else "FAIL",
                    "verdict=%s errors=%d warnings=%d delegated=%d" % (
                        val["verdict"], val["errors"], val["warnings"], len(val["delegated"])))

            ce = payload(await c.call_tool("dx_compile", {"onnx_path": "x.onnx",
                                                          "session_dir": created[0] if created else "x"}))
            rec("dx_compile (default OFF)", "PASS" if ce.get("error") == "policy" else "FAIL", ce.get("message", "")[:60])
            re_ = payload(await c.call_tool("dx_run_model", {"dxnn_path": "x.dxnn"}))
            rec("dx_run_model (default OFF)", "PASS" if re_.get("error") == "policy" else "FAIL")
            esc = payload(await c.call_tool("dx_validate", {"session_path": "../../etc"}))
            rec("path escape blocked", "PASS" if esc.get("error") == "policy" else "FAIL")

    if exec_specs:
        await exec_checks(root, exec_specs, rec, created)

    if not keep:
        for p in created:
            shutil.rmtree(str(root / p), ignore_errors=True)
    fails = [n for n, s in results if s == "FAIL"]
    print("\nPASS=%d FAIL=%d SKIP=%d" % (sum(s == "PASS" for _, s in results), len(fails),
                                        sum(s == "SKIP" for _, s in results)))
    return 1 if fails else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--exec", dest="exec_specs", action="append", default=[], metavar="ONNX:CONFIG",
                    help="real-device compile + run_model for this model (repeatable)")
    a = ap.parse_args()
    sys.exit(anyio.run(main, Path(a.root).resolve(), a.keep, a.exec_specs))
