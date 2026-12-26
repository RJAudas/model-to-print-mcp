# Prepare an existing STL

Use `prepare_stl` when you have a trusted mesh and want an editable Bambu Studio project and a checked test slice. It works without Blender or Lab. For a project you already sliced, use [verify_slice](tools.md#verify-an-existing-slice).

## Setup

Install the Python server and [configure Studio and its profiles](windows.md#3-configure-the-demo-project). In the [example configuration](../examples/config.example.toml) enable `prepare_stl`. For a file-only installation omit the two Blender keys. Set `MODEL_TO_PRINT_INPUT` to a dedicated local directory of trusted STLs and keep output and private state separate. Use relative input names. Keep other writers out during the check.

## Example

This bracket measures 4 × 16 × 12 mm along the source X, Y and Z axes. Its load acts along Y. With X pointing up, the 16 × 12 mm end rests on the bed. The mark identifies a turn on that end.

```json
{
  "source": "Angle.stl",
  "units": "mm",
  "expected_dimensions_mm": [4, 16, 12],
  "load_axes": ["Y"],
  "folder": "angle",
  "build_axis": "X",
  "wall_bends": [
    {"before": [4.2, 3], "corner": [3, 3], "after": [3, 4.2], "material_side": "left"}
  ]
}
```

- **Scale** — STL has no reliable unit declaration. Supply `mm`, `cm`, `m` or `in` and independent overall dimensions in millimeters before rotation. Ask the maker if unknown. A mismatch over 0.001 mm on any axis stops the job. Two matching mistakes can still give the wrong size.
- **Solid** — Supply one closed, connected, outward-wound solid in binary or standard line-based ASCII STL, up to 32 MiB and 200,000 triangles. The server checks the millimeter copy for open and non-manifold edges, winding, tiny edges, degenerate faces and positive volume. It joins exactly matching vertices and makes no repairs. These checks cannot rule out every self-intersection.
- **Pose** — Give one or two distinct load axes from X, Y and Z. Each must stay in the layer plane. Omit `build_axis` for automatic [orientation](print-orientation.md) or specify X, Y, Z, -X, -Y or -Z for the direction pointing up.
- **Bends** — Add any critical [turns](print-orientation.md#verify-load-bearing-bends) to the automatic checks. Give 1–64 marks in print XY millimeters from the rotated part's minimum corner before arrangement. Use `left` or `right` for the material side along the path. Optional `z_range_mm` limits a mark to a height interval above the bed. Omit `wall_bends` if no additional turns are required.

## What comes back

Use a fresh [folder name](tools.md#export) under `MODEL_TO_PRINT_OUTPUT`. Studio reopens the editable project in the background and slices with the bed face locked. The server checks dimensions, saved process overrides, Arachne and the actual wall paths. A failed check or missing Studio configuration withholds the whole folder. The input and previous outputs stay unchanged.

| File in this example | Purpose |
| --- | --- |
| `angle.3mf` | Open this editable project in Studio and review the machine settings. |
| `angle.gcode.3mf` | Inspect the separate test slice. |
| `part-1.stl` | Oriented millimeter copy. |
| `stl-report.json` | Source and output hashes, dimensions, pose, marks, saved settings and wall results. Paths start at the output root. |

A verified turn has two continuous wall paths on each checked layer. `no_bends_detected` gives no bend evidence. Review untested regions separately. The file cannot establish original design constraints, assembly clearance, motion or approval. A refused live export still requires its original checks. Never substitute an STL for that job.

To reproduce the background engineering example with the reference profiles, set `MODEL_TO_PRINT_STUDIO` and `MODEL_TO_PRINT_PROFILES` and run `uv run --locked python tests/stl_input.py <fresh-private-folder>`. The synthetic bracket should pass all 20 layers and the thin control should lose an inner wall without releasing a second folder. This leaves the desktop display and physical fit for the maker to assess.
