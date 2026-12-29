# SPDX-License-Identifier: Apache-2.0
"""dx_version_check / dx_device_status.

Version source of truth: docs/source/04_Version_Compatibility.md (the matrix the
docs site publishes). Checkout versions come from each repo's `release.ver`;
installed CLI versions are probed only if the binaries are on PATH."""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

MATRIX_DOC = "docs/source/04_Version_Compatibility.md"
COMPONENTS = ("DX-COM", "DX-TRON", "DX-FW", "NPU Driver", "DX-RT", "DX-STREAM", "DX-APP")
# component -> release.ver path in the suite checkout
RELEASE_VER = {
    "DX-AllSuite": "release.ver",
    "DX-Compiler": "dx-compiler/release.ver",
    "DX-Runtime": "dx-runtime/release.ver",
    "DX-ModelZoo": "dx-modelzoo/release.ver",
    "DX-FW": "dx-runtime/dx_fw/release.ver",
    "NPU Driver": "dx-runtime/dx_rt_npu_linux_driver/release.ver",
    "DX-RT": "dx-runtime/dx_rt/release.ver",
    "DX-STREAM": "dx-runtime/dx_stream/release.ver",
    "DX-APP": "dx-runtime/dx_app/release.ver",
}
_V = re.compile(r"v?(\d+\.\d+\.\d+)")


def _cells(row: str) -> List[str]:
    return [re.sub(r"<[^>]+>", "", c).strip()
            for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]


def parse_matrix(text: str) -> List[Dict[str, object]]:
    """Each release = 3 <tr>: [date, suite] / [compiler, runtime, (modelzoo)] /
    [DX-COM, DX-TRON, DX-FW, NPU Driver, DX-RT, DX-STREAM, DX-APP]."""
    if "<tbody" not in text:
        return []
    body = text.split("<tbody", 1)[1].split("</tbody>", 1)[0]
    rows = [_cells(r) for r in re.findall(r"<tr>(.*?)</tr>", body, re.S)]
    out = []
    i = 0
    while i + 2 < len(rows):
        a, b, c = rows[i], rows[i + 1], rows[i + 2]
        if len(a) == 2 and re.match(r"\d{4}-\d{2}-\d{2}", a[0]) and len(c) == len(COMPONENTS):
            rel = {"release_date": a[0], "DX-AllSuite": a[1],
                   "DX-Compiler": b[0] if b else None,
                   "DX-Runtime": b[1] if len(b) > 1 else None,
                   "DX-ModelZoo": b[2] if len(b) > 2 else None}
            rel.update(dict(zip(COMPONENTS, c)))
            out.append(rel)
            i += 3
        else:
            i += 1
    return out


def _ver(s: Optional[str]) -> Optional[str]:
    if not s:
        return None
    m = _V.search(s)
    return m.group(1) if m else None


def _read(root: Path, rel: str) -> Optional[str]:
    p = root / rel
    try:
        return p.read_text(encoding="utf-8").strip() if p.is_file() else None
    except OSError:
        return None


def _probe(cmd: List[str], timeout: int = 15) -> Optional[str]:
    if not shutil.which(cmd[0]):
        return None
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout, universal_newlines=True)
        return r.stdout.strip()[:2000]
    except (OSError, subprocess.SubprocessError) as e:
        return "probe failed: %s" % e


def version_check(root: Path, installed: Optional[Dict[str, str]] = None,
                  probe_cli: bool = True, layout=None) -> Dict[str, object]:
    """Compare checkout (release.ver) + installed CLI + caller-supplied versions
    against the compatibility matrix. Returns the best-matching release row and
    per-component OK/MISMATCH/UNKNOWN."""
    from ..layout import Layout, detect_layout
    root = Path(root)
    if layout is None:
        layout = Layout("suite", root) if (root / "dx-runtime").is_dir() else detect_layout(root)
    root = layout.root
    text = (_read(root, layout.matrix_doc) if layout.matrix_doc else None) or ""
    matrix = parse_matrix(text)
    found = {}  # type: Dict[str, Dict[str, Optional[str]]]
    for comp, rel in layout.release_ver.items():
        v = _read(root, rel)
        if v:
            found[comp] = {"version": _ver(v), "source": rel}
    probes = {}
    if probe_cli:
        for comp, cmd in (("DX-COM", ["dxcom", "--version"]),
                          ("DX-RT", ["dxrt-cli", "-v"])):
            out = _probe(cmd)
            if out is not None:
                probes[comp] = out
                v = _ver(out)
                if v:
                    found["%s (installed)" % comp] = {"version": v, "source": " ".join(cmd)}
    for comp, v in (installed or {}).items():
        found["%s (reported)" % comp] = {"version": _ver(v), "source": "caller"}

    def score(row):
        n = 0
        for comp, info in found.items():
            base = comp.split(" (")[0]
            if base in row and _ver(str(row[base])) == info["version"]:
                n += 1
        return n

    best = max(matrix, key=score) if matrix else None
    checks = []
    if best:
        for comp, info in sorted(found.items()):
            base = comp.split(" (")[0]
            want = _ver(str(best.get(base) or ""))
            state = "UNKNOWN" if not want or not info["version"] else (
                "OK" if want == info["version"] else "MISMATCH")
            checks.append({"component": comp, "have": info["version"], "expected": want,
                           "source": info["source"], "state": state})
    mism = [c for c in checks if c["state"] == "MISMATCH"]
    checkout = {c: i["version"] for c, i in found.items() if " (" not in c}
    return {
        "mode": layout.mode,
        "checkout_versions": checkout,
        "matrix_unavailable": (None if layout.supports("version_matrix")
                               else layout.not_available("version_matrix")["message"]),
        "matrix_doc": layout.matrix_doc if matrix else None,
        "matrix_releases": len(matrix),
        "latest_release": matrix[0] if matrix else None,
        "best_match": best,
        "checks": checks,
        "verdict": ("NO_MATRIX" if not matrix else "MISMATCH" if mism else "OK"),
        "cli_probes": probes,
        "note": "DX-COM/DX-RT installed versions are probed only when dxcom / dxrt-cli are on PATH.",
    }


def device_status(timeout: int = 15) -> Dict[str, object]:
    """Read-only NPU state: device nodes, kernel module, and `dxrt-cli -s`
    (docs also mention `dxcli -s`; whichever exists is used)."""
    nodes = sorted(glob.glob("/dev/dxrt*"))
    mod = None
    try:
        with open("/proc/modules") as f:
            mod = [l.split()[0] for l in f if l.startswith(("dxrt", "dx_dma", "dxnpu"))]
    except OSError:
        pass
    cli = next((c for c in ("dxrt-cli", "dxcli") if shutil.which(c)), None)
    out = _probe([cli, "-s"], timeout) if cli else None
    return {
        "device_nodes": nodes, "kernel_modules": mod or [],
        "cli": cli, "status_output": out,
        "state": ("READY" if nodes and cli else "NO_DEVICE" if not nodes else "NO_CLI"),
        "hint": None if nodes else
        "No /dev/dxrt* node. Install the NPU driver (dx-runtime/dx_rt_npu_linux_driver) "
        "or run on a host with a DEEPX NPU.",
        "host": os.uname().nodename if hasattr(os, "uname") else None,
    }
