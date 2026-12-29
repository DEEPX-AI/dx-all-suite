# SPDX-License-Identifier: Apache-2.0
"""Standalone / runtime layout: the server must work when only one sub-repo
(dx_app, dx_stream, dx-compiler) or dx-runtime is checked out."""
from __future__ import annotations

import datetime as dt
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from dx_agent_mcp.index import KnowledgeIndex, find_root  # noqa: E402
from dx_agent_mcp.layout import Layout, detect_layout, identify_repo  # noqa: E402
from dx_agent_mcp.local import call_tool  # noqa: E402
from dx_agent_mcp.policy import Policy, PolicyError  # noqa: E402
from dx_agent_mcp.tools import env, kb, model, session, validate  # noqa: E402

NOW = dt.datetime(2026, 11, 6, 9, 0, 0, tzinfo=dt.timezone(dt.timedelta(hours=9)))


def _skill(base: Path, name: str, desc: str) -> None:
    d = base / ".deepx/skills" / name
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text("---\nname: %s\ndescription: %s\n---\n# %s\n\n%s\n" % (name, desc, name, desc))


@pytest.fixture()
def lone_app(tmp_path: Path) -> Path:
    r = tmp_path / "work" / "dx_app"
    _skill(r, "dx-agent-app-build", "build a dx_app python app")
    (r / "config").mkdir(parents=True)
    (r / "config/model_registry.json").write_text(json.dumps([
        {"model_name": "yolov8n", "dxnn_file": "yolov8-n_640x640.dxnn", "task": "object_detection"}]))
    (r / "scripts").mkdir()
    (r / "scripts/modelzoo_manifest.json").write_text(json.dumps([
        {"name": "YoloV8N", "dxnn_url": "https://sdk.deepx.ai/x/yolov8-n_640x640.dxnn"}]))
    (r / "assets/models").mkdir(parents=True)
    (r / "assets/models/yolov8-n_640x640.dxnn").write_bytes(b"x")
    (r / "release.ver").write_text("v3.3.0\n")
    (r / "src").mkdir()
    return r


@pytest.fixture()
def lone_stream(tmp_path: Path) -> Path:
    r = tmp_path / "dx_stream"
    _skill(r, "dx-agent-stream-build-pipeline", "build a gstreamer pipeline")
    (r / "dx_stream").mkdir()          # the repo's own python package dir
    (r / "gst-dxstream-plugin").mkdir()
    (r / "model_list.json").write_text(json.dumps(
        {"version": "2_5_0", "models": ["yolov8-n_640x640.dxnn", "scrfd-500m_640x640.dxnn"]}))
    (r / "release.ver").write_text("v3.2.0\n")
    return r


@pytest.fixture()
def lone_compiler(tmp_path: Path) -> Path:
    r = tmp_path / "dx-compiler"
    _skill(r, "dx-agent-compiler-compile", "ONNX to DXNN compilation")
    (r / "compiler.properties").write_text("x=1\n")
    (r / "release.ver").write_text("v2.5.0\n")
    return r


@pytest.fixture()
def lone_runtime(tmp_path: Path, lone_app: Path) -> Path:
    r = tmp_path / "dx-runtime"
    _skill(r, "dx-agent-runtime-setup", "install dx runtime")
    (r / "dx_rt").mkdir(parents=True)
    (r / "dx_stream").mkdir()           # not checked out (empty submodule dir)
    shutil.copytree(str(lone_app), str(r / "dx_app"))
    (r / "release.ver").write_text("v2.5.0\n")
    return r


# ---- detection -------------------------------------------------------------
def test_identify_markers(lone_app, lone_stream, lone_compiler):
    assert identify_repo(lone_app) == "dx_app"
    assert identify_repo(lone_stream) == "dx_stream"
    assert identify_repo(lone_compiler) == "compiler"


def test_identify_by_dir_name(tmp_path):
    r = tmp_path / "dx-compiler"
    (r / ".deepx").mkdir(parents=True)
    assert identify_repo(r) == "compiler"


def test_detect_standalone_from_subdir(lone_app, monkeypatch):
    monkeypatch.delenv("DX_SUITE_ROOT", raising=False)
    monkeypatch.delenv("DX_AGENT_ROOT", raising=False)
    lay = detect_layout(lone_app / "src")
    assert (lay.mode, lay.primary, lay.root) == ("standalone", "dx_app", lone_app.resolve())
    assert find_root(lone_app).mode == "standalone"


def test_dx_stream_is_not_runtime(lone_stream):
    # dx_stream has a `dx_stream/` child dir; it must not be mistaken for dx-runtime
    assert detect_layout(lone_stream).mode == "standalone"


def test_detect_runtime_skips_empty_submodules(lone_runtime):
    lay = detect_layout(lone_runtime / "dx_app" / "src")
    assert lay.mode == "runtime"
    assert set(lay.repo_dirs) == {"runtime", "dx_app"}


def test_suite_still_wins(mini_suite):
    lay = detect_layout(mini_suite / "dx-runtime" / "dx_app")
    assert lay.mode == "suite" and lay.root == mini_suite.resolve()


def test_env_root_alias(lone_compiler, monkeypatch, tmp_path):
    monkeypatch.delenv("DX_SUITE_ROOT", raising=False)
    monkeypatch.setenv("DX_AGENT_ROOT", str(lone_compiler))
    assert detect_layout().primary == "compiler"


def test_no_workspace(tmp_path, monkeypatch):
    monkeypatch.delenv("DX_SUITE_ROOT", raising=False)
    monkeypatch.delenv("DX_AGENT_ROOT", raising=False)
    with pytest.raises(FileNotFoundError):
        detect_layout(tmp_path)


# ---- tools in standalone mode ------------------------------------------------
def test_index_and_kb_standalone(lone_app):
    idx = KnowledgeIndex(lone_app)
    assert idx.layout.mode == "standalone" and idx.repo_names() == ["dx_app"]
    assert kb.kb_search(idx, "build app")["results"]
    r = kb.kb_search(idx, "config", repo="compiler")
    assert r["error"] == "NOT_AVAILABLE" and "DX-AllSuite" in r["message"]


def test_model_resolve_standalone_app(lone_app):
    r = model.model_resolve(lone_app, "YOLOv8n")
    assert r["count"] == 1 and r["registry"] == "config/model_registry.json"
    hit = r["results"][0]
    assert hit["local_paths"] == ["assets/models/yolov8-n_640x640.dxnn"]
    assert hit["modelzoo"]["name"] == "YoloV8N"


def test_model_resolve_stream_model_list(lone_stream):
    r = model.model_resolve(lone_stream, "yolov8")
    assert r["count"] >= 1 and r["registry"] == "model_list.json"
    assert r["results"][0]["download_hint"].startswith("./setup_sample_models.sh")


def test_model_resolve_compiler_not_available(lone_compiler):
    r = model.model_resolve(lone_compiler, "yolov8n")
    assert r["error"] == "NOT_AVAILABLE" and r["count"] == 0


def test_version_check_standalone(lone_app):
    r = env.version_check(lone_app, probe_cli=False)
    assert r["mode"] == "standalone" and r["verdict"] == "NO_MATRIX"
    assert r["checkout_versions"] == {"DX-APP": "3.3.0"} and r["matrix_unavailable"]


def test_session_standalone_default_repo_and_cross(lone_stream):
    lay = detect_layout(lone_stream)
    p = Policy(lay.root, layout=lay)
    r = session.session_create(p, "claude", "opus55", "yolov8n", "det", now=NOW)
    assert r["created"][0]["path"].startswith("dx-agent-dev/20261106-090000_claude")
    assert session.session_list(p)["count"] == 1
    with pytest.raises(PolicyError, match="NOT_AVAILABLE"):
        session.session_create(p, "claude", "opus55", "yolov8n", "x", cross_project=True, now=NOW)
    with pytest.raises(PolicyError, match="not in this workspace"):
        session.session_create(p, "claude", "opus55", "yolov8n", "x", repo="compiler", now=NOW)


def test_validate_standalone_owner_key(lone_app):
    lay = detect_layout(lone_app)
    p = Policy(lay.root, layout=lay)
    sid = session.session_create(p, "codex", "gpt55", "yolov8n", "det", now=NOW)["created"][0]["path"]
    v = validate.validate_session(p, sid)
    assert v["owner_repo"] == "." and v["owner_key"] == "dx_app"


def test_policy_blocks_escape_standalone(lone_app, tmp_path):
    lay = detect_layout(lone_app)
    p = Policy(lay.root, layout=lay)
    with pytest.raises(PolicyError, match="workspace root"):
        p.resolve_inside(str(tmp_path / "outside.txt"))


def test_call_tool_server_info(lone_compiler):
    info = call_tool(lone_compiler, "dx_server_info", {})
    assert info["layout"]["mode"] == "standalone" and info["layout"]["primary_repo"] == "compiler"
    assert info["layout"]["features"] == {"cross_project": False, "version_matrix": False,
                                          "model_registry": False}


def test_runtime_mode_paths(lone_runtime):
    lay = detect_layout(lone_runtime)
    assert lay.model_registry == "dx_app/config/model_registry.json"
    r = model.model_resolve(lone_runtime, "yolov8n", layout=lay)
    assert r["count"] == 1 and r["results"][0]["local_paths"] == ["dx_app/assets/models/yolov8-n_640x640.dxnn"]
    v = env.version_check(lone_runtime, probe_cli=False, layout=lay)
    assert v["checkout_versions"]["DX-Runtime"] == "2.5.0"


def test_suite_layout_unchanged(mini_suite):
    lay = Layout("suite", mini_suite)
    assert lay.model_registry == "dx-runtime/dx_app/config/model_registry.json"
    assert lay.matrix_doc == "docs/source/04_Version_Compatibility.md"
    assert lay.supports("cross_project")
