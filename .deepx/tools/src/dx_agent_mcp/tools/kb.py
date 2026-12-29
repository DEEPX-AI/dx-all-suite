# SPDX-License-Identifier: Apache-2.0
"""dx_kb_search / dx_skill_get."""
from __future__ import annotations

import re
from typing import Dict, List, Optional

from ..index import KnowledgeIndex

_WORD = re.compile(r"[\w\-\.]+", re.U)

# When a skill exists in several repos, prefer the domain repo that owns it.
_SKILL_HOME = (
    ("dx-agent-compiler-", "compiler"),
    ("dx-agent-app-", "dx_app"),
    ("dx-agent-stream-", "dx_stream"),
    ("dx-agent-runtime-", "runtime"),
)


def _terms(q: str) -> List[str]:
    return [t.lower() for t in _WORD.findall(q) if len(t) > 1]


def kb_search(idx: KnowledgeIndex, query: str, repo: Optional[str] = None,
              kind: Optional[str] = None, limit: int = 10,
              snippet_lines: int = 6) -> Dict[str, object]:
    """Keyword search over every `.deepx/` section. Score = term hits, with a bonus
    for matches in the heading / file name / skill description. All terms must
    appear somewhere in the section (AND), falling back to OR when nothing matches."""
    if repo and repo not in idx.repos:
        lay = getattr(idx, "layout", None)
        r = {"error": "NOT_AVAILABLE", "feature": "repo_kb", "query": query, "results": [],
             "message": "repo %r is not in this workspace; available: %s"
                        % (repo, ", ".join(idx.repos) or "-")}
        if lay is not None and lay.mode != "suite":
            r["mode"] = lay.mode
            r["message"] += ". Other repos' .deepx knowledge needs a DX-AllSuite checkout."
        return r
    terms = _terms(query)
    if not terms:
        return {"query": query, "results": [], "note": "empty query"}
    limit = max(1, min(int(limit), 50))

    def run(require_all: bool) -> List[Dict[str, object]]:
        hits = []
        for d in idx.filter(repo, kind):
            head_blob = (d.rel + " " + d.title + " " + d.meta.get("description", "")).lower()
            for s in d.sections():
                body = "\n".join(s["lines"]).lower()  # type: ignore[arg-type]
                heading = str(s["heading"]).lower()
                present = [t for t in terms if t in body or t in head_blob]
                if not present or (require_all and len(present) < len(terms)):
                    continue
                score = sum(body.count(t) for t in terms)
                score += sum(5 for t in terms if t in heading)
                score += sum(3 for t in terms if t in head_blob)
                lines = s["lines"]  # type: ignore[assignment]
                first = next((i for i, l in enumerate(lines)
                              if any(t in l.lower() for t in terms)), 0)
                snip = lines[max(0, first - 1): first - 1 + snippet_lines] if first else lines[:snippet_lines]
                hits.append({
                    "score": score, "repo": d.repo, "kind": d.kind, "file": d.rel,
                    "uri": d.uri, "heading": s["heading"],
                    "line": int(s["start"]) + first,  # type: ignore[arg-type]
                    "snippet": "\n".join(snip).strip()[:800],
                })
        hits.sort(key=lambda h: (-int(h["score"]), h["repo"], h["file"]))  # type: ignore[arg-type]
        return hits

    hits = run(True)
    mode = "all-terms"
    if not hits:
        hits, mode = run(False), "any-term"
    return {"query": query, "match": mode, "total": len(hits), "results": hits[:limit]}


def _pick(name: str, docs: list, repo: Optional[str]):
    if repo:
        for d in docs:
            if d.repo == repo:
                return d
        return None
    for prefix, home in _SKILL_HOME:
        if name.startswith(prefix):
            for d in docs:
                if d.repo == home:
                    return d
    return docs[0]


def skill_list(idx: KnowledgeIndex, repo: Optional[str] = None) -> Dict[str, object]:
    out = []
    for name in sorted(idx.skills):
        docs = idx.skills[name]
        if repo and not any(d.repo == repo for d in docs):
            continue
        out.append({"name": name, "repos": [d.repo for d in docs],
                    "description": docs[0].meta.get("description", "")[:300]})
    return {"count": len(out), "skills": out}


def skill_get(idx: KnowledgeIndex, name: str, repo: Optional[str] = None) -> Dict[str, object]:
    """Return SKILL.md verbatim. If `name` is unknown, return close matches (routing)."""
    docs = idx.skills.get(name)
    if not docs:
        terms = _terms(name)
        cands = []
        for n, ds in idx.skills.items():
            blob = (n + " " + ds[0].meta.get("description", "")).lower()
            sc = sum(1 for t in terms if t in blob)
            if sc:
                cands.append((sc, n))
        cands.sort(key=lambda x: (-x[0], x[1]))
        return {"found": False, "name": name,
                "suggestions": [n for _, n in cands[:8]],
                "hint": "call dx_skill_get with one of the suggested names"}
    d = _pick(name, docs, repo)
    if d is None:
        return {"found": False, "name": name, "repo": repo,
                "available_in": [x.repo for x in docs]}
    return {"found": True, "name": name, "repo": d.repo, "uri": d.uri,
            "path": str(d.path.relative_to(idx.root)),
            "also_in": [x.repo for x in docs if x is not d],
            "description": d.meta.get("description", ""), "content": d.text}
