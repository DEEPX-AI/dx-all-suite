# SPDX-License-Identifier: Apache-2.0
"""Discover the DX-AllSuite root and index every `.deepx/` tree, including the ones
inside git submodules (the reason this server exists: an agent opened at the suite
root does not auto-load `dx-runtime/dx_app/.deepx/`)."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .layout import Layout, detect_layout

# Suite-mode repo key -> path (kept for backward compatibility; the active map is
# `Layout.repos`, which also covers runtime / standalone checkouts).
REPOS = (
    ("suite", "."),
    ("compiler", "dx-compiler"),
    ("runtime", "dx-runtime"),
    ("dx_app", "dx-runtime/dx_app"),
    ("dx_stream", "dx-runtime/dx_stream"),
)

# Directories under .deepx/ that hold agent-facing knowledge. Test/e2e/tool code is
# intentionally excluded — it is not guidance for agents.
KB_KINDS = (
    "skills", "agents", "memory", "knowledge", "toolsets", "instructions",
    "contextual-rules", "prompts", "docs", "templates",
)
KB_SUFFIXES = (".md", ".yaml", ".yml", ".json")
MAX_FILE_BYTES = 512 * 1024

_FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


def find_suite_root(start: Optional[os.PathLike] = None) -> Path:
    """Walk up from `start` (or $DX_SUITE_ROOT, or cwd) to the dir that has
    `.deepx/` and `dx-runtime/` (the DX-AllSuite checkout)."""
    env = os.environ.get("DX_SUITE_ROOT")
    cur = Path(start or env or os.getcwd()).resolve()
    for cand in [cur] + list(cur.parents):
        if (cand / ".deepx").is_dir() and (cand / "dx-runtime").is_dir():
            return cand
    raise FileNotFoundError(
        "DX-AllSuite root not found from %s (set DX_SUITE_ROOT or pass --root)" % cur)


def find_root(start: Optional[os.PathLike] = None) -> Layout:
    """Suite, dx-runtime or a single `.deepx/` repo (dx_app / dx_stream / dx-compiler)."""
    return detect_layout(start)


def parse_frontmatter(text: str) -> Dict[str, str]:
    m = _FRONT.match(text)
    if not m:
        return {}
    out = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith((" ", "\t")):
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


class Doc(object):
    __slots__ = ("repo", "kind", "rel", "path", "title", "meta", "_text")

    def __init__(self, repo: str, kind: str, rel: str, path: Path):
        self.repo, self.kind, self.rel, self.path = repo, kind, rel, path
        self._text = None  # type: Optional[str]
        self.meta = {}  # type: Dict[str, str]
        self.title = path.stem

    @property
    def text(self) -> str:
        if self._text is None:
            try:
                self._text = self.path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                self._text = ""
        return self._text

    @property
    def uri(self) -> str:
        return "deepx://%s/%s" % (self.repo, self.rel)

    def sections(self) -> List[Dict[str, object]]:
        """Split markdown into heading sections (line numbers 1-based)."""
        lines = self.text.splitlines()
        secs = []  # type: List[Dict[str, object]]
        cur = {"heading": self.title, "start": 1, "lines": []}  # type: Dict[str, object]
        in_code = False
        for i, line in enumerate(lines, 1):
            if line.lstrip().startswith("```"):
                in_code = not in_code
            m = None if in_code else _HEADING.match(line)
            if m and cur["lines"]:
                secs.append(cur)
                cur = {"heading": m.group(2), "start": i, "lines": [line]}
            else:
                if m:
                    cur["heading"] = m.group(2)
                cur["lines"].append(line)  # type: ignore[union-attr]
        secs.append(cur)
        return secs


class KnowledgeIndex(object):
    def __init__(self, root: Path, layout: Optional[Layout] = None):
        root = Path(root).resolve()
        if layout is None:
            layout = Layout("suite", root) if (root / "dx-runtime").is_dir() else detect_layout(root)
        self.layout = layout
        self.root = layout.root
        self.repos = {}  # type: Dict[str, Path]
        self.docs = []  # type: List[Doc]
        self.skills = {}  # type: Dict[str, List[Doc]]
        self._build()

    def _build(self) -> None:
        for key, rel in self.layout.repos:
            base = (self.root / rel / ".deepx")
            if not base.is_dir():
                continue
            self.repos[key] = (self.root / rel).resolve()
            for kind in KB_KINDS:
                kdir = base / kind
                if not kdir.is_dir():
                    continue
                for p in sorted(kdir.rglob("*")):
                    if not p.is_file() or p.suffix not in KB_SUFFIXES:
                        continue
                    if "__pycache__" in p.parts or p.stat().st_size > MAX_FILE_BYTES:
                        continue
                    d = Doc(key, kind, p.relative_to(base).as_posix(), p)
                    if kind == "skills" and p.name == "SKILL.md":
                        d.meta = parse_frontmatter(d.text)
                        d.title = d.meta.get("name", p.parent.name)
                        self.skills.setdefault(d.title, []).append(d)
                    elif kind == "agents":
                        d.meta = parse_frontmatter(d.text)
                        d.title = d.meta.get("name", p.stem)
                    self.docs.append(d)

    # ---- lookups -------------------------------------------------------
    def repo_names(self) -> List[str]:
        return list(self.repos)

    def get(self, repo: str, rel: str) -> Optional[Doc]:
        for d in self.docs:
            if d.repo == repo and d.rel == rel:
                return d
        return None

    def filter(self, repo: Optional[str] = None, kind: Optional[str] = None) -> Iterable[Doc]:
        for d in self.docs:
            if repo and d.repo != repo:
                continue
            if kind and d.kind != kind:
                continue
            yield d

    def stats(self) -> Dict[str, object]:
        by = {}  # type: Dict[str, Dict[str, int]]
        for d in self.docs:
            by.setdefault(d.repo, {}).setdefault(d.kind, 0)
            by[d.repo][d.kind] += 1
        return {"root": str(self.root), "mode": self.layout.mode,
                "primary_repo": self.layout.primary, "repos": {k: str(v) for k, v in self.repos.items()},
                "docs": len(self.docs), "skills": len(self.skills), "by_repo": by}
