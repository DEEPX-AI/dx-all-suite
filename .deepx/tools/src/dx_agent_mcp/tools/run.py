# SPDX-License-Identifier: Apache-2.0
"""dx_run_model (opt-in) — `run_model -m <dxnn> -t <sec> -v [--use-ort]` (DX-RT)."""
from __future__ import annotations

import re
import shutil
import subprocess
from typing import Dict, Optional

from ..policy import Policy, PolicyError

_FPS = re.compile(r"(?i)\bFPS\b\s*[:=]?\s*([0-9]+(?:\.[0-9]+)?)")
_LAT = re.compile(r"(?i)latency[^0-9\n]*([0-9]+(?:\.[0-9]+)?)\s*(us|ms)")
_EXC = re.compile(r"\[dxrt-exception\][^\n]*(?:\n(?!\[)[^\n]*)?")
_NPU = re.compile(r"(?i)NPU Processing Time[^0-9\n]*([0-9]+(?:\.[0-9]+)?)\s*(us|ms)")


def run_model(policy: Policy, dxnn_path: str, seconds: int = 5, use_ort: bool = False,
              session_dir: Optional[str] = None) -> Dict[str, object]:
    policy.require_exec("dx_run_model")
    m = policy.resolve_inside(dxnn_path)
    if m.suffix != ".dxnn" or not m.is_file():
        raise PolicyError(".dxnn file not found: %s" % dxnn_path)
    sdir = policy.require_session_dir(session_dir) if session_dir else None
    if sdir is not None:
        if not sdir.is_dir():  # only log into a session dx_session_create made
            raise PolicyError("session directory not found: %s" % session_dir)
        policy.session_target(sdir, "session.log")  # refuse a link before the benchmark runs
    seconds = max(1, min(int(seconds), 120))
    cmd = ["run_model", "-m", str(m), "-t", str(seconds), "-v"] + (["--use-ort"] if use_ort else [])
    res = {"cmd": cmd}
    if not shutil.which("run_model"):
        res.update(state="NO_TOOL", hint="run_model (DX-RT) not on PATH — build/install dx-runtime/dx_rt")
        return res
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           universal_newlines=True, timeout=seconds + 120)
    except subprocess.TimeoutExpired:
        res.update(state="TIMEOUT")
        return res
    out = r.stdout
    if sdir is not None:
        policy.write_session_file(sdir, "session.log", "$ %s\n%s\n" % (" ".join(cmd), out[-20000:]),
                                  append=True)
    fps = _FPS.search(out)
    lat = _LAT.search(out)
    npu = _NPU.search(out)
    res.update(state="OK" if r.returncode == 0 else "FAIL", exit=r.returncode,
               fps=float(fps.group(1)) if fps else None,
               latency=("%s %s" % (lat.group(1), lat.group(2))) if lat else None,
               npu_time=("%s %s" % (npu.group(1), npu.group(2))) if npu else None,
               output_tail=out[-3000:])
    exc = _EXC.search(out)
    if r.returncode != 0 and exc:
        res["error"] = " ".join(exc.group(0).split())
        if "format version" in res["error"]:
            res["hint"] = ("the .dxnn was built by a DX-COM newer/older than this DX-RT supports — "
                           "call dx_version_check and compile with the matching DX-COM release")
    return res
