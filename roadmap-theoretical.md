# Model to Print — theoretical roadmap

**Status — ideas for reference only.** The maker wants to design real parts and learn from the agents doing that work. The rankings below preserve an earlier discussion. They carry no commitment, schedule or authority to create issues.

The goal is to help a maker get from an idea to a working physical part with fewer attempts, less wasted material and less technical intervention.

**What counts as feedback?** An agent should be able to name the task it worked on, point to something that happened and explain exactly which step a change would have made easier or which result it would have improved. An idea's presence here supplies no evidence. Leave it out of task feedback unless the work itself supports it. A task can yield no recommendations.

## Where the original discussion saw value

The order, value and effort estimates are hypotheses. The examples below illustrate possibilities. For current capabilities, see the [tool reference](docs/tools.md).

| Rank | Opportunity | What the maker might gain | Value | Effort |
| ---: | --- | --- | --- | --- |
| 1 | Design decisions and failure recovery | Fewer attempts to get a working design while keeping the requested fit | Very high | Medium to high |
| 2 | Printer calibration and fit history | A starting clearance informed by parts the maker has printed | Very high | Medium |
| 3 | Reusable mechanical features | Less custom work for common functional parts | Very high | High |
| 4 | Interactive review and revisions | A way to inspect a design and change just what matters | Very high | Medium |
| 5 | Print time, material and cost comparisons | A choice among acceptable ways to print the same part | High | Medium |
| 6 | Designing around physical objects | A fitted part from measurements the maker can supply | Very high | High |
| 7 | Mechanical analysis | Earlier discovery of clearance, motion and assembly problems | High | High |
| 8 | More CAD and slicer integrations | Access to the same checks in more of the maker's existing workflows | High | High |

## How these ideas could help

### 1. Use a failed check to choose the next change

Consider a drawer runner. A collision with a stop, a thin joint at the base of a jaw and a broken first-layer wall can all prevent a successful handoff. Each calls for a different response.

| Finding | Possible response | What to preserve or recheck |
| --- | --- | --- |
| The stop blocks travel | Use the first blocked position to locate the interference and propose a dimensional change. | Keep the stop's purpose and repeat the full travel check. |
| A jaw has too little material at its base | Widen the joint on the free side if there is room. | Preserve the mating face and check the surrounding space. |
| A wall stops at a bend on layer one | Inspect the seam and first-layer settings before changing the shape. | Keep the specified clearance and trace both walls in the new slice. |
| A bridge crosses too much open space | Compare a different pose, local reinforcement or one extra wall on the affected part. | Recheck the original span, other parts, time and material. |
| The carriage has excessive sideways play | Identify which opposing faces control play and adjust those faces. | Recheck insertion, removal and running travel. |
| The preferred orientation has a narrow footprint | Compare other bed faces and the space needed for a brim. | Explain the effect on loaded joints and mating surfaces. |

The opportunity is to connect existing [design guidance](skills/model-to-print/SKILL.md), [bridge assessment](docs/bridge-assessment.md) and [local reinforcement](docs/local-modifier.md) with a clear account of what changed and what the next check established.

### 2. Learn from parts the maker actually prints

Before committing to a large enclosure, a maker could print short sections of its sliding lid at several clearances. The samples would reproduce the mating faces, print direction and relevant process settings. The maker might report that the first binds, the second slides smoothly and the third rattles.

A useful record would connect the chosen sample to the printer, nozzle, filament, process, section and intended fit. Future designs with similar conditions could start from that observation. Other useful observations might include hole size, first-layer expansion and bridge sag. A modeled gap, a successful slice and a maker's report of physical fit answer different questions.

### 3. Reuse mechanical features across designs

A single electronics enclosure could use a fitted pocket, a lid, four mounting posts, a USB opening and wall mounts. Each feature could carry the dimensions and checks that make it useful in other designs.

| Feature family | Decisions worth reusing |
| --- | --- |
| Pockets, inserts, lids and sliding guides | Which faces locate the part, where clearance belongs and how it enters |
| Mounting holes, bosses and threaded inserts | Fastener dimensions, edge distance, surrounding material and tool access |
| Clips, catches and snap fits | Engagement, release and room for movement |
| Hinges, pivots, threads and twist locks | Axis, motion, stops and assembly order |
| Ribs, gussets and reinforced joints | Load direction, available space and print orientation |

### 4. Make revisions easy to inspect

The existing [sliding fit review](docs/fit-review.md) suggests a broader review experience. A maker could rotate or separate parts, inspect a dimensioned section, scrub through motion, see problem areas and compare versions side by side.

> Move the mounting holes inward 3 mm and give me another 10 mm of internal height.

A useful comparison would show where the holes moved, how much space remains around them and which other dimensions stayed fixed. The maker could review the design before slicing. A later view could add the print pose, checked paths, time and material estimates.

### 5. Compare acceptable print options

A maker might prefer the fastest acceptable print or spend more time reinforcing a loaded area. Compare candidates against the same requirements and show print time, filament, cost, support use and verified wall paths. Explain which settings changed and where the extra material goes. A higher wall count alone gives no load rating.

### 6. Design around an object the maker owns

For a wall holder for a remote control, the agent could use an existing mesh, a measured sketch, caliper readings, a photo with a known scale or a scan. It could identify which measurements are still missing, such as the depth of a protrusion or the area needed to reach a button. A small fit sample could let the maker check the result before printing the full holder.

### 7. Extend mechanical checks

The discussion favored minimum clearance, minimum wall thickness and rotational collision checks first. Those could expose a tight guide, a thin enclosure wall or a hinge that strikes a nearby feature. Combined rotation and translation could cover screw and twist-lock motion. Assembly order, accumulated tolerances and structural analysis were longer-term ideas. Strength claims would still need suitable material data and physical evidence.

### 8. Reach more modeling and printing workflows

A native CAD experiment could explore whether a dimensioned change preserves the relationships between features. Additional slicer integrations could reuse the geometry checks while verifying the paths each slicer actually produces. The [architecture notes](docs/architecture.md) describe where those responsibilities might sit.

## Original sequencing and allocation

The discussion grouped the ideas into three possible stages. Real design work may change the order or make an idea unnecessary.

1. **Improve the existing workflow.** Compare designs at equal quality, revisit the drawer runner, simplify review and revision, connect diagnosis to recovery and complete release checks.
2. **Improve first-print fit.** Explore representative fit samples, calibration history, maker-reported results, clearance and wall thickness.
3. **Broaden the range of projects.** Start with enclosures and lids, fitted organizers and holders, then mounts and brackets. Consider more complex mechanisms and CAD integration after those examples.

The initial thought experiment allocated 30% of effort to design and recovery, 25% to calibration and physical feedback, 20% to reusable features, 15% to review and 10% to print optimization and analysis. These figures were discussion aids only.

## How to recognize value

| Evidence | Useful questions |
| --- | --- |
| Design and handoff records | How long did a verified handoff take? How many geometry revisions, slice attempts and avoidable maker interventions did it require? |
| Recovery and reuse | Which failures did the agent resolve? Which earlier observation changed a decision on this task? |
| Maker observations | Did the first full-size print work for its intended use? How many physical attempts and how much material did it take, including samples? |

Compare like-for-like outcomes at the same acceptance standard. Count a correct refusal separately from a completed handoff. Leave physical outcomes unknown until the maker reports them. The [testing guide](docs/testing.md) describes the evidence available from engineering checks and automated sessions.
