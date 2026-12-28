---
name: model-to-print
description: Use Model to Print MCP to rig or pose imported Blender characters, design or revise Blender parts, check motion and print orientation, prepare Bambu Studio projects and verify sliced walls.
---

# Model to Print

Start from the requested result and the available input. For a live Blender model, use the live MCP tools below. For an existing trusted 3MF and its matching Studio slice, use `verify_slice` directly. Keep native design files and the printable mesh separate. An STL carries no editable sketch constraints. This version has no native CAD editing tools.

Run only the operations the maker requests. Leave manual edits, saving the original and printing under the maker's control.

Design for printing by default. Before modeling or revising a part, explain the expected load, print pose, room for continuous walls, fit and access to remove supports. Plan to stop for design review before slicing, even when the maker asks for printable files. If the maker specifies another purpose, such as a visual mock-up, follow that brief and skip unrequested print preparation.

Verify in the background by default. Do not request Computer Use, inspect the screen, change focus, use the clipboard, simulate input or open an application window unless the maker explicitly asks for desktop interaction. This includes looking up skills, troubleshooting and checking output. Read instructions through the host's skill reader. If they are unavailable, use tool descriptions and report any limitation. Use the connected Blender project for requested work, including unsaved edits. Never substitute a saved copy or a window that happens to be active.

Use structured results first. For a requested view set `preview=true` on the relevant check or export. Failures can include a diagnostic image automatically. To look back, pass the returned `evidence.id` as `evidence_id` to `inspect_scene`. This retrieves a historical view only. Never repeat a check, edit or slice just to recover a picture. Images show projections or sampled paths. Report missing evidence and leave desktop-only findings unverified.

When the maker explicitly asks to watch the build, use `inspect_scene(watch=true)` on the intended project before modeling. Reuse the one preview for this build. The slide generator publishes its own milestones. In custom Blender Python, include the returned `watch.custom_script_setup` and call `milestone("Shell")`, `milestone("Lid")` and so on as each useful stage is ready, including the final detail. Publish during the script, even when one call builds several parts. For an independent script without Lab, start the viewer once with `python -m model_to_print_mcp.watch` in the installed environment and use its setup instead. Report preview errors without repeating the build.

Tell the maker that Pause in the 3D Viewport header holds an editable copy. Resume discards inspection edits and follows the latest stage. Keep modeling and checking the original design. A preview is never proof of fit or approval to slice.

For a manual test request, give the maker an editable, everyday prompt and a separate expected result. Keep setup outside the prompt. Let the maker open the chat, type the request and judge the outcome. Automated session UAT belongs in the development workflow. Treat an ordinary modeling request as work to perform, even when it resembles a test case.

After establishing the target and before drawing new geometry, use the host's skill reader for the relevant lessons. Use [Fit v1](references/fit-datums.md) to locate mating faces, [Root v1](references/load-root.md) to shape a loaded joint and [Bend v1](references/bend-walls.md) to leave room for continuous walls. In the design summary, name the lesson and version, explain which constraint led you to adopt or change its starting choice, and give the next check. Keep example dimensions and process assumptions separate from the maker's requirements.

## Pose an imported character

For a pose request stop at pose review. Keep the original sculpt, rig and surroundings separately editable. Skip the print lessons, joining, cutting, export and slicing. Use the maker's connected live project for handoff. A temporary background session loses its edits on close.

1. Inspect the scene and identify the unrigged sculpt, props, contacts and areas to leave open. In `inspect_pose`, give the character mesh IDs separately from props. Compare front, right and top views. Use `sections` across arms, fingers or legs for contour centers. Infer world joint positions from the actual proportions. Inspect candidate chains as labeled `guides` before binding. Only if placement remains ambiguous, show a close-up with the alternatives and ask about that joint.
2. In Object Mode use `rig_model` once. Define parent chains first. For humanoids connect arms, hands, each finger and opposing thumb. For four-legged creatures include shoulders, hips, knees, paw pads and claws. Distribute a dragon's curve across spine, neck and tail. Use rigid `bindings` on the head for the open mouth, teeth and tongue, on the feet for sole pads, and on armor where needed. Save a contact for each intended digit or paw and cover the opening with `keep_clear` boxes. If the sculpt fuses fingers, report what cannot move independently.
3. Use `pose_model` on the latest revision. Reach wrist or ankle targets with two bones and a bend direction. Test one finger and thumb against the actual hilt before closing both hands. Respect an existing grip. Use small rotations or `until_contact` for digits and claws. After reopening, inspect a bound mesh and start from its current controls. Preserve the maker's adjustments. Never reset or rebind for a local edit.
4. Recheck every intended contact, obstacle and opening with `inspect_pose`. Use the measured locations to correct gaps and intersections locally. Review the entire character for distortion or self-contact. Show several views plus close-ups centered with `focus_mm` and `span_mm`. Name each unresolved or unverified area. Leave saving and further Pose Mode edits to the maker.

## Establish the target

For live Blender work, call `inspect_scene` first. Match the connected file, scene, objects and selection to the request. A valid target can still be the wrong project. Resolve ambiguous roles before changing a model. The supported editing setup is a saved metric scene in Object Mode, with one Blender unit per millimeter. Explain a mismatch without rescaling the project.

If `file` is empty and the maker wants a new independent design, leave the unsaved scene untouched. Call `inspect_scene` again with only `new_design_from` set to that scene's `target_id`. Use the returned temporary blank project and its new target ID without asking for a filename. Explain that the Blender work lasts for this session and review the checked design before slicing. For work on existing objects or in a specific project, stay on the requested target.

Use `objects[].dimensions_mm` for the evaluated mesh's overall world X, Y and Z extents. Use the live measurement when sizing a mating part. Names, earlier exports and notes can be stale. A missing value or an internal clearance needs different evidence.

Keep supplied dimensions, gap direction and per-side or total allowances. Clarify an ambiguous gap or conflicting dimensions before editing. If the maker leaves the gap unspecified, name the mating faces and explain your starting allowance. Prefer a measured fit from a comparable print.

- **Loose storage.** Allow lift-out past the widest section without excessive rattle. For a loose rail in a straight pocket, try 0.50 mm between each side and the wall (1.00 mm extra opening per axis).
- **Sliding.** Balance binding against sideways play along the guides. On the reference dovetail, start with 0.25 mm horizontally at each flank at the same height (0.50 mm wider channel). Check the tight sections along travel.
- **Retained.** Identify how the part stays put and how it must release. For a snap lid, allow the locating faces to enter freely. Choose the catch overlap separately from a proven example or a fit sample. A loose pocket gap cannot establish retention.

On each axis, add the two opposing gaps to the part size for an opening, or subtract them from the opening for an insert. Halve a total only for a centered, symmetric fit. Count a single stop gap once. Verify and report each side and the total difference at the mating faces in the assembled model. Flag any missing measurements.

When evidence is limited, explain what could change the fit. Offer a short sample of the mating section when useful. Match the material, orientation and print settings and vary the uncertain gap or engagement. Claim physical fit only from separate observations.

Use the active selection and scene context for everyday requests such as “get this ready to print.” Resolve internal IDs and fresh output names yourself. Ask only about missing choices that affect intent, fit or safety. Use the dedicated generator for dovetail slides and `make_print_parts` for profiled solids and paired joints. Explain capability gaps before proposing a different modeling route. Straight travel cannot verify rotation or screw engagement.

Prefer a suitable MCP operation before writing a script or importing server internals. Use direct modeling for geometry the tools cannot create. Explain any relevant limitation and reuse the available checks on the actual live parts. Do not repeat a measurement just to call a tool.

When using another modeler, state which checks it actually performed and which ones remain unavailable through MCP. Keep the evidence with the result. A design allowance or animated preview cannot establish that two parts move without collisions.

Use `create_dovetail_slide` only for a new dovetail matching the generator's profile. For an unsized sample, the defaults provide a reference design. Respect requested dimensions. Choose a fresh collection name without spaces and preserve the rail and carriage IDs. Report gaps as horizontal millimeters per side. Changing the gap changes the fit. For an existing rail, lid or other slider, inspect the actual parts and check their motion directly.

## Decide what to print separately

For a new design, anticipate unsupported features and plan how to install each piece before drawing. Revisit the plan after changes to geometry, orientation, clearances or assembly access. For a finished design, inspect the actual geometry even if it is a single fused solid or a mesh imported into Blender. One Blender object can contain several potential pieces. Independent pieces can share a build plate. Keep standalone STL preparation separate.

Use `analyze_print_features` before restructuring. Locate the feature in the reported world bounds. Distinguish an unsupported start from a span anchored at both ends. Check span, material and process limits before trusting a bridge. Inspect how support material could be reached and extracted. A side opening or low total overhang area alone cannot settle that question. Explain uncertain or omitted regions.

Compare a practical one-piece orientation, a minor change within intent and a split. Balance reliability, support cleanup, finish, strength, visible seams and assembly effort. Favor fewer pieces when results are comparable. Honor one piece or no glue. Explain any remaining problem. Make routine decisions independently, including hidden glued joints in new designs when compatible. Explain the tradeoff and ask before restructuring an existing design or materially changing its appearance, use or expected assembly.

Use `make_print_parts` for new profiled pieces or local cuts on copies of the live sources. Pass `authorized=true` for existing sources only after permission. Choose joint placement and gap for material, loads, access and removal. Pins align a glued ornament. A keyed seat locates a lift-off roof. An installed keeper can capture a slide. A snap needs room to flex, engagement behind the lip and release access when removable.

Run `check_mesh` together on the new IDs. Run `check_assembly` with the base and each installation in order, carrying forward any fixed obstacles. Supply step access where tools or fingers need space. For a dice tower, sample the intended path with an envelope sized for the stated dice, including seams and joint locations. If the roof blocks the ramp, test installing it last or revise within authorization. Report a blocked or uncertain route and what would resolve it.

Review the returned print poses, remaining support removal, how the original problem was addressed, installation order, alignment, retention and functional evidence. Check the affected regions again after edits. Separate estimated geometry, approved slice results and physical trials. A sampled bend cannot establish snap recovery or holding force. Use the latest passing revision and wait for fresh approval before slicing.

## Choose the checks

- Call `check_mesh` with the intended part IDs. Set `review_required=true` for new print designs, revisions and explicit review requests, including after reconnecting. If the maker only wants an existing part prepared without review, use the passing job directly. Explain defects per part if no job was issued.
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

## Review before slicing

For a new print design, revision or requested review, present the checked Blender design after all required checks pass. Show the instance (PID), file, scene and revision from the latest `review`. Identify the parts, dimensions, assumptions, check results and unresolved risks. Describe planned walls as estimates until the sliced paths are verified.

Ask the maker to approve slicing this exact design and stop. A request to prepare files if checks pass does not approve an unseen design. Do not start any slice before approval, including background tests. With Studio configured, calling `export_stl` starts a test slice.

If the maker requests changes, inspect the intended project and parts, make the revision and repeat the mesh and required motion checks. If the revision creates a new collection, identify which version replaces the original and check only the revised assembly with its obstacles. Return to review. Never carry approval across a change of target, parts or revision.

After approval, export only the reviewed parts. Give `export_stl` the matching job and pass its exact `review.revision` as `approved_revision`. The server rechecks the live parts. Repeating a successful mesh or motion check yourself replaces the revision and requires fresh review. If the live design changed, inspect, recheck and present it again. Never ask the maker to copy IDs. Approval to slice never authorizes printing.

Supply the passing job and a new folder name such as `bracket_01`, without a path. Returned paths are relative to the configured output root. Only link to a local file if you know its actual location.

After slicing, lead with `studio_project.path` for the maker to preview the editable 3MF. Confirm Arachne from the saved settings and report the required wall checks from the final slice for each part. Report the print dimensions separately from the assembly dimensions. The automatic batch uses one material. Preserve a multicolor master's palette and overrides through a dedicated colored project. If Studio is unconfigured, say that only STLs were created. Never skip an obstacle, shorten the test or bypass a refused export.

## Model removable supports

For Blender print requests, pass only permanent parts to `check_mesh`. Use the intended signed `build_axes` by part ID, even when the maker says nothing about supports. Match `layer_mm` to the process and review the `bridge_mm` span estimate. Use `mesh_only=true` for inspection without edits or an export job. For assemblies confirm poses and layer height on `check_assembly`.

Honor a requested location even for a short bridge. Map `support_points_mm` by part ID to a list of world XYZ points on the requested underside. Use the actual geometry and the feature report. Keep the automatic check on the rest of the part. Skip features that print unaided unless requested.

Identify the temporary posts in `review.supports`, the feature each supports and the permanent surfaces to keep. Describe access, releasing the narrow contacts and sliding the posts out in the listed order along the returned Blender world directions. For an open slot, protect both side walls and the roof. If access is unresolved, identify the feature, explain the obstruction and pause before export. Offer a change and wait for the maker.

After approval, export the permanent IDs with their modeled supports. Confirm support generation is off in the editable project and report the actual `support_paths` layers beneath each target before its overhang starts. Never prescribe support painting or turn on automatic generation to resolve a failed check. Leave physical print quality and removal unverified until the maker tests them.

## Review the print pose

**Before modeling** a loaded part, trace the force from contact through each narrow root to the mount. For an existing mesh do this before export. State the assumed load, compare bed faces and explain the starting pose and wall count. Prefer walls that turn through the root within a layer. Check each root where the section splits, bed stability, height, mating faces and access to remove supports. Preserve the assembly pose for motion testing.

- **L-bracket.** For a Y force at the X arm's tip, follow the bend into the fixed leg. Lay the L flat in XY so each layer turns through the elbow. The whole L rests on the bed and the inside corner stays open. Keep seams off the elbow and seating face. Check the bed edge for flare that could prevent flush seating.
- **Sliding channel.** If the rail spreads the jaws along Y, follow each jaw into the backing. Stand the X travel axis up so both roots turn within each layer. The broad back gives more bed contact but leaves narrow interlayer joints. Opening down risks trapping support on the running faces. Check height, stability, brim removal and entry fit. Aim the seam at the solid back. A load along travel calls for a fresh pose review.

Use Arachne by default. Start both examples with two loops to back the outer wall with an inner wall. Preserve higher configured counts. Divide each root's narrowest width by twice the effective loop count to budget for both faces. At two loops a 3 mm arm allows 0.75 mm per path and a 1.625 mm jaw only 0.406 mm. Compare with planned line widths, including layer one. This estimates room only. The reported `width_per_path_mm` always uses two loops. STL carries no process settings. Apply the returned defaults to a project copy and verify them after reopening, including local overrides.

Compare each part's `orientation.wall_continuity` from the final slice with the loaded joints. For every affected layer, including first, transition and last, require one uninterrupted outer extrusion through entry, turn and exit and a distinct deeper inner extrusion through all three. A seam, split loop or gap fill can defeat the requested count. Report which path failed and leave untested paths unknown. For a seam interruption, move the seam away from the loaded corner and reslice when authorized before considering geometry changes. Counts refer to bend and layer pairs. `no_bends_detected` leaves continuity unverified. A plate without load-bearing bends needs no bend claim.

**Before adding walls for a bridge**, stop for review if a critical bend failed or lacks evidence. Even with both paths verified, check the actual unsupported span, support at both ends and coverage above. Review sag risks to fit, finish and load against a justified material and process limit. Keep the count if acceptable. A bridge label alone or missing evidence cannot justify more walls.

The optional local `model_to_print_mcp.bridge_trials` comparison needs a trusted editable copy already at three effective loops on the selected part. Retain bend marks. Only a span or end-support defect warrants trying one more loop on that part and rechecking every plate. Stop for review on new defects, worse coverage, stalled improvement or failure at six. Keep geometry, sliced paths and physical results separate. Strength and fit need physical tests.

For critical locations, especially external turns, shallow turns and broad fillets, add `wall_bends` to `export_stl`. Map each part ID to a list of marks. Example for an L with 3 mm legs at a 0.4 mm nozzle follows.

```json
{"203":[{"before":[4.2,3],"corner":[3,3],"after":[3,4.2],"material_side":"left","z_range_mm":[0,4]}]}
```

Use print XY in mm from the oriented object's minimum XY before plate arrangement. Trace the boundary in order with material on the indicated side. Place the end points about three nozzle diameters from the turn. Omit the height interval for the full part. Keep required marks on retries, adjusting them for geometry or orientation edits. If the server reports an interruption, identify the plate, part, layer and XY. Inspect that layer and revise the seam, section or pose. Confirm any automatic rear seam suits the design. An unverified critical bend blocks a print-ready claim.

For existing files, give `verify_slice` the editable project and original Studio slice folder relative to the configured input directory. The folder needs the matching sliced 3MF, report and plate G-code. Key optional `wall_bends` by Studio name. Report each plate and part and distinguish tested bends from untested regions. Leave files unchanged. This check cannot clear a live job or authorize a slice. The offline command `python -m model_to_print_mcp.validation.walls checked.3mf slice-folder` is also available for trusted files.

During live export the configured server records desktop overrides and re-slices the editable copy in the background. For other trusted unsliced Bambu projects or a later rewrite, run `python -m model_to_print_mcp.process assembled.3mf checked.3mf` after the last export. Use `--coupon` only for the full-size reference plate. Saved keys and CLI results leave the visible Studio dropdown unverified. Leave that observation to the maker unless they explicitly ask for desktop interaction.
