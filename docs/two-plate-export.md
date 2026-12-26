# One editable project with two named color plates

Use `export_stl` with `color_plates` to print groups of parts in two colors of the same
configured filament. For example, a drawer runner can have a blue rail and two red shoes.
Check the parts together and complete any required motion and review before exporting.

```json
{
  "job_id": "0123456789abcdef0123456789abcdef",
  "folder": "Runner",
  "color_plates": [
    {"name": "Blue rail", "color": "#003399", "parts": [{"part_id": "42", "wall_loops": 6}]},
    {"name": "Red shoes", "color": "#CC0000", "parts": [{"part_id": "7"}, {"part_id": "3"}]}
  ]
}
```

Use the actual job and part IDs. Assign every export ID exactly once. Each plate needs a
distinct name of 1–64 characters without outer whitespace, a distinct RGB color and at
least one part. Order sets the plate and filament slot numbers. Both slots use the
configured filament profile on the same nozzle. A part can request 2–100 wall loops,
at least the configured count. Other process settings come from the normal export.
For several colors on one part, use [face colors](face-colors.md). Keep a separate
master for multiple materials or a custom layout.

Omit `color_plates` for the usual export. An explicit color request requires Studio.
The [orientation and bend options](print-orientation.md#verify-load-bearing-bends)
still use part IDs and local print coordinates. Studio arranges each plate while keeping
the chosen bed faces. The exporter preserves Studio's positioned models and thumbnails,
then reopens the editable project with arrangement disabled. Both plates must pass
together. A failed export releases no new folder and leaves earlier handoffs intact.

The [standard handoff](tools.md#studio-handoff) includes the plate names, slots and
overrides. In `scene-index.json`, `color_plates` maps each part ID to a plate and
`critical_bends` keeps the original marks by STL name for reuse with the wall checker.
The same fields appear under `studio_project`. Read the per-part results in
`wall-evidence.json`. The saved colors do not confirm the filament loaded in a printer.

For a split reference dovetail, the calibrated process settings and normal wall checks
still apply. The additional fixed-cut check needs the rail and carriage together on
plate 1, so `reference_cross_check` is false for a split pair.

## Engineering comparison

With the [background Studio test environment](testing.md#background-integration-checks)
and a new private folder, run `uv run --locked python tests/two_plate_export.py "$run/colors"`.
The comparison uses two different brackets and their own independent single-plate exports.
It checks every layer's ordered wall paths and marked bends against the raw Studio output,
then tests a thin section on each plate and compares the earlier handoff hashes.
