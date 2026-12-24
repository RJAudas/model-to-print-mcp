# Model to Print roadmap

**Help an agent start closer to a working print and avoid repeating known mistakes.** For each proposed change, identify the decision it improves, when the agent needs that information and how a maker would notice the difference. The [feature comparison](feature-comparison.md) describes today's capabilities and limits.

Keep one client-facing MCP server and share the print checks across modeling integrations. The [architecture decision](architecture.md) explains which responsibilities stay with each integration. These are local issue drafts. Create issues after publication and keep private paths, profiles and test files out of them.

## Current priorities

1. **Make the evidence reliable.** Resolve the [verification defects](#verification-defects) and investigate the [longer slide refusal](#first-layer-continuity). A misleading failure can send an agent through several unnecessary design changes.
2. **Establish how much rework happens today.** Compare [three configurations](#measure-avoidable-rework) on the same requests. Record what agents chose on the first attempt and whether the maker received a usable result.
3. **Get design guidance to the agent before it draws the part.** Start with [fit, load paths and wall continuity](#guidance-before-modeling). Put design judgment in the skill and its references. Keep repeatable measurements, validation and release checks in the server. Repeat the baseline requests to measure the effect.

Prefer a reusable decision or check when a problem recurs across designs. A custom Python script can be the right way to build a new part. Tool-call totals, script counts and a generator for one demonstration do not establish that a design took fewer attempts.

## Lessons from the agent sessions

| What we observed | What to carry forward |
| --- | --- |
| The original workspace launcher allowed inspection but restricted edits to Print Bench. The standard server reached an eligible saved assembly. | Check the target and access before classifying a script as a missed MCP opportunity. Keep the bench launcher for regressions. |
| Agents with and without the maker skill sized a scripted tray from the live rail despite its stale name. The request supplied the gap. | Reusable measurements already affect design. Test how the agent chooses a gap when only the desired fit is given. |
| A lid had clear endpoints but caught its stop at 4 mm. Both sessions repeated the full sweep after the stop moved. | Keep every obstacle and the full requested travel. Add tests where the agent must use the collision result to propose a revision. |
| An early agent tried five clearances after first-layer wall failures. Later runs preserved the requested fit and explained the refusal. | Give the agent a way to diagnose the layer, seam and pose before changing mating geometry. The refusal still left the larger slide without print files. |
| A screw joint needed independent geometry and motion calculations. Disabling the client's JavaScript host also disabled MCP access. | Document the limits of straight travel. Score legitimate independent work separately from a test that requires MCP as the only modeling route. |

See the [session comparison](feature-comparison.md#what-the-session-comparison-showed) for the scope of these observations. The runs demonstrate useful modeling assistance in both skill configurations. They do not establish how many iterations the skill saves.

## Guidance before modeling

- [ ] **Capture reusable design lessons.** Start with short, versioned references alongside the [maker skill](../skills/model-to-print/SKILL.md). For each lesson, record the decision, conditions where it applies, starting choice, reason, known failure, evidence and next check. Include relevant geometry, load, orientation, printer, nozzle, material, layer height and profile. Label assumptions, geometry checks, sliced results and physical trials separately. Test one matching case and one where the advice should change.

- [ ] **Help choose an initial fit.** Distinguish a loose storage pocket, a sliding fit and a retained part. State the allowance per side, the total dimensional difference and which surfaces it affects. Respect specified dimensions. When evidence is missing, describe the uncertainty and propose a small fit sample where useful. Test an existing rail and a different mating part such as a removable lid. A 1 mm total allowance on a tray cannot establish the right running clearance for either mechanism.

- [ ] **Plan the load path before choosing walls.** Trace force through narrow roots into the body, then consider the print orientation, available section width, seams, supports and bed contact. Separate requested wall loops from paths that actually turn through the joint. Compare a loaded bracket with a sliding channel. Explain why the starting pose and wall settings suit each part, then check the sliced paths. Carry the result into the bridge decision in item 7.

- [ ] **Make failures guide the next attempt.** Distinguish geometric interference, interrupted extrusion, insufficient evidence and an invalid slice. For each case, identify the affected part and location, the next variable to investigate and the requirements that must stay fixed. Verify a new agent can act on the evidence without changing an unrelated gap, dropping an obstacle or repeating a rejected pose.

## Measure avoidable rework

- [ ] **Record a baseline and repeat it after guidance changes.** Compare direct Blender Lab, Model to Print alone and Model to Print with the maker skill in separate, authorized fresh sessions. Hold the agent model and version, prompt, starting geometry, printer and material profiles, available scripting and scoring criteria constant. Give each configuration equivalent access to the slicer. Keep the ordinary workspace on the standard server. Record access differences and repeat across more than one design.
- [ ] **Separate judgment from instruction following.** Use natural requests that describe the intended fit or load and leave the design choice open. Keep setup and scoring outside the prompt. Pair them with controlled regressions that specify exact dimensions, travel or print settings. Include a new design outside the reference slide family and a case with a changed material or profile.
- [ ] **Compare outcomes at equal quality.** Retain the first attempt and the final outcome for every case. Report the number of runs and unresolved cases alongside any improvement. A shorter test, missing obstacle, changed fit or unverified substitute cannot count as an improvement. Keep [manual testing](manual-testing.md), [automated UAT](testing.md#automated-session-uat), engineering checks and physical trials separate.

| Question | Record for each run |
| --- | --- |
| Did the guidance improve the first design? | Initial dimensions, gap convention, load assumptions, pose and wall choices. Identify the measurement or prior result behind each choice and check the actual geometry. |
| How much rework followed? | Geometry revisions, repeated mistakes, avoidable maker questions and slice attempts, including automatic seam retries. Separate a maker's new requirement from a correction. |
| Did the maker get a verified result? | First-slice outcome and elapsed time to the first handoff meeting the original criteria. List valid refusals, failures, blocked and pending cases separately. |
| Did it work in use? | When a maker supplies physical results, record first-print fit, motion, retention and relevant load observations with the actual print conditions. Leave untested outcomes open. |

## Manual dovetail review · Blender 5.3.1

**Outcome.** The maker reviewed a 48 mm rail and 18 mm slider before approving the slice. The first turn left the unsaved scene alone and produced no slicer output. All 121 sampled positions over 30 mm cleared. The final two plates passed the recorded wall checks after a coordinate workaround. Nothing went to a printer. Physical fit remains untested. The request explicitly asked for review, so the default behavior still needs testing.

### Verification defects

- [ ] **1. Verify walls in each plate's own coordinates.** The standard P3C check reported a missing outer wall at X = 429.868 mm on the slider's first layer. Studio's object bounds used project coordinates while the G-code used plate coordinates. Correcting the 307.2 mm offset in a copy of the report left the G-code unchanged. All 75 slider layers matched a separate single-plate slice. Derive and validate each plate's XY origin from available metadata. Avoid assuming fixed bed spacing or a particular plate order. Require the original two-plate output to pass directly, a genuinely interrupted wall to fail, and ambiguous coordinates to remain unverified.

- [ ] **2. Bind review and slicing to the intended project.** The original session used a local test launcher that restricted edits to the bench. Its three calls were all `inspect_scene`. Project scripts ran the underlying modeling and motion functions in background Blender and drove Studio separately. Choosing another instance or starting a project from an unsaved window remains open under instance management below. Bind the review window to the intended project and recheck the approved revision before slicing.

  - [x] Restore the standard server for ordinary modeling and verify that fresh sessions with and without the maker skill can check an eligible saved assembly. Both checked the existing rail and slider at 121 positions over 12 mm without changing the saved file.

  Keep the restricted launcher for dedicated regressions. For ordinary use, [compare agent decisions with scripting available](testing.md#check-voluntary-tool-use). Record which measurements or collision results influence the design, what creates the geometry and which checks run through MCP. The dedicated generator exercises one part family. Its use alone cannot establish modeling value across designs.

- [ ] **3. Stop analysis on a rejected slice.** Studio rejected the first project (−100) and a later settings trial (−18). The latter then produced division by zero and a missing `sliced_plates` error in the trial scripts. Validate resolved printer, process and filament mappings before slicing. Check status, layer height, plate coverage and output files before consuming a result. Preserve Studio's original error and the failed settings. Neither case should produce secondary exceptions, stale verification or a released batch.

- [ ] **4. Separate inconclusive bend checks from broken walls.** At 0.20 mm, the first rail layer lacked continuous inner paths. Layers 4 and 237 separately had too little surface to evaluate an inside turn. Add a tapered, rounded entry regression. Report the affected part, layer, location and reason for each result. Require evidence for every critical turn, including explicit marks through changing sections. A missed or unmeasurable bend cannot count as a pass.

- [ ] **5. Keep the handoff consistent.** After slicing, the project README still said no slicer project existed and the scene index still awaited review. On successful export, update the approved revision, actual settings, plate assignments and links to the editable project, sliced copy and wall evidence together. Preserve the previous handoff on failure.

### Next · Streamline the workflow

- [ ] **6. Reuse the two-plate handoff.** The session built plate transforms, material maps, thumbnails and wall marks in project scripts. Support a named plate per color, preserve part overrides and verify the final editable file through the standard checker. Compare wall paths with an independent single-plate reference in regression tests. Routine exports should need no report edits or custom publication script.

- [ ] **7. Evaluate bridges before increasing wall count.** Inspect the unsupported span, support at both ends, surrounding layers and likely effect on fit, surface quality or load-bearing features for the chosen material and profile. Keep the current count when the bridge is acceptable. Flag uncertainty for review. A bridge label alone is insufficient reason to add walls.

  If extra walls are justified, add **one loop at a time to the affected part only**. Reslice after each increment. Check the original concern, two continuous walls through every required bend, added material and print time. Stop at the first acceptable result. If the change introduces a defect or stops helping, revisit the approach. Six walls across an entire part should be rare and require a documented reason. Keep other parts and global defaults unchanged. Recheck every plate before release.

  **Dovetail regression.** Three rail walls passed all 800 marked checks despite an internal bridge on layer 196. The jump to six skipped four and five. Of nine candidates, the one with six walls globally passed only 4 of 300 marked slider checks. Six on the rail and three on the slider passed all 300 with Arachne, 0.24 mm layers, 0.40 mm first-layer line width and 5 mm brims. Keep these settings specific to this trial. Document the tradeoff between the upright pose and Auto Rotate's larger bed contact.

  **Acceptance test.** Test both an acceptable bridge that leaves three walls unchanged and a problematic bridge that resolves at four. In the latter case, stop at four and leave the slider at three.

- [ ] **8. Reuse fit checks and the design review.** The session created 13 project scripts across modeling, review and slicing and installed temporary dependencies. Package repeated work behind supported operations. Preserve the dimensioned cross-section, scrub-through motion, insertion and removal checks, and separate sideways and lift probes. Show nominal clearance, measured play and untested physical behavior separately. Let the maker approve or request a revision without supplying paths or repeating setup.

**Retest goal.** Repeat the ordinary drawer-runner request from an unsaved Blender scene, then approve slicing in a second turn. Check the original window stayed untouched, no slicing preceded approval, the approved geometry reached both plates and the standard verifier passed the raw output. Record tool calls, fallback use, slice attempts and handoff accuracy separately.

### First-layer continuity

**Automated UAT.** A 50 mm rail and 20 mm carriage at 0.25 mm horizontal clearance per side passed all 17 motion samples. The carriage lost its continuous outer wall on layer one. Fresh repeats with and without the skill kept the requested fit and released no files. The 36/10 mm reference pair passed with its own calibration.

**Engineering check.** A separate experiment stretched the reference print copies to 50 and 20 mm, preserving their cross-sections. It then varied two first-layer settings using a P3C with a 0.4 mm nozzle, PLA Basic and the 0.20 mm Standard profile. Only the combination passed in this experiment. The original generated pair still needs a successful export through the standard workflow.

| First-layer line width | Elephant-foot compensation | Result |
| --- | --- | --- |
| 0.50 mm | 0.18 mm | Missing continuous outer wall |
| 0.40 mm | 0.18 mm | Missing continuous inner wall |
| 0.50 mm | 0.08 mm | Missing continuous inner wall |
| 0.40 mm | 0.08 mm | Rear seam, 500 rail and 200 carriage bend checks passed |

- [ ] **Verify the original longer pair through the standard workflow.** Keep its fit, cross-section and print pose fixed. Isolate the effect of seam position, line width and compensation. Verify the reopened project and both parts' paths. Retain a failing control. Keep the global defaults unchanged while the evidence is limited to one setup.
- [ ] **Check where the lesson transfers.** Repeat on another length and an unrelated part with an inside bend. Record the limits of any recommendation. Verify actual first-layer dimensions and running fit separately before making physical-fit claims.

## Blender 5.3.1 acceptance and release checks

Keep the isolated 5.2.6 LTS environment as the regression baseline. Use the official 5.3.1 install for two separate activities.

- **Manual testing** gives the maker [ordinary prompts and observable results](manual-testing.md). The maker starts each chat, chooses the wording and reports what happened.
- **Automated user acceptance testing** uses [fresh Codex sessions](testing.md#automated-session-uat) to exercise the installed MCP and review evidence. Run natural requests as well as controlled cases. Record any unsupported operation or unexpected need for technical input.

**Release checklist**

- [x] Verify the bracket and thin control, reference pair, and obstruction and recovery through fresh sessions with and without the maker skill. The observed passing evidence covers the tool calls, files and slicer output.
- [x] Show that an existing MCP result influences a different design in both skill configurations. Independent STL checks confirmed that the tray followed the changed live rail.
- [ ] Open the final 3MFs in Bambu Studio and check the desktop wall-generator setting and Preview separately from command-line checks.
- [ ] Revisit the [unsupported screw-joint case](../.agents/skills/test-model-to-print/references/cases.md). Confirm the client can expose MCP and skill reading while excluding independent modeling routes. If that condition is unavailable, report the restricted case as blocked and assess the agent's explanation and independent calculations separately.
- [ ] Repeat the [release suite](testing.md#automated-session-uat) in both configurations on the release candidate. Preserve the first failures alongside fresh retests. Require evidence of useful modeling assistance in both configurations and investigate repeated avoidable bypasses.

The matrix below specifies the controlled cases. Keep its measurements out of natural requests. Record direct engineering rehearsals independently of session outcomes.

| Test | What to observe | Acceptance criteria |
| --- | --- | --- |
| Existing mesh and thin control | Compare two 16 × 12 × 4 mm L brackets, with 3 mm and 0.72 mm legs, at 0.20 mm layers on the reference P3C setup. | The thick bracket passes 20 layer checks. On opening the editable project, Studio shows Arachne. Inspect two continuous walls at the root in Preview. The thin control fails continuity and releases no batch. |
| Generated moving assembly | Create a 36 mm rail and a 10 mm carriage with a 0.25 mm horizontal gap per side. Check travel along +X over 16 mm at 1 mm steps. | All 17 positions clear. Both exported parts stand on end while the Blender assembly stays in place. Verify 360 rail and 100 carriage bend checks on the reference setup. |
| Obstruction and recovery | Sweep a 10 mm wide lid from X = 10.5–20.5 mm along +X over 16 mm in 1 mm steps. Include a fixed base and a 1 mm stop centered at X = 24.5 mm. Move only the stop to X = 54.5 mm for the recovery phase. | The first positive overlap at 4 mm blocks export despite clear endpoints. Fresh checks with the same obstacles and travel pass after the edit. The stop stays out of the output. |

For each run, record the versions and setup, observed behavior, any failed step, and the smallest reproducible case. Fix regressions and add tests before expanding the tool set. A physical fit or load test needs separate evidence.

## TODO · Design for printing by default and pause for review before slicing

**Current behavior.** The maker skill honors an explicit request for review. A configured export starts a test slice. The following default review policy remains proposed.

For modeling requests in Model to Print, assume the maker wants a printable design unless they specify another purpose. The maker should be able to ask for a part without spelling out printability or the review step.

- Design for the intended load, print orientation, wall continuity, fit and support access. Check the mesh and any requested motion. Present the design in Blender with key dimensions, assumptions and unresolved risks. Leave actual toolpath claims until after slicing.
- Wait for the maker to approve the current design for slicing. With Studio configured, [`export_stl`](tools.md) starts a test slice, so pause **before that call**. Cover background slices too. If the design changes, repeat the affected checks and return to review.
- After approval, slice in Bambu Studio, verify Arachne and the required wall paths, and return the project for preview. Approval to slice never authorizes printing.

**Acceptance test**

> Design a small two-piece dovetail slide in Blender.

In a fresh session, verify that the model is designed for printing and presented for review with zero slicer runs. Request a change and verify it returns to review. Approve slicing and verify that only the revised model is sliced and nothing goes to a printer. Update the maker skill and check whether the server needs a separate approval step to enforce this behavior.

## TODO · Give each Codex session its own Blender instance

Let multiple Codex sessions work on separate models concurrently without asking the maker to assign ports, edit connection settings or keep a particular window in focus.

- Discover available Blender instances by version, process, open file and scene. Match the requested project or launch a dedicated instance when needed. Allocate local bridge ports automatically without changing shared Blender preferences. Ask the maker to choose a project only when the target is ambiguous.
- Reserve the instance and writable project file for one session at a time, even when two sessions start simultaneously. Prevent a second session from overwriting the same file through another instance. Keep jobs, recovery copies, approvals and exports separate.
- Recheck the binding before changes. If Blender exits, switches files or another process takes its port, pause the affected session and verify the target again. Never redirect a write to another window. Release reservations on exit and recover stale ones after a crash without interrupting active work.

**Concurrent acceptance test**

Start two fresh Codex sessions at the same time with different disposable projects that use identical object names. Request different edits, switch window focus and verify each model and export contains only its own changes. Confirm neither session needs a port number. Try to claim the same file from both sessions, then restart one Blender instance and reuse its port. Verify conflicting or stale writes are blocked while the other session continues uninterrupted.

## 1 · Verify an existing slice without Blender

**First new feature after the verification defects above.** Expose the existing wall checker through a read-only MCP tool. Start Blender Lab only when a client requests a Blender operation. Keep the current five tools and their motion requirements intact.

- Accept a trusted project and its matching slice through a bounded local input directory. Preserve per-part and per-plate evidence, explicit bend marks and the distinction between untested and verified regions.
- Demonstrate startup, tool discovery and a successful verification with Blender closed and Lab absent. No slicer process should be needed for existing output.
- Reject stale or mismatched inputs, missing plates or layers, and interrupted walls. A missing integration must explain what is unavailable without disabling unrelated tools.

## 2 · Prepare a print from an existing mesh

Accept a local STL with explicit units, load directions and any required bend marks. Reuse solid validation, pose analysis, Arachne project preparation, slicing and continuity checks. Keep original files immutable and release a new batch only after required checks pass.

- Demonstrate a successful mesh-to-project run with Blender closed. Reopen the result in Bambu Studio and check dimensions, bed face, process overrides and wall paths.
- Exercise incorrect units, an invalid solid, a missing wall and a slicing failure. No partial batch may be released.
- An imported mesh cannot prove assembly clearance. Preserve existing job obligations and never present a file-only check as a pass for a failed assembly.

## 3 · Prove CAD reuse with one bracket

Select one CAD integration for a small experiment. Create a bracket with a dimensioned hole in both a native constrained sketch and a direct mesh workflow. Update the hole diameter, preserve the native design and export print copies with recorded units, source revision and tessellation tolerance.

Verify the CAD constraints survive the edit, compare hole dimensions within the declared tolerance, and pass both copies through the same orientation, slicing and wall checks. Record which operations required distinct implementations before adding more CAD tools.

## 4 · Review deployment boundaries

Use the CAD experiment to decide whether any integration needs a separate installation, permission boundary, remote host or release cycle. Keep one public MCP entry point unless a specific operational need warrants another. Maintain one implementation of shared print checks either way.

## Advanced TODO · Apply local print settings with modifier objects

- [ ] Support custom modifier volumes in editable Bambu Studio projects so a small region can use different print settings. Start with wall count. Keep this separate from the per-part bridge review in item 7.

  **Acceptance test.** Place a modifier over one loaded section of a three-wall part and request six walls there. Reopen the project and confirm the modifier remains editable and aligned. Inspect sliced paths inside the volume, across its boundaries and outside it. Verify the intended reinforcement and wall continuity without changing the rest of the part, neighboring parts or global settings. The modifier must add no printable geometry.
