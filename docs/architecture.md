# How modeling and print preparation fit together

## Decision

Keep **one public MCP server** and give each application its own adapter. Both direct mesh editing and parametric CAD can produce dimensionally precise parts. The important difference is which information an edit must preserve.

For example, a 6 mm hole in a mesh may be a ring of vertices. A CAD part might define the same hole with a dimension, an axis and a constraint tying its center to another feature. Changing the diameter should respect those relationships. Once either design produces a print mesh, the same code can measure its bed contact and check continuous walls around its loaded bends.

## Target design

The diagram shows intended responsibilities. Existing STLs and Studio slices are supported today. Native CAD is planned.

```mermaid
flowchart TD
    client["MCP client"] --> server["Model to Print MCP"]
    server --> job["Job, dimensions, fit and required checks"]
    job --> mesh["Mesh editing in Blender"]
    job -.-> cad["Native CAD editing (future)"]
    mesh --> copy["Print copy in millimeters"]
    cad -.-> copy
    server --> files["Existing project and Studio slice"]
    server --> stl["Existing STL, units, dimensions and loads"]
    stl --> copy
    copy --> checks["Mesh checks and orientation"]
    checks --> slicer["Slicer adapter"]
    slicer --> paths["Layer and extrusion paths"]
    files --> paths
    paths --> walls["Wall continuity checks"]
    walls --> report["Job report and verified outputs"]
```

A single client connection can use several processes. Blender Lab can run beside Blender. Studio can run as a temporary command-line process. A future CAD adapter can use an existing MCP server or its own native runtime. Clients should see only the tools they can use with the configured integrations.

| Responsibility | Share across workflows | Keep with the integration |
| --- | --- | --- |
| Design intent | Units, nominal dimensions, clearances, loads, fit and acceptance criteria | Selection, native references and coordinate conversion |
| Modeling | Part roles, design parameters and expected results | Mesh edits, modifiers, constrained sketches, solid features, regeneration and undo |
| Assembly | Participants, travel, sample positions and failure thresholds | Collision queries and their tolerances in the active geometry engine |
| Print preparation | Printable mesh checks, pose comparison and critical bend locations | Evaluating modifiers, tessellating solids and preserving material assignments |
| Slicing and verification | Required wall paths, continuity rules and reporting | Presets, project formats, object labels, slicer invocation and toolpath parsing |

Keep the native design editable. At the print boundary, retain the source revision, part identity, units, assembly-to-print transform and critical regions alongside the mesh. For CAD also record the tessellation tolerance. Distinguish a check on the original solid from a measurement on its triangulation. An imported STL does not establish the original design constraints or assembly motion.

A change to a part or obstacle invalidates affected design checks. A pose change requires fresh placement and slicing checks. A seam or wall setting change requires a new slice and wall review. Preserve previous failures and their required checks through each transition.

## What exists today

- [The server](../src/model_to_print_mcp/server.py) starts without Lab. The eleven Blender tools share one live session and start the private [Lab connection](../src/model_to_print_mcp/lab.py) on demand. The [Blender code](../src/model_to_print_mcp/blender/core.py) performs scene edits, solid checks, collision queries and mesh export.
- [`verify_slice`](tools.md#verify-an-existing-slice) checks files under a configured input directory through the same wall verifier. It bypasses live session state and never launches a slicer.
- [`prepare_stl`](stl-input.md) applies the solid criteria to STL triangles without Blender and sends a private millimeter copy through the shared pose, Studio and wall checks. File preparation has no access to a live job.
- [Session policy](../src/model_to_print_mcp/validation/session.py) tracks jobs and motion requirements. It still uses Blender object IDs and scene fingerprints and calls Studio directly during export.
- [Feature analysis](../src/model_to_print_mcp/validation/features.py) reuses the bed comparison and section contours on a live snapshot before export. [Part construction](../src/model_to_print_mcp/blender/parts.py) keeps the source and records matching joint roles. [Installation checks](../src/model_to_print_mcp/blender/assembly.py) sample the ordered assembly independently of required slide travel.
- [Orientation](../src/model_to_print_mcp/validation/orientation.py) works on staged meshes. [Studio](../src/model_to_print_mcp/studio.py) builds and reopens projects. [The wall verifier](../src/model_to_print_mcp/validation/walls.py) reads a Studio project and matching slice. The [bend tests](../src/model_to_print_mcp/validation/bends.py) operate on contours and extrusion paths.
- The [offline commands](print-orientation.md) prepare process settings and check existing Studio slices without a live modeling application. The current MCP interface has no CAD adapter.

## Implementation order

1. **[Make print checks independently callable.](https://github.com/RJAudas/model-to-print-mcp/issues/11)** Expose the existing wall verifier through MCP for a trusted project and its matching slice. Start Lab only on demand. Test with Blender closed and Lab absent. Missing layers or a mismatched project must fail.
2. **[Accept print files directly.](https://github.com/RJAudas/model-to-print-mcp/issues/4)** Add a path for an existing mesh to enter validation, orientation and slicing. Keep the current live export checks intact. Require units and any known critical regions. Report which design checks are unavailable from the file.
3. **[Prove reuse with one CAD operation.](https://github.com/RJAudas/model-to-print-mcp/issues/3)** Build the same bracket with a dimensioned hole in each workflow. Change the hole diameter and verify the CAD constraints survive. Compare nominal dimensions within the declared mesh tolerance and run both print copies through the same slicer and wall checks.
4. **[Decide whether to split deployment.](https://github.com/RJAudas/model-to-print-mcp/issues/2)** A separate public server becomes useful if a team needs independent installation, credentials, access control, remote execution or a separate release cycle. A second modeling engine by itself only calls for another adapter. Keep one implementation of each shared check even if multiple servers eventually use it.

See the [prioritized backlog](https://github.com/RJAudas/model-to-print-mcp/issues/30) for the overall order and the [test guide](testing.md) for checks available now.
