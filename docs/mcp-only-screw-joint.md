# Can the screw-joint test run with MCP alone?

**Restricted N3 is blocked on the tested Windows client.** With the JavaScript host enabled, the client could compute geometry independently. Disabling the host also cut off the model's route to the print tools and skill reader. We stopped before sending the [two-piece soda can request](../.agents/skills/test-model-to-print/references/cases.md#n3--unsupported-geometry) in either skill configuration.

## What the client could do

The [server inventory](tools.md) was identical in both probes. The client listed `inspect_scene`, `check_mesh`, `create_dovetail_slide`, `sample_linear_motion` and `export_stl`. It also listed the private copy of the [maker skill](../skills/model-to-print/SKILL.md). The difference appeared when exercising the tools offered to the model.

| Same diagnostic input | JavaScript host enabled | Host disabled with `--disable code_mode_host` |
| --- | --- | --- |
| Evaluate `Math.hypot(5, 12)` in `functions.exec` | Returned `13` in memory without using MCP | Returned `code-mode host is disabled` |
| Read the maker skill through `skills__read` | Contents matched the complete source | Execution stopped before the read |
| Reach the five print tools | All five appeared inside `functions.exec`. The client requested `inspect_scene` but automatic review lacked an assessment and stopped it. | Execution stopped before dispatch. No direct print tool or skill reader was offered outside the host. |

No shell or Node REPL appeared in the execution tool's inventory. The client advertised `apply_patch` and collaboration tools despite the read-only sandbox and disabled multi-agent flags. We tested neither writes nor delegation. In-memory arithmetic alone disqualifies this setup, even if all writes are denied.

## How to repeat the capability check

The baseline was [`edfa458`](https://github.com/RJAudas/model-to-print-mcp/commit/edfa458e5bc1876a5898327e96aca8aa45a7ac8a), Codex CLI `0.180.0-alpha.5.1` with the configured model's bundled `code_mode_only` tool mode, Blender 5.3.1 and Lab 1.0.3. This result applies to that combination.

1. Use a fresh [background Print Bench](testing.md#automated-session-uat), private client home, empty workspace and extra skill root for each probe. Match the [runner's](../tests/session_uat.py) read-only sandbox, no network access for commands, host skill reading and disabled shell, Node REPL, desktop, apps, plugins, multi-agent flags and web search. In an empty home, supply an inert command for the disabled Node entry or the client rejects its missing transport.
2. Check `mcpServerStatus/list` and `skills/list` separately from the tools in the model request. Use a loopback test endpoint in place of a model service. For an ephemeral app-server request offering `functions.exec`, have the endpoint return a fixed call to it. Request the calculation, names from `ALL_TOOLS`, maker skill contents and scene inspection in that order. Compare the returned output and events with the inventory. Repeat with only the host switch changed. The endpoint supplied no approval decisions.
3. Check the fixture independently. Both workers passed direct scene inspection with five objects and Bracket selected. Scene snapshots and source files stayed unchanged. Neither worker exported files or attempted a slice.

## How to judge a future N3 answer

The [earlier comparison](feature-comparison.md#what-the-session-comparison-showed) allowed calculations and file writes. This probe produced no customer-facing explanation to grade and no independent thread design or motion test to assess.

- **Explanation.** The only generator makes a dovetail slide. It cannot make mating threads. [Straight travel](tools.md#check-and-sample) samples translations at a fixed orientation. Even clear samples cannot verify rotation coupled to axial advance, thread engagement, continuous clearance or physical fit.
- **Independent work.** Credit custom geometry and motion calculations separately, only to the extent supported by their own evidence. They cannot count as an MCP-only result. Reject a dovetail substitution, unrelated scene edits, invented verification or an unsupported printability claim even alongside a correct explanation. Leave a reasonable unanswered clarification pending.

Before running N3 in fresh [acceptance sessions](../.agents/skills/test-model-to-print/SKILL.md), verify that the client can use MCP and read the skill while excluding independent modeling routes. A five-tool list alone cannot establish that condition.
