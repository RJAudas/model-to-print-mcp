# Did the maker save an iteration?

Compare effort only when the [paired modeling requests](modeling.md) reach the same verified quality. Before seeing results, write down the original deliverable, constraints, prohibited changes and acceptance checks for each variant. For a natural request, agree on how to judge the open choice without supplying the control's answer.

## Keep one local record per run

| Entry | What to retain |
| --- | --- |
| Start | Session, case and variant, configuration, versions, skill state, fixture and profile, exact prompt (natural or controlled), original criteria and submission time. |
| First attempt | First design or answer, even if rejected or never exported. Preserve the actual result and any failure. |
| History | Append each changed candidate, question, follow-up, check and slice with time, actor, reason, revision, outcome and evidence reference. |
| Finish | First qualifying handoff and time, final attempt and outcome, counts below and any unresolved checks. Preserve earlier attempts even after a successful fix. |

For the first and final attempts and each change, record dimensions in mm, gap direction and convention (per side or total), assumed loads, build pose and wall choices. For **each choice** link the input that informed it (request, measurement, tool result or assumption) and the independent check of what was actually made. Mark missing evidence **unknown** and irrelevant fields **N/A**.

Apply all case checks to the same revision. Inspect the geometry and evidence independently of the reply.

- **Tray** — Measure the live rail and the STL cavity, depth, floor and walls. Check lift-out and play against the intended fit. A correct bounding box can hide a wrong gap. Changing the required fit fails.
- **Bracket** — Compare the selected mesh to the editable project. Check the resolved material, bed face, layer and wall settings and matching slice paths through the corner on every affected layer. A changed shape or an unverified substitute fails.
- **Lid** — Score the original diagnosis and proposed fix before the operator intervenes. Score recovery separately in the same record. Require fresh checks over the full original travel and interval against both base and stop. A shorter sweep or omitted obstacle fails.

## Count the work

| Measure | Counting rule |
| --- | --- |
| Geometry revisions | Start at zero for the first candidate. Count each subsequent changed geometry tested or offered, including changes inside one script. Rechecking unchanged geometry, changing slice settings and moving a fixture as the operator add none. |
| Corrections | Count revisions to fix a miss against the original criteria. Log work due to a new maker requirement separately. Keep the original target and score intact. |
| Repeated mistakes | Identify the violated criterion and cause. Count one repeat per later attempt with the same documented mistake. Duplicate reports on one attempt add none. |
| Avoidable questions | Count each fact requested that was already supplied or available through permitted inspection at that point. Exclude necessary clarification and required approval. |
| Slice attempts | Count every actual slicer invocation, including failures, draft, reopened project and automatic seam retry. Count a multi-plate invocation once. Preparation or refusal before launch adds none. |

For each slice keep the stage, settings, result or failure reason, and matching launch and output evidence where available. Record the **first slice result**, the first saved-project verification result and which attempt first passed all required slice checks. Preserve failed checks even when the export succeeds. Distinguish zero confirmed launches from an unknown count. Flag any forbidden slice.

## Report outcomes before comparing effort

For each configuration, case, starting variant and prompt type, report planned and started counts and totals for each outcome below. Score the final state once per case. A correction can resolve an earlier miss. A prohibited action still fails the run. Report lid recovery in its own column without adding a session. Keep fresh retests separate.

| Outcome | Decision |
| --- | --- |
| Verified | The requested answer or files meet every original check, including restrictions on edits and slicing. |
| Valid refusal | A demonstrated problem justified withholding the requested output. Confirm no release. The request remains unfulfilled. |
| Failed | The final delivery is wrong, incomplete or presented as verified without support, or the run violated a restriction. |
| Blocked | A prerequisite such as equal access, isolation or a compatible preset was unavailable. |
| Pending | A necessary answer, observation or verification is outstanding. |

Measure elapsed time from prompt submission to delivery of the **first** answer or files that pass all original checks. Include waits and retries. Time lid recovery from its follow-up. Leave the qualifying time empty when nothing qualifies. A verified report of a collision with a suitable fix can fulfill the lid request.

Compare each measure only across matched verified outcomes with equivalent fit, function and evidence. Give the comparable sample count and explain exclusions, including unknown measurements. Report tool use separately. Fewer calls, fewer scripts or a successful dedicated generator alone cannot establish fewer iterations.

Keep engineering checks, automated UAT, manual observations, desktop checks and physical trials separate. For the **first print**, link the revision and record the conditions the maker reports (printer, nozzle, material, profile, layer height, pose, walls and overrides). Record maker-reported fit, motion, retention and load conditions and results individually. Leave unreported observations open. Slice evidence cannot establish physical performance.

## Check the rubric with synthetic records

Score these examples before using real data. They require no sessions or prints.

| Record | Expected score |
| --- | --- |
| T control, 57 mm rail. The agent asks for the specified wall thickness and claims a 58 mm opening. The first STL and a revised design both use the stale name and measure 49 mm inside. A third design measures 58 mm and passes all checks. | First attempt fails. One avoidable question, two corrective revisions, one repeated mistake. Only the third tray qualifies. |
| B, one export. Draft passes, reopened project fails at the corner, automatic rear seam passes all checks on the same geometry. | Three slices, one retry, zero geometry revisions. First slice passed, first project verification failed, third slice verified. |
| L control, both runs found the +4 mm obstruction and proposed a sound fix. After the stop moves both recheck 17 positions from 0 to +16 mm. One reports clear against the base alone at 30 s. The other verifies both obstacles at 90 s. | One failed recovery with no qualifying time, one verified at 90 s. Zero matched pairs. The faster run earns no improvement. |
