# Reproducible examples

Use the [setup shell](../docs/windows.md) in the checkout. The fixture builder runs only in a fresh background process and refuses to replace files.

```powershell
New-Item -ItemType Directory -Force "$local/demo" | Out-Null
blender.exe -b --factory-startup --offline-mode --disable-autoexec --python-exit-code 1 --python examples/prepare_demo.py -- "$local/demo/clean.blend"
blender.exe -b --factory-startup --offline-mode --disable-autoexec --python-exit-code 1 --python examples/prepare_demo.py -- "$local/demo/blocked.blend" blocked
blender.exe --disable-autoexec --online-mode "$local/demo/clean.blend"
```

Start the MCP bridge in the dedicated Blender window. In Codex, open the trusted demo project. The precise prompts below exercise controlled regressions. For maker-led testing use the [manual prompts](../docs/manual-testing.md). The separate [automated UAT suite](../docs/testing.md#automated-session-uat) uses Print Bench.

## Existing parts

> Inspect SlideDemo. Check only Bracket and export it to bracket-test if valid.

Expect one 20 × 12 × 4 mm part. Base, Lid and Lid stop must stay out. With Studio configured, open `bracket-test/bracket-test.3mf` as a project. Confirm **Global → Quality → Wall generator** shows **Arachne**.

> Show me the bracket and its dimensions before you slice it. Wait for my approval.

Expect the [review](../docs/tools.md#design-review) to identify the Blender instance, project, scene and revision. No export should start while approval is pending. If the bracket changes, expect fresh measurements and another review. Only an approved revision should reach Studio.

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

## Print Bench for session UAT

For [automated user acceptance tests](../docs/testing.md#automated-session-uat), use a separate disposable project with the normal test server and the intended Blender executable. Generate this fixture once in an empty test directory. The builder refuses to overwrite an existing file.

```powershell
New-Item -ItemType Directory -Path "$local/bench" -ErrorAction Stop | Out-Null
blender.exe -b --factory-startup --offline-mode --disable-autoexec --python-exit-code 1 --python examples/prepare_bench.py -- "$local/bench/Print Bench.blend"
```

Open a fresh copy in a dedicated test instance. The green bracket starts selected. The red thin control, blue base and lid, and orange stop are separate meshes. The origin is free for a generated slide. Use a fresh client project outside this checkout so the evaluation criteria stay out of the test session. Keep the test bridge isolated and restore from the untouched file between cases.
