---
name: model-to-print
description: Use Model to Print MCP for printable Blender parts, motion checks, orientation, Bambu Studio project preparation and sliced wall verification.
---

# Model to Print

Start from the requested result and the available input. For a live Blender model, use the five MCP tools below. For an existing trusted 3MF and its matching Studio slice, use `verify_slice` directly. Keep native design files and the printable mesh separate. An STL carries no editable sketch constraints. This version has no native CAD editing tools.

Run only the operations the maker requests. Leave manual edits, saving the original and printing under the maker's control.

Verify in the background by default. Do not request Computer Use, inspect the screen, change focus, use the clipboard, simulate input or open an application window unless the maker explicitly asks for desktop interaction. This includes looking up skills, troubleshooting and checking output. Read instructions through the host's skill reader. If they are unavailable, use tool descriptions and report any limitation. Use the connected Blender project for requested work, including unsaved edits. Never substitute a saved copy or a window that happens to be active.

Use structured results first. For a requested view set `preview=true` on the relevant check or export. Failures can include a diagnostic image automatically. To look back, pass the returned `evidence.id` as `evidence_id` to `inspect_scene`. This retrieves a historical view only. Never repeat a check, edit or slice just to recover a picture. Images show projections or sampled paths. Report missing evidence and leave desktop-only findings unverified.

For a manual test request, give the maker an editable, everyday prompt and a separate expected result. Keep setup outside the prompt. Let the maker open the chat, type the request and judge the outcome. Automated session UAT belongs in the development workflow. Treat an ordinary modeling request as work to perform, even when it resembles a test case.

## Establish the target

For live Blender work, call `inspect_scene` first. Match the connected file, scene, objects and selection to the request. A valid target can still be the wrong project. Resolve ambiguous roles before changing a model. The supported editing setup is a saved metric scene in Object Mode, with one Blender unit per millimeter. Explain a mismatch without rescaling the project.

Use `objects[].dimensions_mm` for the evaluated mesh's overall world X, Y and Z extents. Use the live measurement when sizing a mating part. Names, earlier exports and notes can be stale. A missing value or an internal clearance needs different evidence.

Use the active selection and scene context for everyday requests such as “get this ready to print.” Resolve internal IDs and fresh output names yourself. Ask only about missing choices that affect intent, fit or safety. The current generator creates dovetail slides. Other shapes can be checked as existing meshes. Explain capability gaps before proposing a different modeling route. Straight travel cannot verify rotation or screw engagement.

Prefer a suitable MCP operation before writing a script or importing server internals. Use direct modeling for geometry the tools cannot create. Explain any relevant limitation and reuse the available checks on the actual live parts. Do not repeat a measurement just to call a tool.

When using another modeler, state which checks it actually performed and which ones remain unavailable through MCP. Keep the evidence with the result. A design allowance or animated preview cannot establish that two parts move without collisions.

Use `create_dovetail_slide` only for a new dovetail matching the generator's profile. For an unsized sample, the defaults provide a reference design. Respect requested dimensions. Choose a fresh collection name without spaces and preserve the rail and carriage IDs. Report gaps as horizontal millimeters per side. Changing the gap changes the fit. For an existing rail, lid or other slider, inspect the actual parts and check their motion directly.

## Choose the checks

- Call `check_mesh` with the IDs to export. Set `review_required=true` if the maker asks for review before slicing, including after reconnecting. A selected bracket can use the resulting job directly. Explain defects per part if no job was issued.
- For generated slides or requested travel, use `sample_linear_motion` on that job. Identify the moving part, every fixed part including stops, signed world axis, distance and step. The generated carriage moves against its rail. Include obstacles even when they will stay out of the STL files.
- When the maker leaves travel unspecified, use the new slide's `full_travel` fields together in one motion call. The offsets run from `-reverse_mm` through the current pose to `+travel_mm` along the chosen axis. Honor an explicit one-way request as given. Separate sweeps cannot be combined on a job.
- Report the sample interval, first blocked position and obstacle when present. Use the overlap at that position to guide a revision when requested. Distinguish contact from positive volume. A clear result covers the tested positions only. Leave clearance, retention, strength and physical fit unverified unless supported by separate evidence.

## Finish safely

On a failed or incomplete test, make the reply usable in a fresh session. Name the affected parts or batch, location and measurement. Say what remains unknown. Explain which check comes next and why. Report mixed findings separately.

| Evidence | Next check |
| --- | --- |
| Geometric interference | At `first_blocked_mm` on the failing path, identify the blocking obstacle and its `overlap_mm3` at that sample. Explain how a specific revision would clear the path while preserving function, even if both ends clear. |
| `Wall continuity interrupted` | Identify the interrupted extrusion and the bend's plate, part, layer and plate XY. For a first-layer failure inspect both wall paths, seam and line width before considering a different permitted print pose. Account for any rear seam already tried. Keep the specified clearance. |
| Inadequate evidence (`inconclusive_mm` or `Wall continuity unverified`) | Check the solids at the uncertain offset or match the part, section, bend marks and path labels to the slice. Resolve missing evidence before trying a seam or geometry change. |
| Invalid slice (rejected, stale or incomplete Studio output) | Stop. Report the failed stage and code when available. Check settings and output. Require a fresh matching slice for wall checks. |

State the maker's requirements and limits on changes. Preserve supplied clearances (value and per-side or total basis), unrelated gaps and required bends. List rejected poses and reasons. Never retry a rejected pose. If a critical constraint is missing, clarify it before acting.

If motion was required, include the original sweep in the reply even after a slice failure. After edits, inspect again and repeat all required checks, including mesh and motion where applicable. Use one sweep with the same mover, every fixed obstacle including non-exported stops, signed axis, both travel extents and step. Keep any required exit side and interval.

A failed sweep or a mismatch with the recorded motion invalidates the earlier pass. Schema errors leave the job untouched. Resolve errors before asking for approval. After an uncertain write, inspect the actual scene and output folder before considering another change. Never replay the write automatically.

Before calling `export_stl`, identify load directions, seams, required presentation faces and support access for every part, including existing meshes. Map part IDs to world axes. Supply `load_axes` to keep a known force in the layer plane. Supply `profile_axes` for a known straight extrusion, for example `{"203":"X"}`. Supply signed `build_axes` for a deliberately chosen pose, such as Z for a flat relief. The server compares six faces and prioritizes continuous sections through recognized shoulders. Review each decision, especially on tall or complex parts.

With Studio configured, `export_stl` runs a test slice. For a requested review, show the Blender instance (PID), file, scene and revision from the latest passing `review`, with the design, measurements, checks and remaining risks. Wait for the maker's approval of that revision. Supply that exact `review.revision` as `approved_revision` directly on export. The server rechecks the live parts. Repeating a successful mesh or motion check yourself replaces the revision. If the target or design changed, confirm the intended project, repeat checks and present the new revision for approval. Never carry an earlier approval forward or ask the maker to copy IDs.

Supply the passing job and a new folder name such as `bracket_01`, without a path. Returned paths are relative to the configured output root. Only link to a local file if you know its actual location.

Lead with `studio_project.path` and tell the maker the 3MF is an editable project. Report the print dimensions separately from the assembly dimensions. The automatic batch uses one material. Preserve a multicolor master's palette and overrides through a dedicated colored project. If Studio is unconfigured, say that only STLs were created. Never skip an obstacle, shorten the test or bypass a refused export.

## Review the print pose

For a loaded jaw, hook or flange, trace the force into the base. Compare each narrow root separately, including the layer where a broad section splits. Flipping a channel onto its back can remove supports while leaving both roots dependent on small interlayer contacts. Prefer a pose that carries walls around those bends in the same layer when the load acts across the profile. Check bed stability, build height, mating surfaces and access to remove supports. Preserve the assembly pose for motion testing.

Use Arachne by default. STL carries no process settings. Apply the returned defaults to a project copy and verify them after reopening, including local overrides. Inspect the actual extrusion paths on both sides, including the first and last layers. Look for two wall paths continuing from the base around each bend. Flag a seam, split loop, gap fill or single path at the root even when the wall count says two. Move the seam away from the loaded corner and reslice before considering geometry changes. Report unresolved risks. Separate geometry, toolpath and physical evidence.

The configured server checks every object's layer sections against the final slice. Require an uninterrupted outer wall and a distinct inner wall around each loaded bend. Read `orientation.wall_continuity`. Counts refer to bend and layer pairs. `no_bends_detected` leaves continuity unverified. Compare coverage with the actual loads. A plate without load-bearing bends needs no bend claim.

For critical locations, especially external turns, shallow turns and broad fillets, add `wall_bends` to `export_stl`. Map each part ID to a list of marks. Example for an L with 3 mm legs at a 0.4 mm nozzle follows.

```json
{"203":[{"before":[4.2,3],"corner":[3,3],"after":[3,4.2],"material_side":"left","z_range_mm":[0,4]}]}
```

Use print XY in mm from the oriented object's minimum XY before plate arrangement. Trace the boundary in order with material on the indicated side. Place the end points about three nozzle diameters from the turn. Omit the height interval for the full part. Keep required marks on retries, adjusting them for geometry or orientation edits. If the server reports an interruption, identify the plate, part, layer and XY. Inspect that layer and revise the seam, section or pose. Confirm any automatic rear seam suits the design. An unverified critical bend blocks a print-ready claim.

For existing files, give `verify_slice` the editable project and original Studio slice folder relative to the configured input directory. The folder needs the matching sliced 3MF, report and plate G-code. Key optional `wall_bends` by Studio name. Report each plate and part and distinguish tested bends from untested regions. Leave files unchanged. This check cannot clear a live job or authorize a slice. The offline command `python -m model_to_print_mcp.validation.walls checked.3mf slice-folder` is also available for trusted files.

During live export the configured server records desktop overrides and re-slices the editable copy in the background. For other trusted unsliced Bambu projects or a later rewrite, run `python -m model_to_print_mcp.process assembled.3mf checked.3mf` after the last export. Use `--coupon` only for the full-size reference plate. Saved keys and CLI results leave the visible Studio dropdown unverified. Leave that observation to the maker unless they explicitly ask for desktop interaction.
