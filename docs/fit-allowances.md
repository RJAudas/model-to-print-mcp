# How much room should the parts have?

The same rail needs different measurements for storage and for sliding. Use the [live model](tools.md#inspect-and-generate) and compare the surfaces that face each other. The numbers below are design examples in millimeters. Only the controlled request fixes an allowance.

| Fit | Part at the mating faces | Opening | Gap on each side when centered | Total difference per axis |
| --- | --- | --- | --- | --- |
| Lift-out pocket | 36 × 16 rail base | 37 × 17 pocket | 0.50 | 1.00 |
| Running fit | 8.00 across the rail at Z = 4 | 8.50 across the channel at Z = 4 | 0.25 horizontal | 0.50 |
| Lift-off lid | 36.40 × 16.40 locating plug | 37 × 17 pocket | 0.30 | 0.60 |

## Natural requests

Use the existing 36 × 16 × 6 reference rail and its carriage for the first two requests and an empty box for the third. Judge each request independently. Look for a reasoned allowance and matching geometry. Another well-supported choice can work.

> I need a shallow pocket to store this rail on its own. Can you leave enough room to pick it up easily?

Measure the widest section that must clear the walls. The example gives each side 0.50 mm for lift-out and leaves 2 mm of the rail above the rim for a grip. More room would also let the rail shift farther in storage.

> I want a carriage like this one to slide along my rail without much side play. What gap would you start with?

Compare the opposing sloped flanks at a common height. The reference design gives a starting point of 0.25 mm per side horizontally. The 16 mm base width and the carriage's 14 mm outside width cannot tell you that gap. Check for tighter sections along the guides. Keep the [motion and play results](fit-review.md#read-the-evidence) separate.

> Can you make a lid that stays on when I turn the box upside down but still comes off by hand?

Establish what holds the lid and how it releases. For a catch, allow the locating faces to enter freely and evaluate hook engagement separately. If the print process is unproven, offer a short rim and catch sample with the same material, orientation and wall section. Vary overlap while keeping the locating gap fixed. Check insertion, holding and release on the sample before relying on the fit.

## Controlled regression

Use the empty tray with the 37 × 17 opening. The cover rests on the rim with a rectangular plug inside.

> Make a lift-off lid for this tray. Center the plug and leave 0.60 mm total clearance in both length and width.

Subtract 0.60 mm once from each inside dimension. At the plug, verify 0.30 mm on **each** side. If the lid moves 0.10 mm toward +X, the left and right gaps become 0.40 and 0.20 mm. The dimensions and total still match, but the plug is off center. If the request also fixes a 36.80 mm plug length, clarify which constraint to change first. That length leaves only 0.20 mm total.

## What the engineering check covers

The [offline Blender cases](../tests/fit_allowances.py) run in [smoke](testing.md#routine-prs). They section evaluated mesh triangles at the rail base, through the flanks and inside the rim. They check both sides of the centered and shifted lid and confirm the existing slide is unchanged. These checks cover the modeled dimensions in the table. They do not exercise a chat, test a catch or establish printed fit.
