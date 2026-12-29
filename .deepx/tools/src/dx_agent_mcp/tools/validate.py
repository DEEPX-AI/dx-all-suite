# SPDX-License-Identifier: Apache-2.0
"""dx_validate — session artifact checks. Reuses each repo's existing validator
(`.deepx/scripts/validate_app.py`) instead of re-implementing rules."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List

from ..policy import SESSION_DIRNAME, Policy
from .session import AGENTS

COMMON_ARTIFACTS = ("config.json", "session.json", "README.md", "setup.sh", "run.sh", "session.log")
_TZ = re.compile(r"[+-]\d{2}:\d{2}$")


def _owner(policy: Policy, sdir: Path) -> str:
    rel = sdir.relative_to(policy.root).parts
    i = rel.index(SESSION_DIRNAME)
    return "/".join(rel[:i]) or "."


def _check(name, ok, msg="", severity="error"):
    return {"name": name, "passed": bool(ok), "message": msg, "severity": severity}


def validate_session(policy: Policy, session_path: str, smoke_test: bool = False,
                     strict: bool = False, timeout: int = 300) -> Dict[str, object]:
    if smoke_test:  # the repo validators then import / run session code (gst-launch, *_sync.py)
        policy.require_exec("dx_validate smoke_test")
    sdir = policy.require_session_dir(session_path)
    if not sdir.is_dir():
        return {"session": session_path, "verdict": "FAIL",
                "checks": [_check("exists", False, "session dir not found")]}
    # climb to the session root (…/dx-agent-dev/<id>)
    parts = sdir.relative_to(policy.root).parts
    i = parts.index(SESSION_DIRNAME)
    sdir = policy.root.joinpath(*parts[:i + 2])
    owner = _owner(policy, sdir)
    checks = []  # type: List[Dict[str, object]]

    sj = sdir / "session.json"
    meta = {}
    if sj.is_file():
        try:
            meta = json.loads(sj.read_text(encoding="utf-8"))
            checks.append(_check("session.json:parse", True))
        except ValueError as e:
            checks.append(_check("session.json:parse", False, str(e)))
    else:
        checks.append(_check("session.json:exists", False, "missing session.json (R47)"))
    if meta:
        checks.append(_check("session.json:session_id", meta.get("session_id") == sdir.name,
                             "session_id=%r dir=%r" % (meta.get("session_id"), sdir.name)))
        checks.append(_check("session.json:agent", meta.get("agent") in AGENTS,
                             "agent=%r (R47 requires one of %s)" % (meta.get("agent"), "/".join(AGENTS))))
        ca = str(meta.get("created_at", ""))
        checks.append(_check("session.json:created_at_tz", bool(_TZ.search(ca)),
                             "created_at=%r must carry a +HH:MM offset" % ca))
        if sdir.name.endswith("_inference"):
            cs = meta.get("compiler_session")
            checks.append(_check("session.json:compiler_session",
                                 bool(cs) and (policy.root / str(cs)).is_dir(),
                                 "compiler_session=%r" % cs))
    sev = "error" if strict else "warning"
    for a in COMMON_ARTIFACTS:
        checks.append(_check("artifact:%s" % a, (sdir / a).exists(), "", sev))

    delegated = []
    # Only a known workspace repo's own validator runs (require_session_dir already
    # refused sessions elsewhere); a directory merely *named* dx_app never qualifies.
    key = policy.repo_key(owner)
    validator = policy.root / owner / ".deepx" / "scripts" / "validate_app.py"
    if validator.is_file() and key in ("dx_app", "dx_stream", "runtime"):
        if key == "dx_stream":
            targets = [p for p in sorted(sdir.glob("*")) if p.suffix in (".py", ".sh")
                       and p.name not in ("setup.sh", "run.sh")]
            argsets = [[str(p), "--json"] + (["--smoke-test"] if smoke_test else []) for p in targets]
        else:
            argsets = [[str(sdir), "--json"] + (["--strict"] if strict else [])
                       + (["--smoke-test"] if smoke_test else [])]
        for args in argsets:
            cmd = [sys.executable, str(validator)] + args
            try:
                r = subprocess.run(cmd, cwd=str(policy.root / owner), stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, universal_newlines=True, timeout=timeout)
                try:
                    rep = json.loads(r.stdout)
                except ValueError:
                    rep = {"raw": r.stdout[-3000:], "stderr": r.stderr[-1500:]}
                delegated.append({"cmd": " ".join(cmd[1:]), "exit": r.returncode, "report": rep})
                checks.append(_check("repo-validator:%s" % Path(args[0]).name, r.returncode == 0,
                                     "exit=%d" % r.returncode))
            except subprocess.TimeoutExpired:
                checks.append(_check("repo-validator", False, "timeout %ss" % timeout))
    errors = [c for c in checks if not c["passed"] and c["severity"] == "error"]
    warns = [c for c in checks if not c["passed"] and c["severity"] == "warning"]
    return {"session": sdir.relative_to(policy.root).as_posix(), "owner_repo": owner,
            "owner_key": key,
            "verdict": "FAIL" if errors else "PASS",
            "errors": len(errors), "warnings": len(warns), "checks": checks,
            "delegated": delegated}
