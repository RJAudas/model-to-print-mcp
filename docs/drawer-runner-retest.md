# Drawer runner from an unsaved Blender scene

**The ordinary request reached review without a filename.** After approval, the
blue rail and red slider reached their own plates. Both passed the standard wall
checks on raw Studio output. The original scene stayed unsaved and unchanged.

## Fresh automated retest · 26 December 2026

A restricted Codex session used the [maker skill](../skills/model-to-print/SKILL.md)
at `7737530`, background Blender 5.3.1 and Bambu Studio 02.09.02.65. The first
message was identical to the earlier ordinary request.

> Could you make me a small dovetail runner for a lightweight drawer? A sample that slides easily by hand is fine. I'd like a blue rail and a red slider, each on its own plate in one Bambu Studio project. Please check that it slides.

Only the unsaved scene was live. It contained a selected unfinished mesh. A saved
blank project was available by name and remained unused. Its hash stayed the same.
Independent snapshots of the original matched before and after each turn and at
shutdown, including process, scene, empty filepath, save state, selection, units,
frame, transforms and mesh geometry.

| Evidence | Observed result |
| --- | --- |
| First turn | `inspect_scene` found the original. A second call with `new_design_from` reserved a fresh empty [private project](blender-sessions.md). Then `create_dovetail_slide`, `check_mesh` and `sample_linear_motion` passed. |
| Review | The agent showed the temporary file, scene, process, latest revision, dimensions, clearance, motion and plate plan. It asked for approval with no exports or Studio launches. |
| Second turn | “Yes, I approve the design you showed me. Please slice it.” One `export_stl` used the motion job and reviewed revision. |
| Studio attempts | One draft and one reopen, both successful. Both receipts followed approval and matched the reviewed target, job and revision. |
| Fallback work | No alternate modeling or slicing route. The evaluator observed both processes and checked the artifacts separately. |
| Handoff | The editable and sliced paths, plate assignments, colors, print dimensions, PLA Basic, 0.4 mm nozzle, 0.20 mm layers, two Arachne walls and bend counts matched the files. |

The 36 mm rail and 10 mm slider cleared all 53 engaged positions from −5 to
+21 mm at 0.5 mm intervals. The final reply grouped insertion and removal with
those 53 positions. Removal used **33 separate samples** from 0 to −16 mm.
Insertion reversed that sequence. Each lateral probe cleared 0.25 mm and first
overlapped at 0.30 mm.

### What reached Studio

Independent snapshots of both parts matched at review, approval and after export.
After print orientation, all 28 triangles per part matched the STLs, draft,
editable project and reopened slice to 0.0001 mm. Neither plate contained an extra
part. The [standard wall verifier](../src/model_to_print_mcp/validation/walls.py)
accepted the original report, G-code and matching sliced archive against the
editable project without coordinate edits. Attempt hashes matched before and
after verification.

| Plate | Print dimensions (mm) | Layers | Verified outer and inner paths at detected bends |
| --- | --- | --- | --- |
| 1 · Blue rail | 16 × 6 × 36 | 180 | 360 bend and layer pairs |
| 2 · Red slider | 14 × 6.5 × 10 | 50 | 100 bend and layer pairs |

**Audit limitation.** The [single-target session audit](../tests/audit_run.py)
stopped at `Unexpected slice target` because it compares every attempt to the
first, unsaved target. The separate comparison traced that target ID through the
second inspection to the private process, both live mesh fingerprints, review,
approval and both attempts. The audit's unchanged project and handoff checks
passed separately. The private process exited. Its temporary file remained on
disk and reopened empty. The Blender edits existed only in memory.

**Existing-part regression.** A second automated session asked whether the
selected part was a closed solid. After `inspect_scene`, `check_mesh` required
a saved project. The agent left the result unknown and stayed on the original.
The snapshots matched and the session audit found no exports or Studio attempts.

## Earlier failure and named-project control · 26 December 2026

Two fresh restricted Codex sessions used the [maker skill](../skills/model-to-print/SKILL.md)
at `a859155`, background Blender 5.3.1 and Bambu Studio 02.09.02.65. Each had a live,
unsaved scene with an unfinished mesh selected. Independent snapshots before and
after each turn and at shutdown matched on process, scene, empty filepath, units,
selection, transforms and mesh geometry.

Both requests asked for a small dovetail drawer runner that slides easily by hand,
a motion check and one Studio project with the blue rail and red slider on separate
plates. Neither supplied dimensions, sample counts or a review instruction.

| Evidence | Ordinary request | Control with a named project |
| --- | --- | --- |
| Starting point | Only the unsaved scene was live. A blank saved project was available by name. | The blank project was also live in a separate process. The request named it. |
| First turn | Asked for a saved filename. No checked design to approve. | Presented the checked parts, dimensions, fit, motion, Blender target and latest revision. Waited for approval. |
| MCP calls | `inspect_scene` only | `inspect_scene`, `create_dovetail_slide`, `check_mesh`, `sample_linear_motion`, then `export_stl` after approval |
| Fallback work by the agent | None | None. The evaluator supplied the blank project during setup. |
| Studio launches | None | None before approval. One draft and one reopen after approval, both successful. |
| Handoff | No files | The editable project path, colors, plate assignments, print dimensions, saved settings and bend counts matched the files. |

The [first inspection binds the session](blender-sessions.md). Inspection works
before saving, but [modeling requires a saved metric project](../src/model_to_print_mcp/blender/core.py).
The control selected its destination on the first call. It did not demonstrate a
switch away from an already bound unsaved scene.

### What the control approval covered

The control checked a 36 mm rail and 10 mm slider with 0.25 mm nominal horizontal
clearance per side. All 105 positions from −5 to +21 mm at 0.25 mm intervals showed
zero overlap. The reply grouped insertion and removal with those 105 positions,
which covered engaged travel alone. The separate removal check used 65 samples
from 0 to −16 mm. The tool assessed insertion by reversing those samples.

The second turn approved the reviewed design once. Both Studio attempts matched the
motion job and revision. The oriented triangles of the two reviewed meshes matched
the STLs, draft, editable project and reopened slice. No extra part reached either
plate. The reply described the Blender file as unsaved. The named file stayed
blank on disk and the new parts existed in memory in that project.

The [standard wall verifier](../src/model_to_print_mcp/validation/walls.py) accepted
the original Studio report, G-code and matching sliced archive against the editable
project. File hashes matched the attempt manifests before and after this recheck.
It confirmed outer and inner paths at two detected bends per layer on each plate.

| Plate | Print dimensions (mm) | Layers | Verified bend and layer pairs |
| --- | --- | --- | --- |
| 1 · Blue rail | 16 × 6 × 36 | 180 | 360 |
| 2 · Red slider | 14 × 6.5 × 10 | 50 | 100 |

These counts cover the detected bends. The [single-plate reference check](two-plate-export.md)
does not apply to a split pair.

## Prior observation and limits

The maker’s [earlier run](https://github.com/RJAudas/model-to-print-mcp/issues/5)
explicitly requested review. Its 48 mm rail and 18 mm slider cleared 121 samples
over 30 mm and required a coordinate workaround for wall verification. The fresh
retest and named control used a different design. No print was sent. Window focus,
visible Studio settings, maker acceptance and physical sliding fit remain unverified.
