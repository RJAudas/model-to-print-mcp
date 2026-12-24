# Model to Print roadmap

Keep one client-facing MCP server and share the print checks across modeling integrations. The [architecture decision](architecture.md) explains which responsibilities stay with each integration. The items below are local issue drafts. Create issues after publication and keep private paths, profiles and test files out of them.

## Manual dovetail review · Blender 5.3.1

**Outcome.** The maker reviewed a 48 mm rail and 18 mm slider before approving the slice. The first turn left the unsaved scene alone and produced no slicer output. All 121 sampled positions over 30 mm cleared. The final two plates passed the recorded wall checks after a coordinate workaround. Nothing went to a printer. Physical fit remains untested. The request explicitly asked for review, so the default behavior still needs testing.

### First · Correctness and missing coverage

- [ ] **1. Verify walls in each plate's own coordinates.** The standard P3C check reported a missing outer wall at X = 429.868 mm on the slider's first layer. Studio's object bounds used project coordinates while the G-code used plate coordinates. Correcting the 307.2 mm offset in a copy of the report left the G-code unchanged. All 75 slider layers matched a separate single-plate slice. Derive and validate each plate's XY origin from available metadata. Avoid assuming fixed bed spacing or a particular plate order. Require the original two-plate output to pass directly, a genuinely interrupted wall to fail, and ambiguous coordinates to remain unverified.

- [ ] **2. Make the real project reachable through MCP.** The live connection could only edit the test bench. Its three calls were all `inspect_scene`. Project scripts ran the underlying modeling and motion functions in background Blender and drove Studio separately. Extend the instance-management TODO below to cover a new project when the connected window has unsaved work. Keep the bench restriction intact. Bind the review window to the new project and recheck the approved revision before slicing. In fresh-session UAT, require evidence of native creation, mesh, motion and export calls. Report any fallback separately.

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

## Now · Exercise Blender 5.3.1 in fresh sessions

Keep the isolated 5.2.6 LTS environment as the regression baseline. Use the official 5.3.1 install for two separate activities.

- **Manual testing** gives the maker [ordinary prompts and observable results](manual-testing.md). The maker starts each chat, chooses the wording and reports what happened.
- **Automated user acceptance testing** uses [fresh Codex sessions](testing.md#automated-session-uat) to exercise the installed MCP and review evidence. Run natural requests as well as controlled cases. Record any unsupported operation or unexpected need for technical input.

The matrix below specifies the controlled cases. Keep its measurements out of natural requests. Record direct engineering rehearsals independently of session outcomes.

| Test | What to observe | Acceptance criteria |
| --- | --- | --- |
| Existing mesh and thin control | Compare two 16 × 12 × 4 mm L brackets, with 3 mm and 0.72 mm legs, at 0.20 mm layers on the reference P3C setup. | The thick bracket passes 20 layer checks. On opening the editable project, Studio shows Arachne. Inspect two continuous walls at the root in Preview. The thin control fails continuity and releases no batch. |
| Generated moving assembly | Create a 36 mm rail and a 10 mm carriage with a 0.25 mm horizontal gap per side. Check travel along +X over 16 mm at 1 mm steps. | All 17 positions clear. Both exported parts stand on end while the Blender assembly stays in place. Verify 360 rail and 100 carriage bend checks on the reference setup. |
| Obstruction and recovery | Sweep a 10 mm wide lid from X = 10.5–20.5 mm along +X over 16 mm in 1 mm steps. Include a fixed base and a 1 mm stop centered at X = 24.5 mm. Move only the stop to X = 54.5 mm by hand. | The first positive overlap at 4 mm blocks export despite clear endpoints. Fresh checks with the same obstacles and travel pass after the edit. The stop stays out of the output. |

For each run, record the versions and setup, observed behavior, any failed step, and the smallest reproducible case. Fix regressions and add tests before expanding the tool set. A physical fit or load test needs separate evidence.

## TODO · Design for printing by default and pause for review before slicing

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
