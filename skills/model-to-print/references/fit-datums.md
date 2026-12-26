# Fit v1 · Which faces locate the guide?

For a straight slide under side load, start from the actual faces that guide the tongue. Locate both faces in assembly coordinates before applying the requested clearance. Check what else must pass through the opening. Centering on the overall width can offset the guide, and copying one narrow section can block a wider shoulder.

**Geometry check.** In this synthetic plan view the tongue moves 0 to +2 mm along X. Its 10 mm guide runs from X = 4 to 24 and its 16 mm foot from X = 0 to 4. The foot reaches X = 6. The running faces span Y = −3 to 7 mm, so their center is 2 mm off the foot center.

| Entry condition | Fit v1 decision | Y limits before clearance (mm) |
| --- | --- | --- |
| Mouth at X = 7 | Follow the guide faces | −3 to 7 |
| Mouth at X = 5 | Recess the mouth for the foot | −8 to 8 |

Keep the narrow guides beyond the foot's reach, for example from X = 8 to 20. If the full foot must cross those guides, resolve the conflict before drawing.

**Assumptions.** Flat in XY, Bambu Lab P3C, 0.4 mm nozzle, PLA Basic, 0.20 mm Standard, Arachne. No slice or physical trial for this example.

**Next check.** Confirm the live section and sample the requested travel against every obstacle. Clear samples leave printed play, entry friction and retention unverified.
