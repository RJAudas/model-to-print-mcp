# Model to Print MCP

**Model to Print helps AI agents design printable parts with fewer rounds of trial and error.** It pairs guidance on fit, load paths and print orientation with checks on the model and the slicer's actual output.

A maker should be able to describe how a part needs to work without knowing which Blender commands to run or which slicer settings to try. An agent should be able to reuse what worked on a similar part, explain where that experience applies and catch a bad assumption before it costs another print.

**Early development.** The local Model Context Protocol (MCP) server works with Blender and, optionally, Bambu Studio. It compares print poses, builds separate pieces with matching joints, checks assembly and prepares print files. The server sends nothing to a printer.

[Windows setup](docs/windows.md) · [Feature comparison](docs/feature-comparison.md) · [Tool reference](docs/tools.md) · [Prioritized backlog](https://github.com/RJAudas/model-to-print-mcp/issues/30)

## For makers

Describe the intended use, anything the part must fit and any constraints you already know. Include a printer, material or load direction if it matters to the design. You can ask to review the model before slicing.

> Can you make a small dovetail slide I can print? I want the carriage to move freely by hand. Show me the design and check the travel before we slice it.

Expect the agent to identify the Blender instance, file, scene and revision, explain the dimensions and clearance, and show the travel results and remaining risks. With that review request, the agent should pause before slicing. If the checked design changes, review the new revision before approving it. After approval, a successful export with Studio configured produces oriented STLs and an editable 3MF.

Start with the [README in the new export folder](docs/tools.md#studio-handoff). It identifies the revision, saved settings and plate for each part. Open the editable `.3mf` as a project. The separate `.gcode.3mf` contains the verified test slice. Keep both files with the scene index and wall evidence.

**Background verification is the default.** Ask for a [picture of the checked geometry or wall paths](docs/tools.md#inspect-the-original-check) without bringing Blender or Studio forward. Failed checks include available diagnostic images. You can inspect the actual settings yourself by opening the **3MF as a project** in Studio. Desktop interaction by an agent requires an explicit request.

**[Watch the build in Blender](docs/tools.md#watch-a-build-in-blender).** Ask “Can I watch you build the chest?” A separate Blender window follows the stages as the agent builds. Choose **Pause** in the 3D Viewport header to move a pin, hide the lid or try a different bevel. **Resume** discards those experiments and shows the latest design from the same angle and zoom. The agent continues checking the original parts.

[Automated tests](docs/testing.md#background-integration-checks) use disposable background Blender instances. Multiple tests can run together while automated Studio jobs queue. Your own application windows stay outside the test workflow.

If a check fails, the useful answer is specific. For example, “The carriage clears the rail through the sampled travel, but the first layer loses an outer wall at the bend.” That tells you where to investigate while keeping the requested fit intact.

### Ask what would have helped

In the chat where the agent did the work, ask `$model-to-print-feedback What would have made this job easier or improved the result?` The agent can flag a workaround even when the job succeeded. If nothing qualifies, it says so and stops. Feedback stays in the chat.

To use this [optional feedback skill](skills/model-to-print-feedback/SKILL.md) in another Codex project, copy the `skills/model-to-print-feedback` folder to `.agents/skills/model-to-print-feedback` in that project before starting the design chat. Already working without the skill? Attach the linked `SKILL.md` to the same chat and ask the agent to use it.

## For agents

The [optional maker skill](skills/model-to-print/SKILL.md) guides design and troubleshooting. The server enforces its checks even when the skill is absent.

1. **Start with the actual part.** Inspect the connected project, units, selection and live dimensions. Ask about missing requirements that would change the design. A part name or an old STL may be out of date.
2. **Plan for printing before modeling.** Identify mating surfaces, intended motion, load paths, likely build orientation and access for support removal. Explain why a prior design's settings apply. State assumptions and distinguish a gap per side from the total allowance.
3. **Reuse what applies.** Prefer a suitable MCP operation. Write custom Python when it helps create a new shape or measure something the tools cannot. Use the available checks on the resulting Blender meshes.
4. **Diagnose failures before revising.** Include all relevant stops in motion checks. If a wall path breaks, inspect its layer, seam and print pose before changing geometry. Preserve the requested fit and repeat the full required checks after edits.
5. **Report the evidence.** Separate design dimensions, sampled motion, sliced paths and physical results. For review requests, set `review_required` on `check_mesh` and wait for [approval of the latest revision](docs/tools.md#design-review) before calling `export_stl`. With Studio configured this starts a test slice. Explain any refusal and what remains unverified.

### What reuse looks like

In a [modeling comparison](docs/feature-comparison.md#what-the-session-comparison-showed), agents designed a storage tray with 0.5 mm of room on each side of a loose rail. When the rail grew from 48 to 57 mm in the live scene, its name still said 48 mm. Agents with and without the skill used the live measurement and changed the tray opening from 49 to 58 mm. They wrote the tray geometry themselves.

The request supplied the clearance. The next challenge is helping an agent choose a starting allowance when the maker describes the desired fit and leaves the number open.

## What the server does today

| Tool | What it contributes |
| --- | --- |
| [`verify_slice`](docs/tools.md#verify-an-existing-slice) | Checks an existing editable 3MF and matching Studio slice folder for continuous walls without opening Blender or slicing again. |
| [`prepare_stl`](docs/stl-input.md) | Checks a trusted STL against known dimensions and prepares an editable project and test slice in Studio without Blender. |
| `inspect_scene` | Identifies the live file, scene, units, selection and object IDs. Returns evaluated mesh dimensions along world axes in millimeters for metric scenes. |
| [`inspect_pose`](docs/posing.md) | Shows the sculpt and props from several angles, measures cross sections and checks contacts and clearance on the posed mesh. |
| [`rig_model`](docs/posing.md) | Fits a native Blender armature to agent-supplied joint paths and binds the unrigged sculpt for Pose Mode. |
| [`pose_model`](docs/posing.md) | Turns bones or reaches for targets from the current pose, including after a maker saves and reopens the scene. |
| [`analyze_print_features`](docs/print-parts.md) | Locates unsupported starts, possible bridges and restricted support access inside a Blender mesh. |
| [`make_print_parts`](docs/print-parts.md) | Makes pieces from new profiles or local cuts on copies of existing solids. Builds both halves of glued, seated, captured and snap joints. |
| [`check_assembly`](docs/print-parts.md) | Checks installation in order, clearances, access and a supplied functional path before review. |
| `create_dovetail_slide` | Saves a recovery copy and creates a matching rail and carriage with adjustable lengths and a horizontal gap per side. |
| [`check_mesh`](docs/print-parts.md#removable-supports) | Checks solids and models removable supports in Blender for printing. Use `mesh_only=true` for inspection without edits. |
| `sample_linear_motion` | Tests a moving part against the specified fixed parts and reports overlap at each position, including the first obstruction. |
| `export_stl` | Rechecks the job, compares print poses, verifies the exported copies and releases the batch together. With Studio configured, it also prepares and test-slices the editable project. |

### Print orientation

A channel may sit flat on its back yet leave each jaw joined to the base by a narrow contact between layers. Standing a suitable straight profile on end can let each layer run through both jaws and their backing. The server compares six bed faces and can account for a known load axis. Review stability, support access and the finish of mating faces.

The Studio workflow uses Arachne and requests at least two wall loops. A requested loop count alone cannot show whether a wall continues around a loaded corner. The server traces separate outer and inner paths at detected inside bends and [additional marked turns](docs/print-orientation.md#verify-load-bearing-bends). A missing required path blocks the batch.

### What passes mean

A mesh pass covers [specific solid checks](docs/tools.md#check-and-sample). Zero overlap at the sampled positions can include surface contact. It leaves continuous clearance, retention and physical fit unproven. The reference slide's 0.25 mm horizontal gap per side is specific to that example. Neither the gap nor the wall count is a universal design rule.

The server has no automatic mesh repair, screw-motion test or physical strength test. See the [feature comparison](docs/feature-comparison.md) for work that still requires a custom approach and the [offline utilities](docs/print-orientation.md) for checking existing files.

## Try the local demo

1. Read the [security limits](SECURITY.md) before starting the local bridge. Follow [Windows setup](docs/windows.md) to install Model to Print and the matching Blender Lab server and add-on. See [compatibility](NOTICE.md) and the [upgrade guide](docs/windows.md#updating-an-existing-installation).
2. Use the standard server for everyday modeling. Confirm the bridge is connected to the intended Blender instance. Inspection works before saving. Use a saved metric project in Object Mode with scale 0.001, one millimeter per Blender unit. [Character inspection and posing](docs/posing.md) also work in Pose Mode.
3. Try the [maker-led prompts](docs/manual-testing.md) or the [controlled examples](examples/README.md). In the clear slide example, 17 positions pass and two STLs are released. In the blocked example, both endpoints clear but the first overlap occurs at 4 mm. The blocked job must release no files.

## How we judge progress

A useful change helps an agent make a better first choice, diagnose a specific failure or avoid repeating a known mistake across designs. Track first-attempt results, design revisions, slice retries, time to a verified handoff and first-print fit. Count a correctly refused export separately from a finished part. Lines of Python and MCP call counts alone cannot tell us whether a maker saved an iteration.

Choose an open issue from the [prioritized backlog](https://github.com/RJAudas/model-to-print-mcp/issues/30). See the [testing guide](docs/testing.md) and [architecture](docs/architecture.md) for how to contribute and evaluate changes.
