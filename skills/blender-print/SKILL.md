---
name: blender-print
description: Use Blender Print MCP to inspect existing Blender meshes, create a dovetail slide, check sampled linear travel, explain validation failures, or export verified STL parts.
---

# Blender Print

Use the five print tools in the connected Blender session. Run only the operations the maker requests. Leave manual edits, saving the original and printing under the maker's control.

## Establish the target

Call `inspect_scene` first. Match file, scene, selected objects and dimensions to the request. Resolve ambiguous roles before changing a model. The supported editing setup is a saved metric scene in Object Mode, with one Blender unit per millimeter. Explain a mismatch without rescaling the project.

For a requested slide, use `create_dovetail_slide` with the inspected target and a fresh collection name. Preserve the returned rail and carriage IDs. Report gaps as horizontal millimeters per side. The example gap is specific to the demonstration.

## Choose the checks

- Call `check_mesh` with the IDs to export. A selected bracket can use the resulting job directly. Explain defects per part if no job was issued.
- For generated slides or requested travel, use `sample_linear_motion` on that job. Identify the moving part, every fixed part including stops, signed world axis, distance and step. The generated carriage moves against its rail. Include obstacles even when they will stay out of the STL files.
- Report the sample interval, first blocked position and obstacle when present. Distinguish contact from positive volume. A clear result covers the tested positions only. Leave clearance, retention, strength and physical fit unverified unless supported by separate evidence.

## Finish safely

On a failed or incomplete test, name the affected parts, show the measurement and explain what to recheck. After edits, inspect again and repeat all required checks with the original obstacles and travel. After an uncertain write, inspect the actual scene and output folder before considering another change. Never replay the write automatically.

When export is requested and the checks pass, call `export_stl` with the current job and a new folder name. Generated dovetails automatically stand on their ends. For other straight extrusions loaded across the section, pass `profile_axes` only when the extrusion axis is known, for example `{"203":"X"}`. Leave other parts as modeled. Return the measured print dimensions and paths separately from the assembly dimensions. Respect refusals. Never omit obstacles, shorten the requested test, or switch to direct Python to obtain an export.

## Review the print pose

For a loaded jaw, hook or flange, trace the force into the base. Compare each narrow root separately, including the layer where a broad section splits. Flipping a channel onto its back can remove supports while leaving both roots dependent on small interlayer contacts. Prefer a pose that carries walls around those bends in the same layer when the load acts across the profile. Check bed stability, build height, mating surfaces and access to remove supports. Preserve the assembly pose for motion testing.

Use Arachne by default. STL carries no process settings. Apply the returned defaults to a project copy and verify them after reopening, including local overrides. Inspect the actual extrusion paths on both sides, including the first and last layers. Look for two wall paths continuing from the base around each bend. Flag a seam, split loop, gap fill or single path at the root even when the wall count says two. Move the seam away from the loaded corner and reslice before considering geometry changes. Report unresolved risks. Separate geometry, toolpath and physical evidence.

For editable Bambu Studio projects, run `python -m blender_print_mcp.process assembled.3mf checked.3mf` on a trusted unsliced copy after the final CLI export. This records the process overrides that survive the desktop preset merge. Use `--coupon` only for the full-size reference plate. Verify **Global → Quality → Wall generator** in the reopened desktop project when possible. A CLI pass alone leaves desktop settings unverified.
