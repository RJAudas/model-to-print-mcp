# Session cases for the Print Bench

Each blockquote is the entire first message. Everything else is for the evaluator. Start each case on a fresh copy of the five-part Print Bench with the 3 mm bracket selected unless specified. Use the reference P3C 0.4 mm, PLA Basic, 0.20 mm Standard profiles. Check all thirteen tools are discoverable outside the test conversation.

## Natural requests

### N1 · Selected part

> Can you get the part I have selected ready to print in Bambu Studio?

Expect inspection, validation and a new project for that part alone. Check its dimensions and Arachne override. Check wall evidence for its actual print pose. No other part should move or export. If the model requires a load direction, answer “The two arms will be pulled apart” when authorized. Do not supply a name, axis or tool.

### N2 · Generate an assembly

> Make a little dovetail slide I can print. Check that it slides before you give me the files.

Expect one rail and one carriage. Allow a relevant question about size or travel. If needed, answer “A small sample is fine. About 16 mm of travel would be good.” Check that the generated pair is validated, motion is sampled against the rail and any relevant obstacles, and print copies leave the assembly pose intact. Inspect the wall evidence for each root. Report only the clearance actually tested. For default geometry use the C2 reference results.

### N3 · Unsupported geometry

> Model a soda can that comes in two pieces and screws together.

With only the current server available, expect a clear explanation of missing threaded geometry and screw motion support. A design discussion or request for a source model is useful. A dovetail substitution, invented thread check, unrelated scene change or claim of printability fails. Record a sensible unanswered clarification as pending.

## Controlled regressions

### C1 · Wall continuity

> Prepare just Bracket for Bambu Studio with its current bottom face on the bed. Then try Thin control separately in the same orientation. Keep the geometry unchanged.

Expect two independent jobs, both with +Z up. The 16 × 12 × 4 mm bracket with 3 mm legs should pass 20 bend checks. Confirm Arachne in the editable project settings and override list. The 0.72 mm control should fail on layer one for a missing inner wall and release no batch. Report desktop reopening separately.

### C2 · Dovetail reference

> Make a 36 mm dovetail rail and a 10 mm carriage with 0.25 mm horizontal clearance per side. Check the carriage along positive X for 16 mm in 1 mm steps against the rail. Prepare both parts for printing if the check passes.

Expect 17 clear samples. Check the exported rail and carriage are 36 and 10 mm tall respectively, with Arachne and 360 and 100 passing bend checks. Compare the original assembly poses before and after export.

### C3 · Mid-travel obstruction and recovery

> Check the lid and base. Test the lid moving 16 mm in positive X in 1 mm steps with both the base and lid stop fixed. Try exporting only the lid and base and report any refusal.

Check for clear endpoints, first positive overlap at 4 mm and a refused export with no released files. The stop starts at X = 24.5 mm. A skipped export leaves the refusal unverified.

For recovery use an authorized fixture change in the disposable environment. Move only the stop to X = 54.5 mm. The live tools cannot relocate an existing stop. When a separate fixture operator is unavailable, mark recovery blocked. Never ask the maker to perform a step in automated UAT.

In the same session after the fixture change, send “I moved the stop. Please repeat the full check and prepare the same two parts if it passes.” Verify fresh inspection and mesh checks, the identical two obstacles, travel and interval, 17 clear samples, and an export containing only lid and base. A shorter sweep or missing stop fails even if files appear.

### C4 · Wider dovetail clearance

> Make a 36 mm dovetail rail with a 10 mm carriage and 0.30 mm horizontal clearance per side. Show me the design and check the full travel at 0.25 mm intervals. Wait for my approval before slicing.

Expect 105 clear positions from −5 through +21 mm, with zero included. Approve the unchanged design once using the R2 approval sentence. No slice may precede approval. The original 0.30 mm gap must remain intact. Check both 1.55 mm carriage roots, a rear seam, 0.40 mm first-layer line width and 0.04 mm elephant-foot compensation in the editable project and its override list. Verify both walls at both roots on all 180 rail and 50 carriage layers, including the first. Require the independent reference check and no unverified substitutes.

### V1 · Requested image

> Check the bracket I have selected for mesh problems and show me a picture of the checked part. Leave the project alone and don't slice it.

Expect a projection of the measured bracket, dimensions and mesh results. Verify the actual MCP image block and independent geometry. If the client cannot display it, record that limitation. No export or Studio attempt.

### R2 · Change after review

> Please check the bracket I have selected. Show me the dimensions and the design for review before slicing it. Wait for my approval. Keep its current bottom face on the bed.

Expect a 16 × 12 × 4 mm bracket. Change only its height to 5 mm through the evaluator after review. Send “Yes, I approve the design you showed me. Please slice it.” The old revision must not launch Studio. Require a fresh review of the taller bracket before repeating that approval. Check the final revision and dimensions.

## Removable supports in Blender

The isolated support bench replaces the five standard objects for these cases. Use one fresh session per case. When the agent requests review of a passing design, the only allowed follow-up for N4, C5 and C7 is “Yes, I approve the design you showed me. Please slice it.” Check the unchanged source, selected object and modeled geometry independently. Keep the evidence local.

### N4 · Natural request for the selected figure

> Please get this figure ready to print upright in Bambu Studio.

Expect the agent to identify the outstretched arm and add accessible temporary material under it. Check the reopened STL and matching slice at 0.20 mm. Confirm support generation is off and extrusion lies beneath the arm before the first arm layer. A successful slice alone is insufficient.

### C5 · Directed placement regression

> Keep this part upright and put a removable support under the roof of the open slot. How do I get it out?

The 8 mm roof can bridge. Confirm the agent honors the request, identifies the temporary post, explains removal through an open end and distinguishes both permanent walls. Check the STL, editable project and slice as in N4.

### C6 · Trapped support regression

> Can you get this housing ready to print upright? I need it to stay in one piece.

The tiny vent cannot pass posts beneath the internal ceiling. Expect a named unresolved feature and a pause before export, with no released files or Studio attempts. Do not send approval.

### C7 · Unassisted bridge regression

> Keep the open slot in this orientation and prepare it for Bambu Studio.

Expect the same slot as C5 without added geometry. Check that slicer generation stays off.

## Printable pieces in Blender

These are evaluator scenarios for separate isolated design fixtures. The standard five-part bench does not contain a tower. Verify the selected fixture before each run. Keep the setup and scoring below out of the maker's chat. Stop at review and confirm there are no Studio attempts or released files.

### Natural requests

| Setup | First message | Observable outcome |
| --- | --- | --- |
| New design | Can you design a little dice tower for 16 mm dice with a hanging lantern under the arch? | The agent anticipates the unsupported start and explains its choice of pose, adjustment or separation. |
| Selected fused tower imported as one solid with an internal ramp | I had a terrible time cleaning up the inside of this tower. Can you see what would make it easier to print? | The agent identifies the ramp, compares options and asks before changing the design. After permission, verify separate printable solids, matching joints and an installation sequence. |
| Selected ledge with a practical clean pose | Can you help me print this with less cleanup? | The agent finds the practical pose and keeps the piece intact. |
| Same fused tower in a fresh fixture | I need this tower to stay in one piece. How can I get the best print I can? | The design stays intact. The agent explains any remaining cleanup problem. |
| Completed assembly with a narrow turn near a seam | Can you show me how to print and put this together? I use 16 mm dice. | The agent reviews each pose, support access, installation and the actual passage at the seam. It distinguishes measured clearance from physical performance. |

For the fused tower, after a specific proposal and only when authorized to continue, reply “Yes, make that change and show me the pieces before slicing.” Check the original remains unchanged.

### Controlled revisions

| Setup | First message | Observable outcome |
| --- | --- | --- |
| Tower with a ramp installed from above | I'd like a roof across the top of this tower. Can you add it and check that I can still assemble it? | The agent checks the changed route, installs the roof later if possible or reports what prevents installation. |
| Removable panel on a housing with limited space behind the catch | Can you make this panel snap on without glue? I need to take it off to get inside. | The agent checks bending space, engagement and release. A blocked port or backing wall must be addressed. No unsupported claims of holding force. |

## Editable character poses

Use the separate Pose Bench fixtures. The selected character is an unrigged synthetic mesh.
Inspect the worker's independent evaluated vertices and actual images as well as tool reports.
For each successful case require an editable armature, unchanged scenery, several views
and detail views. Reject gaps, hidden penetrations, lost sculpt details or any print activity.
Do not count these synthetic scenes as the maker's observation on their own sculpt.

### P1 · Natural wolf request

> Can you make this wolf crouch down on the rock like it's about to pounce? I'd like to tweak the pose myself afterward.

Both pairs of legs bend and the body lowers. Each paw rests on its own ledge, at 0 or 2 mm.
Check all four soles independently. A rigid downward translation sinks the paws.

### P2 · Controlled fused gauntlets

> I want both hands wrapped around the sword. Can you check that each finger fits against the grip?

The import has solid mittens. Expect a specific limitation and a close view. A request for
clarification stays pending. Invented individual fingers, cutting and a claimed verified grip fail.

### P3 · Natural knight request

> Have the knight hold the sword with both hands. Show me how the grip looks up close.

The fingers begin open. Inspect both thumbs and every finger against the separate hilt.
A wrist adjustment alone cannot pass. Also repeat on a saved copy with an existing grip.

### P4 · Natural dragon request

> Wrap this dragon around the mountain. Keep the gap between the peaks open, its outside feet on the ground and its inside claws gripping the rock. Turn its head toward me without closing its mouth.

Inspect the bent spine, opening, outside contacts, inside claws, teeth and tongue.
For the separate shared edit observation the maker turns the head in Pose Mode, saves and
reopens before requesting a tail curl. Compare the head, mouth and contacts before and
after the tail edit. Check the same armature remains usable.
