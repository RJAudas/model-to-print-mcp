# How far does the first-layer calibration transfer?

The **42/12 mm slide** needed all three changes that worked on the [original generated 50/20 mm pair](long-slide.md). Only a rear seam, 0.40 mm first-layer line width and 0.08 mm elephant-foot compensation kept both walls continuous at every root. The **3 mm L-bracket** passed with the rear seam alone at the stock 0.50/0.18 mm settings.

That makes the three settings a candidate for these slide sections on this setup. The bracket gives no wall-continuity reason to change either first-layer dimension. Global defaults and the separate [36/10 mm calibration](print-orientation.md) remain unchanged.

## What the slicer showed

The [earlier study](long-slide.md#what-changed-between-slices) found one pass in eight on the generated 50/20 mm pair. Stock failed even after a rear retry. The comparison below repeats those eight combinations on each new design. The thin control uses the stock dimensions at both seams.

| Geometry | Print dimensions in mm (X × Y × Z) | Pose and section | Bends checked per slice |
| --- | --- | --- | --- |
| Generated rail | 16 × 6 × 42 | On X end, 6 mm neck | 2 × 210 layers |
| Generated carriage | 14 × 6.5 × 12 | On X end, opening toward −Y, two 1.625 mm roots | 2 × 60 layers |
| L-bracket | 16 × 12 × 4 | Flat on XY, 3 mm arms, square inside corner | 1 × 20 layers |
| Thin control | 16 × 12 × 4 | Flat on XY, 0.72 mm arms, same corner angle | 1 × 20 layers |

Blender 5.3.1 generated the shorter slide at the same **0.25 mm horizontal clearance per side**. The length difference stayed at 30 mm. The mesh checks passed and the carriage had zero sampled overlap with the rail from 0 to +16 mm in 1 mm steps. This repeats the original one-way sample, covering only part of the available travel.

All new slices used Bambu Studio 02.09.02.65, P3C, 0.4 mm nozzle, PLA Basic, textured PEI and 0.20 mm Standard. Arachne used two wall loops with single-wall first layers disabled. Layer one ended at Z 0.20 mm. The width and compensation below are slicer settings in mm. Each row used the same positioned meshes as the other rows for that design.

### Layer one on the 42/12 mm pair

Cells name the interrupted paths. Left and right follow increasing plate X. Clear means both walls crossed both roots.

| Width | Compensation | Aligned rail | Aligned carriage | Rear rail | Rear carriage |
| --- | --- | --- | --- | --- | --- |
| 0.50 | 0.18 | Right outer | Both outer | Clear | Both outer |
| 0.40 | 0.18 | Right outer | Left outer, right inner | Clear | Both inner |
| 0.50 | 0.08 | Right outer | Left outer, right inner | Clear | Both inner |
| 0.40 | 0.08 | Right outer | Left outer | Clear | Clear |

With the aligned seam the rail's right outer path and the carriage's left outer path also broke on every later layer. With the rear seam all later layers passed. Either dimension change alone left an inner interruption at **both** carriage roots on layer one. Only the last rear slice passed all 540 bend checks and released the pair.

### Inside corner on the L-brackets

| Arms (mm) | Width | Compensation | Aligned seam | Rear seam |
| --- | --- | --- | --- | --- |
| 3 | 0.50 | 0.18 | Outer interrupted on layers 1–20 | Both walls continuous on 1–20 |
| 3 | 0.40 | 0.18 | Outer interrupted on layers 1–20 | Both walls continuous on 1–20 |
| 3 | 0.50 | 0.08 | Outer interrupted on layers 1–20 | Both walls continuous on 1–20 |
| 3 | 0.40 | 0.08 | Outer interrupted on layers 1–20 | Both walls continuous on 1–20 |
| 0.72 | 0.50 | 0.18 | Outer interrupted on 1, inner on 2–20 | Inner interrupted on 1–20 |

All nine exports retried once at the rear. Four bracket batches and one slide batch passed. The thin control and three slide batches left no output folder. The thin control shows a limit of moving the seam alone. Other widths and compensation values on that control remain untested.

## Limits and physical checks

This comparison changes length at one slide section and clearance. A different root width can change the result even on the same printer. The [0.30 mm clearance reference](print-orientation.md) has narrower roots and needed different compensation. Other poses, materials, machines, nozzle sizes and process versions remain open. The released rear projects list the seam as a desktop override but omit the two first-layer settings from that list. Retention after a desktop preset merge remains unverified.

**Physical fit is open.** Two separate sets of measurements are required before a fit claim.

1. **First layer, unmeasured.** Measure the rail and carriage at the bed end and above the first layers. Record the flare and the change in entry clearance on each side.
2. **Running fit, unmeasured.** Record insertion and removal force, resistance through the travel and lateral and vertical play at several positions. Check repeat travel separately from entry.

The motion samples and sliced paths establish neither physical result. No desktop observation, chat acceptance test or print was part of this engineering comparison.

## Repeat the comparison

Use the [background Windows setup](testing.md#background-integration-checks) and [resolved reference profiles](windows.md#3-configure-the-demo-project). Run the [opt-in study](../tests/calibration_transfer.py) from the repository root with a new private folder.

```powershell
$run = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
uv run --locked python tests/calibration_transfer.py $run
```

Keep the folder private. The worker copies profiles and reuses one checked revision per design. It compares reopened slices, requesting a separate rear export if aligned succeeds. For a refusal, the audit uses the traced draft geometry with the matching reopened G-code and sliced archive. It rechecks released projects against their handoffs.

`calls.jsonl` retains the exchanges and `state/attempts` the launch records and original slices. In `results.json`, each row identifies the effective settings, stage, pose, layer count and first-layer paths. Each interruption records the layer, zero-based bend index from left to right and reason. A completed comparison requires both seams and a reproduced control failure. Inspect the recorded outcomes to judge transfer.
