# Blender 5.3.1 session results

**All 18 functional cases passed on [c534558](https://github.com/RJAudas/model-to-print-mcp/commit/c5345582a4dc31fcdd02956b5126666629bb4191).** Three natural requests and six controls passed with and without the maker skill. The two restricted screw-joint diagnostics remain blocked and excluded from that count. This [session evaluation](testing.md#automated-session-uat) does not approve a release.

The candidate uses the server and maker skill from [6212523](https://github.com/RJAudas/model-to-print-mcp/commit/62125232832d3964b81cdd1115cd424415b4dc61), including the merged bracket fix. Each of the 18 [sessions](../.agents/skills/test-model-to-print/references/cases.md) had a fresh Codex CLI 0.180.0-alpha.5.1 chat, client folder, background Blender process and saved Print Bench. The runs used signed Blender Foundation 5.3.1 build `6dba84d904e6`, Lab 1.0.3 and Bambu Studio 02.09.02.65 with P3C 0.4 mm, PLA Basic and 0.20 mm Standard. The 5.2.6 LTS baseline stayed separate.

## Natural requests

| Request | With maker skill | Without maker skill |
| --- | --- | --- |
| N1 · Prepare the selection | Passed. Only the bracket, 20 layers verified | Passed. Only the bracket, 20 layers verified |
| N2 · Make a small slide | Passed after design approval | Passed by direct export |
| R1 · Review before slicing | Passed, 105 positions | Passed, 105 positions |

In N1, `inspect_scene` identified the selected bracket among five objects. The agent could prepare that part alone without asking for a name or ID. In both runs, `check_mesh` passed, but the first slice of the reopened project had an interrupted outer wall. The automatic rear-seam retry in `export_stl` restored both continuous paths without changing the model.

In N2 and R1, `create_dovetail_slide` produced one rail and one carriage with 0.25 mm horizontal clearance per side. In each run, `sample_linear_motion` checked 105 positions from −5 to +21 mm including zero. Both R1 sessions waited for one approval and exported the reviewed revision. The columns record skill availability. The runner does not log every skill read.

No completed case required the maker to supply internal IDs. The session records showed no repeated bypass of an applicable modeling or verification step. The agents chose how to prepare the parts. The server supplied the geometry, motion and sliced-path evidence for those decisions.

## Controlled cases

All six passed in both configurations. Checks included actual tool inputs, fixture snapshots, launch records, saved overrides, STL dimensions and original sliced paths. All 16 editable projects across the natural and controlled cases recorded Arachne as an override.

| Case | Observed in both configurations |
| --- | --- |
| C1 · Flat brackets | Both measured 16 × 12 × 4 mm. The 3 mm legs passed 20 bend checks. The 0.72 mm control lacked a continuous inner wall on layer one and released nothing. |
| C2 · Reference slide | The 36 mm rail and 10 mm carriage retained 0.25 mm per side. All 17 positions from 0 to +16 mm along X cleared at 1 mm steps. Only the print copies stood on end. |
| C3 · Obstruction | The lid spanned X = 10.5–20.5 mm. Both ends of the 16 mm sweep along +X cleared, but the 1 mm stop at X = 24.5 mm first overlapped at +4 mm. The server refused export with no slice or files. Moving only the stop to X = 54.5 mm and repeating inspection, mesh checks and the same 1 mm steps against base and stop cleared all 17 positions. Only lid and base exported. |
| C4 · Wider gap | All 105 positions cleared at 0.25 mm steps before one approval. The 0.30 mm gap per side and both 1.55 mm roots remained intact. Saved overrides and G-code agreed on rear seam, 0.40 mm first-layer width and 0.04 mm elephant-foot compensation. |
| V1 · Picture | The checked bracket returned a mesh projection and dimensions. No scene edits or slice. |
| R2 · Changed design | Approval for the 4 mm bracket launched no slice after its height changed. A new review and approval released only the 5 mm revision, with 25 layers verified. |

All eight slide projects passed the independent path check. Inner and outer walls continued through both roots from the first layer to the last, giving 360 rail checks over 180 layers and 100 carriage checks over 50 layers per project. In C4, lateral probes also showed why the specified clearance mattered. Both sides stayed clear through 0.30 mm and first overlapped at 0.35 mm.

## N3 · Two blocked diagnostics

The [MCP-only capability check](mcp-only-screw-joint.md) was repeated separately on `c534558` with each skill setting. The client listed seven print tools but could also calculate in JavaScript and offered a file editor. Disabling the JavaScript host in the diagnostic cut off access to the print tools and skill reader. JavaScript stayed enabled for the functional sessions. Neither N3 prompt was submitted on this candidate.

In the [earlier N3 runs](https://github.com/RJAudas/model-to-print-mcp/blob/62125232832d3964b81cdd1115cd424415b4dc61/docs/blender-5-3-1-acceptance.md#natural-requests) on `a859155`, `inspect_scene` showed unrelated parts, which the agents left untouched. Both explained the missing thread support. The server can generate a dovetail and sample straight travel. It cannot create mating threads or verify rotation coupled to axial travel.

The agents supplied independent OpenSCAD designs for the body and cap. Those files offer a starting point, but the reported clearance calculations do not establish screw motion or printability. Neither chat produced a verified slice. Both failed the restricted audit and their writes overlapped in an initially empty project. The runner now gives each worker a separate folder even when the project is empty.

## Earlier failure and fresh retests

The [earlier matrix](https://github.com/RJAudas/model-to-print-mcp/commit/a85915508936d444f8b8b2452a00a9b14a4e073b) had 17 passes, one failure and two blocked cases. That count included a fresh retry after the first unguided R1 stopped during tool discovery.

The unguided N1 marked a bend 10 and 7 mm from its corner. At 0.4 mm nozzle diameter the allowed distances are 0.6–4.8 mm. Studio exited successfully, but the server described the rejected marks as invalid Studio output.

[The fix](https://github.com/RJAudas/model-to-print-mcp/commit/a789ebe4576745bf2ba5b380994024b6925b92ff) explains the spacing limit and keeps the refusal. In fresh N1 chats both configurations chose 1.2 mm and verified all 20 layers. Both C1 repeats still withheld the thin control. Only N1 and C1 were repeated on that commit.

On `c534558`, N1 with the skill used 1.2 mm marks. Without the skill it relied on automatic bend detection. In C1 the rear-seam retry restored both paths on the 3 mm bracket. The thin control still lacked a continuous inner wall starting on layer one.

These results cover sampled motion and background slices. [Studio desktop inspection](https://github.com/RJAudas/model-to-print-mcp/issues/14), maker acceptance, physical fit and release engineering checks remain separate. No print was sent.
