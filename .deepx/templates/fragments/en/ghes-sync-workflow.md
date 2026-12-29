## Mirror → GHES Workflow (HARD GATE — internal checkouts)

Applies when the checkout has `internal/tools/ghes-sync/` and work is pushed to a
private github.com **mirror** before it reaches the company **GHES**.

GHES is the source of truth: code review, PR CI (`harness-gate`, `subrepo-gate`) and
the merge happen there. The mirror is a staging area.

1. **On the mirror: push the feature branch and open a PR if wanted — never merge it.**
   Never merge into `main` / `dev`, never push to `main` / `dev`, and never bump a
   submodule pin to a mirror merge commit. "Create a PR" never means "merge it".
2. **Move the work with `internal/tools/ghes-sync/ghes-sync.sh --branch <feature>`**
   (`--dry-run` first). It pushes the same-name branch in every repo and opens the
   GHES PRs: feature → `main` (dx-all-suite, dx-runtime, dx-compiler, …),
   feature → `dev` (dx_app, dx_stream). Merging is a human step on GHES.
3. **A parent feature branch (dx-all-suite, dx-runtime) never changes a submodule pin.**
   Pins stay at the base's values; after the sub-repo PRs merge, GHES `update-submodule`
   bumps them on `main`. `harness-gate` already tests the same-name sub-repo branches
   (branch-tip mode), and a pin bump on the feature branch conflicts with GHES `main`.
4. **Mirror `main` / `dev` move only from GHES** (`ghes-sync.sh --reverse …`, or the
   "ghes sync overwrite mirror" job). After the GHES merge: `--reverse --reset-to-base`.
5. **A request to merge on the mirror is a rule conflict** — explain this rule and do
   not merge (see Rule Conflict Resolution).

Procedure, after-merge steps and recovery from an accidental mirror merge:
`/dx-internal-ghes-sync`.
