# Docs plan: add what is missing

Proposed 2026-12-23, waiting for the owner. Checked against main `87c5dabd`. Nothing here is built. It works from the topic map in [docs-redesign.md](docs-redesign.md) and the adopted [phases-design.md](phases-design.md).

## What is missing

The docs explain most single features, but not what a run counts as, what happens on a bad day, or how a bench gets from a desk to a line. No page on main says what a phase is and what it demands; the facts sit in a section of the configuration reference and in older text that calls it a "maturity tier". Main has no page on stopping safely, upgrading, backing up, who can reach the screens, or what to do with a failed unit; the words "interlock" and "emergency stop" appear nowhere. The plan has **86 pages outside Reference: 15 new, 22 drafted (none finished), 42 rewritten from existing text, 7 kept**, plus 35 reference pages. Twelve of the new pages come from the reviews; Phases, Glossary and Coming from TestStand were already on the map. The reviews and the contradictions list hold 306 separate findings: 256 have a page, 50 are not page work.

## Phases first

Source: phases-design.md. Main still has the old behaviour (`require:` lists, runs relabelled `development`). The new behaviour is being built and is not on main.

### What a reader must learn

**On the Phases page (Fundamentals), in this order:**

1. A phase is a stage in a product's testing, plus the rules a run must meet to count as that stage.
2. There are two kinds: `development`, where anything goes so nothing counts, and any name you choose, all treated the same.
3. A run is saved in the phase it asked for, or it does not start. It is never relabelled.
4. Where the phase comes from: a flag, a launch request, the environment or the profile. None of them: `development`. A sequence never sets it (Y18).
5. Where the rules live: `phases:` in `testerkit.yaml`, once for the repository (Y93). You write only what you want to change.
6. An undeclared phase stops the run and offers the nearest name. `golden:` with nothing under it is a valid declaration.
7. Always refused outside `development`: any mock (whole run, one role, or `mocks:` anywhere) and auto-confirm. No setting allows them.
8. The nine requirements, below.
9. `development` requires nothing. A `verify` with no limit is saved as done, with a warning. A project can turn a requirement on.
10. The same profile run three ways, with real output: the real run, `--rehearse`, and `--test-phase development`.
11. `--rehearse` applies the profile's own phase in full, on real hardware, and saves the run as `development`. It is an error with `--test-phase development`, or when the run would be `development` anyway.
12. A profile's phase can be switched only to `development`, for one launch, by a flag or a launch request.
13. What a refused start looks like: every problem known at launch listed at once with its fix, and the refused start shown in Runs.
14. What is recorded: the phase, the full settings with defaults, and for a rehearsal the phase it rehearsed.
15. The reason beside each rule, above all why the limit check can be off: the same test code runs before limits exist.
16. The accepted limits: a changed test file can stop a line; a bench without git must turn `files_committed` off; a fake written in Python is not seen; rehearsing until it passes hides the first failure from first-pass yield.

**The nine requirements.** "On" means outside `development`.

| Setting | Default | If not met |
|---|---|---|
| `verify_limit_configured` | on | step errored |
| `unit_serial_recorded` | on | asks, or no start |
| `required_inputs_recorded` | on | asks, or no start |
| `files_committed` | on | no start |
| `all_steps_selected` | on | no start |
| `fixture_serial_recorded` | off | asks, or no start |
| `instruments_in_calibration` | off | no step runs |
| `measurements_linked_to_spec` | off | step failed; no part: no start |
| `bands_covered` | off | no start; no part: no start |

Say on the page that calibration is checked after connecting, before step 1, so it cannot be in the launch list. `bands_covered` warns when condition names differ (Y207).

**On other pages, linked from Phases:**

| The reader learns | Page |
|---|---|
| Setting up production: serial, inputs, checklist | Production runs |
| Which mock to use, and that none counts | Mock instruments |
| Auto-confirm runs only in `development` | Operator prompts |
| A profile carries a phase; the three ways to run it | Profiles |
| Turning on the calibration check | Serial numbers and calibration |
| Totals never mix phases; filter by profile | Yield and metrics |
| STDF carries the real mode | Export results |
| A results client's phase is a label (Y205); an undeclared name warns | Results from LabVIEW |
| Full key table | Configuration files |

Serials: outside `development` the run asks when nothing reports one (Y32, Y61, Y177), once per site (Y179). A serial nobody gave stays empty; it is no longer `UUT001`.

### Pages that must change with it

- **Drafts:** Learn 8 and 9, Mock instruments, Operator prompts, Profiles, Serial numbers and calibration, Find flaky tests, Compare two runs. Not in the design's list, but also wrong after the build: Outcomes, Record a value and Sequences say a `verify` with no limit is errored; in `development` it will be done with a warning.
- **Published, changed in commits on `build/docs-check-phases` (10):** `concepts/execution/outcomes`, `how-to/execution/limits`, `spec-driven-testing`, `traceability`, `writing-tests`, `reference/configuration`, `reference/data/models`, `reference/pytest/fixtures`, `tutorial/04-limits`, `tutorial/09-production`.
- **Published, changed there but not committed yet (a snapshot of a running build):** `reference/cli`, `reference/overview/pytest-native`, `concepts/data/sessions`, `integration/runtime/pytest-existing`, `how-to/configuration/mock-mode`, `tutorial/01`, `07` and `quickstart`, `how-to/execution/profiles`, `operator-prompts` and `sequences`, `how-to/overview/mcp-integration`, `reference/data/parquet-schema` and `query-api`, `reference/runtime/api` and `client`, the operator UI pages for launch, live, measurements, metrics and the results list, and four shipped skills. I did not review that text.
- **Named in the design, not touched there:** `concepts/overview/tiers`.

### What waits for code

All of it. On `build/docs-check-phases` the settings and the committed test are committed (`3efd4f37`). The rest, including `--rehearse`, `files_committed`, `all_steps_selected`, the launch page and STDF, is there as uncommitted work in progress. Steps 1 to 3 of the design ship together, so the pages must not go out before them.

## Pages by sidebar topic

Codes give the review and its line: P product, R readers, X explanation, D decisions, C contradictions. "P46" is line 46 of `coverage-product.md`. "Keep" means one source page and no finding; its text was not judged.

Waits:

- **phases**: the phases build.
- **limits rule**: adopted 2026-12-22, not built.
- **part shape**: `nominal` and `tolerance_pct` on a part's characteristic, with `bands:` only for exceptions. Decided 2026-11-16, not built.
- **retries `when`**: decided 2026-12-22; uncommitted work in progress on `build/docs-check-decided`, not on main.
- **metrics rules**: which runs count in yield. Adopted 2026-12-22, not built.
- **fixes branch**: `build/docs-check-plain` or `build/docs-check-decided`, not merged.

### 1. Get started

- **What TesterKit is** (rewrite; batch 4). Is this for me, and what does it not do?
  - Takes in: licence, price, cloud, alpha, tested systems (R128); short comparison table, and when not to use it (R129).
  - Waits for: question 9.
- **Install** (new; batch 4). What do I need on this PC, Windows and VISA included?
  - Takes in: Windows, uv, VISA library, extras, proxy, no internet, one line on uninstall (R24).
  - Waits for: question 9.
- **Quickstart** (rewrite; batch 4). How do I see a test pass and find its result?
  - Takes in: explain `UUT001`; say where results go; no raw files (R117); list examples 01 to 12 as the next step (P282).
  - Waits for: phases.
  - Note: an unknown serial will stay empty instead of `UUT001`.
- **Choose your starting point** (rewrite; batch 4). Which init tier do I need, and what goes in which folder?
  - Takes in: `init --discover`, `new-test` (P85); folders, one repo or several, shared drivers, what to commit, editor help (R26).
  - Waits for: phases, question 8.
- **Add it to an existing pytest project** (rewrite; batch 4). What changes in my tests?
  - Waits for: phases.
  - Note: the page still says a production run is demoted.
- **TesterKit vs TestStand**, **TesterKit vs OpenHTF**, **TesterKit vs OpenTAP** (new; after batch 4, once the pages they link to exist). One page per tool: what are my words called here, and what do I move first? The only pages that compare us with another tool. (Owner, 2026-12-25; replaces "Coming from TestStand, OpenHTF or OpenTAP".)
  - Takes in: what has no equal here, moving order, running both, LabVIEW and spreadsheets (R115).

### 2. Learn

- **1. Measure a rail and judge it** (drafted, needs edits; batch 4). How do I record a value against a limit?
  - Takes in: pages review, every item (X469 to X481).
- **2. Watch it fail** (drafted, needs edits; batch 4). What do a failure and an error look like?
  - Takes in: pages review, every item (X492 to X504).
- **3. Swap in your driver** (drafted, needs edits; batch 4). How do I move from a mock to my driver class?
  - Takes in: pages review, every item (X516 to X528).
- **4. Sweep the input voltage** (drafted, needs edits; batch 4). How do I test many conditions?
  - Takes in: pages review, every item (X540 to X552).
- **5. Move the settings into a sequence** (drafted, needs edits; batch 4). How can limits change without editing Python?
  - Takes in: pages review, every item (X564 to X576).
  - Waits for: phases.
- **6. Describe the part** (drafted, needs the new part shape; batch 6). How do limits come from the spec?
  - Takes in: pages review, every item (X588 to X600).
  - Waits for: part shape, limits rule, phases.
- **7. Connect real instruments** (drafted, needs edits; delete the `conftest.py` clash text; batch 6). How do I describe my station?
  - Takes in: pages review, every item (X612 to X624); the supply now stays on between steps, after a failure and at a prompt (R107).
  - Waits for: fixes branch, question 8.
- **8. Run it in production** (drafted, needs a rewrite for phases; batch 6). What do the fixture, operator and serial number add?
  - Takes in: pages review, every item (X636 to X648).
  - Waits for: phases, question 8.
- **9. Read the results** (drafted, needs the retested board and phases; batch 6). Is the line healthy?
  - Takes in: pages review, every item (X660 to X672).
  - Waits for: phases, metrics rules.

### 3. Fundamentals

- **Simple to advanced** (new, drafted; first page of the section). When is plain pytest enough, and what does each file add?
  - Takes in: today's `concepts/overview/tiers`, which redirects here. It follows examples 01 to 07, with the reason for each addition. (Owner, 2026-12-25)
- **From test to result** (rewrite; batch 4). What happens when a test runs?
- **Runs, steps, vectors, measurements** (rewrite; batch 4). How is a run organised?
  - Takes in: a name is an identity: rename it and its history starts again (D67).
- **Phases** (new; batch 1). What is this run for, and what may stop it?
  - Takes in: the whole subject, updated to the adopted design (D9); a misspelled phase (D117).
  - Waits for: phases, question 1.
- **Outcomes** (drafted, rework; batch 4). Why is this failed, errored or done?
  - Takes in: pages review, every item (X87 to X111); why terminated outranks errored; what errored does to yield (D90); an out-of-limit `measure`: the step says passed (C13).
  - Waits for: phases, metrics rules, fixes branch.
- **Where a setting comes from** (rewrite; batch 4). Which layer wins?
  - Takes in: what merges by name, what is replaced whole, `null` and `[]` (D65).
  - Note: Y218 (191) asks for one page that owns this rule, and for every setting to be checked against it first.
- **Parts, stations and fixtures**: replaced by one concept page each, see "Configuration concepts" below. (Owner, 2026-12-25)
- **Sessions and runs** (rewrite; batch 4). How do the two differ?
  - Takes in: one pytest process, one session; several runs only with several sites (C21).
  - Waits for: phases.
- **Where your data goes** (rewrite; batch 4). What is stored, where, and what survives a crash?
  - Takes in: time zones and a wrong clock (R139); crash or power cut (R140); no edit or delete of one run (R141); clearing trial runs is by age only (R167); the right `runs/runs/{date}` path (C19).
  - Note: what a full disk does is unknown: test before writing.
- **Glossary** (new; batch 4). What does this word mean?

### 3b. Configuration concepts

**Every configuration concept has its own concept page. This is the minimum.** (Owner, 2026-12-25) Each page says what the thing is, why it exists and what TesterKit does with it, with an example. Settings tables stay in the reference, tasks in the how-to pages. The list was made from the configuration models on main `10486c90`; a new kind of file or setting needs a home here.

Status: **drafted** = new page written; **old** = a page exists, to be rewritten; **none** = no concept page today.

**The files**

| Page | File | Status |
|---|---|---|
| Projects | `testerkit.yaml` | none |
| Sequences | `sequences/` | drafted |
| Profiles | `profiles/` | drafted |
| Parts | `parts/` | old |
| Stations | `stations/` | old |
| Instruments | `instruments:` in a station or fixture | none |
| Instrument definitions | `instruments/` | none |
| Fixtures | `fixtures/` | old |
| Assets | `assets/` | none |

**What goes in them**

| Page | Settings | Status |
|---|---|---|
| Phases | `phases`, `test_phase` | drafted |
| Policies | the settings of a phase | drafted |
| Limits | `limits`, `low`, `high`, `nominal`, `comparator`, tolerance, guardband | none |
| Characteristics | `characteristics`, pins, `accuracy`, `bands`, `when` | none |
| Sweeps | `sweeps` and vectors | none |
| Parameters | `params` | none |
| Dependencies | `requires`, `skip` | none |
| Failures and errors | `on_fail`, `on_error`, `timeout_seconds` | none |
| Retries | `retry` | none (a how-to page is drafted) |
| Prompts | `prompt`, `prompts`, `auto_answer`, `auto_confirm` | none |
| Mocks | `mock`, `mock_config`, `mocks`, `mock_instruments` | none |
| Roles | `roles` | none |
| Reservation | `reserve` | none |
| Connections | `connections`, pins, channels | none |
| Routes | `route`, switches | none |
| Sites | `sites`, `multi_site` | none |
| Calibration | `cal_due`, `cal_last`, certificate, lab | none |
| Capabilities | `capabilities` of a definition | old |
| Inputs | `required_inputs`, `dimensions` | none |
| Units | `units` | none |
| Data storage | `data_dir`, `server`, `channels`, `files`, `session`, `stream` | old |
| Where a setting comes from | defaults, `base`, and which file wins | none |

### 4. Build tests

- **Write a test** (rewrite; batch 5). What does a good test look like?
  - Takes in: links to learn enough Python and pytest (R145).
  - Waits for: phases, fixes branch.
- **Record a value** (drafted, rework the middle; batch 5). When do I use verify, measure, observe or stream?
  - Takes in: pages review, every item (X256 to X280); an unknown unit warns; a value can belong to the run (D101); all three differences between verify and measure (C12).
  - Waits for: phases.
- **Limits** (rewrite; batch 6). How do I set pass and fail?
  - Takes in: open with low, high, one-sided and units (R118); no guardband per phase, and why (D99); a reading exactly on the limit passes (X42).
  - Waits for: limits rule, question 3, question 4, question 5.
- **Limits that change with conditions** (rewrite; batch 6). How do bands work?
  - Takes in: `dimensions:` and `units:` (P83); the innermost band wins, not the first (C8).
  - Waits for: limits rule.
- **Limits from a part spec** (rewrite; batch 6). How do tolerance and guardband apply?
  - Takes in: datasheet rows: max only, and min, typ, max (R112); guardband is a percentage; no uncertainty budget (R137).
  - Waits for: part shape, limits rule, question 2, question 3.
- **Sweeps** (drafted, needs edits; batch 5). How do I loop over conditions?
  - Takes in: pages review, every item (X159 to X183); a step that misses `stop` is refused (now confirmed) (D102); the generators work in code too (C11).
  - Waits for: fixes branch, question 8.
- **Sequences** (drafted, needs edits; batch 5). How do I list the steps of a run, and check the file?
  - Takes in: pages review, every item (X195 to X213); a named limit is replaced whole (D84); a test path now narrows the sequence (D85); `validate`, `schema export`, `schema refresh` (P75); one sequence per stage (R148); two steps with one name are refused (X42); `-n 0` with xdist (P294).
  - Waits for: phases.
- **Reuse a sequence** (rewrite; batch 5). How do params and call steps work?
  - Takes in: params do not reach a called sequence by name, and why (D97).
- **Order, dependencies and stopping** (drafted, needs edits; batch 5). What runs after a failure?
  - Takes in: pages review, every item (X123 to X147); `timeout_seconds`: no default, prompts pause it, Windows limit (P53); waiting for a shared instrument does not count (D88); why a skipped step does not meet `requires:` (D89); why a miss carries on and an error stops (D92); `on_error` is missing from the published page (D119).
- **Retries** (drafted, needs `when`; batch 5). What reruns, and what gets recorded?
  - Takes in: pages review, every item (X51 to X75); a shared instrument stays reserved through retries (D100); `AssertionError` does not match a failed verify (C9); a bad `measure` never retries (C10).
  - Waits for: retries `when`, fixes branch, metrics rules.
- **Operator prompts** (drafted, needs edits; batch 1). How do I ask the operator?
  - Takes in: pages review, every item (X378 to X396); why `requires:` protects the steps after a wrong answer (D86); early scans; past answers, never for a serial (D98); a timeout also ends a terminal prompt (C15); with `CI` set, a prompt with no timeout stops the run (C16); a stand-in that is not in `choices` is refused (X42).
  - Waits for: phases, fixes branch.
  - Note: ask for the serial with the launch question, not a prompt step (redesign log, 2026-12-22).
- **Mock instruments** (drafted, needs phases text; batch 1). How do I run without hardware?
  - Takes in: pages review, every item (X317 to X335); flag, environment, profile, project file (D93, C14); testing your drivers and tests (R146); profile mocks do apply to sequence steps (C7).
  - Waits for: phases, fixes branch.
- **Profiles** (drafted, rework; batch 1). How do I vary a run per scenario?
  - Takes in: pages review, every item (X225 to X249); why a profile belongs to one sequence (D96).
  - Waits for: phases.
- **Test context** (rewrite; batch 5). What does the test know about its run?
  - Takes in: `level="run"` (D74).
  - Waits for: fixes branch.
- **Waveforms** (rewrite; batch 5). How do I capture a trace and judge it?
  - Takes in: thinning starts at 20,000 points, not 1,000 (P61); the field is `dt` (C20).
- **Files and images** (keep; batch 5). How do I attach evidence?
- **Live streams** (rewrite; batch 5). How do I record continuously?
  - Takes in: what a crash can lose; slow viewers skip samples (P51); long and overnight tests (R133).
- **Test several units at once** (rewrite; batch 5). How do sites work?
  - Takes in: remove the SQL (P67).
  - Waits for: fixes branch.
- **Change a limit or a spec** (new; batch 6). How do I change it safely, and which units were judged by the old one?
  - Takes in: where to change it, prove it, no re-judging (R22).
  - Waits for: part shape, limits rule.

### 5. Set up the bench

- **Stations** (drafted, needs edits; batch 7). How do I describe a station?
  - Takes in: pages review, every item (X287 to X305); a second bench with another meter (R116); the time zone, and the base file rule (P86, D94); why instruments connect before step 1 (D95); delete the machine id before imaging a PC (D72).
  - Waits for: fixes branch.
- **Find and address instruments** (rewrite; batch 7). What is connected, and why is nothing found?
  - Takes in: VISA library, wrong address, a real setup session (R111); extras `ni`, `lxi`, `pymeasure` (P278).
- **Instrument drivers** (rewrite; batch 7). How do I bring my own driver, and what is recorded from it?
  - Takes in: which method names are recorded (P56, P79); your own bus (a page exists) and your own library (none) (P80); serial, CAN, SSH, flashing (R135); a vendor DLL (R136).
  - Waits for: fixes branch.
- **Serial numbers and calibration** (drafted, needs phases text; batch 1). Is this the right instrument, and is it in cal?
  - Takes in: pages review, every item (X347 to X371); where to see which meter was used; 30-day warning (P55); `asset list`, `show`, `cal` (P76); a wrong instrument stops the run in every phase (D91).
  - Waits for: phases.
- **Parts** (rewrite; batch 6). How do I describe what I test?
  - Takes in: several revisions of one part (P82); a reported part number checks, it does not choose (D69).
  - Waits for: part shape, question 2.
- **Fixtures and wiring** (rewrite; batch 7). Which instrument reaches which pin?
- **Shared instruments and switching** (rewrite; batch 7). How do sites and programs share equipment?
  - Takes in: locks cover one PC (R132); waits have no limit; opposite order is refused (D68).
- **Capabilities and matching** (rewrite; batch 6). Can this station test this part?
  - Takes in: which requirement has a test: only partly (R150); exact names; `unchecked` is not a pass (D76).
  - Waits for: part shape.
- **Instrument definitions** (keep; batch 7). Where do instrument specs come from?
- **From datasheet to tests** (keep, then new part shape; batch 6). Can an agent draft this for me?
  - Waits for: part shape.

### 6. Run and operate

- **Run tests** (rewrite; batch 7). How do I choose what runs, and where?
  - Takes in: how each file is picked; a second file is an error (D63, P290); a test path or step id narrows the default sequence (D64).
  - Waits for: question 1.
- **Production runs** (rewrite; batch 1). What do I set up so a run counts as production?
  - Takes in: the checklist, `required_inputs`, link to Phases (P74); barcode, lot, own fields; no format check (R130); the previous stage is not checked (R131); remove the SQL in the old tutorial step (P67).
  - Waits for: phases.
- **Operator UI tour** (rewrite; batch 7). What is each screen for?
- **Launch a test** (rewrite; batch 7). How does an operator start a run, stop it and test the next unit?
  - Takes in: no Stop button; the next unit is typed again (R108); the Tests and Sequences screens (P87).
  - Waits for: phases.
- **Watch a run live** (keep; batch 7). What is happening now?
- **Interactive sessions** (rewrite; batch 7). How do I use the bench from Python?
  - Takes in: first board from a notebook (R138); link `interactive_station.py` (P283).
  - Waits for: question 8.
- **Traceability** (rewrite; batch 7). What proves how this unit was tested?
  - Takes in: `show --env`, the UUTs screen (P73); `sbom` lists packages installed now, not then (P59); one serial; one bad meter (no answer today) (R113); settings kept, secrets removed (D75); the commit is saved (R174); remove the SQL; import from `testerkit.queries` (P67).
  - Waits for: phases.
- **Build your own operator page** (keep; batch 7). How do I customise the UI?
- **When a unit fails** (new; batch 7). Retest, repair or scrap, and which result is final?
  - Takes in: reading, retest, repair by prompt or input; no repair record (R21).
  - Waits for: metrics rules.

### 7. Analyze results

- **Find and read a run** (rewrite; batch 7). What happened in this run?
  - Takes in: refused, stopped and unfinished runs (P77).
  - Waits for: fixes branch, phases.
- **Explore measurements** (rewrite; batch 7). How does a value vary?
  - Takes in: from characterization to limits; it is Ppk (R134).
- **Yield and metrics** (rewrite; batch 7). Is the line healthy, and can I report this number?
  - Takes in: the date filter changes first-pass yield; DPPM; DPMO (R109); what a unit is; renaming a sequence; station days (D66); alerts: not built in (R143); shorten test time (R147); name the Assets tab (P248).
  - Waits for: metrics rules, phases.
- **Compare two runs** (drafted, needs edits; batch 5). What changed?
  - Takes in: pages review, every item (X439 to X457).
  - Waits for: fixes branch, phases.
- **Find flaky tests** (drafted, rework; batch 5). Which tests are unstable?
  - Takes in: pages review, every item (X408 to X432); a route for people who do not write scripts (R119); `vector_retry` misses unswept tests (C17).
  - Waits for: fixes branch, phases.
- **Read channel data** (keep; batch 7). How do I get time-series data back?
- **Read events** (keep; batch 7). What happened, in order?
- **Export results** (rewrite; batch 7). How do I get a report, STDF or TDMS file?
  - Takes in: what each format leaves out (P57); your own report template (P63, P78, R120); Excel, pandas, BI (R144); printing for a customer (R149); one install table for the extras (P277).
  - Waits for: fixes branch, phases.
- **Ask an agent about results** (rewrite; batch 7). How can AI help me debug?
  - Takes in: the measurement-history tools (P238).
  - Waits for: phases.
- **Check the bench with a known unit** (new; held). Is it the board or my bench?
  - Takes in: reference unit, gauge study (R23).
  - Waits for: golden units design.
  - Note: a phase named `reference` must be declared under `phases:`.

### 8. Connect other tools

- **AI agents** (rewrite; batch 7). How do I connect my agent, and what can it touch?
  - Takes in: run without saving; answer prompts (P84); it can start real runs; data goes to the AI vendor (R114); no auto-confirm on real instruments; not a safety barrier (D71); "AI does not run tests" is wrong (R269).
  - Waits for: phases.
- **Results from LabVIEW, TestStand and scripts** (rewrite; batch 3). How do I record runs from elsewhere without losing any?
  - Takes in: nothing is saved before `finish()` (P50); the phase is only a label (P58, D70); never uploaded; from TestStand to JSON; waveforms (R110); no HTTP route to send a result (P230); C# and other languages (R245).
  - Waits for: fixes branch.
- **Your own test runner** (rewrite; batch 7). How do I use the harness directly?
  - Takes in: there is no OpenHTF bridge (R269).
  - Waits for: fixes branch.
- **Grafana** (rewrite; batch 7). How do I build dashboards?
  - Takes in: no hand-written queries on TesterKit data; warn about the open address (P67).
- **Data warehouse** (rewrite; batch 7). How do I load runs into one?
  - Takes in: keep the file format; drop queries used to ask TesterKit (P67).
- **Logs and external storage** (rewrite; batch 7). How do I send results to other systems?
  - Takes in: MES and ERP: a script, no webhook (R142); the copy path finds no pytest runs (P62); remove the SQL (P67).
  - Waits for: question 8.
- **Send results to a TesterKit server** (new; held). How do I connect this bench to a server and keep it uploading?
  - Takes in: enrol, start at boot, token, address order (P31).
  - Waits for: server release (Y218 (129)).

### Section not settled (question 7)

- **Stop a run safely** (new; batch 3). How do I stop, and what is still switched on afterwards?
  - Takes in: Ctrl-C, Ctrl-\, killed, power cut: does cleanup run? (D27, P81, D87); TesterKit only closes drivers; interlocks must be hardware (R15); a Python 3.13 stop can skip a `finally` (D120).
  - Waits for: question 7.
  - Note: `testerkit stop` is decided, not built.
- **Keep, move and clean up your data** (new; batch 3). How do I back up, move or free space without losing results?
  - Takes in: prune, import, promote, reindex; which folder (P12, D41); backup, disk size, merging benches (R17); why prune refuses or keeps events (P52).
  - Waits for: question 6, question 7.
  - Note: copying during a run and disk use per year: test before writing.
- **Upgrade TesterKit** (new; batch 3). What changes, and can I still see my old results?
  - Takes in: old runs are hidden, not deleted; no converter (Y157) (P19, R16).
  - Waits for: question 7.
- **When something goes wrong** (new; batch 3). I see this message, or my run is missing. What now?
  - Takes in: by symptom, three lines and a link (P37, R18).
  - Waits for: question 7.
- **Set up a station PC** (new; batch 7). How do I get from a blank PC to an operator pressing Start?
  - Takes in: install, pin, start at boot, roll out, roll back (R19); check it before release: `validate` and a mock run (R221).
  - Waits for: question 7, question 9.
- **Who can reach TesterKit** (new; batch 3). Who can open the screens, start runs and read results?
  - Takes in: no login; `--host`; Grafana is open by default (P24, R20, D73).
  - Waits for: question 7; Y222 not merged.
- **Run tests in CI** (new; batch 3). How do I run with no hardware and nobody there?
  - Takes in: mocks, prompts, exit code 0 on an empty reading (P41, R25, D55).
  - Waits for: question 7.

### 9. Reference

- **Command line (`reference/cli`)** (keep, correct; batch 2). What does this command take?
  - Takes in: delete `TESTERKIT_SKIP_DAEMON_NOTIFY` (P65); remove "Query by phase" (P67); add the two missing daemon variables (P267).
  - Waits for: phases, for its phase section.
- **Configuration files (`reference/configuration`)** (keep, correct; batch 2). What does this key do?
  - Takes in: `on_error` and `timeout_seconds` for sequences and steps (P54); `session:`, `files:`, `stream:`, `server:` (P60).
  - Waits for: phases, for its phase section.
- **pytest markers** (keep, correct; batch 2). What does this marker take?
  - Takes in: profile mocks and sweeps replace the code's (D118); there are nine markers (C18).
- **Replication** (keep, correct; batch 2). How do segments reach a server?
  - Takes in: it says no upload loop ships; `testerkit forward` is one (P64).
- **Keep, trim to lookup (31; batch 8):** Benchmarking, Instrument schema, pytest fixtures, pytest-native, Python client, connect, Query API, Models, HTTP API, Skills, Parquet schema, Channels schema, Events schema, Event types, Files schema, Outputs, Performance limits, Event log, Flight streaming, Channels list, Channel detail, Files screen, UUTs screen, Tests screen, Sequences screen, Profiles screen, Parts screen, Stations screen, Fixtures screen, Instruments screen, Designer.

The 20 old index pages go away, as the topic map says.

## Review text not to paste

Main or an adopted decision has overtaken these. The finding keeps its page; the suggested words are wrong.

- **A test path drops the default sequence** (D64, D85). Fixed on main (Y219, Y220): it now narrows the sequence.
- **Phase flags, `refuse:`, "any phase name is accepted"** (D9). Replaced by the adopted phases design.
- **"With no limit the step is errored"** (X195, X564, X588). Not in `development`, once phases are built.
- **"Include the other requirements", "saved as development"** (X359, X365). Settings no longer replace a list, and the run does not start.
- **"With `--mock-instruments` a wrong name is ignored"** (X317) and **"saved as errored although the retry passed"** (X51). Both are fixed on `build/docs-check-plain`.
- **"Errored runs count against yield"** (D90). True today; the metrics rules end it for runs with no failure.
- **"`abort()` is in no published page"** (D70). The client reference has one row for it. The warning is still missing.
- **"Discovery is undocumented"** (P80). `integration/runtime/instruments` covers it; `testerkit.observers` is still missing.

## Check: every finding has one place

| Review | Findings | On a page | Not doing |
|---|---|---|---|
| Product (`coverage-product.md`) | 72 | 55 | 17 |
| Readers (`coverage-readers.md`) | 71 | 55 | 16 |
| Explanation (`coverage-explanation.md`) | 102 | 90 | 12 |
| Decisions (`coverage-decisions.md`) | 46 | 41 | 5 |
| `contradictions.md` | 15 | 15 | 0 |
| Total | 306 | 256 | 50 |

How they were counted: a table row, numbered item or "Also" note is one finding. The SQL line in the product review names eight fixes and counts as eight. Three tables repeat other items and are not counted again: the readers' job list (91 rows, 4 of them found nowhere else and counted), the explanation review's wrong predictions (10), and the product inventory (11 items found nowhere else and counted). Its 16 borrowed techniques already name their page; use them when writing it.

### Not doing, because

- Commands, settings and internals nobody asks about; the reference is enough (9): P93, P94, P95, P96, P97, P98, P99, P100, P101.
- The readers review rejects it itself: signatures, generic lessons, product-by-product pages, gauge calculator, FAQ, uninstall, cloud, internals (8): R250, R251, R252, R253, R254, R255, R256, R257.
- The decisions review rejects it itself: internals, cloud cost, old names, uncertainty, things not built (5): D110, D111, D112, D113, D114.
- Product fault, not a docs gap; a page only states today's behaviour (19): P303, P304, P305, P306, P307, P308, P309, R261, R262, R263, R264, R265, R266, R267, R268, X706, X707, X708, X709.
- A rule for every page, not a page: it goes in the style guide (question 10) (8): X11, X12, X13, X14, X15, X16, X17, X19.
- Example scripts that teach SQL: do not link them (1): P284.

## Order of work

Each batch can ship alone. Until batch 4, pages go into today's folders.

1. **Phases.** Phases, Operator prompts, Mock instruments, Profiles, Serial numbers and calibration, Production runs, and the published pages listed above. Write now against the design; ship with the code. Waits for: phases build steps 1 to 3, question 1.
2. **Wrong text on today's pages.** All 15 contradictions, corrected where they stand, and Command line, Configuration files, pytest markers, Replication. Waits for nothing, except their phase sections. Start here while phases are being built.
3. **Lost data and live hardware.** Results from LabVIEW, TestStand and scripts, Stop a run safely, Keep, move and clean up your data, Upgrade TesterKit, When something goes wrong, Who can reach TesterKit, Run tests in CI. Waits for: question 7 for their place in the sidebar, question 6 for one paragraph, tests of backup and a full disk.
4. **The new sidebar, Get started, Learn 1 to 5, Fundamentals.** What TesterKit is, Install, Quickstart, Choose your starting point, Add it to an existing pytest project, 1. Measure a rail and judge it, 2. Watch it fail, 3. Swap in your driver, 4. Sweep the input voltage, 5. Move the settings into a sequence, From test to result, Runs, steps, vectors, measurements, Outcomes, Where a setting comes from, Parts, stations and fixtures, Sessions and runs, Where your data goes, Glossary. First the parts tied to today's paths: the docs viewer, packaging, the reference generator, skills, `init`, examples, README and website redirects. Waits for: questions 7 to 10; phases for a few lines.
5. **Build tests.** Write a test, Record a value, Sweeps, Sequences, Reuse a sequence, Order, dependencies and stopping, Retries, Test context, Waveforms, Files and images, Live streams, Test several units at once, Compare two runs, Find flaky tests. Waits for: both fixes branches; retries `when` for Retries only.
6. **Limits, parts and the rest of Learn.** 6. Describe the part, 7. Connect real instruments, 8. Run it in production, 9. Read the results, Limits, Limits that change with conditions, Limits from a part spec, Change a limit or a spec, Parts, Capabilities and matching, From datasheet to tests. Waits for: limits rule, part shape, phases, questions 2 to 5.
7. **Bench, run, analyze, connect.** Stations, Find and address instruments, Instrument drivers, Fixtures and wiring, Shared instruments and switching, Instrument definitions, Run tests, Operator UI tour, Launch a test, Watch a run live, Interactive sessions, Traceability, Build your own operator page, When a unit fails, Find and read a run, Explore measurements, Yield and metrics, Read channel data, Read events, Export results, Ask an agent about results, AI agents, Your own test runner, Grafana, Data warehouse, Logs and external storage, Set up a station PC. Waits for: metrics rules for Yield and When a unit fails; phases.
8. **Reference trim,** then delete the old pages. Waits for batches 4 to 7.

**Held:** Check the bench with a known unit, Send results to a TesterKit server. The first waits for the golden units design, the second for the server's release.

Every page: run each example, paste its real output, and follow the style guide once it is adopted.

## Questions for the owner

Three questions already in [docs-morning.md](docs-morning.md) also hold pages here, so they are not repeated: number 1 (phases in the factory template: Phases, Choose your starting point), number 2 (phase on the launch form: Phases, Launch a test) and number 4 (the part shape: every page marked "part shape").

1. If a test path names every test of a sequence, do its prompt steps still run? If not, that run cannot start as production. (Open in phases-design.md; would change Y219.)
2. How does a part file state an uneven window (min, typ, max), and is a typical value ever a limit? (Issues 80, 81, 83.)
3. What does a guardband mean on a one-sided limit? Today it is silently ignored when no comparator is given. (Issue 3; log silent.)
4. Should a misspelled reading name under `limits:` be an error at load? Today a looser limit can apply silently. (Issue 49; log silent.)
5. Should a limit written inside `verify(…)` keep beating the sequence and profile with no notice? (Issue 50; log silent.)
6. Is a data folder on a network drive supported? (Log silent; locks cover one PC.)
7. Do the seven pages under "Section not settled" get their own section, "Deploy and maintain", or go into Run and operate and Connect other tools? The reviews disagree.
8. Do you approve these changes to the map: rename "Interactive sessions" to "Use the bench from Python", "Logs and external storage" to "Send results to other systems", and "Choose your starting point" to "Organise a project"; split Sweeps, Learn 7 and Learn 8?
9. Which operating systems may the docs promise? The automated tests run on Linux only.
10. Do you adopt the style guide, with one added rule: after the first example, state the rule that lets the reader predict a case not shown, with its reason?

## Found while planning

- **The decision log on main does not have the phases design.** Y18, Y44, Y124, Y152, Y185 and Y202 still state the old rules there, and nothing in it points to phases-design.md. The limits rule, retries `when` and the two rules on records and counting have no row either.
- **Product faults the reviews found that are not on the issue list (1 to 101):** `sbom` lists today's packages, not the run's (P303); `data prune` ends in a traceback on the shared folder (P305); events are never pruned on a bench that never uploads, and nothing says why (P306); `discover` says "No instruments found" when no VISA library is installed (R261); results tell the user to "See the upgrade notes", which do not exist (R262); first-pass yield depends on the date filter (R264); `grafana serve` listens on every network address by default (R265).

## Not verified

- No example or command was run. Behaviour comes from the reviews, the source, the logs and the branches.
- I checked on main by search, not by reading every published page in full. "Keep" pages were not reviewed.
- Only the three `build/docs-check-*` branches were compared with main, and two of them were changing while I looked. "Not built" for the limits rule, part shape and metrics rules comes from the redesign log.
- Unknown, and to be tested before writing: copying data during a run, disk use per year, a full disk, installing behind a proxy, any behaviour on Windows.
