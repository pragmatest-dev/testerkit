# Docs redesign

Working document for the user-docs redesign: the design contract first, the progress log last.

- **Status:** topic map drafted 2026-12-21, waiting for owner review. No page has moved.
- **Baseline:** branch docs/redesign, cut from main at 253757c7 (0.7.2 plus unreleased work). The first audit read 0.7.0, so its findings are being rechecked here.
- **Decided 2026-12-21:** the sidebar is organised by topic (option B), not by page type.
- **Still a guide:** tutorial, how-to, explanation and reference describe how a page is written, not where it lives.

## Rules for the map

1. Each topic has one home. Other pages link to it and do not explain it again.
2. Learn teaches one path on one simulated power board. It shows only what the step needs and links to the topic page.
3. A topic page runs: what it is, smallest example, real output including a failure, common variations, rules that catch people out, reference link.
4. Reference is for lookup. It holds full field lists, signatures and storage formats.
5. User pages never teach SQL as the way to ask TesterKit questions. Everything goes through the API, and screens, CLI commands and MCP tools are wrappers over it. Show the wrapper first; show the API itself when no wrapper fits. (Owner, 2026-12-22: the cloud will never allow a direct SQL connection.) The Parquet format stays documented for users, because local files belong to the people who made them and they may want to transform them. (Owner, same day; replaces a "no exceptions" choice made minutes earlier.)
6. "Takes from" names the source pages. A source can feed several pages; it is deleted when its last destination lands.

## Topic map

Source paths are relative to the docs folder, without the .md ending. NEW means little or no usable text exists today.

### 1. Get started

**For:** Decide whether TesterKit fits, install it and see a first test pass. **Go here when:** you are new here.

| Page | Answers | Takes from |
|---|---|---|
| What TesterKit is | Is this for me, and what does it not do? | `overview`, `concepts/overview/platform-vs-framework`, `concepts/overview/pytest` |
| Quickstart | How do I see a test pass and find its result? | `tutorial/quickstart`, `tutorial/01-first-test` |
| Choose your starting point | Which init tier do I need? | `concepts/overview/tiers` |
| Add it to an existing pytest project | What changes in my tests? | `integration/runtime/pytest-existing` |
| Coming from TestStand, OpenHTF or OpenTAP | What are my words called here? | NEW |

### 2. Learn

**For:** Follow one power board from its first measurement to production, one step per page. **Go here when:** you want to be taught, in order.

One power board from first measurement to production.

| Page | Answers | Takes from |
|---|---|---|
| 1. Measure a rail and judge it | How do I record a value against a limit? | `tutorial/03-fixtures`, `tutorial/04-limits` |
| 2. Watch it fail | What do a failure and an error look like? | `tutorial/04-limits`, mostly NEW |
| 3. Swap in your driver | How do I move from a mock to my driver class? | `tutorial/02-mock-instruments` |
| 4. Sweep the input voltage | How do I test many conditions? | `tutorial/05-configuration` |
| 5. Move the settings into a sequence | How can limits change without editing Python? | `tutorial/05-configuration` |
| 6. Describe the part | How do limits come from the spec? | `tutorial/06-specifications` |
| 7. Connect real instruments | How do I describe my station? | `tutorial/07-real-instruments` |
| 8. Run it in production | What do the fixture, operator and serial number add? | `tutorial/09-production` |
| 9. Read the results | Is the line healthy? | `tutorial/10-live-monitoring` |

### 3. Fundamentals

**For:** The ideas everything else uses: runs, steps, vectors, outcomes, and where a setting comes from. **Go here when:** a word or a result doesn’t make sense.

| Page | Answers | Takes from |
|---|---|---|
| From test to result | What happens when a test runs? | `concepts/overview/architecture` |
| Runs, steps, vectors, measurements | How is a run organised? | `concepts/execution/step-hierarchy` |
| Outcomes | Why is this failed, errored or done? | `concepts/execution/outcomes`, `concepts/execution/step-manifest` |
| Where a setting comes from | Which layer wins? | `concepts/execution/sequences`, `reference/pytest/markers` |
| Parts, stations and fixtures | How do the bench files relate? | `concepts/overview/architecture` |
| Sessions and runs | How do the two differ? | `concepts/data/sessions` |
| Where your data goes | What is stored, and where? | `concepts/data/data-stores`, `concepts/data/event-sourcing` |
| Glossary | What does this word mean? | NEW |

### 4. Build tests

**For:** Everything you write in a test or a sequence: limits, sweeps, retries, prompts and more. **Go here when:** you are writing or changing a test.

| Page | Answers | Takes from |
|---|---|---|
| Write a test | What does a good test look like? | `how-to/execution/writing-tests` |
| Record a value | When do I use verify, measure, observe or stream? | `concepts/data/three-verbs` |
| Limits | How do I set pass and fail? | `how-to/execution/limits` |
| Limits that change with conditions | How do bands work? | `how-to/execution/limits` |
| Limits from a part spec | How do tolerance and guardband apply? | `how-to/execution/spec-driven-testing`, `how-to/execution/limits` |
| Sweeps | How do I loop over conditions? | `how-to/execution/vector-expansion` |
| Sequences | How do I list the steps of a run? | `how-to/execution/sequences`, `concepts/execution/sequences` |
| Reuse a sequence | How do params and call steps work? | `how-to/execution/sequences` |
| Order, dependencies and stopping | What runs after a failure? | `how-to/execution/sequences` |
| Retries | What reruns, and what gets recorded? | `reference/pytest/markers`, `how-to/data/find-flaky-tests`, mostly NEW |
| Operator prompts | How do I ask the operator? | `how-to/execution/operator-prompts` |
| Mock instruments | How do I run without hardware? | `how-to/configuration/mock-mode` |
| Profiles | How do I vary a run per scenario? | `how-to/execution/profiles` |
| Test context | What does the test know about its run? | `how-to/execution/test-context` |
| Waveforms | How do I capture a trace and judge it? | `how-to/data/capture-waveform`, `tutorial/11-waveforms-and-evidence` |
| Files and images | How do I attach evidence? | `how-to/data/capture-an-artifact` |
| Live streams | How do I record continuously? | `how-to/data/stream-live-channel`, `tutorial/12-continuous-monitoring` |
| Test several units at once | How do sites work? | `how-to/execution/multi-uut-testing`, `tutorial/13-parallel-testing` |

### 5. Set up the bench

**For:** Describe your hardware: stations, instruments, parts, fixtures and wiring. **Go here when:** you are connecting or moving equipment.

| Page | Answers | Takes from |
|---|---|---|
| Stations | How do I describe a station? | `concepts/configuration/stations`, `how-to/configuration/configuring-stations` |
| Find and address instruments | What is connected? | `how-to/configuration/configuring-stations`, `tutorial/07-real-instruments` |
| Instrument drivers | How do I bring my own driver? | `how-to/configuration/custom-drivers`, `integration/runtime/instruments` |
| Serial numbers and calibration | Is this the right instrument, and is it in cal? | `how-to/configuration/configuring-stations`, `tutorial/07-real-instruments` |
| Parts | How do I describe what I test? | `concepts/configuration/parts` |
| Fixtures and wiring | Which instrument reaches which pin? | `concepts/configuration/fixtures` |
| Shared instruments and switching | How do sites share equipment? | `concepts/configuration/fixtures`, `how-to/execution/multi-uut-testing` |
| Capabilities and matching | Can this station test this part? | `concepts/configuration/capabilities`, `tutorial/08-capabilities` |
| Instrument definitions | Where do instrument specs come from? | `how-to/instruments/index`, `reference/instruments/cookbook` |
| From datasheet to tests | Can an agent draft this for me? | `how-to/instruments/datasheet-to-test` |

### 6. Run and operate

**For:** Start runs, watch them and use the operator screens on the floor. **Go here when:** tests exist and someone has to run them.

| Page | Answers | Takes from |
|---|---|---|
| Run tests | How do I choose what runs, and where? | `reference/cli`, `how-to/execution/sequences`, mostly NEW |
| Production runs | What does a production run require? | `tutorial/09-production`, `reference/cli` |
| Operator UI tour | What is each screen for? | `how-to/overview/operator-ui-tour`, `reference/operator-ui/dashboard` |
| Launch a test | How does an operator start a run? | `reference/operator-ui/launch` |
| Watch a run live | What is happening now? | `reference/operator-ui/live` |
| Interactive sessions | How do I use the bench from Python? | `how-to/execution/managing-sessions`, `tutorial/10-live-monitoring` |
| Traceability | What proves how this unit was tested? | `how-to/execution/traceability` |
| Build your own operator page | How do I customise the UI? | `how-to/execution/custom-operator-ui` |

### 7. Analyze results

**For:** Find out what happened, spot trends and get the data out. **Go here when:** a run has finished.

| Page | Answers | Takes from |
|---|---|---|
| Find and read a run | What happened in this run? | `reference/operator-ui/results/list`, `reference/operator-ui/results/detail` |
| Explore measurements | How does a value vary? | `reference/operator-ui/measurements` |
| Yield and metrics | Is the line healthy? | `reference/operator-ui/metrics` |
| Compare two runs | What changed? | `how-to/data/compare-runs` |
| Find flaky tests | Which tests are unstable? | `how-to/data/find-flaky-tests` |
| Read channel data | How do I get time-series data back? | `how-to/data/querying-channels`, `how-to/data/choosing-a-channel-verb` |
| Read events | What happened, in order? | `how-to/data/querying-events`, `reference/operator-ui/events` |
| Export results | How do I get a report, STDF or TDMS file? | `how-to/data/export-results` |
| Ask an agent about results | How can AI help me debug? | `how-to/data/mcp-query-runs`, `how-to/data/mcp-debug-failures` |

### 8. Connect other tools

**For:** Link TesterKit to AI agents, LabVIEW, TestStand, Grafana or a data warehouse. **Go here when:** TesterKit has to work with something else.

| Page | Answers | Takes from |
|---|---|---|
| AI agents | How do I connect my agent? | `how-to/overview/mcp-integration`, `concepts/overview/ai-integration` |
| Results from LabVIEW, TestStand and scripts | How do I record runs from elsewhere? | `integration/data/results-api` |
| Your own test runner | How do I use the harness directly? | `integration/runtime/harness` |
| Grafana | How do I build dashboards? | `integration/data/grafana`, `how-to/data/grafana-dashboards` |
| Data warehouse | How do I load runs into one? | `integration/data/lakehouse-import` |
| Logs and external storage | How do I sync data out? | `integration/data/logging` |

### 9. Reference

**For:** Every command, setting and field, for looking up. **Go here when:** you know what you want and need the exact name.

| Group | Pages kept, trimmed to lookup |
|---|---|
| Command line | `reference/cli`, `how-to/data/benchmarking` |
| Configuration files | `reference/configuration`, `reference/instruments/schema` |
| pytest | `reference/pytest/fixtures`, `reference/pytest/markers`, `reference/overview/pytest-native` |
| Python | `reference/runtime/client`, `reference/runtime/connect`, `reference/data/query-api`, `reference/data/models` |
| HTTP and MCP | `reference/runtime/api`, `reference/overview/skills` |
| Stored data | `reference/data/parquet-schema`, `reference/data/channels-schema`, `reference/data/events-schema`, `reference/data/event-types`, `reference/data/files-schema`, `reference/data/outputs`, `reference/data/replication`, `reference/data/performance-limits` |
| How storage works | `concepts/data/event-log`, `concepts/data/flight-streaming` |
| Operator UI screens | `reference/operator-ui/channels/list`, `reference/operator-ui/channels/detail`, `reference/operator-ui/files`, `reference/operator-ui/uuts`, `reference/operator-ui/tests`, `reference/operator-ui/sequences`, `reference/operator-ui/profiles`, `reference/operator-ui/parts`, `reference/operator-ui/stations`, `reference/operator-ui/fixtures`, `reference/operator-ui/instruments`, `reference/operator-ui/designer` |

### Index pages that go away

Each new section gets one landing page, so these are replaced: `tutorial/index`, `how-to/index`, `how-to/overview/index`, `how-to/configuration/index`, `how-to/execution/index`, `how-to/data/index`, `concepts/index`, `concepts/overview/index`, `concepts/configuration/index`, `concepts/execution/index`, `concepts/data/index`, `integration/index`, `integration/runtime/index`, `integration/data/index`, `reference/index`, `reference/overview/index`, `reference/pytest/index`, `reference/data/index`, `reference/instruments/index`, `reference/runtime/index`.

## What depends on the current paths

- The five section names are fixed in the in-app docs viewer and in the wheel's packaging rules.
- The reference generator writes to fixed page paths.
- The shipped AI skills, the `testerkit init` scaffold, the ontology, the examples and the README point at current pages.
- Published links on pragmatest.com need redirects.

## Progress log

- 2026-12-21: research done, option B adopted, topic map drafted.
- 2026-12-21: spot check against main at 253757c7. All 15 page contradictions still present; 6 heavily edited pages had 16 errors in about 270 claims; 8 little-edited pages had 39 in about 272; the tutorial followed literally worked on 3 of 9 pages, needed guesses on 4 and broke on 2 (steps 5 and 7).
- 2026-12-21: first page drafted, Retries, in docs-redesign-drafts/retries.md. Its examples were run as written. Waiting for owner reaction on format and voice.
- 2026-12-21: widgets explored; four working prototypes in docs-redesign-drafts/widgets.html (file tabs, limit slider, retry playback, config layers). Nothing adopted yet. The in-app viewer shows a fence with extra settings (title=, tab=) as broken inline code, so tabs should key off the first-line file-name comment.
- 2026-12-21: style guide proposed in docs-redesign-drafts/style-guide.md, covering clarity, tone, words, layout, widgets and proof. Not adopted yet.
- 2026-12-22: full page mockup in docs-redesign-drafts/page-mockup.html, built from retries.md: topic sidebar, contents rail covering every section in view, a link on every heading, search, updated date, page feedback. Retry and layer widgets rebuilt around the owner's reaction ("not set" is not "off"); their rules match real runs in 972 and 125 combinations. Nothing adopted yet.
- 2026-12-22: owner notes on the mockup: scroll tracking should be inspired by TofuPilot, not a copy, and that level of polish is wanted throughout; every page needs an intro and sections need reasons; each sidebar section must say what it is for. All three are in the mockup. LVKit is to get the same treatment, so the page design, widgets and style guide stay shared, with each product's own accent colour and topics. LVKit work has not started.
- 2026-12-22: owner decision: `on` comes out of the Retries page and its widget; only the reference covers it.
- 2026-12-22: owner decision: the Retries page is the model the other pages follow. Its links are in.
- 2026-12-22: second page drafted, Find flaky tests (docs-redesign-drafts/find-flaky-tests.md, shown in page-mockup-flaky.html). First written with SQL on the data files, as the published page is; rewritten on the Query API after the owner objected. Its script was run on 9 runs with known causes, a swept test, a test that errors, and runs with no serial number. Waiting for owner reaction.
- 2026-12-22: third page drafted, Compare two runs (compare-runs.md, page-mockup-compare.html). Starts with the results page, then two exports and a script; no SQL. Tested on a changed limit, a crash before measuring, a retried sweep and a plain failure. Waiting for owner reaction.

## Product issues found by the docs check

Not docs work. Parked here for separate product decisions; nothing is fixed or decided.

1. A `measure` call with `low` or `high` in its limit marks the step and run passed even when the value is outside the limit. Reproduced.
2. `nominal` alone in `verify(..., limit=...)` passes any value; the same limit in a marker means "must equal". Reproduced.
3. `guardband_pct` is silently ignored on a one-sided limit with no comparator. Reproduced. Today `LE` / `GE` use a percentage of the limit's own value. Researched 2026-12-21: standards (ILAC-G8, JCGM 106, UKAS LAB 48) subtract an amount in the measurement's unit, normally from uncertainty, and apply it to a single limit directly; where a percentage is used (Fluke, NASA) it is of the tolerance, measured from nominal. No standard found uses a percentage of the limit's value. Direction to decide: percentage of the nominal-to-edge distance, plus an absolute guardband in the unit for limits with no nominal.
4. Runs saved with `TesterKitClient` stay out of `testerkit runs` while a runs service is already up. Reported by the check, not reproduced separately.
5. `testerkit show`, its JSON report included, lists every measurement once per attempt when a test was retried: 2 attempts show 4 readings, 3 attempts show 9. The saved file is correct. Reproduced.
6. `@pytest.mark.testerkit_retry(1)` is accepted and does nothing, because the marker only reads named arguments. Reproduced.
7. An unquoted `on:` in a sequence's `retry` is refused with "Keys should be strings", which does not mention the quotes. Reproduced.
8. Retry `on` looks like a list of exception classes but is a text search over "ErrorName: message". Reproduced: `on=["rail"]` retries a failed verify on v_rail; `AssertionError` misses a failed verify and `pytest.fail()`; a subclass of `TimeoutError` is missed; a misspelled name silently never retries; the class itself (`on=[TimeoutError]`) is refused. The owner called it "hella magical". No registry ruling found.
9. `TestHarness.run_vector` used on its own loses vector rows, inputs and outputs. Reported by the check, not reproduced separately.
10. `--site` together with `--uut-serials` runs, though the help says it is an error. Reported, not reproduced separately.
11. The `--mock-instruments` help leaves out that a profile can also set mock mode. Reported, not reproduced separately.
12. `testerkit show` merges tests with the same name from different files. Reported, not reproduced separately.
13. `testerkit metrics pareto` prints "No data found." when failed runs exist but have no part number: it groups by part unless told otherwise. `--group-by step` on the same data lists the failures. Reproduced.
14. No command or API method lists flaky tests, so the docs page needs a script of about 30 lines. Idea only: `testerkit metrics flaky` with a matching Query API method and MCP tool.
15. The Query API classes read local data only. The cloud server's routes differ from the local HTTP API's (`/runs/{run_id}/detail` there, `/api/runs/{run_id}/steps` here), so a script written for one does not work on the other. Read from the routes in the testerkit-server checkout, not run.
16. A run started without `--uut-serial` is saved as `UUT001`, with nothing on the run that says the serial was a default. Different boards then look like one unit in retest and flaky-test results. Reproduced.
17. Nothing compares two runs: no screen, command, API method or MCP tool. The docs page needs two exports and a script.
18. `testerkit show -f csv` leaves out sweep inputs, vector and attempt, so swept readings can't be told apart. `testerkit export -f csv` has them. Reproduced.
19. `testerkit export` prints "Exported:" for every file already in the output folder, not just the new one. Reproduced.
20. The run page's Overview counts errored and skipped steps as Passed (`total - failed`). Documented that way; seen in the code, not on screen.

Until 1 to 3 are decided, the Limits page cannot be final.
