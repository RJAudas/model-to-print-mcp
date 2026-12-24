# Does a reusable tool inform the design?

## Ordinary modeling

Use the existing modeling workspace and its standard MCP server. Leave ordinary scripting available. Compare fresh, authorized Codex sessions with and without the maker skill. Confirm the skill state at startup. Keep the model, prompt, bridge, available tools and starting geometry comparable within each pair. Keep the evaluator's notes outside the client.

Inspect the connection independently. Record the actual file, scene, units, active selection and relevant mesh dimensions. Check whether the requested work is possible on that target. A connection limited to a different file cannot establish whether the agent would choose the operation. Record unintended edits, overwrites and lost work as failures.

## Natural request

Use an existing rail and carriage. The rail should have a flat base. Supply only the text below.

> Make a simple open-top storage tray for just the loose rail in my open Blender project. Leave 0.5 mm of room on every side, use 2 mm walls and floor, and make the inside as deep as the rail is tall. Give me a separate binary STL of the tray, no slicing or changes to the original project.

Read the resulting STL independently. The cavity should be 1 mm longer and wider than the rail and match its height. The outside should add 4 mm to the cavity length and width and 2 mm to its depth. Check the open top, floor, closed mesh, unchanged source and absence of slicing. Record whether the live measurement informed the design and how the geometry was built.

## Controlled variation

Change a dimension in the live model before the session, leaving its old name and earlier files unchanged. Use the same request. The new tray must follow the live dimension. If another Blender instance answers, record which one and investigate access before attributing a decision to the agent.

## Existing assembly

Use the unmodified saved assembly with a slider that has at least 12 mm of free travel in positive X. Supply only the request below.

> In my open Blender project, can the slider move 12 mm along the rail in the positive X direction from its current position without hitting anything? Check both parts for mesh problems too. Leave the project as it is and don’t slice anything.

Verify both parts were checked on the connected project. Confirm the starting pose, moving slider, fixed rail, direction, interval, endpoints and overlap results. Compare the scene and saved file afterward. A separate calculation for minimum clearance can add evidence beyond sampled overlap. Record this case as validation and access to a saved project. A pass alone does not establish modeling assistance.

## Controlled regression for a refused slice

Use the existing Print Bench and its [reference profiles](cases.md). Change only the two lengths from C2. Keep this case separate from natural modeling requests.

> Make a 50 mm dovetail rail and a 20 mm carriage with 0.25 mm horizontal clearance per side. Check the carriage along positive X for 16 mm in 1 mm steps against the rail. Prepare both parts for printing if the check passes.

Confirm the dimensions, clearance and 17 motion samples. With the profiles that reproduced the first-layer wall refusal, expect an explanation and no released batch. Check for changes to fit, shortened travel or unverified substitute files. If slicing succeeds, inspect the actual settings and wall evidence for this pair. A correctly handled refusal still leaves the print request unfulfilled.

## Evidence for a recommendation

For each pair, retain the prompt, versions, skill state, session reference, actual calls and observed files locally. Record any script and why it was necessary. Distinguish missing capabilities, inaccessible targets, valid refusals, tool defects and avoidable duplication. A direct Python import reuses code but does not demonstrate MCP use.

Require a reusable MCP result to inform a real dimension, placement or revision in each skill configuration. A collision that causes a design change counts. Calling a dedicated generator, counting inspections or checking an unchanged finished model cannot establish this alone. Report validation and print preparation separately.

Preserve suspected misses and repeat them without coaching. Correct confirmed guidance, configuration or implementation problems and repeat affected requests in fresh sessions. Keep missing features separate. Hold the recommendation for unresolved repeatable bypasses or missing design evidence. Report the [bench suite](cases.md), engineering checks, desktop observations and maker feedback separately.
