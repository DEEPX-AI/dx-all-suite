# SPDX-License-Identifier: Apache-2.0
"""Call tool implementations without the MCP SDK (debug CLI + Python 3.8 hosts)."""
from __future__ import annotations

from pathlib import Path
from typing import Dict

from .index import KnowledgeIndex
from .policy import Policy, PolicyError
from .tools import compile as _c, env as _e, kb as _k, model as _m, run as _r, session as _s, validate as _v


def call_tool(root: Path, name: str, args: Dict, allow_exec: bool = False, layout=None) -> Dict:
    idx = KnowledgeIndex(root, layout=layout)
    lay = idx.layout
    pol = Policy(idx.root, allow_exec=allow_exec, layout=lay)
    table = {
        "dx_kb_search": lambda **k: _k.kb_search(idx, **k),
        "dx_skill_get": lambda name, repo=None: (_k.skill_list(idx, repo) if name == "list"
                                                 else _k.skill_get(idx, name, repo)),
        "dx_model_resolve": lambda **k: _m.model_resolve(idx.root, layout=lay, **k),
        "dx_version_check": lambda **k: _e.version_check(idx.root, layout=lay, **k),
        "dx_device_status": lambda **k: _e.device_status(**k),
        "dx_session_create": lambda **k: _s.session_create(pol, **k),
        "dx_session_list": lambda **k: _s.session_list(pol, **k),
        "dx_validate": lambda **k: _v.validate_session(pol, **k),
        "dx_compile": lambda **k: _c.compile_model(pol, **k),
        "dx_run_model": lambda **k: _r.run_model(pol, **k),
        "dx_server_info": lambda: {"layout": lay.describe(), "policy": pol.describe(),
                                   "index": idx.stats()},
    }
    if name not in table:
        return {"error": "unknown tool", "tools": sorted(table)}
    try:
        return table[name](**args)
    except PolicyError as e:
        return {"error": "policy", "message": str(e)}
