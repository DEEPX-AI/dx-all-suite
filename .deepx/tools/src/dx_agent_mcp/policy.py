# SPDX-License-Identifier: Apache-2.0
"""Write / execute policy. Mirrors the dx-agent-dev Output Isolation HARD GATE:
writes only under `<repo>/dx-agent-dev/<session_id>/`; heavy actions (compile,
run_model) are OFF unless the server was started with --allow-exec."""
from __future__ import annotations

import os
import re
import stat
from pathlib import Path
from typing import Dict, Optional

SESSION_DIRNAME = "dx-agent-dev"
SESSION_ID_RE = re.compile(r"^\d{8}-\d{6}_[A-Za-z0-9][A-Za-z0-9._-]{0,150}$")


class PolicyError(Exception):
    """Raised when a request violates the server policy."""


class Policy(object):
    def __init__(self, root: Path, allow_exec: bool = False, timeout_s: int = 1800,
                 layout=None):
        self.root = Path(root).resolve()
        self.layout = layout  # Optional[layout.Layout]; None = suite paths
        self.allow_exec = bool(allow_exec)
        self.timeout_s = int(timeout_s)

    def require_exec(self, tool: str) -> None:
        if not self.allow_exec:
            raise PolicyError(
                "%s is an execution tool and is disabled by default. Restart the "
                "server with `dx-agent-mcp serve --allow-exec` (or env "
                "DX_AGENT_MCP_ALLOW_EXEC=1) to enable it." % tool)

    def resolve_inside(self, path: str, base: Optional[Path] = None) -> Path:
        """Resolve `path` (absolute or relative to `base`/root) and require it to stay
        inside the workspace root (suite / runtime / standalone repo; symlinks resolved)."""
        p = Path(path)
        if not p.is_absolute():
            p = (base or self.root) / p
        rp = p.resolve()
        try:
            rp.relative_to(self.root)
        except ValueError:
            raise PolicyError("path escapes the workspace root: %s" % path)
        return rp

    def repo_dirs(self) -> Dict[str, str]:
        """repo key -> directory relative to root (the suite table when no layout)."""
        if self.layout is not None:
            return self.layout.repo_dirs
        from .layout import _SUITE_REPOS
        return dict(_SUITE_REPOS)

    def repo_key(self, rel_dir: str) -> Optional[str]:
        """Key of the known repo at `rel_dir` ("." = root), or None for any other dir."""
        rel_dir = rel_dir or "."
        for k, r in self.repo_dirs().items():
            if r == rel_dir:
                return k
        return None

    def require_session_dir(self, path: str) -> Path:
        """`path` must be `<repo>/dx-agent-dev/<session_id>[/...]` inside root, where
        <repo> is one of the workspace's known repos (not .git/, src/ or a vendored copy)."""
        rp = self.resolve_inside(path)
        parts = rp.relative_to(self.root).parts
        if SESSION_DIRNAME not in parts:
            raise PolicyError("writes are allowed only under <repo>/%s/<session_id>/: %s"
                              % (SESSION_DIRNAME, path))
        i = parts.index(SESSION_DIRNAME)
        if self.repo_key("/".join(parts[:i])) is None:
            raise PolicyError("%s must sit directly in a workspace repo (%s): %s"
                              % (SESSION_DIRNAME, ", ".join(sorted(self.repo_dirs().values())), path))
        if i + 1 >= len(parts) or not SESSION_ID_RE.match(parts[i + 1]):
            raise PolicyError("not a valid session directory (expected "
                              "YYYYMMDD-HHMMSS_<...>): %s" % path)
        return rp

    def session_target(self, sdir: Path, name: str) -> Path:
        """`<sdir>/<name>` for writing; refuses an existing symlink, which could point
        outside the workspace (require_session_dir only resolves the directory)."""
        t = sdir / name
        if t.is_symlink():
            raise PolicyError("refusing to write through a symlink in the session: %s"
                              % t.relative_to(self.root))
        if t.exists() and t.is_file() and os.lstat(str(t)).st_nlink > 1:
            raise PolicyError("refusing to write a hard-linked file in the session: %s"
                              % t.relative_to(self.root))
        return t

    def write_session_file(self, sdir: Path, name: str, text: str, append: bool = False) -> Path:
        t = self.session_target(sdir, name)
        flags = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if append else os.O_TRUNC)
        try:  # O_NOFOLLOW closes the gap between the check above and the open
            fd = os.open(str(t), flags | getattr(os, "O_NOFOLLOW", 0), 0o644)
        except OSError as e:
            raise PolicyError("cannot write %s: %s" % (t.relative_to(self.root), e))
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink > 1:  # swapped in after the check
            os.close(fd)
            raise PolicyError("refusing to write %s: not a single-link regular file"
                              % t.relative_to(self.root))
        with os.fdopen(fd, "a" if append else "w", encoding="utf-8") as f:
            f.write(text)
        return t

    def describe(self) -> Dict[str, object]:
        return {"root": str(self.root),
                "mode": self.layout.mode if self.layout is not None else "suite",
                "allow_exec": self.allow_exec,
                "write_scope": "<repo>/%s/<session_id>/" % SESSION_DIRNAME,
                "network": "none (URLs are returned, never fetched)",
                "exec_timeout_s": self.timeout_s}


def env_allow_exec() -> bool:
    return os.environ.get("DX_AGENT_MCP_ALLOW_EXEC", "").lower() in ("1", "true", "yes")
