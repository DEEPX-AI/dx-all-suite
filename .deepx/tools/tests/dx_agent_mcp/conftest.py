# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest


def _suite_root() -> Path:
    cur = Path(__file__).resolve()
    for p in cur.parents:
        if (p / ".deepx").is_dir() and (p / "dx-runtime").is_dir():
            return p
    raise RuntimeError("suite root not found")


@pytest.fixture(scope="session")
def suite_root() -> Path:
    return _suite_root()


@pytest.fixture()
def mini_suite(tmp_path: Path) -> Path:
    """A tiny synthetic suite so tests do not depend on submodules being checked out."""
    r = tmp_path / "suite"
    (r / ".deepx/skills/dx-skill-router").mkdir(parents=True)
    (r / ".deepx/skills/dx-skill-router/SKILL.md").write_text(
        "---\nname: dx-skill-router\ndescription: route skills\n---\n# Router\n\nUse skills.\n")
    (r / "dx-compiler/.deepx/skills/dx-agent-compiler-compile").mkdir(parents=True)
    (r / "dx-compiler/.deepx/skills/dx-agent-compiler-compile/SKILL.md").write_text(
        "---\nname: dx-agent-compiler-compile\ndescription: ONNX to DXNN compilation\n---\n"
        "# Compile\n\n## Config\n\ncalibration_num must be set explicitly.\n\n```\n# not a heading\n```\n")
    (r / "dx-runtime/dx_app/.deepx/memory").mkdir(parents=True)
    (r / "dx-runtime/dx_app/.deepx/memory/model_zoo.md").write_text(
        "# Model Zoo\n\n## Postprocessor Mapping\n\nyolov8 uses YOLOv8Postprocess.\n")
    (r / "dx-runtime/dx_app/config").mkdir(parents=True)
    (r / "dx-runtime/dx_app/config/model_registry.json").write_text(json.dumps([
        {"model_name": "yolov8n", "dxnn_file": "yolov8-n_640x640.dxnn", "original_name": "YoloV8N",
         "task": "object_detection", "postprocessor": "yolov8", "input_width": 640,
         "input_height": 640, "supported": True, "published": True, "alias_of": None}]))
    (r / "dx-runtime/dx_app/scripts").mkdir(parents=True)
    (r / "dx-runtime/dx_app/scripts/modelzoo_manifest.json").write_text(json.dumps([
        {"name": "YoloV8N", "category": "Object Detection",
         "dxnn_url": "https://sdk.deepx.ai/modelzoo/q-lite-dxnn/2_5_0/yolov8-n_640x640.dxnn"}]))
    (r / "docs/source").mkdir(parents=True)
    (r / "docs/source/04_Version_Compatibility.md").write_text(
        "<table><tbody align=\"center\">\n"
        "<tr><td rowspan=\"3\">2026-10-23</td><td colspan=\"8\">v2.5.0</td></tr>\n"
        "<tr><td colspan=\"2\">v2.5.0</td><td colspan=\"5\">v2.5.0</td><td rowspan=\"2\">v1.0.0</td></tr>\n"
        "<tr><td>v2.5.0</td><td>—</td><td>v2.7.6</td><td>v2.7.0</td><td>v3.5.0</td><td>v3.2.0</td><td>v3.3.0</td></tr>\n"
        "<tr><td rowspan=\"3\">2026-09-03</td><td colspan=\"8\">v2.4.3</td></tr>\n"
        "<tr><td colspan=\"2\">v2.4.2</td><td colspan=\"5\">v2.4.2</td><td rowspan=\"2\">-</td></tr>\n"
        "<tr><td>v2.4.1</td><td>v2.0.1</td><td>v2.7.4</td><td>v2.6.0</td><td>v3.4.2</td><td>v3.1.2</td><td>v3.2.2</td></tr>\n"
        "</tbody></table>\n")
    (r / "release.ver").write_text("v2.5.0\n")
    (r / "dx-runtime/dx_rt").mkdir(parents=True)
    (r / "dx-runtime/dx_rt/release.ver").write_text("v3.4.2\n")
    return r
