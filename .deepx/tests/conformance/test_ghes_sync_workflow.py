# SPDX-License-Identifier: Apache-2.0
"""Mirror → GHES workflow rule and the dx-internal-ghes-sync skill reach the suite KB.

2026-11-12: the DXM1-2543 PRs were merged on the github.com mirror, skipping GHES
review and PR CI. Nothing in the agent-loaded instructions said "mirror = PR only";
these tests keep that rule and its skill in place.
"""
from __future__ import annotations

import re

import pytest

from .conftest import SUITE_ROOT

EN_FILES = ["CLAUDE.md", "AGENTS.md", ".github/copilot-instructions.md"]
KO_FILES = ["CLAUDE-KO.md", "AGENTS-KO.md", ".github/copilot-instructions-KO.md"]
SKILL = "dx-internal-ghes-sync"
SKILL_DIR = SUITE_ROOT / ".deepx" / "skills" / SKILL


@pytest.mark.parametrize("rel", EN_FILES)
def test_en_instructions_carry_the_workflow_rule(rel):
    text = (SUITE_ROOT / rel).read_text(encoding="utf-8")
    assert "## Mirror → GHES Workflow" in text, f"{rel}: ghes-sync-workflow section missing"
    assert "never merge" in text, f"{rel}: the no-merge-on-mirror rule is missing"
    assert f"/{SKILL}" in text, f"{rel}: the rule must point at /{SKILL}"
    # 2026-11-13: a pin bump on the suite feature branch conflicted with GHES main's own bumps
    assert "never changes a submodule pin" in text, f"{rel}: the no-pin-bump rule is missing"
    assert "pins point at the sub-repo feature heads" not in text, f"{rel}: stale pin rule still present"


@pytest.mark.parametrize("rel", KO_FILES)
def test_ko_instructions_carry_the_workflow_rule(rel):
    text = (SUITE_ROOT / rel).read_text(encoding="utf-8")
    assert "## Mirror → GHES 워크플로" in text, f"{rel}: ghes-sync-workflow section missing"
    assert f"/{SKILL}" in text, f"{rel}: the rule must point at /{SKILL}"
    assert "submodule pin을 바꾸지 않습니다" in text, f"{rel}: the no-pin-bump rule is missing"
    assert "feature 브랜치 head를 가리킵니다" not in text, f"{rel}: stale pin rule still present"


def test_skill_recovery_drops_pin_bumps_instead_of_rewriting():
    for name in ("SKILL.md", "reference.md", "reference-KO.md"):
        text = (SKILL_DIR / name).read_text(encoding="utf-8")
        assert "filter-branch" not in text, f"{SKILL}/{name}: recovery still rewrites pins to feature heads"
        assert "rebase --onto" in text, f"{SKILL}/{name}: recovery must drop the pin bump commits"


def test_skill_files_exist():
    for name in ("SKILL.md", "reference.md", "reference-KO.md"):
        assert (SKILL_DIR / name).is_file(), f"{SKILL}/{name} missing"
    head = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")[:400]
    assert re.search(rf"^name:\s*{SKILL}\s*$", head, re.M), "SKILL.md frontmatter name mismatch"


def test_skill_is_routed_and_generated():
    router = (SUITE_ROOT / ".deepx" / "skills" / "dx-skill-router" / "SKILL.md").read_text(encoding="utf-8")
    assert f"`{SKILL}`" in router, f"dx-skill-router does not list {SKILL}"
    assert (SUITE_ROOT / ".claude" / "skills" / SKILL / "SKILL.md").is_file(), (
        f".claude/skills/{SKILL}/SKILL.md not generated — run dx-agent-gen generate"
    )
