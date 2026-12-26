# Assess a bridge before adding walls

A bridge label tells you where to look. A successful [bend check](print-orientation.md#verify-load-bearing-bends) tells you that two walls followed each tested turn. Neither tells you how much of a bridge crosses open space.

Use this **local, opt-in comparison** on a trusted editable Bambu Studio project. It keeps the print pose and checks every plate after each slice. It changes only the selected object's whole-part wall count. The MCP export and installed presets stay unchanged.

## Review the pose and limits

For a slide whose jaws spread apart in use, standing the slide on end lets each layer follow the jaws into the backing. Auto Rotate may choose a larger contact face and improve bed stability, but that can put the jaw roots across layer boundaries or support against a mating surface. Compare the [upright footprint and load path](print-orientation.md#choose-the-load-path) with the actual load, height, adhesion and brim removal. Reconsider the pose if those tradeoffs are unresolved.

Choose the longest unsupported span you can accept from evidence for this material, machine and process, including nozzle, layer height, cooling and bridge settings. Check the consequences of sag on the running clearance and visible surfaces, and check whether the bridge carries load. Leave any unresolved item `unknown` or `at_risk`. Without a justified limit, stop for maker review.

[The original trial](https://github.com/RJAudas/model-to-print-mcp/issues/9) had a rail with an internal bridge despite 800 passing marked checks. Six walls on the whole rail with three on the slider worked in one trial with Arachne, 0.24 mm layers, 0.40 mm first-layer lines and 5 mm brims. That result supplies no general span limit or reason to skip four and five.

## Run a comparison

Use a private local folder with a single writer. Start with three effective loops on the selected object. Use unique part names across plates, one instance per object, a known filament assignment, and no conflicting volume or layer overrides. Keep the [Studio and archive precautions](../SECURITY.md) in place. The command uses the settings inside the project and the configured Studio executable. It needs no Blender session.

Save the criteria in a JSON file. The following uses **illustrative** names, limits and review decisions. Supply the Studio object name, one-based layer number, exact filament and process profile names, and your own reviews. Optional budgets cover the sum of all plates. Include every required [bend mark](print-orientation.md#verify-load-bearing-bends) under `bends`, keyed by Studio object name. Automatic checks still run.

```json
{
  "part": "rail.stl",
  "layer": 196,
  "material": "Example PLA",
  "process": "Example process",
  "max_span_mm": 5,
  "fit": "clear",
  "surface": "clear",
  "load": "clear",
  "max_grams": 120,
  "max_seconds": 7200,
  "bends": {}
}
```

Set `MODEL_TO_PRINT_STUDIO` to the trusted local executable as in [Windows setup](windows.md). Choose a new destination under an existing private directory.

```powershell
uv run --locked python -m model_to_print_mcp.bridge_trials assembly.3mf criteria.json selected
```

## Read the decision

Each trial slices the full project with arrangement and orientation disabled. It checks the matching sliced archive, placement, saved settings, warnings and continuous inner and outer walls through every automatic and marked bend. A part with no verified turn requires review. Studio supplies estimated seconds and filament grams per plate.

For each uninterrupted `Bridge` or `Internal Bridge` path on the requested part and layer, the comparison measures gaps along the extruded centerline. It uses the preceding layer's actual paths at their stated widths with round ends. It reports the longest unsupported distance, its plate XY midpoint, contact at both ends and the fraction covered by the layer above. Travel cannot join paths. Support interfaces, other objects or unknown material at a crossing require review.

| Evidence | Decision |
| --- | --- |
| Both ends supported and every gap within the reviewed limit | Keep the current count, including three |
| A longer gap or unsupported end with otherwise complete checks | Try one more loop on that object and reslice |
| Uncertain evidence, new defect, lower coverage above, missed budget or stalled improvement | Stop for maker review |
| Six still fails | Reconsider the pose, section, support or process |

A reslice must cover each original problem span at the same height. The new bridge beads must overlap the old ones throughout that span and retain coverage above it. Changed paths can merge when the result passes. A vanished label or a single crossing cannot establish a fix. Uncertain tool or filament assignments, unsupported motion, changes around another bridge and unresolved changes in path count need review.

While a problem remains, the longest gap must shrink by more than 0.001 mm before another increment. Each remaining problem span must overlap one from the preceding trial. A shorter gap elsewhere on the same path counts as a new defect and stops the comparison.

The first accepted trial creates `project.3mf`, `slice.gcode.3mf` and `assessment.json` together. The assessment records each smaller count and why it failed, including the evidence for any six-loop choice. A `maker_review` response exits with a nonzero status and withholds the selection. Keep the response and files private. Check the estimates, selected settings and geometry before use. These nominal path measurements cannot predict adhesion, sag, fit or strength. Desktop reopening and a physical trial remain separate checks.
