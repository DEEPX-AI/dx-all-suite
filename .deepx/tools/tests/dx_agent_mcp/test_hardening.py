# SPDX-License-Identifier: Apache-2.0
"""Review findings on PR deepx-dhyang/dx-all-suite#12 (2026-11-12): the write scope and
the exec gate must hold for every tool, not just the obvious paths."""
from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from dx_agent_mcp.policy import Policy, PolicyError
from dx_agent_mcp.tools import compile as comp
from dx_agent_mcp.tools import run, session, validate

NOW = None
SD = "dx-compiler/dx-agent-dev/20261112-120000_claude_opus55_x_compile"


def _exe(d: Path, name: str, body: str) -> None:
    p = d / name
    p.write_text(body)
    p.chmod(p.stat().st_mode | stat.S_IXUSR)


@pytest.fixture()
def onnx(mini_suite):
    (mini_suite / "m.onnx").write_bytes(b"x")
    (mini_suite / "calib").mkdir()
    return "m.onnx"


# --- session dir must be <repo>/dx-agent-dev/<id> --------------------------------------

@pytest.mark.parametrize("path", [
    ".git/dx-agent-dev/20261112-120000_claude_x",
    "dx-runtime/dx_app/src/dx-agent-dev/20261112-120000_claude_x",
    "thirdparty/dx_app/dx-agent-dev/20261112-120000_claude_x",
])
def test_session_dir_must_sit_directly_under_a_repo(mini_suite, path):
    with pytest.raises(PolicyError):
        Policy(mini_suite).require_session_dir(path)


@pytest.mark.parametrize("path", [
    "dx-agent-dev/20261112-120000_claude_x",
    "dx-compiler/dx-agent-dev/20261112-120000_claude_x/output",
    "dx-runtime/dx_stream/dx-agent-dev/20261112-120000_claude_x",
])
def test_session_dir_accepts_every_repo(mini_suite, path):
    Policy(mini_suite).require_session_dir(path)


# --- dx_validate never runs code it should not ------------------------------------------

def test_validate_ignores_validators_outside_known_repos(mini_suite):
    # A vendored copy named like a repo must not get its validate_app.py executed.
    rogue = mini_suite / "thirdparty/dx_app"
    (rogue / ".deepx/scripts").mkdir(parents=True)
    marker = mini_suite / "ran.txt"
    (rogue / ".deepx/scripts/validate_app.py").write_text(
        "open(%r, 'w').write('x')\n" % str(marker))
    sd = rogue / "dx-agent-dev/20261112-120000_claude_x"
    sd.mkdir(parents=True)
    with pytest.raises(PolicyError):
        validate.validate_session(Policy(mini_suite), str(sd.relative_to(mini_suite)))
    assert not marker.exists()


def test_validate_smoke_test_needs_allow_exec(mini_suite):
    p = Policy(mini_suite)
    r = session.session_create(p, "claude", "opus55", "yolov8n", "det")
    with pytest.raises(PolicyError):
        validate.validate_session(p, r["created"][0]["path"], smoke_test=True)
    validate.validate_session(Policy(mini_suite, allow_exec=True), r["created"][0]["path"],
                              smoke_test=True)


# --- files inside the session may not be symlinks out of it ---------------------------

def test_compile_refuses_symlinked_config(mini_suite, onnx, tmp_path, monkeypatch):
    _exe(tmp_path, "dxcom", "#!/bin/sh\nexit 0\n")
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))
    sdir = mini_suite / SD
    sdir.mkdir(parents=True)
    victim = tmp_path / "victim.txt"
    victim.write_text("keep")
    (sdir / "config.json").symlink_to(victim)
    with pytest.raises(PolicyError):
        comp.compile_model(Policy(mini_suite, allow_exec=True), onnx, SD,
                           input_shape=[1, 3, 8, 8], calib_dir="calib")
    assert victim.read_text() == "keep"


def test_compile_refuses_symlinked_output_dir(mini_suite, onnx, tmp_path, monkeypatch):
    _exe(tmp_path, "dxcom", "#!/bin/sh\nexit 0\n")
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))
    sdir = mini_suite / SD
    sdir.mkdir(parents=True)
    (sdir / "output").symlink_to(tmp_path)
    with pytest.raises(PolicyError):
        comp.compile_model(Policy(mini_suite, allow_exec=True), onnx, SD,
                           input_shape=[1, 3, 8, 8], calib_dir="calib")


def test_run_model_refuses_symlinked_session_log(mini_suite, tmp_path, monkeypatch):
    _exe(tmp_path, "run_model", "#!/bin/sh\necho 'FPS : 1.0'\n")
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))
    (mini_suite / "m.dxnn").write_bytes(b"x")
    sdir = mini_suite / SD
    sdir.mkdir(parents=True)
    victim = tmp_path / "victim.log"
    victim.write_text("keep")
    (sdir / "session.log").symlink_to(victim)
    with pytest.raises(PolicyError):
        run.run_model(Policy(mini_suite, allow_exec=True), "m.dxnn", seconds=1, session_dir=SD)
    assert victim.read_text() == "keep"


# --- a rejected call has no side effect ------------------------------------------------

def test_run_model_checks_session_dir_before_running(mini_suite, tmp_path, monkeypatch):
    marker = tmp_path / "ran.txt"
    _exe(tmp_path, "run_model", "#!/bin/sh\n: > %s\n" % marker)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))
    (mini_suite / "m.dxnn").write_bytes(b"x")
    with pytest.raises(PolicyError):
        run.run_model(Policy(mini_suite, allow_exec=True), "m.dxnn", seconds=1,
                      session_dir="dx-compiler/src")
    assert not marker.exists()


def test_compile_rejected_call_writes_nothing(mini_suite, onnx):
    p = Policy(mini_suite, allow_exec=True)
    with pytest.raises(PolicyError):
        comp.compile_model(p, onnx, SD, input_shape=[1, 3, 8, 8], calib_dir="calib",
                           extra_args=["-o", "/tmp/x"])
    assert not (mini_suite / SD / "config.json").exists()


def test_compile_without_dxcom_writes_nothing(mini_suite, onnx, monkeypatch):
    monkeypatch.setenv("PATH", "")
    r = comp.compile_model(Policy(mini_suite, allow_exec=True), onnx, SD,
                           input_shape=[1, 3, 8, 8], calib_dir="calib")
    assert r["state"] == "NO_TOOL"
    assert not (mini_suite / SD / "config.json").exists()


def test_dry_run_reports_missing_dataset(mini_suite, onnx):
    r = comp.compile_model(Policy(mini_suite, allow_exec=True), onnx, SD,
                           input_shape=[1, 3, 8, 8], calib_dir="nope", dry_run=True)
    assert r["dataset_exists"] is False


def test_run_model_refuses_hard_linked_session_log(mini_suite, tmp_path, monkeypatch):
    _exe(tmp_path, "run_model", "#!/bin/sh\necho 'FPS : 1.0'\n")
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))
    (mini_suite / "m.dxnn").write_bytes(b"x")
    sdir = mini_suite / SD
    sdir.mkdir(parents=True)
    victim = tmp_path / "victim.log"  # same filesystem, outside the workspace
    victim.write_text("keep")
    os.link(str(victim), str(sdir / "session.log"))
    with pytest.raises(PolicyError):
        run.run_model(Policy(mini_suite, allow_exec=True), "m.dxnn", seconds=1, session_dir=SD)
    assert victim.read_text() == "keep"


def test_run_model_does_not_create_a_session(mini_suite, tmp_path, monkeypatch):
    _exe(tmp_path, "run_model", "#!/bin/sh\necho 'FPS : 1.0'\n")
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))
    (mini_suite / "m.dxnn").write_bytes(b"x")
    with pytest.raises(PolicyError):
        run.run_model(Policy(mini_suite, allow_exec=True), "m.dxnn", seconds=1, session_dir=SD)
    assert not (mini_suite / SD).exists()
