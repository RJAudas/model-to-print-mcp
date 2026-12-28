# Windows setup

**Checking an existing slice only?** Install Python 3.12 and uv, then run `uv sync --locked --python 3.12` in the checkout. Use the [example configuration](../examples/config.example.toml) with `enabled_tools = ["verify_slice"]` and only `MODEL_TO_PRINT_INPUT` in the environment section. Set it to a dedicated directory of [trusted inputs](tools.md#verify-an-existing-slice). You can skip the Blender, Lab and Studio setup below.

**Starting with an STL?** Install the same Python server and [configure Studio](#3-configure-the-demo-project). Enable [`prepare_stl`](stl-input.md) with input, output, state, Studio and profiles. Skip Blender and Lab.

For automated checks use the [background workers](testing.md#background-integration-checks). They load the pinned add-on in a disposable process and need no interactive profile. The desktop setup below is for connecting a maker's own project.

On Windows, automated Studio jobs and background workers run at reduced priority on private, noninteractive desktops. The launcher never switches the visible desktop. The per-user queue under `~/.model-to-print-queue` allows one automated Studio job across server processes, including all its slice attempts. A queued job waits up to 80 seconds before the 100-second slicing budget begins. Use a client timeout of at least 240 seconds for these jobs. If background startup fails, inspect the local logs and leave the check blocked. Never retry through the user interface.

Use a trusted, disposable project and a Blender test environment without sensitive data. The [Lab add-on](https://www.blender.org/lab/mcp-server/) runs Python in Blender. Only start its bridge for the time needed. Read [SECURITY.md](../SECURITY.md).

## 1. Prepare the two Python environments

Install Git, Python 3.12, uv, local Codex and Blender 5.2.6 LTS. Start PowerShell from a fresh checkout. The examples below assume Blender is available as `blender.exe`. Substitute its full path if necessary. Keep the Lab checkout and local state outside the print repository.

```powershell
$printRepo = (Get-Location).Path
$local = Join-Path (Split-Path $printRepo -Parent) 'print-demo-local'
New-Item -ItemType Directory -Path $local
uv sync --locked --python 3.12
git clone --depth 1 --branch v1.0.3 https://projects.blender.org/lab/blender_mcp.git "$local/lab"
if ((git -C "$local/lab" rev-parse HEAD) -ne '2cea8d566dde07fbac28a61d698909d69724e853') { throw "Unexpected Lab revision" }
uv venv --python 3.12 "$local/labenv"
uv pip install --python "$local/labenv/Scripts/python.exe" "$local/lab/mcp" "mcp==1.30.0"
```

The print server launches the Lab executable internally. Avoid registering a second general Blender server in this project. Keep stdout reserved for MCP messages.

## 2. Install the matching extension in a separate profile

In the same shell, set the following process-local variables. They keep the test configuration apart from normal preferences. They do not isolate the computer from Python execution.

```powershell
$env:BLENDER_USER_RESOURCES = "$local/profile"
$env:BLENDER_USER_CONFIG = "$local/profile/config"
$env:BLENDER_USER_SCRIPTS = "$local/profile/scripts"
$env:BLENDER_USER_EXTENSIONS = "$local/profile/extensions"
$env:TEMP = "$local/temp"
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Force $env:TEMP | Out-Null
blender.exe -b --factory-startup --offline-mode -c extension build --source-dir "$local/lab/addon/blender_mcp_addon" --output-filepath "$local/mcp-1.0.3.zip"
blender.exe -b --factory-startup --offline-mode -c extension install-file -r user_default --enable "$local/mcp-1.0.3.zip"
blender.exe -b --offline-mode --python-exit-code 1 --python-expr 'import bpy; p=bpy.context.preferences.addons["bl_ext.user_default.mcp"].preferences; p.use_autostart=False; p.use_log=False; p.port=49876; p.host="127.0.0.1"; bpy.ops.wm.save_userpref()'
```

Use PowerShell 7 for the quoted Python expression. Lab v1.0.3 otherwise defaults to automatic startup. The live add-on checks Blender’s online access setting even on loopback. The demo uses `--online-mode` only for that test process. Keep other Blender sessions separate.

## 3. Configure the demo project

For automatic Arachne projects, install Bambu Studio and resolve the matching system profiles in a new private directory. The tested defaults are a Bambu Lab P3C with a 0.4 mm nozzle, PLA Basic, textured PEI and 0.20 mm Standard. For a different setup use the script's `--machine`, `--process`, `--filament` and `--plate` options with matching installed names.

```powershell
$studio = 'C:\Program Files\Bambu Studio\bambu-studio.exe'
uv run --locked python examples/prepare_studio.py $studio "$local/studio-profiles"
```

Repeat into a new directory after a Studio profile change. This leaves installed presets alone. The print server uses a temporary Studio configuration for each batch. Omit both Studio variables for STL-only export from Blender. Setting just one blocks export.

Create `$local/demo`. Merge the [example configuration](../examples/config.example.toml) into its `.codex/config.toml` using absolute local paths. In a new project, use the example as the entire file. Preserve any other entries. Keep the real config private.

| Setting | Local value |
| --- | --- |
| `command` | `$printRepo/.venv/Scripts/model-to-print-mcp.exe` |
| `MODEL_TO_PRINT_INPUT` | Optional absolute local directory for existing files, such as `$local/trusted-slices`. |
| `BLENDER_LAB_EXE` | `$local/labenv/Scripts/blender-mcp.exe` |
| `BLENDER_MCP_PORT` | The add-on port, here `49876`. The child uses 127.0.0.1. |
| `MODEL_TO_PRINT_OUTPUT` | An absolute local folder for verified batches, such as `$local/exports`. |
| `MODEL_TO_PRINT_STATE` | A private writable directory for the journal, locks and recovery copies. Use the same path for this bridge across sessions. |
| `MODEL_TO_PRINT_STUDIO` | Absolute path to the trusted Studio executable used above. |
| `MODEL_TO_PRINT_PROFILES` | The local directory containing resolved machine, process and filament JSON files. |

Expand the variables yourself in TOML. Use single quotes around Windows paths. Trust only the demo folder you control. An optional skill installation consists of copying `skills/model-to-print` to `$local/demo/.agents/skills/model-to-print`. Open a new local Codex session there. Confirm the enabled tools listed in the [README](../README.md).

For everyday modeling use the standard executable in the example configuration. A local test launcher can restrict access to the Print Bench even when all eleven Blender tools are visible. That restriction depends on the launcher, not the release version. In a fresh session, check that inspection reports the intended file and scene. Switching window focus does not redirect it. To use one configuration for several projects, see [independent Blender sessions](blender-sessions.md).

## Updating an existing installation

For an installation of the former Blender Print MCP, keep the same output and state folders, saved scenes, Studio profiles and Blender Lab installation. Stop the old client session before switching. If the checkout moved, use a fresh virtual environment at the new path. Run `uv sync --locked --python 3.12` there.

| Item | Previous name | Current name |
| --- | --- | --- |
| Package and executable | `blender-print-mcp` | `model-to-print-mcp` |
| Python imports and module commands | `blender_print_mcp` | `model_to_print_mcp` |
| Codex MCP configuration and its environment section | `mcp_servers.blender_print` | `mcp_servers.model_to_print` |
| Workflow skill | `blender-print` | `model-to-print` |
| Print settings | `BLENDER_PRINT_*` | `MODEL_TO_PRINT_*` |

Update the command and both configuration headings together using [the example](../examples/config.example.toml). Replace the old skill copy and open a fresh session. Add `verify_slice` to the enabled list for existing files. For [printable pieces](print-parts.md), enable `analyze_print_features`, `make_print_parts` and `check_assembly`. The Blender-specific `BLENDER_LAB_EXE` and `BLENDER_MCP_PORT` settings are unchanged.

The server accepts the previous environment variable names for output, state, Studio and profiles. Conflicting values cause an error. If you used the previous default state folder, the server continues using it. If both default folders exist, select the active journal using `MODEL_TO_PRINT_STATE`. Keep failed motion checks attached to their original scene.

## 4. Run, stop and remove

Follow [the examples](../examples/README.md). In Blender preferences, open the MCP add-on settings and start the server manually. Verify the file and scene twice with `inspect_scene` before making changes.

Stop the bridge in the add-on settings, exit the demo session and close the test Blender window when finished. Close the shell to discard process-local variables. To uninstall, remove only this server entry and any demo skill copy. Disable the extension in the dedicated profile. Preserve user models, existing exports and recovery copies.

## Troubleshooting

- **No tools.** Check project trust, the print server executable, dependency lock and enabled list.
- **Bridge unreachable.** Lab starts on demand. Check the pinned Lab executable and add-on versions, online access, manual start, port and active instance. A changed Lab tool schema requires a matched pair and a new read-only probe. Verify that the bridge is actually responding. Do not expose the port to the network.
- **Stale or missing job.** Inspect again, choose the correct IDs and repeat all requested checks. Include all original stops. After an unknown write, inspect the scene and output before any further change.
- **Unsupported units.** Use a copy prepared at one Blender unit per millimeter. Changing the display label alone does not convert geometry.
- **Output collision.** Choose a fresh simple folder name. No overwrite switch exists.
- **Classic appears.** Open the returned 3MF as a complete project. Importing only the geometry leaves Studio's current process in effect. After a later CLI rewrite, [restore the overrides](print-orientation.md#preserve-overrides-on-desktop-reopen) on a separate copy.
