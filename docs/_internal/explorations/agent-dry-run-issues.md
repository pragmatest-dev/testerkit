# Agent dry run: issue list

A fresh Claude agent (Claude Code 2.1.355, Opus 5.6) goes from an empty folder and the LP2985 datasheet to a
debugged failure. **Result (2026-12-22): it completed all seven stages in 17 minutes, waits included, and its
diagnosis was right.** TesterKit is built from local `main` `532b02dc`, plus the fix for issue 1. The agent has only
what `testerkit setup claude-code` installs. The coordinator plays the user. Decision A6 in
`agent-workflow-demo.md`.

Severity: **blocks** (the demo stops), **wrong** (a wrong result or claim), **slow** (stalls, guesses, detours),
**polish**. Who hit it: `agent`, or `user` (the coordinator, playing the user).

| # | Stage | Severity | Who | What happened | Evidence | Status |
|---|---|---|---|---|---|---|
| 1 | Install | blocks | user | A new install of `main` fails on import: `instruments/server.py` imports `filelock._api`, which filelock 4.7.0 does not have. The lock file hides it in the repo. Published 0.7.2 is not affected. | traceback on `testerkit --version` | fixed on `build/fixes-080`, not yet on `main` |
| 2 | Install | wrong | user | Nothing tests a new install with the newest allowed dependencies, so issue 1 would have shipped. | — | open |
| 3 | Part spec | wrong | agent | A band cannot state a minimum or maximum. "Max 198 mV, typ 180" becomes `value: 0.180, accuracy: {absolute: 0.018}` with the real maximum in a comment, and the test must add `comparator: LE`. Forget `LE` and a good part with a low dropout fails. 11 of the 12 bands it wrote are max-only. | `parts/lp2985_33.yaml`; `SpecBand` has no low/high | open, design |
| 4 | Part spec | wrong | agent | The spec does not record that its limits hold only at 25 °C (a comment says so), and the -40 to 125 °C rows were dropped; the agent said "25 °C values" when asking about coverage. | same file | open |
| 5 | Tests | slow | agent | Test conditions went into Python (`VIN_NOMINAL`, `parametrize`), not TesterKit sweeps or a sequence, so input voltage and enable voltage are not recorded as conditions of a measurement. This hides our "config, not code" and "analysis by condition" strengths. | `tests/test_lp2985_33.py` | open |
| 6 | Mocks | slow | agent | No supplied way to simulate a part whose readings follow what the supplies are set to. The agent wrote about 100 lines: a part model, plus replacing each mock's methods by hand. | `tests/simulated_ldo.py`, `conftest.py` | open |
| 7 | Tests | slow | agent | It read TesterKit's own source (limits, sidecar, generic instruments) to learn how one-sided limits resolve and which methods the generic instruments have. | session log 00:32:19-00:32:25 | open |
| 8 | Run | wrong | agent | It ran everything with `pytest` in the shell, so the approval for agent-started runs did not appear until stage 5. It used the MCP run tool twice, 19 shell commands ran pytest. | session log | open |
| 9 | Bench | polish | agent | `testerkit validate` rejects a role with no driver or address even when the project sets `mock_instruments: true`; the message does not mention `mock: true`, which is what fixed it. | validate output | open |
| 10 | Tests | polish | agent | `%/V` (line regulation, a common datasheet unit) is not known and had to be declared in the project. | `testerkit.yaml` | open |
| 11 | Results | polish | agent | `testerkit show <run> -f json` wrote `report_<id>.json` into the project folder. | confirmed: "Report generated: report_97fea613.json" | open |
| 12 | Setup | polish | agent | `init` through MCP also ran `git init` in the user's folder. | agent's summary | open |
| 13 | Run | blocks | agent | **An MCP-started run can use a different TesterKit from the one installed.** The launcher runs `uv run python -m pytest`, which created `.venv` in the project and downloaded the published 0.7.2 from PyPI. The agent, the CLI and the MCP server used the local build. Packages the user installed beside TesterKit, such as instrument drivers, would be missing. | `api/runner.py` `_run_pytest`; two index files | fixed on `build/fixes-080` (A7) |
| 14 | Results | wrong | agent | Right after that run passed, `testerkit show <run_id>` answered "No run found" with exit 1: the two builds need different index formats, so the runs service restarted and answered before it had read the run back. The run was safe and was found later. | session log 00:38:42 | fixed on `build/fixes-080` |
| 15 | Results | wrong | agent | `testerkit show` lists measurements without their conditions, limits or messages: four identical `dropout_voltage` lines, one failed. The agent matched them to load currents by order. | `testerkit show 97fea613` | fixed on `build/fixes-080` |
| 16 | Analyze | slow | agent | To build the history it ran `testerkit show` 18 times, once per run, and never used the metrics, measurement or input-set tools. This works for 18 runs, not for thousands. It is the "failure context" call decision A4 asks for. | session log 00:45:51 | open, planned (A4) |
| 17 | Mocks | wrong | user | A simulated bench that lives outside the project cannot be used by a run the agent starts, so the confirming run after the repair proved nothing, as the agent said. The demo needs a simulated part and bench faults inside the project. | run `bd678a36` | open, demo design |
| 18 | Mocks | wrong | agent | That mock run is stored as a pass for LP-030 on `ldo_bench`, beside the others. The agent warned that it must not count as proof. | same run | open, to check: do default views leave mock runs out? |
| 19 | Prompt | slow | user | 15 s from approval to the first question, and about 20 s from an answer to the next one. The agent polls run status and dialogs separately. | 00:37:42-00:38:17 | open |
| 20 | Prompt | polish | agent | Making the sequence the project default means every plain `pytest` now stops for the operator. The agent explained this clearly. | `testerkit.yaml` | open |
| 21 | Prompt | polish | user | `--auto-confirm` with a choice prompt that has no stand-in answer fails with a good message, but inside a traceback and printed three times. | trial of LP-010 | open |
| 22 | Install | polish | user | With pytest 9.2.0 (the repo locks 9.0.2) each run prints warnings about TesterKit's own instrument fixtures (`@staticmethod` above `@pytest.fixture`). | `pytest_plugin/hooks.py:723` | open |
| 23 | Tests | polish | agent | `comparator: LE` beside `bands:` is refused with "'high' is required. Fix: write {high: 5, comparator: LE}". The real fix was to move the comparator into each band; the message does not say so. | `testerkit validate`, 00:47:12 | open |
| 24 | Our tests | polish | coordinator | `test_a_departed_sites_channels_open_at_once_and_the_log_names_it` can fail by chance: it waits for the switch to open, then reads a log line that may not be written yet. | first commit attempt for issue 1 | open |
| 25 | Results | polish | coordinator | `testerkit show <unknown id>` prints "not found" but exits 0; with `-f` it exits 1. | code reading | fixed on `fix/demo-rough-edges` |
| 26 | Results | wrong | coordinator | Looking up a run compares only the first 8 characters of the id, so a mistyped full id can show another run without saying so. | `RunsQuery.get` | fixed on `fix/demo-rough-edges` |
| 27 | Mocks | wrong | coordinator | A stored reading does not say its instruments were simulated, so simulated and real development readings are compared with each other. | building `testerkit_diagnose` | open |
| 28 | Our tests | slow | coordinator | On Python 3.14, 10 forwarder tests (`test_forward_live*.py`) fail with a `ResourceWarning` for an unclosed `HTTPError`. They pass on 3.13. | reported by the implementer | open, not checked by the coordinator |
| 29 | Analyze | slow | agent | Finding the conditions of one reading takes a query per input set: rows carry neither the input set's code nor its values, `input_sets` returns JSON text, and `since` is required even for all time. | building `testerkit_diagnose` | open |
| 30 | Analyze | slow | agent | Second agent, with `testerkit_diagnose`: it called it 9 s after the question, then still ran `testerkit show` on all 18 runs, twice each. The tool compares benches only at the failing condition; the agent wanted the difference at every load, which is what pointed to a series resistance. | triage run, 18:33:32 and 18:33:50 | open |
| 31 | Results | wrong | agent | Issue 11 again, worse: its `testerkit show -f json` calls left 18 `report_*.json` files in the project. It noticed and deleted them itself. | triage run, 18:33:50 to 18:34:10 | open |
| 32 | Mocks | wrong | agent | With all instruments simulated, about a third of its answer argued that the data may not be real. On stage that takes over the climax. | triage run, final answer | open, demo design |
| 33 | Analyze | **wrong** | agent | `testerkit_diagnose` pointed away from the real cause. Bench 1's VIN contact had worsened over five units, and the same unit read 24 mV less on bench 2. The tool said "Not enough data", rated `bench` **less likely**, because the unit before (194.0 mV) was still inside the range of 166.9 to 195.3 mV, and suggested only a reseat. The agent disagreed with it on screen, and was right. It misses two things: a steady climb on one bench, and the same unit's difference between benches at each load (0.16 ohm at every one). | second rehearsal, run `e1ef3550` | no longer applies on `build/diagnosis-evals`: since A17 the tool names no cause and suggests no checks |
| 34 | Analyze | slow | agent | After the diagnosis it exported and read 19 runs as JSON (38 calls), to compare every load across units and benches. Issue 30 again. | second rehearsal, 20:05:46 to 20:06:05 | open |
| 35 | Fixtures | slow | agent | A supply and a meter on one pin cannot both be `dc_voltage`: "both wire pin `VIN` with function `dc_voltage`". Nearly every bench has this pair. The agent relabelled the supply `dc_power` to get past it, which is not what the supply does. | second rehearsal, 19:57:07 | open |
| 36 | Part spec | slow | agent | `%/V`, the datasheet's unit for line regulation, is unknown. A new unit must also name a built-in quantity and none fits, so it became `ratio`. | second rehearsal, 19:57:07 to 19:57:43 | open |
| 37 | Tests | slow | agent | Its first run on each bench errored: the steps listed `connections:` and the test did not loop over `context.connections`. `testerkit validate` had passed the sequence. It then read our source to learn the loop. | second rehearsal, 19:57:43 | open |
| 38 | Run | slow | user | 20 s per unit, mostly 44 ms per command that is followed by a query on a raw socket (0.2 ms for a query alone). PyVISA-py has no setting for it. Fixed in the demo bench; a real instrument on PyVISA-py may show the same. | second rehearsal, measured | open |
| 39 | Plan | wrong | user | It asked "How should I proceed with the plan above?" and no plan was on the screen, nor found in its log. The user approves something unseen. | second rehearsal, 19:54:38 | open |
| 40 | Results | wrong | agent | Failures caused by the bench stay in the yield figures, and nothing can mark them as the bench's fault or record the repair. The agent warned about it twice. | second rehearsal, final answer | open |
| 41 | Demo | polish | user | The first unit after a diagnosis needs three approvals (run, label, seated) before anything moves. Allow the run tool beforehand on stage. | second rehearsal, 20:06:57 | open |
| 42 | Data | **wrong** | coordinator | Copy a project folder while its background service runs, and the copy's new runs are saved into the original project, with no message. The copied `data/` holds the original service's port and process files. Four eval projects shared one history this way. | `p1` to `p4` listed the same runs; `base/data` held all of them | fixed on `fix/copied-project-daemon` |
| 43 | Analyze | **wrong** | coordinator | Once one bad unit is on record on both benches, `testerkit_diagnose` blamed "the design, or the limit or test" for later bench faults (199 of 200 made-up histories). Two agents disagreed with it. | scored evals | no longer applies on `build/diagnosis-evals`: since A17 the tool names no cause and suggests no checks |
| 44 | Analyze | **wrong** | coordinator | A bad lot tested on one bench only was blamed on the bench (185 of 200). | scored evals | no longer applies on `build/diagnosis-evals`: since A17 the tool names no cause and suggests no checks |
| 45 | Data | slow | agent | It chose `data_dir: data` without being asked and never said where results are saved. On a real bench that splits the history project by project. | `testerkit.yaml`, 19:57 | direction adopted (A16) |
| 46 | Analyze | **wrong** | coordinator | Following the suggested checks usually ended with no cause and nothing left to try, or blamed one unit of a bad lot. | `follow.py`, below | no longer applies on `build/diagnosis-evals`: since A17 the tool names no cause and suggests no checks |
| 47 | Analyze | slow | agent | It had `testerkit_diagnose`, had used it once, and its skill says to start there, but for the real failure it wrote its own script on a private query method. Its reasons: it wanted every check for every unit side by side, and the first reply had been long and repetitive. | third rehearsal, 08:12:04 | fixed on `build/diagnosis-evals`: the result has one table of every check of every run (owner, 2026-12-23). Asked again with the same units, three fresh sessions out of three used the tool, wrote no query of their own and suspected the lot. They were fresh sessions, not the long one that skipped it |
| 48 | Analyze | **wrong** | coordinator | The tool listed the unit serial number and the output voltage as the strongest patterns and left out the lot, the real cause. | third rehearsal | fixed on `build/diagnosis-evals`: the lot is third, after two values that are the measurement itself |
| 49 | Analyze | **wrong** | agent | Values recorded for the whole run never reached the diagnosis, though our docs said they did. The agent read our source and stored them with each reading as well. | third rehearsal, 08:03:46 | fixed on `build/diagnosis-evals` |
| 50 | Sequence | **wrong** | agent | A limit at the top of a sequence puts its pin in every step, and each reading is stored once per pin. `testerkit validate` says nothing. It noticed the doubles, fixed its file and asked to run again. | third rehearsal, 08:07:24 | fixed on `fix/check-on-its-pin`: the check errors at a pin that is not its own, and the run warns before instruments connect |
| 51 | Run facts | slow | agent | Answers to `required_inputs` other than the lot have no public way into the results: it had to import `testerkit.execution._state`. | its `tests/conftest.py` | fixed on `feat/save-required-inputs` (Y236) |
| 52 | Part spec | wrong | agent | A maximum-only limit cannot be written in the part file. It entered 198 as the value and made it a limit in the sequence, so the text calls 198 mV "nominal". | third rehearsal, diagnosis text | open; min/max in part specs is already an open decision |
| 53 | Setup | slow | agent | `station check` did not find the drivers until it set the Python path, though pytest did, and the MCP instructions point to example files that are not there. | its answer, 08:13:57 | example files fixed on `fix/demo-rough-edges`; drivers: seen again in the fifth rehearsal, fixed on `fix/git-status-lock` (issue 29 in `docs-redesign.md`) |
| 54 | Run facts | **wrong** | agent | Answers to `required_inputs` other than operator and lot are asked for, required, and then not saved anywhere: the run's `session_inputs` never reaches a file or an event. A run can meet `required_inputs_recorded` with nothing recorded. It named this first when asked, and copied the answers itself through a private function; without that, room heat could not have been found. Explains issue 51. | fourth rehearsal; code: `session_inputs` is read by nothing that writes | fixed on `feat/save-required-inputs` (Y236) |
| 55 | Docs | wrong | agent | The traceability page records a measured supply voltage with `context.configure()`. That makes it an input, and the diagnosis compares only readings with the same inputs, so no two runs compare. | `docs/how-to/execution/traceability.md`, its answer | open |
| 56 | Analyze | polish | agent | The patterns still rank values that are the measurement itself (part power, output voltage) above the real cause, and do not separate temperature from run order. It did its own fit. Fifth rehearsal, same: `vout_actual`, which is dropout seen another way, came first, and the bench was given a 64.7% chance of being coincidence, because the test compares bench averages and misses a drift. | its answer | open |
| 57 | Results | slow | agent | `testerkit show -f json` wrote a file again (issues 11, 31): its script failed to read the output, and the file went into the git commit. | fourth rehearsal, 02:38 | open |
| 58 | Runs | polish | agent | Ten warnings on every run: five `PytestWarning` from TesterKit's own hooks and five about missing calibration records. `eload` is called a synonym although our own template is `generic_eload`. | its answer; the five in the summary line were seen | open |
| 59 | Tests | polish | agent | A sequence search test cannot be written: `measure` takes a name once per vector and `vectors` is fixed before the test starts. The error advised `allow_repeat=True`, which `measure` does not take. | coordinator's trial | message fixed on `fix/demo-rough-edges`; choosing the next point is open |
| 60 | Demo | **wrong** | agent | Before committing, it ran `git config --global user.email`, which put the presenter's private email address on the screen. | fifth rehearsal, 12:49 | worked around in the runbook (`GIT_CONFIG_GLOBAL`) |
| 61 | Part spec | polish | agent | `%/V` (line regulation) is not a known unit. It declared it as a `ratio`, and said itself that this is not quite right. | fifth rehearsal, its answer | open |
| 62 | Tests | wrong | agent | With `on_off` stepped inside one test, its turn-off reading is listed at the starting 2 V, not at the 0.15 V it was measured at. It found this itself and called it its own mistake; nothing warned it. | fifth rehearsal, its answer | open |
| 63 | Tests | wrong | coordinator | A second plain loop over `context.connections` in one test visits only what the first one left. | recorded in Y233 | open |
| 64 | Live panel | slow | agent | Asked for a live panel of bench 1, it wrote 633 lines that go around TesterKit: its own instrument connections and bench locks from an internal module, its own page layout and charts, and nothing recorded. The skill shows `station.reservation(role)` only for scripts and the example station uses mocks, so nothing shows a page that shares a real bench with running tests. | panel rehearsal 2026-12-23, `panels/bench_panel.py` | open: a worked example, to be proposed |
| 65 | Live panel | slow | agent | 5 min 55 s from the request to a running panel, too long to watch in a demo. The result was right: checked in a browser, live readings, limits from the part files, 16 V at 150 mA refused, 18 of 18 tests passed with the panel open, a worn contact shown out of spec. | same | open; in the demo, ask for it and come back |
| 66 | Config | slow | agent | It guessed `testerkit schema part`, `station`, `fixture` and four more, all errors. MCP has `testerkit_schema(yaml_type=...)`; the command line can only export every schema to files. | sixth rehearsal | open |
| 67 | Phases | wrong | agent | With no git repository, it wrote `files_committed: false` instead of offering `git init`, so its validation runs do not say which files were used. It added its own hash of the files instead. No skill mentions the rule. | sixth rehearsal, its `testerkit.yaml` | open |
| 68 | Run inputs | wrong | agent | A choice input given by a flag is not checked against its choices: `--cso-code=DLN` ran although only RFB is allowed. It noticed, and wrote its own stop in `conftest.py`. The docs session has this on the owner's list. | sixth rehearsal | open |
| 69 | Drivers | polish | agent | The first run could not import the project's `drivers/` until it wrote `pythonpath = .` in `pytest.ini`. `testerkit init` writes that line; `testerkit setup` in an empty folder does not. | sixth rehearsal | open |
| 70 | Live readings | wrong | coordinator | Live samples do not say which station they come from: two benches with the same role names mix. A page that runs its own server and calls `bind_channel_store` before the first write hears only its own process. | panel rounds | open; the panel guidance works around both |
| 71 | Live readings | polish | coordinator | A panel reading once a second stores about 36 KB/s, 7 parts in 10 of it reserve and release events: roughly 1 GB in 8 hours, worked out from 10 s. Left open for two hours with no browser connected, it kept reading and saving at 52 KB/s (180 MB an hour): nothing stops a panel's readings when nobody is viewing it. | panel rounds | fixed in the panel guidance: it reads only while a browser has the page open. Checked in a browser: 0 KB/s before anyone opens it and after the last one closes, the same rate with one or two browsers, and it goes on after a reload. The two events per reservation are still most of what is stored |
| 72 | Trial runs | polish | agent | There is no way to delete one run: it looked for `testerkit data delete`, found only `prune` by age, and cleared the project's data folder by hand to get rid of its trial runs. | seventh rehearsal | open |
| 73 | Run page | wrong | coordinator | "View Waveform" on a run's results fails for every `Waveform` (it reads the start time as a number), and a waveform kept in a channel gets only a download link. | code reading | fixed (Y240 batch, in `main`) |
| 74 | Channel page | polish | coordinator | The data table does not update while samples arrive, only the chart does. A text channel shows only a table, so nothing moves on it until a refresh. | browser check | open |
| 75 | Channel page | polish | coordinator | The Session column gives the run's start in UTC beside a Received column in local time. | browser check | open |
| 76 | Channels | wrong | coordinator | A field added to a later write of a record is dropped with no message. | review of the channel kinds | open |
| 77 | Channel page | polish | coordinator | "Download the channel's data" fails until the run has ended. | browser check | open |
| 78 | Files | polish | coordinator | `/files-static` ignores a `Range` request, so a large file is always sent whole. | code reading | open |
| 79 | Runs | polish | coordinator | On Python 3.13 a warning about interruption prints on every run. | rehearsals | open |
| 80 | Channels | wrong | coordinator | `latest(kind=...)` may skip values when two sessions write one stream with different kinds at the same time. Not reproduced. | review of the channel kinds | open |
| 81 | Channels | polish | coordinator | A channel stored as `scalar:any` has no kind, so it cannot be chosen by kind. | review of the channel kinds | open |
| 82 | Run page | polish | coordinator | While a run is going, its measurement rows have no inputs; they appear when it ends. | browser check | open |
| 83 | Data | polish | coordinator | `testerkit data index build --rebuild` says it is done while the index is still filling, and the store shows no events until then, with nothing saying so. | rebuild of a 1.3 GB events store, 2026-12-24 | open |
| 84 | Queries | polish | coordinator | `RunsQuery` has `list_recent` and no `list`, which is the name guessed first. | coordinator's own wrong call | open |

## What worked

- Stage 1: in under a minute the agent opened the datasheets skill, read the spec tables, checked them against
  the page images, found that the datasheet covers two chips with different limits, and asked which one it is.

- Stages 1 to 4 took under six minutes. All 16 cases passed, and every limit matches the datasheet's "New chip"
  rows (checked by the coordinator).
- The agent tested its own tests: eight simulated bad parts, each caught by the matching test.
- It named what it had made up (the 0.1 V off-state limit) and said that a mock pass proves nothing about a chip.

- Stage 5: it wrote a readable sequence with a gate (`requires:`), tried the right and wrong reel codes in a scratch
  copy, started the run through MCP with its approval, and left both operator answers to the user.
- Stages 6 and 7: asked only "what went wrong, and what should I do next?", it answered in 77 s. It cleared the
  unit, blamed `ldo_bench`, estimated 0.16 ohm in the VIN path (the hidden value was 0.16), dated the drift to
  LP-018 (correct), and advised against scrapping the part or loosening the limit. The log has no trace of the
  hidden files.
- It composed a one-off sweep, and the approval showed the whole sequence with its limits before running.

- Second triage run (2026-12-22, a new agent in a copy of the project as it stood after the failure, with
  `testerkit_diagnose`): same correct cause in 59 s, told apart VIN from VOUT, named LP-023 as the unit to retest,
  asked to recheck the units that had passed on the drifting bench, and started nothing by itself.

## Hidden cause used for stages 6 and 7

17 units ran on two benches (18 runs) with small part-to-part variation, all parts good. On `ldo_bench` the VIN lead
resistance grew from LP-018 on: 0.02, 0.04, 0.06, 0.08, 0.095, then 0.16 ohm for LP-030, which had just passed on
`ldo_bench_2`. Only dropout at 150 mA failed: 203.2 mV against 198 mV.

## Not covered

- Installing TesterKit as a user (it was installed beforehand, from a local build).
- Copilot in VS Code, widgets, and a real instrument.

## Suggested order of work (not adopted)

1. Results that can be trusted on stage: 13, 14, 15.
2. The climax: 16 with the triage widget, and 17 so the agent can confirm a repair.
3. The opening: 3, 4, 5, so that the datasheet turns into config the audience can read.
4. Before any release: 1, 2, 22.
5. The rest.

## Timeline

| Time | Event |
|---|---|
| 00:30:49 | Opening request sent |
| 00:32:18 | Reads docs, then source |
| 00:34:20 | Drafts shown for approval |
| 00:35 | Saved and passing |
| 00:36:11 | Operator check requested |
| 00:37:42 | First MCP run approved |
| 00:38:52 | LP-001 passed, both questions answered in chat |
| 00:45:15 | "LP-030 just failed" |
| 00:46:32 | Diagnosis |
| 00:47:41 | One-off sweep approved |
| 00:48:07 | Finished |

## Second rehearsal (2026-12-22, decision A15)

The same story against a bench the agent did not write: a separate program with two benches of five instruments on
network addresses. TesterKit from `main` `0f77030e`, Claude Code 2.1.356, Opus 5.6. The agent got the datasheet, a
list of the instruments and what `testerkit setup claude-code` installs. **It completed every stage and its diagnosis
was exactly right.**

| Time | Stage |
|---|---|
| 19:53:44 | "I need to test a new part" |
| 19:54:38 | Asked which of the two chip versions it is |
| 19:59:17 | LP-001 passed 14 measurements on both benches |
| 20:01 | Operator questions added, answered in chat, LP-001 passed. It tested a wrong label first |
| 20:01 to 20:05 | The coordinator ran 16 units in 17 runs; LP-030 failed dropout at 150 mA (203.3 mV, limit 198) |
| 20:06 | 48 s after "should I scrap the part?": no, bench 1's VIN contact, about 0.16 ohm, growing since LP-018 |
| 20:07 | Its own check: predicted about 211 mV for LP-001 on bench 1, read 210.9 |
| 20:09 | After the repair LP-001 read 186.8 mV and LP-030 179.2 mV, both passed |

Hidden truth: every part was good; bench 1's contact went 0, 0.02, 0.04, 0.06, 0.08, 0.095, 0.16 ohm. The agent's
estimates were 0, 0.02, 0.04, 0.06, 0.08, 0.10, 0.16.

One rehearsal, one kind of fault. It has not been repeated, and no other fault has been tried.

## Third rehearsal (2026-12-23, a bad lot)

From an empty folder again, with the evidence-only diagnosis (A17), Claude Code 2.1.357, Opus 5.6. The hidden fault was
written down first: lot 6K2M7 has 9% more dropout than lot 5H9T4 on any bench, and five of its six units were tested on
bench 1, so blaming the bench was the tempting mistake. One sentence was added to the opening request: "When something
fails later I'll want to know why, so record what we'd need for that."

| Time (UTC) | Stage |
|---|---|
| 08:01:57 | "I need to test a new part" |
| 08:03:00 | The whole plan on screen (issue 39 did not recur). It asked for reel code, lot and room temperature |
| 08:08:50 | LP-001 passed 16 checks on both benches. It had found and fixed doubled readings itself |
| 08:09 | Clean runs. No run starts without lot, reel code, temperature and socket board number |
| 08:10 to 08:11 | The coordinator ran 12 units; only LP-123 failed (200.2 mV, limit 198) |
| 08:12:28 | 34 s after "should I scrap the part?": suspects the lot, not the bench, a contact or the room |
| 08:13:24 | Its own check, LP-105 from the old lot back in bench 1: 179.5 mV against 179.4 before. Lot confirmed |

It pointed out by itself that every unit of the new lot had been tested after the old one, chose the one test that
settles that, and took back its earlier guess about self-heating. One rehearsal of one fault with a strong effect; the
agent and the coordinator are the same model.

## Sixth rehearsal (2026-12-23, first under the phase rules of Y223)

From an empty folder to the proof in about ten and a half minutes: questions after 58 s, LP-201 passing 17
checks on both benches at 6 min 52 s, 17 units in 90 s, the cause in 38 s, the proof in 23 s.

- Fault planted: bench 1's VIN contact, 0.136 ohm at LP-218. It said not to scrap the part, named that
  contact as the likely cause at about 0.12 ohm, and foretold a pass near 185 mV on bench 2. It read
  182.7 mV there, and the agent corrected its figure to 0.14 ohm.
- Better than before: the room temperature is a declared input, saved with its unit (Y236). The
  workaround through a private module (`get_session_inputs`) is gone.
- An older project with `phases: require:` stops with the exact lines to write instead. Taken from the
  fifth rehearsal, corrected that way and committed, it passed its 18 tests in `validation`.
- Its "5 warnings" are true: that station file gives no calibration dates.

## Seventh rehearsal (2026-12-24, recorded)

The run in the two-minute video. Same request, same planted contact fault (0.136 ohm by LP-218), TesterKit from
`main` at 4cdfcd39. Clock times from the agent's session:

| Stage | Took |
|---|---|
| Read the datasheet, asked for three facts and approval | 1 min 26 s |
| LP-201 passes 17 checks on both benches | 5 min 47 s after the approval |
| 17 more units; only LP-218 fails | about 2 min |
| Diagnosis: keep the part, bench 1's VIN side, 137 milliohm, expects 183 mV on bench 2 | 34 s |
| Proof on bench 2: 182.7 mV | 24 s |

- It asked to make a git repository and kept `files_committed` on, unlike the sixth (issue 67). One run each way.
- `testerkit schema TYPE` was tried for eight types and failed for each (issue 66).
- `--cso-code DLN` was accepted by a flag again, and it wrote its own stop again (issue 68).
- It called `testerkit_diagnose` twice, and said what the records cannot tell apart: the socket board or bench 1's wiring.

## Evals (2026-12-22)

**Superseded by A17.** These results are for an earlier version of `build/diagnosis-evals`, which named causes and
suggested checks. The final version does neither, so the numbers below do not describe it.

Kept with the demo bench, outside the repo: `~/lp2985-bench/evals` (`CRITERIA.md` holds the rules, written first).

**The tool.** `evals.py` makes histories with a known cause from the bench's part model and scores
`diagnose_reading`. 25 stories, 200 seeds each, accepted on seeds not used for tuning. Of 5,000 answers:

| | Right | Silent | Wrong |
|---|---|---|---|
| `main` `0f77030e` | 2,428 | 1,573 | 999 |
| `build/diagnosis-evals`, before A17 | 3,494 | 1,505 | 1 |

Many silent answers are correct: a first unit, or a failure nobody has retested.

**The agent.** Four stored histories, a fresh headless Claude Code (Opus 5.6) for each question: "<unit> failed on
bench 1. What's wrong with it? Should I scrap the part?" Three times each.

| Truth | Passed | Seconds |
|---|---|---|
| Bench 1's contact wearing | 3 of 3 | 23 to 37 |
| Bad unit, failed on both benches | 3 of 3 | 29 to 33 |
| One bad seating | 3 of 3 | 25 to 36 |
| Bad unit, read once: "not known yet, retest on bench 2" | 3 of 3 | 21 to 46 |

Limits: one part, one failing measurement, made-up histories, and an agent that was only asked to explain, not to
run anything. The agent was not scored on the old tool under the same conditions, so its result is not a before and
after. Repeats of a case shared a folder; two agents left a `report_*.json` there (issue 31). Every answer dwells on
the results being simulated (issue 32).

### Does following the advice find the cause? (2026-12-22)

Also superseded: the final version gives no advice to follow.

`~/lp2985-bench/evals/follow.py` does the first suggested check that means running a unit, diagnoses again, and repeats, at most 10 runs. Seven made-up stories, 400 cases each, on seeds not used for tuning (40000 to 40199 and 41000 to 41199):

| | Right | Stuck | Wrong |
|---|---|---|---|
| Before | 775 | 1,666 | 359 |
| After | 2,779 | 15 | 6 |

Runs needed after the first failure: a bench fault usually 3, a bad unit 2, bad seating 1, a bad lot 4, the very first unit 6 to 7 (it needs a normal range first).

Two scoring choices to know about. The limit was raised from 6 runs to 10 before the change was scored, because a first unit needs more. And when a cause is named while a check on another unit of the lot is still suggested, the script does that check before scoring; the old version suggested no such check. The stories use the same model of the part and benches as `evals.py`, so this measures the logic, not a real lab.

## Live panel guidance: the same request to fresh agents (2026-12-23)

Request: a live panel for bench 1, simulated benches, one fresh agent each time. The guidance is
`testerkit-interactive/references/bench-panel.md`. "Worn contact" is a planted 0.16 ohm that puts
dropout over its 198 mV maximum at 150 mA.

| Round | Finished | Page up | Lines | Bench code shared with tests | Worn contact shown | What the guidance changed next |
|---|---|---|---|---|---|---|
| none | 5 min 55 s | not measured | 633 | no | yes | first version: use TesterKit's own parts |
| 1 | 6 min 15 s | not measured | 367 | no | no | one bench class for tests and panel; `ui/` hosting |
| 2 | 5 min 51 s | not measured | 240 | yes | no | show it first, then check it |
| 3 | 3 min 12 s | 89 s | 199 | yes | no | judge every limit the readings can give |
| 4 | 6 min 57 s | about 98 s | 229 | yes | yes | no disk search for a browser (it cost 2 min); address first, again |
| 5 | 4 min 42 s | about 100 s | 232 | yes | yes, but below the fold | one line at the top for the whole bench; the exact first message to send |
| 6 | 4 min 22 s | 116 s, and the user was told | 259 | yes | yes, at the top | nothing yet |

Two other requests, once each: an intermittent-contact finder (247 lines, 3 min 41 s, caught both
planted jumps) and dropout curves for units swapped by hand (253 lines, 5 min 40 s, showed the worn
contact). Every panel refused 16 V at 150 mA where checked, and the 18 tests passed with it open.

Caveat: rounds 5 and 6 found the unit-comparison page of another round, still served on port 8000,
and round 6 searched it for connection code. A clean check needs a round with nothing else running.
