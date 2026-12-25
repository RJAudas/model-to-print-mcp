# Verification and contributions

For manual testing, give the maker [a prompt and expected result](manual-testing.md) and wait for their observations. For automated acceptance use the [fresh-session workflow](#automated-session-uat). The scripted checks below supply engineering evidence.

## Engineering checks

Use synthetic data and keep test outputs out of source control. The default tests run without a desktop, printer, accounts or user skills. From a locked checkout run the following commands.

```powershell
uv sync --locked
uv run --locked ruff check src tests examples
uv run --locked pytest -q
blender.exe -b --factory-startup --offline-mode --disable-autoexec --python-exit-code 1 --python tests/background.py
```

The unit suite checks server identity, the public inventory, response validation, work limits, error recovery, motion requirements across the rename, output paths, file verification and a second-file failure. The Blender suite adds real modifiers, a missing face, a changed parent, selection and scene changes, the generator, boundary contacts, mesh cleanup, binary STL readback and an independent open box with a moving lid.

## Direct MCP integration check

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

For a release, repeat in a clean clone through Codex with and without the optional skill. Verify the five tool names. Check a stale part after a manual edit and a failed motion test after reconnecting. An omitted stop, shorter sweep or mesh-only retry cannot release the failed job. Stop the bridge and confirm a bounded error. Reconnect, reinspect, repeat the full checks and verify recovery.

### Review binding regression

For [issue #28](https://github.com/RJAudas/model-to-print-mcp/issues/28), the direct test exercises a review-first bracket and a direct slide request. The background suite changes the file while keeping the same object IDs. Unit tests move an extra obstacle between passing sweeps and inject edits before each Studio invocation. A stale approval must reach neither staging nor Studio. An edit after staging must prevent the next slice and withhold the entire batch.

For a live focus check use two dedicated instances on separate loopback ports with disposable projects sharing scene and part names. Record both process IDs, files, targets and part dimensions. Review one bracket, focus the other window and try the first approval against the second job. Expect refusal and no output. With the second window still focused, create a slide and export the approved bracket on the first connection. Check the exported dimensions, both scenes and the saved files independently. Only the first live scene should gain the slide.

## Automated session UAT

After a user-facing change, run the affected [session cases](../.agents/skills/test-model-to-print/references/cases.md) through the [development skill](../.agents/skills/test-model-to-print/SKILL.md). A release requires the whole suite with and without the optional maker skill. Use the dedicated 5.3.1 instance for this pass and preserve the separate LTS baseline. Give the evaluator the test project, version and permission to open and drive new sessions. Keep the evaluator outside the client project. A typical development request follows.

> Run automated Model to Print UAT. Open fresh Codex sessions in the disposable test project, send the case prompts and follow-ups, then check the tool results and files.

Build the [Print Bench fixture](../examples/README.md#print-bench-for-session-uat) separately from SlideDemo. Keep the setup and scoring notes in the evaluator session. A run that only creates chats or calls the server directly leaves session UAT pending. Report which cases ran and retain failed examples. Verify desktop-only claims separately.

For review changes, include the [natural slide request](../README.md#for-makers) and a controlled edit between review and approval on disposable parts. Check the displayed instance, file, scene and revision against the live connection. Expect no slicer launch before approval, a return to review after an edit, then a slice of only the newly approved revision. Record the actual MCP inputs, launch count and files. Keep the restricted launcher for Print Bench regressions only.

For the unchanged natural slide, verify one sweep covers the fully engaged range before review. Derive both endpoints from the measured rail and carriage. The default offsets span −5 through +21 mm along X, including zero. Expect one approval and an export using that exact motion revision. A second approval on the unchanged slide or a check of only one end fails this case. Keep explicit one-way regressions separate.

## Check voluntary tool use

Run the [ordinary modeling comparison](../.agents/skills/test-model-to-print/references/modeling.md) in the normal modeling workspace with the standard server and scripting available. Repeat with and without the maker skill. The bench suite above checks the isolated workflow separately.

Trace a reusable tool result to a design decision and verify the resulting geometry. Preserve the first failure, fix the confirmed cause, then repeat the request in a fresh session. Avoid using raw call counts or the dedicated dovetail generator as evidence of reusable modeling.

## Slicer check

For [issue #27](https://github.com/RJAudas/model-to-print-mcp/issues/27), run `uv run --locked pytest -q tests/unit/test_slice.py tests/unit/test_policy.py tests/unit/test_walls.py`. The tests replay Studio reports with codes −100 and −18, including a zero layer height and no plate list. They also simulate launch failures, stale files and incomplete batches. Expect a refusal at the failed step, no released batch or prior verification, private diagnostics after staging cleanup and a successful fresh run.

For authorized session UAT, include the [selected part and slide requests, C1 and C2](../.agents/skills/test-model-to-print/references/cases.md). Separately repeat the selected part request with a disposable test slicer reporting a rejection. Verify the failed step and code, no private data in the response, no additional launch and no output. Restore the working test configuration and repeat in a fresh session.

With the default Studio environment above, run `uv run --locked python tests/studio_bends.py`. The straight L, laterally sloped L and rounded inside corner each require two walls on 20 layers. The thin control must be refused. The live test also compares a plain bracket without an inside turn with an explicitly marked exterior turn. The unit fixtures check missing layers and plates, separation of labels, both extrusion directions and interruptions on the first and last layers.

The project regression starts with a 3MF whose process value says Arachne but whose desktop override list is empty. Verify conversion preserves the other settings groups and records the requested process keys. Open the final editable file in Bambu Studio and confirm Arachne in the global Quality dropdown without changing the setting.

Use the default Studio test profiles from Windows setup for the live reference checks. Open both the bracket and clear slide 3MFs as projects. The bracket should remain flat at 20 × 12 × 4 mm and keep the normal first-layer settings. Expect 16 × 6 × 36 mm and 14 × 6.5 × 10 mm for the slide. Follow the [wall continuity check](print-orientation.md) with the carriage opening toward the front. Inspect both roots, first and last layers, seams, stability, brim removal and cavity. Compare Arachne with Classic on a disposable copy. Record versions, warnings and untested checks. Do not send a print.

### Two-plate slide regression

For [issue #29](https://github.com/RJAudas/model-to-print-mcp/issues/29), keep the original 48 mm rail and 18 mm slider project, its bend marks and the untouched Studio output local. Use the independent slider project and its own slice as a reference. Each slice folder must contain the matching sliced 3MF, report and G-code. Run the comparison without editing either report.

```powershell
uv run --locked python tests/compare_plate_walls.py $project $sliceFolder $marks $soloProject $soloFolder
```

Expect both parts to verify. The comparison checks all 75 slider layers for the same heights, ordered wall paths, bend positions and results. The unit suite separately changes the plate layout, breaks a wall, supplies conflicting coordinates and checks that a failed verification cannot release the batch.

## Changes

Add a failing test or independent geometry case for a changed rule. Keep UI tests separate from automated checks. Update the affected contract, demo and limitations together. Use placeholders in examples and include neither private libraries nor proprietary profiles.
