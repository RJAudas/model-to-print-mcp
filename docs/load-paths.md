# Choose the bed face from the load

Before modeling, sketch where the load enters, where the part is held and which narrow sections connect them. The two examples below use the [same Studio setup](calibration-transfer.md). The loads are design assumptions. Check them with the maker if a different direction would change the pose.

## Compare the joints

| Decision | Loaded L-bracket | Sliding dovetail channel |
| --- | --- | --- |
| What carries the force? | A pull along Y at the end of the X arm bends the elbow against the fixed Y leg. Both legs are 3 mm wide. | The carriage travels along X. The rail pushes the jaws apart along Y. Each jaw transfers load through its own 1.625 mm root into the backing. |
| Which face goes down? | Lay the 16 × 12 × 4 mm L flat, Z up. Its 75 mm² footprint supports both legs. Each layer follows the elbow. Standing it on the 12 × 4 mm mounting edge gives 48 mm² and stacks the projecting arm across layers. | Stand the 12 mm carriage on its 56 mm² end, X up. Both roots turn within each layer. On its back the bed contact grows to 168 mm², but each jaw meets the backing across just 19.5 mm² between layers. |
| Where could the print spoil the fit? | The flat L needs no support inside the elbow. Aim the seam at a free outside edge, away from the elbow and mounting face. Check first-layer flare where the leg must sit flush. | Opening down can leave a bridge or hard-to-remove support inside the channel. On end, keep the seam on the solid back. Check adhesion, access to trim a brim and flare at the entry. Keep the specified 0.25 mm horizontal gap per side. |

The matching 42 mm rail stands on a 16 × 6 mm outline with only 64 mm² of material on the bed. Check its stability separately. If the main load instead pulls along X, revisit the design. A [required X profile](tools.md#export) cannot also keep an X load in the layer plane. Rotate only the print copies. Check travel in the original assembly.

## Choose a starting wall count

Start these sections with two Arachne loops. The goal is a surface path and a second path behind it that both turn through the joint. Extra requested loops compete for limited width and cannot repair a joint that lies between layers.

For a narrow section with two opposing faces, divide its width by **2 × effective loops**. Compare that budget with the planned line widths, especially on the bed.

| Section | Two loops per face | Three loops per face |
| --- | ---: | ---: |
| 3 mm bracket arm | 0.750 mm | 0.500 mm |
| Each 1.625 mm jaw root | 0.406 mm | 0.271 mm |

The bracket has room to try two paths per face at a nominal 0.40 mm. The jaw has little margin even there. Look closely at the first layer with a 0.50 mm line width. Arachne can vary bead widths. These averages predict neither the deposited widths nor how many paths survive. The [section report](print-orientation.md#what-the-server-measures) uses the two-loop default even when a project or part requests more. Preserve higher settings and recalculate from the actual override.

## Read the slice before adding walls

Check the matching final slice at every loaded root and layer. Trace the outer wall across the entry, corner and exit in one extrusion. Require another continuous run labeled inner wall farther inside at all three cuts. Check the split, first and last layers explicitly. A seam at the corner can split the run. Gap fill cannot reconnect it. [Mark critical bends](print-orientation.md#verify-load-bearing-bends) that the automatic scan might miss.

The [background comparison](calibration-transfer.md#repeat-the-comparison) used a P3C, 0.4 mm nozzle, PLA Basic, textured PEI and 0.20 mm layers. All rows requested **two loops**. The settings below give first-layer line width / elephant-foot compensation in mm.

| Part and settings | Outer path | Distinct inner path | Decision |
| --- | --- | --- | --- |
| Bracket, aligned seam, 0.50 / 0.18 | Interrupted on layers 1–20 | Undetermined after outer failure | Check the seam before changing the wall count. |
| Bracket, rear seam, 0.50 / 0.18 | Continuous on 1–20 | Continuous on 1–20 | Keep two for this bend. |
| Channel, rear seam, 0.40 / 0.18 | Continuous at both roots | Interrupted at both on layer 1, continuous on 2–60 | Withhold the pair even though later layers pass. |
| Channel, rear seam, 0.40 / 0.08 | Continuous at both roots on 1–60 | Continuous at both roots on 1–60 | Keep two for these bends. Check entry fit separately. |

These results apply to the tested sections and process. Changing compensation affects the bed edge. Do not transfer the channel settings to another fit on this evidence alone.

## Decide whether a bridge needs another loop

An interrupted or unverified loaded turn stops the comparison. With both walls confirmed, evaluate any bridge separately. Find the unsupported span in the actual extrusion, check both ends against the previous layer and check coverage above. Review the effects of sag on the mating surface, finish and service load. If the evidence or a material and process limit is missing, leave the decision open.

The optional [bridge trials](bridge-assessment.md) require a trusted editable copy with **three effective loops already on the chosen object**. A passing two-loop slice gives no reason to increase it just to enter the trial. Keep the required bend marks and check every plate on each attempt.

For example, the [synthetic bridge tests](../tests/unit/test_load_paths.py) use an 8 mm gap with a 5 mm illustrative limit. A broken outer or inner wall stops the trial at three. With continuous walls and both ends supported, the same excessive span warrants trying four on that object alone. Keep the first acceptable count. Stop for review on a new defect, worse coverage, stalled improvement or failure at six.

**Physical evidence remains open.** Inspect seating, insertion, full travel and sag on actual parts. Test the bracket and jaw retention under the intended loads before claiming strength. Neither contact area nor passing G-code establishes a load rating.
