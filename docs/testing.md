# Verification and contributions

For manual testing, give the maker [a prompt and expected result](manual-testing.md) and wait for their observations. For automated acceptance use the [fresh-session workflow](#automated-session-uat). The scripted checks below supply engineering evidence.

## Engineering checks

Use synthetic data and keep test outputs local. On a configured Windows machine, use the [engineering runner](../tests/checks.py) from the repo root. It uses Python 3.12, Git and uv. It never starts chats or sends anything to a printer.

| When | Command | What it checks |
| --- | --- | --- |
| Before a routine PR | `py -3.12 tests/checks.py smoke` | Locked sync, Ruff, every unit test and offline Blender |
| On demand | `py -3.12 tests/checks.py full` | Smoke once, clean and blocked scenes, paired workers, Studio bends and the two-plate comparison |
| Each night | `py -3.12 tests/checks.py nightly` | Full checks on merged code unless that commit already passed |
| Before release | `py -3.12 tests/checks.py release` | A complete pass for the exact clean commit being released |

### Routine PRs

Run smoke once on the final changes. Aim for **three minutes** with a **five-minute maximum** for the whole wait, including setup, targeted checks and cleanup. The runner shares one five-minute deadline across the smoke steps. Count any separate checks against the same budget. A timeout or skipped required check is incomplete. Fix the cause before claiming a pass.

Set `BLENDER_EXE` in your environment or in the local settings below. Smoke needs neither Lab nor Studio. It runs all of `tests/unit`, including the slicer regressions. Use the individual commands below for diagnosis only. Avoid running them again after a successful smoke run.

```powershell
uv sync --locked
uv run --locked ruff check src tests examples
uv run --locked pytest -q
$env:BLENDER_EXE = 'C:\Program Files\Blender Foundation\Blender 5.3\blender.exe'
$scratch = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
uv run --locked python tests/worker.py $scratch --background
```

The unit suite checks server identity, the public inventory, response validation, work limits, error recovery, motion requirements across the rename, output paths, file verification and a second-file failure. The offline Blender suite uses disposable profiles and the same private Windows launcher as the integration checks. It needs no bridge or Studio. It adds real modifiers, a missing face, a changed parent, selection and scene changes, the generator, boundary contacts, mesh cleanup, binary STL readback and an independent open box with a moving lid.

The [build preview regression](../tests/watch_preview.py) runs a second offline Blender process. It checks milestone ordering, editable copies, Save, Resume with and without a newer stage, and fit checks in the original process. Actual window behavior, header controls and visible framing remain maker observations.

Keep a fast regression for each changed rule. If a check grows slow, look for repeated setup before moving expensive cases to full. Only remove a test when the behavior is obsolete or another test catches the same failure under the same conditions. Record the surviving coverage. A file swap before export and a change between slices protect different decisions even though both invalidate approval.

### Full and nightly checks

Use the [Windows setup](windows.md) for the pinned Lab checkout, Studio and profiles. Save the following as `%LOCALAPPDATA%\model-to-print-mcp\checks\settings.json` outside the repository. Adapt the absolute paths to your machine. The five `plates` paths refer to the [saved comparison](#two-plate-slide-regression). Keep the original timestamps on any local copies. Use a trusted remote because the scheduled account runs code from its `main` branch.

```json
{
  "remote": "https://github.com/RJAudas/model-to-print-mcp.git",
  "uv": "C:/Tools/uv.exe",
  "BLENDER_EXE": "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe",
  "BLENDER_LAB_ADDON": "C:/print-demo-local/lab/addon",
  "BLENDER_LAB_EXE": "C:/print-demo-local/labenv/Scripts/blender-mcp.exe",
  "MODEL_TO_PRINT_STUDIO": "C:/Program Files/Bambu Studio/bambu-studio.exe",
  "MODEL_TO_PRINT_PROFILES": "C:/print-demo-local/studio-profiles",
  "plates": {
    "project": "C:/print-demo-local/reference/project.3mf",
    "slices": "C:/print-demo-local/reference/pair",
    "marks": "C:/print-demo-local/reference/bends.json",
    "solo_project": "C:/print-demo-local/reference/slider-alone.3mf",
    "solo_slices": "C:/print-demo-local/reference/solo"
  }
}
```

The uppercase keys can be overridden by environment variables. Omit `uv` if it is on PATH. Full runs need all integration inputs, even if the individual script can run with Studio disabled. The runner checks for Studio launch records and uses disposable profiles and run folders.

Run `.\tests\install_nightly.ps1` once after setup. It installs a copy of the runner for the current Windows user. Repeat after changing the runner. The task runs at 02:00 local time by default. Pass `-At '03:30'` to change the time. It runs while signed in, uses no visible console and requests a catch-up run if missed. Keep the machine available for scheduled checks.

The task reads remote `main` once per night. Several merges share one temporary checkout. A successful result for that commit skips the run. Failed or incomplete checks retry the next night. Full and nightly checks share a lock. To remove the schedule use `Unregister-ScheduledTask -TaskName 'Model to Print - Nightly engineering checks'`.

### Results and releases

Look beside `settings.json` for each mode's latest JSON summary, step logs and the full result in `commits/<commit>.json`. The unit log includes the ten slowest cases. Exit 0 means passed or already verified, 1 means a step failed and 2 means verification was incomplete or release is blocked. Smoke surfaces problems from the last nightly or full run without waiting for a rerun.

**Release only after the local release check and [release UAT](#automated-session-uat) both pass.** The release command checks local evidence and publishes nothing. Missing, failed, incomplete or older results cannot qualify the candidate. Run `full` on the clean candidate to get a fresh result. A full run with local edits is useful for diagnosis but cannot qualify a release. The local command enforces the documented process only.

## Background integration checks

For removable supports, run `uv run --locked python tests/support_acceptance.py <fresh-folder>` with the Blender, Lab and Studio variables below. It uses the private worker, saves a local Blender evidence copy and checks the arm and slot in one project. It checks a bridge without a request, a clean spacer, a trapped ceiling and stale geometry separately. This is software verification. The [N4 and C5–C7 chat cases](../.agents/skills/test-model-to-print/references/cases.md#removable-supports-in-blender) require separate authorization.

The full suite runs the following checks. To troubleshoot one independently, keep the maker's open Blender instance and live profile out of the test. Set these variables in a separate shell for the test processes. Use a new private run folder outside the repository.

```powershell
$env:BLENDER_EXE = 'C:\Program Files\Blender Foundation\Blender 5.3\blender.exe'
$env:BLENDER_LAB_ADDON = "$local/lab/addon"
$env:BLENDER_LAB_EXE = "$local/labenv/Scripts/blender-mcp.exe"
$env:MODEL_TO_PRINT_STUDIO = $studio
$env:MODEL_TO_PRINT_PROFILES = "$local/studio-profiles"
$run = Join-Path $local ([guid]::NewGuid().ToString())
uv run --locked python tests/worker.py "$run/clean" --demo clean
uv run --locked python tests/worker.py "$run/blocked" --demo blocked
uv run --locked python tests/parallel.py "$run/pair"
```

Each worker builds its own saved fixture, starts a background Blender process and polls the pinned Lab bridge on loopback. The restricted test launcher verifies its PID, file, version, scene and units. The worker owns its profile, state, port and exports. The evaluator has a separate control channel to observe the fixture, edit a bracket, move a stop or switch to another disposable file. No fixture operations are exposed to the agent. A stopped worker checks both source files and closes only its own process.

The parallel regression checks that two copies with matching names cannot exchange approvals or evidence. It sends simultaneous exports and verifies the Windows process receipts, original diagnostic images, changed revision, collision and recovery. The existing unit, background and offline comparison suites need no display. Keep the interactive integration check below for explicit maker sessions only.

### Manual integration check

Prepare the [two demo files](../examples/README.md) and open one in a dedicated Blender window. Start the bridge. The following test adds a collection to the open disposable scene and writes a bracket STL. A clear scene also produces the pair. The blocked scene must produce no slide files. Run once per scene, changing the final filename to match the open file.

```powershell
$env:BLENDER_LAB_EXE = "$local/labenv/Scripts/blender-mcp.exe"
$env:BLENDER_MCP_PORT = "49876"
$env:MODEL_TO_PRINT_OUTPUT = "$local/exports"
$env:MODEL_TO_PRINT_STATE = "$local/private-state"
$env:MODEL_TO_PRINT_STUDIO = $studio
$env:MODEL_TO_PRINT_PROFILES = "$local/studio-profiles"
uv run --locked python tests/live.py --demo "$local/demo/clean.blend"
```

For a release, repeat in a clean clone through Codex with and without the optional skill. Verify the seven tool names. Check a stale part after a manual edit and a failed motion test after reconnecting. An omitted stop, shorter sweep or mesh-only retry cannot release the failed job. Stop the bridge and confirm a bounded error. Reconnect, reinspect, repeat the full checks and verify recovery.

### Review binding regression

For [issue #28](https://github.com/RJAudas/model-to-print-mcp/issues/28), the direct test exercises a review-first bracket and a direct slide request. The background suite changes the file while keeping the same object IDs. Unit tests move an extra obstacle between passing sweeps and inject edits before each Studio invocation. A stale approval must reach neither staging nor Studio. An edit after staging must prevent the next slice and withhold the entire batch.

The maker can separately verify a real foreground switch between two disposable instances with matching scene and part names. Expect an approval for the first instance to fail against the second. Only the intended instance should change. Automated review cases must never wait for a foreground PID, activate a window or count this observation as passed.

## Automated session UAT

After a user-facing change, run the affected [session cases](../.agents/skills/test-model-to-print/references/cases.md) through the [development skill](../.agents/skills/test-model-to-print/SKILL.md). A release requires the whole suite with and without the optional maker skill. Use the dedicated 5.3.1 instance for this pass and preserve the separate LTS baseline. Give the evaluator the test project, version and permission to open and drive new sessions. Keep the evaluator outside the client project. A typical development request follows.

> Run automated Model to Print UAT. Open fresh Codex sessions in the disposable test project, send the case prompts and follow-ups, then check the tool results and files.

Resolve the local **UAT Sessions** project by folder in the desktop project list. The Windows runner uses a fresh Codex app-server with a read-only client, host skill reading and the thirteen Model to Print tools. The optional maker skill lives in the individual worker's extra skill root. Nothing is installed into the shared project. Check that the client can actually load its instructions. Keep the ordinary modeling comparison separate.

Use the background environment above. Omit `--run` for prompt preparation. Only use it with permission to start and drive fresh test sessions. Supply the verified project path and a fresh worker folder for each case. Keep each case's follow-ups in the original thread.

```powershell
$project = Join-Path $HOME 'Documents/ChatGPT/UAT Sessions'
uv run --locked python tests/session_uat.py "$run/slide" --project $project --case R1 --skill --run
uv run --locked python tests/session_uat.py "$run/clearance" --project $project --case C4 --skill --run
uv run --locked python tests/session_uat.py "$run/stop" --project $project --case C3 --run
```

Cases P1 through P4 use the isolated Pose Bench instead of Print Bench. Each starts with an unrigged character and its own prop. Compare the evaluated vertices and bone endpoints in the evaluator's `posed` observations with the contact reports and close-ups. No export or slice is expected. The offline checks use known landmarks on synthetic models. Only fresh sessions exercise the agent's choice of landmarks and follow-ups.

Independent invocations can overlap. R1 is the natural README review request. C4 separately exercises the 0.30 mm fit even if R1 chooses a different clearance. The other cases come from the [case list](../.agents/skills/test-model-to-print/references/cases.md). Remove `--skill` for the comparison without the maker skill.

If the project already contains files, the runner starts the client in a fresh sibling of the worker folder. This keeps other fixtures and project instructions out of the test. After the final turn the runner sets the completed thread's working directory to the verified project. Use the ID in `session.json` to verify desktop project membership separately. A new app-server chat may need a descriptive sidebar title before membership appears. Move only new chats when necessary. Stop creating unassigned chats if filing fails.

The runner captures observations. The evaluator scores each case. Inspect the prompt, full tool inputs and results in the turn JSONL, actual image blocks, fixture state after each turn, exports, `closed.json` and private `state/attempts`. Check report and G-code hashes in each `attempt.json` against the actual files. Use the matching stage, job and revision, including a failed attempt before a seam retry. Missing evidence is inconclusive. Never infer launches from other Studio processes. A terminal exit alone cannot prove acceptance.

Run `uv run --locked python tests/audit_run.py "$run/slide"` on the completed case. It checks the client inventory, receipts, matching reports, saved overrides, image data and actual output files. It rechecks wall paths from the original slice without launching Studio. Still compare the evidence to the scenario, including every refusal, approval and customer-facing claim.

Build the [Print Bench fixture](../examples/README.md#print-bench-for-session-uat) separately from SlideDemo. Keep the setup and scoring notes in the evaluator session. A run that only creates chats or calls the server directly leaves session UAT pending. Report which cases ran and retain failed examples. Verify desktop-only claims separately.

For review changes, include the [natural slide request](../README.md#for-makers) and a controlled edit between review and approval on disposable parts. Check the displayed instance, file, scene and revision against the live connection. Expect no slicer launch before approval, a return to review after an edit, then a slice of only the newly approved revision. Record the actual MCP inputs, launch count and files. Keep the restricted launcher for Print Bench regressions only.

For the unchanged natural slide, verify one sweep covers the fully engaged range before review. Derive both endpoints from the measured rail and carriage. The default offsets span −5 through +21 mm along X, including zero. Expect one approval and an export using that exact motion revision. A second approval on the unchanged slide or a check of only one end fails this case. Keep explicit one-way regressions separate.

## Check voluntary tool use

Before comparing runs, check the [evaluator scorecard](../.agents/skills/test-model-to-print/references/scoring.md) against its synthetic examples. These cover corrections, slice attempts and time to a verified handoff without starting sessions.

Run the [ordinary modeling comparison](../.agents/skills/test-model-to-print/references/modeling.md) with the standard server and scripting available only when the workspace and scripts can be isolated from the maker's desktop and production files. Otherwise report it blocked. Repeat with and without the maker skill. The bench suite above checks the isolated workflow separately.

The [pre-guidance baseline](modeling-baseline.md) covers 30 fresh sessions and six lid follow-ups. For an authorized repeat, use the [Windows runner](../tests/windows_isolation/README.md). Its preflight checks the pinned servers, scripting and both Studio profiles in temporary threads without sending customer prompts. Keep the host Studio queue available for one case at a time.

Trace a reusable tool result to a design decision and verify the resulting geometry. Preserve the first failure, fix the confirmed cause, then repeat the request in a fresh session. Avoid using raw call counts or the dedicated dovetail generator as evidence of reusable modeling.

## Slicer check

For [issue #27](https://github.com/RJAudas/model-to-print-mcp/issues/27), run `uv run --locked pytest -q tests/unit/test_slice.py tests/unit/test_policy.py tests/unit/test_walls.py`. The tests replay Studio reports with codes −100 and −18, including a zero layer height and no plate list. They also simulate launch failures, stale files and incomplete batches. Expect a refusal at the failed step, no released batch or prior verification, private diagnostics after staging cleanup and a successful fresh run.

For authorized session UAT, include the [selected part and slide requests, C1 and C2](../.agents/skills/test-model-to-print/references/cases.md). Separately repeat the selected part request with a disposable test slicer reporting a rejection. Verify the failed step and code, no private data in the response, no additional launch and no output. Restore the working test configuration and repeat in a fresh session.

With the default Studio environment above, run `uv run --locked python tests/studio_bends.py`. The straight L, laterally sloped L and rounded inside corner each require two walls on 20 layers. The thin control must be refused. The live test also compares a plain bracket without an inside turn with an explicitly marked exterior turn. The unit fixtures check missing layers and plates, separation of labels, both extrusion directions and interruptions on the first and last layers.

The project regression starts with a 3MF whose process value says Arachne but whose desktop override list is empty. Verify conversion preserves the other settings groups and records the requested process keys. Only the maker can report whether the desktop dropdown actually shows Arachne on reopen.

### Optional maker observations

Use the default Studio test profiles from Windows setup for the live reference checks. Open both the bracket and clear slide 3MFs as projects. The bracket should remain flat at 20 × 12 × 4 mm and keep the normal first-layer settings. Expect 16 × 6 × 36 mm and 14 × 6.5 × 10 mm for the slide. Follow the [wall continuity check](print-orientation.md) with the carriage opening toward the front. Inspect both roots, first and last layers, seams, stability, brim removal and cavity. Compare Arachne with Classic on a disposable copy. Record versions, warnings and untested checks. Do not send a print.

### Two-plate slide regression

For [issue #29](https://github.com/RJAudas/model-to-print-mcp/issues/29), keep the original 48 mm rail and 18 mm slider project, its bend marks and the untouched Studio output local. Use the independent slider project and its own slice as a reference. Each slice folder must contain the matching sliced 3MF, report and G-code. Run the comparison without editing either report.

```powershell
uv run --locked python tests/compare_plate_walls.py $project $sliceFolder $marks $soloProject $soloFolder
```

Expect both parts to verify. The comparison checks all 75 slider layers for the same heights, ordered wall paths, bend positions and results. The unit suite separately changes the plate layout, breaks a wall, supplies conflicting coordinates and checks that a failed verification cannot release the batch.

## Changes

Add a failing test or independent geometry case for a changed rule. Keep UI tests separate from automated checks. Update the affected contract, demo and limitations together. Use placeholders in examples and include neither private libraries nor proprietary profiles.
