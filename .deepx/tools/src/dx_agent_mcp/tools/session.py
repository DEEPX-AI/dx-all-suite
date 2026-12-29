# SPDX-License-Identifier: Apache-2.0
"""dx_session_create / dx_session_list — Output Isolation rule (§1.4 of
dx-agent-dev-overview): `<repo>/dx-agent-dev/<YYYYMMDD-HHMMSS>_<agent>_<coding_model>_<target_model>_<task>/`
(local timezone, UTC prohibited). Cross-project suite tasks create two dirs (R41)."""
from __future__ import annotations

import datetime as _dt
import json
import re
from pathlib import Path
from typing import Dict, List, Optional

from ..policy import SESSION_DIRNAME, Policy, PolicyError

AGENTS = ("claude", "codex", "copilot", "cursor", "opencode")
# Suite-mode map (compat). The live map is policy.layout.repo_dirs.
REPO_DIRS = {
    "compiler": "dx-compiler",
    "dx_app": "dx-runtime/dx_app",
    "dx_stream": "dx-runtime/dx_stream",
    "runtime": "dx-runtime",
    "suite": ".",
}
_SLUG = re.compile(r"[^A-Za-z0-9.-]+")


def _slug(s: str, what: str) -> str:
    v = _SLUG.sub("-", (s or "").strip()).strip("-").lower()
    if not v:
        raise PolicyError("%s must not be empty" % what)
    return v[:40]


def _now() -> _dt.datetime:
    return _dt.datetime.now().astimezone()  # local tz with offset


def _repo_dirs(policy: Policy) -> Dict[str, str]:
    lay = getattr(policy, "layout", None)
    return lay.repo_dirs if lay is not None else dict(REPO_DIRS)


def session_create(policy: Policy, agent: str, coding_model: str, target_model: str,
                   task: str, repo: Optional[str] = None, cross_project: bool = False,
                   notes: str = "", now: Optional[_dt.datetime] = None) -> Dict[str, object]:
    agent = agent.lower().strip()
    if agent not in AGENTS:
        raise PolicyError("agent must be one of %s" % ", ".join(AGENTS))
    dirs = _repo_dirs(policy)
    lay = getattr(policy, "layout", None)
    if repo is None:
        repo = "dx_app" if "dx_app" in dirs else (lay.primary if lay is not None else "dx_app")
    if repo not in dirs:
        raise PolicyError("repo %r is not in this workspace (%s mode); available: %s"
                          % (repo, lay.mode if lay is not None else "suite", ", ".join(dirs)))
    if cross_project and lay is not None and not lay.supports("cross_project"):
        raise PolicyError("cross_project NOT_AVAILABLE: " + lay.not_available("cross_project")["message"])
    t = now or _now()
    base_id = "%s_%s_%s_%s_%s" % (t.strftime("%Y%m%d-%H%M%S"), agent,
                                  _slug(coding_model, "coding_model"),
                                  _slug(target_model, "target_model"), _slug(task, "task"))
    created_at = t.isoformat(timespec="seconds")
    if cross_project:
        plan = [("compiler", base_id + "_compile", "compile"),
                ("dx_app", base_id + "_inference", "inference")]
    else:
        plan = [(repo, base_id, task)]

    made = []  # type: List[Dict[str, str]]
    comp_rel = None
    for r, sid, kind in plan:
        d = policy.root / dirs[r] / SESSION_DIRNAME / sid
        policy.require_session_dir(str(d))
        if d.exists():
            raise PolicyError("session dir already exists: %s" % d.relative_to(policy.root))
        d.mkdir(parents=True)
        rel = d.relative_to(policy.root).as_posix()
        meta = {"session_id": sid, "created_at": created_at, "model": target_model,
                "task": kind if cross_project else task, "agent": agent,
                "coding_model": coding_model, "status": "in_progress", "notes": notes,
                "created_by": "dx-agent-mcp"}
        if r == "compiler":
            comp_rel = rel
        if cross_project and r == "dx_app":
            meta["compiler_session"] = comp_rel
            meta["variants"] = ["sync"]
        (d / "session.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n",
                                        encoding="utf-8")
        (d / "session.log").write_text("[%s] session created by dx-agent-mcp\n" % created_at,
                                       encoding="utf-8")
        made.append({"repo": r, "session_id": sid, "path": rel})
    return {"created": made, "created_at": created_at,
            "sentinel_done": "[DX-AGENT-DEV: DONE (output-dir: %s)]" % made[-1]["path"],
            "rule": "write only inside these directories (Output Isolation HARD GATE)"}


def session_list(policy: Policy, limit: int = 20) -> Dict[str, object]:
    out = []
    for r, rel in _repo_dirs(policy).items():
        base = policy.root / rel / SESSION_DIRNAME
        if not base.is_dir():
            continue
        for d in base.iterdir():
            if d.is_dir():
                st = None
                sj = d / "session.json"
                if sj.is_file():
                    try:
                        st = json.loads(sj.read_text(encoding="utf-8")).get("status")
                    except ValueError:
                        st = "invalid session.json"
                out.append({"repo": r, "session_id": d.name, "status": st,
                            "path": d.relative_to(policy.root).as_posix()})
    out.sort(key=lambda x: x["session_id"], reverse=True)
    return {"count": len(out), "sessions": out[:max(1, int(limit))]}
