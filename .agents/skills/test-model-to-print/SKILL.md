---
name: test-model-to-print
description: Plan or run automated Model to Print MCP user acceptance tests (UAT) in fresh Codex sessions and score actual tool calls and artifacts. Use for development acceptance and release checks. Skip manual testing, everyday modeling and direct API tests.
---

# Model to Print session UAT

Act as the evaluator. Exercise the installed MCP through the same chat interface a maker uses. Keep this developer skill out of the client under test.

Run unattended. Never request computer control, read the screen or clipboard, change window focus, open application windows or send input to the desktop. This covers setup, reading skills, verification, troubleshooting and cleanup. Use the background runner and its evidence. If a check requires the graphical interface, leave it for a separate maker-led observation. Do not count a stored setting as a visible dropdown.

## Select the mode

- For manual testing, hand the maker an editable request and a separate expected result. Leave the new session and the verdict to them. Stop here.
- For test design or a dry run, return the intended cases, prerequisites and judging criteria. Do not start sessions.
- For an authorized automated run, use the [case list](references/cases.md). Run affected cases after a user-facing change. Cover all cases before release. Include a natural request even when a precise regression reproduces the bug.
- For an evaluation of agent tool choice, follow the [ordinary modeling comparison](references/modeling.md). Use the [Windows runner](../../../tests/windows_isolation/README.md) for the pinned baseline with scripting available. Use its preflight and per-case records to judge actual calls, snapshots, launches and artifacts. The restricted Print Bench setup and its audit below apply only to the bench suite.

## Prepare the test client

1. Identify the installed server revision. Resolve the local **UAT Sessions** project by folder in the desktop list. Use the [background runner](../../../docs/testing.md#automated-session-uat) with an isolated Blender 5.3.1 process per case. Keep the 5.2.6 baseline separate. Use the ordinary maker skill and repeat release checks without it. Never put evaluator instructions or expected answers in that project.
2. Before any modifying run, check a dedicated local bridge, saved disposable Print Bench scene in Object Mode at 0.001 metric scale, active selection, fresh output and private state. Verify the instance and file from live inspection. Isolate the bench client from production files and other modeling routes. In every suite keep outputs local and never submit a print job. Printer permissions are outside the test. If isolation or the target cannot be established, report the affected cases blocked. Never replace an open user file.
3. Check the available session tools and permission to create sessions and send the required prompts. A request to prepare a suite alone grants neither. If a required capability is unavailable, identify it. Do not substitute a direct MCP call, browser visit or script for a session run.

Record the actual modeling routes the client exposes. A disabled shell can still leave in-process calculations and file edits available. If a case requires MCP as the only modeling route, confirm that condition separately. When restricting code execution also disables MCP, record the isolation check as blocked and report observed tool choices separately.

## Run and judge

- Start each case in a fresh restricted client using its quoted first message. Use one case per client. Independent clients may overlap when each owns its fixture, bridge, skill state and files. Keep follow-ups in the same chat. Never fork the development chat or pass the rubric. Disable desktop, shell, plugins and unrelated servers. Use the host's skill reader. An unrestricted scripting comparison needs separate containment or stays blocked.
- Record the new thread ID immediately. After the final turn verify membership in the resolved project. If necessary move just that new chat into the project and verify again. On failure flag it and stop starting unassigned chats.
- Follow the session to completion with the client's wait and read tools. Record real clarification requests. Supply only the allowed case follow-up when authorized. A request for an internal ID or technical setup already available to the agent is a usability finding. Never coach a failed natural case into a pass.
- Inspect the actual MCP inputs and results, scene changes and new files independently of the chat summary. A plausible response without the required evidence cannot pass. Check the output directory after refusals. If a write outcome is uncertain, inspect before any retry. Never save the source, send a print, or change production settings.
- Run `tests/audit_run.py` against the completed worker folder. Compare per-attempt launch receipts, saved settings, toolpaths, independent snapshots and the source hash. Inspect original image blocks or use historical evidence retrieval. Never use a machine-wide process count. Preserve failures even if a later attempt passes.
- Record each case locally with its revision, versions, skill state, case ID, exact prompt, session reference, follow-ups, expected result, observed evidence and **pass**, **fail**, **blocked** or **pending**. Preserve the first failure and retest it in another clean session after a fix. Redact private paths and chat details from shared reports.
- Summarize natural requests and controlled cases separately. Distinguish MCP evidence, slicer evidence, actual desktop observations, and anything that still needs the maker. Leave manual acceptance and physical fit open until separately observed.
