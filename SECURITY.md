# Security and local data

The [official Blender Lab server](https://www.blender.org/lab/mcp-server/) can execute Python in Blender. Its local TCP listener has no client authentication in the tested revision. A program that can reach it can bypass every print rule. A separate Blender profile protects settings but provides no operating system isolation.

- Use a trusted isolated system or VM without sensitive files. Bind the add-on to 127.0.0.1, disable auto-start and code logging, and stop it after each session. Never publish, tunnel or forward the port.
- Install reviewed revisions. Only trust the demo project after reviewing its configuration. Expose only the five print tools. Do not register a generic Python tool alongside them.
- Use a trusted local Studio executable and machine, process and filament profiles. Keep the configuration and resolved profiles private. The server releases an editable 3MF without embedded print G-code and a separate `.gcode.3mf` containing the successful test slice. Protect both archives and the handoff records like the source. They can contain machine settings, model details and local metadata. Review the project and its machine settings before printing.
- Work on saved copies. Use private local directories for state and output. Keep one writer per instance and share the same state path between its sessions. Avoid network drives and writable shared folders.
- The wrapper sends bundled operations and encoded arguments. It returns local paths, selected names and measurements to the MCP client. Check the client’s data handling before opening a sensitive model.
- The state folder may contain full recovery copies and part names. Protect it like the source files. Do not put it in source control. After a timeout the operation may still be completing. Inspect before retrying.
- For a failed Studio invocation or invalid output, the server saves diagnostics in a unique directory under `studio-failures` in private state. These can include the raw report, standard output and error, process status, full resolved profiles and project settings. They may contain private paths. Keep them local and remove them when you finish troubleshooting. If saving fails, the export still stops and reports the original failure.

The Windows background launcher gives each owned CLI process a new, noninteractive desktop and a job that closes its descendants on exit. It never switches the input desktop. This limits accidental window interference. It cannot isolate arbitrary code from files or other resources available to the account. Keep general scripting out of restricted UAT. Use only trusted executable paths, the pinned Lab add-on and private test workspaces.

The test-only `MODEL_TO_PRINT_TRACE=1` option retains reports, sliced archives, original G-code, logs and hashes in private state. Keep it off in maker sessions. Test conversations can contain model previews even when no files are released. Protect these like the model and dispose of local test records when no longer needed.

If an unexpected write occurs, stop the bridge, preserve the recovery copy and review the destination. Report reproducible issues privately to the maintainer using synthetic inputs. Do not include local paths, credentials, unreleased designs or private logs in public reports.
