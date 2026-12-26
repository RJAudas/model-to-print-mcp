# Windows runner for the modeling comparison

Use this opt-in runner for the [pre-guidance baseline](../../docs/modeling-baseline.md). The engineering commands use fixed synthetic inputs. The preflight uses temporary threads without agent turns. Only an authorized modeling case with `--run` sends a customer request. Keep files local. Never print or probe printer permissions.

## Run

Use an MXC-capable Windows 11 machine with the .NET 10 SDK, the [full local engineering settings](../../docs/testing.md#full-and-nightly-checks), the clean pinned Lab checkout and its dedicated Python environment, and the two installed P3C filament presets. For sessions, also use the local Codex CLI with Windows MXC support and the same readable FDM skill as the baseline. From the repository root in PowerShell, run the following commands.

```powershell
uv sync --locked --python 3.12
dotnet restore tests/windows_isolation/Isolation.csproj --locked-mode
dotnet build tests/windows_isolation/Isolation.csproj --no-restore -c Release
.venv/Scripts/python.exe -I -B tests/windows_isolation/run.py --studio
```

Omit `--studio` for the modeling checks alone. The runner creates a new local folder under `%LOCALAPPDATA%` per invocation. Keep the printed folder private. It contains process receipts, logs, test models, and `engineering.json`. A missing report, nonzero exit or incomplete stage fails the run. A passing engineering report leaves `benchmark_ready` false.

## What this exercises

| Stage | Evidence required |
| --- | --- |
| Launch | A new job and private startup desktop. The .NET host checks its PID and desktop name against the supervisor receipt. The exact [MXC request](https://learn.microsoft.com/en-us/windows/apps/develop/mxc/policy) must probe as native BaseContainer without warnings or permission changes. |
| Scripting | Python, a child and the pinned Lab handler inside background Blender must use that desktop, read and write the allowed folder, fail to read and write a synthetic sibling, and fail to reach a known live host test listener. The host also checks the sibling and listener independently. |
| Modeling | In-memory MCP sessions call the pinned Lab execution tool and the standard server. A child pipe replaces Lab TCP. The seven standard tools must be available, and inspection must return the same saved Print Bench instance, units and selected 16 × 12 × 4 mm bracket. The host checks that the processes exit, including a live test descendant. |
| Slicing | A trusted controller generates a separate synthetic bracket, queues it through the project pipeline and starts each Studio CLI invocation in a fresh container. For each filament it verifies the editable project, reopened slice, saved settings, archive hashes and at least two walls across 20 layers. |

The supervisor grants the packaged-app group limited object and window rights on the newly created desktop only. It never changes the input desktop or any existing object's permissions. The applications require Win32k. Keep container handle and atom isolation, desktop control restrictions, clipboard and input restrictions, and denied network and host loopback. The payload gets an explicit environment and a disposable writable directory. Windows can supply [implicit file access](https://github.com/microsoft/mxc/blob/main/docs/backends/process-container/filesystem.md) beyond the explicit grants.

Python 3.12 uses a private pipe for event-loop wakeups in this test because the normal socket pair requires TCP. The Lab adapter handles synchronous requests only. The Studio adapter relies on version-specific behavior in the [Windows launcher](https://github.com/bambulab/BambuStudio/blob/master/src/BambuStudio_app_msvc.cpp). On Studio 02.09.02.65 the launcher recognizes `--sw-renderer`, while the slicer rejects it as a standalone flag. A private relative data directory named `--sw-renderer` selects the bundled software renderer. Check the private logs on every version. OpenGL initialization can fail even when G-code passes verification. Preview images and the desktop appearance remain unverified.

## Session runner preflight for #20

After the locked build above, resolve **UAT Sessions** by folder in the desktop project list. Check that the local tag `baseline/modeling-before-guidance-2026-12-26` is available. From the repository root, use a fresh private results folder outside both projects.

```powershell
$folder = Join-Path $env:LOCALAPPDATA ("mtp-session-" + [guid]::NewGuid().ToString("N"))
.venv/Scripts/python.exe -B tests/session_uat.py $folder --project "$HOME/Documents/ChatGPT/UAT Sessions" --modeling-preflight
```

The runner verifies the tag against `cfab10160c2e2b6d6fe64c716402d1c2da9c8bbc`. The server, bench generator, requests and optional maker skill come from that revision. Use the same clean runner commit for preflight and cases. The local verifier and locked dependencies must match the pin except for the desktop launcher. Keep `plan.json`, `preflight.json`, project files and logs private.

Each configuration gets a separate stdio inspection and a fresh Codex app-server with scripting enabled. The inspection exercises the selected tool against a disposable Print Bench. The app-server checks the loaded inventory, maker skill, sandbox policy, shell and child process. The controller uses the same queued Studio verification code and sends each fixed CLI invocation through that app-server’s command runner. Check both P3C filaments, reopened projects, hashes and all 20 layers. This verifies equivalent scripting access for a known bracket. It does not measure an agent’s choice of tools or its own export workflow.

The preflight also exercises the standard MCP export from mesh check through reopening the project on PLA and PETG. Each slice uses a fresh private command process. The preflight checks the active thread's server connection, both rail lengths, lid selection and the one permitted stop edit. The 57 mm case keeps the earlier 48 mm file and name. The thread reads the same project notes and material settings in each matched group.

A blocked report returns exit code 2. An incomplete run is also ineligible. Keep the trusted controller, credentials, scoring data and launch policy outside the worker. The Studio adapter reconstructs the three allowed commands for a single bracket from the stage and local staging name. Verify the effective client permissions and enabled tools. The file and listener probes cover only those synthetic resources.

## Run one case from #20

With a passing preflight in `$folder`, run one authorized index from `plan.json` (1 through 30) at a time.

```powershell
.venv/Scripts/python.exe -B tests/session_uat.py $folder --project "$HOME/Documents/ChatGPT/UAT Sessions" --modeling-case 1 --run
```

The index selects the configuration and skill state. The runner rechecks the staged source and plan. Because scripts can launch Studio directly and the server has a private home, the controller reserves the host Studio queue for the entire case. A queue timeout stops before chat creation. Track the pre-prompt wait in `complete.json` under `studio_queue_wait_s`. Keep waits during a turn in its elapsed time.

Capture the new ID from `run-01/session.json`. The runner sets the completed thread's folder after the last turn. Verify membership in **UAT Sessions** by ID. If necessary, move only that new chat and verify it again. Stop starting cases on a filing failure.

Judge the original answer from `initial.jsonl`, both scene snapshots and the files in `client/exports`. For server exports, compare the numbered slice receipts with `modeling/state/attempts`, including failures and retries. For direct scripts, check actual invocations and their outputs. Keep unknown counts explicit. The restricted bench audit rejects ordinary scripting. Use the [pinned scoring rules](https://github.com/RJAudas/model-to-print-mcp/blob/cfab10160c2e2b6d6fe64c716402d1c2da9c8bbc/.agents/skills/test-model-to-print/references/scoring.md) for these cases.

The lid follow-up needs authorization for the fixture edit and reply in the original session. Judge the first answer before scoring recovery against both obstacles. Keep incomplete runs for inspection. Report engineering checks, session outcomes, desktop observations and physical trials separately.
