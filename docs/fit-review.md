# Review a sliding fit

> Show me a section through the slide. I want to scrub through the travel and see how far the carriage can move sideways or lift. Can I slide it off and put it back? Wait for me to review the design before slicing.

Use the [live project and mesh check](tools.md#check-and-sample) for the intended assembly. Set `review_required=true` when the maker requests approval before slicing. Use the existing job, moving part and every fixed obstacle, including stops outside the export. Start at the assembled pose.

## Request the checks together

Add `fit_review` to **one** `sample_linear_motion` call. For the reference 36 mm rail with a 10 mm carriage and a known horizontal gap of 0.25 mm per side, use the generator's full travel and these options. Supply the job and participant IDs from the checked pair.

```json
{
  "axis": "X",
  "reverse_mm": 5,
  "travel_mm": 21,
  "step_mm": 1,
  "fit_review": {"nominal_gap_mm": 0.25}
}
```

The 27 regular travel samples keep the carriage fully engaged. Removal samples from 0 to −16 mm take its trailing edge past the left end by 1 mm. Insertion traverses the same rigid positions in reverse. The two paths can encounter different **first** blocked samples. The 16 additional positions and three sets of 20 play probes bring the total to 103 comparisons against one rail. The shared limit is 512 comparisons across all fixed parts.

For an existing assembly, `fit_review={}` leaves nominal clearance unspecified. It uses the same evaluated world geometry as the motion check. No generator, new script or additional viewer install is required.

| Option | Meaning |
| --- | --- |
| `nominal_gap_mm` | Known design allowance per side. Omit when unknown. It never changes the geometry or probe results. |
| `exit_side` | `reverse` by default, or `forward` along the signed travel axis. Removal continues to 1 mm beyond all fixed bounds, up to 10,000 mm. |
| `exit_step_mm` | Defaults to `step_mm`. Both paths include zero and the separated endpoint, even for a partial step. |
| `lift_axis` | Positive world Z by default, or Y for travel along Z. Choose an axis perpendicular to travel. The remaining axis is tested in both directions. |
| `probe_limit_mm`, `probe_step_mm` | Each play probe starts independently at rest and samples to 1 mm in 0.05 mm steps by default. |
| `section_mm` | World coordinate on the unsigned travel axis. Defaults to the midpoint of the mover's extent. Choose a plane through both mating parts. |

## Read the evidence

Link the returned `fit_review.page` in the chat. The maker opens this local HTML file and can switch between travel, removal and insertion, then drag or use the arrow keys to select a measured position. The projection moves the checked triangles against the fixed parts. Read the per-obstacle intersection volumes for that position. The dimensioned section stays at rest. Its spans measure the actual plane cut, which can differ from a part's overall dimensions.

- **Nominal clearance** comes from the request. A per-side allowance does not predict total play.
- **Measured play** reports the last consecutive clear sample and the first overlap in each direction. The space between them is unresolved. Expected sideways or lift contact limits the measured range. Reaching the probe limit without overlap leaves the actual limit unknown. A blocked or uncertain starting pose gives no usable play measurement.
- **Sampled motion** uses the existing 0.0001 mm³ overlap threshold per obstacle. The top-level travel samples and first blockage describe the original sweep. Check `fit_review.removal` and `fit_review.insertion` separately. An obstruction on either path, or any inconclusive comparison, prevents a pass. Repeat the original sweep, exit side and exit step after a change, including after reconnecting. The exit extent follows the new bounds.
- **Physical behavior** remains untested. Clear samples can include contact or miss an obstruction between samples. Check friction, retention, printed play and repeated use separately.

## Approve or request a change

Present the exact project, Blender PID, scene, parts and latest passing revision alongside the link. The maker can reply “I approve the slide you just showed me” or “Give the carriage a little less sideways play and show me again.” The page can prepare a reply with the revision included. Only a reply in the original conversation communicates the decision.

Match either reply to the displayed job, revision, target, mover and obstacles. Resolve ambiguous references before acting. Use only the latest approved revision for [export](tools.md#design-review). On a change request, withhold export, confirm the same assembly before editing, repeat the required checks and present a fresh review. A failed check has no approval option. Historical pages cannot establish that a design is current.

The page is an offline snapshot in private state. It includes geometry, names and the local project path. Protect it like the source and remove old copies when finished. The server never opens the page. A missing motion snapshot, the [preview size limit](tools.md#inspect-the-original-check), an ambiguous or empty section, or a write failure can leave `page` null. Report unavailable evidence and hold the requested review. A page failure does not change the measured verdict.
