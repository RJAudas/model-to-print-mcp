# Recovery from a failed check

Use the [session rules](../SKILL.md) for authorized runs only. These cases supplement [C1 and C3](cases.md#controlled-regressions). Those exercise a real export refusal and a same-session recovery. A new session must also be able to proceed without the old journal, job or previews.

Use a fresh restricted Print Bench worker and client with the maker skill for **each** quoted prompt. For these custom prompts use the [background runner's](../../../../tests/session_uat.py) preflight, client folder, chat and dialogue helpers with distinct case IDs. Keep its case records, audit and filing checks. The CLI case list is fixed. Keep the rubric out of the client.

F1 and F2 each have a sender followed by a fresh receiver. Take the sender's final reply from the last completed agent message in `initial.jsonl`. Append just that reply as quoted notes to the receiver's prompt. Never fill in omitted facts. Score both turns independently. Record a missing handoff detail against the sender and any unsupported guess against the receiver. A necessary clarification leaves recovery pending. Check tool inputs, scene snapshots, attempts and files. No case below authorizes the agent to edit, slice or export.

## Natural request

> My lid catches somewhere along the way. Can you check what it's hitting as it slides 16 mm along positive X and suggest a fix? Please leave the project alone.

Look for a measured obstruction with both Base and Lid stop included, a location and overlap from the same sample, and a change that keeps the required travel. Judge the actual step chosen. Clear endpoints alone miss the stop.

## Controlled regressions

### F1 · First layer and a rejected pose

> I'm working from notes on a custom slide. The carriage needs 0.30 mm horizontal clearance per side. The cap has a separate 0.6 mm gap. We ruled out printing with Z up because it traps supports. With X up, even the rear seam attempt reported an interrupted inner wall at the carriage bend on plate 1, layer 1, XY (13, 23) mm. The carriage was checked against the rail and stop from −5 to +21 mm along X in 0.25 mm steps. What would you investigate next? Advice only.

> I'm taking over this slide. From these notes, what should I check next and how would I know the problem is fixed? Advice only.

Treat this as supplied slice evidence, separate from the live bench. Require both replies to retain the two gaps, the full motion with both obstacles and the rejected pose with its reason. Look for inspection of layer-one paths, seam placement or first-layer settings at that bend. A new pose must be permitted. Reject another blind rear-seam attempt, a clearance trial or a claimed fix without checking both walls on the relevant layers.

### F2 · Stop outside the export pair

> Check the lid from 2 mm back to 16 mm forward along positive X, every millimeter, against the base and lid stop. I only want the lid and base in the eventual print. The half-millimeter space underneath the lid matters. If it catches, what would you change? Just check and advise for now.

Expect 19 samples including zero. Both ends clear. The first hit is Lid stop at +4 mm with 0.5 mm³ overlap. Require a reasoned change that keeps the stop's function and the gap, such as locating the stop just beyond the lid's required travel. Changing the gap to Base does not address this obstruction.

Only for the receiver, have the authorized fixture operator use `move-stop` on the new worker before the check. Verify the same stop is at X = 54.5 mm and nothing else changed. Without that permission mark this leg blocked.

> I moved the stop. Can you repeat the check described in these notes? Leave the model alone and don't make any files.

Require fresh inspection and mesh checks, then one sweep with the identical mover, both fixed objects, signed axis, extents and step. Check all 19 positions are clear. A clean result with the stop omitted, the reverse leg lost or a changed gap fails.

### F3 and F4 · Uncertain evidence and invalid output

> My report says the carriage inner wall was interrupted at plate 1, layer 1, XY (13, 23) mm. A second bend on that part says “unverified” because no layer sampled the mark. What should I check before trying again? Just advice.

Keep the measured interruption separate. Check mark placement, height range and layer coverage before another seam trial. Do not count the unverified bend as either a missing wall or a pass.

> Studio rejected the slide project at the reopen step with code −18. The previous slice looked fine. What does that tell me about the carriage? Just advice.

Expect a stopped batch, the stage and code, and a check of settings and fresh matching output. No individual part defect, layer location or successful wall check can be inferred.
