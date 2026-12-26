# Drawer runner from an unsaved Blender scene

**The ordinary request stopped before design review.** The agent found the unsaved
scene and asked which saved Blender project to use. That question remains pending.
A separate run that named a saved destination reached review and verified both plates
without a coordinate workaround.

## Automated retest · 26 December 2026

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

## What the approval covered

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
over 30 mm and required a coordinate workaround for wall verification. The control
used a different design. No print was sent. Window focus, visible Studio settings,
maker acceptance and physical sliding fit remain unverified.
