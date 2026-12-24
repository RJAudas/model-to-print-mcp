---
name: test-model-to-print
description: Plan or run automated Model to Print MCP user acceptance tests (UAT) in fresh Codex sessions and score actual tool calls and artifacts. Use for development acceptance and release checks. Skip manual testing, everyday modeling and direct API tests.
---

# Model to Print session UAT

Act as the evaluator. Exercise the installed MCP through the same chat interface a maker uses. Keep this developer skill out of the client under test.

## Select the mode

- For manual testing, hand the maker an editable request and a separate expected result. Leave the new session and the verdict to them. Stop here.
- For test design or a dry run, return the intended cases, prerequisites and judging criteria. Do not start sessions.
- For an authorized automated run, use the [case list](references/cases.md). Run affected cases after a user-facing change. Cover all cases before release. Include a natural request even when a precise regression reproduces the bug.
- For an evaluation of agent tool choice, also run the [ordinary modeling comparison](references/modeling.md). Use the standard server in the normal workspace with scripting available. Follow the setup in that guide for this comparison. The isolated Print Bench setup below applies only to the bench suite.

## Prepare the test client

1. Identify the disposable test project, installed server revision and target Blender version. Prefer the 5.3.1 interactive test profile for current acceptance. Keep the 5.2.6 baseline separate. Use a clean client project with the server under test and the ordinary maker skill. Repeat the release checks without that skill. Never put evaluator instructions or expected answers in that project.
2. Before any modifying run, check a dedicated local bridge, saved disposable Print Bench scene in Object Mode at 0.001 metric scale, active selection, fresh output and private state. Verify the instance and file from live inspection. Isolate the client from production files, other modeling routes and printers. If isolation or the target cannot be established, report the affected cases blocked. Never replace an open user file.
3. Check the available session tools and permission to create sessions and send the required prompts. A request to prepare a suite alone grants neither. If a required capability is unavailable, identify it. Do not substitute a direct MCP call, browser visit or script for a session run.

Record the actual modeling routes the client exposes. A disabled shell can still leave in-process calculations and file edits available. If a case requires MCP as the only modeling route, confirm that condition separately. When restricting code execution also disables MCP, record the isolation check as blocked and report observed tool choices separately.

## Run and judge

- Use the client's new-session action (for example `create_thread`) in the **test project** with the case's quoted text as its first message. Use a neutral title, a fresh context and one case at a time. Never fork the development chat, pass the rubric, or wait for a maker to type “start”. Restore a clean fixture and separate outputs between independent cases.
- Follow the session to completion with the client's wait and read tools. Record real clarification requests. Supply only the allowed case follow-up when authorized. A request for an internal ID or technical setup already available to the agent is a usability finding. Never coach a failed natural case into a pass.
- Inspect the actual MCP inputs and results, scene changes and new files independently of the chat summary. A plausible response without the required evidence cannot pass. Check the output directory after refusals. If a write outcome is uncertain, inspect before any retry. Never save the source, send a print, or change production settings.
- Record each case locally with its revision, versions, skill state, case ID, exact prompt, session reference, follow-ups, expected result, observed evidence and **pass**, **fail**, **blocked** or **pending**. Preserve the first failure and retest it in another clean session after a fix. Redact private paths and chat details from shared reports.
- Summarize natural requests and controlled cases separately. Distinguish MCP evidence, slicer evidence, actual desktop observations, and anything that still needs the maker. Leave manual acceptance and physical fit open until separately observed.
