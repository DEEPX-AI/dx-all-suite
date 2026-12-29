---
name: dx-internal-ghes-sync
description: 'Internal skill — move a feature branch from the private github.com mirror to the company GHES with internal/tools/ghes-sync/ghes-sync.sh:
  pre-flight (mirror PRs open, not merged; pins on feature heads), dry-run, push + GHES PRs (feature → main, → dev for dx_app/dx_stream),
  after-merge --reverse --reset-to-base, and recovery when something was merged on the mirror by mistake. Triggers (EN): "ghes
  sync", "sync to GHES", "open GHES PRs", "mirror to GHES", "merged on the mirror". Triggers (KO): "ghes sync", "GHES 동기화",
  "GHES PR 생성", "mirror에 merge 해버렸어".  <!-- KOREAN-OK: KO trigger phrases enable Korean-prompt auto-detection --> Explicit:
  /dx-internal-ghes-sync.'
---

<!-- AUTO-GENERATED from .deepx/ — DO NOT EDIT DIRECTLY -->
<!-- Source: .deepx/skills/dx-internal-ghes-sync/SKILL.md -->
<!-- Run: dx-agent-gen generate -->

# Skill: dx-internal-ghes-sync

> Internal-business skill (RIGID). Drives `internal/tools/ghes-sync/ghes-sync.sh` (tool README:
> `internal/tools/ghes-sync/README.md`). The rule it enforces is the `ghes-sync-workflow` fragment:
> **the mirror gets branches and PRs, never merges; GHES reviews, tests and merges.**
> Commands, outputs and the recovery script: `reference.md` / `reference-KO.md`.

## Pre-flight (STOP on failure)

1. `internal/tools/ghes-sync/` exists. Missing → this skill is internal-only; say so and stop.
2. Feature branch name (same in every repo). Ask if the user did not give it.
3. **Mirror state** — for each repo (dx_app, dx_stream, dx-runtime, dx-compiler, dx-all-suite):
   - `mirror/<feature>` exists and is pushed.
   - The feature PR on the mirror is **open, not merged** (`gh pr list -R <mirror>/<repo> --head <feature> --state all`).
     A MERGED row, or `mirror/<base>` containing a merge of `<feature>` → go to **Recovery** first.
   - Parent repos (dx-all-suite, dx-runtime) change no pin: `git diff --stat mirror/<base>...mirror/<feature> -- <subs>`
     is empty. A pin bump commit → **Recovery** (drop it); GHES `update-submodule` bumps pins after the merge.
4. GHES reachable from this machine (`curl -sI https://gh.deepx.ai`) and credentials set
   (`GHES_SYNC_DST_TOKEN`, or `gh auth login --hostname gh.deepx.ai --with-token` + `gh auth setup-git`).
   Not reachable → do not try alternatives; hand the user the commands in `reference.md` §2 and stop.

## Procedure

1. `ghes-sync.sh --branch <feature> --print-config` — confirm src = the mirror org, bases main/dev.
2. `ghes-sync.sh --branch <feature> --dry-run` — every repo must be CREATE / FAST-FORWARD / UP-TO-DATE
   and every gitlink reachable. DIVERGED or `gitlink … NOT reachable` → stop and report; never force.
3. Run for real (only when the user asked for the sync in this turn):
   `ghes-sync.sh --branch <feature> --reviewers dci`. It pushes all repos (nested first, suite last),
   then opens the GHES PRs.
4. Report the GHES PR URLs. The mirror PRs stay **open**; review, CI and merge are the user's on GHES.
5. A sub-repo `subrepo-gate (push)` that logs `suite branch '<feature>' not found … using default` ran
   before the suite branch landed (~30 s retry window) and fails on fragments only the feature branch
   has (`unresolved template variables ['{{FRAGMENT:…}}']`). Not drift: re-run that job (`gh run rerun
   <id> --failed`) once the suite branch is on GHES.

## After the GHES merge

1. Merge order on GHES: dx_app, dx_stream → dx-runtime → dx-compiler → dx-all-suite (parent last).
2. `ghes-sync.sh --branch <feature> --reverse --reset-to-base` (split into `--pull-only` on the GHES side
   and `--push-only` where github.com is pushable when no machine reaches both). This brings mirror
   main/dev and the feature branch to the GHES result.
3. Close the mirror PRs (do not merge them). Pins on main are bumped by GHES `update-submodule`
   (sub-repo push to `main` → `dispatch_updates` → parent), never by a feature-branch commit.

## Recovery — something was merged on the mirror

Follow `reference.md` §4 exactly: back up the current mirror `main`/`dev` to `backup/<base>/<ts>`,
reset them with `--force-with-lease` to the commit before the merge (first parent of the merge, or the
last "ghes sync overwrite mirror" commit for the suite), drop every pin bump commit from the parent
feature branches (`git rebase --onto <c>^ <c>`; a commit that also changes files loses only its
gitlink lines), re-open the PRs **without merging**, then run the Procedure. The same drop fixes a
GHES PR that conflicts on a pin; force the GHES branch by hand (forward sync never forces).
Force-pushing `main`/`dev` or a feature branch needs the user's explicit go-ahead in this conversation.

## Red flags — STOP

- `gh pr merge` on a mirror repo, or "merge it" read into "create a PR".
- `git push mirror …:main` / `…:dev`, or a pin bump to a mirror merge commit.
- A submodule pin bump commit on a parent feature branch (dx-all-suite, dx-runtime).
- `--force` / `--force-with-lease` / `--reset-to-base` used to get past a DIVERGED or conflict row.
- Running the real sync when GHES is unreachable "to see what happens", or with another person's token.
