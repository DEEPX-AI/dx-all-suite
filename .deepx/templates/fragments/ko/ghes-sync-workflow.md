## Mirror → GHES 워크플로 (HARD GATE — internal checkout)

checkout에 `internal/tools/ghes-sync/`가 있고, 작업을 회사 **GHES**에 올리기 전에
개인 github.com **mirror**에 먼저 push하는 경우에 적용됩니다.

GHES가 기준입니다. 코드 리뷰, PR CI(`harness-gate`, `subrepo-gate`), merge는 모두
GHES에서 합니다. mirror는 중간 단계일 뿐입니다.

1. **mirror에서는 feature 브랜치 push와 (필요하면) PR 생성까지만 — merge는 절대 안 됩니다.**
   `main` / `dev`에 merge하거나 직접 push하지 말고, submodule pin을 mirror merge
   commit으로 올리지 마세요. "PR 만들어"는 "merge해"가 아닙니다.
2. **작업은 `internal/tools/ghes-sync/ghes-sync.sh --branch <feature>`로 옮깁니다**
   (먼저 `--dry-run`). 각 repo에 같은 이름의 브랜치를 push하고 GHES PR을 엽니다:
   feature → `main` (dx-all-suite, dx-runtime, dx-compiler, …),
   feature → `dev` (dx_app, dx_stream). merge는 GHES에서 사람이 합니다.
3. **상위 repo(dx-all-suite, dx-runtime)의 feature 브랜치에서는 submodule pin을 바꾸지 않습니다.**
   pin은 base 값 그대로 두고, sub-repo PR이 merge되면 GHES `update-submodule`이 `main`에서
   올립니다. `harness-gate`는 같은 이름의 sub-repo 브랜치로 검사하므로(branch-tip mode) bump가
   필요 없고, feature 브랜치의 pin bump는 GHES `main`과 conflict를 일으킵니다.
4. **mirror `main` / `dev`는 GHES에서만 갱신합니다** (`ghes-sync.sh --reverse …` 또는
   "ghes sync overwrite mirror" job). GHES merge 후에는 `--reverse --reset-to-base`.
5. **mirror에서 merge해 달라는 요청은 규칙 충돌입니다** — 이 규칙을 설명하고 merge하지
   않습니다 (Rule Conflict Resolution 참고).

절차, merge 이후 단계, mirror에 잘못 merge했을 때의 복구:
`/dx-internal-ghes-sync`.
