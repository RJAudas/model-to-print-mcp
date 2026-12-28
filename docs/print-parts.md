# Printable Blender pieces

A ramp inside a tower can need more cleanup than a large exterior ledge. Check the whole design first. A different orientation may solve the problem without a seam. If separating the ramp helps, the maker should be able to tell where it goes, what holds it in place and whether dice will clear it.

Use the [live Blender setup](tools.md#live-blender-prerequisites) and `inspect_scene`. All positions are evaluated world millimeters. Use the actual live target, including changes since the last save. A mesh imported into Blender uses this workflow. [Standalone STL preparation](stl-input.md) stays separate.

## Inspect the feature

Call `analyze_print_features(target_id, part_ids, layer_mm=0.2)` on the intended solids. The result includes their fingerprints and six poses per part. A signed build axis points up. The suggested pose uses bed contact, steep area and section changes. Review load paths, stability and presentation faces before choosing it.

Each pose groups adjoining steep downward triangles. For each reported region, inspect the world bounds and the sampled point. A section half a layer below and above that point estimates support along both horizontal axes.

| Finding | What to check |
| --- | --- |
| Unsupported start | Can the feature grow from an existing layer after rotating or reshaping it? |
| Possible bridge | Check the distance between anchors against material and process limits. |
| One-sided or sloped overhang | Consider changing the slope, adding support or separating the feature. |
| Restricted access | Obstacles surround the sampled point in four lateral directions. Check other openings and how actual supports could come out. |

The tool reports a sample per region and counts omitted regions on complex models. A clear side ray may be too narrow for cleanup. No slice starts. Keep one piece when the overall outcomes are close or when the maker requires it.

## Removable supports

For example, ask for an upright figure ready to print. A horizontal arm may need posts even if the maker never mentions supports. Choose the intended pose before review. For an upright part with ID `17`, pass `build_axes={"17":"Z"}` to `check_mesh`. For an inspection without print preparation, set `mesh_only=true`.

The print check examines each steep downward region in the chosen pose, including those outside the short feature report. It samples the projected surface at up to 4 mm spacing and checks for anchors on both sides. `bridge_mm` defaults to a 10 mm span estimate. Adjust it to the material and process. Use `layer_mm` to match Studio (default 0.20 mm). For assemblies, the final poses and layer height come from `check_assembly`.

If a maker asks for support under an open slot, pass a world XYZ point on the underside of the roof, for example `support_points_mm={"17":[[12,3,12]]}`. That placement takes precedence even on a short bridge. The rest of the part still gets the automatic check.

Blender creates named temporary posts with narrow breakaway edges. The post and part stay separate for design checks and share one oriented STL. Review `review.supports` in removal order. Explain which end to reach through, how to release the narrow contacts and which way to slide the post out in Blender world axes. Keep both slot walls and the roof intact. Never include post IDs as separate export parts. Rechecking replaces unchanged temporary posts from the same session when their placement changes.

The check tries straight exits with clearance around the full post. It cannot establish grip, break force or a curved removal route. If no placement works, name the feature at the reported world coordinates and pause before export. Leave printability unresolved and offer an orientation or design change. Recheck the new design and obtain fresh approval.

For Blender jobs, Studio support generation stays off. No support painting is needed. The final plate report includes `support_paths` for modeled posts. Check each post's extrusion layers, plate XY and first overhang layer. A successful slice alone cannot establish coverage. The exported README lists the temporary posts. With face colors, they use the first mapped filament. Standalone STL preparation and the offline profile utility keep their separate defaults.

## Make the chosen pieces

For an existing model, describe the cut, seam, joint and assembly order before editing. After maker consent, call `make_print_parts` with `authorized=true` and `sources` mapping each input ID to its latest fingerprint. A changed mesh requires a fresh assessment. Choose an unused collection name. The tool saves a private recovery copy and creates new evaluated meshes in assembled positions. It leaves the original objects in place. Use the new IDs alone for their replacement parts.

- **Blanks** create named pieces. Supply a solid profile and optional arrays of profiles to add, then subtract. A profile is an XY outline without a repeated endpoint, extruded from zero to `depth_mm` along local Z, rotated by `rotation_deg` in XYZ order and translated by `origin_mm`.
- **Cuts** specify a source ID or name, a new name and a profile volume. The intersection becomes the insert and the rest remains the body. Keep the cutter within the intended contact region. Optional `trim_insert` profiles remove material from the insert for clearance.
- **Joints** refer to pieces by input ID or new name. Set the origin on the male mating face, the insertion axis into the socket, and a perpendicular side direction for width. Breadth spans the other transverse axis. Set the gap per side and allow for layer orientation, material and intended use.

| Kind | Alignment and retention |
| --- | --- |
| `peg` | A round pin uses width as diameter. Plan reachable glue faces for permanent attachment. |
| `seat` | A rectangular key enters a matching recess. The shoulder seats the part. Gravity only works when the intended use permits it. |
| `slide` | A straight key enters a channel with an end stop. Name a separate `keeper` that blocks withdrawal after installation. |
| `snap` | A flexible tab catches behind a lip on the side axis. Set the hook projection beyond the gap. For removal, extend the release port far enough to reach the outside. |

### Example of a new snap joint

This example illustrates the geometry contract. The dimensions are test inputs. Review the tab and material before using it for a print. Add the live `target_id` to this request.

```json
{
  "blanks": [
    {"name": "Base", "solid": {
      "outline_mm": [[-8,-8],[8,-8],[8,8],[-8,8]], "depth_mm": 10
    }},
    {"name": "Panel", "solid": {
      "outline_mm": [[-5,-5],[5,-5],[5,5],[-5,5]], "depth_mm": 2, "origin_mm": [0,0,10]
    }}
  ],
  "joints": [{
    "kind": "snap", "male": "Panel", "female": "Base",
    "origin_mm": [0,0,10], "axis": "-Z", "side": "X",
    "width_mm": 2, "breadth_mm": 3, "depth_mm": 8,
    "gap_mm": 0.2, "hook_mm": 0.7, "release_mm": 12
  }]
}
```

## Check assembly and function

Pass all returned `piece_ids` values to `check_mesh` together. Use the job ID in `check_assembly`. For the example, supply the Base ID as `base` and one step with the Panel ID as `part`, axis `-Z` and `step_mm` of 1. Include additional permanent obstacles in `fixed`. Choose `build_axes` by ID or review the resulting poses.

Each step starts outside the installed bounds and moves toward the seat on a signed world axis. A roof installed later cannot obstruct an earlier step. A fixed roof can. Check first obstructions, seated overlaps, socket gaps and the keeper’s effect on withdrawal. The limit is 512 pair comparisons, including flexible shapes. Spacing matters because samples can miss a narrow interference. Required [slide travel](fit-review.md) stays independent.

For a removable snap, the tool checks access along the release axis and samples withdrawal with the tab pressed. It keeps the root fixed, bends a temporary tab through the assumed motion, and checks the backing, lip and installed obstacles. Only the relaxed part prints. Physical fit, springback, holding force and durability need trials.

For hand or tool access, give the relevant step an `access` path. Use `passage` for the completed assembly. Both take `centers_mm` as a list of XYZ waypoints, a spherical `diameter_mm` and optional `step_mm`. Use the intended die envelope along the route, including turns, joints and seams. The minimum sampled radial margin describes geometric clearance. It cannot establish reliable rolls.

Resolve blocked or uncertain geometry before calling the design ready. Where a path was omitted, explain what remains unchecked. Rebuild changed joint geometry from revised sources. Recheck all affected parts and obtain [fresh approval](tools.md#design-review) for the latest revision. Only then call `export_stl` with that revision. The reviewed poses carry through to export. With Studio configured, this starts a slice.
