# Print orientation and wall continuity

## Every exported part

The server compares both ends of X, Y and Z on each evaluated mesh. It reports the projected area of steep overhangs, contact within 0.001 mm of the bed and the weakest measured transition at up to four prominent horizontal ledges per axis. At each ledge it estimates how much solid section continues across that plane, relative to the larger adjacent section. Flipping the part can change its overhangs without improving that connection.

For recognized straight extrusions with shoulders the server prefers a continuous profile in each layer. For other meshes it prefers bed contact, then balances loss of section, overhangs and footprint. A specified load axis stays in the layer plane. Use the [axis options](tools.md#export) for known loads and reviewed poses, including parts with a required presentation face. Check the reported build height, stability, mating faces and support access. There is no automatic inference of service loads or search over tilted poses.

Whole-part area can hide a thin arm next to a large mass. Check every critical root separately in Preview, especially when `roots_checked` is false. Inspect both walls through the bend where a broad base splits into smaller features. Check the first and last layers as well as the transition. A seam, a terminated inner wall or gap fill may interrupt the path. Try moving the seam or changing the pose and reslice if needed.

## Choose the load path

The reference load tends to spread the two jaws across the section as they retain the rail. The slide direction is X in the assembly. Put that axis along print Z so each layer follows both jaws into the backing. This also keeps the rail head joined to its base within each layer. A different load along the slide, excessive build height or poor adhesion needs a separate design review.

| Carriage pose | Bed contact on this model | What to inspect |
| --- | ---: | --- |
| Channel down | Two feet | The bridge and support contact inside the fit surface |
| Channel up | 140 mm² | The base splits into two small interlayer connections |
| On end | 56 mm² | Wall continuity at both bends, seam location and the first layer |

The 36 mm upright rail has 64 mm² of model contact, a 6 mm narrow footprint and a height-to-width ratio of 6. Check bed adhesion and brim access. Automatic orientation may prefer the broader face. Preserve the chosen bed face when arranging.

## What the server measures

The STL check recognizes a simple, axis-aligned extrusion from two matching cap boundaries and paired side triangles. It checks the profile on both sides of each abrupt shoulder. Intersecting the two interval sets gives separate root widths. Flipping the part swaps those intervals and leaves the intersections unchanged.

- `bounds_mm` in the mesh report and `assembly_dimensions_mm` on reoriented files refer to the Blender pose. Export `dimensions_mm` refers to the final print copy.
- `orientation.end_face_mm2` is the geometric section area. `shoulders` lists material spans in the profile, measured along the other axis from `section_rise_axis`. Levels start at its minimum. `flat_joint_areas_mm2` gives nominal interlayer area for each root if built along that rise axis.
- For the demo, the 14 mm backing meets two 1.625 mm roots over 10 mm of carriage length. Each has 16.25 mm² of nominal contact in a flat build. `width_per_path_mm` divides each root by two faces and the two default wall loops. That gives 0.40625 mm per path here. Actual bead widths, overlaps, voids, seams and strength require separate checks.
- The service rotates the staged copies only. No mesh edit, new joint or Blender transform is needed. `toolpaths_verified` is true only for the reference pair after the specific G-code checks below pass.

Use `profile_axes` to require an end-face check on a known straight extrusion. It covers horizontal discontinuities in the section. It cannot find arbitrary stress concentrations, curved transitions or local wall thinning. The limits for this check are 4,096 triangles, 512 section levels, 32 shoulders and 32 connections per shoulder. Subdivided sides, tilted axes and tapered profiles can fall back to the general bed comparison. A failed required profile check or an edited slide without identifiable roots blocks export.

## Automatic Studio project

With both Studio settings configured, open the returned `studio_project.path` **as a project**. Each batch uses one filament and the local machine and process profiles. Studio arranges the print copies without choosing a new bed face. The server enables Arachne, support and prime tower, keeps at least two wall loops and records the desktop process overrides after the last Studio rewrite. It discards temporary G-code from the editable file, then reopens it for a test slice with arrangement disabled. Each plate must use Arachne, and every part must appear once with its expected triangle count, dimensions and base height. No print is sent.

The reference pair uses additional first-layer settings only with the matching P3C 0.4 mm, PLA Basic, textured PEI and 0.20 mm Standard profiles. Other parts keep the normal first-layer settings. Inspect strength-critical toolpaths on those parts manually. For a painted or multicolor project preserve its assignments in a separate editable master and verify the settings again after the final save.

## Apply the defaults to a project copy

For an external workflow or STL-only export, apply Arachne and at least two walls in the slicer. Enable support and prime tower, then check whether either actually extrudes. Use a trusted, resolved Bambu Studio process JSON with no parents or includes to create a separate process file for the CLI.

```powershell
uv run python -m blender_print_mcp.process process.json print-process.json
```

The helper preserves higher wall counts and leaves installed presets alone. Keep machine and filament settings local.

### Preserve overrides on desktop reopen

After the last import or CLI export, apply the process defaults to a separate, trusted, editable Bambu Studio project without embedded G-code. Add `--coupon` only for the reference plate below.

```powershell
uv run python -m blender_print_mcp.process assembled.3mf checked.3mf
```

Studio can load Classic from the installed preset even when the project JSON and CLI slice say Arachne. The helper records the requested keys in the process entry of `different_settings_to_system` as well as their values. It preserves unrelated preset keys, filament and printer groups and the models. It rejects conflicting local overrides. Reapply after another CLI export because Studio can regenerate that list.

Open the final copy as a project in desktop Bambu Studio. Check **Process → Global → Quality → Wall generator** before slicing. Expect **Arachne** without manually switching it. Verify seams, support and plate settings as well. Record GUI and CLI results separately.

## Check the full-size example

The following settings were tested with Bambu Studio 02.09.02.65, 0.4 mm nozzle, PLA Basic and 0.20 mm layers. For this specific test, the carriage opens toward −Y, the rail head points toward +Y and the slots run along Z. Use the exported pose, translate the parts apart and disable automatic rotation. For an otherwise identical reference process run

```powershell
uv run python -m blender_print_mcp.process process.json coupon.json --coupon
```

This example moves seams to the back, disables single-wall first and top layers, sets first-layer line width to 0.40 mm and uses 0.08 mm elephant-foot compensation. Those last two settings kept the first inner loop continuous in the test slice. They can affect bed contact and entry fit. Check for first-layer flare on the physical print. They are specific to this coupon and do not apply to normal process copies.

After setting up the project, slice a trusted copy into a fresh directory. Use the CLI output folder containing `result.json` and `plate_1.gcode`.

```powershell
& $studio --orient 0 --arrange 0 --slice 0 --outputdir $out $project
uv run python examples/check_dovetail_slice.py $out
```

The offline check uses fixed cuts across the sloped wall and the backing near each bend of the unscaled 0.25 mm gap demo. It requires an uninterrupted positive extrusion through both cuts within 4.5 mm of path length, separately for inner and outer wall on each side. A travel, retraction, wipe, layer change, feature change or long detour breaks the connection. The distance and probe positions are specific to this geometry. It expects Bambu Studio linear wall moves with relative extrusion, no support paths and one plate. Missing paths or unsupported data require inspection. It does not evaluate other designs, arbitrary rotation, adaptive layers, material adhesion or strength.

For a control, change only the wall generator to Classic in a disposable copy. In the reference slice, Classic split the inner paths at both carriage roots on all 50 layers. The tuned Arachne project carried both walls through both bends on all 50 carriage layers and all 180 rail layers. Confirm this again after changing process, orientation or geometry. Inspect the first layer, brim and mating surfaces. A physical trial still needs insertion, travel, rocking, repeated use and an appropriate retention load.
