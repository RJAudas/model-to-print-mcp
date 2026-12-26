# Print orientation and wall continuity

Use the connected Blender project, saved settings and matched slice data for background checks. All references to opening projects, the dropdown or Preview below are optional maker observations. Leave these pending during automation. Agents can [retrieve images of the recorded checks](tools.md#inspect-the-original-check) without interacting with the desktop.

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
- The service rotates the staged copies only. No mesh edit, new joint or Blender transform is needed. `toolpaths_verified` is true when at least one bend was tested and all tested bends passed.

Use `profile_axes` to require an end-face check on a known straight extrusion. It covers horizontal discontinuities in the section. It cannot find arbitrary stress concentrations, curved transitions or local wall thinning. The limits for this check are 4,096 triangles, 512 section levels, 32 shoulders and 32 connections per shoulder. Subdivided sides, tilted axes and tapered profiles can fall back to the general bed comparison. A failed required profile check or an edited slide without identifiable roots blocks export.

## Automatic Studio project

The server checks all three [resolved profiles](windows.md#3-configure-the-demo-project) before starting Studio. Each must be a named JSON object of the expected type with no remaining parent or include. If the process or filament declares a nonempty `compatible_printers` list, it must include the machine name. Use a positive layer height. The server checks the project’s saved profile IDs and layer height before reopening it.

Each Studio invocation has a new private folder. A nonzero exit or rejected report stops that attempt. A successful report needs a finite positive layer height and exactly the expected plates and parts. The report, requested sliced 3MF and G-code for every plate must be present, nonempty and at least as recent as the start of the attempt. Missing batch evidence takes precedence over diagnosing an individual bend.

With both Studio settings configured, open the returned `studio_project.path` **as a project**. Each batch uses the local machine, process and filament profiles. For two colors of that filament, request [two named plates](two-plate-export.md). Studio arranges the print copies without choosing a new bed face. The server enables Arachne, support and prime tower, keeps at least two wall loops and records the desktop process overrides after the last Studio rewrite. It discards temporary G-code from the editable file, then reopens it for a test slice with arrangement disabled. Each plate must use Arachne, and every part must appear once with its expected triangle count, dimensions and base height. No print is sent.

Every generated project disables first-layer and top single-wall shortcuts. The server calibrates the first layer only for the matching 36 mm rail and 10 mm carriage on the P3C 0.4 mm nozzle, PLA Basic, textured PEI and 0.20 mm Standard setup. Both calibrated sections use a rear seam and 0.40 mm first-layer lines.

| Horizontal gap per side | Width at each carriage root | Elephant-foot compensation |
|---|---|---|
| 0.25 mm | 1.625 mm | 0.08 mm |
| 0.30 mm | 1.550 mm | 0.04 mm |

Increasing the nominal gap widens the cavity. The 0.30 mm section lost the inner wall at both roots on layer one with the normal first-layer settings and with the 0.25 mm calibration. Reducing compensation to 0.04 mm kept the first-layer paths continuous in the test slice. The modeled clearance stays unchanged. Check first-layer flare and entry fit on a physical sample.

The server verifies each project against its measured sections. It also checks the reference cuts when both parts share one plate. For the 0.30 mm section the carriage cuts shift 0.075 mm outward on each side. Use `--gap-mm 0.30` with the offline reference checker for that variant. The standalone process helper's `--coupon` option still targets the original 0.25 mm example.

Other parts keep their normal first-layer width and elephant-foot compensation. For a painted or mixed-material project preserve its assignments in a separate editable master and verify the settings again after the final save.

## Verify load-bearing bends

Studio can put the seam at a loaded corner even with Arachne and two wall loops. The configured export checks every object on every plate. For each layer it intersects the positioned mesh with the layer midpoint and finds localized inside turns in that section. This gives a target even if the slicer omits the inner path entirely. The check follows the turn as its XY position changes with height.

Each target has a cross-section before the bend, one at the turn and one after it. A single positive extrusion must cross all three in order, in either direction. The outer path must stay close to the surface. A separate inner path must sit farther into the material at all three sections. Travel, retraction, wipe, tool or feature changes, other objects and new layers interrupt a run. Gap fill cannot replace a wall. A length limit excludes detours around the part.

The automatic scan targets concave turns of at least 30 degrees, including groups of closely spaced facets on a local fillet. It does not infer external forces. Exterior turns, shallow angles, distributed curves, joints between layers and stresses outside these sections need design review. Trace each known critical bend and **add a required mark** if there is any doubt about coverage. Marks never disable the automatic scan.

For example, the following `wall_bends` argument checks the inside corner of an L with 3 mm legs over the first 4 mm of height.

```json
{
  "203": [{
    "before": [4.2, 3], "corner": [3, 3], "after": [3, 4.2],
    "material_side": "left", "z_range_mm": [0, 4]
  }]
}
```

Measure the three surface points in millimeters from the oriented print copy's minimum XY, before Studio arranges it on the bed. Follow the boundary from before to after. Indicate which side of that walk contains solid material. Place each end point about three nozzle diameters from the turn, within 1.5–12 diameters. For an outside corner at the origin, try `[0,1.2]`, `[0,0]`, `[1.2,0]` with material on the left. A Z interval includes layer midpoints from the lower limit up to but excluding the upper limit. Omit it for the whole height. An empty interval, missing ID or unverified mark fails the request. Repeat marks on every new export and revise them after geometry or orientation changes.

Marks stay at the supplied XY coordinates. At every applicable layer, all three points must match one local boundary in order on the specified side, within 0.005 mm. If a taper moves the surface away from a mark, nearby wall paths cannot verify it. Use separate height ranges and matching points to cover the entire critical turn through a change in section.

Before checking any bend, the verifier matches every project plate to the fresh slice. Studio can report object bounds in project coordinates while each G-code file starts at its own plate origin. The verifier derives one XY offset per plate and applies it to the model sections and marked bends together. It leaves the G-code and slice report unchanged.

The sliced 3MF supplies a local first-layer footprint for each object. Even a footprint that matches the model's size can be displaced. The verifier checks its center against opposing straight outer walls of equal width. It requires at least two later layers of evidence per axis and checks every measurable layer for disagreement beyond 0.005 mm. Each printable model instance must belong to exactly one plate.

Studio can include one extra `wipe_tower` footprint on a multicolor plate. Each part on that plate gets a `prime_tower` entry with the tower's local `bbox_mm` and the shortest `clearance_mm` between the two first-layer bounding rectangles. Touching or overlapping rectangles block verification, even when the actual outlines might fit. A positive gap applies only to those footprints. Check higher layers and any printer-specific margin separately. A printable named `wipe_tower` still needs its own wall checks. Duplicate names remain ambiguous.

Very short parts, uneven brims, missing labels or shapes without suitable straight walls can leave continuity **unverified**. The first affected plate and part block the whole batch without a seam retry.

Once placement is established, the verifier reports each failed automatic turn and numbered mark with its plate, part, layer, height, plate XY and reason. A mark between layer midpoints shows its unsampled height range. Either result below withholds the batch.

- **Unverified** means the check lacks evidence. For example, a rounded entry may leave too little adjacent surface to measure a bend. Check the section, marks and local wall paths. Any unverified turn prevents a seam retry, even if another layer has a confirmed interruption.
- **Interrupted** means a measurable turn lacks two distinct continuous walls. Check the seam, material at the root and build direction. If these are the only failures, the MCP can move the seam to the back once on a private candidate and repeat the entire slice and checks.

For a part with required marks, read `requested_results` in input order and `automatic_status` separately. Each numbered mark lists its status, check count and first and last sampled layers. When a wall check fails, the refusal still summarizes the completed checks. For example, mark 1 can pass on layer 1 while the automatic scan finds an interrupted inner wall at the same XY on layer 2. The batch still fails.

Use the first failed layer diagram when available. No automatic change to part dimensions or installed presets occurs.

Read `orientation.wall_continuity` on every file. Counts are bend and layer pairs. `locations` shows up to 16 plate coordinates with the first and last layers seen. `locations_truncated` means the report was shortened. `verified` applies to the tested bends. `no_bends_detected` and a missing Studio configuration give no evidence of wall continuity. A physical trial is still needed to establish strength.

### Check a local Studio slice

The verifier expects Bambu Studio relative extrusion, absolute XY, labeled objects, layer-by-layer printing, direct millimeter mesh components and a single nozzle diameter. Use unique names per plate. Ambiguous sections, missing layer data and unsupported wall motion can block the check.

Use a trusted editable project and a new, empty local output folder. Set `$studio` to the Bambu Studio executable. Ask Studio to export the sliced copy in the same run that writes `result.json` and the plate G-code.

```powershell
$out = (New-Item -ItemType Directory -Path ./fresh-slice).FullName
& $studio --orient 0 --arrange 0 --outputdir $out --slice 0 --export-3mf slice.3mf checked.3mf
if ($LASTEXITCODE -ne 0) { throw "Studio could not slice the project." }
uv run python -m model_to_print_mcp.validation.walls checked.3mf $out
```

The command finds the sliced 3MF automatically. Multiple plates require exactly one archive that matches every plate, the positioned model and the external G-code byte for byte. If the evidence is missing or ambiguous, rerun Studio into a fresh folder. Do not edit the report. A single plate without a sliced archive can pass only if independent measurements confirm zero shift on both axes. Configured MCP exports always create a private sliced archive for each verification attempt.

The offline wall check rejects evidence older than the editable project. The reference checker below only receives the slice folder and rejects a completion report older than the plate G-code. Neither command can establish when an external Studio process ran or distinguish a complete older run of an unchanged project. Use a new empty folder for each run and check the process exit before starting either command.

The optional `--bends marks.json` file uses the same format keyed by Studio object names. This standalone command checks paths only. Verify Arachne and the saved overrides separately. The original reference checker below remains a second independent test for the exact coupon.

## Apply the defaults to a project copy

For an external workflow or STL-only export, apply Arachne and at least two walls in the slicer. Enable support and prime tower, then check whether either actually extrudes. Use a trusted, resolved Bambu Studio process JSON with no parents or includes to create a separate process file for the CLI.

```powershell
uv run python -m model_to_print_mcp.process process.json print-process.json
```

The helper preserves higher wall counts and leaves installed presets alone. Keep machine and filament settings local.

### Preserve overrides on desktop reopen

After the last import or CLI export, apply the process defaults to a separate, trusted, editable Bambu Studio project without embedded G-code. Add `--coupon` only for the reference plate below.

```powershell
uv run python -m model_to_print_mcp.process assembled.3mf checked.3mf
```

Studio can load Classic from the installed preset even when the project JSON and CLI slice say Arachne. The helper records the requested keys in the process entry of `different_settings_to_system` as well as their values. It preserves unrelated preset keys, filament and printer groups and the models. It rejects conflicting local overrides. Reapply after another CLI export because Studio can regenerate that list.

Open the final copy as a project in desktop Bambu Studio. Check **Process → Global → Quality → Wall generator** before slicing. Expect **Arachne** without manually switching it. Verify seams, support and plate settings as well. Record GUI and CLI results separately.

## Check the full-size example

The following settings were tested with Bambu Studio 02.09.02.65, 0.4 mm nozzle, PLA Basic and 0.20 mm layers. For this specific test, the carriage opens toward −Y, the rail head points toward +Y and the slots run along Z. Use the exported pose, translate the parts apart and disable automatic rotation. For an otherwise identical reference process run

```powershell
uv run python -m model_to_print_mcp.process process.json coupon.json --coupon
```

This example moves seams to the back, disables single-wall first and top layers, sets first-layer line width to 0.40 mm and uses 0.08 mm elephant-foot compensation. Those last two settings kept the first inner loop continuous in the test slice. They can affect bed contact and entry fit. Check for first-layer flare on the physical print. They are specific to this coupon and do not apply to normal process copies.

After setting up the project, slice a trusted copy into a fresh directory. Use the CLI output folder containing `result.json` and `plate_1.gcode`.

```powershell
$out = (New-Item -ItemType Directory -Path ./fresh-coupon).FullName
& $studio --orient 0 --arrange 0 --slice 0 --outputdir $out $project
if ($LASTEXITCODE -ne 0) { throw "Studio could not slice the reference project." }
uv run python examples/check_dovetail_slice.py $out
```

The offline check uses fixed cuts across the sloped wall and the backing near each bend of the unscaled 0.25 mm gap demo. It requires an uninterrupted positive extrusion through both cuts within 4.5 mm of path length, separately for inner and outer wall on each side. A travel, retraction, wipe, layer change, feature change or long detour breaks the connection. The distance and probe positions are specific to this geometry. It expects Bambu Studio linear wall moves with relative extrusion, no support paths and one plate. Missing paths or unsupported data require inspection. It does not evaluate other designs, arbitrary rotation, adaptive layers, material adhesion or strength.

For a control, change only the wall generator to Classic in a disposable copy. In the reference slice, Classic split the inner paths at both carriage roots on all 50 layers. The tuned Arachne project carried both walls through both bends on all 50 carriage layers and all 180 rail layers. Confirm this again after changing process, orientation or geometry. Inspect the first layer, brim and mating surfaces. A physical trial still needs insertion, travel, rocking, repeated use and an appropriate retention load.
