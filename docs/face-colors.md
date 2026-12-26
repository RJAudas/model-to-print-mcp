# Several filament colors on one part

Assign materials to the faces of a single Blender mesh. Run `check_mesh` on that part
and read its `material_slots` list. The indices refer to the evaluated mesh and start
at zero. Each used slot needs a material. Complete the usual checks and obtain any
required approval before [exporting](tools.md#export).

For example, a book cover uses material 2 for the indigo field, 3 for the ivory
artwork and 0 for the gold trim. Slot 1 is unused. Add this option to `export_stl`.

```json
{
  "face_colors": [
    {"material_slot": 2, "color": "#362E6E"},
    {"material_slot": 3, "color": "#FFFFE0"},
    {"material_slot": 0, "color": "#D4AF37"}
  ]
}
```

List order sets Studio filament slots 1, 2 and 3. Supply 2–16 distinct RGB colors
and map each used material slot exactly once. Studio uses the configured filament
profile for all slots. Choose the RGB values explicitly. Shader nodes and textures
do not set the filament colors. Use [color plates](two-plate-export.md) separately
for groups of parts.

Open the **editable 3MF** to adjust the painted part. The STL carries geometry only.
The export returns the mapping in `studio_project.face_colors`. The server compares
the palette and paint on each triangle against the oriented mesh, reopens the
project in Studio and checks that each slot contributed material to the slice.
A changed assignment, missing color or failed wall check withholds the entire
folder. After a material edit, repeat the mesh check and any required review.

Inspect fine features in Studio's sliced preview and confirm the loaded spools.
The export checks paint and filament use. It cannot certify every extrusion or
the physical result.

## Background regression

With the [background test environment](testing.md#background-integration-checks)
and P3C 0.20 mm profiles, run
`uv run --locked python tests/face_colors.py <new-private-folder>`.
The fixture stages a single 48 × 24 × 1.6 mm cover in offline Blender, then
replays those snapshots through the normal export and queued Studio runs.
It checks all 44 triangles in each archive and samples top-surface extrusion
moves inside the field and two bands. The second case exchanges the bands'
materials with unchanged geometry and color totals. Their extrusion tools
must exchange locations too. These checks leave desktop and print observations
to the maker.
