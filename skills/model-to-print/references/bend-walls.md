# Bend v1 · Where can the walls turn?

For a flat L with a Y load on the X arm and the upright leg fixed, reserve a continuous strip of material along both legs through the elbow. Keep reliefs out of that strip where possible. A cut that pinches the turn can interrupt the inner wall even when the outside looks continuous.

**Geometry check.** In a synthetic XY section a square relief opens toward +X and +Y. Its corner at (0.72, 0.72) leaves only 0.72 mm to each outside edge at zero. Here the design calls for 3 mm legs.

| Constraint | Bend v1 decision | Inside corner (mm) | Outside corner (mm) |
| --- | --- | --- | --- |
| Relief movable | Shift the relief away from the turn | (3, 3) | (0, 0) |
| Relief fixed, outside free | Extend both outside edges | (0.72, 0.72) | (−2.28, −2.28) |

If both boundaries are fixed, flag the conflict. These dimensions illustrate the shape change only.

**Slice evidence.** The Model to Print study `docs/calibration-transfer.md` compared separate 16 × 12 × 4 mm L samples flat in XY. It used a Bambu Lab P3C, 0.4 mm nozzle, PLA Basic, textured PEI, 0.20 mm Standard, Studio 02.09.02.65 and Arachne. With a rear seam and stock first-layer settings, both walls crossed the 3 mm bend on all 20 layers. The 0.72 mm control lost the inner path on all 20. The aligned seam broke the 3 mm sample's outer path.

**Limits.** The load is assumed. Neither redesign was sliced or physically tested.

**Next check.** Confirm the envelope and trace distinct continuous outer and inner paths through the actual turn on every affected layer, including first and last. Leave strength for a physical trial.
