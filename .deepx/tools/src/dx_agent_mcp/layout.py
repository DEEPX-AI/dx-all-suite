# SPDX-License-Identifier: Apache-2.0
"""Workspace layout detection — suite / runtime / standalone.

The server used to require a full DX-AllSuite checkout (`.deepx/` + `dx-runtime/`).
Users also clone a single sub-repo (dx_app, dx_stream, dx-compiler) or dx-runtime
alone and open Claude Code there, so the root and every repo-relative path are now
resolved through a `Layout`:

* ``suite``      — DX-AllSuite root (``.deepx/`` + ``dx-runtime/``). Paths unchanged.
* ``runtime``    — dx-runtime checkout (``.deepx/`` + ``dx_app/`` or ``dx_rt/`` ...).
* ``standalone`` — one repo that carries ``.deepx/`` (dx_app, dx_stream, dx-compiler).

Detection walks up from the start dir and prefers the nearest suite, then the
nearest runtime, then the nearest ``.deepx/``, so opening ``suite/dx-runtime/dx_app``
still resolves to the suite exactly as before.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

MODES = ("suite", "runtime", "standalone")

# Agent-facing repos (they own a .deepx/ tree) -> path relative to the layout root.
_SUITE_REPOS = (
    ("suite", "."),
    ("compiler", "dx-compiler"),
    ("runtime", "dx-runtime"),
    ("dx_app", "dx-runtime/dx_app"),
    ("dx_stream", "dx-runtime/dx_stream"),
)
_RUNTIME_REPOS = (
    ("runtime", "."),
    ("dx_app", "dx_app"),
    ("dx_stream", "dx_stream"),
)

# component -> directory holding its release.ver (relative to the layout root)
_SUITE_COMPONENTS = {
    "DX-AllSuite": ".",
    "DX-Compiler": "dx-compiler",
    "DX-Runtime": "dx-runtime",
    "DX-ModelZoo": "dx-modelzoo",
    "DX-FW": "dx-runtime/dx_fw",
    "NPU Driver": "dx-runtime/dx_rt_npu_linux_driver",
    "DX-RT": "dx-runtime/dx_rt",
    "DX-STREAM": "dx-runtime/dx_stream",
    "DX-APP": "dx-runtime/dx_app",
}
_RUNTIME_COMPONENTS = {
    "DX-Runtime": ".",
    "DX-FW": "dx_fw",
    "NPU Driver": "dx_rt_npu_linux_driver",
    "DX-RT": "dx_rt",
    "DX-STREAM": "dx_stream",
    "DX-APP": "dx_app",
}
_STANDALONE_COMPONENT = {"dx_app": "DX-APP", "dx_stream": "DX-STREAM", "compiler": "DX-Compiler"}

# Remote / directory names -> repo key (fallback when marker files are absent).
_NAME_KEYS = {
    "dx_app": "dx_app", "dx-app": "dx_app",
    "dx_stream": "dx_stream", "dx-stream": "dx_stream",
    "dx-compiler": "compiler", "dx_compiler": "compiler",
    "dx-runtime": "runtime", "dx_runtime": "runtime",
    "dx-all-suite": "suite", "dx_all_suite": "suite",
}
_URL_RE = re.compile(r"url\s*=\s*(\S+)")


def _is_suite(p: Path) -> bool:
    return (p / ".deepx").is_dir() and (p / "dx-runtime").is_dir()


def _is_runtime(p: Path) -> bool:
    # dx_stream's own repo has a `dx_stream/` package dir, so a lone dx_app/dx_stream
    # child is not enough: require a runtime-only component or both apps.
    if not (p / ".deepx").is_dir() or _is_suite(p):
        return False
    if any((p / d).is_dir() for d in ("dx_rt", "dx_fw", "dx_rt_npu_linux_driver")):
        return True
    return (p / "dx_app").is_dir() and (p / "dx_stream").is_dir()


def _populated(p: Path) -> bool:
    try:
        return p.is_dir() and any(p.iterdir())
    except OSError:
        return False


def _git_remote_name(p: Path) -> Optional[str]:
    """origin repo name from .git/config (a submodule `.git` file points elsewhere)."""
    g = p / ".git"
    cfg = None
    if g.is_dir():
        cfg = g / "config"
    elif g.is_file():
        try:
            line = g.read_text(encoding="utf-8").strip()
        except OSError:
            line = ""
        if line.startswith("gitdir:"):
            gd = Path(line.split(":", 1)[1].strip())
            cfg = (gd if gd.is_absolute() else (p / gd)) / "config"
    if not cfg or not cfg.is_file():
        return None
    try:
        m = _URL_RE.search(cfg.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None
    if not m:
        return None
    name = m.group(1).rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    return name[:-4] if name.endswith(".git") else name


def identify_repo(p: Path) -> str:
    """Repo key of a standalone checkout: marker files > git remote > dir name."""
    p = Path(p)
    if (p / "config/model_registry.json").is_file() or (p / "models.ver").is_file():
        return "dx_app"
    if (p / "gst-dxstream-plugin").is_dir() or (p / "model_list.json").is_file():
        return "dx_stream"
    if (p / "compiler.properties").is_file():
        return "compiler"
    for name in (_git_remote_name(p), p.name):
        if name and name.lower() in _NAME_KEYS:
            return _NAME_KEYS[name.lower()]
    return "repo"


class Layout(object):
    """Resolved workspace: mode, root, repo map and the per-mode data paths."""

    def __init__(self, mode: str, root: Path, primary: Optional[str] = None):
        if mode not in MODES:
            raise ValueError("mode must be one of %s" % ", ".join(MODES))
        self.mode = mode
        self.root = Path(root).resolve()
        if mode == "suite":
            self.primary = "suite"
            self.repos = list(_SUITE_REPOS)  # type: List[Tuple[str, str]]
            self.components = dict(_SUITE_COMPONENTS)  # type: Dict[str, str]
        elif mode == "runtime":
            self.primary = "runtime"
            # skip submodules that are not checked out (empty dirs after a plain clone)
            self.repos = [(k, r) for k, r in _RUNTIME_REPOS if r == "." or _populated(self.root / r)]
            self.components = dict(_RUNTIME_COMPONENTS)
        else:
            self.primary = primary or identify_repo(self.root)
            self.repos = [(self.primary, ".")]
            comp = _STANDALONE_COMPONENT.get(self.primary)
            self.components = {comp: "."} if comp else {}

    # ---- repo paths ----------------------------------------------------
    @property
    def repo_dirs(self) -> Dict[str, str]:
        return dict(self.repos)

    def repo_rel(self, key: str) -> Optional[str]:
        return self.repo_dirs.get(key)

    def rel(self, key: str, sub: str) -> Optional[str]:
        """`<repo>/<sub>` relative to the layout root, or None if the repo is absent."""
        base = self.repo_rel(key)
        if base is None:
            return None
        return sub if base == "." else "%s/%s" % (base, sub)

    def key_for_dir(self, rel_dir: str) -> Optional[str]:
        rel_dir = rel_dir or "."
        for k, r in self.repos:
            if r == rel_dir:
                return k
        return None

    # ---- data files ----------------------------------------------------
    @property
    def model_registry(self) -> Optional[str]:
        return self.rel("dx_app", "config/model_registry.json")

    @property
    def modelzoo_manifest(self) -> Optional[str]:
        return self.rel("dx_app", "scripts/modelzoo_manifest.json")

    @property
    def stream_model_list(self) -> Optional[str]:
        return self.rel("dx_stream", "model_list.json")

    @property
    def local_model_dirs(self) -> List[str]:
        out = [self.rel(k, "assets/models") for k in ("dx_app", "dx_stream")]
        dirs = [d for d in out if d]
        if self.mode == "suite":
            dirs.append("assets/models")
        return dirs

    @property
    def matrix_doc(self) -> Optional[str]:
        return "docs/source/04_Version_Compatibility.md" if self.mode == "suite" else None

    @property
    def release_ver(self) -> Dict[str, str]:
        return {c: ("release.ver" if d == "." else d + "/release.ver")
                for c, d in self.components.items()}

    def download_hint(self) -> Optional[str]:
        for key in ("dx_app", "dx_stream"):
            d = self.repo_rel(key)
            if d is not None:
                cd = "" if d == "." else "cd %s && " % d
                return "%s./setup_sample_models.sh  # repo downloader; this server never downloads" % cd
        return None

    # ---- feature gates ---------------------------------------------------
    def supports(self, feature: str) -> bool:
        if feature == "cross_project":
            return "compiler" in self.repo_dirs and "dx_app" in self.repo_dirs
        if feature == "version_matrix":
            return self.matrix_doc is not None
        if feature == "model_registry":
            return any(r and (self.root / r).is_file()
                       for r in (self.model_registry, self.stream_model_list))
        return True

    def not_available(self, feature: str, why: str = "") -> Dict[str, object]:
        reasons = {
            "cross_project": "needs dx-compiler and dx_app in one workspace (R41 compile+inference "
                             "pair). Open a DX-AllSuite checkout for this.",
            "version_matrix": "the compatibility matrix lives in DX-AllSuite "
                              "(docs/source/04_Version_Compatibility.md); only this checkout's "
                              "release.ver is reported.",
            "model_registry": "no model registry in this workspace: it lives in dx_app "
                              "(config/model_registry.json) or dx_stream (model_list.json). "
                              "In a dx-runtime / suite clone run `git submodule update --init "
                              "--recursive` first.",
        }
        return {"error": "NOT_AVAILABLE", "feature": feature, "mode": self.mode,
                "message": why or reasons.get(feature, "not available in %s mode" % self.mode)}

    def describe(self) -> Dict[str, object]:
        return {"mode": self.mode, "root": str(self.root), "primary_repo": self.primary,
                "repos": self.repo_dirs,
                "features": {f: self.supports(f) for f in
                             ("cross_project", "version_matrix", "model_registry")}}

    def __repr__(self) -> str:  # pragma: no cover
        return "Layout(%s, %s, primary=%s)" % (self.mode, self.root, self.primary)


def detect_layout(start: Optional[os.PathLike] = None) -> Layout:
    """Walk up from `start` (or $DX_AGENT_ROOT / $DX_SUITE_ROOT, or cwd).

    Preference: nearest suite > nearest runtime > nearest `.deepx/` (standalone)."""
    env = os.environ.get("DX_AGENT_ROOT") or os.environ.get("DX_SUITE_ROOT")
    cur = Path(start or env or os.getcwd()).resolve()
    suite = runtime = standalone = None
    for cand in [cur] + list(cur.parents):
        if not (cand / ".deepx").is_dir():
            continue
        if _is_suite(cand):
            suite = cand
            break
        if runtime is None and _is_runtime(cand):
            runtime = cand
        if standalone is None:
            standalone = cand
    if suite is not None:
        return Layout("suite", suite)
    if runtime is not None:
        return Layout("runtime", runtime)
    if standalone is not None:
        return Layout("standalone", standalone)
    raise FileNotFoundError(
        "no DEEPX workspace found from %s: need a `.deepx/` directory (DX-AllSuite, "
        "dx-runtime, dx_app, dx_stream or dx-compiler checkout). Set DX_AGENT_ROOT or "
        "pass --root." % cur)
