# For the owner's morning review

Started 2026-12-23. This page holds what needs an answer or a look.

## Where things are

- **Pages:** a draft for every page that doesn't wait for code, in [docs-redesign-drafts](docs-redesign-drafts). They describe `main`, and PyPI's 0.7.2 is older, so they need a release with a new number. The phases pages also need the phases build.
- **Published pages:** corrected, in local `main`.
- **Decision log:** Y223 to Y232 are in local `main`.
- **Issues:** checked by two fresh agents and grouped in [issues-by-cause.md](issues-by-cause.md). Most need building, not deciding.
- **Fixes:** plain, decided and phases, the corrected published pages and Y223 to Y232 are in local `main` since 2026-12-23 (`e48fa091`, 7502 tests passed), not pushed. Only question 13 is missing from phases.
- **Working in parallel:** [parallel-plan.md](parallel-plan.md).

## Questions

One at a time, in this order. "No ruling found" means the decision log and the session messages were searched with key words.

### First: so that work can go on

1. **Test runs.** Answered 2026-12-23: only merges into `main` run the full suite. Built on `build/full-suite-on-main` (`56b94bba`), not merged. A combined branch gets one full run by hand (`scripts/commit_tests.py --all`) before the merge is asked for.
2. **Decision log.** Answered 2026-12-23: yes, merged.

### Then: six that decide the most

3. **Stopping (122 to 124, TOOL-2).** Answered 2026-12-23, row Y238: the run terminates with cleanup when whatever started it is gone; no time limit on cleanup; `testerkit stop`, Stop and End now on the website, and a list of open sessions are built first; `testerkit attach` later. Still open: `kill` on a `connect()` script closes the instruments before the script's own switch-off (125). Suggested: the same as Ctrl-C.
4. **Channel (BENCH-1).** Not asked: Y49 moved how a channel reaches the driver to the pass on test code. Until then another channel can be read than the one saved, unless the test passes `pins.channel("VOUT")` to the driver.
5. **Identity (54, BENCH-4).** Answered 2026-12-23, row Y239: outside `development` a run doesn't start when an instrument that can report its identity doesn't answer. Still open: an empty `model` in the instrument's file means nothing is compared, without a word (LAST-3); a wrong `manufacturer` isn't noticed (LAST-4).
6. **Two sites, one instrument (67, BUILD-4).** Is an instrument shared because two sites use it, or only when a fixture connection lists it? And when the other site has changed it: stop, warn or say nothing? Today one board can be measured at the other board's temperature, and both pass.
7. **Empty reading in plain pytest (28, BUILD-12).** The run is errored and pytest exits 0. Should pytest fail too? Is NaN failed, as today, or errored?
8. **Metrics (RES-13, 5, 15).** Does DPPM count runs, as recorded, or units? Does Ppk use attempts a retry replaced (Y229 "every judged reading"; docs/48 "final attempts")? Does first-pass yield look for a unit's first run outside the chosen dates?

### Phases

9. **Factory template.** Y218 (8) keeps its `phases:` block to production only. The adopted design refuses a phase nobody declared, and the template also writes a `validation` profile, so the build declares `validation` and `characterization`. Keep that, or stop writing the `validation` profile?
10. **Launch form.** Y218 (37) says it has no phase control. The phases design asks for rehearse and `development` there. Which holds?
11. **A mocked instrument the run doesn't use:** does it stop a production run? The design says "a mock of any kind"; Y218 (6) judges calibration only on the instruments used.
12. **`measurements_linked_to_spec` fails the step, `verify_limit_configured` errors it.** Same outcome for both?
13. **How is a refused start kept?** You decided that Runs shows a start that didn't happen, with the reason (Y229). It is the one part of phases not built, because nothing in the data can hold it. (A) A run with no steps: nothing new, but it goes against "there is no run", and would count in yield. (B) The reason goes in the session's existing end reason: a new list, but it can't show the phase or the serial number. (C) A new event, "run refused", with phase, serial number and reasons. Suggested: C, because the person looking for the start needs all three.

### Smaller

14. **A run killed in its first second** leaves no record (42). Saving after the run starts and after each step starts would fix it; the cost is not measured.
15. **Part specs.** Confirm one sentence from 2026-11-16: a part characteristic is written like a limit, `nominal` with `tolerance_pct` or `tolerance_abs`. And how are min, typ and max written (open in Y230)?
16. **An attempt that both failed and errored:** does `when: failed` retry it? As built, no.
17. **Our own examples leave the supply on:** 18 published files, the README's first example included. Add a fixture that switches it off, which makes that example a few lines longer?
18. **Words.** "Reading" or "measurement" in the pages? Suggested: measurement, as the screens and commands say. The table of clashes is under "Words that clash" in [docs-redesign.md](docs-redesign.md).
19. **From the docs plan** ([docs-plan.md](docs-plan.md), "Questions for the owner"): prompt steps when a test path names every test; uneven windows and typical values; guardband on a one-sided limit; a misspelled name under `limits:`; a limit inside `verify()` that wins silently; a data folder on a network drive; a "Deploy and maintain" section; three renames and three splits; which operating systems we promise; the style guide.
20. **Two gaps in decisions already made:** does `null` also cancel an inherited `timeout_seconds` (Y218 (96) is older than that key)? Is it right that `when: errored` retries an empty reading (Y224)? As built, yes.
21. **Single issues that need a word:** 40, 60, 62, 91, 104, 110, 115, 128, 31, and the missing features 14, 15, 17.
22. **Built with the plain fixes, never asked:** `testerkit station check --station <name>` beside the plain name (Y136 gives the name only); `DuplicateMeasurementError` is no longer an `AssertionError`; three new kinds of column in a run's CSV report (`vector_index`, `retry`, `input_<name>`); every command finds the project's own modules as pytest does. A misspelled method under `mocks:` gives a warning, not an error, because a driver may add names when it starts (74). `-n` (tests in parallel) with a fixture that has several sites is refused, as it already is for a sequence: it ran every site three times, and let a mocked production run through. Keep all six? And one that was not built: results sent by a script keep their instruments on the run, so the HTTP API and the MCP server show none (`testerkit show -f json` does). Showing them needs a new key for the run: add it?
23. **Smaller, from the phases build:** where totals say how many runs had uncommitted files, when a phase allows them (not built); which mode STDF writes for phases other than `development` and `production` (now P); may the status message of a rehearsal start with "Rehearsal of production, saved as development" (Y218 (118)); should `testerkit validate` refuse a profile whose phase nobody declared (Y201)?
24. **From the bench pages:** should `q` in the debugger run cleanup, as Ctrl-C does (LAB-1)? Suggested: yes, or the supply stays on. Should a sequence say which parts it is for, as a fixture does with `parts:` (LAB-3)? Suggested: yes, optional; left out means any part. No ruling found on either.
25. **From the review of the decided fixes:** an instrument fixture in a test file, or in a module named in `pytest_plugins`, still replaces the station's instrument without a word. Y226 names only `conftest.py`. Extend it to any pytest fixture with the name of a station role? Suggested: yes, it is the same mistake. And: a results script that calls `abort()` now leaves a saved, aborted run (71). It follows from Y229, but no row says it. Keep it? Last: a test that calls `pytest.skip` right after `context.changed` still counts the change as made, so the next vector skips the setup. Y228 says it is forgotten when the vector breaks. Suggested: forget it after a skip too.
26. **From the concept pages:** should TesterKit know which sequences a product needs? Today nothing reports that a board never saw one of them. And what is "the same measurement"? The failure history leaves out the step when a reading has a characteristic; the Measurements screen doesn't.
27. **Run files outside a date folder (141).** A program can announce a run file that isn't in its date folder. The index then lists it until the next rebuild, and drops it without a word. Refuse such a file when it is announced? Suggested: yes. No ruling found.
28. **Checks in a shared, installed package (143).** After the fix, a passing `assert` counts as a judgement only in the project's own code. If a company keeps its checks in an installed package and a test does nothing else, the step is now done, not passed. A failing one still fails. Suggested: keep it so, and tell those users to use `verify`, which always counts.
29. **From the review of the batch:** should a choice given by a flag be refused when it isn't one of the choices (`--shift=evening` with day and night)? Today it is saved, also in production. Suggested: yes. And should an input with the same name as a sequence param be refused? Today the run's own record shows the input's value, while the steps ran at the param's. Y236 names it as a known limit. Suggested: refuse it.
30. **From the stop design** ([stop-design.md](stop-design.md), "Questions for the owner"), one at a time: a status value for a run that is cleaning up; `kill` on a `connect()` script (the open part of 3); stopping one site of several; what an assistant may do; a closed Windows console; `nohup`. Steps 1 to 3 are being built on `build/stop-when-starter-gone` and need none of them.
31. **The docs check in the test queue.** A commit that changes only text waits behind full test runs for a check that takes 3 seconds. Let that check skip the queue? Suggested: yes.
