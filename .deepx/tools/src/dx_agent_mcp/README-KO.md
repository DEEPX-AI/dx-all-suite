# dx-agent-mcp — DEEPX 로컬 MCP 서버 (Beta)

`dx-agent-mcp`는 dx-agent-dev 지식베이스(DX-AllSuite 안의 모든 `.deepx/`, **git submodule 안쪽 포함**)와
검증 도구를 **로컬 stdio MCP 서버**로 제공합니다. Claude Code · GitHub Copilot · Cursor · OpenCode · Codex가
같은 tool을 호출합니다.

* 로컬 전용 — stdio 전송, 네트워크 접근 없음 (ModelZoo는 URL만 반환하고 내려받지 않음)
* Read tool은 항상 켜짐. 실행 tool(`dx_compile`, `dx_run_model`)은 `--allow-exec`로 시작할 때만 켜짐
* 쓰기는 workspace repo의 `<repo>/dx-agent-dev/<session_id>/` 안으로만 (Output Isolation HARD GATE).
  세션 안의 symlink를 통해서는 쓰지 않음
* `CLAUDE.md` / `AGENTS.md` / `copilot-instructions.md`를 **대체하지 않습니다.** 그 파일의 HARD GATE는
  그대로 적용되고, 서버는 같은 규칙에 대해 더 빠르고 정확한 답을 줍니다.

## 사전 조건

| 필요 | 용도 | 확인 |
|---|---|---|
| Python 3.10 이상 | MCP SDK (`mcp>=1.2,<2`) | `python3 --version` |
| DX-AllSuite checkout, **또는** dx-runtime / dx_app / dx_stream / dx-compiler 중 하나 | 지식베이스 | `ls .deepx` |
| `PATH`의 `dxcom` (DX-COM) | `dx_compile`만 | `dxcom -h` |
| `PATH`의 `run_model`, `dxrt-cli` + DX-M1 (`/dev/dxrt0`) | `dx_run_model`, `dx_device_status` | `dxrt-cli -s` |

DX-COM과 DX-RT는 `docs/source/04_Version_Compatibility.md`의 **같은 릴리스 행**이어야 합니다. 더 새로운
DX-COM이 만든 `.dxnn`은 이전 DX-RT가 거부합니다(`Model file format version 9 is not supported`).
지금 어느 행인지는 `dx_version_check`가 알려 줍니다.

## 빠른 시작 (5분)

```bash
cd dx-all-suite
python3 -m venv ~/.venvs/dx-agent-mcp && . ~/.venvs/dx-agent-mcp/bin/activate
pip install "./.deepx/tools[mcp]"
dx-agent-mcp detect                      # {"mode": "suite", "root": ".../dx-all-suite", ...}
dx-agent-mcp index                       # repo 5개, 문서 약 300개, 스킬 약 30개
dx-agent-mcp call dx_model_resolve '{"name": "yolov8n"}'
dx-agent-mcp client-config claude > .mcp.json
claude mcp list                          # dx-agent: dx-agent-mcp serve - ⏸ Pending approval
claude                                   # 처음 한 번 project 서버 승인 → `claude mcp list`가 ✓ Connected
```

그다음 에이전트에게 *"dx_server_info를 호출해서 mode와 exec 허용 여부를 알려줘"* 라고 요청합니다.
tool 결과로 답하면(mode `suite`, `allow_exec: false`) 연결된 것입니다.

## 작업 공간 모드 (sub-repo 단독 checkout)

repo 하나만 받아도 서버가 동작합니다. 클라이언트 작업 폴더에서 위로 올라가며 루트를 찾습니다
(`--root` / `DX_AGENT_ROOT` 지정 가능, `DX_SUITE_ROOT`도 계속 인식).

| 모드 | 판정 조건 | KB 범위 | suite 전용 기능 |
|------|-----------|---------|-----------------|
| `suite` | `.deepx/` + `dx-runtime/` | 5개 repo 전체 | 사용 가능 |
| `runtime` | dx-runtime (`.deepx/` + `dx_rt/` 등) | dx-runtime + 받아 둔 dx_app / dx_stream | `cross_project`, 버전 매트릭스 → `NOT_AVAILABLE` |
| `standalone` | 가장 가까운 `.deepx/` (dx_app / dx_stream / dx-compiler) | 그 repo | `cross_project`, 버전 매트릭스, 다른 repo KB → `NOT_AVAILABLE` |

suite가 항상 우선합니다. `dx-all-suite/dx-runtime/dx_app`에서 열면 이전처럼 suite로 잡힙니다.
standalone 모드에서 세션은 `./dx-agent-dev/<session_id>/`에 만들어지고, 모델은
`config/model_registry.json`(dx_app) 또는 `model_list.json`(dx_stream)에서 찾으며,
`dx_version_check`는 그 checkout의 `release.ver`만 보고합니다.

```bash
# suite를 clone하지 않고 서버만 설치한 뒤, 예를 들어 dx_app 단독 clone 안에서 사용
pip install "dx-agent-dev-gen[mcp] @ git+https://github.com/DEEPX-AI/dx-all-suite#subdirectory=.deepx/tools"
cd dx_app && dx-agent-mcp detect       # {"mode": "standalone", "primary_repo": "dx_app", ...}
dx-agent-mcp client-config claude > .mcp.json
```

## 클라이언트 연결

```bash
dx-agent-mcp client-config claude    > .mcp.json             # Claude Code
dx-agent-mcp client-config cursor    > .cursor/mcp.json      # Cursor
dx-agent-mcp client-config copilot   > .vscode/mcp.json      # GitHub Copilot (VS Code)
dx-agent-mcp client-config opencode                          # ~/.config/opencode/opencode.json에 병합
dx-agent-mcp --root "$PWD" client-config codex >> ~/.codex/config.toml   # Codex (전역 설정: 절대 경로 사용)
```

`copilot` 타깃은 VS Code 형식(`"servers"`)입니다. **GitHub Copilot CLI**(`copilot`)는
`~/.copilot/mcp-config.json`(또는 `--additional-mcp-config @file`)을 다른 형식으로 읽습니다 —
`"mcpServers"`, `"type": "local"`, `"tools"` 목록:

```json
{"mcpServers": {"dx-agent": {"type": "local", "command": "dx-agent-mcp", "args": ["serve"],
  "env": {"DX_AGENT_ROOT": "/abs/path/to/dx-all-suite"}, "tools": ["*"]}}}
```

파일이 이미 있으면 덮어쓰지 말고 `dx-agent` 항목만 병합합니다.
suite에서 `.mcp.json`, `.cursor/mcp.json`, `.vscode/`는 git ignore 대상입니다 — 생성된 항목에 이 PC의 절대
경로가 들어가기 때문입니다. repo의 `opencode.json`은 공유용으로 커밋된 파일이므로 OpenCode 항목은 전역 설정
`~/.config/opencode/opencode.json`에 넣습니다.
클라이언트는 `dx-agent-mcp`를 이름으로 실행하므로 클라이언트의 `PATH`에 있어야 합니다. venv를 켠 셸이 아니라
데스크톱 메뉴에서 클라이언트를 실행한다면 절대 경로를 씁니다:
`dx-agent-mcp client-config claude --command ~/.venvs/dx-agent-mcp/bin/dx-agent-mcp`.

**연결 확인** — 어느 클라이언트든 에이전트의 tool 목록에 `dx_kb_search`, `dx_skill_get` 등이 보입니다
(Claude Code에서는 `mcp__dx-agent__dx_kb_search`). Claude Code는 `claude mcp list`와 `/mcp`로도 확인할 수
있습니다. 에이전트에게 `dx_server_info`를 호출하게 해서 루트와 정책을 확인합니다.

| 클라이언트 | 대화 없이 확인 | 처음 쓸 때 승인 |
|---|---|---|
| Claude Code | `claude mcp list` → `dx-agent … ✓ Connected` | 프로젝트 `.mcp.json`은 `/mcp`에서 승인하기 전까지 *Pending approval* |
| Cursor CLI | `cursor-agent mcp list` → `dx-agent: not loaded (needs approval)` | `cursor-agent mcp enable dx-agent`, 또는 첫 대화에서 승인 |
| OpenCode | `opencode mcp list` → `✓ dx-agent connected` | 없음 |
| Codex | `codex mcp list` → `dx-agent … enabled` | `codex exec`(승인 `never`)에서는 *requires approval*로 실패 → tool마다 승인: `[mcp_servers.dx-agent.tools.dx_kb_search]` `approval_mode = "approve"` |
| Copilot CLI | `copilot` 안에서 `/mcp` | `-p` 모드에서는 tool마다 `--allow-tool 'dx-agent(dx_kb_search)'` |

### 실행 tool 켜기 (`dx_compile`, `dx_run_model`)

1. `--allow-exec`로 설정 생성: `dx-agent-mcp client-config claude --allow-exec > .mcp.json`
2. `dxcom`과 `run_model`이 **서버 프로세스**에 보이게 합니다. 서버는 클라이언트의 환경 변수를 물려받습니다.
   DX-COM venv를 켠 셸에서 클라이언트를 실행하거나, 생성된 파일의 `env` 블록에 `PATH`를 넣습니다. 예:
   `"PATH": "/home/me/dx-compiler-venv/bin:/usr/local/bin:/usr/bin:/bin"`
3. 클라이언트를 다시 시작하고 `dx_server_info` → `"allow_exec": true` 확인

compile·benchmark 결과는 항상 `<session>/output/`에, 실제 사용한 DX-COM config는 `<session>/config.json`에
저장됩니다(상대 경로 `default_loader.dataset_path`는 config 파일 폴더부터 위로 찾고, `calib_dir`를 주면 그것이
우선). 실행한 명령과 출력은 `<session>/session.log`에 덧붙습니다.

## 권장 에이전트 흐름

1. `dx_skill_get("dx-skill-router")` — 이어서 router가 지정하는 process skill (MCP prompt로도 제공)
2. `dx_kb_search` / `dx_skill_get` — API와 규칙을 추측하지 않고 확인
3. `dx_model_resolve` — registry 항목, 로컬 `.dxnn`, ModelZoo URL
4. `dx_version_check`, `dx_device_status` — SDK 버전을 섞거나 NPU에서 실행하기 전에
5. `dx_session_create` — Output Isolation 디렉터리 (`cross_project=true` = compile + inference 쌍)
6. (exec 켬) `dx_compile` → `dx_run_model` — 실제 DX-COM / DX-RT, 세션에 기록
7. `dx_validate` — DONE 전에 `session.json`, 필수 산출물, repo 자체 validator 확인

## Tool

| Tool | 종류 | 동작 |
|---|---|---|
| `dx_kb_search` | read | 모든 `.deepx/` 섹션(skills, agents, memory, toolsets, knowledge, instructions, docs, prompts, templates) 키워드 검색 |
| `dx_skill_get` | read | SKILL.md 원문. 모르는 이름 → 라우팅 제안. `name="list"`로 스킬 목록 |
| `dx_model_resolve` | read | 모델 이름 → `model_registry.json` 항목, 로컬 `.dxnn`, ModelZoo URL |
| `dx_version_check` | read | `release.ver` + `dxcom`/`dxrt-cli` 버전을 `docs/source/04_Version_Compatibility.md`와 비교 |
| `dx_device_status` | read | `/dev/dxrt*`, 커널 모듈, `dxrt-cli -s` |
| `dx_session_create` | action (켜짐) | `dx-agent-dev/<YYYYMMDD-HHMMSS>_<agent>_<coding_model>_<target>_<task>/` + `session.json`. `cross_project=true`면 R41 compile/inference 쌍 |
| `dx_session_list` | read | 전체 repo의 세션 목록 |
| `dx_validate` | action (켜짐) | `session.json`(R47), 필수 산출물, 이어서 repo 자체 `.deepx/scripts/validate_app.py --json`. `smoke_test=true`는 세션 코드를 실행하므로 `--allow-exec` 필요 |
| `dx_compile` | exec (**opt-in**) | `dxcom -m … -c <session>/config.json -o <session>/output`. config가 없으면 최소 config 생성. 옵션 허용 목록 |
| `dx_run_model` | exec (**opt-in**) | `run_model -m <dxnn> -t <s> -v [--use-ort]` → FPS / latency / NPU time. DX-RT 오류는 `error` + `hint` |
| `dx_server_info` | read | 버전, 정책, index 통계 |

Resource: 인덱스된 모든 파일을 `deepx://<repo>/<path>`로, 그리고 `deepx://index`.
Prompt: `dx-skill-router`, `dx-agent-brainstorm`, `dx-swe-writing-plans`, `dx-agent-tdd`, `dx-agent-verify`.

## MCP 클라이언트 없이 디버그·테스트

```bash
dx-agent-mcp call dx_model_resolve '{"name": "yolov8n"}'
dx-agent-mcp call dx_compile '{"onnx_path": "a.onnx", "session_dir": "x"}' --allow-exec   # 정책 오류도 JSON
pytest .deepx/tools/tests/dx_agent_mcp
python .deepx/tools/scripts/dx_agent_mcp_smoke.py --root .   # stdio 전체 왕복, tool별 PASS/FAIL/SKIP
```

실장비 smoke (DX-M1 + 같은 릴리스 행의 DX-COM·DX-RT), 공식 sample 사용:

```bash
bash dx-compiler/example/1-download_sample_models.sh
bash dx-compiler/example/2-download_sample_calibration_dataset.sh
J=dx-compiler/dx_com/sample_models
python .deepx/tools/scripts/dx_agent_mcp_smoke.py --root . \
    --exec $J/onnx/MobileNetV2-1.onnx:$J/json/MobileNetV2-1.json \
    --exec $J/onnx/YOLOV5S-1.onnx:$J/json/YOLOV5S-1.json
# PASS  exec: dx_compile mobilenetv2-1  dx-compiler/dx-agent-dev/<id>/output/MobileNetV2-1.dxnn
# PASS  exec: dx_run_model mobilenetv2-1 fps=... latency=... npu=...
```

## 문제 해결

| 증상 | 원인 | 조치 |
|---|---|---|
| 클라이언트에서 서버 실패 / `dx_*` tool 없음 | 클라이언트 `PATH`에 `dx-agent-mcp` 없음, 또는 Python 3.10 미만 | `--command /절대/경로/dx-agent-mcp`, Python 3.10 이상으로 재설치 |
| `DX-AllSuite root not found` / `mode`가 다름 | checkout 밖에서 클라이언트를 엶 | repo 폴더를 열거나 `DX_AGENT_ROOT` / `--root` 지정 |
| `{"error": "policy", "message": "... disabled by default"}` | 실행 tool 꺼짐 | `--allow-exec` (위 절 참고) |
| `dx_compile` → `state: NO_TOOL` | 서버에 `dxcom`이 안 보임 | 클라이언트 설정 `env`에 `PATH` |
| `dx_compile` → `calibration dataset not found` | `dataset_path`가 없음 | `calib_dir` 지정, 또는 `dx-compiler/example/2-download_sample_calibration_dataset.sh` 실행 |
| `dx_run_model` → `error: ... format version 9 is not supported` | 설치된 DX-RT보다 새 DX-COM으로 컴파일 | `dx_version_check`, 같은 릴리스 행의 DX-COM으로 컴파일하거나 DX-RT 업데이트 |
| `dx_device_status` → `NO_DEVICE` | `/dev/dxrt*` 없음 / 드라이버 미로드 | `bash dx-runtime/scripts/sanity_check.sh --dx_rt` |
| 이유와 함께 `NOT_AVAILABLE` | `runtime` / `standalone` 모드에서 suite 전용 기능 호출 | DX-AllSuite 전체에서 열기 |

## 업데이트 / 제거

```bash
git pull && pip install --upgrade "./.deepx/tools[mcp]"   # 이후 클라이언트 재시작
pip uninstall dx-agent-dev-gen                             # 클라이언트 설정의 dx-agent 항목도 삭제
```

## 알려진 제한 (Beta)

* MCP Python SDK v1 고정(`mcp>=1.2,<2`). SDK v2는 `FastMCP` → `MCPServer`로 이름이 바뀜. 마이그레이션은 후속 작업
* `dx-agent-gen`은 아직 클라이언트 설정 파일(`mcp` 타깃)을 만들지 않음 — 지금은 `client-config` 사용
* 오프라인·무의존성을 위해 키워드 검색만 지원 (임베딩 없음)
