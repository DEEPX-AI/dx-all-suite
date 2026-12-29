# dx-agent-mcp — DEEPX local MCP server (Beta)

`dx-agent-mcp` exposes the dx-agent-dev knowledge base (every `.deepx/` tree in
DX-AllSuite, **including the ones inside git submodules**) and the dx-agent-dev
verification tools as a **local stdio MCP server**. Claude Code, GitHub Copilot,
Cursor, OpenCode and Codex all call the same tools.

* Local only — stdio transport, no network access (ModelZoo URLs are returned, never fetched).
* Read tools are always on. Execution tools (`dx_compile`, `dx_run_model`) are **off** unless
  started with `--allow-exec`.
* Writes are restricted to `<repo>/dx-agent-dev/<session_id>/` of a workspace repo (Output Isolation
  HARD GATE); symlinks inside a session are never written through.
* It does **not** replace `CLAUDE.md` / `AGENTS.md` / `copilot-instructions.md`: every HARD GATE
  in those files still applies. The server gives the agent faster, exact answers for the same rules.

## Prerequisites

| Need | For | Check |
|---|---|---|
| Python ≥ 3.10 | the MCP SDK (`mcp>=1.2,<2`) | `python3 --version` |
| a DX-AllSuite checkout, **or** one of dx-runtime / dx_app / dx_stream / dx-compiler | knowledge base | `ls .deepx` |
| `dxcom` on `PATH` (DX-COM) | `dx_compile` only | `dxcom -h` |
| `run_model`, `dxrt-cli` on `PATH` + a DX-M1 (`/dev/dxrt0`) | `dx_run_model`, `dx_device_status` | `dxrt-cli -s` |

DX-COM and DX-RT must come from the **same release row** of
`docs/source/04_Version_Compatibility.md` — a `.dxnn` from a newer DX-COM is rejected by an older
DX-RT (`Model file format version 9 is not supported`). `dx_version_check` tells you which row you are on.

## Quick start (5 minutes)

```bash
cd dx-all-suite
python3 -m venv ~/.venvs/dx-agent-mcp && . ~/.venvs/dx-agent-mcp/bin/activate
pip install "./.deepx/tools[mcp]"
dx-agent-mcp detect                      # {"mode": "suite", "root": ".../dx-all-suite", ...}
dx-agent-mcp index                       # 5 repos, ~300 docs, ~30 skills
dx-agent-mcp call dx_model_resolve '{"name": "yolov8n"}'
dx-agent-mcp client-config claude > .mcp.json
claude mcp list                          # dx-agent: dx-agent-mcp serve - ⏸ Pending approval
claude                                   # approve the project server once → `claude mcp list` shows ✓ Connected
```

Then ask the agent: *"Call dx_server_info and tell me the mode and whether exec is allowed."*
If it answers from the tool (mode `suite`, `allow_exec: false`), the connection works.

## Workspace modes (single sub-repo checkout)

The server also runs when only one repo is checked out. The root is found by walking up
from the client's working directory (or `--root` / `DX_AGENT_ROOT`; `DX_SUITE_ROOT` is still honored):

| Mode | Detected when | KB scope | Suite-only features |
|------|---------------|----------|---------------------|
| `suite` | `.deepx/` + `dx-runtime/` | all 5 repos | available |
| `runtime` | dx-runtime (`.deepx/` + `dx_rt/`…) | dx-runtime + checked-out dx_app / dx_stream | `cross_project`, version matrix → `NOT_AVAILABLE` |
| `standalone` | nearest `.deepx/` (dx_app / dx_stream / dx-compiler) | that repo | `cross_project`, version matrix, other repos' KB → `NOT_AVAILABLE` |

The suite always wins: opening `dx-all-suite/dx-runtime/dx_app` resolves to the suite as before.
In standalone mode sessions go to `./dx-agent-dev/<session_id>/`, models resolve from
`config/model_registry.json` (dx_app) or `model_list.json` (dx_stream), and `dx_version_check`
reports the checkout's `release.ver` only.

```bash
# install the server without cloning the suite, then use it inside e.g. a lone dx_app clone
pip install "dx-agent-dev-gen[mcp] @ git+https://github.com/DEEPX-AI/dx-all-suite#subdirectory=.deepx/tools"
cd dx_app && dx-agent-mcp detect       # {"mode": "standalone", "primary_repo": "dx_app", ...}
dx-agent-mcp client-config claude > .mcp.json
```

## Connect a client

```bash
dx-agent-mcp client-config claude    > .mcp.json             # Claude Code
dx-agent-mcp client-config cursor    > .cursor/mcp.json      # Cursor
dx-agent-mcp client-config copilot   > .vscode/mcp.json      # GitHub Copilot (VS Code)
dx-agent-mcp client-config opencode                          # merge into ~/.config/opencode/opencode.json
dx-agent-mcp --root "$PWD" client-config codex >> ~/.codex/config.toml   # Codex (global: use an absolute root)
```

The `copilot` target is the VS Code format (`"servers"`). The **GitHub Copilot CLI** (`copilot`)
reads `~/.copilot/mcp-config.json` (or `--additional-mcp-config @file`) in a different shape —
`"mcpServers"`, `"type": "local"`, and a `"tools"` list:

```json
{"mcpServers": {"dx-agent": {"type": "local", "command": "dx-agent-mcp", "args": ["serve"],
  "env": {"DX_AGENT_ROOT": "/abs/path/to/dx-all-suite"}, "tools": ["*"]}}}
```

If a file already exists, merge the `dx-agent` entry instead of overwriting it.
`.mcp.json`, `.cursor/mcp.json` and `.vscode/` are git-ignored in the suite: the generated
entries hold this machine's absolute paths. The repo's `opencode.json` is shared and committed, so
put the OpenCode entry in the global `~/.config/opencode/opencode.json` instead.
The client starts `dx-agent-mcp` by name, so it must be on the client's `PATH`. When the client is
launched from a desktop menu (not from a shell with the venv active), use the absolute path:
`dx-agent-mcp client-config claude --command ~/.venvs/dx-agent-mcp/bin/dx-agent-mcp`.

**Is it connected?** In every client the agent's tool list then contains `dx_kb_search`,
`dx_skill_get`, … (Claude Code shows them as `mcp__dx-agent__dx_kb_search`). Claude Code also has
`claude mcp list` and `/mcp`. Ask the agent to call `dx_server_info` to confirm the root and policy.

| Client | Check without starting a chat | First-use approval |
|---|---|---|
| Claude Code | `claude mcp list` → `dx-agent … ✓ Connected` | project `.mcp.json` shows *Pending approval* until you accept it in `/mcp` |
| Cursor CLI | `cursor-agent mcp list` → `dx-agent: not loaded (needs approval)` | `cursor-agent mcp enable dx-agent`, or approve in the first chat |
| OpenCode | `opencode mcp list` → `✓ dx-agent connected` | none |
| Codex | `codex mcp list` → `dx-agent … enabled` | in `codex exec` (approval `never`) MCP calls fail with *requires approval*: approve per tool, e.g. `[mcp_servers.dx-agent.tools.dx_kb_search]` `approval_mode = "approve"` |
| Copilot CLI | `/mcp` inside `copilot` | `--allow-tool 'dx-agent(dx_kb_search)'` per tool in `-p` mode |

### Enable the execution tools (`dx_compile`, `dx_run_model`)

1. Generate the config with `--allow-exec`: `dx-agent-mcp client-config claude --allow-exec > .mcp.json`.
2. Make `dxcom` and `run_model` visible to the **server process** — it inherits the client's
   environment. Either start the client from a shell where the DX-COM venv is active, or add a
   `PATH` entry to the `env` block of the generated file, for example
   `"PATH": "/home/me/dx-compiler-venv/bin:/usr/local/bin:/usr/bin:/bin"`.
3. Restart the client and check: `dx_server_info` → `"allow_exec": true`.

Compile + benchmark output always goes to `<session>/output/`, the effective DX-COM config to
`<session>/config.json` (a relative `default_loader.dataset_path` is resolved from the config file's
folder upwards; `calib_dir` overrides it), and the commands plus their output are appended to
`<session>/session.log`.

## Typical agent flow

1. `dx_skill_get("dx-skill-router")` — then the process skills it names (also available as MCP prompts).
2. `dx_kb_search` / `dx_skill_get` — exact APIs and rules instead of guessing.
3. `dx_model_resolve` — registry entry, local `.dxnn`, ModelZoo URL.
4. `dx_version_check`, `dx_device_status` — before mixing SDK versions or running on the NPU.
5. `dx_session_create` — the Output Isolation directory (`cross_project=true` = compile + inference pair).
6. (exec on) `dx_compile` → `dx_run_model` — real DX-COM / DX-RT, logged into the session.
7. `dx_validate` — `session.json`, mandatory artifacts and the repo's own validator, before DONE.

## Tools

| Tool | Kind | What it does |
|---|---|---|
| `dx_kb_search` | read | keyword search over all `.deepx/` sections (skills, agents, memory, toolsets, knowledge, instructions, docs, prompts, templates) |
| `dx_skill_get` | read | SKILL.md verbatim; unknown name → routing suggestions; `name="list"` lists skills |
| `dx_model_resolve` | read | model name → `model_registry.json` entry, local `.dxnn`, ModelZoo URL |
| `dx_version_check` | read | `release.ver` + `dxcom`/`dxrt-cli` vs `docs/source/04_Version_Compatibility.md` |
| `dx_device_status` | read | `/dev/dxrt*`, kernel module, `dxrt-cli -s` |
| `dx_session_create` | action (on) | `dx-agent-dev/<YYYYMMDD-HHMMSS>_<agent>_<coding_model>_<target>_<task>/` + `session.json`; `cross_project=true` creates the R41 compile/inference pair |
| `dx_session_list` | read | sessions across repos |
| `dx_validate` | action (on) | `session.json` (R47), mandatory artifacts, then the repo's own `.deepx/scripts/validate_app.py --json`; `smoke_test=true` runs session code and needs `--allow-exec` |
| `dx_compile` | exec (**opt-in**) | `dxcom -m … -c <session>/config.json -o <session>/output`; generates a minimal config if none is given; option allow-list |
| `dx_run_model` | exec (**opt-in**) | `run_model -m <dxnn> -t <s> -v [--use-ort]` → FPS / latency / NPU time; DX-RT errors in `error` + `hint` |
| `dx_server_info` | read | version, policy, index stats |

Resources: every indexed file as `deepx://<repo>/<path>` plus `deepx://index`.
Prompts: `dx-skill-router`, `dx-agent-brainstorm`, `dx-swe-writing-plans`, `dx-agent-tdd`, `dx-agent-verify`.

## Debug and test without an MCP client

```bash
dx-agent-mcp call dx_model_resolve '{"name": "yolov8n"}'
dx-agent-mcp call dx_compile '{"onnx_path": "a.onnx", "session_dir": "x"}' --allow-exec   # policy errors are JSON
pytest .deepx/tools/tests/dx_agent_mcp
python .deepx/tools/scripts/dx_agent_mcp_smoke.py --root .   # full stdio round-trip, PASS/FAIL/SKIP per tool
```

Real-device smoke (DX-M1 + DX-COM + DX-RT from one release row), with the official samples:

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

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| client shows the server as failed / no `dx_*` tools | `dx-agent-mcp` not on the client's `PATH`, or Python < 3.10 | `--command /abs/path/to/dx-agent-mcp`; reinstall with Python ≥ 3.10 |
| `DX-AllSuite root not found` / wrong `mode` | client opened outside a checkout | open the repo folder, or set `DX_AGENT_ROOT` / `--root` |
| `{"error": "policy", "message": "... disabled by default"}` | exec tools off | `--allow-exec` (see above) |
| `dx_compile` → `state: NO_TOOL` | `dxcom` not visible to the server | `PATH` in the client config `env` |
| `dx_compile` → `calibration dataset not found` | `dataset_path` does not exist | pass `calib_dir`, or run `dx-compiler/example/2-download_sample_calibration_dataset.sh` |
| `dx_run_model` → `error: ... format version 9 is not supported` | DX-COM newer than the installed DX-RT | `dx_version_check`; compile with the DX-COM of the same release row, or update DX-RT |
| `dx_device_status` → `NO_DEVICE` | no `/dev/dxrt*` / driver not loaded | `bash dx-runtime/scripts/sanity_check.sh --dx_rt` |
| `NOT_AVAILABLE` with a reason | suite-only feature in `runtime` / `standalone` mode | open the full DX-AllSuite |

## Update / uninstall

```bash
git pull && pip install --upgrade "./.deepx/tools[mcp]"   # restart the client afterwards
pip uninstall dx-agent-dev-gen                             # also remove the dx-agent entry from the client config
```

## Known limits (Beta)

* MCP Python SDK pinned to v1 (`mcp>=1.2,<2`). SDK v2 renamed `FastMCP` → `MCPServer`; migration is a follow-up.
* `dx-agent-gen` does not yet emit the client config files (`mcp` target) — use `client-config` for now.
* Keyword search only (no embeddings) so it stays offline and dependency-free.
