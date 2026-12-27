# Pose an imported character in Blender

> Can you make this wolf crouch down on the rock like it's about to pounce? I'd like to tweak the pose myself afterward.

The agent fits a skeleton to the wolf, lowers its body, bends the legs and checks all four paws against the actual rock. The maker can select the armature in Blender, enter Pose Mode, turn a bone and save the scene. The agent can pick up from that saved pose. Leave the sculpt and rock separate for review.

Use a [live Blender project](blender-sessions.md) for this handoff. A dedicated background instance discards unsaved edits on exit. Start with a saved metric file at scale 0.001 and local, single-user mesh data. Create the armature in Object Mode. Inspection and subsequent pose moves also work in Pose Mode. The tools save a recovery copy before an edit and leave the project file under the maker's control.

## Locate the joints

Call `inspect_scene` for the target and mesh IDs. Pass the character meshes as `model_ids` and any scenery as `prop_ids` to `inspect_pose`. Pick the smallest set of views that resolves the anatomy. The default front, right and top views share world XYZ coordinates in millimeters. The character is blue and props are gold. Each image records its center, width, right vector and up vector in the response.

The agent identifies parts from the shapes. For example, a section across the legs can reveal four separate contours. Request `sections` with entries like `{"axis":"Z","at_mm":8}`. Each plane returns up to 32 contours per mesh, largest first, with a bounding center and size. Compare adjacent sections and check which contour belongs to which leg. Fur, overlapping shells and separate details may each produce more contours.

Send candidate chains as `guides` to see their paths without changing the scene. With uncertain anatomy, label the alternatives and show a close view before asking the maker. If the joints are clear, continue.

## Bind once

For example, the same paths can be used as `guides` for inspection and `chains` for `rig_model`. These illustrative coordinates describe one leg attached to the body.

```json
[
  {"name":"body","joints_mm":[[-15,0,22],[12,0,22]]},
  {"name":"front","parent":"body","joints_mm":[[14,-5,22],[11,-5,12],[14,-5,3.5],[16,-5,3.5]]}
]
```

The leg has controls `front`, `front.2` and `front.3`. Include all the character's chains in parent order before binding. Positions can differ from a parent's tip, as when several fingers connect to a palm. The rig uses an Armature modifier and vertex groups. Vertices follow nearby bone segments and blend near their joints. Check the result at a small bend before making larger edits.

Use `bindings` for rigid details. Each entry names a `model_id` and `bone` and optionally a `region` with `low_mm` and `high_mm` in the original world pose. Without a box the entire part follows the bone. The last matching binding wins. Keep a paw pad together when the ankle bends. Pin an open jaw, teeth and tongue to the head for a head turn. The tool refuses to replace an existing armature. It cannot separate fused fingers or recover missing geometry.

Use `contacts` such as `{"bone":"front.3","prop_id":"160"}` for each actual contact. To protect an opening, use `keep_clear` boxes spanning its required volume in world coordinates. The rig stores the contact objects by reference and the boxes in the scene. Inspection can include additional checks for that call.

## Adjust the current pose

Send `pose_model` the current `target_id`, `rig_id`, `pose_revision` and ordered `moves`. The following example lowers the body, folds the leg and levels the paw. Include corresponding adjustments for the other legs.

```json
[
  {"bone":"body","shift_mm":[0,0,-4]},
  {"bone":"front.2","tip_mm":[14,-5,3.5],"chain_length":2,"bend_toward_mm":[11,-5,12]},
  {"bone":"front.3","tip_mm":[16,-5,3.5]}
]
```

| Intent | Move and evidence |
| --- | --- |
| Reach a target | Set the tip position and how many bones to rotate, counting upward from that bone. For two bones, give a point on the desired side of the bend. Check `remaining_mm` for unreachable goals. |
| Curl a digit | Give a world `axis` and signed `degrees`. With `until_contact`, name the affected control with a saved prop contact. The rotation predicts contact over that sweep. Recheck the deformed skin. |
| Preserve another edit | Move only the relevant chain. Inspect again on a stale revision. After reopening use fresh IDs from `inspect_scene` and pass one bound mesh to `inspect_pose` to recover the controls and saved checks. |

The tools make static pose changes. Multiple requests build on the current pose. A request that fails during a move restores the original bone transforms. If a bridge response is lost, inspect the scene and recovery copies before deciding what to do.

## Check the result

Use `inspect_pose` after every adjustment. The report checks each named weighted patch for proximity and tests the character against the listed props and reserved boxes. A patch includes triangles with at least two vertices weighted at least halfway to the named bone. The default contact threshold is 0.01 mm. It accounts for numerical error and does not authorize penetration. A nearby point alone cannot establish a grip. Check the thumb, fingers and both hands, and inspect the visual result.

A null `verified` means no explicit fit target was checked. Use `on_model_mm`, `on_prop_mm` or `crossing_face_mm` as `focus_mm` and choose a small `span_mm` to frame the problem. Change the view if the contact is hidden. Review several whole views as well. The images come from the evaluated surfaces and keep the original mesh detail even when the print preview is too large.

Correct gaps and intersections locally, then recheck all contacts and openings. Report failures, open surfaces with uncertain containment, missing evidence and any distortion. Checks cover the specified geometry. Self-contact and the quality of sculpted details still require visual judgment. Pose review creates no print job and makes no claim about slicing or physical fit.
