# Coverage check: the decisions and the ideas

Sources: the decision registry (Y1-Y220, all 202 parts of Y218) read in full; the redesign log read in full; docs/48 entries dated 2026-12-13 to 12-22 read in full, **earlier docs/48 entries by headline only**. Code: checkout at 2ee6bd5f. Every "built" claim was read in the code or a published page; **nothing was run**. Paths under `src/testerkit/` unless they start with `docs/`. Drafts read: mock-instruments, operator-prompts, order-dependencies-and-stopping, outcomes, profiles, record-a-value, retries, sequences, serial-numbers-and-calibration, stations, sweeps, learn 5 and 8. The other learn drafts, compare-runs and find-flaky-tests were only searched for phases and Ctrl-\\.

Verdicts: COVERED, HIDDEN (page exists in the plan, its "Answers" line does not say so), THIN (page states the rule, leaves out reason, exception, default or consequence), MISSING (new page), REFERENCE ONLY.

## 1. MISSING: new pages, ranked by harm

### 1.1 "Phases: what a run is for" (Fundamentals, after Outcomes)
Question: "What does development or production change, and why isn't my run counted?"

| What it must say | Decision | Built? (where) |
|---|---|---|
| A phase says how much the run's data must prove. Default is `development`, with one requirement: a `verify` needs a limit | Y124, Y185 | yes, `execution/phase_policy.py` |
| Any other name gets three requirements: a unit serial, a limit on every `verify`, all required inputs | Y185 | yes |
| Any name is accepted. A misspelled phase gets those three, **not** the list you wrote for `production`, so calibration is not required (section 6, bug 1) | Y185 | yes, `phase_policy.py:82`; read, not run |
| A `require:` list replaces the built-in one; the start of the run names what you left out | Y185 | yes |
| All seven requirements, and when each is checked (before step 1, or after a step) | Y44, Y93, Y185 | yes, `models/project.py` |
| A profile picks the phase but cannot loosen its requirements | Y18, Y152 | yes |
| Metrics hides development runs only while other phases have runs | Y205-Y207 | yes, `analysis/steps_query.py:330`, `ui/pages/metrics_page.py` |
| Through the Python client the phase is only a label; nothing is checked | Y50 | yes, `docs/reference/runtime/client.md:68` |
| Today, mocks, auto-confirm or uncommitted changes save the run as `development` | Y152 | yes, `execution/profiles.py` `decide_test_phase` |
| **After it is built:** the run keeps its phase; those facts become flags; `phases.<phase>.refuse` stops a run that has one | owner 2026-12-22 | no |

Why a page: today this is a section of `docs/reference/configuration.md`, and two published pages define a phase differently (configuration.md: how far the data can be trusted; `docs/reference/cli.md:819`: a "maturity tier"). Production runs stays the checklist and links here. Write it once the flags are built, or it is rewritten at once.

### 1.2 "Stop a run safely" (Run and operate)
Question: "How do I stop, and what state is the bench in afterwards?" It could be a widened "Order, dependencies and stopping", but an operator will not look in Build tests.

| What it must say | Decision | Built? |
|---|---|---|
| Press Ctrl-C once. The test is interrupted, its own `finally` finishes, cleanup runs, the run is saved as terminated | docs/48 12-18 to 12-22; Y218 (185), (197), (198) | yes, `pytest_plugin/sequence_cleanup.py` |
| Pressing it again does not skip cleanup. Reason, from the owner: "What if a user spams stop because things feel frozen?" | same | yes |
| Ctrl-\\ ends it now and **skips cleanup**: outputs can stay on. The run is aborted | same | yes; published in four pages, in none of the drafts |
| Terminated does not mean safe: look at the bench | same | text only |
| Safe states belong in `cleanup:` or a fixture's teardown, not at the end of a test | same | yes |
| Windows: no Ctrl-\\; stopping a multi-site run ends the sites without cleanup | same | yes, multi-uut-testing.md:181 |
| Python 3.13: a stop can skip a `finally` in a function with a `while` loop | Y218 (198) | yes, `pytest_plugin/helpers.py:1070`; in no published page or draft |
| `testerkit stop` | decided | **not built** |

### 1.3 "Keep, move and clean up your data" (Run and operate)
Question: "Where is my data, what may I delete, and why did a run disappear?"

| What it must say | Decision | Built? |
|---|---|---|
| Which folder is in use, in order: `--data-dir`, `testerkit.yaml`, `TESTERKIT_HOME`, the default | Y140 | yes, `data/data_dir.py` |
| `promote` moves a learning project to the shared store. It copies, never deletes, skips starter runs, and changes `testerkit.yaml` | Y157 | yes, `cli/data_cmd.py` |
| `prune` needs an age and a store. A bench that uploads keeps what has not been sent; one unreadable run file stops files and channels being pruned at all | Y218 (158)-(187) | yes, `data/retention.py` |
| Runs saved through the Python client are never uploaded | same | yes, `retention.py:100` |
| Runs that disappear after an upgrade are still on disk, in a format this version does not read | same | yes, data-stores.md |
| Refused runs: `testerkit runs --refused`, `runs add-again` | same | yes |

The facts are spread over managing-sessions.md, cli.md, data-stores.md and tutorial 09. "Where your data goes" explains the layout; it does not answer what to keep.

### 1.4 "Run tests in CI" (Connect other tools)
Question: "How do I run with nobody there and no hardware?" Could be a section of Run tests; I would make a page, since software engineers search for it by name.
Contents: mock instruments; `--auto-confirm` with stand-in answers (Y75, Y218 (112), (120)); with `CI` set, an unanswered prompt fails at once, elsewhere it waits (`prompts/core.py`); these runs count as development today; do not trust the exit code alone (issues 28 and 38); add outputs to `.gitignore` (issue 32).

## 2. HIDDEN: say it in the "Answers" line

| Page | Answer to add | Decision | Built? |
|---|---|---|---|
| Run tests | How the station, part, fixture, sequence and profile are picked. The only file is used for hardware; a second file makes it an error, not a silent change | Y96, Y119, Y132, Y139, Y167, Y178 | yes |
| Run tests | Giving a test path drops `default_sequence`, with its limits, sweeps and retries (editor "run test" buttons do this) | Y219, Y220 change it, not merged | today's behaviour, `pytest_plugin/helpers.py:507-574` |
| Where a setting comes from | Merged by name: limits, params, prompts, auto_answers. Replaced whole: sweeps, mocks, retry, characteristics, connections. `null` removes one, `[]` clears | Y79, Y209, Y218 (94), (190), (194) | yes, `execution/profile_steps.py:587` |
| Yield and metrics | A unit's first and last result are counted per part, serial, phase and sequence, so renaming a sequence starts a new first pass; another bench is still a retest; errored runs count against yield; days are station days | Y205-Y207 | yes, `analysis/measurements_query.py` |
| Runs, steps, vectors, measurements | Names are identity: rename a step or measurement and its history starts again | Y21 and others | yes |
| Shared instruments; Test several units at once | A shared instrument is waited for without limit; the wait covers this PC only; it is held through retries and sweep values; opposite order is refused | Y218 reservation parts | yes |
| Parts | A reported part number or revision checks your choice, it does not make it | Y41, Y198 | yes, `execution/identity.py` |
| Results from LabVIEW, TestStand and scripts | Phase is a label, nothing uploads, and `abort()` returns the run **without saving it** | Y50 | yes, `client.py:347`; `abort()` is in no published page |
| AI agents | An agent cannot auto-confirm on real instruments. An agent with a shell can get round this, so it is not a safety barrier | Y112 | yes, `execution/agent_launch.py` |
| Stations | Delete the machine id before imaging a PC, or the copies share one identity | docs/48 | yes; only in a comment in `data/data_dir.py:88` |
| Operator UI tour | It has no login. It listens on this PC only until you pass `--host` | none found | yes, `cli/serve_cmd.py`; only in api.md:264 |
| Test context | `level="run"`, for a value that belongs to the whole run | Y153 | yes, fixtures.md:227 |
| Traceability | Each run keeps the settings it used, with secrets removed | Y218 | yes, sessions.md:46 |
| Capabilities and matching | Names must match exactly; `unchecked` is not a pass; band coverage is opt-in | Y93 | yes |

## 3. THIN: ranked by harm

Pages are the drafts unless marked.

| # | Page | Missing part | Decision, and its reason in plain words |
|---|---|---|---|
| 1 | Sequences | "A step can replace one" does not say the limit is replaced whole: write only `low` and there is no high limit. Profiles does say it. Neither gives the reason | Y79: one override rule everywhere |
| 2 | Sequences | The test-path trap from section 2: a path leaves the sequence, its limits, sweeps and retries out | Y219 |
| 3 | Operator prompts | The example has `requires: [seat_board]` with no explanation. A wrong answer fails its step but the run goes on; `requires:` is what protects the steps after it | Y75 |
| 4 | Order, dependencies and stopping; Outcomes | Ctrl-\\ skips cleanup, so outputs can stay on. Outcomes says "killed" but not how a person causes it | Y218 (185), (197), (198) |
| 5 | Order, dependencies and stopping | A step timeout does not cover waiting for a shared instrument, or for an operator | Y218 (199) |
| 6 | Order, dependencies and stopping | Why a skipped step does not meet `requires:` (nothing was proved), and that a pass in an earlier run does not count | Y162, Y19 |
| 7 | Outcomes | Errored runs count against yield. Why terminated outranks errored: otherwise the record hides that a person ended it | docs/48 12-18 |
| 8 | Serial numbers and calibration | An instrument whose identity does not match stops the run in every phase, development included. Only the instruments a run uses are judged. The maker is recorded but not compared, because makers change names | Y41, Y198, Y218 (6) |
| 9 | Order, dependencies and stopping | Why a missed limit carries on and an error stops: after an error the next reading means nothing. Learn 5 has it, the topic page does not | Y218 (190) |
| 10 | Mock instruments | The full order that decides mocking: flag, environment, profile, project file | Y73 |
| 11 | Stations | The time zone decides which day a run counts in, and a copied file brings the old zone. A file used only as a base is not a station | Y167 |
| 12 | Stations | Why instruments connect before step 1, and only those the run uses: "I don't like the surprise of a step ending a run perhaps hours into it" | Y198 |
| 13 | Profiles | Why a profile belongs to one sequence: "if we can't clearly set steps in a known fashion then what is the point?" | Y118 |
| 14 | Sequences | Parameters do not reach a called sequence by name, because the same name can mean something else there | Y21 |
| 15 | Operator prompts | A confirm ignores text a scanner sent early. Past answers are offered, never for a serial | Y218 (119) |
| 16 | Limits (published) | No guardband per phase, because it is sized to each measurement's uncertainty | Y82 |
| 17 | Retries | A shared instrument stays reserved through every retry | Y218 |
| 18 | Record a value | An unknown unit only warns; a value can belong to the run instead of the step | Y153 |
| 19 | Sweeps | What happens when `step` does not land on `stop` | Y11 says it is an error; **I did not find the check in the code, verify first** |

## 4. COVERED
Order of steps and `requires:` basics; retries basics; sweeps that multiply or step together; prompts in CI; outcomes list; calibration dates and `testerkit asset cal`; recording and judging values; production requirements in Learn 8; that a written `require:` list replaces the built-in one (Serial numbers draft); that a profile's top-level `on_fail` applies only to steps that do not say (Profiles draft); bands and limits by condition; reservation reasons (published multi-uut-testing.md).

REFERENCE ONLY: `marks:` on a step (Y128); API paging and error format; stream identity; config hash definition; index commands.

## 5. What I would not write
- File formats, indexes, background processes, locks: internals.
- Cloud cost and storage decisions: not the user's concern.
- Old names (Y52-Y115): the load errors name the replacement.
- Measurement uncertainty and test-uncertainty ratio: deferred.
- Only after it is built: run flags and `refuse:`, `testerkit stop`, `sequence show --resolved`, retry `when:`, Y219/Y220 selection, expected failure recorded as passed, prompt images.

## 6. Problems found (checked against issues 1-68)
1. **New. Can pass a bad unit.** A misspelled phase name (`--test-phase prodcution`, or a misspelled key under `phases:`) is accepted without a warning. The requirements written for `production` do not apply and the run is stored under the wrong name. `execution/phase_policy.py:82`. Read, not run. Accepting any name is decided (Y185), so a fix needs the owner.
2. **New, docs.** `docs/reference/pytest/markers.md` (sweeps paragraph and the "In a bare pytest run" table) says profile mocks merge by target and profile sweeps multiply with the test's. CHANGELOG line 40 and `execution/profile_steps.py:587` say both replace whole.
3. **New, docs.** `docs/how-to/execution/sequences.md` says `on_fail: stop` acts when a step "fails or errors", and never mentions `on_error`, which now decides errors.
4. **New, docs.** The Python 3.13 cleanup trap is printed at the start of a run and is in no page.
