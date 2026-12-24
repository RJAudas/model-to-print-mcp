# Reproducible examples

Use the [setup shell](../docs/windows.md) in the checkout. The fixture builder runs only in a fresh background process and refuses to replace files.

```powershell
New-Item -ItemType Directory -Force "$local/demo" | Out-Null
blender.exe -b --factory-startup --offline-mode --disable-autoexec --python-exit-code 1 --python examples/prepare_demo.py -- "$local/demo/clean.blend"
blender.exe -b --factory-startup --offline-mode --disable-autoexec --python-exit-code 1 --python examples/prepare_demo.py -- "$local/demo/blocked.blend" blocked
blender.exe --disable-autoexec --online-mode "$local/demo/clean.blend"
```

Start the MCP bridge in the dedicated Blender window. In Codex, open the trusted demo project. Try these prompts separately.

## Existing parts

> Inspect SlideDemo. Check only Bracket and export it to bracket-test if valid.

Expect one 20 × 12 × 4 mm part. Base, Lid and Lid stop must stay out. With Studio configured, open `bracket-test/bracket-test.3mf` as a project. Confirm **Global → Quality → Wall generator** shows **Arachne**.

> Check Lid and Base. Move Lid along +X through 16 mm at 1 mm steps against Base and Lid stop. Export the pair only if the whole test passes.

The first blocked sample is 4 mm. In Blender move Lid stop out of the path, then ask for fresh checks with the same participants before export.

## Generated slide

> In SlideDemo create a 36 mm rail and a 10 mm carriage with a horizontal gap of 0.25 mm per side. Check them. Move the carriage 16 mm along +X in 1 mm steps against the rail. Export both parts to clean-slide if valid.

Expect 17 clear samples. The rail is 36 × 16 × 6 mm and the carriage is 10 × 14 × 6.5 mm in Blender. The open ends allow removal. The exported print copies stand on end at 16 × 6 × 36 mm and 14 × 6.5 × 10 mm. Open `clean-slide/clean-slide.3mf` as a project when available. Preserve the poses and [check the Arachne walls](../docs/print-orientation.md) before a fit test.

## Obstructed slide

Stop the bridge and close the clean example. Open `blocked.blend` using the same test profile and restart the bridge. It contains a 1 mm cube named Stop at X = 18–19, Y = 5–6 and Z = 3.5–4.5 mm.

> Inspect the blocked demo. Generate the same 36 mm rail and 10 mm carriage. Check them. Sample 16 mm along +X in 1 mm steps with both the rail and Stop fixed. Try to export to blocked-slide.

The carriage begins at X = 5–15 mm. Each position from 4 through 13 mm gives 1 mm³ of overlap with Stop. The endpoints clear. Positions 3 and 14 only touch. No export should appear.

Each run needs a fresh collection and output folder. To reset, close the example without saving changes and reopen the untouched disposable file. Stop the bridge after testing.
