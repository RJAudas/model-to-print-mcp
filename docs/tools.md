# Model to Print MCP tools

The server advertises eleven live Blender tools and two file tools. It starts Lab on the first request that needs Blender. If Lab is missing, check the executable, bridge port and add-on before inspecting again. Both file tools remain available. A missing input directory affects only the file tools.

## Rig and pose a character

Follow the [editable pose workflow](posing.md) to inspect a sculpt and props with `inspect_pose`, bind the model once with `rig_model` and refine the current controls with `pose_model`. Inspection and pose edits also work in Pose Mode. Leave objects separate for maker review.

## Prepare an existing STL

[`prepare_stl`](stl-input.md) checks a trusted STL against its declared units and expected dimensions, chooses a pose for the loads and runs Studio. Supply any critical bend marks. The complete folder includes a print copy, editable 3MF, test slice and file report. It gives no motion or review credit to a live job.

## Verify an existing slice

`verify_slice(project, slice_folder, wall_bends=None, motion_settings=None)` reads a trusted editable 3MF and the original [Studio slice folder](print-orientation.md#check-a-local-studio-slice). Set `MODEL_TO_PRINT_INPUT` to an existing absolute, private local directory. Give relative names under it, using `/` between folders or `.` for the root. Keep the inputs unchanged during the check. Links, junctions, parent traversal and device names are refused.

For example, with `angle.3mf` beside a folder named `run`, send the following arguments. The optional mark identifies an additional critical turn by **Studio object name**. Coordinates are millimeters in print XY from the part's lower bounds. A mark applies on every plate containing that name. Omit `z_range_mm` to check the whole height.

```json
{
  "project": "angle.3mf",
  "slice_folder": "run",
  "wall_bends": {
    "angle": [
      {"before": [4.2, 3], "corner": [3, 3], "after": [3, 4.2],
       "material_side": "left", "z_range_mm": [0.2, 0.4]}
    ]
  }
}
```

The folder must contain `result.json`, each `plate_N.gcode` and a unique matching sliced 3MF from the same successful run. The two handoff archives alone lack the report and external G-code. MCP requires the archive even for a single plate. The [offline command](print-orientation.md#check-a-local-studio-slice) retains its limited single-plate exception. Preserve timestamps. Evidence older than the project fails, but timestamps cannot distinguish an earlier complete run of an unchanged project.

Read each `wall_bends` entry by plate and part. Counts cover detected and requested turns by layer. Locations can be truncated. Only tested bends have evidence. A part with `no_bends_detected` has no confirmed wall minimum. Missing slice evidence, mismatched files and failed wall checks fail the whole call. The check never slices, changes files, issues a job or satisfies live motion or review requirements.

### Compare wall speeds and acceleration

To check whether Studio applied a setting, supply the requested number for each plate and Studio object name. Use `outer_wall_speed` or `inner_wall_speed` in mm/s, and `outer_wall_acceleration` or `inner_wall_acceleration` in mm/s². Supply 1–128 unique combinations of plate, part and setting. Omit `motion_settings` for wall checks alone.

```json
{
  "project": "book.3mf",
  "slice_folder": "run",
  "motion_settings": [
    {"plate": 2, "part": "Cover", "setting": "outer_wall_speed", "requested": 60},
    {"plate": 2, "part": "Cover", "setting": "outer_wall_acceleration", "requested": 4000}
  ]
}
```

Each returned row compares the request twice. `saved_status` checks the editable object's override, falling back to the project value only when the override is absent. `command_status` checks the feed rate (`F` divided by 60) or print acceleration (`M204 S` or `P`) active on labeled wall extrusions after the first layer. The first layer has separate settings. Check `commanded_min`, `commanded_max` and `first_difference` for the range and the first differing extrusion's layer and G-code line.

For example, a cover can have `match` for both saved settings and its sliced speed, but `different` for acceleration. If every observed acceleration is the global 7,000 instead of the saved 4,000, `matches_global_instead_of_override` is true. This indicates a possible global override. Other limits such as cooling can also change commands.

Differences are reported in the result. A missing or ambiguous saved value, or incomplete commands without a known difference, give `unknown`. Duplicate project or model settings files in the editable 3MF block the comparison. Check `unknown_moves` even when a difference was found. The comparison covers object and project settings and commanded values only. Verify local modifiers, other process settings, actual printer motion and physical strength separately.

## Live Blender prerequisites

All distances are millimeters. Use a saved file, a metric scene with scale length 0.001, Object Mode and local, editable mesh objects. The protocol uses string IDs. Inspect again after changing the file, scene, view layer or Blender instance.

## Watch a build in Blender

Only start a window when the maker asks to watch modeling. Configure `BLENDER_EXE` with the absolute path to trusted Blender and use a private local `MODEL_TO_PRINT_STATE` directory. Ordinary builds stay in the background. For a still image of a check, use [the recorded preview](#inspect-the-original-check).

Call `inspect_scene(watch=true)` on the intended target before building. This starts one offline viewer or reuses the session's existing viewer. Later inspections of that target keep following. The preview has no Lab listener. Closing it stops watching. Request it again to start a new window.

- **Built-in slides.** Call `create_dovetail_slide` as usual. It publishes the rail and then the assembled slide within the same call. Check `milestones` for stage numbers or preview errors.
- **Custom Blender scripts.** Include the returned `watch.custom_script_setup` once in the script running inside Blender. It binds a small publisher to this build. For a standalone script without a connected project, run `python -m model_to_print_mcp.watch` once from the installed environment with the same settings. Use its `custom_script_setup` instead. The caller runs the modeling script through its existing trusted workflow.

For example, in a chest script with the maker's chosen geometry functions, publish stages as the shapes become useful to inspect.

```python
make_shell()
milestone("Shell")
fit_lid_and_pin()
milestone("Lid and pin")
finish_lock()
milestone("Lock")
add_decoration()
milestone("Finished chest")
```

Use one writer per build. Each call saves a full `.blend` copy and returns its stage and label, or an error to report. Large scenes can take longer to save and reload. The viewer reads completed milestones in order. The builder never waits for inspection. A preview error alone is no reason to repeat a design edit.

Choose **Pause** in the 3D Viewport header before experimenting. **Resume** reloads a fresh copy of the latest stage, skips any missed stages, keeps the viewpoint and follows further updates. Even an ordinary Save writes only to the inspection file. The agent's model, checks and review state stay separate. Keep the private `watch` folder protected like the original project. Remove the build's folder after both the viewer and builder have finished.

## Inspect and generate

Verification runs in the background. Use Computer Use or open windows only for an explicit maker request. Keep the connected live project for ordinary requests. Test workers use their own background instances. A busy live Blender operation can still occupy that instance briefly.

- `inspect_scene()` reads the active target, file, scene, mode, scale, Blender version, object IDs, names, selection and world dimensions. It works before editing prerequisites are met. It does not save anything. Use `objects[].dimensions_mm` for the evaluated mesh extents along world X, Y and Z. A null value means the dimensions are unavailable. These extents do not measure gaps between surfaces.
- `create_dovetail_slide(target_id, rail_mm=36, carriage_mm=10, gap_mm=0.25, collection="Dovetail")` requires a fresh collection name. Use 1–40 ASCII letters, digits, underscores or hyphens, starting with a letter or digit. Use a 1 mm or longer carriage, a rail at least 5 mm longer and at most 1,000 mm, and a horizontal gap per side of 0.01–1 mm. The return value includes `rail_id`, `carriage_id`, measured parts, gap and recovery filename.

The rail starts at X = 0. Its base spans Y = ±8 and Z = 0–2. Its head widens from Y = ±3 at Z = 2 to Y = ±5 at Z = 6. The carriage starts at X = 5. Its outside width is 14 and height is 6.5. The cavity offsets each flank horizontally at the same Z. The demonstration uses the same nominal value for the vertical gaps. No universal tolerance is implied.

Creating parts saves a recovery copy in the private state directory before editing. The maker decides when to save the open project. Renames and selections do not substitute new geometry for the original objects.

For example, a live rail measuring 48 × 16 × 6 mm needs a 49 × 17 mm tray opening for 0.5 mm clearance on each side. The agent can use this measurement to model a tray directly. The dovetail generator only creates its own rail and carriage. Existing parts can go straight to mesh and motion checks.

## Choose and build printable pieces

Use [the parts workflow](print-parts.md) to compare keeping a design together with printing a feature separately. `analyze_print_features` reads live geometry. `make_print_parts` works in a fresh collection. Check all the resulting pieces together with `check_mesh`, then use `check_assembly` for the installation order and review. A generated assembly requires its latest passing assembly check and approval before export.

## Check and sample

**Print checks can add removable geometry to the live scene.** Pass the intended `build_axes`, `layer_mm` and any requested `support_points_mm` on `check_mesh`. Assembly jobs place supports during `check_assembly`. See [removable supports](print-parts.md#removable-supports) for placement, review and removal. Use `mesh_only=true` for an inspection without edits or an export job.

- `check_mesh(target_id, part_ids, review_required=False)` accepts 1–32 distinct IDs for the export. It reads evaluated viewport geometry with world transforms. Each object must have one connected closed solid, positive signed volume, consistent winding and no boundary, non-manifold or tiny edges or degenerate faces. Review the per-part counts. A failed check returns no job. A new check supersedes prior overlapping jobs in that session.
- `sample_linear_motion(job_id, moving, fixed, axis="X", travel_mm=16, step_mm=1, reverse_mm=0)` takes one moving export ID and 1–32 distinct fixed IDs, including other exported parts and any extra obstacles. Use X, Y, Z or their negative forms. Use forward travel and step between 0.001 and 10,000. The optional opposite extent is between 0 and 10,000. The maximum is 512 sample and obstacle comparisons per request.

Give both directions in one call. Samples run from `-reverse_mm` through zero to `+travel_mm` along the specified axis. Each side steps from the current pose and includes its endpoint even for a partial step. The current pose appears once. Blocked and inconclusive positions use the same signed offsets.

For a new slide with no specified travel, pass the generator's `full_travel` fields together. On the default slide these are `axis="X", reverse_mm=5, travel_mm=21`. The carriage stays entirely over the rail across the 26 mm span. A 1 mm step checks 27 positions. For an explicit 16 mm positive X request, leave `reverse_mm` at zero and check 17 positions instead.

For a [dimensioned section and motion scrubber](fit-review.md), include `fit_review={}` in that same call. This also checks removal and insertion and measures sideways and lift play from the assembled pose. The exit side and step become part of the required sweep. All probes count toward the 512 comparisons.

Temporary copies use exact Boolean intersections. Every sample returns the volume in mm³ by obstacle ID. The first volume above 0.0001 mm³ blocks the job. The peak is the largest individual pair overlap. An inconclusive result also blocks export. Inspect the first blocked position, even when both ends clear. Contact can have zero overlap.

The generated carriage must be checked against its matching rail. For existing objects, the server learns that motion is required when a motion request is made. Specify every relevant obstacle. The server cannot infer movement from an arbitrary mesh or check an unlisted obstacle.

## Design review

When the maker asks to review before slicing, set `review_required=true` on the mesh check. Complete all required motion checks first. Each passing mesh or motion result includes a `review` with the Blender process ID (`pid`), saved `file`, `scene`, `target_id`, `export_ids`, `review_required` and an opaque `revision`. Show the maker the instance, project, scene, revision, dimensions, assumptions and checks. Confirm the intended project even when two windows show identically named parts.

Wait for approval of that specific design. Pass its `review.revision` as `approved_revision` on export. A new successful check issues a new revision, even on the same job. For example, moving a stop outside the exported pair and repeating a clear sweep still requires fresh approval. A missing required approval or any mismatched approval blocks export before staging. The result echoes the review and supplied approval.

The revision covers the live evaluated parts and tested obstacles on that target. Selection, renaming a part, unrelated objects and slicer settings are outside its scope. The client communicates the maker's decision. The server cannot authenticate that conversation. Ordinary mesh jobs with no assembly or review requirement can still export directly. A review request follows the marked part IDs on the same target through rechecks in this session, including STL-only export. After reconnecting or changing targets, explicitly request review again. Never transfer approval to another job.

## Export

`export_stl(job_id, folder, profile_axes=None, load_axes=None, build_axes=None, wall_bends=None, approved_revision=None, preview=False, color_plates=None, face_colors=None)` uses an existing passing job. Use a new folder name of 1–40 ASCII letters, digits, hyphens or underscores starting with a letter or digit. Do not use device names, file paths or extensions. The server writes under `MODEL_TO_PRINT_OUTPUT` and returns relative paths, names, triangle counts, print dimensions, orientation, slicer defaults and a `studio_project` report.

The server compares six bed faces for each part. It prefers an end face on recognized extrusions with abrupt shoulders. Generated slides require this orientation. Each optional mapping uses exported IDs and world axes.

| Option | Example | Effect |
| --- | --- | --- |
| `load_axes` | `{"203":"Y"}` | Keep the specified force axis in the layer plane. |
| `profile_axes` | `{"203":"X"}` | Require a recognizable straight extrusion along this axis and print on end. |
| `build_axes` | `{"208":"-Z"}` | Use a reviewed build direction. Here the original top touches the bed. |

X, Y and Z map to print coordinates YZX, ZXY and XYZ. A negative build direction also reverses print X to preserve winding. Every print copy lands at Z = 0. A conflicting axis, unknown ID or unsupported required section blocks the batch. See [print orientation](print-orientation.md) for the measurements and limits.

The server rechecks evaluated geometry, transforms and slide tags. It verifies the staged assembly-space solids, rotates the copies including normals and verifies the new binary lengths, triangle counts and bounds within 0.001 mm. Before each Studio slice, including the draft, reopened project and any seam retry, it checks the live target and all participants again. A changed design requires fresh inspection and checks. Return the changed design for renewed review before slicing.

With [Studio configured](windows.md), expect `studio_project.status` of `sliced` and a relative `path` to an editable `<folder>.3mf`. The default uses one filament slot. Use [`color_plates`](two-plate-export.md) for two groups of parts on separate plates or [`face_colors`](face-colors.md) for multiple colors on one part. Both options require Studio and use the same filament profile for every color.

The server test-slices the final project with the bed faces locked, checks each plate and rechecks Blender parts and motion obstacles before releasing the batch. Failed checks, slice warnings and stale data withhold the entire folder. `desktop_overrides` confirms the saved keys. Check the desktop dropdown separately. With Studio unconfigured, the default export returns only STLs and `status` is `unconfigured`.

If Studio refuses a slice, report the step (`draft`, `reopen` or `rear`) and the code when available. Stop there. An earlier export cannot verify this attempt. The operator can inspect [private diagnostics](../SECURITY.md) under `studio-failures` in the state folder. Correct the settings or output problem and run a fresh export.

Use [`wall_bends`](print-orientation.md#verify-load-bearing-bends) to add 1–64 required turns per object ID. These marks supplement the automatic checks and require Studio. `studio_project.wall_bends` lists reports per object and plate. The same report appears in `files[].orientation.wall_continuity`. A qualifying pair of continuous paths is required at each detected or marked turn on each affected layer. `seam_adjusted` indicates that a fresh copy with a rear seam passed after the original seam failed. Check `seam_position` against the intended finish. No Blender edit is retried.

### Studio handoff

Each successful Studio export releases one new folder. Follow `studio_project.readme_path` to its README. The README and `scene-index.json` identify the checked scene, revision, review state, saved settings and each part's plate. An approved export records the exact `approved_revision`. A direct export without approval records `direct` and a null approval. The settings reflect the final project, including any seam adjustment. The separate `slicer_defaults` are starting values.

| Field in `studio_project` | File in the new folder | Use |
| --- | --- | --- |
| `path` | `<folder>.3mf` | Open as an editable project without embedded G-code. |
| `slice_path` | `<folder>.gcode.3mf` | Inspect the test slice that passed, including its embedded plate G-code. |
| `wall_evidence_path` | `wall-evidence.json` | Read the per-part wall reports for this revision. A part with no detected bends has no verified bend paths. |
| `scene_index_path` | `scene-index.json` | Match the revision, part IDs, plates and SHA-256 hashes of the three files above. |
| `readme_path` | `README.md` | Review the same handoff and follow its local links. |

MCP paths start at the output root. Links inside the records start at the batch folder so you can move it as a unit. Keep it private. The records describe that export only. Editing a project later invalidates the match to its test slice. Export a fresh batch after changes. A failed slice, verification or handoff write leaves prior batches untouched. The server never edits an existing project README or a source scene to publish an export.

## Recovering a job

### Inspect the original check

Set `preview=true` on `check_mesh`, `sample_linear_motion` or `export_stl` to receive PNGs alongside the usual structured result. A failed check automatically includes available images. The first failed layer and a successful rear seam retry have separate labels. A projection shows the measured mesh, a sampled position or individual print poses. The layer diagram shows the inner and outer wall paths of a sampled bend. It does not certify other layers or depict the desktop.

For a later image, call `inspect_scene(evidence_id=...)` using the returned `evidence.id`. This returns a historical record and leaves the current scene, job and approval untouched. Calling `inspect_scene()` without the ID still inspects the live project. Never repeat a write or check to get an image. For clients that hide failed tool results, use the evidence ID in the error when available.

The last eight records with visual data remain in the current server session. Views are bounded to 12,000 combined vertices and triangles for the mesh, 6,000 triangles for print poses, and 24,000 path points per retained layer. At most six print parts appear in a single projection. Yellow lines on a red invalid mesh mark edges where the triangulation has fewer or more than two incident faces. A failed launch may have no paths. Use the structured verdict if a snapshot is absent, expired or too complex to render.

### Retry after a change

The private journal remembers motion requirements per saved file and scene. Even after reconnecting, repeat the original motion with the original participants, axis, both travel extents and step. Existing one-way entries have zero reverse travel. A failed sweep or a mismatch with the journal invalidates the previous pass. Schema errors such as a negative `reverse_mm` leave the job untouched because the request never reaches it. Resolve errors and complete the required check before requesting approval. To inspect a changed design, start from `inspect_scene` and rerun all checks. A prior pass is never restored from disk. If parts cannot be matched, keep the job blocked.

Use separate named scenes for independent design studies. The journal is local workflow state, not a security boundary. Export through Blender itself and copies opened on other machines are outside this server’s control. If Blender fails to answer during a write, inspect the file, recovery folder and output directory before considering another operation.
