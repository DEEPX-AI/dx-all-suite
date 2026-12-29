# SPDX-License-Identifier: Apache-2.0
"""Success paths of the opt-in execution tools, driven by fake `dxcom` / `run_model`
executables on PATH (the real ones need DX-COM and a DX-M1; see the smoke --exec mode)."""
from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from dx_agent_mcp.policy import Policy
from dx_agent_mcp.tools import compile as comp
from dx_agent_mcp.tools import run

SD = "dx-compiler/dx-agent-dev/20261111-190000_claude_opus55_x_compile"

# dxcom: record argv, then write <-o>/model.dxnn like the real compiler does.
FAKE_DXCOM = """#!/bin/sh
echo "$@" >> "%(marker)s"
while [ $# -gt 0 ]; do
  case "$1" in -o) out="$2"; shift ;; esac
  shift
done
mkdir -p "$out" && : > "$out/model.dxnn"
echo "fake dxcom done"
"""

# Benchmark block printed by DX-RT 3.4.2 `run_model -v` on a DX-M1 (2026-11-11).
FAKE_RUN_MODEL = """#!/bin/sh
cat <<'EOF'
Inference by time: total-inference-time=3.02(s) total-loops=707
* Benchmark Result (707 inputs)
  - NPU Processing Time Average : 12.649 ms  (Actual NPU core computation time for a single request)
  - Latency Average             : 19.829 ms  (End-to-end time per request including data transfer and overheads)
  - FPS                         : 233.82     (Overall user-observed inference throughput (inputs/second), reflecting perceived speed)
EOF
"""


def _exe(d: Path, name: str, body: str) -> None:
    p = d / name
    p.write_text(body)
    p.chmod(p.stat().st_mode | stat.S_IXUSR)


@pytest.fixture()
def fake_bin(tmp_path, monkeypatch):
    b = tmp_path / "bin"
    b.mkdir()
    marker = tmp_path / "dxcom_calls.txt"
    _exe(b, "dxcom", FAKE_DXCOM % {"marker": marker})
    _exe(b, "run_model", FAKE_RUN_MODEL)
    monkeypatch.setenv("PATH", str(b) + os.pathsep + os.environ.get("PATH", ""))
    return marker


@pytest.fixture()
def sample(mini_suite):
    """Mirror of dx-compiler/dx_com: json/ config with `./calibration_dataset` relative to dx_com/."""
    base = mini_suite / "dx-compiler/dx_com"
    (base / "sample_models/onnx").mkdir(parents=True)
    (base / "sample_models/json").mkdir(parents=True)
    (base / "calibration_dataset").mkdir()
    (base / "sample_models/onnx/m.onnx").write_bytes(b"x")
    cfg = {"inputs": {"input": [1, 3, 224, 224]}, "calibration_num": 10,
           "default_loader": {"dataset_path": "./calibration_dataset", "file_extensions": ["jpg"]}}
    (base / "sample_models/json/m.json").write_text(json.dumps(cfg))
    return {"onnx": "dx-compiler/dx_com/sample_models/onnx/m.onnx",
            "config": "dx-compiler/dx_com/sample_models/json/m.json",
            "calib": base / "calibration_dataset"}


def test_compile_ok_with_fake_dxcom(mini_suite, fake_bin, sample):
    p = Policy(mini_suite, allow_exec=True)
    r = comp.compile_model(p, sample["onnx"], SD, config_path=sample["config"])
    assert r["state"] == "OK", r
    assert r["dxnn"] == [SD + "/output/model.dxnn"]
    sdir = mini_suite / SD
    assert (sdir / "config.json").is_file()
    assert "dxcom -m" in (sdir / "session.log").read_text()
    assert str(sdir / "config.json") in fake_bin.read_text()  # dxcom got the session copy


def test_compile_resolves_relative_dataset_path(mini_suite, fake_bin, sample):
    p = Policy(mini_suite, allow_exec=True)
    r = comp.compile_model(p, sample["onnx"], SD, config_path=sample["config"])
    cfg = json.loads((mini_suite / SD / "config.json").read_text())
    assert cfg["default_loader"]["dataset_path"] == str(sample["calib"].resolve())
    assert r["dataset_path"] == str(sample["calib"].resolve())


def test_compile_calib_dir_overrides_config(mini_suite, fake_bin, sample, tmp_path):
    other = tmp_path / "coco_calib"  # outside the workspace: read-only input, allowed
    other.mkdir()
    p = Policy(mini_suite, allow_exec=True)
    r = comp.compile_model(p, sample["onnx"], SD, config_path=sample["config"], calib_dir=str(other))
    assert r["state"] == "OK"
    cfg = json.loads((mini_suite / SD / "config.json").read_text())
    assert cfg["default_loader"]["dataset_path"] == str(other.resolve())


def test_compile_missing_dataset_fails_before_dxcom(mini_suite, fake_bin, sample):
    sample["calib"].rmdir()
    p = Policy(mini_suite, allow_exec=True)
    r = comp.compile_model(p, sample["onnx"], SD, config_path=sample["config"])
    assert r["state"] == "FAIL" and "calibration dataset not found" in r["reason"]
    assert not fake_bin.exists()  # dxcom never ran


def test_compile_dry_run_writes_nothing(mini_suite, fake_bin, sample):
    p = Policy(mini_suite, allow_exec=True)
    r = comp.compile_model(p, sample["onnx"], SD, config_path=sample["config"], dry_run=True)
    assert r["dry_run"] is True and not (mini_suite / SD).exists()
    assert r["dataset_path"] == str(sample["calib"].resolve())


def test_run_model_parses_dxrt_benchmark(mini_suite, fake_bin):
    (mini_suite / "m.dxnn").write_bytes(b"x")
    (mini_suite / SD).mkdir(parents=True)
    p = Policy(mini_suite, allow_exec=True)
    r = run.run_model(p, "m.dxnn", seconds=3, session_dir=SD)
    assert r["state"] == "OK"
    assert r["fps"] == 233.82
    assert r["latency"] == "19.829 ms"
    assert r["npu_time"] == "12.649 ms"
    assert "run_model -m" in (mini_suite / SD / "session.log").read_text()


# DX-RT 3.4.2 loading a .dxnn produced by DX-COM 2.5.0 (2026-11-11, DX-M1).
FAKE_RUN_MODEL_MISMATCH = """#!/bin/sh
echo 'Run model target mode : Benchmark Mode'
echo '[dxrt-exception] Invalid model exception {"Model file format version 9 is not supported.'
echo 'Please use model file version between 6 and 8.":model_parser_factory.cpp:41:CreateParser} error-code=262'
exit 2
"""


def test_run_model_reports_dxrt_exception(mini_suite, tmp_path, monkeypatch):
    b = tmp_path / "bin2"
    b.mkdir()
    _exe(b, "run_model", FAKE_RUN_MODEL_MISMATCH)
    monkeypatch.setenv("PATH", str(b) + os.pathsep + os.environ.get("PATH", ""))
    (mini_suite / "m.dxnn").write_bytes(b"x")
    r = run.run_model(Policy(mini_suite, allow_exec=True), "m.dxnn")
    assert r["state"] == "FAIL" and r["exit"] == 2
    assert "format version 9 is not supported" in r["error"]
    assert "dx_version_check" in r["hint"]
