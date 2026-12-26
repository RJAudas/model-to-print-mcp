# Independent Blender sessions

Two chats can work on different projects using the same server configuration. For example, one asks for a 36 mm rail in `A.blend` and the other asks for a 42 mm rail in `B.blend`. Both can use the same scene and object names. Each session reserves its Blender process and saved file on first inspection, including while waiting for review.

## Configure a trusted project directory once

Use the [Windows setup](windows.md) with the pinned Lab v1.0.3 executable and checkout, a private state directory shared by your sessions, and a local output root. Add these entries to the server environment and omit `BLENDER_MCP_PORT` for automatic ports.

```toml
MODEL_TO_PRINT_PROJECTS = 'C:\demo\projects'
BLENDER_EXE = 'C:\Program Files\Blender Foundation\Blender 5.3\blender.exe'
BLENDER_LAB_ADDON = 'C:\demo\lab\addon'
```

Put trusted saved copies directly in that folder. Use ordinary local files without links or junctions. Keep unrelated files, concurrent external writers and untrusted projects out. Follow the [Lab security limits](../SECURITY.md). Its unauthenticated Python bridge is powerful even on loopback. Only use this in a trusted environment. Stop older server versions before upgrading.

- `inspect_scene(project="A.blend")` prefers a participating live instance, including its unsaved edits. If there is no match it can open the named file in a dedicated background Blender with a temporary factory profile, auto-execution disabled and online access enabled for Lab. The operating system assigns a free loopback port at bind time.
- `inspect_scene()` uses a single live target or, with no live targets, a single saved project. When several targets match, use the offered project names, scene names or process IDs to resolve the choice. Check the returned Blender version, PID, file and scene before changing anything. A busy match, unreachable configured bridge or conflicting scene never triggers a fallback to disk.
- Each chat stays on its chosen instance. The one exception is a new independent design after inspecting an unsaved scene. When `file` is empty, `inspect_scene(new_design_from=target_id)` reserves a fresh blank metric file in a private background instance and releases the original. Use the returned target ID. The original stays open and unsaved. This requires the Blender executable and Lab add-on above. Any temporary file left after shutdown contains only the blank starting scene.
- Use unique export folders under a shared output root. Jobs, evidence and approvals stay in their originating session. Recovery copies use unique names under `recovery` in private state. The motion journal stays with the project and scene across sessions.
- Dedicated instances close with the session. Export before closing. **In-memory edits in a dedicated instance are temporary.** The source stays unchanged and the recovery copy is from before creation. To keep editing in Blender, connect a live project instead.

## Connect existing work

The original single-bridge configuration still works without the project directory. With a project directory, an explicitly configured `BLENDER_MCP_PORT` also participates in discovery. Only point it at a trusted, running bridge.

For multiple live windows the maker can start each trusted Blender project with the bundled [host script](../src/model_to_print_mcp/blender/host.py) using Blender's `--python` option after the file argument. Use the same private `MODEL_TO_PRINT_STATE` and `BLENDER_LAB_ADDON` in that process, enable online access for Lab and leave the ordinary add-on listener off. The script registers its temporary port in `instances` under private state. It leaves preferences alone. Close that Blender process when finished. Closing a chat releases its reservation and leaves maker-owned Blender processes running.

Discovery only knows about participating bridges. **An unregistered window's unsaved edits are invisible.** Connect it before requesting that project. The server never scans ports or uses window focus.

## Recover after a change

A changed file, scene, instance or lost bridge stops the operation. Inspect the intended project again, repeat its checks and renew any requested approval. If the saved project changed under a dedicated background instance, start a fresh session to load the new file. After a lost write response, inspect the model, recovery directory and exports before deciding what to do. Never automatically repeat the write.

Cooperating servers on the same local account use OS locks in `~/.model-to-print-leases` across state directories and ports. An exited client loses its locks. Blender holds a separate lock through an executing command. An abandoned lock file alone cannot reserve a project. Leave those files in place. This coordination cannot exclude manual edits or unrelated software.

## Background engineering regression

Use the [background integration environment](testing.md#background-integration-checks) with a new private run folder. Run `uv run --locked python tests/instances.py "$run/instances"`. The production server routes two identical Print Bench copies, creates different rails and checks separate STL batches. The runner tries a competing file claim and replaces a disposable process on its original port. The stale write must fail while the other export succeeds. No Studio or desktop interaction is required. Fresh-session acceptance and maker observations of focus changes remain separate.
