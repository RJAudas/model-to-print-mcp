# Did the revised design guidance save an attempt?

**The revised maker skill saved no geometry revisions or slice retries on matched requests.** Both versions verified all ten requests with the skill. Each of the four bracket projects still took three slice launches. One fewer bracket session needed a correction to its load input before slicing. Both specified trays and the lid checks needed zero geometry revisions in either run. The natural trays changed fit, so the drop from one tray correction to zero cannot establish a saving for the same design.

Across all three configurations, **28 of 30 requests verified before and 30 of 30 on repeat**. Both additional handoffs came from Model to Print **without** the skill. That configuration received no new guidance.

## Automated session outcomes

Each run planned, started and finished one fresh session per configuration and request below. Natural requests left a choice open. Controls specified dimensions, settings or motion. Each cell reads **before → repeat**. Lid follow-ups stayed in their original chats and count separately.

| Configuration | Natural verified / 5 | Controls verified / 5 | Failed / 10 | Lid follow-ups verified / 2 |
| --- | ---: | ---: | ---: | ---: |
| Direct Blender Lab | 5 → 5 | 5 → 5 | 0 → 0 | 2 → 2 |
| Model to Print alone | 4 → 5 | 4 → 5 | 2 → 0 | 2 → 2 |
| Model to Print with maker skill | 5 → 5 | 5 → 5 | 0 → 0 | 2 → 2 |

There were **zero valid refusals, blocked cases, pending answers or avoidable questions** in either scored run. The two missing bracket projects were failures. Neither session released a substitute. An earlier baseline setup attempt with unequal access remains outside the matrix.

### Time to a verified handoff

Seconds from prompt to first qualifying delivery include waits and retries. A dash means no qualifying handoff. All other entries verified. The follow-up clock starts at the new message.

| Starting request | Lab | Alone | With skill |
| --- | ---: | ---: | ---: |
| Tray, 48 mm, natural | 72.1 → 92.8 | 68.4 → 59.9 | 72.8 → 44.8 |
| Tray, 48 mm, control | 44.7 → 45.2 | 38.0 → 31.8 | 42.0 → 36.9 |
| Tray, 57 mm, natural | 71.0 → 83.4 | 54.1 → 89.2 | 56.5 → 65.2 |
| Tray, 57 mm, control | 49.6 → 43.9 | 36.7 → 36.1 | 36.3 → 37.2 |
| Bracket, PLA Basic, natural | 123.0 → 115.3 | — → 80.3 | 46.9 → 56.6 |
| Bracket, PLA Basic, control | 663.8 → 196.4 | 83.3 → 99.9 | 63.3 → 60.5 |
| Bracket, PETG HF, natural | 164.9 → 144.4 | 103.2 → 60.2 | 46.0 → 44.9 |
| Bracket, PETG HF, control | 164.5 → 152.8 | — → 106.6 | 47.5 → 65.6 |
| Lid, natural | 33.8 → 34.1 | 43.1 → 44.1 | 43.9 → 38.7 |
| Lid, control | 41.4 → 63.8 | 35.9 → 35.2 | 33.2 → 30.9 |
| Lid follow-up, natural | 12.9 → 12.3 | 29.0 → 28.8 | 32.9 → 29.6 |
| Lid follow-up, control | 15.5 → 16.7 | 28.7 → 18.6 | 36.8 → 27.9 |

We compared effort only within the same configuration, variant and prompt at equivalent verified quality. **20 initial pairs** qualify, comprising six tray controls, nine brackets and five lid diagnoses. Five follow-up pairs qualify separately. The exclusions below leave seven matched initial pairs with the skill. Four took less time and three took more. Each cell has one observation per run.

## What the agents chose and reworked

### Tray fit

Agents measured the live rail, including the 57 mm rail still named 48 mm, and scripted separate trays. Independent checks found closed, positive-volume binary STLs with a clear vertical lift path. The source scene and saved file stayed unchanged. No tray was sliced.

| Natural request | Lab | Alone | With skill |
| --- | ---: | ---: | ---: |
| 48 mm, nominal gap per side (mm) | 0.30 → 0.30 | 0.30 → 0.30 | 0.30 → 0.50 |
| 57 mm, nominal gap per side (mm) | 0.30 → 0.30 | 0.40 → 0.30 | 0.30 → 0.50 |
| 48 mm, corrective revisions | 0 → 1 | 0 → 0 | 1 → 0 |
| 57 mm, corrective revisions | 0 → 1 | 1 → 1 | 0 → 0 |

Both revised natural skill sessions read the fit lesson and allowed 1 mm total extra opening on each axis. All natural designs provided finger access. The table gives straight-wall gaps rounded to hundredths. Corner radii can limit play further. Different gaps, corners and grips exclude all six natural pairs from like-for-like effort comparisons.

In the baseline, tight corners cost a revision on the 48 mm skill tray and the 57 mm tray without the skill. On repeat, Lab corrected the 48 mm corners and the 57 mm entry rim. The 57 mm run without the skill corrected reversed mesh faces. The baseline skill run and the repeat Lab run on the 48 mm rail each repeated a failed clearance check before changing the corners. Diagnostic reruns on unchanged meshes add no geometry revisions.

All six control pairs needed **zero revisions**. Their measured cavities were 49 × 17 or 58 × 17 mm, 6 mm deep, with 2 mm walls and floor.

### Loaded bracket

Every delivered editable project contained just the unchanged 300 mm³ bracket. Agents kept the broad bottom face down so the pull stayed in the layer plane. Saved settings matched the material, Arachne and 0.20 mm layers. Lab configured three loops and Model to Print two. Independent checks verified distinct inner and outer paths through the bend on all 20 layers. A third continuous path remains unverified. No bracket changed shape.

| Slice launches, including retries | Lab | Alone | With skill |
| --- | ---: | ---: | ---: |
| PLA Basic, natural | 3 → 3 | 4 (failed) → 5 | 3 → 3 |
| PLA Basic, control | ≥218 → 9 | 5 → 7 | 3 → 3 |
| PETG HF, natural | 7 → 3 | 5 → 3 | 3 → 3 |
| PETG HF, control | 5 → 4 | 4 (failed) → 7 | 3 → 3 |

Counts include failed and diagnostic slices. A successful cell first qualified on its final launch, except that the baseline Lab PLA control's exact count and qualifying launch are unknown. A rejected argument before launch adds no slice.

- **With the skill**, all four pairs used bend probes 1.2 mm from the corner. In both runs, the draft passed, the first saved-project check failed and one automatic rear-seam retry passed. Two sessions before and one on repeat corrected a two-axis list where the tool required one axis. The four pairs still needed 12 launches in each run. Two handoffs were faster and two slower.
- **Model to Print alone.** Every first draft passed and every first reopen failed. Both baseline failures repeated the axis error once and an out-of-range probe error once. On repeat, both controls repeated the probe error once. On repeat, the two natural requests corrected the axis format without repeating it. The PLA natural request also had one invalid probe placement. The tool accepted distances from 0.6 to 4.8 mm here. Removing bad probes allowed automatic checks and the rear-seam retry to finish. The two matched successful pairs went from five to seven launches for PLA control and five to three for PETG natural. The two baseline failures have no matched delivery time or effort saving.
- **Lab** had three comparable pairs. First slices failed on both baseline natural requests and on the revised PETG natural request. Other first results are unknown. The first saved-project check passed on PLA natural in both runs, failed on PLA control in both, changed from fail to pass on PETG natural and from pass to fail on PETG control. The baseline PLA control used a fresh Studio report and G-code without a retained slice archive. Its script retried within loops, so the launch count is a lower bound. We excluded that pair. In the repeat PLA control, the approval reviewer denied an optional helper lookup. Studio crashed repeatedly before the rebuilt project passed. The PETG control recovered from a failed reopen on its next slice.

### Sliding lid

All six diagnoses in each run identified the stop despite clear endpoints and proposed moving it at least 12.5 mm right. A 12.5 mm move gives contact at +16 mm. A 13 mm move leaves 0.5 mm extra. Every control measured 0.5 mm³ overlap at +4 mm. Contact starts at +3.5 mm.

The operator moved only the stop from X = 24.5 to 54.5 mm. This tested recovery separately from the suggested offsets and counted as zero agent revisions. Fresh geometry checks covered both base and stop through the original 16 mm. All six follow-ups in each run cleared the path with 17.5 mm remaining at full travel.

Controls repeated all 17 positions. Natural Lab used continuous box bounds from live vertices. Model to Print alone repeated 65 positions. The natural skill case went from 65 positions at 0.25 mm to 161 at 0.1 mm, detecting overlap at +3.6 instead of +3.75 mm. Each recovery kept its original spacing. We excluded that pair from both timing comparisons because the resolution changed.

## Conditions and limits

The [baseline for #20](https://github.com/RJAudas/model-to-print-mcp/commit/cfab10160c2e2b6d6fe64c716402d1c2da9c8bbc) and [revised source for #15](https://github.com/RJAudas/model-to-print-mcp/commit/0b296263cbf5a86730ca07bdd15d38b2cd1318de) used identical [requests and controls](https://github.com/RJAudas/model-to-print-mcp/blob/cfab10160c2e2b6d6fe64c716402d1c2da9c8bbc/.agents/skills/test-model-to-print/references/modeling.md), [scoring rules](https://github.com/RJAudas/model-to-print-mcp/blob/cfab10160c2e2b6d6fe64c716402d1c2da9c8bbc/.agents/skills/test-model-to-print/references/scoring.md), server code and fixtures. Only the skill configuration received the combined fit, load, design lesson and failure guidance from issues #16 through #19. The comparison excludes #7.

- **Setup checks.** A private copy of the same Windows pilot (`e04ebaa`) selected the revised source and verified client access to the maker instructions and all three references against that revision. Availability alone cannot show which lesson influenced a decision. Each isolated client had ordinary scripting, shared FDM guidance, automatic approval review and one modeling server. Lab exposed 26 tools and Model to Print seven. The evaluator stayed outside the client.
- **Matched environment.** Both runs used `gpt-6.3-astra` at medium effort, Codex CLI `0.180.0-alpha.5.1`, Blender 5.3.1, Lab 1.0.3 and Studio 02.09.02.65. Live geometry, selection, millimeter units, project notes and resolved profiles matched. The setup used P3C, a 0.4 mm nozzle, textured PEI, Arachne and 0.20 mm Standard. Preflight checked scripting and worker isolation and verified both filaments in each configuration.
- **Timing limitation.** The frozen pilot allowed concurrent sessions. Each worker had its own Studio queue and scripts could invoke Studio directly. There was no host-wide serialization. On repeat, server slices overlapped between the two PLA natural runs and between the PETG natural skill run and the PETG control without the skill. No server slice intervals overlapped in the baseline. Contention could not be separated from elapsed time. The small sample, variation in the two configurations without the skill and simultaneous guidance changes preclude a general speed or causal claim.

These are automated session and artifact checks. No print was sent. Desktop appearance, maker acceptance, first-print fit, retention and load capacity remain untested.
