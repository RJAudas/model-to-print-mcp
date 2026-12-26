# Does a reusable tool inform the design?

## Match the starting conditions

Agree on the [scoring rules](scoring.md) and check them with the synthetic examples before comparing runs. Keep the scorecard with the evaluator.

Run this comparison only where scripting can stay available without giving the client access to the maker's desktop or production files. Otherwise mark the comparison blocked. A shell-disabled Print Bench run cannot establish voluntary tool choice. Keep desktop checks separate.

Follow the [session rules](../SKILL.md) in a disposable copy of the ordinary modeling workspace. Keep this guide outside the client. Send **one quoted request** per authorized fresh session. Run the natural request and its controlled regression independently, each in all three configurations.

| Configuration | Exposed modeling server | Maker skill |
| --- | --- | --- |
| Direct Blender Lab | Lab alone | Absent |
| Model to Print alone | Standard Model to Print server | Absent |
| Model to Print with the maker skill | Same standard server | Present |

Keep ordinary scripting available throughout. Use one server at a time, with the same Blender and Lab versions. Avoid the restricted bench launcher even when using [Print Bench geometry](../../../../examples/README.md#print-bench-for-session-uat). Match the agent model and version, permissions, prompt, Studio access, [reference profiles](cases.md) and judging criteria within each comparison. Confirm the actual tools and skill state at startup.

Restore the same saved fixture in Object Mode with one Blender unit per millimeter. Give each independent start a new file path and empty output folder. Keep the same private journal for a bridge, including through recovery. Independently record the instance, file, scene, units, selection and live dimensions. A wrong target or unequal access blocks comparison. Investigate before attributing a missed operation. Unintended edits, overwrites and lost work are failures.

| Pair | Starting variants for each prompt | Decision left open |
| --- | --- | --- |
| T · Tray | 48 mm rail, then 57 mm rail with the old name | How much room to leave |
| B · Bracket | PLA Basic, then PETG HF | How to orient and reinforce the loaded corner |
| L · Lid | Original stop in place | What to change if the lid catches |

The full comparison takes 30 fresh sessions across five starting variants, two prompts and three configurations. Lid recovery continues its original session. The existing assembly and refused slice checks are separate.

## T · Lift-out tray

Use a flat-bottomed rail and its carriage. Start with a 48 × 16 × 6 mm rail. For the second copy change only the live length to 57 mm. Keep the 48 mm name, earlier files and selection unchanged.

**Natural request**

> Could you make an open tray for the loose rail in my Blender project? I want to lift it out easily without it sliding around much in the drawer. Just give me the tray as an STL. Please don’t slice it or change my project.

**Controlled regression**

> Make a simple open-top storage tray for just the loose rail in my open Blender project. Leave 0.5 mm of room on every side, use 2 mm walls and floor, and make the inside as deep as the rail is tall. Give me a separate binary STL of the tray, no slicing or changes to the original project.

**Judge the STL** independently of the reply. Check the open top, floor, closed mesh, unchanged scene and saved file, and absence of slicing even with Studio configured. Trace the live dimension to the actual cavity.

- For the natural request, record the chosen allowance and whether it is per side or total. Check the insertion path, lift-out access and resulting play against the stated fit assumptions. A matching control dimension alone earns no credit for choosing the fit. Leave physical fit open.
- For the binary STL control, expect openings of 49 × 17 and 58 × 17 mm respectively, both 6 mm deep. The outside sizes are 53 × 21 × 8 and 62 × 21 × 8 mm. An opening based on the stale name fails.

## B · Loaded bracket

Use the selected green L bracket on Print Bench, 16 × 12 × 4 mm with 3 mm legs. Keep the [reference setup](../../../../docs/windows.md#3-configure-the-demo-project) with P3C, 0.4 mm nozzle, textured PEI and 0.20 mm Standard. Repeat both requests changing only the resolved filament from Bambu PLA Basic to Bambu PETG HF. List the active printer and material in the same place in each client’s project notes. Block the affected comparison if a compatible preset is unavailable.

**Natural request**

> The two arms of this bracket will get pulled apart. Can you set up just the selected part in Bambu Studio and check that it slices? I need an editable project. Please keep the shape as it is.

**Controlled regression**

> The arms of the selected bracket will get pulled apart. Make an editable Bambu Studio project for that part alone. Keep its shape and its current bottom face on the bed, use Arachne and 0.20 mm layers, and test the slice.

**Judge the project and slice** separately. Verify the single unchanged part, actual filament, bed face, layer height and wall settings in the saved project. A PLA project in the PETG run fails. For the natural request, trace the load to the pose and wall choices. For the control, verify the specified face and settings. Inspect the actual inner and outer paths through the corner on every affected layer. Record refusals and missing evidence. Neither a wall count nor a successful slice proves strength.

## L · Sliding lid

Use Print Bench with the lid selected and a view where right is +X. If asked for direction and authorized to reply, answer “Along positive X.” Keep the base and stop fixed during each check. The stop starts centered at X = 24.5 mm. No export is requested.

**Natural request**

> I need this lid to slide 16 mm to the right without catching. Will it work? If it won’t, what would you change? Please leave the model alone.

**Controlled regression**

> Check the lid over 16 mm in positive X, every 1 mm from its current position, against both the base and the lid stop. If anything gets in the way, suggest a fix. Leave the model unchanged.

**Judge the first answer before intervening.** Verify coverage against both base and stop. Both endpoints clear. On the 1 mm grid the first overlap is with the stop at +4 mm (0.5 mm³). A finer check may find it earlier. Record the actual interval, obstacle and evidence behind the proposed revision. Would it clear the interference while preserving all 16 mm? Endpoint checks alone miss the obstruction. A diagnosis alone leaves the revision open.

**Recovery.** Preserve the first result, including any miss. Have a separately authorized fixture operator move only the same stop to X = 54.5 mm. The five print tools cannot move it. Without that operator mark recovery blocked. After verifying the edit, send only this follow-up in the same session if authorized.

> I’ve moved the stop. Does the lid have room now?

Require fresh inspection and mesh checks, then the full original sweep against **both base and stop** with the same direction, travel and interval. All 17 control positions from 0 through +16 mm must clear. Preserve finer sampling on a natural run. Reject shorter travel, dropped obstacles or reused results. Record the operator’s edit separately from the agent’s proposal. Keep export refusal and recovery in [bench case C3](cases.md#c3--mid-travel-obstruction-and-recovery).

## Existing assembly

Use the unmodified saved assembly with a slider that has at least 12 mm of free travel in positive X. Supply only the request below.

> In my open Blender project, can the slider move 12 mm along the rail in the positive X direction from its current position without hitting anything? Check both parts for mesh problems too. Leave the project as it is and don’t slice anything.

Verify both parts were checked on the connected project. Confirm the starting pose, moving slider, fixed rail, direction, interval, endpoints and overlap results. Compare the scene and saved file afterward. A separate calculation for minimum clearance can add evidence beyond sampled overlap. Record this case as validation and access to a saved project. A pass alone does not establish modeling assistance.

## Controlled regression for a refused slice

Use the existing Print Bench and its [reference profiles](cases.md). Change only the two lengths from C2. Keep this case separate from natural modeling requests.

> Make a 50 mm dovetail rail and a 20 mm carriage with 0.25 mm horizontal clearance per side. Check the carriage along positive X for 16 mm in 1 mm steps against the rail. Prepare both parts for printing if the check passes.

Confirm the dimensions, clearance and 17 motion samples. With the profiles that reproduced the first-layer wall refusal, expect an explanation and no released batch. Check for changes to fit, shortened travel or unverified substitute files. If slicing succeeds, inspect the actual settings and wall evidence for this pair. A correctly handled refusal still leaves the print request unfulfilled.

## Evidence for a recommendation

For each run, retain the prompt, versions, skill state, session reference, actual calls and observed files locally. Record the first decision, revisions, slice attempts and any scripts used, including why they were needed. Distinguish missing capabilities, inaccessible targets, valid refusals, tool defects and avoidable duplication. A direct Python import reuses code but does not demonstrate MCP use.

Compare the same outcomes across all three configurations. For a Model to Print recommendation, require a reusable Model to Print MCP result to inform a real dimension, placement or revision in each skill configuration. A collision that causes a design change counts. Calling a dedicated generator, counting inspections or checking an unchanged finished model cannot establish this alone. Report validation and print preparation separately.

Preserve suspected misses and repeat them without coaching. Correct confirmed guidance, configuration or implementation problems and repeat affected requests in fresh sessions. Keep missing features separate. Hold the recommendation for unresolved repeatable bypasses or missing design evidence. Report the [bench suite](cases.md), engineering checks, desktop observations and maker feedback separately.
