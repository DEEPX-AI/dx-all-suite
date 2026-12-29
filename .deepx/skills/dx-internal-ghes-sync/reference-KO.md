# dx-internal-ghes-sync — reference (KO)

도구: `internal/tools/ghes-sync/ghes-sync.sh` (+ `setup_remotes.sh`, `sync.conf`, gitignore된
`sync.override.conf`). 영문: `reference.md`. 도구 문서: `internal/tools/ghes-sync/README-KO.md`,
`QUICKGUIDE-KO.md`.

## 1. Repo, base, 순서

| Repo | 경로 | GHES base | push / PR 순서 |
|---|---|---|---|
| dx_app | `dx-runtime/dx_app` | `dev` | 1 |
| dx_stream | `dx-runtime/dx_stream` | `dev` | 2 |
| dx-runtime | `dx-runtime` | `main` | 3 |
| dx-compiler | `dx-compiler` | `main` | 4 |
| dx-all-suite | `.` | `main` | 마지막 |

nested repo를 먼저 push해야 상위 repo의 pin이 도달 가능합니다. 각 sub-repo PR의 `subrepo-gate`가
같은 이름의 dx-all-suite 브랜치를 clone하므로, PR은 모든 push가 끝난 뒤에 엽니다.

## 2. 명령 (GHES에 접속되는 PC에서, suite 루트 기준)

```bash
gh auth login --hostname gh.deepx.ai --with-token < ghes_pat.txt   # 또는 export GHES_SYNC_DST_TOKEN
gh auth setup-git --hostname gh.deepx.ai
bash internal/tools/ghes-sync/ghes-sync.sh --branch <feature> --print-config
bash internal/tools/ghes-sync/ghes-sync.sh --branch <feature> --dry-run
bash internal/tools/ghes-sync/ghes-sync.sh --branch <feature> --reviewers dci
```

GHES merge 후:

```bash
bash internal/tools/ghes-sync/ghes-sync.sh --branch <feature> --reverse --reset-to-base
# 양쪽 모두 접속되는 PC가 없으면:
#   GHES 쪽:       ... --reverse --pull-only --reset-to-base
#   github.com 쪽: ... --reverse --push-only --reset-to-base
```

## 3. dry-run 결과

| 결과 | 의미 | 조치 |
|---|---|---|
| CREATE / FAST-FORWARD | GHES에 브랜치를 새로 만들거나 앞으로 이동 | 정상 |
| UP-TO-DATE | push할 것 없음 | 정상 |
| DST-AHEAD | GHES 쪽이 더 앞섬 (예: update-branch merge) | 정상, 나중에 `--reverse`로 마무리 |
| DIVERGED | 양쪽에 서로 없는 commit이 있음 | 중단하고 보고, force 금지 |
| `gitlink … NOT reachable` | 상위 feature 브랜치가 pin을 bump함 (sync 대상 sub-repo 브랜치에 없는 commit) | pin bump commit 제거(§4) 후 재실행 |

push 후 GHES에서:

| 증상 | 원인 | 조치 |
|---|---|---|
| 상위 PR(suite, dx-runtime)이 submodule에서 conflict | feature 브랜치가 pin을 bump했고 GHES `main`도 자체 bump를 함 | pin bump commit 제거(§4), `git push --force-with-lease=<feature>:<예전 tip> ghes <새 tip>:refs/heads/<feature>` |
| sub-repo `subrepo-gate (push)`: `unresolved template variables ['{{FRAGMENT:…}}']`, 로그에 `suite branch … not found … using default` | suite 브랜치가 올라오기 전에(재시도 ~30초) gate가 돌아 suite `main`을 사용 | drift 아님 — `GH_HOST=gh.deepx.ai gh run rerun <id> --failed -R deepx/<repo>` |

## 4. mirror에 merge한 경우 복구 (2026-11-12에 실제로 한 절차)

전제: 사용자가 mirror 복구를 명시적으로 요청했고, merge 이후 mirror `main`/`dev`에 다른 push가 없음.

```bash
TS=$(date +%Y%m%d-%H%M%S)
# repo마다: <dir> <base> <현재 tip> <target = merge 직전 commit>
#   target = merge의 first parent (git log -1 --format=%P <merge>). suite에서 마지막
#   "ghes sync overwrite mirror" 이후 mirror에 직접 올린 commit이 있으면 그 sync commit.
git -C <dir> push mirror <현재>:refs/heads/backup/<base>/$TS
git -C <dir> push --force-with-lease=<base>:<현재> mirror <target>:refs/heads/<base>
```

그다음 상위 feature 브랜치(dx-runtime, 그다음 suite)에서 submodule pin bump commit을 모두
제거합니다. pin은 base 값 그대로 둡니다: sub-repo PR이 merge되면 GHES `update-submodule`이 올리고,
`harness-gate`는 같은 이름의 sub-repo 브랜치로 검사합니다(branch-tip mode). pin을 feature head로
다시 쓰면 상위 PR이 GHES `main`과 conflict 납니다 (2026-11-13).

```bash
git -C <dir> push mirror feature/<x>:refs/heads/backup/feature/<x>/$TS     # 먼저 백업
OLD=$(git -C <dir> rev-parse feature/<x>)
for c in $(git -C <dir> rev-list --reverse <base>..feature/<x>); do        # pin bump commit 목록
  git -C <dir> diff-tree --no-commit-id -r "$c" -- <subs> | grep -q . && git -C <dir> log -1 --format='%h %s' "$c"
done
git -C <dir> rebase --onto <c>^ <c> feature/<x>      # pin만 바꾼 commit마다 (다른 파일도 바꾼 commit은 gitlink만 빼도록 edit)
git -C <dir> diff --stat "$OLD" feature/<x>          # submodule 경로만 나와야 함
git -C <dir> push --force-with-lease=feature/<x>:"$OLD" mirror feature/<x>
```

repo마다 PR을 다시 엽니다(`gh pr create -R <mirror>/<repo> --base <main|dev> --head feature/<x>`).
본문에 "mirror에서 merge 금지"를 적고, `commits`/`changedFiles`가 예상과 맞는지 확인한 뒤 §2를
실행합니다. reset으로 빠졌지만 feature 브랜치에 들어 있는 mirror 직접 commit은 PR에 같이 실려
가므로, 사용자에게 알려 줍니다.
