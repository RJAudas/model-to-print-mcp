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

When export is requested and the checks pass, call `export_stl` with the current job and a new folder name. Return the measured file dimensions and relative paths. Respect refusals. Never omit obstacles, shorten the requested test, or switch to direct Python to obtain an export.
