---
name: blender-print
description: Use Blender Print MCP to inspect Blender meshes, generate slides, test motion, orient functional parts and export verified STLs and editable Bambu Studio Arachne projects.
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

Before calling `export_stl`, identify load directions, seams, required presentation faces and support access for every part, including existing meshes. Map part IDs to world axes. Supply `load_axes` to keep a known force in the layer plane. Supply `profile_axes` for a known straight extrusion, for example `{"203":"X"}`. Supply signed `build_axes` for a deliberately chosen pose, such as Z for a flat relief. The server compares six faces and prioritizes continuous sections through recognized shoulders. Review each decision, especially on tall or complex parts.

Call `export_stl` with the passing job and a fresh folder name. Lead with `studio_project.path` and instruct the maker to open the 3MF as a project. Report the print dimensions separately from the assembly dimensions. The automatic batch uses one material. Preserve a multicolor master's palette and overrides through a dedicated colored project. If Studio is unconfigured, say that only STLs were created and prepare an editable Arachne project using the available local workflow before claiming a Studio handoff. Never skip an obstacle, shorten the test or bypass a refused export.

## Review the print pose

For a loaded jaw, hook or flange, trace the force into the base. Compare each narrow root separately, including the layer where a broad section splits. Flipping a channel onto its back can remove supports while leaving both roots dependent on small interlayer contacts. Prefer a pose that carries walls around those bends in the same layer when the load acts across the profile. Check bed stability, build height, mating surfaces and access to remove supports. Preserve the assembly pose for motion testing.

Use Arachne by default. STL carries no process settings. Apply the returned defaults to a project copy and verify them after reopening, including local overrides. Inspect the actual extrusion paths on both sides, including the first and last layers. Look for two wall paths continuing from the base around each bend. Flag a seam, split loop, gap fill or single path at the root even when the wall count says two. Move the seam away from the loaded corner and reslice before considering geometry changes. Report unresolved risks. Separate geometry, toolpath and physical evidence.

The configured server records desktop overrides and re-slices the editable copy. For other trusted unsliced Bambu projects or a later rewrite, run `python -m blender_print_mcp.process assembled.3mf checked.3mf` after the last export. Use `--coupon` only for the full-size reference plate. Verify **Global → Quality → Wall generator** in the reopened desktop project when possible. A CLI pass leaves desktop settings unverified. Only the reference dovetail has automated bend probes. Inspect critical areas manually on other models.
