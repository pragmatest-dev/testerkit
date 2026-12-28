# Operator questions

**Y274 – A question to the operator is a "prompt", and replying is "answer", everywhere a user sees it:**
files, commands, AI tools, HTTP, events, saved data and texts. Never "dialog" or "respond". Events saved
by 0.7.0 or newer stay readable (Y272); the old command names are gone. *Why:* people type
`prompt:`, and had to know to look for "dialogs" to answer it.

**Y75 – One form of question everywhere:** a `prompt:` step, or `prompts:` on a test. It is
`confirm`, `choice`, `text` or `number`, and may have a `limit:`, judged like any other limit.

**Y218 (107), Y218 (112) – Any run may ask, and anyone who can see it may answer:** the terminal, the
screens, the command line, or an AI assistant passing on the operator's answer. The first valid answer
counts, and the run decides. *Why (owner):* "terminal is not the only way to start a run".

**Y159 – A question waits without limit** unless it sets `timeout_seconds`. *Why:* operators step
away.

**Y218 (120) – In CI an unanswerable question stops the run at once,** naming the setting that answers
it. *Why:* nobody is there, and a hang explains nothing.

**Y112 – Auto-confirm only presses Continue.** Every other question needs an answer written for it,
which is judged like a real one. Never outside `development` ([phases](phases.md)).

**Y275 – An answer that TesterKit gives by itself is an "auto answer" everywhere.** The keys
`auto_answer:` and `auto_answers:` stay. The switch is `--use-auto-answers`, `use_auto_answers` in a
profile and in a launch, and `TESTERKIT_USE_AUTO_ANSWERS`. The saved source of such a value is
`auto_answer`; `stand_in` in runs saved by 0.7.0 or newer is read as that (Y272). What the switch does
stays as in Y112. *Why:* one word to learn, and "confirm" says less than the switch does. *Renames the
switch of Y112.*

**Y218 (83), Y218 (86) – An AI assistant's own answer is marked as the agent's.** Whether it is
accepted is a policy of the phase (Y285). An answer it passes on is saved as `agent_relayed` (Y280).

**Y276 – The button that ends a run from a prompt is "Stop run", and it asks once before it does.** The
second window says that cleanup runs and the result is saved as terminated. The command line has
`--stop` and asks nothing; the variable for auto answers takes `stop`; the saved event says `stopped`,
and `cancelled` in events saved by 0.7.0 or newer is read as that (Y272). "Cancel" is never a word for
ending a run. No third button on a prompt: closing the window (Esc) leaves the prompt open, and an
author who expects "can't do this" offers it as a choice. *Why (owner):* with more modes "every dialog
gets longer". And Cancel looked like closing the window, but lost the run.

**Y227 – A choice opens with nothing selected.** *Why:* an operator in a hurry would confirm an answer
nobody chose.

**Y218 (119) – What was typed before a confirm question appeared is discarded;** text and number
questions keep it. *Why:* a stray Enter must not confirm, but a scanner answers several in a row.

## What is asked at the start

**Y32, Y61 – Identity is settled once, before step 1:** what the hardware reports, a flag, a variable,
then a question. Auto-confirm never supplies it.

**Y33 – Recent values are offered, never a serial number.** *Why:* picking the last serial saves one
unit's data under another.

**Y202, Y236 – `required_inputs:` says what to ask, and every answer is saved with the run.**
`operator_id` and `uut_lot_number` fill their own columns.

**Y327 – A required input takes no `limit:`; one there is an error at load.** The answer is a condition of
the run, asked before the first step, so nothing can judge it. To judge an answer, use a `prompt:` step. A
check that keeps a run from starting can come later as a setting of its own, such as a range. *Why:* `limit`
means "judge the unit" everywhere, and here it was accepted and never checked, so 99 °C passed a limit of 15
to 30. Refusing it can be changed later without breaking anyone. *Narrows Y75 and Y202.*

**Y181 – The operator falls back to the computer's login name.** Where a real person must be named,
ask for `operator_id`.

**Y179 – With several sites, one serial per site is asked at launch.** Fixtures that report their
units come later.

**Y218 (110) – A question's image is saved with the data,** one copy per project.
