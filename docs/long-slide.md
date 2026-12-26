# First-layer continuity on the generated 50/20 mm slide

The stock export withheld both parts. Of the eight combinations tested, only a **rear seam, 0.40 mm first-layer line width and 0.08 mm elephant-foot compensation** carried two continuous walls through both roots of both parts on every layer.

This [issue #24](https://github.com/RJAudas/model-to-print-mcp/issues/24) check used the original generator. The earlier trial stretched print copies. The result here applies to this pair and process only. [Transfer to other designs](https://github.com/RJAudas/model-to-print-mcp/issues/23) remains separate.

## What changed between slices

Blender 5.3.1 generated a 50 mm rail and a 20 mm carriage with **0.25 mm horizontal clearance per side**. Both meshes passed. Moving the carriage against the rail from 0 to +16 mm along X in 1 mm steps gave 17 clear samples and 0 mm³ peak overlap.

Each `export_stl` used that same job and revision. The parts stood on their X ends with the carriage opening toward −Y. The positioned meshes and transforms matched across trials. The rail end measured 64 mm² and the carriage end 56 mm², with two 1.625 mm carriage roots.

The test used Bambu Studio 02.09.02.65, P3C, 0.4 mm nozzle, PLA Basic, textured PEI and 0.20 mm Standard with Arachne, two wall loops and single-wall first layers disabled. Only the two dimensions in the table changed in private process copies.

All four exports sliced a draft, reopened an editable project with the aligned seam, then automatically retried once with the seam at the back. The table lists **interrupted paths on layer one** at Z 0.20 mm. Left and right follow increasing plate X. A clear part had continuous inner and outer paths at both roots.

| Width (mm) | Compensation (mm) | Aligned rail | Aligned carriage | Rear rail | Rear carriage | Batch |
| --- | --- | --- | --- | --- | --- | --- |
| 0.50 | 0.18 | Right outer | Both outer | Clear | Both outer | Withheld |
| 0.40 | 0.18 | Right outer | Left outer, right inner | Clear | Both inner | Withheld |
| 0.50 | 0.08 | Right outer | Left outer, right inner | Clear | Both inner | Withheld |
| 0.40 | 0.08 | Right outer | Left outer | Clear | Clear | Released |

With the aligned seam, the checker found an interrupted outer path on every layer of each part. After the rear retry, all remaining interruptions were confined to the two carriage roots on layer one. Each failed export left its output folder absent.

## Reopened projects

The passing long project reported `seam_adjusted=true` and `reference_cross_check=false`. The separate 36/10 mm pair at the same gap used the stock profile and its existing calibration. It started at the back with 0.40/0.08 mm, passed the additional reference check and needed no retry.

| Pair | Print dimensions (mm) | Layer one | Layers verified | Bend checks |
| --- | --- | --- | --- | --- |
| Long rail | 16 × 6 × 50 | Both roots clear | 1–250 | 500 |
| Long carriage | 14 × 6.5 × 20 | Both roots clear | 1–100 | 200 |
| Reference rail | 16 × 6 × 36 | Both roots clear | 1–180 | 360 |
| Reference carriage | 14 × 6.5 × 10 | Both roots clear | 1–50 | 100 |

The long editable project and reopened CLI G-code agreed on all three settings. Its desktop process override list included the seam but omitted `initial_layer_line_width` and `elefant_foot_compensation`. Whether Studio retains those values when merging installed presets on desktop reopen remains unverified. Global defaults and export behavior are unchanged.

**Physical fit remains untested.** The sampled motion and wall paths do not establish bed adhesion, first-layer flare or sliding fit after printing. This was a background engineering check. No chat UAT, desktop observation or print was performed.

## Repeat the comparison

Use the [Windows background setup](testing.md#background-integration-checks) with the [resolved reference profiles](windows.md#3-configure-the-demo-project). From the repository root, run the [opt-in check](../tests/long_slide.py) in a fresh private folder.

```powershell
$run = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
uv run --locked python tests/long_slide.py $run
```

Keep the folder private. `calls.jsonl` records the MCP exchanges. Each trial links its response to the ordered launches under `state/attempts`. `results.json` records the two roots in left-to-right order and the interruption details. A `rear` stage identifies an automatic retry. If an aligned reopen succeeds, the check requests a separate back-seam export for comparison.

The check validates the launch records, hashes and actual G-code settings. For withheld attempts it uses the traced draft's positioned geometry with the **reopened** slice and its matching archive. Staging removes failed editable files. For releases it rechecks the delivered editable project against the original reopened slice and handoff records.
