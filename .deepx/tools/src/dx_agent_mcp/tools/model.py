# SPDX-License-Identifier: Apache-2.0
"""dx_model_resolve — model name -> registry entry, local .dxnn path, ModelZoo URL.
Never downloads (offline / closed-network guarantee); returns the URL and the
repo's own download command instead."""
from __future__ import annotations

import difflib
import json
import re
from pathlib import Path
from typing import Dict, List, Optional

# Suite-mode defaults (kept for compatibility); live paths come from Layout.
REGISTRY = "dx-runtime/dx_app/config/model_registry.json"
MANIFEST = "dx-runtime/dx_app/scripts/modelzoo_manifest.json"
LOCAL_MODEL_DIRS = ("dx-runtime/dx_app/assets/models", "dx-runtime/dx_stream/assets/models",
                    "assets/models")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _load(root: Path, rel: str) -> list:
    p = root / rel
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return []
    return data if isinstance(data, list) else []


def _stream_list(root: Path, rel: Optional[str]) -> list:
    """dx_stream/model_list.json ({"version", "models": [file.dxnn, ...]}) -> registry-like rows."""
    if not rel or not (root / rel).is_file():
        return []
    try:
        data = json.loads((root / rel).read_text(encoding="utf-8"))
    except ValueError:
        return []
    files = data.get("models", []) if isinstance(data, dict) else []
    return [{"model_name": f.replace(".dxnn", ""), "dxnn_file": f} for f in files if isinstance(f, str)]


def model_resolve(root: Path, name: str, limit: int = 5, layout=None) -> Dict[str, object]:
    from ..layout import Layout, detect_layout
    root = Path(root)
    if layout is None:
        layout = Layout("suite", root) if (root / "dx-runtime").is_dir() else detect_layout(root)
    root = layout.root
    if not layout.supports("model_registry"):
        r = layout.not_available("model_registry")
        r.update(query=name, match="none", count=0, results=[])
        return r
    reg_rel, man_rel, stream_rel = layout.model_registry, layout.modelzoo_manifest, layout.stream_model_list
    reg = _load(root, reg_rel) if reg_rel else []
    man = _load(root, man_rel) if man_rel else []
    reg_src = reg_rel if reg else None
    if not reg:
        reg = _stream_list(root, stream_rel)
        reg_src = stream_rel if reg else None
    by_file = {}  # type: Dict[str, dict]
    for m in man:
        url = m.get("dxnn_url") or ""
        by_file[_norm(url.rsplit("/", 1)[-1].replace(".dxnn", ""))] = m

    q = _norm(name.replace(".dxnn", ""))
    keys = {}  # type: Dict[str, List[dict]]
    for e in reg:
        for k in (e.get("model_name"), e.get("variant"), e.get("original_name"),
                  (e.get("dxnn_file") or "").replace(".dxnn", "")):
            if k:
                keys.setdefault(_norm(str(k)), []).append(e)

    exact = keys.get(q, [])
    match = "exact"
    if not exact:
        pref = [e for k, es in keys.items() if k.startswith(q) for e in es]
        if pref:
            exact, match = pref, "prefix"
    if not exact:
        close = difflib.get_close_matches(q, list(keys), n=limit, cutoff=0.6)
        exact, match = [e for k in close for e in keys[k]], "fuzzy"

    seen, results = set(), []
    for e in exact:
        mid = e.get("model_name")
        if mid in seen:
            continue
        seen.add(mid)
        fname = e.get("dxnn_file") or ""
        zoo = by_file.get(_norm(fname.replace(".dxnn", "")))
        local = [str((root / d / fname).relative_to(root)) for d in layout.local_model_dirs
                 if fname and (root / d / fname).is_file()]
        results.append({
            "model_name": mid, "original_name": e.get("original_name"),
            "dxnn_file": fname, "task": e.get("task"), "family": e.get("family"),
            "postprocessor": e.get("postprocessor"),
            "input": [e.get("input_width"), e.get("input_height")],
            "config": e.get("config"), "supported": e.get("supported"),
            "published": e.get("published"), "alias_of": e.get("alias_of"),
            "local_paths": local,
            "modelzoo": ({"name": zoo.get("name"), "category": zoo.get("category"),
                          "dxnn_url": zoo.get("dxnn_url"), "json_url": zoo.get("json_url")}
                         if zoo else None),
            "download_hint": layout.download_hint() if not local else None,
        })
        if len(results) >= limit:
            break
    return {"query": name, "match": match if results else "none", "count": len(results),
            "mode": layout.mode, "registry": reg_src, "manifest": man_rel if man else None,
            "results": results}
