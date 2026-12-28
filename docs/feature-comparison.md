# Model to Print feature comparison

The goal is to help an agent start with a sound design and avoid repeating mistakes. An agent can write all the Python for a new shape and still benefit from a live measurement, a known print constraint or a check that pinpoints the first interference.

Model to Print has [thirteen public MCP calls](tools.md). The [optional maker skill](../skills/model-to-print/SKILL.md) guides the agent's decisions. The server enforces its checks with or without the skill. Several features below run inside a single call, especially `export_stl`.

## What the agent can decide early

| Decision | Guidance available today | What still needs evidence |
| --- | --- | --- |
| How large should a mating part be? | Read the live dimensions. A 48 × 16 mm rail with 0.5 mm room **per side** needs a 49 × 17 mm rectangular opening. | The maker supplied the allowance. Choosing it for an unfamiliar fit, printer and material is a separate decision. |
| Which way should a loaded part print? | Identify the load and narrow joints. For a straight channel with jaws pulled apart, consider a pose that keeps each jaw and its backing in the same layer. | The agent must weigh bed stability, build height, support access and finish. The server compares six poses at export. |
| How many walls should the part use? | The Studio workflow requests at least two loops and preserves a higher profile count. It checks for distinct continuous inner and outer paths at the bends it covers. | Three requested loops can still leave a broken path. The server does not choose a sufficient count for an arbitrary load or prove strength. |
| What should change after a refusal? | Use the reported obstacle or the affected part, layer and location. Preserve the requested fit while investigating a wall failure. | The agent still chooses a revision and repeats the affected checks. A correct refusal can leave the design unfinished. |

## How to read the grid

- **Scratch** assumes an agent writes the equivalent workflow for each project.
- **Lab** assumes direct use of [Blender Lab MCP 1.0.3](../NOTICE.md), including object summaries and Python execution. Model to Print uses that same bridge internally.
- **High** means avoiding a substantial implementation or integration. **Medium** means avoiding several setup, calculation or verification steps. **Low** means a small convenience. These are qualitative estimates of effort for equivalent work. They cannot be added together or converted into minutes.

The comparisons below cover the current implementation. The [prioritized backlog](https://github.com/RJAudas/model-to-print-mcp/issues/30) tracks proposed work.

## Design and measurement

| Feature | Access | Work the agent can reuse | Scratch | Lab |
| --- | --- | --- | --- | --- |
| Identify the live project | `inspect_scene` | Read the file, scene, units, selection and IDs together. Lab already lists objects and selection. Check the connected instance before editing. | Medium | Low |
| Measure overall dimensions | `inspect_scene` | Get evaluated mesh extents along world X, Y and Z in millimeters in a metric scene. Lab exposes object dimensions by name. The agent would otherwise account for units and transforms. | Medium | Medium |
| Locate features inside a solid | [`analyze_print_features`](print-parts.md) | Compare anchors, support access and six poses before slicing. | High | Medium |
| Make printable pieces | `make_print_parts` | Cut evaluated copies or build from profiles, with paired attachment geometry. | High | High |
| Generate a matching slide | `create_dovetail_slide` | Build a rail and carriage from lengths and a horizontal gap per side. The profile is fixed. Savings are specific to that part family. | High | High |
| Recover from a generation edit | Built into `create_dovetail_slide` and `make_print_parts` | Save a recovery copy before adding parts in a new collection. The maker controls saving the original. | Medium | Medium |

## Mechanical validation

| Feature | Access | Work the agent can reuse | Scratch | Lab |
| --- | --- | --- | --- | --- |
| Check printable solids | `check_mesh` | Check evaluated meshes for connectivity, boundaries, non-manifold edges, winding, tiny edges, degenerate faces and positive volume. Get per-part results. | High | High |
| Detect stale checks | `check_mesh`, `sample_linear_motion` and `export_stl` | Bind requested [design reviews](tools.md#design-review) to the latest passing revision. Recheck the target, parts and obstacles before each slice and before release. | High | High |
| Check installation order | `check_assembly` | Test installed obstacles, joint gaps, modeled tab motion and sampled passage clearance. | High | High |
| Test straight travel | `sample_linear_motion` | Sample a moving part against each specified obstacle on temporary copies. Get overlap volumes, peak overlap and the first blocked position, even when both endpoints clear. | High | High |
| Preserve required checks | Built into motion and export | Keep the original participants, axis, travel and interval across rechecks and reconnects. A failed or incomplete required sweep blocks export. | High | High |

The agent must identify relevant obstacles. A zero-overlap sample can represent contact. See [motion coverage](tools.md#check-and-sample) and [job recovery](tools.md#recovering-a-job).

## Print preparation

All the following features run through [`export_stl`](tools.md#export). Rows marked **Studio** require [Bambu Studio and profiles](windows.md). With Studio configured, export starts a test slice. Wait before this call if the maker requests a design review first.

| Feature | Access | Work the agent can reuse | Scratch | Lab |
| --- | --- | --- | --- | --- |
| Compare print orientations | Built in | Compare six bed faces for contact, overhangs and abrupt changes in solid cross-section. | High | High |
| Review loads and narrow joints | Built in | Supply load, profile or build axes by part. Check individual roots on supported straight extrusions and reject conflicting directions. | High | High |
| Export and verify STL copies | Built in | Rotate and bed binary print copies while preserving the assembly. Check file lengths, triangle counts and dimensions after export. | Medium | Medium |
| Prepare an editable 3MF | Studio | Use local printer, filament and process profiles. Arrange parts with their chosen bed faces locked on the default layout or [two named color plates](two-plate-export.md). | High | High |
| Preserve process settings | Studio | Apply Arachne, wall, support and prime tower settings. Record desktop override keys after the last project rewrite. Check the desktop display separately. | High | High |
| Test the finished project | Studio | Reopen and slice the saved copy. Verify plates, expected parts, triangle counts, dimensions, base heights and Arachne. | High | High |
| Trace actual wall paths | Studio | Find supported inside turns layer by layer and trace separate inner and outer extrusions through each. Locate interruptions by plate, part, layer and position. | High | High |
| Check additional critical bends | Studio · `wall_bends` | Supply specific turns and optional height ranges to supplement automatic detection. The verifier follows those locations through the slice. | High | High |
| Try a different seam | Studio | When applicable, retry once with a rear seam on a private copy and repeat the slice checks. Review the resulting seam for finish. | Medium | Medium |
| Withhold incomplete batches | Built in | Stage files together and release them only after all required checks pass. A failed slice or stale job leaves no partial handoff. | High | High |

See [print orientation and wall continuity](print-orientation.md) for profile limits, bend coverage and the reference sample's calibration. A [coordinate mismatch between project and plate positions](https://github.com/RJAudas/model-to-print-mcp/issues/29) can cause a false wall failure on multi-plate projects.

## What the optional skill adds

These rows describe guidance the agent can follow. The comparison here is with using Model to Print directly without the skill. The skill adds no executable operations.

| Decision | Access | Potential benefit |
| --- | --- | --- |
| Choose a target and modeling approach | Maker skill | Use live measurements and selection, resolve IDs and choose an existing operation when it fits. Model unsupported geometry directly. |
| Preserve fit and test intent | Maker skill | Keep the specified allowance, include stops and other obstacles, distinguish overlap from clearance and repeat the required sweep after changes. |
| Plan for printing | Maker skill | Consider load paths, weak roots, mating faces, support removal, stability and seam location. Mark critical bends the automatic scan may miss. |
| Manage review and handoff | Maker skill | Respect review requests, explain failures, distinguish print and assembly dimensions, lead with the editable project and identify unverified claims. |

## Offline utilities and development

Existing slices can be checked through MCP or the command line. The [offline guide](print-orientation.md) includes command examples.

| Feature | Access | Work the agent can reuse | Scratch | Lab |
| --- | --- | --- | --- | --- |
| Apply settings to an existing project | Python CLI · `process` | Write process JSON or an editable 3MF copy with saved overrides while preserving installed presets. | High | High |
| Verify an existing slice | [`verify_slice`](tools.md#verify-an-existing-slice) or Python CLI · `validation.walls` | Check a trusted 3MF and its matching fresh Studio slice. Verify saved process settings separately. | High | High |
| Cross-check the reference pair | Python CLI · `validation.coupon` | Independently test both roots of the specific reference rail and carriage. The probe locations apply only to that sample. | Medium | Medium |
| Repeat acceptance tests | [Developer skill](../.agents/skills/test-model-to-print/SKILL.md) | Reuse natural prompts, controlled cases and scoring instructions. This helps evaluate releases and adds no modeling capability. | N/A | N/A |

## What still needs custom work

- **Geometry.** General shape creation, holes, slots, booleans, part placement, native CAD constraints and automatic repair require another modeling route.
- **Fit.** Arbitrary surface distances, internal gaps, running play, minimum wall thickness, rotation and screw engagement need additional measurements or tests. The reference dovetail's 0.25 mm horizontal gap per side applies to that example.
- **Handoff.** Painted parts and mixed materials need a separate workflow. The server sends nothing to a printer. Physical fit, retention, durability and strength require appropriate real-world evidence.

## What the session comparison showed

Fresh [automated acceptance sessions](testing.md#automated-session-uat) exercised Model to Print with and without the optional maker skill. The examples below summarize behavior in both configurations. They do not establish a time advantage for the skill or a reduction in revisions compared with Lab.

| Scenario | Observed in both configurations | What it establishes |
| --- | --- | --- |
| Tray sized to a loose rail | Changing the live rail length from 48 to 57 mm while keeping the old name changed the tray opening from 49 to 58 mm. The agents scripted the tray. | A reusable measurement influenced the actual geometry. The prompt supplied the clearance. |
| Existing slide | Both agents checked the meshes and sampled 121 positions over 12 mm. | Agents reused the server for validation on an existing design. The sample results alone cannot establish physical fit. |
| Lid with a stop | Both endpoints were clear. The first interference appeared at 4 mm. Export stayed blocked until the stop moved and the full sweep passed. | A check isolated a problem that an endpoint test would miss. |
| Reference and longer slides | The 36/10 mm rail and carriage passed. The 50/20 mm pair passed the specified motion check but failed a first-layer carriage wall check. Both repeats preserved the requested gap and withheld the files. | The server can detect a failed slice. The reference calibration has limited reach. |

One earlier unsized slide attempt tried five gaps after wall failures. The updated guidance tells agents to preserve fit while diagnosing toolpaths. Later runs respected that constraint. The runs differed in other ways, so they cannot isolate the effect of the wording change. The strict MCP-only screw-joint comparison remained inconclusive because the client could also run independent calculations and write files.

## How to judge whether it saves iterations

Use the [ordinary modeling comparison](testing.md#check-voluntary-tool-use) to trace a design choice back to a measurement or guidance. Keep controlled regressions separate. An agent can write a custom script and get the first design right. A short sequence of tool calls can still produce a part that needs several revisions.

For a direct comparison, hold the request, starting model, printer profile and acceptance criteria constant. Compare fresh sessions using Blender Lab alone, Model to Print alone and Model to Print with the maker skill. Record the first design choices, first successful slice, geometry revisions, slice retries, avoidable questions and unresolved checks. Count a withheld invalid batch separately from a completed print handoff. Record physical trials separately.

When testing how agents choose a fit or a wall count, leave that choice open in the prompt and define the acceptance test separately. A case that supplies the answer measures whether the agent follows instructions.
