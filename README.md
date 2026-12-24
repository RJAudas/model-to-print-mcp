# Blender Print MCP

Inspect printable parts in an open Blender scene, build a dovetail slide, test linear travel and export verified print copies. The [Bambu Studio setup](docs/windows.md) produces an editable **Arachne 3MF** alongside one binary STL per part. This independent project exposes five tools to Codex through a local MCP server.

> In the open SlideDemo scene, create a 36 mm rail and a 10 mm carriage. Check both meshes and move the carriage 16 mm along +X in 1 mm steps against the rail. Export the two parts to a new folder named clean-run if every required check passes.

The clear example produces 17 samples and two STLs. In the blocked example, both endpoints clear but a 1 mm cube first overlaps the carriage at 4 mm. That job must produce **no STL files**.

## Try the local demo

1. Follow [Windows setup](docs/windows.md) to install the print server and the matching Blender Lab server and add-on. Read [the security limits](SECURITY.md) before starting the local bridge.
2. Run [the two examples](examples/README.md) in separate disposable scenes. Check the exported dimensions in your slicer.
3. For an existing model, select local mesh objects in a saved metric scene with one unit per millimeter. Ask Codex to inspect and check those parts before requesting an export. Include every obstacle when requesting a motion test.

| Tool | Purpose |
| --- | --- |
| `inspect_scene` | Return the file, scene, units, selection, names, IDs and dimensions. |
| `create_dovetail_slide` | Add one rail and carriage to a new collection after saving a recovery copy. |
| `check_mesh` | Check evaluated solids and start a job for the chosen parts. |
| `sample_linear_motion` | Check a moving part against the specified stationary parts and report the first overlap. |
| `export_stl` | Recheck the job, orient the print copies and release the verified files together. |

See [the contracts and limitations](docs/tools.md) and [testing guide](docs/testing.md). The optional [Codex skill](skills/blender-print/SKILL.md) explains the workflow. Validation is enforced by the server even when the skill is absent.

## Print orientation

Every export compares six bed faces for each existing or generated part. Tell the server the load direction when known. It looks for abrupt changes in contact between layers and checks individual roots on recognized straight profiles. The dovetail prints on end so each layer contains the jaws and their backing. Flipping the carriage onto its back removes the bridge but leaves a narrow joint between layers at each jaw. The assembly stays in place for travel checks.

Open the 3MF **as a project** in Bambu Studio. STL cannot store slicer settings. The configured server writes the desktop process overrides, reopens the file for a test slice and checks for Arachne on every plate. It compares each layer of each part with the actual toolpaths. Detected inside bends and explicitly marked turns require an uninterrupted outer wall and a separate continuous inner wall. A missing path blocks the batch. See [how to mark load-bearing bends and read coverage](docs/print-orientation.md#verify-load-bearing-bends).

## What passes mean

A mesh pass covers specific topology and volume tests. A motion pass covers overlap at the sampled positions. Neither establishes continuous clearance, retention, minimum wall thickness or physical fit. The example gap of 0.25 mm per side is a fixture setting. The server does no automatic repair and sends nothing to a printer.

The initial target is Windows 11 with Blender 5.2.6 LTS. See [compatibility and notices](NOTICE.md).
