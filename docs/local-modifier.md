# Reinforce a clamp band in Bambu Studio

A clamp can press on just a short band of a rectangular post. Give that band six walls and keep three above and below it. This local command creates a new editable Studio project. It leaves the source and the installed presets alone.

Use a trusted, private project and a new filename on a local filesystem that supports hard links. Configure [Studio](windows.md) with `MODEL_TO_PRINT_STUDIO`. The command uses the profiles embedded in the project. From a locked installation, run this example with the exact Studio object name and the two heights in millimeters above the bed.

```powershell
uv run --locked python -m model_to_print_mcp.local_modifier control.3mf collar.3mf --part post.stl --band-mm 2 3.6
```

Open the result **as a project**. Look for **Clamp collar** under the selected object. The box extends 1 mm past each side so its edges sit outside the printable section. Only the box carries the six-wall setting. Keep the project private as it contains the original machine settings and part details. The command sends nothing to a printer.

The command clears the temporary Studio workspace before releasing the project. If a `cleanup_warning` appears after success, the verified project is available. Remove the extra temporary link named in the warning when it is unlocked.

## Supported case

Use a single Studio plate with uniquely named, unrotated rectangular solids, each with one instance, one mesh component and twelve triangles. Start with one filament, a 0.4 mm nozzle and three Arachne walls saved as explicit desktop overrides. Use whole layers inside the part, with room for all six walls. Existing modifier volumes, local process overrides, height ranges and ambiguous or unsupported paths stop the check.

The box covers the selected part's cross-section between two Z limits. This command does not select a patch along one face or change a whole object's process after a bridge review. It runs separately from live exports and MCP. Use this command's own verification for the modified project. The ordinary slice checker treats mesh components as printable solids.

## What the checks establish

Studio slices a private baseline and reopens the editable candidate without arranging or reorienting the plate. The command checks the named modifier's role, local count and transformed vertices against the selected solid. It compares global settings, printable meshes, placement, reported bounds and triangle counts. A private edit of the reopened modifier to four walls must change the local paths again. Only the six-wall editable copy is kept.

The check follows each labeled, positive wall extrusion around all four faces on every layer. Each circuit must be distinct and uninterrupted, with at most 0.10 mm between its ends at the seam. At both Z limits, the outer three circuits must line up across adjacent layers. Outside the band and on neighbors, it compares ordered extrusion segments including infill and skins, allowing 0.005 mm coordinate tolerance and 0.000011 mm of relative filament rounding. Travel and timing can differ. A change in supporting fill outside the band stops the command even when the wall counts look right.

With the [reference P3C profiles](testing.md#background-integration-checks), run `uv run --locked python tests/local_modifier.py` for the isolated comparison. It makes a 36 × 14 × 8 mm post and a 16 × 12 × 8 mm neighbor with 0.20 mm layers. The first control has sparse infill around the band and must be refused. A second control already has ten bottom and 23 top shell layers before the modifier is added.

| Location on the second control | Original | Reopened | Private edit |
| --- | ---: | ---: | ---: |
| Post, layers 1–10 | 3 | 3 | 3 |
| Post, layers 11–18 | 3 | 6 | 4 |
| Post, layers 19–40 | 3 | 3 | 3 |
| Neighbor, all 40 layers | 3 | 3 | 3 |

These are sliced wall counts. Desktop selection and movement of the modifier remain maker checks. Verify the actual load, adhesion between layers and strength separately. After any edit, slice and inspect the new paths again.
