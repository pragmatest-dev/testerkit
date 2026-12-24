# Remaining owner questions, prepared 2026-12-24

Covers 11, 12 and 14 to 31 of docs-morning.md. 13 is left out, as asked.

- **ran** = tried today on local `main` `0b5a0218` in a small scratch project with a Python stand-in for a supply. One try each unless it says otherwise.
- **read** = seen in the code, a design or a decision, not tried.
- **docs/48** = the cloud plan in testerkit-server.

Counts: **A 21, B 20, C 15.**

## A. Drop: nothing to ask

| From | Point | Why it is closed |
|---|---|---|
| 12 | Same outcome for the two rules? | Y124 rules both: a reading not linked to the part, "else that test FAILED"; a `verify` with nothing set, "= step ERRORED — config mistake". Built that way (read). |
| 15, first half | Is a part value written like a limit? | Shown and settled 2026-11-16: "one spec feeds both pass/fail and instrument matching" (docs-redesign.md, entry of 2026-12-23). Row Y22 lost those words. I read the entry, not the original conversation. Needs a row, not a question. The min/typ/max half is C1. |
| 16 | An attempt that failed and errored | Y224 with its definition, "`errored` means no verdict was possible". The run is saved as errored, so `when: failed` doesn't retry it. Ran: one attempt, no retry. |
| 19 | A path that names every test: do prompts run? | Y137: a path runs "only buck's steps whose `test:` is in the given paths, plus every step they `requires:`". Y138: the rest are SKIPPED with a reason. Ran: the prompt is skipped; in production the start is refused, names the step and gives the fix. Keeping it needs no answer. |
| 20 | Does `null` cancel an inherited time limit? | Y218 (96): "`null` on a plain (non-entry) key is a supported clear". A general rule, so it covers the newer key. **Not working.** Ran: `timeout_seconds: null` in a profile, at the top and on the step; both still stopped after 1 s. A fault to fix. |
| 20 | Does `when: errored` retry an empty reading? | Your decision of 2026-12-22 on issues 7 and 8: "An empty reading (28) must count as errored for retries too". Y242 agrees. Ran: retried twice. |
| 21 (60) | A step cut off by a kill is listed as "never ran" | No longer happens. Ran with `kill -9`: the step is `aborted` and its failed reading is shown. Ctrl-\ not tried. |
| 21 (91) | Misspelled condition in a part | Y22: "every `when:` name needs a value source (load error otherwise)"; Y34 repeats it. **Still happens.** Ran: `temprature` in a part, 3.6 V passed on the wide band. A fault to fix. |
| 21 (104) | Old events are kept and nothing says why | Only the message is wrong. Ran: "Nothing to prune." with a 2020 folder present. Y218 (179) already has prune print "the count and reason" for runs. Say it for events too. |
| 22 | Repeating a name is no longer a failed check | Follows Y124 (a mistake in the test is ERRORED). Ran: errored, with a clear message. |
| 22 | Parallel workers with a fixture of several sites are refused | docs/48, 2026-12-21: "Sequence runs keep refusing xdist". Same reason: every site would run several times. Refusal read, not run. |
| 23 | Where totals count runs with uncommitted files | Rule 3 of phases-design.md: "its totals then say how many runs had uncommitted files". So wherever a total is shown. Not built (read). |
| 23 | STDF mode for other phases | Y185: "`development` is the only phase name the framework knows". All other names are treated alike, so D or P. Read. The phase's name is in the file's test code. |
| 23 | The words "Rehearsal of production, saved as development" | Rule 8 of phases-design.md has this exact sentence for run details, the last line and the run status. Ran: shown. |
| 25 | `abort()` in a results script leaves a saved run | Y229: "there is always a run, however it ends". The adoption entry says "an aborted client run keeps its record and reason". Ran: saved as aborted. |
| 26 | What is "the same measurement"? | docs/48, 2026-11-17: "a measurement's identity is step + name + characteristic ID + pin", owner: "Yes". The failure history leaves the step out when there is a characteristic (read), so it breaks this ruling. A fault to fix. |
| 30 | Windows: a closed console gives about 5 s | Nobody can try it here. Accept the limit for now; it is part of B8. |
| 5, open rest | Empty model, wrong manufacturer | The wrong manufacturer: Y250, "each field that the instrument does report is compared". An empty `model` in the **file** is not covered by Y250: it still compares nothing. Not in your list of questions, so only noted. |
| 23 | `validate` and an unlisted phase | docs-morning.md says Y245 settles it. I found no table row for Y245, Y247 or Y248 in any worktree, only the mention there. |
| 22 | Every command finds the project's own modules | Plain fix, in `main` (merge `546a7379`). No choice in it: a driver that pytest loads must load in the check too. |
| 21 (15) | Scripts don't work on both local and cloud | The direction is set for charts: docs/48, 2026-12-12, "one measurements-chart API, local and cloud". The other addresses are cloud work. Not checked further. |

## B. Quick: yes or no

| # | Question | For us |
|---|---|---|
| 1 | A station lists an instrument as simulated, but the test never uses it. Today a production run starts anyway. A test that does use it is refused. I suggest keeping this. It costs nothing. | 11. Ran. Rule 2 of the phases design says "a mock of any kind", so it needs your word. Y218 (6) does the same for calibration. |
| 2 | If a run is killed in its first second, no trace of it is left, even if a measurement had already failed. I suggest saving at the start of the run and of each step. It costs about 1.5 ms per run and less than half a millisecond per step on this PC. | 14 (42). Ran: killed 0 s and 0.3 s after the reading, both lost; at 1 s and 3 s kept. With a trial patch both early ones were kept. A failed reading should be saved at once too; not tried. |
| 3 | About 18 of our published examples switch a supply on and never off. People copy them to a real bench. I suggest that every example switches it off, also after a failure. The first example gets a few lines longer. | 17. Read: many confirmed by a search; I didn't recount 18. The pattern exists in Y218 (69). |
| 4 | Our pages use both "reading" and "measurement" for the same thing. The screens and commands say "measurement". I suggest using only that word. It costs a pass over the drafts. | 18. Read: the drafts use "reading" 340 times and "measurement" 126 times, some of them for the verb. |
| 5 | Seven pages about running a station day to day, such as backup, upgrades and setting up a PC, have no place in the menu. I suggest a section of their own, "Deploy and maintain". It costs one more menu entry. | 19 (docs-plan 7). |
| 6 | Three page titles don't say what the page is for. I suggest "Use the bench from Python", "Send results to other systems" and "Organise a project", and splitting three long pages. Nothing is published under these names yet, so it costs little. | 19 (docs-plan 8). The three to split: Sweeps, Learn 7, Learn 8. |
| 7 | The new pages were written with a style guide you haven't approved. It asks for one question per page, real output, and the reason behind each odd rule. I suggest adopting it. It costs nothing now; changing it later means redoing pages. | 19 (docs-plan 10), with the added rule: state the rule that lets a reader predict a new case. |
| 8 | Our automatic tests run on Linux only. I suggest that the docs promise Linux and say that Windows and macOS are not tested yet. It may put off some Windows users, but a promise we can't check is worse. | 19 (docs-plan 9), 30.5. Read. On Windows a closed console leaves about 5 s for switching off (figure from stop-design.md). |
| 9 | A test can say "this board is bad" with pytest's own command for that. Today pytest shows it as failed, but we save it as an error, as if the bench were at fault. I suggest saving it as failed. Old results stay as they are. | 21 (40), `pytest.fail`. Ran. pytest: "Explicitly fail an executing test with the given message" ([reference](https://docs.pytest.org/en/stable/reference/reference.html)). |
| 10 | If you run only some tests of a plain project, the others are listed as "the run ended before it started". That isn't true: you left them out. I suggest "skipped, not selected", as sequences already say. It costs nothing. | 21 (115). Ran. Y138 rules it for sequences only. |
| 11 | Once a fixture file lists a connection, a test that uses that pin by name passes and then gets an error, because it didn't loop over the connections. I suggest that using the pin counts as using the connection. A test that ignores its connections still gets the error. | 21 (31). Ran: 1 passed, 1 error. Y49 keeps the loop, Y233 (2) keeps the check for empty loops; neither rules on this. |
| 12 | The clean-up command deletes old runs by age. It also deletes runs from an older version that the screens can't show, without saying so. I suggest keeping those and saying how many. They then take up disk space until you remove them. | 21 (128). Ran as a dry run with a file marked with an older format. Y218 (179) says "by age"; Y218 (183) keeps such runs when copying. |
| 13 | Four small things were built without asking you. The station check accepts the station's name in the same way as a test run does. The table export shows the conditions and the attempt. A misspelled name in a simulated fault gives a warning. A passing check inside a company's installed package doesn't count as a pass unless it uses our own check command. Keep all four? | 22, 28. Station help, export columns and warning: ran. Installed package: read. pytest itself doesn't watch helper modules unless told to ([docs](https://docs.pytest.org/en/stable/how-to/assert.html)). Say no to any one of them by name. |
| 14 | Results sent by a script keep their list of instruments, but the web interface and the AI tools don't show it. I suggest showing it there too. It adds one field to the answer. | 22. Read in docs-morning.md, not tried. |
| 15 | If you stop in the debugger and type "q", the clean-up steps are skipped and the supply stays on. I suggest that quitting runs the clean-up, as Ctrl-C does. Quitting then takes as long as the clean-up. | 24 (LAB-1). Ran: supply on, clean-up step "never ran". TestStand's Terminate also runs clean-up; only Abort skips it (NI guide, found by search). |
| 16 | A test file can define its own "psu", which silently replaces the station's supply. A made-up value then passes, even in production. We already refuse this in the shared setup file; I suggest refusing it everywhere. Someone who does it on purpose must choose another name. | 25. Ran: production, passed, 3.5 V from a fake. Extends Y226. pytest itself allows such an override ([docs](https://docs.pytest.org/en/stable/how-to/fixtures.html)), so the message must say why we don't. |
| 17 | A test sets the chamber only when the temperature changes. If it skips itself before setting it, the next test point believes the chamber is already set. I suggest that a skip forgets the change. The chamber may then be set once more than needed. | 25. Ran: skipped at 85, the next two points measured without setting anything. Extends Y228, which names errors and failed asserts only. |
| 18 | A program can save a run file in the wrong folder. The run is listed at first and vanishes after the next rebuild of the list. I suggest refusing it at once, with a message naming the right folder. The program must then save it again. | 27 (141). Ran: listed, then gone after a rebuild. Today the notice swallows errors (read), so the refusal must be made visible. |
| 19 | An input has fixed choices, say day and night shift. Given on the command line, "evening" is accepted and saved, also in production. I suggest refusing it before the run starts and listing the choices. Scripts with a wrong value stop working. | 29. Ran. Y236 does this for numbers, Y112 for automatic answers. |
| 20 | If you kill a script that uses the bench, we close the instruments first and the script's own switch-off then fails. I suggest doing the same as Ctrl-C: the script switches off first, then we close. A script without a switch-off still leaves the output on. | 30.2, open part of 3 (125). Read: tried by the author of stop-design.md, not by me. |

**One more for the developer, not for a test engineer (31).** A text-only commit waits behind full test runs for a check of about 3 seconds. Let it skip the queue? Suggested: yes; it only reads files. Read: the wait is in `tests/conftest.py`, which every pytest run goes through. This makes 21 if you count it.

## C. Real choices

### C1. Minimum, typical and maximum in a part file (15, 19)

- **Today:** the only place for 3.2 / 3.3 / 3.6 V is a value with a range. Ran: with the value 3.3, a good 3.5 V fails, because the limit becomes exactly 3.3. Without the value, 9.9 V passes.
- **A.** Write it as limits already are: `low: 3.2, high: 3.6, nominal: 3.3`. A typical value alone never judges. Cost: change the shipped parts.
- **B.** The same, but with a separate word `typical`. Clearer, one more word to learn.
- **C.** Keep value and range, and make the range the limit. No file changes, but parts and limits stay different.
- **Suggested: A.** It is the shape already settled, and Y24 allows only `low` and `high`. Datasheets guarantee minimum and maximum, not typical.
- **Rows:** Y22, Y24, Y230 (open there).

### C2. A safety margin on a one-sided limit (19)

- **Today:** "at most 5, margin 20 %". Ran: 4.9 passes, the margin is silently ignored. Add the comparison `LE` and the limit becomes 4, so 4.9 fails.
- **A.** Refuse a percentage when there is no nominal, and add a margin in the unit: "at most 5 V, margin 0.1 V". Cost: one new key, and existing files with `LE` or `GE` stop.
- **B.** Always take the percentage of the limit's own value. Small change, but at a limit of 0 the margin is 0.
- **C.** Refuse it, no new key.
- **Suggested: A.** Metrology subtracts an amount: acceptance limit = tolerance limit minus guard band ([ILAC-G8](https://nab.lrv.lt/uploads/nab/documents/files/ILAC_G8_09_2019.pdf), through a search summary). An earlier search found no standard that takes a percentage of the limit.
- **Rows:** Y82 (the margin belongs to the limit), Y230.

### C3. A misspelled measurement name under limits (19)

- **Today:** the step tightens `v_rial` instead of `v_rail`. Ran: 3.3 V passed on the loose 0 to 100 limit, and `validate` says OK.
- **The difficulty:** names live in the test code, so a typo is certain only when the step has ended.
- **A.** When a step ends normally and a limit written **on that step** was never used, the step is errored. Cost: a test that measures only sometimes must say so, or split.
- **B.** A warning only. Nothing breaks; in production nobody reads it.
- **C.** As A, but the result is failed.
- **Suggested: A.** OpenHTF fails a phase when a declared measurement was never set, unless a setting allows it ([source](https://raw.githubusercontent.com/google/openhtf/master/openhtf/core/test_state.py)). Errored fits us better, because the unit isn't at fault. Limits at the top of a sequence are shared by steps, so they can only be checked when the whole sequence has run.
- **Rows:** none on this; Y226 has your rule on early errors.

### C4. A limit written in the test beats the one in the file (19)

- **Today:** the file says 3 to 4 V, the test's own line says 0 to 10. Ran: 9 V passed, no word about the file.
- **A.** Both given for one measurement: an error naming both places. Cost: some tests must drop one.
- **B.** The file wins, as it does for limits in a marker. Consistent, but the line in the test then says something untrue.
- **C.** Keep it, with a warning.
- **Suggested: A.** Prompts already work so: Y75 (3), a limit in both places "= load error".
- **Rows:** Y79 puts "code default" lowest, which speaks for B. Y233 (3) takes a limit in the call "as given". Today's order is documented, so this is a change.

### C5. The same observation saved twice (21, 110)

- **Today:** a test records `t` as 1, then as 2. Ran: only 2 is kept, with no message. The page mentions it in one line. `verify` stops the test for the same mistake.
- **A.** An error, like `verify`. One rule, but a test that updates a value in a loop stops working.
- **B.** Keep the last, with a warning. Still loses the first.
- **C.** Keep both. Loses nothing, but needs a change to what is stored.
- **Suggested: A,** pointing to `stream` for many values. It is one rule for every way to record. OpenHTF does B: "the old value will be lost".
- **Rows:** none found.

### C6. An input with the same name as a sequence setting (29)

- **Today:** the sequence sets `shift: 7` and the project asks for an input `shift`. Ran: the steps ran with 7, the run's record says "evening".
- **A.** Refuse it before the run starts, naming both. Cost: one must be renamed.
- **B.** Keep it and document it.
- **Suggested: A.** The record shouldn't contradict the run.
- **Rows:** changes Y236, which accepts it as a known limit.

### C7. What a run is called while it cleans up after a stop (30.1)

- **Today:** the status is `running`, and only a sentence tells more (read).
- **A.** A new status, `stopping`. Programs can rely on it; every reader of the status must learn it.
- **B.** Keep `running` and the sentence.
- **Suggested: A.**
- **Rows:** changes Y218 (118), "pending | running | ended". A machine that has only the data can't tell the two apart.

### C8. Stopping one of several units (30.3)

- **Today:** the command isn't built. Ctrl-C stops all units.
- **A.** The run id of one unit stops that unit; the id of the launch stops all. The answer names the units that go on.
- **B.** Any id stops all. Simple, but one bad unit ends the test of three good ones.
- **Suggested: A,** with both buttons on the page. A shared chamber stays with the units that go on.
- **Rows:** Y238; Y218 (131) has the launch id; docs/48, 2026-12-18, asks every site at once, for a stop of the whole launch.

### C9. What an AI assistant may stop (30.4)

- **Today:** not built. Y238 says "a person ends" a stuck clean-up.
- **A.** It may stop a run, with clean-up. Cutting the clean-up short is a second tool that you approve each time.
- **B.** One tool, always with approval. An ordinary stop then waits for you.
- **C.** It may stop, never cut short.
- **Suggested: A.** Stopping with clean-up is the safe direction, so it shouldn't wait.
- **Rows:** Y238; docs/48, 2026-12-13, E4 (a stop tool exists, starting a run needs approval).

### C10. A run started with `nohup` (30.6). Already built one way

- **Today:** the unmerged branch `build/stop-when-starter-gone` lets such a run go on when the terminal closes, and its docs say so (read). Y238 says a run "never goes on in the background".
- **A.** Let it go on, because the person asked for exactly that.
- **B.** Stop it anyway, as Y238 says.
- **Suggested: A.** The standard says that with `nohup` the hang-up signal "shall be set to be ignored" ([POSIX](https://man7.org/linux/man-pages/man1/nohup.1p.html)). It needs your word **before that branch is merged**, and a line in Y238.

### C11. One broken profile file stops every run (21, 62)

- **Today:** one invalid file in `profiles/`. Ran: a run that uses no profile stops, with a clear message naming the file. An invalid part file did the same.
- **A.** Keep it. The mistake is found at once; one bad file stops the whole line.
- **B.** Stop only a run that uses the file; others get a warning. `testerkit validate` still finds it.
- **Suggested: B.** An unrelated file shouldn't stop production. Your rule on early errors speaks for A.
- **Rows:** none found on this; Y226 for the rule.

### C12. A sequence run on the wrong product (24, LAB-3)

- **Today:** nothing ties a sequence to a part. A sensor's sequence ran on another board and passed (read in the findings). Only a fixture's `parts:` catches it.
- **A.** An optional `parts:` in the sequence, as fixtures have. Left out means any part.
- **B.** The part lists its sequences. This also answers C13, but the part file must change for each new sequence.
- **C.** Leave it to the fixture. No help for a bench without one.
- **Suggested: A.** Same word and same meaning as Y100. Checked before the start.
- **Rows:** Y100, Y90. No ruling on sequences.

### C13. A board that never saw one of its tests (26)

- **Today:** nothing reports it. A unit that passed ICT and never saw FCT looks good (follows from Y246 (4), which counts "each one it went through").
- **A.** Later, with the planned link between components and products.
- **B.** Now: a part lists the sequences it needs, and a report shows units that miss one.
- **C.** Never; leave it to the factory's own system.
- **Suggested: A,** with one sentence in the yield docs now. It needs the same data as "product first-pass yield".
- **Rows:** Y244 ("Later, with the metrics work"), Y246 (4), the ROADMAP row on yield by sequence.

### C14. A data folder on a network drive (19)

- **Today:** nothing in the docs forbids it, and it was never tested. The locks that keep a session alive were moved to the PC's own disk for this case.
- **A.** Advise against it: keep data on the PC, then copy or send it. Cost: no shared folder for a small lab.
- **B.** Support it for one PC at a time. Needs tests on a real share.
- **C.** Support several PCs on one folder. A design of its own.
- **Suggested: A now, B when someone asks.** SQLite warns that file locking "might not work correctly" on network drives ([FAQ](https://www.sqlite.org/faq.html)); our index files are DuckDB, so the case is similar, not the same.
- **Rows:** docs/48, 2026-12-23: "a project's data folder may be one". So it is accepted as possible; support isn't promised.

### C15. Missing features: list flaky tests, compare two runs (21: 14, 17)

- **Today:** both need a script. Neither is on the ROADMAP (read, by search).
- **A.** Put both on the ROADMAP for after 0.8.0. The docs keep their scripts.
- **B.** Build them for 0.8.0.
- **C.** Leave them out.
- **Suggested: A,** comparing runs first: it is the first thing people do when a unit fails.

## Found on the way

- **After `testerkit data reindex`, the first `testerkit export` says "No events found" and exits 1, for a run that exists.** A second later it works. Ran, two of two. Similar to COND-12.
- **Issue 143's neighbour (165) still happens:** a passing check in the project's own helper file gives "done", not "passed". Ran. It belongs beside B13, because "only the project's own code counts" isn't quite true.
- **A real supply is opened even when a test file replaces it** (B16). Ran.
- **Still open from question 7, not in this list:** 9.91E37, an instrument's "no valid reading", passes an "at least 1" limit. Ran. Y242 names it as open.

## Not checked

Windows, macOS, a real network drive, real instruments, the cloud side, the website. TestStand's behaviour and ILAC-G8 come from search summaries, not from reading the documents in full.
