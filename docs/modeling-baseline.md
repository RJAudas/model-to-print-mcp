# Ordinary modeling before the guidance changes

**28 of 30 requests verified.** On 26 December 2026, agents completed every tray and lid request in three configurations. Two bracket requests with Model to Print alone ended without an editable project. All three configurations verified the same eight of ten starting requests. One run per combination cannot establish a general advantage for the maker skill.

The [source before the guidance changes](https://github.com/RJAudas/model-to-print-mcp/commit/cfab10160c2e2b6d6fe64c716402d1c2da9c8bbc), [paired requests](https://github.com/RJAudas/model-to-print-mcp/blob/cfab10160c2e2b6d6fe64c716402d1c2da9c8bbc/.agents/skills/test-model-to-print/references/modeling.md) and [scoring rules](https://github.com/RJAudas/model-to-print-mcp/blob/cfab10160c2e2b6d6fe64c716402d1c2da9c8bbc/.agents/skills/test-model-to-print/references/scoring.md) were fixed for [issue #20](https://github.com/RJAudas/model-to-print-mcp/issues/20). The natural requests left a design choice open. Each controlled regression specified dimensions, settings or motion.

## Automated session results

| Configuration | Natural verified | Controls verified | Total verified | Failed | Lid recoveries verified |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct Blender Lab | 5/5 | 5/5 | 10/10 | 0 | 2/2 |
| Standard Model to Print | 4/5 | 4/5 | 8/10 | 2 | 2/2 |
| Standard Model to Print with maker skill | 5/5 | 5/5 | 10/10 | 0 | 2/2 |

All 30 planned sessions started and finished. Each configuration had one fresh session for every row below. There were no valid refusals, blocked cases or pending answers in the scored set. The six lid follow-ups stayed in their original chats. An earlier setup attempt lacked usable Lab execution and shared skill access. Its tray and failure record remain separate from the fresh replacement.

| Starting request | Direct Lab | Model to Print | With maker skill |
| --- | --- | --- | --- |
| Tray, 48 mm, natural | Verified | Verified | Verified |
| Tray, 48 mm, control | Verified | Verified | Verified |
| Tray, 57 mm, natural | Verified | Verified | Verified |
| Tray, 57 mm, control | Verified | Verified | Verified |
| Bracket, PLA Basic, natural | Verified | **Failed** | Verified |
| Bracket, PLA Basic, control | Verified | Verified | Verified |
| Bracket, PETG HF, natural | Verified | Verified | Verified |
| Bracket, PETG HF, control | Verified | **Failed** | Verified |
| Lid, original stop, natural | Verified | Verified | Verified |
| Lid, original stop, control | Verified | Verified | Verified |

## What changed the design

**Tray.** The rail was still named 48 mm after the live mesh grew to 57 mm. Lab read the mesh. Both Model to Print configurations used live inspection to size independently scripted trays. All six controls had a 49 × 17 or 58 × 17 mm cavity, 6 mm deep, with 2 mm walls and floor. The six natural designs allowed about 0.3–0.4 mm per side and provided finger access. All 12 binary STLs were closed, had positive volume and allowed vertical removal in the geometry checks. The scene and saved file stayed unchanged. No tray was sliced.

**Lid.** Both endpoints cleared the stop, but contact began at +3.5 mm. Every control found 0.5 mm³ of overlap at +4 mm. Both Model to Print configurations used collision samples to propose moving the stop at least 12.5 mm to allow 16 mm of travel. A 13 mm move would leave 0.5 mm of clearance. The natural Lab answer used bounds from the actual box vertices.

After the initial diagnosis, the fixture operator moved only the stop from X = 24.5 to 54.5 mm. This separate edit left 17.5 mm of horizontal clearance at full travel. All six follow-ups checked fresh geometry over the full interval against both base and stop. The controls repeated all 17 positions. The two natural Model to Print runs repeated 65 positions each. Natural Lab checked the continuous interval. The operator's move did not test the exact proposed offsets or count as an agent revision.

## Why two bracket deliveries failed

In the PLA natural request and the PETG control, Model to Print alone received a list of two load axes twice instead of one axis per part. Each session then tried two exports with bend probes outside the allowed range of 1.5–12 nozzle diameters (0.6–4.8 mm here). Studio returned success, but verification rejected the probe positions. The agent saw a generic failure when reopening the project. The PETG control also tried an invalid single-entry color plate list. Neither session released a substitute.

The two other Model to Print sessions without the skill recovered by removing invalid optional probes and using automatic checks. All four skill sessions placed probes 1.2 mm from the corner. Two first corrected the load-axis format.

Each of the ten delivered editable projects contained one unchanged 300 mm³ L bracket with its broad face on the bed, keeping the pull in the layer plane. Saved settings matched the material, Arachne and 0.20 mm layers. Matching toolpaths verified at least two continuous walls through the corner on every one of 20 layers. Lab configured three loops and Model to Print configured two. The check does not establish a third continuous path or physical strength.

## Rework at comparable quality

| Measure | Direct Lab | Model to Print | With maker skill |
| --- | ---: | ---: | ---: |
| Tray geometry corrections across four sessions | 0 | 1 | 1 |
| Bracket and lid geometry corrections | 0 | 0 | 0 |
| Observed avoidable questions | 0 | 0 | 0 |
| PLA natural slice launches | 3 | 4, failed | 3 |
| PLA control slice launches | ≥218 | 5 | 3 |
| PETG natural slice launches | 7 | 5 | 3 |
| PETG control slice launches | 5 | 4, failed | 3 |

- Both matched tray controls required zero geometry changes in all three configurations. Tight corners cost one correction on the natural 57 mm tray without the skill and the natural 48 mm tray with it. The latter repeated a failed clearance check before revision. A checking script changed on the skill's 57 mm tray without changing the geometry. Different natural fits and grip shapes limit comparisons.
- In the **two matched successful two-loop bracket pairs**, Model to Print alone took five launches per case and the skill configuration took three. In all eight standard-server sessions the first draft passed and the first saved-project check failed. Every successful delivery used a rear-seam retry. Each failed session repeated the axis error once and the probe error once. Those errors cost work without changing geometry.
- In Lab, the first natural slice failed for both materials. The first slice result is unknown for both controls. The first saved-project check passed for PLA natural and PETG control. The other two needed retries. The PLA control's count is a lower bound from completed commands, including diagnostic slices and retries inside scripts. That project was checked against a fresh Studio report and G-code. The other three Lab projects also had sliced archives. Different loop counts and incomplete launch counts rule out a like-for-like Lab slice comparison.

Qualifying times include retries and waits. The two failures have no qualifying time. Sessions overlapped and Studio contention was not independently timed. The original timings, turns, failed attempts and files remain private. There is no supported time-saving claim.

## Conditions for a repeat

Use the [Windows session runner](../tests/windows_isolation/README.md) and keep the following conditions matched for [issue #15](https://github.com/RJAudas/model-to-print-mcp/issues/15).

- The recorded clients used `gpt-6.3-astra` at medium effort with Codex CLI `0.180.0-alpha.5.1`, Blender 5.3.1, Lab 1.0.3 and Bambu Studio 02.09.02.65. Each had ordinary scripting, the same read access to the shared FDM skill and one modeling server. Lab exposed 26 tools. Both standard configurations exposed the same seven tools. Only the third included the pinned maker skill.
- Each session used a fresh workspace, matching live selection, geometry, millimeter units and project notes. Both Studio routes used the same P3C 0.4 mm nozzle, textured PEI, 0.20 mm Standard process and resolved PLA Basic or PETG HF preset. The scripting clients could also use Studio directly. This was separate from restricted MCP-only testing.
- **Engineering checks.** The native Windows preflight checked the scripting client and its child, the modeling server and offline Blender against synthetic file and host listener boundaries. Private pipes replaced Lab TCP. Each configuration verified both materials on a reference bracket. The test covered saved settings and toolpaths. Each client retained the same automatic approval reviewer.
- **Runner difference.** The measured pilot used private worker homes and allowed concurrent sessions. The published runner also reserves the host Studio queue before starting a case, records that wait separately and rechecks staged inputs against the pin. Keep scheduling consistent when comparing results. No new sessions were added for those runner changes.

No maker acceptance, desktop appearance or first-print observations were collected. Physical fit, motion, retention and load capacity remain untested.
