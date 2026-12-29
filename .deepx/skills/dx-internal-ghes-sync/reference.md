# dx-internal-ghes-sync — reference

Tool: `internal/tools/ghes-sync/ghes-sync.sh` (+ `setup_remotes.sh`, `sync.conf`, gitignored
`sync.override.conf`). Korean: `reference-KO.md`. Tool docs: `internal/tools/ghes-sync/README.md`,
`QUICKGUIDE.md`.

## 1. Repos, bases, order

| Repo | Path | GHES base | Push / PR order |
|---|---|---|---|
| dx_app | `dx-runtime/dx_app` | `dev` | 1 |
| dx_stream | `dx-runtime/dx_stream` | `dev` | 2 |
| dx-runtime | `dx-runtime` | `main` | 3 |
| dx-compiler | `dx-compiler` | `main` | 4 |
| dx-all-suite | `.` | `main` | last |

Nested repos are pushed first so a parent's pins are reachable; all pushes happen before any PR is
opened because each sub-repo PR's `subrepo-gate` clones the same-name dx-all-suite branch.

## 2. Commands (run from the suite root on a machine that reaches GHES)

```bash
gh auth login --hostname gh.deepx.ai --with-token < ghes_pat.txt   # or export GHES_SYNC_DST_TOKEN
gh auth setup-git --hostname gh.deepx.ai
bash internal/tools/ghes-sync/ghes-sync.sh --branch <feature> --print-config
bash internal/tools/ghes-sync/ghes-sync.sh --branch <feature> --dry-run
bash internal/tools/ghes-sync/ghes-sync.sh --branch <feature> --reviewers dci
```

After the GHES merge:

```bash
bash internal/tools/ghes-sync/ghes-sync.sh --branch <feature> --reverse --reset-to-base
# no machine reaches both sides:
#   GHES side:      ... --reverse --pull-only --reset-to-base
#   github.com side: ... --reverse --push-only --reset-to-base
```

## 3. Dry-run rows

| Row | Meaning | Action |
|---|---|---|
| CREATE / FAST-FORWARD | branch will be created / advanced on GHES | ok |
| UP-TO-DATE | nothing to push | ok |
| DST-AHEAD | GHES has more (e.g. update-branch merge) | ok; finish with `--reverse` later |
| DIVERGED | both sides have commits the other lacks | stop, report; never force |
| `gitlink … NOT reachable` | a parent feature branch bumped a pin (to a commit not on the synced sub-repo branch) | drop the pin bump commit (§4), rerun |

After the push, on GHES:

| Symptom | Cause | Action |
|---|---|---|
| parent PR (suite, dx-runtime) conflicts on a submodule | the feature branch bumped a pin; GHES `main` bumped its own | drop the pin bump commit (§4), `git push --force-with-lease=<feature>:<old tip> ghes <new tip>:refs/heads/<feature>` |
| sub-repo `subrepo-gate (push)`: `unresolved template variables ['{{FRAGMENT:…}}']`, log says `suite branch … not found … using default` | the gate ran before the suite branch landed (~30 s retry window) and used suite `main` | not drift — `GH_HOST=gh.deepx.ai gh run rerun <id> --failed -R deepx/<repo>` |

## 4. Recovery from a mirror merge (what was done on 2026-11-12)

Preconditions: the user explicitly asked to restore the mirror; nothing new was pushed to the mirror
`main`/`dev` after the merge.

```bash
TS=$(date +%Y%m%d-%H%M%S)
# per repo: <dir> <base> <current tip> <target = commit before the merge>
#   target = first parent of the merge (git log -1 --format=%P <merge>), or for the suite the last
#   "ghes sync overwrite mirror" commit if direct mirror commits followed it.
git -C <dir> push mirror <current>:refs/heads/backup/<base>/$TS
git -C <dir> push --force-with-lease=<base>:<current> mirror <target>:refs/heads/<base>
```

Then drop every submodule pin bump commit from the parent feature branches (dx-runtime, then the
suite). Pins stay at the base's values: GHES `update-submodule` bumps them after the sub-repo PRs
merge, and `harness-gate` tests the same-name sub-repo branches (branch-tip mode). Rewriting the pins to
the feature heads instead leaves the parent PR conflicting with GHES `main` (2026-11-13).

```bash
git -C <dir> push mirror feature/<x>:refs/heads/backup/feature/<x>/$TS     # back up first
OLD=$(git -C <dir> rev-parse feature/<x>)
for c in $(git -C <dir> rev-list --reverse <base>..feature/<x>); do        # list the pin bump commits
  git -C <dir> diff-tree --no-commit-id -r "$c" -- <subs> | grep -q . && git -C <dir> log -1 --format='%h %s' "$c"
done
git -C <dir> rebase --onto <c>^ <c> feature/<x>      # per pin-only commit (a mixed commit: edit it to drop the gitlink)
git -C <dir> diff --stat "$OLD" feature/<x>          # expect only the submodule paths
git -C <dir> push --force-with-lease=feature/<x>:"$OLD" mirror feature/<x>
```

Re-open one PR per repo (`gh pr create -R <mirror>/<repo> --base <main|dev> --head feature/<x>`),
say "do not merge on the mirror" in the body, check `commits`/`changedFiles` look right, then run §2.
A direct mirror commit that the reset drops but the feature branch contains rides along in the PR —
mention it to the user.
