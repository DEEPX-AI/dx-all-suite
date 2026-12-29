# SPDX-License-Identifier: Apache-2.0
"""dx_compile (opt-in) — thin DX-COM wrapper: `dxcom -m <onnx> -c <config> -o <out>`.
Output is forced into a session directory. The effective config (the caller's, or a
minimal one generated from the dx-compiler config schema defaults) is written to
<session>/config.json with the calibration path made absolute."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

from ..policy import Policy, PolicyError


def default_config(input_name: str, shape: List[int], calib_dir: str, calib_num: int = 100) -> Dict:
    """Minimal DX-COM config (see dx-compiler/.deepx/toolsets/config-schema.md)."""
    return {
        "inputs": {input_name: shape},
        "calibration_method": "ema",
        "calibration_num": calib_num,
        "default_loader": {
            "dataset_path": calib_dir,
            "file_extensions": ["jpeg", "jpg", "png", "JPEG"],
            "preprocessings": [
                {"resize": {"width": shape[-1], "height": shape[-2]}},
                {"div": {"x": 255}},
                {"convertColor": {"form": "BGR2RGB"}},
                {"transpose": {"axis": [2, 0, 1]}},
                {"expandDim": {"axis": 0}},
            ],
        },
    }


def _resolve_dataset(policy: Policy, cfg: Dict, base: Path,
                     calib_dir: Optional[str]) -> Optional[Path]:
    """Calibration directory dxcom will read. `calib_dir` wins; otherwise the config's
    `default_loader.dataset_path`. A relative path is looked up from the config file's
    directory upwards to the workspace root (the sample configs in dx_com/sample_models/json
    say `./calibration_dataset`, meaning dx_com/). It is read-only input, so absolute paths
    outside the workspace are allowed."""
    if calib_dir:
        p = Path(calib_dir)
        return (p if p.is_absolute() else policy.root / p).resolve()
    raw = (cfg.get("default_loader") or {}).get("dataset_path")
    if not raw:
        return None  # custom loader / no calibration section: leave the config alone
    p = Path(raw)
    if p.is_absolute():
        return p.resolve()
    for d in [base] + list(base.parents):
        if (d / p).is_dir():
            return (d / p).resolve()
        if d == policy.root:
            break
    return (base / p).resolve()


def compile_model(policy: Policy, onnx_path: str, session_dir: str,
                  config_path: Optional[str] = None, input_name: str = "images",
                  input_shape: Optional[List[int]] = None, calib_dir: Optional[str] = None,
                  extra_args: Optional[List[str]] = None, dry_run: bool = False) -> Dict[str, object]:
    policy.require_exec("dx_compile")
    sdir = policy.require_session_dir(session_dir)
    onnx = policy.resolve_inside(onnx_path)
    if not onnx.is_file():
        raise PolicyError("ONNX not found: %s" % onnx_path)
    out_dir = sdir / "output"
    if config_path:
        src = policy.resolve_inside(config_path)
        if not src.is_file():
            raise PolicyError("config not found: %s" % config_path)
        cfg_obj = json.loads(src.read_text(encoding="utf-8"))
        base = src.parent
    else:
        if not input_shape or not calib_dir:
            raise PolicyError("config_path or (input_shape + calib_dir) is required")
        src = None
        cfg_obj = default_config(input_name, list(input_shape), calib_dir)
        base = policy.root
    dataset = _resolve_dataset(policy, cfg_obj, base, calib_dir)
    if dataset is not None:
        cfg_obj.setdefault("default_loader", {})["dataset_path"] = str(dataset)
    allowed_extra = {"--export_html", "--gen_log", "--aggressive_partitioning", "--compile_input_nodes",
                     "--compile_output_nodes", "--opt_level"}
    extra = list(extra_args or [])
    for a in extra:
        if a.startswith("-") and a.split("=", 1)[0] not in allowed_extra:
            raise PolicyError("dxcom option not in allow-list: %s" % a)
    # The effective config always lands in the session: it is a mandatory deliverable, and
    # dxcom runs with cwd=<session>, where the caller's relative paths would not resolve.
    # Nothing is written until every check below has passed.
    cfg = sdir / "config.json"
    cmd = ["dxcom", "-m", str(onnx), "-c", str(cfg), "-o", str(out_dir)] + extra
    res = {"cmd": cmd, "config_generated": src is None, "config": str(cfg),
           "config_source": str(src) if src else None,
           "dataset_path": str(dataset) if dataset is not None else None,
           "output_dir": str(out_dir.relative_to(policy.root))}
    if dry_run:
        res["dry_run"] = True
        res["dataset_exists"] = dataset.is_dir() if dataset is not None else None
        res["generated_config"] = cfg_obj if src is None else None
        return res
    if not shutil.which("dxcom"):
        res.update(state="NO_TOOL", hint="dxcom not on PATH — activate the dx-compiler venv "
                   "(dx-compiler/install.sh) first")
        return res
    if dataset is not None and not dataset.is_dir():
        res.update(state="FAIL", reason="calibration dataset not found: %s — pass calib_dir or fix "
                   "default_loader.dataset_path" % dataset)
        return res
    for name in ("config.json", "output", "session.log"):
        policy.session_target(sdir, name)
    sdir.mkdir(parents=True, exist_ok=True)
    policy.write_session_file(sdir, "config.json", json.dumps(cfg_obj, indent=2) + "\n")
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run(cmd, cwd=str(sdir), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, timeout=policy.timeout_s)
    except subprocess.TimeoutExpired:
        res.update(state="TIMEOUT")
        return res
    policy.write_session_file(sdir, "session.log", "$ %s\n%s\n" % (" ".join(cmd), r.stdout[-20000:]),
                              append=True)
    dxnn = sorted(str(p.relative_to(policy.root)) for p in out_dir.rglob("*.dxnn"))
    res.update(state="OK" if r.returncode == 0 and dxnn else "FAIL", exit=r.returncode,
               dxnn=dxnn, log_tail=r.stdout[-3000:])
    return res
