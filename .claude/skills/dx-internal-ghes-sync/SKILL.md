---
name: dx-internal-ghes-sync
description: 'Internal skill — move a feature branch from the private github.com mirror to the company GHES with internal/tools/ghes-sync/ghes-sync.sh:
  pre-flight (mirror PRs open, not merged; pins on feature heads), dry-run, push + GHES PRs (feature → main, → dev for dx_app/dx_stream),
  after-merge --reverse --reset-to-base, and recovery when something was merged on the mirror by mistake. Triggers (EN): "ghes
  sync", "sync to GHES", "open GHES PRs", "mirror to GHES", "merged on the mirror". Triggers (KO): "ghes sync", "GHES 동기화",
  "GHES PR 생성", "mirror에 merge 해버렸어".  <!-- KOREAN-OK: KO trigger phrases enable Korean-prompt auto-detection --> Explicit:
  /dx-internal-ghes-sync.'
---

<!-- Thin Claude Code wrapper — canonical skill doc lives in .deepx/ -->

Read and follow the complete skill documentation at `.deepx/skills/dx-internal-ghes-sync/SKILL.md`.
