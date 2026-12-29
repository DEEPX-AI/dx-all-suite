# SPDX-License-Identifier: Apache-2.0
"""Unit tests for the MCP-independent core (runs on Python 3.8+)."""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

import pytest

from dx_agent_mcp.clients import CLIENTS, client_config
from dx_agent_mcp.index import KnowledgeIndex, find_suite_root, parse_frontmatter
from dx_agent_mcp.policy import Policy, PolicyError
from dx_agent_mcp.tools import compile as comp
from dx_agent_mcp.tools import env, kb, model, run, session, validate

KST = dt.timezone(dt.timedelta(hours=9))
NOW = dt.datetime(2026, 11, 6, 7, 0, 0, tzinfo=KST)


def test_frontmatter():
    assert parse_frontmatter("---\nname: a\ndescription: b c\n---\nx") == {"name": "a", "description": "b c"}
    assert parse_frontmatter("no front") == {}


def test_find_root_from_subdir(mini_suite, monkeypatch):
    monkeypatch.delenv("DX_SUITE_ROOT", raising=False)
    assert find_suite_root(mini_suite / "dx-runtime/dx_app") == mini_suite.resolve()


def test_find_root_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("DX_SUITE_ROOT", raising=False)
    with pytest.raises(FileNotFoundError):
        find_suite_root(tmp_path)


def test_index_crosses_submodule_boundary(mini_suite):
    idx = KnowledgeIndex(mini_suite)
    assert set(idx.repo_names()) == {"suite", "compiler", "dx_app"}
    assert "dx-agent-compiler-compile" in idx.skills


def test_kb_search_and_fallback(mini_suite):
    idx = KnowledgeIndex(mini_suite)
    r = kb.kb_search(idx, "calibration_num")
    assert r["match"] == "all-terms" and r["results"][0]["repo"] == "compiler"
    assert r["results"][0]["heading"] == "Config"
    r = kb.kb_search(idx, "yolov8 nonexistentword")
    assert r["match"] == "any-term" and r["results"]
    assert kb.kb_search(idx, "  ")["results"] == []
    assert kb.kb_search(idx, "yolov8", repo="compiler")["results"] == []


def test_code_fence_not_a_heading(mini_suite):
    idx = KnowledgeIndex(mini_suite)
    d = idx.skills["dx-agent-compiler-compile"][0]
    assert "not a heading" not in [s["heading"] for s in d.sections()]


def test_skill_get_and_routing(mini_suite):
    idx = KnowledgeIndex(mini_suite)
    r = kb.skill_get(idx, "dx-agent-compiler-compile")
    assert r["found"] and r["repo"] == "compiler" and "calibration_num" in r["content"]
    r = kb.skill_get(idx, "compile onnx")
    assert not r["found"] and "dx-agent-compiler-compile" in r["suggestions"]
    assert kb.skill_list(idx)["count"] == 2


def test_model_resolve(mini_suite):
    r = model.model_resolve(mini_suite, "YOLOv8n")
    assert r["match"] == "exact"
    m = r["results"][0]
    assert m["dxnn_file"] == "yolov8-n_640x640.dxnn"
    assert m["modelzoo"]["dxnn_url"].endswith("yolov8-n_640x640.dxnn")
    assert m["local_paths"] == [] and m["download_hint"]
    assert model.model_resolve(mini_suite, "yolov8").get("match") == "prefix"
    assert model.model_resolve(mini_suite, "yolov8m_x")["match"] in ("fuzzy", "none")
    assert model.model_resolve(mini_suite, "zzzz")["count"] == 0


def test_model_local_path(mini_suite):
    d = mini_suite / "dx-runtime/dx_app/assets/models"
    d.mkdir(parents=True)
    (d / "yolov8-n_640x640.dxnn").write_bytes(b"x")
    m = model.model_resolve(mini_suite, "yolov8n")["results"][0]
    assert m["local_paths"] == ["dx-runtime/dx_app/assets/models/yolov8-n_640x640.dxnn"]


def test_version_matrix_parse_and_mismatch(mini_suite):
    rows = env.parse_matrix((mini_suite / env.MATRIX_DOC).read_text())
    assert [r["release_date"] for r in rows] == ["2026-10-23", "2026-09-03"]
    assert rows[0]["DX-RT"] == "v3.5.0" and rows[0]["DX-TRON"] == "—"
    r = env.version_check(mini_suite, probe_cli=False)
    assert r["verdict"] == "MISMATCH"   # suite 2.5.0 but DX-RT 3.4.2
    states = {c["component"]: c["state"] for c in r["checks"]}
    assert "MISMATCH" in states.values()


def test_version_reported(mini_suite):
    (mini_suite / "dx-runtime/dx_rt/release.ver").write_text("v3.5.0\n")
    r = env.version_check(mini_suite, installed={"DX-RT": "v3.5.0"}, probe_cli=False)
    assert r["verdict"] == "OK" and r["best_match"]["release_date"] == "2026-10-23"


def test_device_status_shape():
    r = env.device_status()
    assert r["state"] in ("READY", "NO_DEVICE", "NO_CLI")


def test_policy_paths(mini_suite, tmp_path):
    p = Policy(mini_suite)
    with pytest.raises(PolicyError):
        p.resolve_inside("../../etc/passwd")
    with pytest.raises(PolicyError):
        p.require_session_dir("dx-runtime/dx_app/src/x")
    with pytest.raises(PolicyError):
        p.require_session_dir("dx-runtime/dx_app/dx-agent-dev/not-a-session")
    ok = p.require_session_dir("dx-runtime/dx_app/dx-agent-dev/20261106-070000_claude_x/out")
    assert ok.name == "out"
    # symlink escape
    link = mini_suite / "dx-runtime/dx_app/dx-agent-dev"
    link.mkdir(parents=True, exist_ok=True)
    (link / "20261106-070000_claude_evil").symlink_to(tmp_path)
    with pytest.raises(PolicyError):
        p.require_session_dir("dx-runtime/dx_app/dx-agent-dev/20261106-070000_claude_evil")


def test_session_create_single_and_cross(mini_suite):
    p = Policy(mini_suite)
    r = session.session_create(p, "claude", "opus46", "yolov8n", "detection", now=NOW)
    sid = "20261106-070000_claude_opus46_yolov8n_detection"
    assert r["created"][0]["path"] == "dx-runtime/dx_app/dx-agent-dev/" + sid
    meta = json.loads((mini_suite / r["created"][0]["path"] / "session.json").read_text())
    assert meta["created_at"].endswith("+09:00") and meta["agent"] == "claude"
    with pytest.raises(PolicyError):  # same second, same id
        session.session_create(p, "claude", "opus46", "yolov8n", "detection", now=NOW)
    with pytest.raises(PolicyError):
        session.session_create(p, "chatgpt", "x", "y", "z", now=NOW)
    r = session.session_create(p, "codex", "gpt55", "yolo26n", "suite", cross_project=True, now=NOW)
    assert [c["repo"] for c in r["created"]] == ["compiler", "dx_app"]
    inf = json.loads((mini_suite / r["created"][1]["path"] / "session.json").read_text())
    assert inf["compiler_session"] == r["created"][0]["path"]
    assert session.session_list(p)["count"] == 3


def test_validate_session(mini_suite):
    p = Policy(mini_suite)
    r = session.session_create(p, "cursor", "sonnet46", "yolov8n", "det", now=NOW)
    path = r["created"][0]["path"]
    v = validate.validate_session(p, path)
    assert v["verdict"] == "PASS" and v["warnings"] >= 1   # setup.sh etc. missing -> warning
    v = validate.validate_session(p, path, strict=True)
    assert v["verdict"] == "FAIL"
    sj = mini_suite / path / "session.json"
    meta = json.loads(sj.read_text()); meta["created_at"] = "2026-11-06T07:00:00"; sj.write_text(json.dumps(meta))
    v = validate.validate_session(p, path)
    assert v["verdict"] == "FAIL"
    with pytest.raises(PolicyError):
        validate.validate_session(p, "dx-runtime/dx_app/src")


def test_validate_delegates_to_repo_validator(mini_suite):
    sd = mini_suite / "dx-runtime/dx_app/.deepx/scripts"
    sd.mkdir(parents=True)
    (sd / "validate_app.py").write_text(
        "import json,sys\nprint(json.dumps({'passed': True, 'target': sys.argv[1]}))\n")
    p = Policy(mini_suite)
    r = session.session_create(p, "claude", "opus46", "yolov8n", "det", now=NOW)
    v = validate.validate_session(p, r["created"][0]["path"])
    assert v["delegated"] and v["delegated"][0]["report"]["passed"] is True


def test_exec_tools_off_by_default(mini_suite):
    p = Policy(mini_suite)
    with pytest.raises(PolicyError):
        comp.compile_model(p, "a.onnx", "dx-compiler/dx-agent-dev/20261106-070000_claude_x")
    with pytest.raises(PolicyError):
        run.run_model(p, "a.dxnn")


def test_compile_dry_run_and_allowlist(mini_suite):
    p = Policy(mini_suite, allow_exec=True)
    (mini_suite / "m.onnx").write_bytes(b"x")
    sd = "dx-compiler/dx-agent-dev/20261106-070000_claude_x"
    r = comp.compile_model(p, "m.onnx", sd, input_shape=[1, 3, 640, 640], calib_dir="/data/calib", dry_run=True)
    assert r["cmd"][0] == "dxcom" and r["generated_config"]["inputs"] == {"images": [1, 3, 640, 640]}
    assert r["output_dir"] == sd + "/output"
    with pytest.raises(PolicyError):
        comp.compile_model(p, "m.onnx", sd, input_shape=[1, 3, 8, 8], calib_dir="/c",
                           extra_args=["--rm-rf"], dry_run=True)
    with pytest.raises(PolicyError):
        comp.compile_model(p, "m.onnx", "dx-compiler/src", input_shape=[1, 3, 8, 8], calib_dir="/c")


def test_compile_and_run_report_missing_tool(mini_suite, monkeypatch):
    monkeypatch.setenv("PATH", "")
    p = Policy(mini_suite, allow_exec=True)
    (mini_suite / "m.onnx").write_bytes(b"x")
    (mini_suite / "m.dxnn").write_bytes(b"x")
    r = comp.compile_model(p, "m.onnx", "dx-compiler/dx-agent-dev/20261106-070000_claude_x",
                           input_shape=[1, 3, 8, 8], calib_dir="/c")
    assert r["state"] == "NO_TOOL"
    assert run.run_model(p, "m.dxnn")["state"] == "NO_TOOL"


@pytest.mark.parametrize("client", sorted(CLIENTS))
def test_client_configs(client):
    c = client_config(client, root="/opt/dx-all-suite", allow_exec=True)
    assert "dx-agent-mcp" in c["content"] and "--allow-exec" in c["content"]
    if c["file"].endswith(".json"):
        json.loads(c["content"])


def test_real_suite_index_if_checked_out(suite_root):
    idx = KnowledgeIndex(suite_root)
    assert "suite" in idx.repos
    assert "dx-skill-router" in idx.skills
    if (suite_root / "dx-runtime/dx_app/.deepx").is_dir():
        assert "dx_app" in idx.repos
        assert kb.kb_search(idx, "model_registry postprocessor", repo="dx_app")["results"]
