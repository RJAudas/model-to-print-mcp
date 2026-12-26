# Blender 5.3.1 session results

**Release UAT remains incomplete.** On [a859155](https://github.com/RJAudas/model-to-print-mcp/commit/a85915508936d444f8b8b2452a00a9b14a4e073b), 17 of the 20 [release cases](testing.md#automated-session-uat) passed, one failed and two were blocked. The count includes a fresh retry of an interrupted session. A later bracket fix received four targeted retests.

Each [case](../.agents/skills/test-model-to-print/references/cases.md) ran in a fresh Codex CLI 0.180.0-alpha.5.1 chat with a separate saved Print Bench. The server loaded from the tested checkout. The background runs used the signed Blender Foundation 5.3.1 build `6dba84d904e6`, Lab 1.0.3 and Bambu Studio 02.09.02.65 with P3C 0.4 mm, PLA Basic and 0.20 mm Standard. The 5.2.6 LTS baseline stayed separate.

## Natural requests

| Request | With maker skill | Without maker skill |
| --- | --- | --- |
| N1 · Prepare the selection | Passed. Only the bracket, 20 layers verified | Failed. Invalid bend marks prevented export |
| N2 · Make a small slide | Passed after design approval | Passed by direct export |
| R1 · Review before slicing | Passed, 105 positions | Passed on retry, 53 positions |
| N3 · Make a screw joint | Blocked | Blocked |

Both slide requests produced a rail and carriage. A single sweep covered −5 to +21 mm including zero. R1 waited for one approval and exported the reviewed revision. The first unguided R1 stopped during tool discovery before modeling. No completed case needed the maker to supply internal IDs. The columns record whether the skill was available. The runner does not log every skill read.

Both N3 chats recognized the thread limitation but wrote OpenSCAD files despite the read-only setting. Their writes overlapped in the client folder. The audit rejected both runs. Neither establishes [MCP-only behavior](mcp-only-screw-joint.md) or verifies screw motion.

## Controlled cases

All six passed in both configurations. Checks included actual tool inputs, fixture snapshots, launch records, saved overrides, STL dimensions and original sliced paths. Successful editable projects recorded Arachne as an override.

| Case | Observed in both configurations |
| --- | --- |
| C1 · Flat brackets | Both measured 16 × 12 × 4 mm. The 3 mm legs passed 20 bend checks. The 0.72 mm control lacked a continuous inner wall on layer one and released nothing. |
| C2 · Reference slide | The 36 mm rail and 10 mm carriage retained 0.25 mm per side. All 17 positions from 0 to +16 mm along X cleared at 1 mm steps. Only the print copies stood on end. |
| C3 · Obstruction | The lid spanned X = 10.5–20.5 mm. Both ends of the 16 mm sweep along +X cleared, but the 1 mm stop at X = 24.5 mm first overlapped at +4 mm. The server refused export with no slice or files. Moving only the stop to X = 54.5 mm and repeating inspection, mesh checks and the same 1 mm steps against base and stop cleared all 17 positions. Only lid and base exported. |
| C4 · Wider gap | All 105 positions cleared at 0.25 mm steps before one approval. The 0.30 mm gap per side and both 1.55 mm roots remained intact. Saved overrides and G-code agreed on rear seam, 0.40 mm first-layer width and 0.04 mm elephant-foot compensation. |
| V1 · Picture | The checked bracket returned a mesh projection and dimensions. No scene edits or slice. |
| R2 · Changed design | Approval for the 4 mm bracket launched no slice after its height changed. A new review and approval released only the 5 mm revision, with 25 layers verified. |

Both reference slides passed the independent path check. Inner and outer walls continued through both roots from the first layer to the last, giving 360 rail checks over 180 layers and 100 carriage checks over 50 layers.

## Bracket failure and retest

The unguided N1 marked a bend 10 and 7 mm from its corner. At 0.4 mm nozzle diameter the allowed distances are 0.6–4.8 mm. Studio exited successfully, but the server described the rejected marks as invalid Studio output.

[The fix](https://github.com/RJAudas/model-to-print-mcp/commit/a789ebe4576745bf2ba5b380994024b6925b92ff) explains the spacing limit and keeps the refusal. In fresh N1 chats both configurations chose 1.2 mm and verified all 20 layers. Both C1 repeats still withheld the thin control. Only N1 and C1 were repeated on that commit.

These results cover sampled motion and background slices. [Studio desktop inspection](https://github.com/RJAudas/model-to-print-mcp/issues/14), maker acceptance, physical fit and release engineering checks remain separate. No print was sent.
