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
| TesterKit vs TestStand, TesterKit vs OpenHTF, TesterKit vs OpenTAP (one page each) | What are my words called here? | NEW |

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
| Phases (after it is built, see phases-design.md) | What is this run for, and what may stop it? | NEW |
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
- 2026-12-22 (overnight): Learn drafted, nine pages (docs-redesign-drafts/learn/). Every page was played back from its own text in an empty folder, and an independent reader followed all nine; their corrections are in.
- 2026-12-22 (overnight): ten more topic pages drafted: Sweeps (with a loop-order widget that matches real runs in all six orders), Outcomes, Record a value, Sequences, Order dependencies and stopping, Operator prompts, Stations, Serial numbers and calibration, Mock instruments, Profiles. Examples were run as written. All ten were fact-checked independently and corrected.
- 2026-12-22 (overnight): docs-preview.html shows all finished drafts as one working site: links, sidebar, search and scroll tracking work between pages. Greyed sidebar entries aren't written yet. Waiting for owner reaction. The three Limits pages wait for a decision on issues 1, 2, 3, 49, 50 and 55.
- 2026-12-22: owner decision on issues 45 and 46: a run with any mocked instrument (`mock: true`) or a step's `mocks:` is saved as `development`, never `production`. Not built yet. When it is, update the Mock instruments and Serial numbers and calibration drafts, which describe today's behaviour.
- 2026-12-22: correction. The drafts and issues 1-59 were checked against `main` at `253757c7`. `main` is now `8caa0614`, 26 commits on (`setup:`/`cleanup:`/`action:`, a fixed value beats a weaker sweep, profiles replace code sweeps and mocks, `step_section`). `on_error` and `timeout_seconds` are built on `build/on-error-timeout-on-main`, not in main yet. Every draft and every open issue needs a recheck on the newer code before it is used for a decision.
- 2026-12-22: recheck of issues 1-59 on current code done and recorded in the list. The 22 drafts still need the same recheck.
- 2026-12-22: owner confirmed the mock decision (issues 45, 46) after seeing the 2026-12-14 ruling: committed `mocks:` also make a run `development`. The decision registry and testerkit-server docs/48 do not carry it yet.
- 2026-12-22: owner decision on retries (issues 7, 8): `on` is replaced by `when: failed | errored`, both when left out. The Retries draft stays as it is until this is built; then it gains `when`. The published marker reference, flaky-tests page, `examples/02-verify/README.md` and the debug skill still teach `on`. Not in the decision registry yet.
- 2026-12-22: all 22 drafts rechecked on `7f378e9a` by three independent reviewers and corrected; the tutorial was replayed on that code with 0 problems. Added: `setup`/`cleanup`/`action`, `on_error`, `timeout_seconds`, a param replaces a sweep. **These drafts describe the unmerged `on_error` branch and must not be published before it is in main:** sequences, order and stopping, outcomes, profiles, sweeps, retries, mock instruments, find flaky tests, Learn 5 and 7.
- 2026-12-22: owner decision on issue 52: a run in which pytest crashes but cleanup runs is saved as `errored`. Not built, not in the decision registry yet.
- 2026-12-22: owner decision on issue 57: an instrument name in both `conftest.py` and the station is a warning when a station is saved, and an error in the test list, `testerkit validate` and pytest, before anything connects. Owner rule behind it: "the earlier you can report errors the better". Not built, not in the decision registry yet. When built, update the Stations and Mock instruments drafts and Learn 7, which describe today's behaviour.
- 2026-12-22: owner decision on issue 48: no preselected answer in a choice prompt. Not built, not in the decision registry yet. When built, drop the warning in the Operator prompts draft.
- 2026-12-22: owner decision on issue 35 (`context.changed` per value; docs teach asking the instrument). Sweeps draft changed to match. Not built, not in the decision registry yet.
- 2026-12-22: `on_error` / `timeout_seconds` merged into main (`2ee6bd5f`), so the ten drafts that waited for it no longer have to.
- 2026-12-22: open question from the owner, on issues 32 and 33: `development` is both an intended phase and the fallback for a run that does not qualify, so their numbers mix. A prior-art comparison and a design judgement are running. Not decided.
- 2026-12-22: still open, issues 32 and 33. The owner's idea: a separate fact meaning "don't count this in analysis". Proposal under discussion: the run keeps its phase and a `not_counted` column holds the reasons. Prior art and two Fable judgements are in `.tmp/docs-redesign/phase-prior-art.md` and `phase-fable.md` (gitignored). The owner says the shape resonates but not the name `not_counted`; not formally adopted yet.

- 2026-12-22: **owner decision on issues 32 and 33, replaces relabelling to development ("Yes, and an enum feels appropriate").**
  - A run keeps the phase it asked for, with that phase's limits and requirements. It is never relabelled as `development`.
  - A `run_flags` column saves the facts that affect whether a run counts, for example `mocked_instruments,uncommitted_changes`. Every flag that applies is saved. The words are an enum, and only facts that affect counting become flags.
  - A flag is a fact about the run, not a decision. Each analysis decides which flags to leave out: yield leaves them out, a station-drift chart wants the golden unit's runs. Flags are saved in every phase; whether flagged development runs count in development's own yield is OPEN (this line first said they do; the owner had not been asked).
  - Shape proposed to the owner and not objected to: on every row, comma-joined text like `step_markers`, empty when none apply; totals say how many runs were left out; readers and the cloud learn the column before relabelling stops.
  - Open: use of flags in config and policies; the exact words; golden units; a person flagging a run, before or after it ran.
  - Changes Y18, Y44, Y50, Y124, Y152 and the 45/46 decision above (mocked runs are flagged, not saved as development). Not built, not in the decision registry yet.
- 2026-12-22: **owner decision: `refuse:` ("I like refuse as a key").** An optional list of run flags for each phase in `testerkit.yaml` (`phases.<phase>.refuse`), beside `require:`. Any match stops the run before it starts and names the flag. Nothing is refused by default. It uses the same words as `run_flags`. Not built.
  - `development` stays the phase a run gets when none is asked for (Y185; owner 2026-12-22: "I don't mind development being the default starter phase"), with its light requirements and no prompts. It is not a flag. Y124's definition of a phase ("how much a run's data can be trusted") no longer holds: the phase says what the run was for, the flags say what to know before counting it.
  - Open: saving what launched a run. Today `started_by` (operator or agent) is declared at launch, used once and not saved (docs/48, 2026-12-13).
- 2026-12-22: the owner asked for comprehensive coverage. The topic map was mostly a rearrangement of existing pages (5 of 73 pages outside Reference are new or mostly new; 22 of 73 are drafted). Three reviews are looking for gaps from the product, the reader and the decisions; the map will be revised from them.
- 2026-12-22: **owner decision: the starting set of run flags ("Yes").** Not built.
  - `mocked_instruments`: a whole instrument was faked, all of them or one role.
  - `mocked_methods`: a reading or action was faked through `mocks:` on a test, sequence or profile.
  - `uncommitted_changes`: any edit, delete, rename or new file git had not saved, anywhere in the repository, ignored files excepted; or no git at all. First recorded as `uncommitted_files`; renamed by the owner the same day because that reads as new files only.
  - `auto_confirm`: the setting was on, whether or not a prompt came up (as Y152).
  - All four keep a run out of yield. The names `mocks` and `golden_unit` are not in the set; `golden_unit` waits for the reference-unit design.
- 2026-12-22: a project made from scratch is flagged `uncommitted_changes` until its first commit (`testerkit init` runs `git init` and commits nothing; tried on `2ee6bd5f`). So a yield answer that leaves runs out must say how many, why, and how to include them, in screens, commands and MCP alike.
- 2026-12-22: **relabelling is open again.** The owner asked for the strongest case for today's relabelling, given that the profile is saved. Under discussion: keep relabelling to `development` and save `run_flags` as the reason, instead of keeping the asked-for phase. If adopted it replaces that one part of the decision above; the four flag words and `refuse:` stay. Not decided. Also not decided: `run_flags` in the measurement summary key.
- 2026-12-22: all four coverage reviews are done (`.tmp/docs-redesign/coverage-*.md`, gitignored). Not yet merged into the topic map.
- 2026-12-22: the owner on phases and flags: "Needs a design pass that is less reactive." **Everything recorded today about phases, `run_flags`, `refuse:` and relabelling is an input to that pass, not a settled design.** Brief: `.tmp/docs-redesign/phase-design-brief.md`; two separate designs: `phase-design-1.md`, `phase-design-2.md` (gitignored). Nothing about phases gets built or documented until the owner adopts the result.
- 2026-12-22: the design pass is finished: two separate designs, a merge, and an attack on it. Final proposal in `.tmp/docs-redesign/phase-design-final.md` (gitignored), waiting for the owner. It drops `run_flags`, `refuse:` and `allow_flags:`.
- 2026-12-22: **owner adopted the phases design ("Yes"): [phases-design.md](phases-design.md).** It replaces every earlier entry in this log about relabelling, `run_flags`, `refuse:` and mocked runs being saved as `development`. It answers issues 32, 33, 45, 46, 68 and 69. Not built. Drafts and published pages that describe relabelling change when it is.
- 2026-12-22: owner adopted `all_steps_selected` (issue 75) as part of the phases design, and asked for the page to be as clear as the summary they approved. The Phases page is in the topic map; the page outline and the list of pages to change are in phases-design.md.
- 2026-12-22: owner ruled that `--no-sequence` counts as leaving steps out, so it does not start outside `development` when a sequence would have run ("A"). In phases-design.md, rule 5.
- 2026-12-22: owner ruled that `development` requires nothing, so `verify_limit_configured` starts off there ("Yes"). A rehearsal keeps `development`'s rules and only reports. In phases-design.md, rule 5.
- 2026-12-22: owner accepted `--rehearse` (enforces the profile's own phase, saves as `development`); `--test-phase development` is a plain override. It replaces the rehearsal report. In phases-design.md, rules 7 and 8.
- 2026-12-22: owner adopted: a phase requirement must check a fact every run saves; the full phase settings go in the run's config file; an unknown serial stays empty. No flags, no new column. In phases-design.md, rule 12.
- 2026-12-22: owner adopted: a phase with `measurements_linked_to_spec` or `bands_covered` on needs a part, or the run does not start. In phases-design.md, rule 5. The design and the Phases page open with the owner's definition: a stage plus its rules.
- 2026-12-22: owner ruled that a run a person stopped is left out of yield unless a reading had already failed (issue 78), and that other early endings must be treated consistently. The general rule is proposed, not adopted. It would settle Y184's open question about errored runs.
- Style: never call a rehearsal a "test run"; in hardware test that is the real thing.
- 2026-12-22: **owner adopted two rules on records and counting ("Yes").** Not built.
  1. Once the first step or fixture starts, there is always a run, however it ended (line set by the owner the same day: fixtures run first and may already have powered the unit). A prompt step written in the sequence is a step. TesterKit's own checks and launch questions (serial, required inputs) come before the run: stopped there, there is no run; Runs shows a start that did not happen, with the reason. Guides issues 42 and 71 (an aborted client run keeps its record and reason).
  2. A run counts only in the metrics it has something to say about. Unit metrics (yield, failure rates): only runs that reached a verdict, meaning the run passed or something about the unit failed; an error or a stop never erases a failure. Reading metrics (Cpk, histograms, trends): every judged reading, even from a run stopped later. Bench metrics (errors, lost time): every run. Units with no verdict are shown beside yield, never dropped silently.
  This replaces the narrower wording above, guides issue 78, and settles what Y184 left to the metrics redesign: errored runs without a failure do not count against yield. The work belongs with the metrics item in ROADMAP.
- Docs, for the Operator prompts page: ask for the serial with the launch question, not a prompt step. A step comes after the serial is settled.
- 2026-12-22: **owner adopted the limits rule ("Record the rule").** Not built. A limit must hold what its comparator needs, or it is an error before it is used. It covers limits written in code, in markers, in YAML and taken from a part spec.
  1. A number with only `nominal` is an error: add a tolerance, a range, or `comparator: EQ` or `NE`. Text with only `nominal` still means "must equal". This ends the documented short form for a number.
  2. `EQ` and `NE` need a `nominal`.
  3. A limit with nothing to judge against is an error. A part value with no tolerance is one too, unless the limit adds a tolerance.
  One-sided limits (`{high: 5}`) need no comparator and do not change. In YAML and markers the error comes at load; for a limit given to `verify`, when that line runs. Settles issues 2 and 79, and closes the passing case of issue 80. Open: how a part file states min, typ and max (80), and typical values (81).
- 2026-12-22, owner: "Hangs shouldn't really happen". A hang is a fault to find, never something to wait out or retry. Cause of the one seen today: a test asked for a unit serial with nobody to answer. Owner adopted three guards for the test suite: `CI` set for every test (an unanswered question fails at once), a static check that a test opting out supplies an answer or a timeout, and a 2-minute limit per test. Being built on `build/test-hang-guard`.
- 2026-12-23: **the part-spec shape was already decided on 2026-11-16 and lost when it was written down.** In the config session the owner asked "So specs and limits have one shape in this proposal?" and was shown a table: the bound `{low, high, comparator, unit}` for test limits, `when:` and instrument ranges; the tolerance `{nominal, tolerance_pct}` or `{nominal, tolerance_abs}` for **test limits and part characteristics**; "one spec feeds both pass/fail and instrument matching". The part file shown had `nominal: 3.3`, `tolerance_pct: 2` at the top of the characteristic, with `bands:` only for the exceptions. The owner then settled D1 with the inline form. Row Y22 kept the tolerance shape but dropped "part characteristics" and the matching sentence; config-before-after.md 3.2 then said "the characteristic body is untouched", and the 2026-12-03 audit checked the row, not the conversation. So this is unfinished work on a decided shape, not a new design. It covers issues 80, 82 and 83. Not covered by that exchange: a part's uneven window (`low` and `high` beside `nominal`), and typical values.
- 2026-12-23: random test hangs traced to step timeouts (a timeout landing as its step ends made the clock wait for itself) and fixed on local `main` (`87c5dabd`), with the 2-minute limit and the CI default. The three fix branches are being stacked into one.
- 2026-12-23: the owner asked where the plan for the missing information was. The audit was done, the plan was never written; it is being written now (`docs-plan.md`), phases first. For tonight the owner asked for docs work, with few tests, every claim checked against the code and the full decision log, and the issues gathered for the morning. Questions go in [docs-morning.md](docs-morning.md).
- 2026-12-23: **the decision log on `main` stopped at Y142.** Y143 to Y222 were only on `design/sequences-and-yaml-sweep`, so every branch cut from `main` lacked them. Merged on the owner's word.

## Product issues found by the docs check

> **Work from [issues-by-cause.md](issues-by-cause.md).** A double check on 2026-12-23 grouped these and the later findings by cause, and lists the wrong statements below.

Not docs work. Parked here for separate product decisions.

**Rechecked 2026-12-22.** All 59 were run again by three independent reviewers on two commits: NEW = `7f378e9a` (main `8caa0614` plus the unmerged `on_error` branch) and `99a91a15` (`build/fixes-080`). The original wording is kept; where the two differ, the recheck note is right. "No ruling" means a word search of the decision registry found none.

- Fixed: 51. Partly fixed: 25, 28 (with its duplicate 38), 39.
- Behaves as decided: 12, 54, 55.
- Half wrong as written: 29.
- The rest still happen on both commits.

**Can pass a bad unit, still open:**

| Cause | Issues |
|---|---|
| A crash inside pytest saves an unfinished run as passed | 52 |
| Production counts a fake reading as real | 45, 46 |
| The record names a different meter from the one that was read | 57 |
| The first choice is already selected in an operator prompt | 48 |
| `context.changed` skips a setup that failed | 35 |
| Another board moves a shared chamber between two tests | 67 |
| A limit isn't applied, and nothing says so | 1, 2, 3, 49, 50 |
| A production run turns into a development run, and its requirements aren't checked | 32, 33 |
| An empty reading passes for plain pytest | 28, 38 |

1. A `measure` call with `low` or `high` in its limit marks the step and run passed even when the value is outside the limit. Reproduced. **Recheck 2026-12-22:** Still true. Not judging is by decision (Y124: "`measure()` always records … a run where nothing was judged rolls up DONE"), so the fault is that the step and run say passed instead of done.
2. `nominal` alone in `verify(..., limit=...)` passes any value; the same limit in a marker means "must equal". Reproduced. **Recheck 2026-12-22:** Still true. No Y ruling; plan card L2-10a says no combination may produce a limit that passes everything.
3. `guardband_pct` is silently ignored on a one-sided limit with no comparator. Reproduced. Today `LE` / `GE` use a percentage of the limit's own value. Researched 2026-12-21: standards (ILAC-G8, JCGM 106, UKAS LAB 48) subtract an amount in the measurement's unit, normally from uncertainty, and apply it to a single limit directly; where a percentage is used (Fluke, NASA) it is of the tolerance, measured from nominal. No standard found uses a percentage of the limit's value. Direction to decide: percentage of the nominal-to-edge distance, plus an absolute guardband in the unit for limits with no nominal. **Recheck 2026-12-22:** Still true. No ruling found on this case.
4. Runs saved with `TesterKitClient` stay out of `testerkit runs` while a runs service is already up. Reported by the check, not reproduced separately. **Recheck 2026-12-22:** Now reproduced, still true: missing from `runs`, `show` and the Query API until the runs service restarts (watched for under two minutes). The file is saved.
5. `testerkit show`, its JSON report included, lists every measurement once per attempt when a test was retried: 2 attempts show 4 readings, 3 attempts show 9. The saved file is correct. Reproduced. **Recheck 2026-12-22:** Still true. The counts in the header are wrong too: 18 readings (13 failed) for a run with 8 (6 failed).
6. `@pytest.mark.testerkit_retry(1)` is accepted and does nothing, because the marker only reads named arguments. Reproduced. **Recheck 2026-12-22:** Still true.
7. An unquoted `on:` in a sequence's `retry` is refused with "Keys should be strings", which does not mention the quotes. Reproduced. **Recheck 2026-12-22:** Still true. **Owner decision 2026-12-22: `on` is replaced by `when: failed` or `when: errored` in `retry` (and in the `testerkit_retry` marker).** Left out, both are retried, as today. `errored` means no verdict was possible, `failed` means a missed limit or `assert`. Any other word is refused at load, and a file that still uses `on` stops with an error naming `when`. Not built yet, and how to build it is not worked out: the retry plugin filters only on error text. An empty reading (28) must count as errored for retries too. Not chosen: a separate count for each.
8. Retry `on` looks like a list of exception classes but is a text search over "ErrorName: message". Reproduced: `on=["rail"]` retries a failed verify on v_rail; `AssertionError` misses a failed verify and `pytest.fail()`; a subclass of `TimeoutError` is missed; a misspelled name silently never retries; the class itself (`on=[TimeoutError]`) is refused. The owner called it "hella magical". No registry ruling found. **Recheck 2026-12-22:** Still true, but documented: `configuration.md` calls each entry a pattern matched against "ErrorName: message". The published flaky-tests page uses `on=["AssertionError"]`, which never retries a failed verify. **Owner decision 2026-12-22: `on` is replaced by `when: failed` or `when: errored` in `retry` (and in the `testerkit_retry` marker).** Left out, both are retried, as today. `errored` means no verdict was possible, `failed` means a missed limit or `assert`. Any other word is refused at load, and a file that still uses `on` stops with an error naming `when`. Not built yet, and how to build it is not worked out: the retry plugin filters only on error text. An empty reading (28) must count as errored for retries too. Not chosen: a separate count for each.
9. `TestHarness.run_vector` used on its own loses vector rows, inputs and outputs. Reported by the check, not reproduced separately. **Recheck 2026-12-22:** Now reproduced, still true: 3 vectors give 0 vector rows, and the sweep input is missing from the export. Measurements are kept.
10. `--site` together with `--uut-serials` runs, though the help says it is an error. Reported, not reproduced separately. **Recheck 2026-12-22:** Now reproduced, still true, and worse: both serials are silently dropped and the run is saved as `UUT001`.
11. The `--mock-instruments` help leaves out that a profile can also set mock mode. Reported, not reproduced separately. **Recheck 2026-12-22:** Now confirmed, still true. The `--no-mock-instruments` help leaves it out too.
12. `testerkit show` merges tests with the same name from different files. Reported, not reproduced separately. **Recheck 2026-12-22:** By decision: Y76 accepts this as a cost of plain pytest. `pareto --group-by step` also counts 1 of 1 instead of 1 of 2.
13. `testerkit metrics pareto` prints "No data found." when failed runs exist but have no part number: it groups by part unless told otherwise. `--group-by step` on the same data lists the failures. Reproduced. **Recheck 2026-12-22:** Still true. When only some runs have a part number, the others are silently left out.
14. No command or API method lists flaky tests, so the docs page needs a script of about 30 lines. Idea only: `testerkit metrics flaky` with a matching Query API method and MCP tool. **Recheck 2026-12-22:** Still true (missing feature).
15. The Query API classes read local data only. The cloud server's routes differ from the local HTTP API's (`/runs/{run_id}/detail` there, `/api/runs/{run_id}/steps` here), so a script written for one does not work on the other. Read from the routes in the testerkit-server checkout, not run. **Recheck 2026-12-22:** Still true for the local side; the cloud side was never called.
16. A run started without `--uut-serial` is saved as `UUT001`, with nothing on the run that says the serial was a default. Different boards then look like one unit in retest and flaky-test results. Reproduced. **Recheck 2026-12-22:** Still true. Two default runs read as one unit with a 100% retest rate. The execution plan keeps the `UUT001` default; nothing rules on marking it.
17. Nothing compares two runs: no screen, command, API method or MCP tool. The docs page needs two exports and a script. **Recheck 2026-12-22:** Still true (missing feature).
18. `testerkit show -f csv` leaves out sweep inputs, vector and attempt, so swept readings can't be told apart. `testerkit export -f csv` has them. Reproduced. **Recheck 2026-12-22:** Still true. `export` cannot tell attempts apart either (issue 37).
19. `testerkit export` prints "Exported:" for every file already in the output folder, not just the new one. Reproduced. **Recheck 2026-12-22:** Still true.
20. The run page's Overview counts errored and skipped steps as Passed (`total - failed`). Documented that way; seen in the code, not on screen. **Recheck 2026-12-22:** Now confirmed on screen, still true, documented: 1 passed, 1 failed, 2 errored and 1 skipped shows "4 Passed, 1 Failed, 80%". A run that only errored shows 100%.
21. `testerkit init bench_a`, run inside an existing git repo that has a remote, names the project after that repo (`name: "firmware"`), not `bench_a`. The typed name is only used for the folder. Reproduced. **Recheck 2026-12-22:** Still true, also without a remote.
22. `testerkit init <name> --no-input` with no `--tier` writes no test, and its "Next steps" then say to run `pytest tests/`, which prints "no tests ran". Reproduced. **Recheck 2026-12-22:** Still true.
23. A `verify` outside its limit prints about 170 lines of TesterKit's own source in the pytest output before the one useful line (`output_voltage = 3.05 V fails limit 3.135 ≤ output_voltage ≤ 3.465 V`), and pytest's summary cuts that line off after `testerkit.execution.v...`. It is the first failure every new user sees. Likely fix: hide the frame with `__tracebackhide__`. Reproduced. **Recheck 2026-12-22:** Still true.
24. `testerkit show` on an errored run says `errored` but not why; the message (`TimeoutError: no reply from the DMM`) is missing. Reproduced. **Recheck 2026-12-22:** Still true, in every `show` format. The results page has the message.
25. `testerkit show` lists the readings of a swept test without their inputs and out of order: a sweep of 4.0, 4.5, 5.0, 5.5 V that failed at 4.0 V shows the failing reading last, with nothing saying it was 4.0 V. Reproduced. **Recheck 2026-12-22:** Partly fixed on `build/fixes-080`: `show` prints `at vin=4`. The order is still reversed.
26. Limits worked out from a part spec keep floating-point tails in `testerkit export`: 3.4485 is exported as `3.4484999999999997`. Reproduced. **Recheck 2026-12-22:** Still true.
27. The project layout has a `drivers/` folder, but `testerkit init --tier bringup` does not put the project root on the import path, so `from drivers.x import Y` in `conftest.py` fails with "No module named 'drivers'" until the user adds `pythonpath = ["."]`. Reproduced. **Recheck 2026-12-22:** Still true, `bench` tier too.
28. **Can pass a bad unit.** `verify("x", None, limit=...)` records the reading and the run as `errored`, but does not raise, so pytest prints "passed" and exits 0. Any driver call that returns nothing does this, including a mocked instrument with no mock value. A CI job or script that trusts pytest's exit code passes the unit. (A NaN reading correctly fails.) Reproduced. **Recheck 2026-12-22:** Already ruled: Y218 (190), 2026-12-18, `on_error` covers an empty reading. Fixed for a default sequence on NEW (stops, exit 1). Still true in plain pytest and with `on_error: continue`: exit 0. Everywhere, pytest prints PASSED, the rest of the test body runs, and `retry` does not try again.
29. `testerkit station check` cannot load a driver kept in the project's own `drivers/` folder ("not reachable ... No module named 'drivers'"), though `pytest` loads it, because only pytest reads `pythonpath` from `pyproject.toml`. `PYTHONPATH=. testerkit station check` works. `testerkit validate` reports the same station as OK, though the tutorial says it catches a driver that does not import. Reproduced. **Recheck 2026-12-22:** Half wrong. `station check` cannot load the project's `drivers/`; `validate` can, and does fail on a driver that is missing.
30. Nothing in the pytest header or `testerkit show` says a run used mock instruments. Reported by the tutorial walkthrough and seen again here. **Recheck 2026-12-22:** Still true, including the JSON and HTML reports. The saved file does record it per instrument.
31. Adding a fixture file breaks passing tests. When a sequence limit uses `characteristic:` and a fixture wires that characteristic's pin, every step errors after passing ("declared connections but did not iterate ctx.connections"), even when the test reads the pin through `pins["VOUT"]`, and even steps that never use that limit when it sits in the top-level `limits:`. The message names nothing the user declared. The limits guide documents the rule; the tutorial breaks on it. Reproduced. **Recheck 2026-12-22:** Still true, documented.
32. **Can pass a bad unit.** `testerkit export` writes to `exports/`, which the project's `.gitignore` does not list. After one export the project counts as uncommitted, so every later `--test-phase=production` run is saved as `development` and the production requirements (calibration, serial, spec link) are not checked. The run still passes and exits 0. Reproduced. **Recheck 2026-12-22:** Still true. A fresh `init` still leaves `exports/` out of `.gitignore`. Downgrading on uncommitted changes is by decision (Y44, Y124). **Owner decision 2026-12-22: see [phases-design.md](phases-design.md).**
33. With `pytest -q`, nothing says that a requested `production` run was downgraded to `development`; the notice is only in the full header. Reproduced. **Recheck 2026-12-22:** Still true. **Owner decision 2026-12-22: see [phases-design.md](phases-design.md).**
34. The Station column of `testerkit metrics summary` shows the computer's hostname, while the Station column of `testerkit runs` shows the station id. Reproduced. **Recheck 2026-12-22:** Still true. Y211 has metrics filter by hostname; nothing rules on the heading.
35. **Can pass a bad unit.** `context.changed("temp")` turns `False` as soon as the vector has been tried, even if the setup it guards failed. If the chamber doesn't answer at 85 °C, a retry skips the setup, measures at 25 °C, saves the reading as 85 °C and the run passes with exit 0. Without a retry, the first 85 °C vector errors but the rest of the 85 °C vectors pass at 25 °C. The published sweeps page teaches exactly this pattern. Reproduced both ways. **Recheck 2026-12-22:** Still true. The published page still teaches it. **Owner decision 2026-12-22: `context.changed` remembers a value only if the test asked about it, and forgets it if the vector breaks right after that value changed.** Breaks = an error or a failed `assert`; a missed limit does not count. The docs teach asking the instrument whenever it can answer, and `context.changed` for settings that cannot be read back. Not built yet; empty readings, sequences and tests that loop over `vectors` were not tried in the prototype.
36. Sweep lists of different lengths in one entry stop with a clear message, but it sits under about 40 lines of pytest and pydantic traceback. In a sequence file, `testerkit validate` reports the same mistake in one line. Reproduced. **Recheck 2026-12-22:** Still true.
37. In `testerkit export -f csv`, the `retry` column is 0 on every attempt of a test that isn't swept, so its attempts can't be told apart. Swept tests get 0, 1, 2. Reproduced. **Recheck 2026-12-22:** Still true.
38. **Can pass a bad unit.** `pytest --mock-instruments` with a role that has no `mock_config` returns `None` for its readings. pytest prints "4 passed" and exits 0, while the saved run is errored. This is the `verify(None)` problem reached by following normal steps. Reproduced by an independent reader. **Recheck 2026-12-22:** Same problem as 28, reached with `--mock-instruments`.
39. A test that passes and then fails in its cleanup (the code after `yield` in a fixture, such as turning the supply off) is saved as **passed**, although pytest reports an error and exits 1. The published Outcomes page says it is errored. Reproduced. **Recheck 2026-12-22:** Partly fixed on NEW: the run is now errored, but the test itself is still saved as passed.
40. `pytest.fail("reason")` is saved as **errored**, not failed, and a test marked `xfail` saves the whole run as failed while pytest exits 0. Neither is mentioned in the docs. Reproduced. **Recheck 2026-12-22:** Still true.
41. `verify` with text, such as a firmware version, stops with a five-line message about artifacts, stores and vectors. It should say to use `assert` or `observe`. Reproduced. **Recheck 2026-12-22:** Still true. Numbers only is by decision (Y75 (6)); the message is the issue.
42. A run whose process is killed in its first moments leaves no run at all, even if a reading had already failed. Killed after 3 seconds, the same run shows as RUNNING and turns aborted within about a minute. The Outcomes page says such a run is "never silently lost". Reproduced twice. **Recheck 2026-12-22:** Still true for a kill within about half a second. Later kills show as aborted, but the failed reading is hidden ("Measurements: 0").
43. Values saved with `observe`, and the name of a `stream` channel, appear in neither `testerkit show` nor `testerkit export -f csv`. The results page does show observed values. Reproduced. **Recheck 2026-12-22:** Partly true: observed values are in `show -f json`, but not in the terminal, HTML, CSV or exports.
44. Recording the same measurement name twice in a test stops it with a clear message, but the step and the run are saved as **failed**, as if the unit were bad. It's a mistake in the test, so it should be errored. Reproduced. **Recheck 2026-12-22:** Still true.
45. **Can pass a bad unit.** One role with `mock: true` in the station file does not downgrade a `production` run, and all five production requirements still pass, calibration included. With the meter mocked at 3.3 V, a board putting out 2.0 V was saved as a passed production run, exit 0, and nothing in the output says a meter was fake. The mock guide documents that the phase is kept. Decisions behind it: Y218 (6), calibration judges only real instruments; Y73, per-role mocks and demotion unchanged. I found no decision about the two together. Reproduced. **Owner decision 2026-12-22: save such a run as `development`, the rule `--mock-instruments` already follows.** Not built yet. **Recheck 2026-12-22:** Still true. Not built.
46. A step's `mocks:` also leaves a `production` run as production. pytest prints a warning at the end that names the mocked method, but the saved run counts as production. Reproduced. **Owner decision 2026-12-22: save such a run as `development`, the rule `--mock-instruments` already follows.** Not built yet. **Recheck 2026-12-22:** Still true. An earlier owner ruling (testerkit-server docs/48, 2026-12-14) says inline `mocks:` make the run development and committed `mocks:` stay unchanged. **Owner confirmed 2026-12-22, having seen that ruling: any `mocks:`, committed or sent with the run, saves the run as `development`.** This replaces "committed `mocks:` unchanged". Not built yet.
47. `testerkit station check` takes the station as an argument, while every other command uses `--station`. Its error suggests `--station-serial`, which is something else. Reproduced. **Recheck 2026-12-22:** Still true. `station check NAME` rejects `--station`, which pytest uses.
48. **Can pass a bad unit.** In the operator UI, a `choice` prompt opens with the first option already selected. With `choices: ["green", "amber", "red"]` and green as the limit, pressing OK without looking records green and passes. Reproduced by an independent reader; confirmed in the code. **Recheck 2026-12-22:** Still true, tested in a browser. No ruling found. **Owner decision 2026-12-22: a multiple-choice prompt starts with nothing selected, and OK is refused until the operator picks an answer.** Not built yet.
49. **Can pass a bad unit.** A misspelled reading name under a sequence's `limits:` is accepted silently. With `v_rial` for `v_rail`, `testerkit validate` says OK, the run gives no warning, and the looser limit from higher up applies. Reproduced. **Recheck 2026-12-22:** Still true when a looser limit for the reading exists elsewhere; without one the step errors.
50. **Can pass a bad unit.** A limit written inside `verify(…, limit=…)` beats the sequence, the step and the profile without any notice. Someone who tightens a limit in YAML sees no effect. The Limits guide documents the order. Reproduced. **Recheck 2026-12-22:** Still true, documented.
51. **Can pass a bad unit.** `on_fail: stop` does not stop after a `verify(None)`: the step is saved as errored, every later step runs and pytest exits 0. Same cause as the `verify(None)` issue. Reproduced. **Recheck 2026-12-22:** Fixed on NEW by Y218 (190).
52. Closing pytest's output early (`pytest … | head -5`) can leave a wrong record. An independent reader got an unfinished run saved as **passed** in 4 of 5 tries; in my 4 tries it left no run at all. Needs a closer look. **Recheck 2026-12-22:** **Confirmed, and wider than written.** In plain pytest, any internal error (a broken `conftest.py` hook, or closing the output early once the run has started) saves the unfinished run as passed, with the remaining steps `never_ran`. Reproduced by the reviewer 12 of 12 and by the coordinator. Sequences save correctly on NEW. **Owner decision 2026-12-22: when pytest crashes partway and cleanup still runs, the run is saved as `errored`, with a message saying pytest crashed; tests that did not run stay listed as never run. `aborted` stays for a crash where cleanup did not finish.** Checked on `7f378e9a`: test and session fixtures are both torn down after the crash. Not built yet.
53. The reason given for a skipped step is on the results page, but not in `testerkit show`, its reports or the CSV export. Reported by an independent reader, not checked by me. **Recheck 2026-12-22:** Confirmed, still true.
54. **Can pass a bad unit.** A meter that reports no identity still counts as calibrated in production when the station file gives its `serial_number`: TesterKit warns that it could not check, trusts the written number and uses that meter's calibration record. Reproduced. **Recheck 2026-12-22:** By decision: Y61 and Y68 allow a written serial for something that cannot answer. Neither separates a meter that cannot report its identity from one that failed to answer this time.
55. **Can pass a bad unit.** A profile or step limit replaces the inherited one whole, so writing only `low` to tighten it silently drops `high`. A 3.9 V output passed a 3.3 V rail. The sequence guide documents the replacement. Reproduced. **Recheck 2026-12-22:** By decision: Y79, "a named entry replaces WHOLE".
56. A station built with `base` inherits `hostname`, so bench 1's own computer silently runs as the variant. The Stations concept page documents this. Reproduced. **Recheck 2026-12-22:** Documented.
57. When `conftest.py` defines a `dmm` fixture, tests read from it, but the run still connects the station's meter and saves that one's serial number and calibration as the instrument used. The passing run was reproduced; the saved serial was reported by an independent reader. **Recheck 2026-12-22:** **Can pass a bad unit.** Now fully reproduced: a production run passed on readings from the `conftest.py` meter while the record names the station's meter and its calibration. `custom-drivers.md` says the opposite. **Owner decision 2026-12-22: an instrument name in both `conftest.py` and the station is reported as early as possible, by one check with one message.** A warning when a station is saved (`station setup`, the operator UI); an error in the editor's test list, in `testerkit validate` and when pytest lists the tests, before anything connects or asks for a serial number. (Replaces "before the first test", decided minutes earlier.) The error names both places and the fix (delete the one in `conftest.py`, or give a wrapper its own name, as Y218 (69) says). This includes a same-named wrapper around the station instrument. Projects without a station file are not affected. Not built yet; `writing-tests.md` and `custom-drivers.md` need correcting with it.
58. `testerkit show -f json` always lists `"instruments": []`, although the saved run has each instrument's serial number, due date and certificate. Reproduced for JSON; reported for HTML. **Recheck 2026-12-22:** Confirmed for JSON and HTML, still true.
59. An unquoted `serial_number: 0123` in an asset is read as 83, and the error suggests writing `"83"`, which is the wrong serial. Reported by an independent reader. **Recheck 2026-12-22:** Confirmed, still true, only for a leading zero followed by digits 0 to 7.
60. A step that was running when the run was aborted (Ctrl-\ or a killed process) is listed as `never_ran`, as if it had never touched the unit. Related to 42. Reproduced on `7f378e9a` by an independent reviewer.
61. `testerkit export <run> -f csv` on a run with no readings writes no file and doesn't say so. It prints "Exported:" for older files in the folder and exits 0. Related to 19. Reproduced on `7f378e9a` by an independent reviewer.
62. One invalid file in `profiles/` stops every pytest run (exit 4), also runs that use no profile. May be intended; no ruling looked for yet. Reproduced on `7f378e9a` by an independent reviewer.
63. A profile with no `sequence` accepts top-level `on_fail` and `timeout_seconds` and silently ignores them: the next test ran after a failure, and a 20-second hang passed a 1-second limit. Under `steps` the same keys are refused. Reproduced on `7f378e9a` by an independent reviewer.
64. `testerkit validate` fails a sequence whose test file imports a module from the project root ("No module named …"), though pytest runs it through `pythonpath = ["."]`. Same cause as 29. Reproduced on `7f378e9a` by an independent reviewer.
65. A sweep with two entries on a **class** runs in the wrong order: with `[{temp: [25, 85]}, {load: [0, 1, 2]}]` on the class, `temp` changes at every vector (25-0, 85-0, 25-1, 85-1, …), so six vectors need six soaks. The same sweep on the test runs 25-0, 25-1, 25-2, 85-0, … as documented, with two soaks. Two paired values in one entry are reordered too. Reproduced on `270ed376`.
66. With two sites, an instrument's `driver:` is ignored when it is only in the definition file (`instruments/<id>.yaml`): the run stops with "Failed to connect shared instrument 'chamber': Wrapper not found: No package named pyvisa_py". The same files work with one site, `testerkit validate` says OK, and naming the driver in the station file works. Reproduced on `270ed376`.
67. **Can pass a bad unit.** Two sites share a chamber and a class sweeps the temperature: the first test sets it, the later tests only measure. When one board falls behind, the other moves the chamber to 85 °C, and the slow board's next two tests ran at 85 °C under a 25 °C condition. Both sites passed and nothing warned. The documented way to keep the chamber (`usefixtures("chamber")` on the class; `reserve:` in a sequence) prevents it. There is already a warning when an unreserved shared instrument is used by `setup:` or `cleanup:`, but not for this case. Reproduced on `270ed376`.
68. STDF export writes `MODE_COD = "P"` (production) for every run, development and mocked runs included. The phase is only in `TEST_COD`, so a tool that reads the standard mode field takes every run as production. Read in the code on `2ee6bd5f`; not run.
69. **Can pass a bad unit.** A misspelled phase (`--test-phase prodcution`) is accepted with no warning. The run is saved under that name with the built-in requirements, so the ones written for `production` (calibration, readings linked to the spec) are not checked, and the run is missing from production numbers. Any name is allowed on purpose (Y185). Reproduced on `2ee6bd5f`.
70. `testerkit forward` tells people to run `testerkit connect <web-app-url>`, but `connect` takes the address only as `--url`: "Got unexpected extra argument". Reproduced on `2ee6bd5f`.
71. `run.abort("reason")` in the Python client saves no run (by design) and drops the reason. For the owner: should an aborted unit leave a run? Read in the code on `2ee6bd5f`.
72. `TESTERKIT_SKIP_DAEMON_NOTIFY` is documented in the CLI reference, but nothing in `src/` reads it. CLAUDE.md, `evals/grader.py` and test comments still rely on it. Searched on `2ee6bd5f`.
73. A retry that recovers is still saved as errored when the first attempt broke in a fixture's setup. pytest says "1 passed, 1 rerun" and exits 0; the run is `errored`. Reproduced on `2ee6bd5f`.
74. **A test can check nothing.** With `--mock-instruments`, a misspelled method in a step's `mocks:` (`dmm.measure_dc_volts`) is accepted silently and the step passes on the station's normal value, so a faked fault never happens. With real drivers the same typo is an error. Reproduced on `2ee6bd5f`.
75. **Can pass a bad unit.** Running part of a production sequence counts as a full pass. With `-k good` or one test path, a two-step sequence whose other step fails is saved `production` / `passed` under the same `sequence_id`, exit 0, and yield counts it. The step left out is saved as skipped. A failed unit can be rerun with only its good steps and become a final pass. Reproduced on `2ee6bd5f`.
76. **Can pass a bad unit.** Yield counts a unit as passed if it passed any one sequence. A unit that failed `full` and then passed a shorter sequence, both in `production`, gives first-pass 100% and final 100%. Reproduced on `2ee6bd5f`. The metrics the owner adopted 2026-11-27 (ROADMAP, "Production yield metrics by sequence") already say a unit must pass every sequence; that work is not built.
77. **Rolled yield leaves out a step that always fails.** A step with 0% yield is dropped from the product, so RTY shows 100% where it should show 0%. Reproduced on `2ee6bd5f`: one step at 100%, one at 0%, RTY 100%.
78. A run stopped with Ctrl-C counts in yield as the unit's first try that did not pass. Reproduced by the reviewer on `2ee6bd5f`. From the code, one stopped before its first measurement is not counted at all, so the same action counts or not depending on when it happens.
79. `comparator: EQ` with `low` or `high` and no `nominal` is accepted in code and in config, and can never pass: `{high: 5, comparator: EQ}` fails 1, 5 and 9. EQ compares with `nominal` only. The other mismatched comparators (GE with `high`, LE with `low`) are refused with a message. Reproduced on `26b1bc08`. Decide with issue 2.
80. **Can pass a bad unit.** A part spec that gives a minimum and maximum (`range: {low: 3.2, high: 3.6}` on a characteristic's band) and no `value` makes a limit with no low and no high: `verify` passed 9.9 V, with no message. With `value: 3.3` added, the range is ignored and the limit becomes exactly 3.3, so 3.5 V fails. Limits from a part are built only from `value` and `accuracy`, so a datasheet row with min, typ and max cannot be stated. Reproduced on `26b1bc08`. Open: whether a band's `range` is the limit, or the operating range only.
81. A part value marked `qualifier: typical` makes the same pass/fail limit as a guaranteed one (3.3 ± 2% judged as 3.234 to 3.366). A typical value is not a limit in a datasheet. Reproduced on `26b1bc08`.

**Notes for issue 35** (2026-12-22, prototype, 12 scenarios in plain pytest). Per-value memory (remember a value only if the test asked about it; forget it if the vector breaks right after it changed) gave no wrong reading that another rule avoided. No memory rule catches another test moving the chamber. Asking the chamber for its temperature gave no wrong readings in any of the 12.

**Mistakes that could be reported earlier** (owner rule, 2026-12-22: report an error at the earliest point it can be known):

- 49, a misspelled reading name under `limits`: never reported today.
- 57, an instrument defined twice: never reported today.
- 63, a profile setting that is ignored: never reported today.
- A test argument with no value: `testerkit validate` says OK, and only pytest reports it.
- 6, `testerkit_retry(1)`: never reported today.

**Issues that lose data** (owner, 2026-12-22: worse than a late error is "capturing no data"):

- 42, a run killed within about half a second leaves nothing; one killed later is saved as aborted but shows "Measurements: 0", although a failed reading had been taken.
- 52, closing pytest's output before the first test leaves no run.
- 9, `TestHarness.run_vector` on its own loses the vector rows and the sweep inputs.
- 10, `--site` with `--uut-serials` drops both serial numbers.

Until 1, 3 and 80 are decided, the Limits page cannot be final.
82. **Instrument matching ignores the values in a part written the documented way.** The Parts page and every shipped part state the expected value under `bands:`; matching reads range and accuracy only from `signals:`, which no shipped part has and the Parts page does not list for a characteristic. Tested on `26b1bc08` with `match_capabilities`: a part output of 500 V (`bands: [{value: 500}]`) is accepted for a meter with a 0 to 10 V range; the same 500 V under `signals:` is refused. The capability tutorial says the instrument's range must contain the required value.
83. **`range` in a part's band loads and has no effect on a limit.** No reader of it was found for a part (limits read `value` and `accuracy`). A datasheet row is one promise: a typical value and the window it must stay in, so `value` with `range` is how a reader would write min, typ and max. Settle with issue 80 in the limits pass. Y24 keeps `low` / `high` as the only bound words, so no `min` / `max` keys.

**Issues 84 to 101** come from the part-spec and dropped-decision reviews of 2026-12-23 ([reviews](docs-redesign-reviews/part-specs-and-limits.md), [dropped decisions](docs-redesign-reviews/dropped-decisions.md)). All were run by the reviewers on `0f77030e` unless marked "read".

84. **Can pass a bad unit.** A tolerance written in another unit is read in the part's unit: `accuracy: {absolute: 50, unit: mV}` on 3.3 V judges -46.7 to 53.3 V, and 20 V passed. A limit entry with `characteristic`, `tolerance_abs: 50` and `unit: mV` does the same.
85. **Can pass a bad unit; against Y23.** A part band that states only what differs judges nothing: with 3.3 V ± 2% and a hot band that only widens the accuracy, 9.9 V passed at 70 °C. A band that states only a new `value` becomes exactly that value.
86. **Can pass a bad unit; against Y23.** A limit band that changes only `high` drops `low`: 0 V passed at 70 °C with `{low: 3.2, high: 3.45}` as the base.
87. **Can pass a bad unit.** `guardband_pct` beside `bands:` is not applied inside a band: 19.9 passed a 0 to 20 band with a 20% guardband. The Limits page says it tightens whatever the limit resolves to.
88. **Can pass a bad unit.** A quoted number in a part (`value: "3.3"`), an `accuracy` with no `value`, and an empty band each judge nothing, and `testerkit validate` says OK. The limits rule of 2026-12-22 makes these errors; not built.
89. **Can pass a bad unit; against Y168.** A sweep named `limit_high` or `limit_low` replaces the part's limit. One named `guardband_pct`, `comparator` or `char_id` stops with a Python TypeError.
90. **Can pass a bad unit; against Y206.** `bands_covered` never reads a part's `bands:`, so it passes every part written the documented way: a 500 V, 1 MHz part ran on a 10 V, 1 kHz meter with the requirement on. Adds to 82.
91. **Can pass a bad unit; against Y22 and Y34.** A misspelled condition name in a part's band is ignored. With `temprature` and a wider fallback band, 3.6 V passed; spelled right, it fails. The check exists only for bands written on a sequence limit.
92. **Can pass a bad unit.** `2.5e1` or `1e6` as a single `when:` value loads as text, so the band never matches and the wide one judges. Raised with the owner on 2026-11-09 and 2026-11-14, never settled.
93. **Captures no data.** A pin name in a characteristic that is not in the part's `pins:` loads. The loop over `connections` then runs zero times: pytest says "1 passed" and the run is saved as `done` with 0 measurements. Told to the owner on 2026-11-09; no decision row.
94. Against Y23 and Y34: a planned vector that falls in a gap between a **part's** bands is found only when the step runs. For a limit's own bands it is found at load.
95. A band's own `unit` is ignored: `{value: 3300, unit: mV}` on a V part fails a good 3.3 V unit.
96. Against Y27 (settled 2026-11-16 19:36): matching does not look at how a step uses a characteristic. In example 06, `idle_current` is matched to the supply's current output and `rail_3v3` to the supply's readback, not the DMM.
97. More wrong matches: only the middle of a condition range is tried (0 to 1900 Hz accepted by a 1000 Hz meter); an instrument's own `conditions` are never compared; the first free meter is taken even when another order would fit both; the designer page and the matching service disagree on two cases.
98. The part page shows no numbers: every characteristic reads "SpecBands 0" (seen by one reviewer, read by the other), and "Add characteristic" has no field for a value.
99. Contradictory settings load without a message: `tolerance_pct` with `tolerance_abs` (the second is ignored), `low` above `high`, a negative tolerance, `guardband_pct: -100` (widens the limit) or 150 (nothing can pass).
100. A fixture connection with the wrong `net`, or a channel its instrument does not have, passes `validate` and the run.
101. Three of our own guides disagree on how to write a part: the parts skill uses `bands:`, the datasheet guide (also given to AI through MCP) uses `signals:` and `conditions:`, and the class example uses keys that are refused (read).

**Issues 102 to 107** were found by the coverage reviews and missed when the list was made (codes in [docs-plan.md](docs-plan.md)). Not rerun yet.

102. `testerkit sbom` lists the packages installed today, not the ones the run used (P303).
103. `testerkit data prune` ends in a Python traceback on the shared data folder (P305).
104. Events are never pruned on a bench that does not upload, and nothing says why (P306).
105. `testerkit discover` says "No instruments found" when no VISA library is installed (R261).
106. Results tell the user to "See the upgrade notes", which do not exist (R262).
107. `testerkit grafana serve` listens on every network address by default (R265).

**Issues 108 to 121** were found while writing the Phases, Learn and pytest pages (2026-12-23, product at `87c5dabd`). Bugs of the unfinished phases build are not here: they went to its agent.

108. Pytest runs are saved in `runs/runs/{date}/` and results-client runs in `runs/{date}/`. Five published pages had it wrong (read).
109. `testerkit asset cal` changes a file git tracks, so recording a calibration makes the next production run refuse to start until it is committed. The command doesn't say so (phases build).
110. **Loses data.** A second `observe` with the same name replaces the first without a message. `verify` and `measure` stop the test for the same mistake (issue 44).
111. **Loses data.** A value from a test's default argument is not saved with the step (`def test_output(psu, vin=5.0)` with no `params`). Against Y13.
112. **Decided, not a bug.** `xfail` saves a missed limit as a passed step, exit 0. Owner, 2026-12-22 19:53 UTC (TesterKit Cloud session): recorded as pytest does, "expected failure" in the message, no new field. Now Y232, on `docs/decision-rows-y223`.
113. `--sequence X` with a test X doesn't have says only "3 deselected". With `default_sequence: X` the same path gives a clear error. Against Y219.
114. `-k` finds a step by its own name only; a path and `-m` also find it by its test's. Y220 covers paths and node ids; Y137 says `-k` and `-m` narrow the same way.
115. Steps left out by `-k` are `skipped` in a sequence and `never_ran` in plain pytest.
116. A reading loses its unit when the step's limit entry has none (`v_rail: {low: 3.1}`), although the sequence's top-level entry says V. Follows from Y79, which replaces the entry whole.
117. `testerkit show` prints a vector's inputs in changing order, and doesn't say that some vectors of a step never ran.
118. `observe()` has no `level=`; `context.observe()` has (read).
119. An instrument that can't connect is reported as `! _pytest.outcomes.Exit: ...`. The text after it is good.
120. The errors from a wrong `prompt()` call don't show the marker to write.
121. `docs/reference/overview/pytest-native.md` says every pytest concept works unchanged. A sequence replaces what pytest collects, fixes the order, changes `-k` and stops on an error.

**Issues 122 to 136** were found while writing the pages about stopping, data, CI and other tools (2026-12-23, `87c5dabd`, Linux, simulated instruments). The writer searched the decision log and found no row for 122 to 125.

122. **Safety. Closing the terminal leaves the equipment on.** No cleanup step, no fixture teardown, no instrument closed; the run is saved as aborted. Ctrl-C and `kill` do run cleanup. No ruling in the session transcripts since November either.
123. **Safety. What stopping `testerkit serve` does to its run depends on how `serve` was started** (tested again, three tries per case). Typed at a shell prompt: Ctrl-C ends the run with cleanup; when only `serve` is killed, the run goes on unwatched, and a run at a prompt waits with the output on. When `serve` is the terminal's own program, as with a shortcut: the run is killed, and a cleanup that takes more than about a second is cut off.
124. **Safety. The screens have no way to stop a run.** `testerkit stop` is decided and not built.
125. **Safety. `kill` on a script that uses `connect()` closes the instruments and lets the script go on,** so its own switch-off comes after the connection is gone. Exit code 0.
126. **Can pass a bad unit.** Results client: an exception inside a step, then `finish()`, is saved as `passed`.
127. Results client: a run whose only reading is empty has no outcome and is listed as RUNNING for good. So is a run with no reading.
128. **Loses data.** `testerkit data prune` lists older-format runs for deletion by age, although Results doesn't show them and nothing says so. Compare Y218 (179) and (183).
129. **Can end an unrelated program.** `testerkit data import` trusts the process numbers in service files copied from another PC.
130. After everything is killed at once, the run is not listed until another run starts, and `testerkit data reindex` doesn't bring it back. Its readings are on disk.
131. `testerkit data import` lists internal index and process files as files that "differ". An event file copied during a run stays partial.
132. One Ctrl-C prints about 60 lines of TesterKit's own code and "1 failed", so a normal stop looks like a crash.
133. `testerkit==0.6.0` doesn't start on a fresh install (`filelock` 3.21 or newer). People need it to read old runs (Y157).
134. `testerkit serve` prints "ready to go" and then fails when the port is taken.
135. A second run on a busy instrument waits without a message under `-q`.
136. Wording: "1 run file ... They are still on disk".
137. **Can pass a bad unit.** When `serve` is killed, a plain pytest run it started loses its output, ends after the test in progress and is saved as **passed**, three times out of three, although a failing test had not run yet (`never_ran`). Same cause as 52; whether the fix for 52 covers it is being checked.
138. **Can hide a failed switch-off.** When the session's last test has a retry and its fixture fails in teardown, the run splits in two: one stays `RUNNING`, the other says **passed** and doesn't mention the failed teardown. Found by the reviewer of the plain fixes; the same before and after them. The cause is being looked for on `build/docs-check-plain`.
139. With `-n 2` in `production`, no serial number and no terminal, the run waits forever and shows no question. Found by the reviewer of the phases build; the same on `main`.
140. **Can lose track of a run.** A results client run with an empty reading that has limits reads `RUNNING` for good after `finish()`. Found by the reviewer of the combined branch; the same on `main`.
141. **Can lose track of a run.** In a new data folder, a run file written and announced right after the runs service starts is on disk but never listed. No message; `testerkit runs --refused` shows none, and the file is missing from the index's table of read files. Reported by the VS Code session: 4 of 4 on `build/run-ids`, 1 of 1 on `main` `4fa6d326`. Repeat it by opening `RunStore` on an empty folder, writing a run file and calling `notify_new_run` at once, then the same for a second run: only the second is listed. After a wait of 4 s, or when announced again, the file is listed. **Cause found 2026-12-23:** the start-up scan lists the files on disk before it reads its candidates for deletion, so a run announced in between is taken for deleted. Rare in normal use: 0 of 96 for files in their date folder, 5 of 10 for files outside one. A restart or `testerkit data reindex` lists the run again, if its file is in a date folder. Fixed on `main` `e48fa091`.
142. A run killed while no runs service is up still reads `RUNNING` more than 90 s after the service starts. Not known whether it ever becomes `aborted`. See 4 and 130. Seen while checking `integrate/docs-check`; the same on `main` before it.
143. **Can pass a bad unit.** In an installed TesterKit (from PyPI or a wheel), in a project that sets `enable_assertion_pass_hook = true`, which `testerkit init` writes, a step that only records readings, or a `verify` without a limit in `development`, is saved as passed, not done. From a source checkout it is right, so the test suite never saw it. Against Y91, Y124 and Y223. 0.7.2 on PyPI has it too. Cause: pytest rewrites the asserts of installed plugins, and TesterKit counted its own as verdicts. Fixed on `fix/installed-asserts` (`ee76138f`), not merged.
144. `testerkit show`, the HTML report and the Steps tab print raw `channel://` addresses.
145. A test that was retried counts twice in the "Steps:" number.
146. `testerkit init --tier bench` in a `bringup` project leaves `dmm` in both `conftest.py` and the station, which is now refused (Y226). See COND-7.
147. The prompt for a part number lists its choices in changing order.
148. `testerkit show` and `GET /api/runs/{id}` leave out the run's own inputs: sequence params, and the `required_inputs` answers saved since Y236. The run file, the JSON export and failure diagnosis have them.
149. With `-n 2` and an unanswered `required_inputs` question, each worker asks, so the two runs can hold different answers.

  From the audit of the local config screens (session "TesterKit Editors", main `eb5c9f25` to `4cdfcd39`, steps and code lines in `.tmp/config-editors/local-ui-today.md` of the main checkout). Reproduced there unless marked "read". No fix approved.
150. **Loses data. Editing a station in the UI deletes its `manufacturer`, `model` and `revision`.** The page rebuilds the station from a fixed list of fields.
151. **Loses data. A save from the UI, HTTP or MCP overwrites what changed on disk since the page was opened,** without a word: an address corrected in an editor goes back to the old one, and a deleted file comes back.
152. **Loses data. A save that fails halfway destroys the file.** The file is written in place, not to a temporary file first. What was left of a station had no instruments, and `testerkit validate` said OK. `station setup` and `fixture setup` have the same gap.
153. **Loses data. The hidden page `/fixtures/new/edit` replaces an existing fixture** when its id is typed. Adding a connection or a pin whose name exists replaces that one too. No warning in either case.
154. A save from the UI removes every comment, changes quotes and order, and writes defaults that the file didn't have. The in-place writer of `station setup` keeps them, but indents lists anew and replaces a changed list whole.
155. **None of the New pages opens** (stations, fixtures, parts, instruments): `/{id}` is registered before `/new`. Their forms also fail when you type, so nothing can be created.
156. **Deleting a fixture connection isn't saved,** though the page says it is. A later edit on the page saves the deletion as well.
157. "Changes auto-saved" is fixed text: it also shows when a save failed. After one invalid entry, every later save on the page fails until it is reloaded (the later saves: read). Added roles and characteristics don't show until a reload.
158. **One invalid station file breaks other pages.** Fixture and part pages answer 500; the fixture editor, the designer and Launch show only the error.
159. "Add Characteristic" can never save: the form has no field for the pin, net or signal group, which is required. Adds to 98.
160. **The designer page.** Wiring one pin on a fixture for two parts removes the second part from the file. Delete Connection and Clear All aren't saved. Auto-Match wires ground to two instruments, is refused, and says both "failed" and "matched 4". A connection without a terminal counts as wired but isn't drawn. Adds to 82, 96 and 97.
161. **Screens that show too little or the wrong thing.** Sites of a fixture appear nowhere. A station's role that isn't mocked says "Ready", though nothing was checked. The instrument list shows one definition per type; its Specs, Qualifiers and Params are always 0, and its SCPI and Simulation tabs always empty. Sequences have no page of their own, and no screen shows a sweep. "Launch Test" on a test's page forgets the test.
162. `testerkit validate` says OK for a profile whose `test_phase` isn't declared, and the run then refuses to start. Saving over HTTP or MCP reports success for a sequence with a test that doesn't exist. **2026-12-24:** the phase half is no longer a fault: with row Y245 any phase name runs, with a line when it isn't listed. The second half still stands.
163. Saving over HTTP or MCP replaces the whole definition: a field left out is deleted, such as an asset's calibration date. Nothing says so in the answer. There is no way to save the project settings, or to delete or rename a file.

  Found while the drafts were rerun on main `4cdfcd39`:
164. The launch page takes any text for a `required_inputs` number, and labels a required input "(optional)". The start is then refused, with the reason only in the Output tab.
165. A passing `assert` in a project's own helper module isn't counted, so the step is saved as done, not passed; in a test file or `conftest.py` it is. A failing one fails the step. pytest watches only test files, `conftest.py` and registered modules.
166. When runs of several sequences are counted together, a unit counts as good if it passed any one of them. One unit that passed `ict` and failed `fct`: first-pass yield and final yield both 100 %. Yield is counted per part, serial, phase and sequence (Y83), but the totals then count a unit once for any passing group. Ran on the overall yield query at `bb962458` with made-up rows; the per-day query reads the same way and was not run. The fix waits for the owner's answer on question 8.
167. **The run page counts errored steps as passed.** An errored run showed 8 of 8 passed. Seen by the reviewer of `build/empty-and-nan` (2026-12-24); older than that build.
168. **Text is turned into a number.** Run, steps and report answers show an input or observation saved as the text `1e3` as 1000, `nan` as NaN and `inf` as infinity. The event and run files keep the text. Same source; older than that build.
169. **Windows: stopping a run with several units skips their cleanup,** so an output can stay on. The docs say so. CI has never run on Windows or macOS. Read, not run. See row Y253.
170. **Windows, loses data from view: a run is saved and never listed.** Tried on Windows 11 and on GitHub's Windows machine (main `22453a54`): one passing test, then `testerkit runs` says "No test runs found." The event file is complete. The runs service ends with a lock timeout. Two causes seen in the code, not yet proven: `os.kill(pid, 0)`, used to ask whether a process lives, means Ctrl-C on Windows; and in a virtual environment the process that was started is a launcher, so its number is not the service's own. A run with one test took 24 s on the PC and 9 s on GitHub.
171. **Windows: the test suite can't start,** because the events service doesn't start under several workers. Two test files import Linux modules, and the shared test setup too. GitHub run 51667031316.
172. **macOS: 7566 passed, 24 failed, 8 errors** (same GitHub run). A passing run is saved and listed. Most failures are in the tests themselves (`/proc`, an old bash, a missing PDF library). Perhaps real, to look at: a served instrument's connection closed during many interrupts, a reservation granted while the wait was cancelled, and a stop inside a lock take.
- **2026-12-23:** issues given to `build/docs-check-plain`, `-decided` and `-phases` are fixed in local `main` `e48fa091`, except the parts named in their entries (13 of [docs-morning.md](docs-morning.md); the first half second of 42).

Added to known issues: **28 and 38**, `--junitxml` also shows an errored reading as passed, in a sequence that exits 1 too; **103**, there is no way to free space on the shared folder; **4** is still true.

### Words that clash

Found while writing the glossary. For one naming pass with the owner; nothing is decided here.

| Word or thing | Clash |
|---|---|
| fixture | What holds the board, and pytest's supplier of `dmm` or `verify` |
| a step never reached | `never_ran`, "Never Ran", "not started", "Didn't run", and pytest's `SKIPPED`, which is another outcome |
| reading, measurement | Screens, commands and files say measurement; the new drafts say reading |
| one set of conditions | vector (Y3), but "condition point" in the published reference and "points" on the run page |
| Results, runs | The screen says Results; the command, API and files say runs |
| session | A stretch of bench work, and pytest's `scope="session"`, which is one run |
| channel | A signal over time, an instrument's input, a switch position |
| conditions | A part's `when:` names (Y53), and the swept inputs on the Measurements page |
| sequence | A YAML file, and the `step_type` of a test class |
