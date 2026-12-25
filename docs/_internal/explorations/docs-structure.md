# Docs structure

A structure for TesterKit's user documentation, designed from the product outward. It replaces the topic map in [docs-redesign.md](docs-redesign.md) and the page list in [docs-plan.md](docs-plan.md) if the owner adopts it. Nothing here is adopted, and no page has moved.

- **Written:** 2026-12-25, against `main` at `7ae39de0`.
- **Method:** the inventory was read from the code first (configuration models, pytest plugin, command line, HTTP routes, MCP server, screens, data stores, analysis). The structure was then designed from that list and from other documentation sites, and only afterwards compared with the current plan.
- **Size:** 266 pages in 17 topics: 13 landing, 105 concept, 74 guide, 10 lesson, 1 progression, 40 reference, 3 comparison, 19 screen, 1 troubleshooting.
- **Reader:** a test engineer on a bench or a production line, who may know LabVIEW or TestStand and may not know pytest. Also the operator, the person who analyses yield, the person who runs station PCs, and AI agents that read the docs.

## Deviations from the brief, and what looked wrong in it

1. **The brief names `docs/_meta.json` as the source of the sidebar. There is none.** The in-app viewer builds each sidebar from `<section>/index.md`, and five section folders (`tutorial`, `how-to`, `concepts`, `reference`, `integration`) are fixed in the viewer and in the wheel's packaging rules. How the website builds its sidebar was not checked: its code is not in this repository.
2. **The brief gives examples 01 to 07 as the progression.** The folder has twelve: 01 to 07 are the chain, 08 to 12 are separate topics. Both are used.
3. **The brief lists `main`/`steps` (Y259) and "policy" (Y260) as settled words.** They are decided and not built (#220, #219). Pages that need them are marked as waiting.
4. **The brief says the research on other documentation is in docs-redesign.md.** That file records only its result (the topic sidebar was adopted). The sites were read again for this document; what was taken from each is in the principles.
5. **One planned page is held** (owner question 8): it waits for a decision about its content.
6. **Not every existing page and draft was read in full.** The inventory and every fact stated in a contract were checked in the code or in a decision file. The fate of the 130 published pages and 90 draft files was decided from their titles, headings and the plan's own mapping. A writer must still open the source text.
7. **Three helper agents read the code and the old decision log** and wrote lists that this document uses. Their lists were spot-checked, not re-derived.
8. **Checked afterwards by the coordinator (2026-12-25):** the matrix was compared with the code by a separate script. Every fixture, marker group, pytest option, MCP tool and public Python name has a home; `data index` was missing and is added; numeric accuracy fields and storage tuning fields are covered by their block, not one by one. The first version called several drafts "accepted"; the owner has not accepted any page, and the wording is corrected.
9. **No example was run.** The brief forbids test runs and servers. Every contract names the example to run at writing time.

## 1. Principles

Each principle names the owner's point it comes from (numbers are those of the brief) or the documentation it was taken from.

1. **The sidebar is organised by topic, and a topic holds pages of several kinds.** (Point 1.) TofuPilot's topics each open with an overview and continue with one page per setting. Terraform's Modules topic holds an overview, "Use modules", "Develop modules" and the block reference. Playwright has one page per feature noun. Django's index lists, for each layer, its topic guides, reference and how-to pages side by side.
2. **Each concept has one home page, and the page's title is the concept's name.** Every other page that mentions it says what it is in a few words and links there. (Point 12.)
3. **Everything that has a name gets a home:** each configuration key, fixture, marker, option, command, screen, route, tool, store, event, metric and file format. The coverage matrix in section 5 is the check. A new name in the code needs a row there before it ships. (Points 2 and 3.)
4. **The sidebar follows the order in which a project grows.** Topics 2 to 8 are in the order of examples 01 to 07 and of the Simple to advanced page: tests, limits, sequences, parts, stations and instruments, fixtures, profiles and phases. The first page of each of those topics says what the reader had before it and what was missing. (Point 5.)
5. **The kind of page decides how it opens.** A page that progresses starts from the code the reader has without the new thing. A page that stands alone starts with the thing and what it does. (Point 6.)
6. **A concept, its task and its field list are three pages.** The concept page says what the thing is, shows it, and gives the reason. The guide does a task with commands and real output. The reference lists every field. (Owner, 2026-12-25, as the new Phases, Policies and Set up a phase pages do.) A topic's first concept page summarises each child in a few lines and links to it, as TofuPilot's Phases page and the Instruments draft do.
7. **Every feature's reason comes from the record,** and stands on the first screen of its home page. Each contract names the decision. Where there is none, it says so, and the writer asks the owner. (Point 4.)
8. **No term is used before it is explained.** Each contract lists the pages a reader must have met. Any other concept gets a clause and a link at first use. Every new term comes with an example. (Point 7.)
9. **Every name in an example is identified:** what it is, where it is defined, who provides it, with the pytest link when it is a pytest idea. (Points 8 and 11.)
10. **A page about a kind of file says everything TesterKit does with it.** The Instruments draft lists what TesterKit does for a station's instruments; every such concept page has that section. (Point 9.)
11. **Pages describe what happens at the bench.** pytest's own order of events is left to pytest's documentation, which is linked. (Points 10 and 11.)
12. **Section names are nouns of at most three words,** clear when read alone, because they are also the page navigation, the scroll marker and the link. A page that would scroll far is split. (Points 13 and 17.)
13. **Pages state what the product does.** No comparisons outside the "TesterKit vs" pages, no counts in the text, no special treatment of example names, no scenes about what people do, and none of the forms listed in the style guide. (Points 14, 15 and 16.)
14. **Data is reached through a screen, a command, an MCP tool or the Python API.** No page teaches SQL against TesterKit's store. The file formats stay documented. (Point 18.)
15. **A page that describes behaviour not in `main` is not published,** and a page that waits for a decision is held. Both are marked in the tree.
16. **The settled words are used everywhere:** policy, vector, UUT, role, definition, asset, `main`/`steps`; for limits: nominal, low, high, comparator, tolerance, guardband, bands, when. (Point 21.)
17. **The method carries to another product.** The page kinds, the contract fields, the growth order and the coverage check do not depend on TesterKit. (Point 20.)

## 2. Navigation tree

**Changed with the owner, 2026-12-25:** the tutorial is part of Get started, its lessons under Simple to advanced; the topics stand under plain headings that do not open or close; no heading is called "Setup". The sidebar is a tree: topics are closed until opened, one at a time, and a guide stands under the concept it uses.

In the tables below, ↳ marks a page that stands under the page above it. The Reference topic is divided into small groups: Commands and pytest, Files you write, Python, HTTP and MCP, Saved data.

| Heading | Topics |
|---|---|
| (none, at the top) | Get started |
| Test design | Tests, Limits, Sequences |
| Hardware | Parts, Stations and instruments, Fixtures |
| Operation | Profiles and phases, Runs, Operator UI, Deployment |
| Results | Data, Analysis |
| Connections | AI agents, Integrations |
| Reference | Configuration, Reference |

The website's sidebar already opens one topic at a time and shows one more level from folders. It needs two additions: the headings, and guides under a concept page.

The sidebar shows three levels at most: the topic, its concept pages, and under each concept the guides that use it. A concept title is a noun; a guide title names a task. The address in code font is the proposed address of the page (owner question 1).

Pages marked as held or waiting are listed in section 7.

### 1. Get started

**For:** Decide whether TesterKit fits, install it, and follow one board from a plain pytest test to a production run. **Go here when:** you are new to TesterKit.

| Page | Kind | Question it answers |
|---|---|---|
| Get started `get-started/index` | Landing | Where do I begin? |
| What TesterKit is `get-started/what-testerkit-is` | Concept | What does TesterKit do for me, and what does it leave to me? |
| Install `get-started/install` | Guide | What do I need on this PC, and how do I check the install? |
| Quickstart `get-started/quickstart` | Lesson | How do I see a test pass and find its result? |
| pytest basics `get-started/pytest-basics` | Concept | How much pytest do I need, and where does TesterKit differ from it? |
| First real measurement `get-started/first-real-measurement` | Guide | I have one board and one meter. How do I measure with it today? |
| Simple to advanced `get-started/simple-to-advanced` | Progression | What does each kind of file add, and when is plain pytest enough? |
| ↳ 1. A plain pytest test `get-started/tutorial/plain-test` | Lesson | What does a hardware test look like before TesterKit adds anything? |
| ↳ 2. Saved measurements `get-started/tutorial/saved-measurements` | Lesson | How do I record a reading against a limit, and what does a failure look like? |
| ↳ 3. Limits and sweeps on the test `get-started/tutorial/limits-and-sweeps` | Lesson | How do I state the limit beside the test, and test several input voltages? |
| ↳ 4. A sequence `get-started/tutorial/sequence` | Lesson | How can limits and order change without editing Python? |
| ↳ 5. The part `get-started/tutorial/part` | Lesson | How do limits come from the product's specification? |
| ↳ 6. The station and the fixture `get-started/tutorial/station-and-fixture` | Lesson | How do the instruments and the wiring move out of conftest.py? |
| ↳ 7. Profiles and phases `get-started/tutorial/profiles-and-phases` | Lesson | How does one sequence serve development, characterization and production? |
| ↳ 8. Real instruments `get-started/tutorial/real-instruments` | Lesson | How do I take the same project to a bench? |
| ↳ 9. Results `get-started/tutorial/results` | Lesson | Where are my results, and is the line healthy? |
| Start a project `get-started/start-a-project` | Guide | Which `testerkit init` tier do I need, and what goes where? |
| Existing pytest project `get-started/existing-pytest-project` | Guide | What changes when I add TesterKit to tests I already have? |
| Examples `get-started/examples` | Reference | Which example project shows what? |
| TesterKit vs TestStand `get-started/testerkit-vs-teststand` | Comparison | What are my TestStand words called here, and what do I move first? |
| TesterKit vs OpenHTF `get-started/testerkit-vs-openhtf` | Comparison | What are my OpenHTF words called here, and what do I move first? |
| TesterKit vs OpenTAP `get-started/testerkit-vs-opentap` | Comparison | What are my OpenTAP words called here, and what do I move first? |

### 2. Tests

**For:** The Python you write: what a test is, what it records, and how it loops, retries and asks the operator. **Go here when:** you are writing or changing test code.

| Page | Kind | Question it answers |
|---|---|---|
| Tests `tests/index` | Landing | What can a test do, and which page covers it? |
| Tests `tests/tests` | Concept | What is a test in TesterKit, and what is recorded when it runs? |
| ↳ Write a test `tests/write-a-test` | Guide | How do I write a test that measures, judges and leaves the bench safe? |
| Measurements `tests/measurements` | Concept | What is a measurement, and what does `verify` save? |
| ↳ Record a value `tests/record-a-value` | Guide | Which of verify, measure, observe and stream do I use? |
| Inputs and outputs `tests/inputs-and-outputs` | Concept | How do I record the conditions a reading was taken under, and other values that are not judged? |
| Context `tests/context` | Concept | What does a test know about the run it is in? |
| Sweeps `tests/sweeps` | Concept | How does one test run under many conditions, and what is a vector? |
| ↳ Sweep a condition `tests/sweep-a-condition` | Guide | How do I write a sweep in code and in a sequence, and stop it early? |
| Retries `tests/retries` | Concept | What is retried, when, and what is saved of each attempt? |
| ↳ Retry a step `tests/retry-a-step` | Guide | How do I set retries in code, in a sequence and in a profile? |
| Prompts `tests/prompts` | Concept | How does a test ask the operator something, and who can answer? |
| ↳ Ask the operator `tests/ask-the-operator` | Guide | How do I write a prompt as a step and inside a test? |
| ↳ Automatic answers `tests/automatic-answers` | Concept | How does a run with prompts go on when nobody is there? |
| Waveforms `tests/waveforms` | Concept | How is a captured trace saved, and how does a reading point to it? |
| ↳ Capture a waveform `tests/capture-a-waveform` | Guide | How do I save a trace and judge numbers taken from it? |
| Attach a file `tests/attach-a-file` | Guide | How do I save a photo, a log or a vendor file with a run? |
| Stream a signal `tests/stream-a-signal` | Guide | How do I record a signal continuously during a test or from a script? |
| Program the board `tests/program-the-board` | Guide | How do I load firmware as a step and record its version? |
| Debug a test `tests/debug-a-test` | Guide | How do I step through a test, in a terminal or in VS Code? |

### 3. Limits

**For:** How a reading is judged: the forms a limit takes, where it is written, and how it follows a specification. **Go here when:** you set or change what passes and fails.

| Page | Kind | Question it answers |
|---|---|---|
| Limits `limits/index` | Landing | Which page covers the limit I need? |
| Limits `limits/limits` | Concept | What is a limit in TesterKit, and where can I write one? |
| ↳ Set a limit `limits/set-a-limit` | Guide | How do I write a limit in the test, on the test, in a sequence and in a profile? |
| Comparators `limits/comparators` | Concept | How do I write a one-sided, exact or open-ended limit? |
| Tolerances `limits/tolerances` | Concept | How do I write a limit as a nominal value and a tolerance? |
| Guardbands `limits/guardbands` | Concept | How do I tighten a limit to allow for measurement error? |
| Bands `limits/bands` | Concept | How does a limit change with the conditions of the reading? |
| Condition names `limits/condition-names` | Concept | What is a condition, where does its value come from, and how must names match? |
| ↳ Vary a limit `limits/vary-a-limit` | Guide | How do I write bands for a limit and check that every condition is covered? |
| Spec limits `limits/spec-limits` | Concept | How does a limit follow the part's specification? |
| ↳ Derive limits from a part `limits/derive-limits` | Guide | How do I link a step's limits to a characteristic? |
| Limit functions `limits/limit-functions` | Concept | How do I compute a limit in Python? |
| Units `limits/units` | Concept | Which units can I write, and what happens with one TesterKit does not know? |
| Trace a limit `limits/trace-a-limit` | Guide | Which limit judged this reading, and where was it written? |
| Change a limit `limits/change-a-limit` | Guide | How do I change a limit or a spec, and which units were judged by the old one? |
| Measurement confidence `limits/measurement-confidence` | Concept | What does a pass not tell me about the reading? |

### 4. Sequences

**For:** The file that lists the steps of a run: their order, their settings, and what happens when one fails. **Go here when:** limits, order or operator questions should change without editing Python.

| Page | Kind | Question it answers |
|---|---|---|
| Sequences `sequences/sequences` | Concept | What is a sequence, and what does it add to the tests pytest already collects? |
| ↳ Write a sequence `sequences/write-a-sequence` | Guide | How do I create a sequence, run it, and check the file? |
| Steps `sequences/steps` | Concept | What is a step, what kinds are there, and how is one named? |
| Actions `sequences/actions` | Concept | How do I run code that does something but judges nothing? |
| Called sequences `sequences/called-sequences` | Concept | How does one sequence run another? |
| ↳ Reuse a sequence `sequences/reuse-a-sequence` | Guide | How do I call a sequence with different values, once or in a sweep? |
| Setup and cleanup `sequences/setup-and-cleanup` | Concept | What runs before and after the tests, and what runs when something goes wrong? |
| Parameters `sequences/parameters` | Concept | How does a step get its input values? |
| Dependencies `sequences/dependencies` | Concept | How does a step depend on an earlier one? |
| Skips `sequences/skips` | Concept | How is a step left out, and how does that show in the results? |
| Failures and errors `sequences/failures-and-errors` | Concept | What runs after a step fails or errors? |
| ↳ Control the flow `sequences/control-the-flow` | Guide | How do I order steps, make one depend on another, and stop early? |
| Timeouts `sequences/timeouts` | Concept | How do I limit how long a step may take? |
| Step selection `sequences/step-selection` | Concept | What happens when I run only part of a sequence? |
| Marks `sequences/marks` | Concept | How do I put a pytest mark on a step from the sequence file? |

### 5. Parts

**For:** The product under test described in a file: what it specifies, at which pin, and which revision. **Go here when:** limits should come from the product's specification.

| Page | Kind | Question it answers |
|---|---|---|
| Parts `parts/parts` | Concept | What is a part file, and what does TesterKit do with it? |
| ↳ Describe a part `parts/describe-a-part` | Guide | How do I write a part file from a datasheet? |
| Characteristics `parts/characteristics` | Concept | What is a characteristic, and how does a specified value vary with conditions? |
| Pins `parts/pins` | Concept | How do I name the points of the unit that are measured or driven? |
| Signal groups `parts/signal-groups` | Concept | How do I describe a bus such as SPI or I2C on the part? |
| UUT drivers `parts/uut-drivers` | Concept | How does a test talk to the unit itself? |

### 6. Stations and instruments

**For:** The bench described in files: its instruments, their drivers and addresses, and each physical unit with its calibration. **Go here when:** instruments should be set up by TesterKit, not by your own conftest.py.

| Page | Kind | Question it answers |
|---|---|---|
| Stations and instruments `stations/index` | Landing | Which page covers my bench question? |
| Stations `stations/stations` | Concept | What is a station, and how does a run find the right one? |
| ↳ Set up a station `stations/set-up-a-station` | Guide | How do I get from a bench of instruments to a station file that checks out? |
| Instruments `stations/instruments` | Concept | What does TesterKit do with the instruments I list in a station? |
| Roles `stations/roles` | Concept | Why does a test ask for `dmm` and not for a model or an address? |
| Drivers `stations/drivers` | Concept | What is a driver, and what does TesterKit require of mine? |
| ↳ Bring a driver `stations/bring-a-driver` | Guide | How do I use a library's driver, or write my own class? |
| ↳ Recorded driver calls `stations/recorded-calls` | Concept | Which driver calls does TesterKit record by itself? |
| Addresses `stations/addresses` | Concept | How does TesterKit know where an instrument is? |
| ↳ Find instruments `stations/find-instruments` | Guide | What is connected to this PC, and why is nothing found? |
| Identity checks `stations/identity-checks` | Concept | How does a run make sure the right instrument is at the address? |
| Reservation `stations/reservation` | Concept | What stops two tests from using one instrument at once? |
| Mocks `stations/mocks` | Concept | How does a test run without its instruments? |
| ↳ Run without hardware `stations/run-without-hardware` | Guide | How do I set mock values and test my tests before the bench exists? |
| Instrument definitions `stations/instrument-definitions` | Concept | What is a definition file, and when do I need one? |
| ↳ Write a definition `stations/write-a-definition` | Guide | How do I describe my instrument's model from its datasheet? |
| Capabilities `stations/capabilities` | Concept | How does a definition say what an instrument can measure or source, and how well? |
| Matching `stations/matching` | Concept | Can this station test this part? |
| ↳ Check a match `stations/check-a-match` | Guide | How do I see which stations can test a part, and what is missing? |
| Assets `stations/assets` | Concept | How do I record one physical instrument, station or fixture? |
| Calibration `stations/calibration` | Concept | How does a run know whether an instrument is in calibration? |
| ↳ Track calibration `stations/track-calibration` | Guide | How do I enter calibration dates and require valid calibration? |

### 7. Fixtures

**For:** The hardware between the unit and the bench: which pin reaches which instrument, on how many positions. **Go here when:** results should name the pin measured, or several units are tested at once.

| Page | Kind | Question it answers |
|---|---|---|
| Fixtures `fixtures/fixtures` | Concept | What is a fixture file, and when does a test need one? |
| Connections `fixtures/connections` | Concept | How does a file say which pin is wired to which instrument channel? |
| ↳ Wire a fixture `fixtures/wire-a-fixture` | Guide | How do I write a fixture file and check it against the part and the station? |
| ↳ Use connections in a test `fixtures/use-connections` | Guide | How does a test measure at a pin without naming an instrument? |
| Sites `fixtures/sites` | Concept | How does one fixture hold several units, and how do they run? |
| ↳ Test several units at once `fixtures/test-several-units` | Guide | How do I go from one unit to two without changing the test? |
| Shared instruments `fixtures/shared-instruments` | Concept | How do several sites use one instrument? |
| Routes `fixtures/routes` | Concept | How does a switch connect one instrument to many pins? |

### 8. Profiles and phases

**For:** One sequence run in different situations, and what a run must meet for the stage of testing it is in. **Go here when:** the same tests serve development, characterization and production.

| Page | Kind | Question it answers |
|---|---|---|
| Profiles and phases `profiles/index` | Landing | Which page covers profiles, phases and production? |
| Profiles `profiles/profiles` | Concept | What is a profile, and what can it change? |
| ↳ Write a profile `profiles/write-a-profile` | Guide | How do I create a profile, override a step and run it? |
| Phases `profiles/phases` | Concept | What is a phase, and why does each run have one? |
| ↳ Set up a phase `profiles/set-up-a-phase` | Guide | How do I declare a phase, choose its policies and select it? |
| Policies `profiles/policies` | Concept | What can a phase require of every run, and what does each policy prevent? |
| Rehearsals `profiles/rehearsals` | Concept | How do I try a production profile without the run counting? |
| Production setup `profiles/production-setup` | Guide | What do I set up so that runs count as production? |

### 9. Runs

**For:** Starting a run, saying which unit it tests, how it ends, and how to stop it. **Go here when:** tests exist and somebody has to run them.

| Page | Kind | Question it answers |
|---|---|---|
| Runs `runs/index` | Landing | Which page covers starting, identifying and ending a run? |
| Runs `runs/runs` | Concept | What is a run, and when does one exist? |
| Run lifecycle `runs/run-lifecycle` | Concept | What happens between the command I type and the result I look up? |
| ↳ Run a test `runs/run-a-test` | Guide | How do I start a run from the command line and choose what runs? |
| Run selection `runs/run-selection` | Concept | How does a run choose its station, fixture, sequence, profile, part and phase? |
| ↳ Several products on one bench `runs/several-products` | Guide | How do I keep the right sequence, fixture and part together for each product? |
| Launch requests `runs/launch-requests` | Concept | Does a run started from a screen, the HTTP API or an AI tool get the same choices as the command line? |
| Unit identity `runs/unit-identity` | Concept | How does a run know which unit it is testing? |
| Required inputs `runs/required-inputs` | Concept | How do I make every run record a work order, an operator or another value? |
| Outcomes `runs/outcomes` | Concept | What do passed, failed, errored, done, skipped, terminated and aborted mean? |
| Stop a run `runs/stop-a-run` | Guide | How do I stop a run, and what is still switched on afterwards? |
| Answer a prompt `runs/answer-a-prompt` | Guide | A run is waiting for an answer. Where can I give it? |
| Bench sessions `runs/bench-sessions` | Concept | How do I use the station's instruments from a script or a notebook, without a test? |
| ↳ Use the bench from Python `runs/use-the-bench` | Guide | How do I connect, read an instrument and watch it live? |

### 10. Operator UI

**For:** The screens `testerkit serve` shows: starting runs, answering questions, and reading results and configuration. **Go here when:** somebody uses TesterKit in a browser.

| Page | Kind | Question it answers |
|---|---|---|
| Tour `operator-ui/tour` | Landing | What is each screen for, and how do I open the screens? |
| Operator guide `operator-ui/operator-guide` | Guide | I run the tests. How do I start one, answer its questions and test the next unit? |
| Dashboard `operator-ui/dashboard` | Screen | What does the first screen show? |
| Launch `operator-ui/launch` | Screen | How do I start a run from the browser? |
| Live run `operator-ui/live` | Screen | What is happening in the run right now? |
| Results `operator-ui/results` | Screen | Where is the list of runs, and how do I filter it? |
| Run page `operator-ui/run-page` | Screen | What does one run's page show? |
| Metrics `operator-ui/metrics` | Screen | Where do I see yield, Pareto, Ppk, retest, time loss and asset use? |
| Measurements `operator-ui/measurements` | Screen | How do I look at one measurement across runs and conditions? |
| Events `operator-ui/events` | Screen | Where is the list of everything that happened? |
| Channels `operator-ui/channels` | Screen | Where are recorded signals, and how do I watch one live? |
| Files `operator-ui/files` | Screen | Where are attached files, and how do I preview one? |
| Stations `operator-ui/stations` | Screen | What does the Stations screen show about a bench? |
| Parts `operator-ui/parts` | Screen | What does the Parts screen show, and which stations fit a part? |
| Fixtures `operator-ui/fixtures` | Screen | What does the Fixtures screen show about wiring? |
| Instruments `operator-ui/instruments` | Screen | Where are the instrument definitions and the physical instruments? |
| UUTs `operator-ui/uuts` | Screen | Where is the history of each unit? |
| Tests `operator-ui/tests` | Screen | Where are the test files, and can I start one from here? |
| Sequences `operator-ui/sequences` | Screen | Where do I see a sequence with the values each layer sets? |
| Profiles `operator-ui/profiles` | Screen | Where do I see what a profile changes? |
| System designer `operator-ui/designer` | Screen | What is the experimental designer for? |
| Custom pages `operator-ui/custom-pages` | Guide | How do I add my own page to the operator UI? |

### 11. Deployment

**For:** Putting TesterKit on a station PC, keeping it running, and running tests with nobody there. **Go here when:** a bench moves from a desk to a line.

| Page | Kind | Question it answers |
|---|---|---|
| Deployment `deployment/index` | Landing | What do I do to take a project to the line and keep it there? |
| Go live `deployment/go-live` | Guide | What has to be in place before the first production unit? |
| Station PC `deployment/station-pc` | Guide | How do I get from a blank PC to an operator pressing Start? |
| CI `deployment/ci` | Guide | How do I run the tests with no hardware and nobody there? |
| Upgrades `deployment/upgrades` | Guide | What changes when I upgrade TesterKit, and can I still see my old results? |
| Benchmark `deployment/benchmark` | Guide | How fast are the data stores on this machine? |
| Network access `deployment/network-access` | Guide | Which addresses do TesterKit's servers listen on, and who can reach them? |
| Troubleshooting `deployment/troubleshooting` | Troubleshooting | I see this message, or my run is missing. What now? |

### 12. Data

**For:** What TesterKit saves, in what shape, where it lives, and how to keep, move and read it. **Go here when:** you want to know what was recorded or where it is.

| Page | Kind | Question it answers |
|---|---|---|
| Data `data/index` | Landing | Which page covers the data question I have? |
| Data model `data/data-model` | Concept | How is a saved run organised? |
| Step records `data/step-records` | Concept | What is saved about each step, including the ones that did not run? |
| Sessions `data/sessions` | Concept | What is a session, and how does it differ from a run? |
| Data stores `data/data-stores` | Concept | What is stored, in which of the four stores, and what survives a crash? |
| Events `data/events` | Concept | What is the event record, and what is in it? |
| ↳ Read events `data/read-events` | Guide | How do I list what happened in a run or a session? |
| Channels `data/channels` | Concept | How are signals over time stored and named? |
| ↳ Read channel data `data/read-channel-data` | Guide | How do I get a recorded signal back, or follow it live? |
| Files `data/files` | Concept | How are attached files stored and found again? |
| Run configuration `data/run-configuration` | Concept | Which files and settings was this run made with? |
| Traceability `data/traceability` | Concept | What does a saved run say about the unit, the bench, the people and the code? |
| ↳ Trace a unit `data/trace-a-unit` | Guide | How do I show how a given unit was tested? |
| Data directory `data/data-directory` | Concept | Where is my data, and how does TesterKit choose the folder? |
| ↳ Manage data `data/manage-data` | Guide | How do I back up, move, merge or free space without losing results? |
| ↳ Storage settings `data/storage-settings` | Concept | Which storage settings can I change, and when would I? |
| Time zones `data/time-zones` | Concept | In which time zone are results stored and shown? |
| Refused runs `data/refused-runs` | Concept | Why is a run file not in my lists, and how do I get it back? |
| Background services `data/background-services` | Concept | What are the TesterKit processes that keep running, and when do I touch them? |

### 13. Analysis

**For:** Reading results: one run, one measurement over many runs, the health of a line, and getting data out. **Go here when:** a run has finished and you have a question about it.

| Page | Kind | Question it answers |
|---|---|---|
| Analysis `analysis/index` | Landing | Which page answers my question about results? |
| Find a run `analysis/find-a-run` | Guide | How do I find a run and read what happened in it? |
| Failed units `analysis/failed-units` | Guide | A unit failed. What do I look at, and which result is final after a retest? |
| Diagnosis `analysis/diagnosis` | Concept | What does TesterKit report about a failed reading? |
| Comparable results `analysis/comparable-results` | Concept | When are two results the same measurement on the same unit under the same conditions? |
| Explore measurements `analysis/explore-measurements` | Guide | How does one measurement vary across units, conditions and time? |
| Metrics `analysis/metrics` | Concept | Which metrics does TesterKit compute, over which runs? |
| Yield `analysis/yield` | Concept | What are first-pass yield, final yield and rolled throughput yield here? |
| Defect rates `analysis/defect-rates` | Concept | What are DPMO and DPPM here? |
| Pareto `analysis/pareto` | Concept | Which steps or measurements fail most? |
| Process capability `analysis/process-capability` | Concept | What are Ppk and Pp here, and when is there enough data? |
| Retest rate `analysis/retest-rate` | Concept | How often are units run again? |
| Time loss `analysis/time-loss` | Concept | How much test time went to failed and errored runs? |
| Asset utilization `analysis/asset-utilization` | Concept | How much is each instrument used? |
| Check line health `analysis/check-line-health` | Guide | Is the line healthy today, and what should I look at first? |
| Compare two runs `analysis/compare-runs` | Guide | What changed between two runs? |
| Flaky tests `analysis/flaky-tests` | Guide | Which tests pass only after a retry? |
| Reports `analysis/reports` | Guide | How do I produce a report of one run, with my own layout? |
| Exports `analysis/exports` | Guide | How do I get a run out as CSV, JSON, STDF, HDF5, TDMS or MDF4? |
| Query from Python `analysis/query-from-python` | Guide | How do I read runs, steps and measurements in my own script? |
| Reference units `analysis/reference-units` | Guide | Is it the board or my bench? How do I check the bench with a known unit? |

### 14. AI agents

**For:** What an AI assistant can read and do in a TesterKit project, and how to connect one. **Go here when:** you work with an AI coding assistant.

| Page | Kind | Question it answers |
|---|---|---|
| AI agents `ai-agents/index` | Concept | What can an AI assistant do with TesterKit, and what does TesterKit not do? |
| ↳ Connect an agent `ai-agents/connect-an-agent` | Guide | How do I set up Claude Code, Claude Desktop, Copilot, Cursor, Codex or Cline? |
| MCP server `ai-agents/mcp-server` | Concept | What is the MCP server, and which tools does it offer? |
| Skills `ai-agents/skills` | Concept | What are the Agent Skills TesterKit ships, and what does each do? |
| Agent runs `ai-agents/agent-runs` | Concept | What happens when an assistant starts a run or answers a prompt? |
| Ask an agent about results `ai-agents/ask-about-results` | Guide | How do I have an assistant find runs, explain a failure or compute yield? |
| Datasheet to tests `ai-agents/datasheet-to-tests` | Guide | How do I have an assistant turn a datasheet into a part, a definition and tests? |
| Docs for agents `ai-agents/docs-for-agents` | Concept | How does an assistant read these docs? |

### 15. Integrations

**For:** Using TesterKit with other test tools, editors, dashboards and systems. **Go here when:** TesterKit has to work with something else.

| Page | Kind | Question it answers |
|---|---|---|
| Integrations `integrations/index` | Landing | Which page covers the tool I want to connect? |
| Results client `integrations/results-client` | Concept | How do results from LabVIEW, TestStand or my own scripts get into TesterKit? |
| ↳ Record runs from another tool `integrations/record-external-runs` | Guide | How do I write a run from a script, without losing it on a crash? |
| Test harness `integrations/test-harness` | Guide | How do I use TesterKit's measuring and saving from a runner that is not pytest? |
| VS Code `integrations/vs-code` | Guide | How do tests, sequence steps and TesterKit files behave in VS Code? |
| Grafana `integrations/grafana` | Guide | How do I show TesterKit data on Grafana dashboards? |
| Data warehouse `integrations/data-warehouse` | Guide | How do I load my run files into a warehouse or a lakehouse? |
| External systems `integrations/external-systems` | Guide | How do I send results to an MES, a database or a log system? |
| Extension points `integrations/extension-points` | Concept | Where can I plug my own code into TesterKit? |
| TesterKit server `integrations/server` | Guide | How do I send this bench's data to a TesterKit server? |

### 16. Configuration

**For:** Rules every TesterKit file follows: the project file, how files build on each other, which setting wins, and how files are checked. **Go here when:** you have several files and want to know how they fit together.

| Page | Kind | Question it answers |
|---|---|---|
| Configuration `configuration/index` | Landing | How do the files fit together? |
| Projects `configuration/projects` | Concept | What is a TesterKit project, and what does testerkit.yaml hold? |
| Settings on a test `configuration/settings-on-a-test` | Concept | How can a setting sit on the test in code and later move to a file? |
| Setting precedence `configuration/setting-precedence` | Concept | When a setting is written in several places, which one applies? |
| Base definitions `configuration/base-definitions` | Concept | How does one file build on another? |
| Validation `configuration/validation` | Concept | When and how does TesterKit tell me a file is wrong? |
| Editor support `configuration/editor-support` | Guide | How do I get completion and error marks for TesterKit files in my editor? |

### 17. Reference

**For:** Every command, setting, field and stored column, for looking up. **Go here when:** you know what you want and need the exact name.

| Page | Kind | Question it answers |
|---|---|---|
| Reference `reference/index` | Landing | Where is the exact name I need? |
| Command line `reference/cli` | Reference | What does this `testerkit` command take? |
| pytest options `reference/pytest-options` | Reference | Which options does TesterKit add to `pytest`? |
| pytest fixtures `reference/pytest-fixtures` | Reference | Which fixtures does TesterKit provide, and what does each return? |
| pytest markers `reference/pytest-markers` | Reference | What does each `testerkit_*` marker take? |
| Environment variables `reference/environment-variables` | Reference | Which environment variables does TesterKit read? |
| Project file `reference/project-file` | Reference | What does each key of testerkit.yaml do? |
| Sequence file `reference/sequence-file` | Reference | What does each key of a sequence and a step do? |
| Profile file `reference/profile-file` | Reference | What does each key of a profile do? |
| Part file `reference/part-file` | Reference | What does each key of a part do? |
| Station file `reference/station-file` | Reference | What does each key of a station and an instrument entry do? |
| Fixture file `reference/fixture-file` | Reference | What does each key of a fixture do? |
| Instrument definition file `reference/instrument-file` | Reference | What does each key of an instrument definition do? |
| Capability examples `reference/capability-cookbook` | Reference | How is this kind of datasheet line written as a capability? |
| Asset file `reference/asset-file` | Reference | What does each key of an asset do? |
| Limit fields `reference/limit-fields` | Reference | What does each key of a limit do? |
| Units `reference/units` | Reference | Which unit symbols and quantities ship with TesterKit? |
| Value lists `reference/value-lists` | Reference | Which values may this field take? |
| Recording functions `reference/python-verbs` | Reference | What are the signatures of `verify`, `measure`, `observe` and `stream`? |
| Context `reference/python-context` | Reference | Which attributes and methods does `context` have? |
| Types `reference/python-types` | Reference | What are `Limit`, `Waveform`, `XYData`, `Outcome`, `Mock` and the sweep generators? |
| Channels and files `reference/python-channels-files` | Reference | What do `testerkit.channels` and `testerkit.files` offer? |
| connect `reference/python-connect` | Reference | What does `testerkit.connect()` return, and what can it do? |
| Results client `reference/python-client` | Reference | What are the methods of `TesterKitClient` and its builders? |
| Query API `reference/python-queries` | Reference | Which query classes and methods are there? |
| Test harness `reference/python-harness` | Reference | What does `TestHarness` offer? |
| HTTP API `reference/http-api` | Reference | Which routes are there, and what does each take and return? |
| MCP tools `reference/mcp-tools` | Reference | Which tools does the MCP server offer, and what does each take? |
| Run file `reference/run-file` | Reference | What is in a saved run file? |
| Events `reference/event-types` | Reference | Which events are there, and what does each carry? |
| Channel file `reference/channels-schema` | Reference | What is in a channel file? |
| File records `reference/files-schema` | Reference | What is saved beside each attached file? |
| Run configuration file `reference/run-config-file` | Reference | What is in the configuration saved with a run? |
| Data models `reference/data-models` | Reference | What are the fields of the objects the API returns? |
| Export formats `reference/export-formats` | Reference | What does each export format hold, and what does it leave out? |
| Metric definitions `reference/metric-definitions` | Reference | What is the exact formula of each metric? |
| Driver libraries `reference/driver-libraries` | Reference | Which driver libraries does TesterKit recognise, and what is recorded from each? |
| Performance limits `reference/performance-limits` | Reference | How much data and how fast? |
| Replication `reference/replication` | Reference | How do data files reach a server? |
| Glossary `reference/glossary` | Reference | What does this word mean here? |

## 3. Page kinds

Every page has front matter with its title, its kind and a one-line summary, which is the question it answers. The site and `testerkit docs list` can print that line, so a reader or an agent can choose a page without opening it. (`testerkit docs list` does not print it today; that is a product change to ask for.)

Rules for every kind:

- The first paragraph says what the page is about in words a newcomer has met. It contains no word that is explained later.
- Code blocks start with the file's path as a comment. Every name in the first block is identified in the sentence after it.
- The last section is **Related pages**: at most five links, each with one line that says what the reader finds there.
- Nothing from the style guide's "Forms to avoid" list.
- Every example was run as written on `main`, and its output is pasted from that run.

### Landing

Opens a topic. Read by somebody deciding where to go.

1. One sentence: what the topic is for.
2. **Before this topic** (topics 2 to 8 only): what the reader has without it, and what is missing, in two or three sentences taken from the matching section of Simple to advanced.
3. **Pages**: every page of the topic, one line each, concepts first.

Never: a definition that the concept page should hold, code, settings. Length: under 150 words plus the list. Links: only into its own topic, except "Before this topic".

A topic named after one concept (Sequences, Parts, Fixtures) has no landing; its concept page comes first and ends with the list of pages.

### Concept

The home of one idea. Stands alone: a reader can arrive from a search.

1. **Definition and example together.** One sentence that says what the thing is, by what it is and not by an effect it has. An example beside it: the smallest file or code that shows it, or a list of concrete cases ("a phase, such as validation or production").
2. **The reason, on the first screen.** What the reader's project lacks without it, stated as a product fact, from the recorded decision. Then when the reader does not need it.
3. **One section per aspect,** each a noun. A section starts with one to three sentences of reason, then shows the example changed to illustrate it, then the result. A section that summarises a child page has at most five lines and ends with the link.
4. **What TesterKit does with it,** for a page about a kind of file or a setting: everything the product does once the reader has written it.
5. **Relations:** how it differs from its neighbours, each in a sentence with a link. If the word means something else in pytest or in everyday use, say so once.
6. **Related pages:** its guide, its reference entry, its neighbours.

Never: a command to type, a table of settings, a full field list, steps to follow, another tool's name, a count of items, a second idea that needs more than a few sentences. Example snippets of a file are examples, not instructions.

Length: 400 to 700 words plus examples. Longer means a second idea is on the page: split it. Links: to its guide and to its reference anchor; guides and reference link back.

### Guide

One task, for a reader who has met the concept.

1. One sentence: what the reader will have at the end. One sentence: the concept pages it relies on, linked.
2. **Sections in the order of the work,** each named by the thing made or changed ("Phase declaration", not "Declare the phase"; the page's title may name the task).
3. In each section: one sentence of reason, the file or command, the real output.
4. **The failure:** the message the reader gets when the step is done wrong, as printed, and what to change.
5. **Special cases** last: each starts with its rule in bold.
6. **Related pages.**

Never: a definition longer than a clause, the history of a decision, a full field list, tabs that hide a step. Length: 300 to 600 words plus code. Links: back to its concepts; forward to the next task.

### Lesson and Progression

A page that builds on the one before. The tutorial's lessons and Simple to advanced.

1. **Starting point:** the code or files from the previous lesson, shown.
2. **Missing piece:** what that code cannot do, shown with its real output.
3. **The new thing:** the smallest change that supplies it, with every new name identified.
4. **The run:** the command and its real output.
5. **Missing piece** again, leading to the next lesson.

A lesson teaches one example project and uses "we". It defines a new term in one sentence and links to its home; it does not explain the term in depth. Never: a choice between alternatives, a settings table, a term from a later lesson. Length: 500 to 800 words plus code for a lesson; Simple to advanced has one short section per stage. Every lesson can be played back from its own text in an empty folder.

### Screen

One screen of the operator UI.

1. One sentence: what the screen is for, and who uses it.
2. **Contents:** what is on it, in the words printed on the screen.
3. **Actions:** what can be done there.
4. **Filters:** and that they are kept in the address.
5. **Empty state:** what the screen says when there is nothing to show.
6. **Related pages:** the concept behind the data, and the command or tool that gives the same answer.

Never: how the screen gets its data, a concept explained in depth. Length: 150 to 300 words and one screenshot.

### Reference

For looking up. Generated from the code wherever a generator exists; text between generator markers is never edited by hand.

1. One sentence: what is listed.
2. One entry per name, with the name exactly as typed as its anchor: type, default, allowed values, one line of meaning, a link to the concept page that owns it.
3. Entries are grouped under noun headings and sorted so that a name can be found without search.

Never: reasons, tutorials, more than one line of prose per entry. Length: as long as the list. Links: every entry links to its home; no home links to a reference page without naming the anchor.

### Comparison

Only pages titled "TesterKit vs ___". A vocabulary table, what has an equivalent, what has none, and an order for moving. States facts about TesterKit and uses the other tool's words only to name its things. Written after the pages it links to exist.

### Troubleshooting

One page. Each entry: the message or the symptom as the reader sees it, the cause in one sentence, the first thing to do, a link. No entry is longer than three lines.

### How the kinds connect

| From | Links to | With |
|---|---|---|
| Concept | its guides, its reference anchor, neighbouring concepts | Related pages; one clause and a link at first mention |
| Guide | the concepts it relies on (first paragraph), the reference anchors of the keys it uses | inline |
| Lesson | the home of each new term | one sentence and a link |
| Reference entry | the concept that owns the name | one link per entry |
| Screen | the concept behind its data; the equivalent command | Related pages |
| Landing | every page of its topic | list |

A reader moves from the first test to production along one line: Quickstart, the tutorial's lessons in order (or Simple to advanced, which is the same route on one page), then for each stage the concept page and its guide, then Go live.

## 4. Page contracts

One contract per page, in sidebar order. Fields:

- **Answers:** the question the page answers. Text that does not answer it is cut.
- **Owns:** the concepts and names whose home this page is. A guide, a lesson or a screen owns none unless stated.
- **Sections:** the section names, in order. "Related pages" always follows and is not repeated here.
- **Why:** the recorded reason and its source. Y-numbers are in `docs/_internal/decisions/` or, where that folder has no file for the area yet, in the old log `docs/_internal/explorations/sequences-and-yaml.md`. "phases-design" is `phases-design.md`. "Point n" is the owner's guidance as numbered in the brief.
- **Shows:** the example project or code the page uses. Run it on `main` before writing.
- **Needs:** pages the reader must have met. Any other concept gets a clause and a link.
- **Links:** pages it links to, beyond those in Needs.
- **From:** the existing page or draft it uses. `pub:` is a published page under `docs/`, `new:` a page already written in place on the docs-new branch, `draft:` a file in `docs-redesign-drafts/`. "NEW" means no usable text exists.
- **Waits:** what must be built or decided first.

A contract inherits the review findings that docs-plan.md attaches to the plan pages it replaces; section 6 gives the mapping.

### 1. Get started

#### Get started

`get-started/index` · Landing

- **Answers:** Where do I begin?
- **Sections:** Paths · Pages
- **Why:** n/a (navigation)
- **Shows:** none
- **Links:** What TesterKit is (`get-started/what-testerkit-is`); Quickstart (`get-started/quickstart`); Simple to advanced (`get-started/simple-to-advanced`)
- **From:** `pub:overview`, `pub:tutorial/index`
- **Note:** Two paths side by side: simulated instruments (Quickstart, then Tutorial) and your own instrument today (First real measurement).

#### What TesterKit is

`get-started/what-testerkit-is` · Concept

- **Answers:** What does TesterKit do for me, and what does it leave to me?
- **Owns:** the product in one page: pytest plugin, configuration files, saved results, operator screens, AI access; what it does not do (no drivers, never calls an LLM, no test executive of its own)
- **Sections:** Product scope · pytest foundation · Saved results · Non-goals · Starting points
- **Why:** CLAUDE.md philosophy 1 to 5 (platform over framework; integrate, do not reinvent; starts simple). Drivers: Y40, Y135.
- **Shows:** examples/01-vanilla test and its saved run
- **Links:** pytest basics (`get-started/pytest-basics`); Simple to advanced (`get-started/simple-to-advanced`); Drivers (`stations/drivers`); AI agents (`ai-agents/index`)
- **From:** `pub:overview`, `pub:concepts/overview/platform-vs-framework`, `pub:concepts/overview/architecture`, `pub:concepts/overview/pytest`, `draft:what-testerkit-is.md`
- **Note:** No comparison with other tools here (point 14); link the "TesterKit vs" pages. Licence, supported systems: owner question 5.

#### Install

`get-started/install` · Guide

- **Answers:** What do I need on this PC, and how do I check the install?
- **Owns:** installation, extras, VISA library prerequisite, check command
- **Sections:** Requirements · Installation · Extras · Verification · Removal
- **Why:** no recorded reason: ask the owner (for the choice of uv and the extras split)
- **Shows:** a clean folder; `testerkit --version`, `pytest` in a new project
- **Links:** Quickstart (`get-started/quickstart`); Addresses (`stations/addresses`)
- **From:** `draft:install.md`
- **Waits:** owner question 5 (which operating systems the docs may promise)

#### Quickstart

`get-started/quickstart` · Lesson

- **Answers:** How do I see a test pass and find its result?
- **Owns:** nothing (uses: project, test, run, result)
- **Sections:** New project · First run · Saved result · Next steps
- **Why:** CLAUDE.md philosophy 5: after install, `pytest` passes on any machine, no server, account or hardware. Y140 (every init tier writes a local data folder so practice runs do not mix into the machine-wide store).
- **Shows:** `testerkit init` bringup tier, `pytest`, `testerkit runs`, `testerkit show`
- **Links:** pytest basics (`get-started/pytest-basics`); First real measurement (`get-started/first-real-measurement`); Simple to advanced (`get-started/simple-to-advanced`); Find a run (`analysis/find-a-run`)
- **From:** `pub:tutorial/quickstart`, `pub:tutorial/01-first-test`, `draft:quickstart.md`
- **Note:** Every name in the generated test is identified (fixture from conftest.py or from TesterKit), with the pytest link (point 8).

#### pytest basics

`get-started/pytest-basics` · Concept

- **Answers:** How much pytest do I need, and where does TesterKit differ from it?
- **Owns:** the pytest ideas the docs rely on: test function, fixture, conftest.py, marker, parametrize, pytest.ini, test selection; the word clash "fixture"
- **Sections:** Test functions · Fixtures · conftest.py · Markers · Parametrize · Configuration file · TesterKit differences · Fixture, two meanings
- **Why:** Owner: the docs build "on top of pytest which you may or may not know"; link pytest for depth (point 11). Differences: Y130 (no pytest options in TesterKit files), Y137/Y219 (paths narrow a sequence), Y232 (xfail).
- **Shows:** examples/01-vanilla/tests/test_rail.py and conftest.py
- **Links:** Tests (`tests/tests`); Fixtures (`fixtures/fixtures`); Step selection (`sequences/step-selection`)
- **From:** `pub:concepts/overview/pytest`, `draft:the-pytest-you-need.md`
- **Note:** Every pytest idea: one sentence, then the exact pytest docs section, link opened and checked.

#### First real measurement

`get-started/first-real-measurement` · Guide

- **Answers:** I have one board and one meter. How do I measure with it today?
- **Owns:** nothing (shortest path to hardware from plain pytest)
- **Sections:** Driver · Address · Fixture in conftest.py · Run · Next steps
- **Why:** Y40, Y135 (users bring drivers). Starting in conftest.py before any station file follows the examples' order (examples/README, stage 1).
- **Shows:** examples/01-vanilla conftest.py with the mock branch removed; `testerkit discover`
- **Needs:** Quickstart (`get-started/quickstart`); pytest basics (`get-started/pytest-basics`)
- **Links:** Drivers (`stations/drivers`); Addresses (`stations/addresses`); Stations (`stations/stations`); Mocks (`stations/mocks`)
- **From:** `draft:learn/3-swap-in-your-driver.md`
- **Note:** NEW. Found by walk (a): the tutorial keeps a reader on simulated instruments for seven lessons.

#### Simple to advanced

`get-started/simple-to-advanced` · Progression

- **Answers:** What does each kind of file add, and when is plain pytest enough?
- **Owns:** the order in which a project grows; nothing else (each stage links to its home)
- **Sections:** Plain pytest · Saved measurements · Sequence · Part · Station · Profile · Phase · A different order
- **Why:** Each stage states the gap the examples' READMEs name ("Gap it closes" column, examples/README.md). Y2 ("Simple first, scale progressively").
- **Shows:** examples/01 to 07, one check followed through all of them
- **Needs:** Quickstart (`get-started/quickstart`)
- **Links:** Tests (`tests/index`); Limits (`limits/index`); Sequences (`sequences/sequences`); Parts (`parts/parts`); Stations (`stations/stations`); Fixtures (`fixtures/fixtures`); Profiles (`profiles/profiles`); Phases (`profiles/phases`)
- **From:** `pub:concepts/overview/tiers`, `draft:simple-to-advanced.md`
- **Note:** Drafted. The sidebar topics 2 to 8 follow the same order as its sections.

#### 1. A plain pytest test

`get-started/tutorial/plain-test` · Lesson

- **Answers:** What does a hardware test look like before TesterKit adds anything?
- **Sections:** Starting point · The test · The fixtures · The run · Missing piece
- **Why:** examples/README stage 1 ("Baseline. Measurements aren't captured anywhere").
- **Shows:** examples/01-vanilla
- **Links:** pytest basics (`get-started/pytest-basics`); Tests (`tests/tests`); Mocks (`stations/mocks`)
- **From:** `pub:tutorial/01-first-test`, `pub:tutorial/02-mock-instruments`, `pub:tutorial/03-fixtures`, `draft:learn/1-measure-a-rail.md`

#### 2. Saved measurements

`get-started/tutorial/saved-measurements` · Lesson

- **Answers:** How do I record a reading against a limit, and what does a failure look like?
- **Sections:** Starting point · verify · Saved reading · Failure · Error · Missing piece
- **Why:** examples/README stage 2 (measurements get persisted). Failed versus errored: Y193, Y238.
- **Shows:** examples/02-verify
- **Needs:** A plain pytest test (`get-started/tutorial/plain-test`)
- **Links:** Measurements (`tests/measurements`); Outcomes (`runs/outcomes`); Retries (`tests/retries`)
- **From:** `pub:tutorial/04-limits`, `draft:learn/1-measure-a-rail.md`, `draft:learn/2-watch-it-fail.md`

#### 3. Limits and sweeps on the test

`get-started/tutorial/limits-and-sweeps` · Lesson

- **Answers:** How do I state the limit beside the test, and test several input voltages?
- **Sections:** Starting point · Limit marker · Sweep · Vectors · Missing piece
- **Why:** examples/README stage 3 (the limit is declarative on the test function). Y3 (sweeps, vectors).
- **Shows:** examples/03-inline-limits
- **Needs:** Saved measurements (`get-started/tutorial/saved-measurements`)
- **Links:** Limits (`limits/limits`); Sweeps (`tests/sweeps`); Settings on a test (`configuration/settings-on-a-test`)
- **From:** `pub:tutorial/04-limits`, `pub:tutorial/05-configuration`, `draft:learn/4-sweep-the-input.md`

#### 4. A sequence

`get-started/tutorial/sequence` · Lesson

- **Answers:** How can limits and order change without editing Python?
- **Sections:** Starting point · Sequence file · Default sequence · Run · Missing piece
- **Why:** examples/README stage 4. S1, S2 (a test is loose and reusable; a sequence holds the settings of each step).
- **Shows:** examples/04-sequence
- **Needs:** Limits and sweeps on the test (`get-started/tutorial/limits-and-sweeps`)
- **Links:** Sequences (`sequences/sequences`); Steps (`sequences/steps`); Run selection (`runs/run-selection`)
- **From:** `pub:tutorial/05-configuration`, `draft:learn/5-move-settings-into-a-sequence.md`

#### 5. The part

`get-started/tutorial/part` · Lesson

- **Answers:** How do limits come from the product's specification?
- **Sections:** Starting point · Part file · Characteristic · Linked limit · Missing piece
- **Why:** examples/README stage 5 (limit values live once, in the part).
- **Shows:** examples/05-part-spec
- **Needs:** A sequence (`get-started/tutorial/sequence`)
- **Links:** Parts (`parts/parts`); Characteristics (`parts/characteristics`); Spec limits (`limits/spec-limits`)
- **From:** `pub:tutorial/06-specifications`, `draft:learn/6-describe-the-part.md`
- **Waits:** part shape (nominal and tolerance on a characteristic; decided 2026-11-16, not built)

#### 6. The station and the fixture

`get-started/tutorial/station-and-fixture` · Lesson

- **Answers:** How do the instruments and the wiring move out of conftest.py?
- **Sections:** Starting point · Station file · Instruments from TesterKit · Fixture file · Connections · Missing piece
- **Why:** examples/README stage 6. What TesterKit does for station instruments: Y198, Y41/Y257, Y218 (184), Y60.
- **Shows:** examples/06-station-instruments
- **Needs:** The part (`get-started/tutorial/part`)
- **Links:** Stations (`stations/stations`); Instruments (`stations/instruments`); Fixtures (`fixtures/fixtures`); Connections (`fixtures/connections`); Prompts (`tests/prompts`)
- **From:** `pub:tutorial/07-real-instruments`, `pub:tutorial/08-capabilities`, `draft:learn/7-connect-real-instruments.md`

#### 7. Profiles and phases

`get-started/tutorial/profiles-and-phases` · Lesson

- **Answers:** How does one sequence serve development, characterization and production?
- **Sections:** Starting point · Profile file · Three profiles · Phase · Refused start · Rehearsal
- **Why:** examples/README stage 7. Y223 (phase), Y18 (a profile changes steps, never adds).
- **Shows:** examples/07-profiles
- **Needs:** The station and the fixture (`get-started/tutorial/station-and-fixture`)
- **Links:** Profiles (`profiles/profiles`); Phases (`profiles/phases`); Policies (`profiles/policies`); Rehearsals (`profiles/rehearsals`)
- **From:** `pub:tutorial/09-production`, `draft:learn/8-run-it-in-production.md`
- **Waits:** Y245 for the sentence that any phase name runs undeclared (not on main)

#### 8. Real instruments

`get-started/tutorial/real-instruments` · Lesson

- **Answers:** How do I take the same project to a bench?
- **Sections:** Starting point · Drivers · Addresses · Station check · First real run · Production run
- **Why:** Y38 (the station says where, the instrument says who), Y198 (checked before step 1).
- **Shows:** examples/06-station-instruments with mocks off
- **Needs:** Profiles and phases (`get-started/tutorial/profiles-and-phases`)
- **Links:** Drivers (`stations/drivers`); Addresses (`stations/addresses`); Set up a station (`stations/set-up-a-station`); Production setup (`profiles/production-setup`); Unit identity (`runs/unit-identity`)
- **From:** `pub:tutorial/07-real-instruments`, `pub:tutorial/09-production`, `draft:learn/3-swap-in-your-driver.md`, `draft:learn/7-connect-real-instruments.md`, `draft:learn/8-run-it-in-production.md`

#### 9. Results

`get-started/tutorial/results` · Lesson

- **Answers:** Where are my results, and is the line healthy?
- **Sections:** Starting point · One run · Measurement history · Yield · Next steps
- **Why:** Counting rules: redesign log 2026-12-22 (a run counts only in the metrics it has something to say about).
- **Shows:** runs made in lessons 2 to 8; examples/11-querying-data to add more
- **Needs:** Real instruments (`get-started/tutorial/real-instruments`)
- **Links:** Find a run (`analysis/find-a-run`); Explore measurements (`analysis/explore-measurements`); Yield (`analysis/yield`); Tour (`operator-ui/tour`)
- **From:** `pub:tutorial/10-live-monitoring`, `draft:learn/9-read-the-results.md`
- **Waits:** metrics rules (adopted 2026-12-22, not built)

#### Start a project

`get-started/start-a-project` · Guide

- **Answers:** Which `testerkit init` tier do I need, and what goes where?
- **Owns:** `testerkit init` tiers, `new-test`, what to commit
- **Sections:** Tiers · Generated files · New test file · Version control · Editor setup
- **Why:** Y140 (local data folder in every tier). Tier contents: no recorded reason: ask the owner
- **Shows:** `testerkit init --tier bringup|bench|factory` output trees
- **Needs:** Quickstart (`get-started/quickstart`)
- **Links:** Projects (`configuration/projects`); Editor support (`configuration/editor-support`); Phases (`profiles/phases`)
- **From:** `pub:concepts/overview/tiers`, `draft:choose-your-starting-point.md`

#### Existing pytest project

`get-started/existing-pytest-project` · Guide

- **Answers:** What changes when I add TesterKit to tests I already have?
- **Owns:** adoption into an existing suite
- **Sections:** Installation · Unchanged behavior · First saved measurement · Opt-outs
- **Why:** Y29, Y30 (a plain pytest run without a sequence is allowed and counts).
- **Shows:** a three-test pytest suite before and after
- **Needs:** pytest basics (`get-started/pytest-basics`)
- **Links:** Measurements (`tests/measurements`); Runs (`runs/runs`)
- **From:** `pub:integration/runtime/pytest-existing`, `draft:existing-pytest-project.md`

#### Examples

`get-started/examples` · Reference

- **Answers:** Which example project shows what?
- **Owns:** the index of example projects
- **Sections:** Core progression · Topic examples · Running an example
- **Why:** n/a (index)
- **Shows:** examples/README.md tables
- **Links:** Simple to advanced (`get-started/simple-to-advanced`)
- **From:** NEW
- **Note:** NEW. Do not link examples/scripts/demo_queries.sql or demo_duckdb.py (they teach SQL; point 18).

#### TesterKit vs TestStand

`get-started/testerkit-vs-teststand` · Comparison

- **Answers:** What are my TestStand words called here, and what do I move first?
- **Sections:** Vocabulary · Equivalents · Missing equivalents · Migration order · Side-by-side operation
- **Why:** Owner: comparisons only on pages titled "TesterKit vs ___" (point 14).
- **Shows:** a vocabulary table
- **Links:** Results client (`integrations/results-client`); Sequences (`sequences/sequences`); Profiles (`profiles/profiles`)
- **From:** `draft:coming-from-teststand-openhtf-opentap.md`
- **Note:** Write after the pages it links to exist.

#### TesterKit vs OpenHTF

`get-started/testerkit-vs-openhtf` · Comparison

- **Answers:** What are my OpenHTF words called here, and what do I move first?
- **Sections:** Vocabulary · Equivalents · Missing equivalents · Migration order
- **Why:** point 14
- **Shows:** a vocabulary table
- **Links:** Results client (`integrations/results-client`); Measurements (`tests/measurements`)
- **From:** `draft:coming-from-teststand-openhtf-opentap.md`
- **Waits:** owner question 6 (CLAUDE.md names an OpenHTF adapter; the source has none)

#### TesterKit vs OpenTAP

`get-started/testerkit-vs-opentap` · Comparison

- **Answers:** What are my OpenTAP words called here, and what do I move first?
- **Sections:** Vocabulary · Equivalents · Missing equivalents · Migration order
- **Why:** point 14
- **Shows:** a vocabulary table
- **Links:** Results client (`integrations/results-client`); Instruments (`stations/instruments`)
- **From:** `draft:coming-from-teststand-openhtf-opentap.md`

### 2. Tests

#### Tests

`tests/index` · Landing

- **Answers:** What can a test do, and which page covers it?
- **Sections:** Before this topic · Pages
- **Why:** n/a
- **Links:** Tests (`tests/tests`); Measurements (`tests/measurements`); Sweeps (`tests/sweeps`)
- **From:** `pub:how-to/execution/index`, `pub:concepts/execution/index`

#### Tests

`tests/tests` · Concept

- **Answers:** What is a test in TesterKit, and what is recorded when it runs?
- **Owns:** test (a pytest test function run as a step); the fixtures TesterKit provides to a test; how a test passes without `verify`
- **Sections:** Test function · Arguments · Provided fixtures · Recorded data · Test outcome · Tests and steps
- **Why:** S1, S2 (a test is loose and reusable). CLAUDE.md philosophy 2 (pytest, not a new runner). Passing assert counts as passed: no recorded reason: ask the owner
- **Shows:** examples/02-verify/tests/test_rail.py, each argument identified as a fixture from conftest.py or from TesterKit
- **Needs:** pytest basics (`get-started/pytest-basics`)
- **Links:** Measurements (`tests/measurements`); Steps (`sequences/steps`); Outcomes (`runs/outcomes`); pytest fixtures (`reference/pytest-fixtures`); Instruments (`stations/instruments`)
- **From:** `pub:how-to/execution/writing-tests`, `pub:concepts/overview/pytest`, `draft:write-a-test.md`, `draft:from-test-to-result.md`

#### Write a test

`tests/write-a-test` · Guide

- **Answers:** How do I write a test that measures, judges and leaves the bench safe?
- **Sections:** Test file · Instruments · Measurement · Safe exit · Run
- **Why:** Cleanup inside a test: Y218 (197) (an interrupt lands once, the test's own cleanup then runs to its end).
- **Shows:** one test on the tutorial board; `testerkit new-test`
- **Needs:** Tests (`tests/tests`)
- **Links:** Measurements (`tests/measurements`); Setup and cleanup (`sequences/setup-and-cleanup`); Debug a test (`tests/debug-a-test`)
- **From:** `pub:how-to/execution/writing-tests`, `draft:write-a-test.md`

#### Measurements

`tests/measurements` · Concept

- **Answers:** What is a measurement, and what does `verify` save?
- **Owns:** measurement (name, value, unit, limit, outcome); `verify`; `measure`; measurement name as identity
- **Sections:** Measurement · verify · measure · Saved fields · Names · Empty readings
- **Why:** Y124 (a verify without a limit: the phase decides), Y242 (NaN fails every limit; no value is an error). verify versus measure: no recorded reason: ask the owner
- **Shows:** `verify("v_rail", dmm.measure_dc_voltage())` and its saved row, pass and fail
- **Needs:** Tests (`tests/tests`)
- **Links:** Limits (`limits/limits`); Record a value (`tests/record-a-value`); Data model (`data/data-model`); Comparable results (`analysis/comparable-results`); Recording functions (`reference/python-verbs`)
- **From:** `pub:concepts/data/three-verbs`, `pub:how-to/execution/limits`, `draft:record-a-value.md`
- **Note:** Word: "measurement" (screens, commands and files say it); "reading" only for the number an instrument returns. Owner question 3.

#### Record a value

`tests/record-a-value` · Guide

- **Answers:** Which of verify, measure, observe and stream do I use?
- **Sections:** Choice · Judged reading · Unjudged reading · Condition or result · Continuous signal
- **Why:** see Measurements and Inputs and outputs
- **Shows:** one test using all four on the tutorial board
- **Needs:** Measurements (`tests/measurements`); Inputs and outputs (`tests/inputs-and-outputs`)
- **Links:** Capture a waveform (`tests/capture-a-waveform`); Stream a signal (`tests/stream-a-signal`); Channels (`data/channels`)
- **From:** `pub:concepts/data/three-verbs`, `pub:how-to/data/choosing-a-channel-verb`, `draft:record-a-value.md`

#### Inputs and outputs

`tests/inputs-and-outputs` · Concept

- **Answers:** How do I record the conditions a reading was taken under, and other values that are not judged?
- **Owns:** input, output; `context.configure`, `observe`; `level="run"`; values recorded automatically from params and sweeps
- **Sections:** Inputs · Outputs · Automatic inputs · Run-level values · Linked evidence
- **Why:** Y53 (params = what a step gives; inputs = what the run records), Y151 (params are recorded as inputs at every level), Y153 (one context for every level).
- **Shows:** a swept test where `vin` is recorded as an input and a waveform as an output
- **Needs:** Measurements (`tests/measurements`)
- **Links:** Context (`tests/context`); Sweeps (`tests/sweeps`); Data model (`data/data-model`); Bands (`limits/bands`)
- **From:** `pub:concepts/data/three-verbs`, `pub:how-to/execution/test-context`, `draft:record-a-value.md`, `draft:test-context.md`

#### Context

`tests/context` · Concept

- **Answers:** What does a test know about the run it is in?
- **Owns:** `context` fixture: what is active right now (run, station, part, params, limits, connections); `changed`, `last`
- **Sections:** Active run · Station and part · Parameters · Limits · Change detection
- **Why:** Y153 (one context for every level; run_context removed), Y228 (`context.changed` remembers a value only if the test asked about it).
- **Shows:** a test that reads `context.run.uut.serial` and skips a slow setting when `context.changed("vin")` is false
- **Needs:** Tests (`tests/tests`)
- **Links:** Inputs and outputs (`tests/inputs-and-outputs`); Connections (`fixtures/connections`); Context (`reference/python-context`)
- **From:** `pub:how-to/execution/test-context`, `draft:test-context.md`
- **Note:** Framing: context is the test's context; it provides what is active right now.

#### Sweeps

`tests/sweeps` · Concept

- **Answers:** How does one test run under many conditions, and what is a vector?
- **Owns:** sweep, vector, sweep layer, generators (`linear`, `logarithmic`, `repeat`), `vectors` fixture, relation to `parametrize`
- **Sections:** Sweep · Vector · Pairing and nesting · Generators · Loop owner · Sweep levels · Recorded vectors
- **Why:** Y3 (keep "sweeps"; vectors are the expanded array), Y12/Y6 (names in one layer are paired, layers multiply), Y11 (three generators, same in Python and YAML), Y47 (the test's signature says who loops), Y149 (vectors that never ran are in the results).
- **Shows:** `vin` over 3.3, 5.0, 5.5 V with a load sweep nested inside; the resulting vector table
- **Needs:** Measurements (`tests/measurements`)
- **Links:** Sweep a condition (`tests/sweep-a-condition`); Parameters (`sequences/parameters`); Inputs and outputs (`tests/inputs-and-outputs`); Data model (`data/data-model`); pytest markers (`reference/pytest-markers`)
- **From:** `pub:how-to/execution/vector-expansion`, `pub:concepts/execution/step-hierarchy`, `draft:sweeps.md`
- **Note:** Never "points". A sweep is what you write; a vector is one set of conditions it produces.

#### Sweep a condition

`tests/sweep-a-condition` · Guide

- **Answers:** How do I write a sweep in code and in a sequence, and stop it early?
- **Sections:** Marker · Sequence step · Generators · In-test loop · Early stop
- **Why:** Y214, Y218 (201) (`on_fail: stop` stops at the first failing vector), Y192 (a fixed value in a stronger place replaces a sweep).
- **Shows:** examples/03-inline-limits and 04-sequence sweeps
- **Needs:** Sweeps (`tests/sweeps`)
- **Links:** Failures and errors (`sequences/failures-and-errors`); Setting precedence (`configuration/setting-precedence`)
- **From:** `pub:how-to/execution/vector-expansion`, `pub:tutorial/05-configuration`, `draft:sweeps.md`, `draft:learn/4-sweep-the-input.md`

#### Retries

`tests/retries` · Concept

- **Answers:** What is retried, when, and what is saved of each attempt?
- **Owns:** retry, attempt; `retry` setting (`max_retries`, `delay`, `when`); `testerkit_retry`
- **Sections:** Retry · Failed or errored · Recorded attempts · Reserved instruments · Retry versus retest
- **Why:** Y224 (`when: failed` or `errored`; owner: "simplify to on failure and on error. Not the magic names"), Y221 (VS Code is told the final attempt). Why retries exist: examples/README stage 2 ("flake handling on day one").
- **Shows:** examples/02-verify `test_intermittent_glitch` and its two saved attempts
- **Needs:** Measurements (`tests/measurements`); Outcomes (`runs/outcomes`)
- **Links:** Retry a step (`tests/retry-a-step`); Flaky tests (`analysis/flaky-tests`); Retest rate (`analysis/retest-rate`); Sequence file (`reference/sequence-file`)
- **From:** `new:how-to/execution/retries`, `draft:retries.md`

#### Retry a step

`tests/retry-a-step` · Guide

- **Answers:** How do I set retries in code, in a sequence and in a profile?
- **Sections:** Retry settings · Recorded attempts · Configuration files · Special cases
- **Why:** see Retries
- **Shows:** the new Retries page examples (tests/test_rail.py, sequences/rail_check.yaml, profiles/old_meter.yaml)
- **Needs:** Retries (`tests/retries`)
- **Links:** Steps (`sequences/steps`); Profiles (`profiles/profiles`); Setting precedence (`configuration/setting-precedence`)
- **From:** `new:how-to/execution/retries`, `draft:retries.md`. Keep the new page, retitle, move its "what and why" opening to the concept page

#### Prompts

`tests/prompts` · Concept

- **Answers:** How does a test ask the operator something, and who can answer?
- **Owns:** prompt (operator question); prompt types `confirm`, `choice`, `text`, `number`; `prompt` step, `prompts` on a test, `prompt` fixture; prompt `limit`; `timeout_seconds` on a prompt; who may answer
- **Sections:** Prompt · Prompt types · Judged answers · Waiting · Answer sources · Prompts in CI
- **Why:** Y75 (one form of question everywhere), Y218 (107)/(112) (any run may ask, anyone who can see it may answer; owner: "terminal is not the only way to start a run"), Y159 (waits without limit; operators step away), Y218 (120) (in CI an unanswerable question stops the run), Y227 (a choice opens with nothing selected).
- **Shows:** the `led` prompt step of the Sequences example, answered in the terminal and on the screen
- **Needs:** Tests (`tests/tests`)
- **Links:** Ask the operator (`tests/ask-the-operator`); Automatic answers (`tests/automatic-answers`); Answer a prompt (`runs/answer-a-prompt`); Steps (`sequences/steps`); Required inputs (`runs/required-inputs`)
- **From:** `pub:how-to/execution/operator-prompts`, `draft:operator-prompts.md`

#### Ask the operator

`tests/ask-the-operator` · Guide

- **Answers:** How do I write a prompt as a step and inside a test?
- **Sections:** Prompt step · In-test prompt · Choices and limits · Images · Timeouts
- **Why:** Y218 (110) (a question's image is saved with the data). Serial numbers are asked at launch, never by a prompt step (redesign log 2026-12-22).
- **Shows:** examples/06-station-instruments `testerkit_prompts` test
- **Needs:** Prompts (`tests/prompts`)
- **Links:** Unit identity (`runs/unit-identity`); Automatic answers (`tests/automatic-answers`)
- **From:** `pub:how-to/execution/operator-prompts`, `draft:operator-prompts.md`

#### Automatic answers

`tests/automatic-answers` · Concept

- **Answers:** How does a run with prompts go on when nobody is there?
- **Owns:** auto-confirm (`--auto-confirm`, `auto_confirm`), `auto_answers`, `auto_answer`
- **Sections:** Auto-confirm · Written answers · Judged answers · Phase limits · Agent answers
- **Why:** Y112 (auto-confirm only presses Continue; every other question needs an answer written for it), Y223 (never outside `development`), Y218 (83)/(86) (an agent's own answer is marked and limited).
- **Shows:** `TESTERKIT_AUTO_CONFIRM=1` on examples/06 with one `auto_answers` entry
- **Needs:** Prompts (`tests/prompts`); Phases (`profiles/phases`)
- **Links:** CI (`deployment/ci`); Agent runs (`ai-agents/agent-runs`); Policies (`profiles/policies`)
- **From:** `pub:how-to/execution/operator-prompts`, `draft:operator-prompts.md`, `draft:run-in-ci.md`

#### Waveforms

`tests/waveforms` · Concept

- **Answers:** How is a captured trace saved, and how does a reading point to it?
- **Owns:** `Waveform`, `XYData`; evidence link from a measurement to a stored trace
- **Sections:** Waveform · XY data · Storage · Evidence link · Display thinning
- **Why:** examples/08 README ("A scalar verify is the judgment; the waveform is the evidence behind it"). Decision record: no recorded reason: ask the owner
- **Shows:** examples/08-waveform-evidence: `observe("scope_step", wf)` before two `verify` calls
- **Needs:** Inputs and outputs (`tests/inputs-and-outputs`)
- **Links:** Capture a waveform (`tests/capture-a-waveform`); Channels (`data/channels`); Channels (`operator-ui/channels`)
- **From:** `pub:how-to/data/capture-waveform`, `pub:tutorial/11-waveforms-and-evidence`, `draft:waveforms.md`

#### Capture a waveform

`tests/capture-a-waveform` · Guide

- **Answers:** How do I save a trace and judge numbers taken from it?
- **Sections:** Capture · Derived readings · Result page · Size limits
- **Why:** see Waveforms
- **Shows:** examples/08-waveform-evidence
- **Needs:** Waveforms (`tests/waveforms`)
- **Links:** Channels (`data/channels`); Performance limits (`reference/performance-limits`)
- **From:** `pub:how-to/data/capture-waveform`, `pub:tutorial/11-waveforms-and-evidence`, `draft:waveforms.md`

#### Attach a file

`tests/attach-a-file` · Guide

- **Answers:** How do I save a photo, a log or a vendor file with a run?
- **Sections:** One file · Growing file · Your own objects · Result page
- **Why:** examples/10 README (evidence that does not fit typed rows). Decision record: no recorded reason: ask the owner
- **Shows:** examples/10-artifacts-and-byte-streams
- **Needs:** Inputs and outputs (`tests/inputs-and-outputs`)
- **Links:** Files (`data/files`); Files (`operator-ui/files`)
- **From:** `pub:how-to/data/capture-an-artifact`, `draft:files-and-images.md`

#### Stream a signal

`tests/stream-a-signal` · Guide

- **Answers:** How do I record a signal continuously during a test or from a script?
- **Sections:** In a test · From a script · Live view · Crash loss
- **Why:** Y200, Y218 (22) (a stream is a name plus its wiring).
- **Shows:** examples/09-instrument-streaming
- **Needs:** Channels (`data/channels`)
- **Links:** Bench sessions (`runs/bench-sessions`); Channels (`operator-ui/channels`); Read channel data (`data/read-channel-data`)
- **From:** `pub:how-to/data/stream-live-channel`, `pub:tutorial/12-continuous-monitoring`, `pub:how-to/data/choosing-a-channel-verb`, `draft:live-streams.md`

#### Program the board

`tests/program-the-board` · Guide

- **Answers:** How do I load firmware as a step and record its version?
- **Sections:** Step · Position · Failure handling · Retry caution
- **Why:** Y75 (an `action:` is code that is not meant to judge).
- **Shows:** the draft's tools/flash.py, tests/test_program.py, sequences/final.yaml
- **Needs:** Actions (`sequences/actions`)
- **Links:** Setup and cleanup (`sequences/setup-and-cleanup`); Inputs and outputs (`tests/inputs-and-outputs`)
- **From:** `draft:program-the-board.md`

#### Debug a test

`tests/debug-a-test` · Guide

- **Answers:** How do I step through a test, in a terminal or in VS Code?
- **Sections:** Single step · Debugger · VS Code · Timeouts while debugging
- **Why:** Y254 (a step's time limit does not count while a debugger is attached), Y220 (a step answers to its test and to its own id).
- **Shows:** `pytest sequences/flow.yaml::rail` under a debugger
- **Needs:** Tests (`tests/tests`)
- **Links:** VS Code (`integrations/vs-code`); Step selection (`sequences/step-selection`); Timeouts (`sequences/timeouts`)
- **From:** `draft:debug-a-test.md`

### 3. Limits

#### Limits

`limits/index` · Landing

- **Answers:** Which page covers the limit I need?
- **Sections:** Before this topic · Pages
- **Why:** n/a
- **Links:** Limits (`limits/limits`); Bands (`limits/bands`); Spec limits (`limits/spec-limits`)
- **From:** NEW

#### Limits

`limits/limits` · Concept

- **Answers:** What is a limit in TesterKit, and where can I write one?
- **Owns:** limit (`low`, `high`, `nominal`, `unit`); inclusive ends; the places a limit can be written; a limit of `null`; verify without a limit
- **Sections:** Limit · Limit forms · Boundary values · Limit locations · Unjudged readings · Saved limit
- **Why:** Y22, Y24 (one form for every limit, band condition and range; the saved data uses the same words), Y124 (without a limit the phase decides; `null` means record, do not judge), Y230 (a limit that cannot judge anything is an error; not built, #85).
- **Shows:** `v_rail: {low: 3.2, high: 3.4, unit: V}` judged at 3.20, 3.31 and 3.41 V
- **Needs:** Measurements (`tests/measurements`)
- **Links:** Set a limit (`limits/set-a-limit`); Comparators (`limits/comparators`); Tolerances (`limits/tolerances`); Bands (`limits/bands`); Spec limits (`limits/spec-limits`); Setting precedence (`configuration/setting-precedence`); Policies (`profiles/policies`)
- **From:** `pub:how-to/execution/limits`, `draft:limits.md`
- **Waits:** limits rule Y230 (#85) for the error on a limit that cannot judge

#### Set a limit

`limits/set-a-limit` · Guide

- **Answers:** How do I write a limit in the test, on the test, in a sequence and in a profile?
- **Sections:** In verify · Marker · Sequence step · Sequence default · Profile
- **Why:** examples/README stages 2 to 4 and 7.
- **Shows:** the same `v_rail` limit in examples/02, 03, 04 and 07
- **Needs:** Limits (`limits/limits`)
- **Links:** Trace a limit (`limits/trace-a-limit`); Steps (`sequences/steps`); Profiles (`profiles/profiles`)
- **From:** `pub:how-to/execution/limits`, `pub:tutorial/04-limits`, `draft:limits.md`

#### Comparators

`limits/comparators` · Concept

- **Answers:** How do I write a one-sided, exact or open-ended limit?
- **Owns:** `comparator` and its values (EQ, NE, LT, LE, GT, GE, GELE, GELT, GTLE, GTLT)
- **Sections:** Comparator · Default · One-sided limits · Equality · Text values
- **Why:** Y22 (both ends count as inside by default), Y164 (a one-sided check on a part's spec uses the matching edge).
- **Shows:** `i_in: {high: 0.3, unit: A}` and a firmware version judged with EQ
- **Needs:** Limits (`limits/limits`)
- **Links:** Spec limits (`limits/spec-limits`); Limit fields (`reference/limit-fields`)
- **From:** `pub:how-to/execution/limits`, `draft:limits.md`

#### Tolerances

`limits/tolerances` · Concept

- **Answers:** How do I write a limit as a nominal value and a tolerance?
- **Owns:** `nominal`, `tolerance_pct`, `tolerance_abs`
- **Sections:** Nominal · Percent tolerance · Absolute tolerance · Computed window
- **Why:** Y22 (a tolerance is `nominal` with `tolerance_pct` or `tolerance_abs`).
- **Shows:** 3.3 V with 2 %: 3.234 to 3.366 V
- **Needs:** Limits (`limits/limits`)
- **Links:** Spec limits (`limits/spec-limits`); Guardbands (`limits/guardbands`)
- **From:** `pub:how-to/execution/limits`, `pub:how-to/execution/spec-driven-testing`, `draft:limits.md`

#### Guardbands

`limits/guardbands` · Concept

- **Answers:** How do I tighten a limit to allow for measurement error?
- **Owns:** `guardband_pct`
- **Sections:** Guardband · Computed window · One per limit · Uncertainty
- **Why:** Y28, Y82 (no automatic uncertainty and no margin for a whole phase; margins are sized per measurement).
- **Shows:** 3.3 V with 2 % and a 10 % guardband, with the numbers worked
- **Needs:** Tolerances (`limits/tolerances`)
- **Links:** Measurement confidence (`limits/measurement-confidence`); Capabilities (`stations/capabilities`)
- **From:** `pub:how-to/execution/limits`, `pub:how-to/execution/spec-driven-testing`, `draft:limits.md`, `draft:how-far-to-trust-a-result.md`
- **Waits:** owner question in docs-plan (a guardband on a one-sided limit; issue 3)

#### Bands

`limits/bands` · Concept

- **Answers:** How does a limit change with the conditions of the reading?
- **Owns:** `bands`, `when`; band selection; fallback value
- **Sections:** Band · Condition match · Narrowest band · No matching band · Fallback value
- **Why:** Y34 (the narrowest band that fits wins; moving lines in a file must not change a verdict), Y23 (no band fits: an error; a gap in the spec must not pass a unit), Y81 (bands are the only way to vary a limit).
- **Shows:** a ripple limit that differs at 25 and 85 degrees, judged at both
- **Needs:** Limits (`limits/limits`); Sweeps (`tests/sweeps`)
- **Links:** Condition names (`limits/condition-names`); Vary a limit (`limits/vary-a-limit`); Characteristics (`parts/characteristics`); Policies (`profiles/policies`)
- **From:** `pub:how-to/execution/limits`, `draft:limits-that-change-with-conditions.md`

#### Condition names

`limits/condition-names` · Concept

- **Answers:** What is a condition, where does its value come from, and how must names match?
- **Owns:** condition (a named input a band depends on); `dimensions` in testerkit.yaml
- **Sections:** Condition · Value sources · Exact names · Declared names
- **Why:** Y168, Y22 (names are free and must match exactly; a misspelled one would silently choose the wrong limit), Y99 (`dimensions` keyed by name).
- **Shows:** `temperature` supplied by a sweep and used in `when:`
- **Needs:** Bands (`limits/bands`)
- **Links:** Inputs and outputs (`tests/inputs-and-outputs`); Sweeps (`tests/sweeps`); Project file (`reference/project-file`)
- **From:** `pub:how-to/execution/limits`, `pub:reference/configuration`, `draft:limits-that-change-with-conditions.md`
- **Note:** "Conditions" clashes with the swept inputs on the Measurements screen; say so once.

#### Vary a limit

`limits/vary-a-limit` · Guide

- **Answers:** How do I write bands for a limit and check that every condition is covered?
- **Sections:** Sequence bands · Part bands · Coverage check
- **Why:** Y207 (`bands_covered` is a check a phase asks for, never a default).
- **Shows:** the Bands example taken to a part file
- **Needs:** Bands (`limits/bands`)
- **Links:** Characteristics (`parts/characteristics`); Policies (`profiles/policies`)
- **From:** `pub:how-to/execution/limits`, `draft:limits-that-change-with-conditions.md`

#### Spec limits

`limits/spec-limits` · Concept

- **Answers:** How does a limit follow the part's specification?
- **Owns:** `characteristic` and `spec_ref` on a limit; limit derived from a part
- **Sections:** Linked limit · Computed limit · Saved link · One-sided checks · Fixture need
- **Why:** examples/README stage 5 (limit values live once). Y164, Y67/Y139 (a limit from the part never needs a fixture), Y233 (a limit from the part is only checked at that characteristic's own pins).
- **Shows:** examples/05-part-spec: `v_rail: {characteristic: rail_3v3, tolerance_pct: 2}`
- **Needs:** Tolerances (`limits/tolerances`); Characteristics (`parts/characteristics`)
- **Links:** Derive limits from a part (`limits/derive-limits`); Policies (`profiles/policies`); Comparable results (`analysis/comparable-results`)
- **From:** `pub:how-to/execution/spec-driven-testing`, `pub:tutorial/06-specifications`, `draft:limits.md`, `draft:learn/6-describe-the-part.md`
- **Waits:** part shape

#### Derive limits from a part

`limits/derive-limits` · Guide

- **Answers:** How do I link a step's limits to a characteristic?
- **Sections:** Characteristic · Linked limit · Marker form · Check
- **Why:** see Spec limits
- **Shows:** examples/05-part-spec sequence and the `rail_inline_marker` step
- **Needs:** Spec limits (`limits/spec-limits`)
- **Links:** Describe a part (`parts/describe-a-part`); Trace a limit (`limits/trace-a-limit`)
- **From:** `pub:how-to/execution/spec-driven-testing`
- **Waits:** part shape

#### Limit functions

`limits/limit-functions` · Concept

- **Answers:** How do I compute a limit in Python?
- **Owns:** `callable` on a limit entry
- **Sections:** Limit function · Signature · Use cases
- **Why:** no recorded reason: ask the owner
- **Shows:** a `callable: "limits.rail_limit"` entry and the function it names
- **Needs:** Limits (`limits/limits`)
- **Links:** Limit fields (`reference/limit-fields`); Bands (`limits/bands`)
- **From:** NEW
- **Note:** NEW; verify behaviour in src/testerkit/execution/limits.py before writing. Y81 says formulas wait on the roadmap: state how this differs.

#### Units

`limits/units` · Concept

- **Answers:** Which units can I write, and what happens with one TesterKit does not know?
- **Owns:** `unit` on limits and measurements; `units` in testerkit.yaml; shipped unit list
- **Sections:** Unit · Prefixes · Project units · Unknown units
- **Why:** Y72 (an unknown unit in a file is an error at load, never during the run), Y99 (no conversion factors on project units; a wrong factor silently changes verdicts), Y168 (units are kept because they are needed for conversion).
- **Shows:** `unit: mV` on a limit and a reading in V
- **Needs:** Limits (`limits/limits`)
- **Links:** Units (`reference/units`); Project file (`reference/project-file`)
- **From:** `pub:reference/configuration`

#### Trace a limit

`limits/trace-a-limit` · Guide

- **Answers:** Which limit judged this reading, and where was it written?
- **Sections:** Saved limit · Layers · Sequence view · Old results
- **Why:** Y79 (which setting wins), Y218 (191) (`sequence show --resolved` prints final settings and their origin).
- **Shows:** one reading traced from the result page back to a profile line
- **Needs:** Limits (`limits/limits`); Setting precedence (`configuration/setting-precedence`)
- **Links:** Run configuration (`data/run-configuration`); Sequences (`operator-ui/sequences`); Change a limit (`limits/change-a-limit`)
- **From:** `draft:where-a-limit-comes-from.md`

#### Change a limit

`limits/change-a-limit` · Guide

- **Answers:** How do I change a limit or a spec, and which units were judged by the old one?
- **Sections:** Place of change · Check · Old results
- **Why:** What-makes-results-comparable draft: a new limit does not rejudge old results. Decision record: no recorded reason: ask the owner
- **Shows:** a tolerance changed in a profile; results before and after
- **Needs:** Trace a limit (`limits/trace-a-limit`)
- **Links:** Comparable results (`analysis/comparable-results`); Run configuration (`data/run-configuration`)
- **From:** `draft:what-makes-results-comparable.md`
- **Waits:** part shape; limits rule

#### Measurement confidence

`limits/measurement-confidence` · Concept

- **Answers:** What does a pass not tell me about the reading?
- **Owns:** what TesterKit does not judge: instrument accuracy against the limit, calibration, agreement between stations
- **Sections:** Pass scope · Instrument accuracy · Measurement location · Calibration · Station agreement
- **Why:** Y28, Y82 (no automatic uncertainty).
- **Shows:** a 3.330 V reading against a 3.333 V limit with a meter accuracy worked from its definition
- **Needs:** Guardbands (`limits/guardbands`)
- **Links:** Capabilities (`stations/capabilities`); Calibration (`stations/calibration`); Policies (`profiles/policies`)
- **From:** `draft:how-far-to-trust-a-result.md`
- **Note:** Rewrite: the draft's section names are questions and it opens with a scene; state product facts only (points 13, 16).

### 4. Sequences

#### Sequences

`sequences/sequences` · Concept

- **Answers:** What is a sequence, and what does it add to the tests pytest already collects?
- **Owns:** sequence; `sequences/` folder; `default_sequence`; a run without a sequence
- **Sections:** Sequences and pytest · Setup, main, cleanup · Step types · Failures and errors · Default sequence
- **Why:** S1, S2; Y14, Y15 (a YAML file in `sequences/`, no other file sits beside a test); Y29, Y30 (a plain run is allowed; TesterKit never picks a sequence by itself); Y138 (every step is in the results).
- **Shows:** sequences/power_board.yaml from the newest draft
- **Needs:** Tests (`tests/tests`)
- **Links:** Write a sequence (`sequences/write-a-sequence`); Steps (`sequences/steps`); Setup and cleanup (`sequences/setup-and-cleanup`); Failures and errors (`sequences/failures-and-errors`); Profiles (`profiles/profiles`); Outcomes (`runs/outcomes`)
- **From:** `pub:concepts/execution/sequences`, `pub:how-to/execution/sequences`, `draft:concept-sequences.md`, `draft:sequences.md`
- **Waits:** Y259 `main:` (#220); until then the page uses `steps:`

#### Write a sequence

`sequences/write-a-sequence` · Guide

- **Answers:** How do I create a sequence, run it, and check the file?
- **Sections:** Sequence file · Run · Default · Validation · Inspection
- **Why:** Y119 (selection order: `--sequence`, the profile, then `default_sequence`).
- **Shows:** examples/04-sequence; `testerkit validate`, `testerkit sequence show`
- **Needs:** Sequences (`sequences/sequences`)
- **Links:** Validation (`configuration/validation`); Run selection (`runs/run-selection`); Step selection (`sequences/step-selection`)
- **From:** `pub:how-to/execution/sequences`, `pub:tutorial/05-configuration`, `draft:sequences.md`, `draft:learn/5-move-settings-into-a-sequence.md`

#### Steps

`sequences/steps` · Concept

- **Answers:** What is a step, what kinds are there, and how is one named?
- **Owns:** step; step name; step path; `test:` target; `description`; the settings a step can carry
- **Sections:** Step · Step name · Step types · Test target · Step settings · Step path
- **Why:** Y75, Y218 (185) (a step is one of `test:`, `action:`, `sequence:`, `prompt:`), Y76 (a step has a name you write; `requires:`, profiles and results use it), S1/S2 (the same test twice is two steps), Y142 (`description` is shown with the configuration, never with results).
- **Shows:** the same test used as two steps, `rail_3v3` and `rail_5v`, with different limits
- **Needs:** Sequences (`sequences/sequences`)
- **Links:** Actions (`sequences/actions`); Prompts (`tests/prompts`); Called sequences (`sequences/called-sequences`); Step records (`data/step-records`); Sequence file (`reference/sequence-file`)
- **From:** `pub:concepts/execution/sequences`, `pub:concepts/execution/step-hierarchy`, `draft:sequences.md`

#### Actions

`sequences/actions` · Concept

- **Answers:** How do I run code that does something but judges nothing?
- **Owns:** `action:` step
- **Sections:** Action · Action or test · Action outcome
- **Why:** Y75, Y218 (185) (an `action:` is code that is not meant to judge).
- **Shows:** `power_on` and `power_off` from the Sequences example
- **Needs:** Steps (`sequences/steps`)
- **Links:** Setup and cleanup (`sequences/setup-and-cleanup`); Outcomes (`runs/outcomes`); Program the board (`tests/program-the-board`)
- **From:** `draft:sequences.md`

#### Called sequences

`sequences/called-sequences` · Concept

- **Answers:** How does one sequence run another?
- **Owns:** `sequence:` step (a call); the callee's interface
- **Sections:** Call · Interface · Call result · Call defaults · Step paths
- **Why:** Y21, Y54, Y161 (a caller sets only what is declared in `params:` and never reaches inside), Y187 (each level decides from its own steps), Y111 (defaults at the top apply to its own steps, never to a sequence it calls).
- **Shows:** a `power_up` sequence called by two product sequences
- **Needs:** Steps (`sequences/steps`); Parameters (`sequences/parameters`)
- **Links:** Reuse a sequence (`sequences/reuse-a-sequence`); Failures and errors (`sequences/failures-and-errors`)
- **From:** `pub:how-to/execution/sequences`, `draft:reuse-a-sequence.md`

#### Reuse a sequence

`sequences/reuse-a-sequence` · Guide

- **Answers:** How do I call a sequence with different values, once or in a sweep?
- **Sections:** Callee · Call step · Values · Swept call
- **Why:** see Called sequences; Y12 (sweeps work the same on a sequence, a call and a step).
- **Shows:** the Called sequences example with a swept rail
- **Needs:** Called sequences (`sequences/called-sequences`)
- **Links:** Sweeps (`tests/sweeps`); Profiles (`profiles/profiles`)
- **From:** `pub:how-to/execution/sequences`, `draft:reuse-a-sequence.md`

#### Setup and cleanup

`sequences/setup-and-cleanup` · Concept

- **Answers:** What runs before and after the tests, and what runs when something goes wrong?
- **Owns:** `setup:`, `main:`/`steps:`, `cleanup:`; `step_section`
- **Sections:** Three lists · Failure by list · Cleanup guarantee · Cleanup limits · Fixtures or lists
- **Why:** Y218 (185) (cleanup runs after a failure, an error or a stop; the unit and the bench must be left safe), Y259 (`main:`; all three lists hold steps), Y238 (cleanup has no time limit; a limit would cut off a slow ramp-down).
- **Shows:** the table of the Sequences draft, with `power_off` moved between lists
- **Needs:** Sequences (`sequences/sequences`)
- **Links:** Stop a run (`runs/stop-a-run`); Failures and errors (`sequences/failures-and-errors`); pytest basics (`get-started/pytest-basics`)
- **From:** `draft:concept-sequences.md`, `draft:stop-a-run-safely.md`
- **Waits:** Y259 (#220)
- **Note:** Say what cleanup does not cover (killed process, power loss) in product terms; it does not replace a hardware interlock.

#### Parameters

`sequences/parameters` · Concept

- **Answers:** How does a step get its input values?
- **Owns:** `params` on a step and on a sequence; `{param: name}`
- **Sections:** Step values · Sequence parameters · References · Missing values · Recorded inputs
- **Why:** Y21, Y54, Y161 (a test argument gets its value only from its own step; the same name in two tests does not mean the same thing), Y192 (the same name in `params:` and `sweeps:` is legal), Y151 (params are recorded as inputs).
- **Shows:** `vin: 5.0` on a step, then `vin: {param: supply}` with the sequence declaring `supply`
- **Needs:** Steps (`sequences/steps`)
- **Links:** Sweeps (`tests/sweeps`); Called sequences (`sequences/called-sequences`); Inputs and outputs (`tests/inputs-and-outputs`); Profiles (`profiles/profiles`)
- **From:** `pub:how-to/execution/sequences`, `draft:reuse-a-sequence.md`, `draft:sequences.md`

#### Dependencies

`sequences/dependencies` · Concept

- **Answers:** How does a step depend on an earlier one?
- **Owns:** `requires`
- **Sections:** Requirement · Unmet requirement · Partial runs · Order rule
- **Why:** Y19, Y162 (`requires:` is met only by a step that passed or is done, in this run; requiring a later step is an error), Y8 (selecting a step also runs what it requires).
- **Shows:** `rail` requires `power_on`; the result when `power_on` errors
- **Needs:** Steps (`sequences/steps`)
- **Links:** Skips (`sequences/skips`); Step selection (`sequences/step-selection`); Outcomes (`runs/outcomes`)
- **From:** `pub:how-to/execution/sequences`, `draft:order-dependencies-and-stopping.md`

#### Skips

`sequences/skips` · Concept

- **Answers:** How is a step left out, and how does that show in the results?
- **Owns:** `skip` on a step and in a profile; skipped outcome from configuration and from pytest
- **Sections:** Skip setting · Skipped dependents · Un-skip · pytest skips · Recorded reason
- **Why:** Y218 (60), Y218 (76) (a profile may skip or un-skip; owner: "profile wins for any setting... let test developers deal with consequences they created"), Y138 (skipped steps are in the results with the reason).
- **Shows:** a profile that skips `burn_in`, and the step that required it
- **Needs:** Dependencies (`sequences/dependencies`)
- **Links:** Profiles (`profiles/profiles`); Outcomes (`runs/outcomes`); Policies (`profiles/policies`)
- **From:** `draft:order-dependencies-and-stopping.md`

#### Failures and errors

`sequences/failures-and-errors` · Concept

- **Answers:** What runs after a step fails or errors?
- **Owns:** `on_fail`, `on_error`; continue and stop
- **Sections:** Failed and errored · Defaults · Stop setting · Levels · Sweeps
- **Why:** Y193, Y218 (190) (a failed reading is a result and the next ones are still worth taking; after an error nobody knows what state the bench is in), Y187, Y214, Y218 (199), Y209 (a profile's `on_fail`).
- **Shows:** the Sequences example with `rail` failing, then erroring, under each setting
- **Needs:** Steps (`sequences/steps`); Outcomes (`runs/outcomes`)
- **Links:** Control the flow (`sequences/control-the-flow`); Setup and cleanup (`sequences/setup-and-cleanup`); Timeouts (`sequences/timeouts`)
- **From:** `pub:how-to/execution/sequences`, `draft:order-dependencies-and-stopping.md`, `draft:concept-sequences.md`

#### Timeouts

`sequences/timeouts` · Concept

- **Answers:** How do I limit how long a step may take?
- **Owns:** `timeout_seconds` on a step, a sequence and a profile
- **Sections:** Time limit · Counted time · Timeout result · Timeout cleanup
- **Why:** Y218 (192) (limits one attempt at one vector; none unless set; waiting for a person or an instrument does not count), Y254 (not while a debugger is attached), Y218 (197).
- **Shows:** a 10 s limit on a step whose instrument does not reply
- **Needs:** Steps (`sequences/steps`)
- **Links:** Failures and errors (`sequences/failures-and-errors`); Prompts (`tests/prompts`); Debug a test (`tests/debug-a-test`)
- **From:** `draft:order-dependencies-and-stopping.md`
- **Note:** A prompt has its own `timeout_seconds` with a different meaning; link Prompts.

#### Control the flow

`sequences/control-the-flow` · Guide

- **Answers:** How do I order steps, make one depend on another, and stop early?
- **Sections:** Order · Requirement · Stop on failure · Time limit · Result check
- **Why:** see Dependencies, Failures and errors, Timeouts
- **Shows:** one sequence changed in four small edits, with the result of each
- **Needs:** Dependencies (`sequences/dependencies`); Failures and errors (`sequences/failures-and-errors`); Timeouts (`sequences/timeouts`)
- **Links:** Skips (`sequences/skips`); Profiles (`profiles/profiles`)
- **From:** `pub:how-to/execution/sequences`, `draft:order-dependencies-and-stopping.md`

#### Step selection

`sequences/step-selection` · Concept

- **Answers:** What happens when I run only part of a sequence?
- **Owns:** narrowing a sequence by test path, step id, `-k`, `-m`; `--no-sequence`
- **Sections:** Narrowed run · Required steps · Step ids · Recorded omissions · Phase policy
- **Why:** Y137, Y219 (paths, `-k` and `-m` narrow the sequence; editors pass paths, and those runs silently lost their limits), Y220, Y138/Y149, policy `all_steps_selected` (phases-design).
- **Shows:** `pytest sequences/flow.yaml::rail` and the saved run with the other steps marked as left out
- **Needs:** Sequences (`sequences/sequences`)
- **Links:** Policies (`profiles/policies`); Debug a test (`tests/debug-a-test`); VS Code (`integrations/vs-code`); Run a test (`runs/run-a-test`)
- **From:** `pub:how-to/execution/sequences`, `draft:run-tests.md`, `draft:sequences.md`

#### Marks

`sequences/marks` · Concept

- **Answers:** How do I put a pytest mark on a step from the sequence file?
- **Owns:** `marks:` on a step or a sequence
- **Sections:** Marks · Allowed marks · File over code
- **Why:** Y130 (no pytest options in TesterKit files, except `marks:`), Y131, Y146 (`marks:` in a file beat the decorator; `usefixtures` there is an error).
- **Shows:** `marks: [{slow: []}]` on a step and `pytest -m "not slow"`
- **Needs:** Steps (`sequences/steps`); pytest basics (`get-started/pytest-basics`)
- **Links:** Step selection (`sequences/step-selection`); Sequence file (`reference/sequence-file`)
- **From:** NEW

### 5. Parts

#### Parts

`parts/parts` · Concept

- **Answers:** What is a part file, and what does TesterKit do with it?
- **Owns:** part; `parts/` folder; `part_number`, `revision`; how a run picks its part
- **Sections:** Part · Part and unit · Part uses · Part selection · Revisions
- **Why:** Y31 (the unit's part number selects the part file; fixes silent part and revision mismatch), Y66 (products are matched by part number and revision), Y178 (a part number the unit reports checks the chosen part; it never chooses it), Y170 (a part is one file).
- **Shows:** examples/05-part-spec/parts/buck_3v3.yaml
- **Needs:** Limits (`limits/limits`)
- **Links:** Characteristics (`parts/characteristics`); Pins (`parts/pins`); Describe a part (`parts/describe-a-part`); Spec limits (`limits/spec-limits`); Matching (`stations/matching`); Unit identity (`runs/unit-identity`)
- **From:** `pub:concepts/configuration/parts`, `draft:parts-stations-and-fixtures.md`, `draft:several-products-on-one-bench.md`
- **Waits:** part shape

#### Describe a part

`parts/describe-a-part` · Guide

- **Answers:** How do I write a part file from a datasheet?
- **Sections:** Part file · Pins · Characteristics · Check
- **Why:** see Parts
- **Shows:** the tutorial board's part, built up from its datasheet table
- **Needs:** Parts (`parts/parts`); Characteristics (`parts/characteristics`)
- **Links:** Datasheet to tests (`ai-agents/datasheet-to-tests`); Validation (`configuration/validation`); Derive limits from a part (`limits/derive-limits`)
- **From:** `pub:concepts/configuration/parts`, `pub:tutorial/06-specifications`, `draft:learn/6-describe-the-part.md`
- **Waits:** part shape

#### Characteristics

`parts/characteristics` · Concept

- **Answers:** What is a characteristic, and how does a specified value vary with conditions?
- **Owns:** characteristic; `function`, `direction`; `signals`, `conditions`, `controls`, `attributes`; `bands`/`when` on a part; `qualifier`; `datasheet_ref`; `characteristics:` on a step
- **Sections:** Characteristic · Function and direction · Specified value · Conditions · Bands · Qualifiers · Step characteristics
- **Why:** Y4 (one spec schema for part and instrument files), Y27 (direction is the same idea on parts and instruments), Y77 (the measurement field `characteristic` holds the written name).
- **Shows:** `rail_3v3` from examples/05, then a second band at high temperature
- **Needs:** Parts (`parts/parts`)
- **Links:** Spec limits (`limits/spec-limits`); Bands (`limits/bands`); Pins (`parts/pins`); Capabilities (`stations/capabilities`); Part file (`reference/part-file`)
- **From:** `pub:concepts/configuration/parts`, `pub:concepts/configuration/capabilities`
- **Waits:** part shape

#### Pins

`parts/pins` · Concept

- **Answers:** How do I name the points of the unit that are measured or driven?
- **Owns:** `pins` (designator, net, type); `pin`, `pins`, `net` on a characteristic
- **Sections:** Pin · Nets · Pin types · Pins in results
- **Why:** Y114 (`designator` and `type`), Y27 (at most one driver per net; net check not built).
- **Shows:** `TP_VOUT` in examples/05 and the `uut_pin` column of a saved measurement
- **Needs:** Parts (`parts/parts`)
- **Links:** Connections (`fixtures/connections`); Characteristics (`parts/characteristics`); Traceability (`data/traceability`)
- **From:** `pub:concepts/configuration/parts`

#### Signal groups

`parts/signal-groups` · Concept

- **Answers:** How do I describe a bus such as SPI or I2C on the part?
- **Owns:** `signal_groups` (protocol, signals, parameters)
- **Sections:** Signal group · Signals · Use in characteristics
- **Why:** no recorded reason: ask the owner (the old log mentions signal groups only as a known gap in Y233)
- **Shows:** an I2C group with SDA and SCL
- **Needs:** Pins (`parts/pins`)
- **Links:** Characteristics (`parts/characteristics`); Part file (`reference/part-file`)
- **From:** NEW
- **Note:** NEW. Check what the product does with a signal group before writing; if nothing reads it, say so plainly and tell the owner.

#### UUT drivers

`parts/uut-drivers` · Concept

- **Answers:** How does a test talk to the unit itself?
- **Owns:** `driver` on a part; `uut` fixture; `uut_resource_name`; identity the unit reports
- **Sections:** UUT driver · uut fixture · Address · Reported identity
- **Why:** Y61, Y177, Y182 (hardware that reports its serial is not asked about; a serial also given must match), Y178, Y101.
- **Shows:** a part with `driver: drivers.board.PowerBoard` whose `serial_number` is used without a question
- **Needs:** Parts (`parts/parts`); Drivers (`stations/drivers`)
- **Links:** Unit identity (`runs/unit-identity`); Fixtures (`fixtures/fixtures`); pytest fixtures (`reference/pytest-fixtures`)
- **From:** `draft:several-products-on-one-bench.md`

### 6. Stations and instruments

#### Stations and instruments

`stations/index` · Landing

- **Answers:** Which page covers my bench question?
- **Sections:** Before this topic · The four words · Pages
- **Why:** Y60 (role, type, definition, asset: four words, one job each).
- **Links:** Stations (`stations/stations`); Instruments (`stations/instruments`); Assets (`stations/assets`)
- **From:** `pub:concepts/configuration/index`, `pub:how-to/configuration/index`, `pub:how-to/instruments/index`

#### Stations

`stations/stations` · Concept

- **Answers:** What is a station, and how does a run find the right one?
- **Owns:** station; `stations/` folder; `hostname`, `location`, `timezone`; station selection; a second bench of the same design
- **Sections:** Station · Station file · Station selection · Second bench · Station in results
- **Why:** Y38 (the station says where, the instrument says who), Y62, Y189 (facts about one bench live in the project's files; found by hostname), Y63, Y167 (a second bench of the same design is an asset record), Y96 ("the only one there is" is used for hardware, and announced).
- **Shows:** examples/06-station-instruments/stations/bench_01.yaml and the `station:` line of the session header
- **Needs:** Tests (`tests/tests`)
- **Links:** Instruments (`stations/instruments`); Set up a station (`stations/set-up-a-station`); Assets (`stations/assets`); Run selection (`runs/run-selection`); Base definitions (`configuration/base-definitions`)
- **From:** `pub:concepts/configuration/stations`, `pub:how-to/configuration/configuring-stations`, `draft:stations.md`, `draft:parts-stations-and-fixtures.md`
- **Note:** Stations only. Instruments have their own page (point 9).

#### Set up a station

`stations/set-up-a-station` · Guide

- **Answers:** How do I get from a bench of instruments to a station file that checks out?
- **Sections:** Scan · Station file · Roles · Check · Second bench
- **Why:** Y68 (`station setup` scans, asks only what a scan cannot know, edits only differences), Y126 (`validate` = files are correct; `check` = hardware matches files), Y190 (setup keeps comments).
- **Shows:** `testerkit station setup` and `testerkit station check` on the tutorial bench
- **Needs:** Stations (`stations/stations`); Instruments (`stations/instruments`)
- **Links:** Find instruments (`stations/find-instruments`); Assets (`stations/assets`); Station PC (`deployment/station-pc`)
- **From:** `pub:how-to/configuration/configuring-stations`, `pub:tutorial/07-real-instruments`, `draft:stations.md`, `draft:learn/7-connect-real-instruments.md`

#### Instruments

`stations/instruments` · Concept

- **Answers:** What does TesterKit do with the instruments I list in a station?
- **Owns:** instrument entry of a station; fixtures created per role; connection before step 1; recorded instrument data
- **Sections:** Roles · Drivers · Connection · Identity · Reservation · Simulation · Recorded data
- **Why:** Y198, Y218 (42) (connected and checked before step 1; owner: "I don't like the surprise of a step ending a run perhaps hours into it"), Y226 (a name in both conftest.py and the station is an error), Y58 (instrument facts live once per run).
- **Shows:** stations/bench_1.yaml and tests/test_rail.py from the newest draft
- **Needs:** Stations (`stations/stations`)
- **Links:** Roles (`stations/roles`); Drivers (`stations/drivers`); Identity checks (`stations/identity-checks`); Reservation (`stations/reservation`); Mocks (`stations/mocks`); Instrument definitions (`stations/instrument-definitions`); Assets (`stations/assets`)
- **From:** `pub:how-to/configuration/configuring-stations`, `pub:integration/runtime/instruments`, `draft:concept-instruments.md`
- **Note:** Accepted draft. Its sections are summaries; each child page is the home.

#### Roles

`stations/roles` · Concept

- **Answers:** Why does a test ask for `dmm` and not for a model or an address?
- **Owns:** role; `roles:` on a sequence, a step and a profile
- **Sections:** Role · Role names · Role translation · Roles in results
- **Why:** Y60, Y46/Y156/Y163 (roles bind by name; only the profile may know both the sequence's and the station's names).
- **Shows:** a sequence that says `dmm` on a station that says `dmm_out`, joined by a profile's `roles:`
- **Needs:** Instruments (`stations/instruments`)
- **Links:** Profiles (`profiles/profiles`); Steps (`sequences/steps`); Traceability (`data/traceability`)
- **From:** `draft:concept-instruments.md`

#### Drivers

`stations/drivers` · Concept

- **Answers:** What is a driver, and what does TesterKit require of mine?
- **Owns:** `driver` (import path of a class); what a driver may report (identity, calibration date)
- **Sections:** Driver · Driver sources · Driver path · Reported identity · Untouched commands
- **Why:** Y40, Y135 (users bring their own drivers; TesterKit never sends vendor commands of its own), Y84 (a calibration date the driver reports is used).
- **Shows:** `drivers.bench.DMM` and a PyMeasure class named the same way
- **Needs:** Tests (`tests/tests`)
- **Links:** Bring a driver (`stations/bring-a-driver`); Recorded driver calls (`stations/recorded-calls`); Identity checks (`stations/identity-checks`)
- **From:** `pub:how-to/configuration/custom-drivers`, `pub:integration/runtime/instruments`, `draft:instrument-drivers.md`

#### Bring a driver

`stations/bring-a-driver` · Guide

- **Answers:** How do I use a library's driver, or write my own class?
- **Sections:** Library driver · Own class · Identity methods · Vendor libraries · Check
- **Why:** see Drivers
- **Shows:** one PyMeasure driver and one PyVISA class for the same meter
- **Needs:** Drivers (`stations/drivers`)
- **Links:** Find instruments (`stations/find-instruments`); Mocks (`stations/mocks`); First real measurement (`get-started/first-real-measurement`)
- **From:** `pub:how-to/configuration/custom-drivers`, `pub:integration/runtime/instruments`, `draft:instrument-drivers.md`

#### Recorded driver calls

`stations/recorded-calls` · Concept

- **Answers:** Which driver calls does TesterKit record by itself?
- **Owns:** automatic recording of driver reads and settings; recognised driver libraries
- **Sections:** Recorded calls · Recognised libraries · Other drivers · Stored data
- **Why:** Y135 (the word is "driver library", not protocol). Why calls are recorded: no recorded reason: ask the owner
- **Shows:** `dmm.measure_dc_voltage()` appearing as a channel and `psu.set_voltage()` as an event
- **Needs:** Drivers (`stations/drivers`)
- **Links:** Channels (`data/channels`); Events (`data/events`); Driver libraries (`reference/driver-libraries`)
- **From:** `pub:integration/runtime/instruments`, `draft:instrument-drivers.md`

#### Addresses

`stations/addresses` · Concept

- **Answers:** How does TesterKit know where an instrument is?
- **Owns:** `resource_name`
- **Sections:** Resource name · Address forms · Address per bench
- **Why:** Y57 (the connection string is `resource_name` everywhere; industry term), Y38, Y189.
- **Shows:** `TCPIP::192.168.1.102::INSTR` and a serial port
- **Needs:** Drivers (`stations/drivers`)
- **Links:** Find instruments (`stations/find-instruments`); Assets (`stations/assets`)
- **From:** `draft:find-and-address-instruments.md`

#### Find instruments

`stations/find-instruments` · Guide

- **Answers:** What is connected to this PC, and why is nothing found?
- **Sections:** Scan · Backends · Identification · Empty result
- **Why:** Y59 (full scans only in setup; a run verifies declared roles).
- **Shows:** `testerkit discover` output on the tutorial bench
- **Needs:** Addresses (`stations/addresses`)
- **Links:** Set up a station (`stations/set-up-a-station`); Install (`get-started/install`)
- **From:** `pub:how-to/configuration/configuring-stations`, `pub:tutorial/07-real-instruments`, `draft:find-and-address-instruments.md`

#### Identity checks

`stations/identity-checks` · Concept

- **Answers:** How does a run make sure the right instrument is at the address?
- **Owns:** identity check at connect; `serial_number` on a role
- **Sections:** Check · Mismatch · Unclear identity · Pinned serial
- **Why:** Y38; Y41, Y257 (only a clear mismatch stops a run, in every phase; a run is never stopped on a guess about a driver; the stricter rule blocked four of six ordinary drivers).
- **Shows:** the "not the one the role declares" error from the Instruments draft
- **Needs:** Instruments (`stations/instruments`); Instrument definitions (`stations/instrument-definitions`)
- **Links:** Assets (`stations/assets`); Drivers (`stations/drivers`)
- **From:** `draft:serial-numbers-and-calibration.md`, `draft:concept-instruments.md`

#### Reservation

`stations/reservation` · Concept

- **Answers:** What stops two tests from using one instrument at once?
- **Owns:** instrument reservation; `reserve:` on a sequence
- **Sections:** Reservation · Scope · Waiting · Sequence reservation · Other programs
- **Why:** Y218 (184), Y218 (189) (a step reserves what it takes, for the whole step, and never waits in the middle of a test; two sites waiting for each other would hang).
- **Shows:** two sites sharing one meter; a sequence that keeps the supply with `reserve: [psu]`
- **Needs:** Instruments (`stations/instruments`)
- **Links:** Shared instruments (`fixtures/shared-instruments`); Sites (`fixtures/sites`); Bench sessions (`runs/bench-sessions`)
- **From:** `pub:how-to/execution/multi-uut-testing`, `draft:shared-instruments-and-switching.md`, `draft:concept-instruments.md`
- **Note:** Reservation covers one PC; say so as a fact.

#### Mocks

`stations/mocks` · Concept

- **Answers:** How does a test run without its instruments?
- **Owns:** mock instrument; `--mock-instruments`, `mock_instruments`; `mock`, `mock_config` on a role; `mocks:` on a step; `Mock` class
- **Sections:** Mock · Whole bench · One role · One method · Mock values · Mocks and phases
- **Why:** Y223 (outside `development` a run with any mock does not start; a made-up reading says nothing about the unit), Y73 (a profile may set `mock_instruments`, a sequence may not; a sequence must run unchanged on real and mocked hardware). The basic mock design: no recorded reason: ask the owner
- **Shows:** examples/06 `mock_config` and examples/01 `Mock(DMM, measure_dc_voltage=3.31)`
- **Needs:** Tests (`tests/tests`)
- **Links:** Run without hardware (`stations/run-without-hardware`); Phases (`profiles/phases`); CI (`deployment/ci`)
- **From:** `pub:how-to/configuration/mock-mode`, `pub:tutorial/02-mock-instruments`, `draft:mock-instruments.md`

#### Run without hardware

`stations/run-without-hardware` · Guide

- **Answers:** How do I set mock values and test my tests before the bench exists?
- **Sections:** Switch · Mock values · Failing value · One method · Driver tests
- **Why:** see Mocks
- **Shows:** examples/02 README ("Mocks need return values"): flip 3.31 to 4.0
- **Needs:** Mocks (`stations/mocks`)
- **Links:** CI (`deployment/ci`); Automatic answers (`tests/automatic-answers`)
- **From:** `pub:how-to/configuration/mock-mode`, `draft:mock-instruments.md`

#### Instrument definitions

`stations/instrument-definitions` · Concept

- **Answers:** What is a definition file, and when do I need one?
- **Owns:** instrument definition; `instruments/` folder; `definition` on a role; `type`; generic templates
- **Sections:** Definition · Type · Generic templates · Definition uses · Need for one
- **Why:** Y60, Y171 (the generic definitions are templates to copy; TesterKit ships no vendor definitions), Y56 (type = category, id = one definition), Y106 (`datasheet:` present means checked against it).
- **Shows:** `testerkit instrument new --from generic_dmm` and the file it writes
- **Needs:** Instruments (`stations/instruments`)
- **Links:** Capabilities (`stations/capabilities`); Write a definition (`stations/write-a-definition`); Identity checks (`stations/identity-checks`); Instrument definition file (`reference/instrument-file`)
- **From:** `pub:reference/instruments/index`, `pub:how-to/instruments/index`, `draft:instrument-definitions.md`

#### Write a definition

`stations/write-a-definition` · Guide

- **Answers:** How do I describe my instrument's model from its datasheet?
- **Sections:** Template · Identity · Channels · Capabilities · Check
- **Why:** see Instrument definitions
- **Shows:** a bench DMM definition built from a datasheet table
- **Needs:** Instrument definitions (`stations/instrument-definitions`); Capabilities (`stations/capabilities`)
- **Links:** Datasheet to tests (`ai-agents/datasheet-to-tests`); Instrument definition file (`reference/instrument-file`); Capability examples (`reference/capability-cookbook`)
- **From:** `pub:reference/instruments/cookbook`, `draft:instrument-definitions.md`

#### Capabilities

`stations/capabilities` · Concept

- **Answers:** How does a definition say what an instrument can measure or source, and how well?
- **Owns:** capability (`function`, `direction`, `signals`, `conditions`, `controls`, `attributes`); `range`, `accuracy`, `resolution`; capability `bands`; instrument `channels` and terminals; `readback`
- **Sections:** Capability · Function and direction · Range · Accuracy · Bands · Channels
- **Why:** Y4 (one spec schema for part and instrument files; "best of both worlds"), Y168 (functions are kept for capability matching).
- **Shows:** a DMM's DC voltage capability with two ranges
- **Needs:** Instrument definitions (`stations/instrument-definitions`)
- **Links:** Matching (`stations/matching`); Characteristics (`parts/characteristics`); Measurement confidence (`limits/measurement-confidence`); Instrument definition file (`reference/instrument-file`)
- **From:** `pub:concepts/configuration/capabilities`, `pub:tutorial/08-capabilities`, `pub:reference/instruments/schema`

#### Matching

`stations/matching` · Concept

- **Answers:** Can this station test this part?
- **Owns:** capability matching; match results (compatible, partial, incompatible, unchecked)
- **Sections:** Match · Compared fields · Result words · Unchecked conditions
- **Why:** Y218 (10), Y218 (31) (conditions that cannot be compared appear as unchecked), Y207. Why matching exists: no recorded reason: ask the owner
- **Shows:** the tutorial part matched against a bench whose meter lacks a range
- **Needs:** Capabilities (`stations/capabilities`); Characteristics (`parts/characteristics`)
- **Links:** Check a match (`stations/check-a-match`); Policies (`profiles/policies`); Parts (`operator-ui/parts`)
- **From:** `pub:concepts/configuration/capabilities`, `pub:tutorial/08-capabilities`

#### Check a match

`stations/check-a-match` · Guide

- **Answers:** How do I see which stations can test a part, and what is missing?
- **Sections:** Parts screen · Agent tool · Missing capability
- **Why:** see Matching
- **Shows:** the part's Stations tab; the `testerkit_match` tool
- **Needs:** Matching (`stations/matching`)
- **Links:** Parts (`operator-ui/parts`); MCP server (`ai-agents/mcp-server`)
- **From:** `pub:tutorial/08-capabilities`
- **Note:** There is no `testerkit` command for matching; say which surfaces have it. Tell the owner.

#### Assets

`stations/assets` · Concept

- **Answers:** How do I record one physical instrument, station or fixture?
- **Owns:** asset; `assets/` folder; instrument, station and fixture assets; `serial_number`
- **Sections:** Asset · Asset kinds · Asset lookup · Station copies
- **Why:** Y60 (an asset is one physical unit), Y59 (definitions in kind folders, physical copies in `assets/`), Y63/Y167, Y65.
- **Shows:** examples/06-station-instruments/assets/generic_psu_SIM-PSU-001.yaml
- **Needs:** Instrument definitions (`stations/instrument-definitions`)
- **Links:** Calibration (`stations/calibration`); Identity checks (`stations/identity-checks`); Fixtures (`fixtures/fixtures`); Asset file (`reference/asset-file`)
- **From:** `draft:serial-numbers-and-calibration.md`

#### Calibration

`stations/calibration` · Concept

- **Answers:** How does a run know whether an instrument is in calibration?
- **Owns:** `cal_due`, `cal_last`, `cal_certificate`, `cal_lab`; calibration warning; calibration in results
- **Sections:** Calibration record · Date sources · Warning · Phase policy · Calibration in results
- **Why:** Y84 (a date the driver reports is used; nothing is asked of a driver that has none), Y218 (6) (`instruments_in_calibration` judges only the real instruments the run uses).
- **Shows:** an asset with `cal_due` in the past: the warning, then the refused start with the policy on
- **Needs:** Assets (`stations/assets`)
- **Links:** Track calibration (`stations/track-calibration`); Policies (`profiles/policies`); Traceability (`data/traceability`)
- **From:** `pub:how-to/execution/traceability`, `draft:serial-numbers-and-calibration.md`

#### Track calibration

`stations/track-calibration` · Guide

- **Answers:** How do I enter calibration dates and require valid calibration?
- **Sections:** Asset record · Update command · Policy · Check
- **Why:** see Calibration
- **Shows:** `testerkit asset cal dmm_1 --due ... --cert ...`, `testerkit asset list`
- **Needs:** Calibration (`stations/calibration`)
- **Links:** Set up a phase (`profiles/set-up-a-phase`); Set up a station (`stations/set-up-a-station`)
- **From:** `draft:serial-numbers-and-calibration.md`

### 7. Fixtures

#### Fixtures

`fixtures/fixtures` · Concept

- **Answers:** What is a fixture file, and when does a test need one?
- **Owns:** fixture (test fixture hardware); `fixtures/` folder; `parts`, `stations`, `serialized`; a fixture's own driver and instruments
- **Sections:** Fixture · Two meanings · Fixture file · Fixture need · Fit · Fixture hardware
- **Why:** Y67, Y139 (a step needs a fixture only when its test asks for wiring), Y69 (a fixture says which parts and stations it fits), Y70 (an instrument belongs to whatever physically carries it), Y45 (`serialized`).
- **Shows:** examples/06-station-instruments/fixtures/buck_3v3_bench.yaml
- **Needs:** Instruments (`stations/instruments`); Pins (`parts/pins`)
- **Links:** Connections (`fixtures/connections`); Sites (`fixtures/sites`); Wire a fixture (`fixtures/wire-a-fixture`); Assets (`stations/assets`); pytest basics (`get-started/pytest-basics`)
- **From:** `pub:concepts/configuration/fixtures`, `draft:fixtures-and-wiring.md`, `draft:parts-stations-and-fixtures.md`
- **Note:** Define the fixture without comparing it to other tools.

#### Connections

`fixtures/connections` · Concept

- **Answers:** How does a file say which pin is wired to which instrument channel?
- **Owns:** connection (`instrument_role`, `instrument_channel`, `instrument_terminal`, `uut_pin`, `net`, `function`); `connections` and `pins` fixtures; `connections:` on a step
- **Sections:** Connection · Connection fields · Test access · Derived connections · Pins in results
- **Why:** Y121 (one connection per pin and function; two that could both serve are an error), Y233 (a loop over connections never skips a check; a loop with nothing to visit is an error), Y123 (a wiring check is an ordinary step; owner: "anyone can write a step and not rely on magic").
- **Shows:** examples/06: `for connection in ctx.connections:` and the `uut_pin` on each saved reading
- **Needs:** Fixtures (`fixtures/fixtures`)
- **Links:** Use connections in a test (`fixtures/use-connections`); Pins (`parts/pins`); Characteristics (`parts/characteristics`); Traceability (`data/traceability`)
- **From:** `pub:concepts/configuration/fixtures`, `pub:how-to/execution/traceability`, `draft:fixtures-and-wiring.md`

#### Wire a fixture

`fixtures/wire-a-fixture` · Guide

- **Answers:** How do I write a fixture file and check it against the part and the station?
- **Sections:** Fixture file · Connections · Check · Fixture serial
- **Why:** see Fixtures; `fixture check`: Y126
- **Shows:** `testerkit fixture check buck_3v3_bench --part buck_3v3`
- **Needs:** Connections (`fixtures/connections`)
- **Links:** Use connections in a test (`fixtures/use-connections`); Policies (`profiles/policies`); Assets (`stations/assets`)
- **From:** `pub:concepts/configuration/fixtures`, `draft:fixtures-and-wiring.md`

#### Use connections in a test

`fixtures/use-connections` · Guide

- **Answers:** How does a test measure at a pin without naming an instrument?
- **Sections:** Step characteristics · Connection loop · Pin lookup · Empty loop
- **Why:** Y233
- **Shows:** examples/06 test, before and after connections
- **Needs:** Connections (`fixtures/connections`)
- **Links:** Context (`tests/context`); Spec limits (`limits/spec-limits`)
- **From:** `pub:how-to/execution/traceability`, `pub:how-to/execution/spec-driven-testing`, `draft:fixtures-and-wiring.md`

#### Sites

`fixtures/sites` · Concept

- **Answers:** How does one fixture hold several units, and how do they run?
- **Owns:** site; `sites:`; site name and index; one run per site; `--site`, `--uut-serials`; `multi_site`
- **Sections:** Site · Site differences · Parallel runs · Serials per site · Launch result
- **Why:** Y122 (a site states only what differs), Y179 (one serial per site is asked at launch), Y218 (131) (a launch of several sites reports the most severe outcome), Y218 (117).
- **Shows:** examples/12-parallel-sites/fixtures/dual_site_bench.yaml
- **Needs:** Connections (`fixtures/connections`); Runs (`runs/runs`)
- **Links:** Test several units at once (`fixtures/test-several-units`); Shared instruments (`fixtures/shared-instruments`); Reservation (`stations/reservation`); Sessions (`data/sessions`)
- **From:** `pub:how-to/execution/multi-uut-testing`, `pub:tutorial/13-parallel-testing`, `draft:several-units.md`
- **Note:** 0-based site index; a site is a position on the fixture.

#### Test several units at once

`fixtures/test-several-units` · Guide

- **Answers:** How do I go from one unit to two without changing the test?
- **Sections:** Two-site fixture · Serials · Run · Terminal output · Results
- **Why:** see Sites; Y218 (148) (the parent owns the terminal and labels each prompt with its site)
- **Shows:** examples/12-parallel-sites
- **Needs:** Sites (`fixtures/sites`)
- **Links:** Shared instruments (`fixtures/shared-instruments`); Live run (`operator-ui/live`); Find a run (`analysis/find-a-run`)
- **From:** `pub:how-to/execution/multi-uut-testing`, `pub:tutorial/13-parallel-testing`, `draft:several-units.md`

#### Shared instruments

`fixtures/shared-instruments` · Concept

- **Answers:** How do several sites use one instrument?
- **Owns:** shared instrument; the instrument served to site runs
- **Sections:** Shared instrument · Single connection · Waiting · Identity check
- **Why:** Y218 (64) (every shared role is served by one process; "TesterKit connects it once"), Y218 (184), Y241 (shared when more than one site uses it; not built).
- **Shows:** examples/12: one `dmm` on channels 1 and 2
- **Needs:** Sites (`fixtures/sites`); Reservation (`stations/reservation`)
- **Links:** Routes (`fixtures/routes`); Bench sessions (`runs/bench-sessions`)
- **From:** `pub:how-to/execution/multi-uut-testing`, `draft:shared-instruments-and-switching.md`
- **Waits:** Y241 (until built, the fixture lists a connection for a shared instrument)

#### Routes

`fixtures/routes` · Concept

- **Answers:** How does a switch connect one instrument to many pins?
- **Owns:** `route` (`switch_role`, `channels`, `settling_ms`); `routes` fixture; route ownership
- **Sections:** Route · Automatic switching · Route ownership · Settling time · Recorded routes
- **Why:** Y48, Y199 (a closed route belongs to the run that closed it; opening everything would cut another site's power), Y200 (a re-routed stream is a separate stream).
- **Shows:** one DMM reaching `VOUT` and `VIN` through a switch card
- **Needs:** Connections (`fixtures/connections`)
- **Links:** Shared instruments (`fixtures/shared-instruments`); Channels (`data/channels`); Fixture file (`reference/fixture-file`)
- **From:** `pub:concepts/configuration/fixtures`, `pub:how-to/execution/multi-uut-testing`, `draft:shared-instruments-and-switching.md`

### 8. Profiles and phases

#### Profiles and phases

`profiles/index` · Landing

- **Answers:** Which page covers profiles, phases and production?
- **Sections:** Before this topic · Pages
- **Why:** n/a
- **Links:** Profiles (`profiles/profiles`); Phases (`profiles/phases`); Policies (`profiles/policies`)
- **From:** NEW

#### Profiles

`profiles/profiles` · Concept

- **Answers:** What is a profile, and what can it change?
- **Owns:** profile; `profiles/` folder; `default_profile`; `--test-profile`; profile `steps:`, `stations:`, `fixture`
- **Sections:** Shared tests · Example profile · Profile settings · Profiles and phases · Default profile
- **Why:** Y118 (one profile, one sequence), Y18 (a profile changes steps; it never adds or reorders them), Y132/Y96 (a profile is never picked by itself; "the only one there is" is never a safe guess for instructions), Y90 (`stations:` is a check, not a choice), Y7/Y17 (no `extends`), Y127.
- **Shows:** profiles/line.yaml from the new page
- **Needs:** Sequences (`sequences/sequences`)
- **Links:** Write a profile (`profiles/write-a-profile`); Phases (`profiles/phases`); Setting precedence (`configuration/setting-precedence`); Roles (`stations/roles`)
- **From:** `new:concepts/execution/profiles`, `draft:profiles.md`. Keep the new page, move

#### Write a profile

`profiles/write-a-profile` · Guide

- **Answers:** How do I create a profile, override a step and run it?
- **Sections:** Profile file · Step overrides · Station check · Run · Inspection
- **Why:** Y95 (step keys are a flat path), Y120/Y201 (a profile without a sequence may still set `steps:`), Y97.
- **Shows:** examples/07-profiles; `testerkit profile show`
- **Needs:** Profiles (`profiles/profiles`)
- **Links:** Setting precedence (`configuration/setting-precedence`); Skips (`sequences/skips`); Set up a phase (`profiles/set-up-a-phase`)
- **From:** `new:how-to/execution/profiles`, `pub:how-to/execution/profiles`, `draft:profiles.md`. Rework the in-place page: noun section names

#### Phases

`profiles/phases` · Concept

- **Answers:** What is a phase, and why does each run have one?
- **Owns:** phase; `test_phase`; `development`; `--test-phase`
- **Sections:** Results by phase · Phase policies · Phase selection · Default phase
- **Why:** Y223 (a phase is a stage in a product's testing plus what a run must meet; a run is saved in the phase it asked for, or it does not start), Y223/Y185/Y245 (`development` is the only name the framework knows), Y35 (`test_phase`, because a bare `phase` collides with the measurement function).
- **Shows:** the power board through development, characterization, validation and production (the new page); names are examples
- **Needs:** Runs (`runs/runs`)
- **Links:** Policies (`profiles/policies`); Set up a phase (`profiles/set-up-a-phase`); Profiles (`profiles/profiles`); Metrics (`analysis/metrics`)
- **From:** `new:concepts/execution/phases`, `draft:phases.md`. Keep the new page, move
- **Waits:** Y245 (any phase name runs undeclared; not on main)

#### Policies

`profiles/policies` · Concept

- **Answers:** What can a phase require of every run, and what does each policy prevent?
- **Owns:** policy; each policy by name (`verify_limit_configured`, `unit_serial_recorded`, `required_inputs_recorded`, `files_committed`, `all_steps_selected`, `fixture_serial_recorded`, `instruments_in_calibration`, `measurements_linked_to_spec`, `bands_covered`); mocks and auto-confirm outside `development`
- **Sections:** Default policies · Optional policies · Mocks and auto-confirm
- **Why:** Y260 (each thing a phase asks of a run is a policy), Y223 (yes/no settings; a line left out keeps its default; the old list replaced the defaults, so a forgotten line weakened a phase silently), Y93 (policies live once, in testerkit.yaml), Y207, Y218 (6), phases-design rules.
- **Shows:** the `phases:` block of the new page
- **Needs:** Phases (`profiles/phases`)
- **Links:** Set up a phase (`profiles/set-up-a-phase`); Limits (`limits/limits`); Unit identity (`runs/unit-identity`); Required inputs (`runs/required-inputs`); Calibration (`stations/calibration`); Step selection (`sequences/step-selection`)
- **From:** `new:concepts/execution/policies`. Keep the new page, move
- **Waits:** Y260 wording in the product's messages (#219)

#### Set up a phase

`profiles/set-up-a-phase` · Guide

- **Answers:** How do I declare a phase, choose its policies and select it?
- **Sections:** Phase declaration · Phase selection · Policy settings · Refused start
- **Why:** see Phases and Policies
- **Shows:** the new page (profiles/line.yaml, the session header listing each policy)
- **Needs:** Phases (`profiles/phases`); Policies (`profiles/policies`)
- **Links:** Rehearsals (`profiles/rehearsals`); Production setup (`profiles/production-setup`)
- **From:** `new:how-to/execution/set-up-a-phase`. Keep the new page, move

#### Rehearsals

`profiles/rehearsals` · Concept

- **Answers:** How do I try a production profile without the run counting?
- **Owns:** `--rehearse`; `--test-phase development` on a profile
- **Sections:** Rehearsal · Development override · Saved phase · Launch form
- **Why:** Y223 (two ways to run a production profile without it counting; a profile must be testable while it is being written), Y251 (the launch form offers the same choices), phases-design rule 9 (it powers real instruments, so it is not called a dry run).
- **Shows:** the same profile run three ways, with the three session headers
- **Needs:** Phases (`profiles/phases`); Profiles (`profiles/profiles`)
- **Links:** Set up a phase (`profiles/set-up-a-phase`); Launch (`operator-ui/launch`)
- **From:** `new:how-to/execution/set-up-a-phase`, `draft:phases.md`
- **Note:** Never call a rehearsal a "test run".

#### Production setup

`profiles/production-setup` · Guide

- **Answers:** What do I set up so that runs count as production?
- **Sections:** Phase · Serial numbers · Required inputs · Fixture and calibration · Rehearsal · Checklist
- **Why:** see Policies, Unit identity, Required inputs
- **Shows:** the tutorial project taken from development to a production phase
- **Needs:** Set up a phase (`profiles/set-up-a-phase`)
- **Links:** Unit identity (`runs/unit-identity`); Required inputs (`runs/required-inputs`); Station PC (`deployment/station-pc`); Go live (`deployment/go-live`)
- **From:** `pub:tutorial/09-production`, `draft:production-runs.md`, `draft:learn/8-run-it-in-production.md`

### 9. Runs

#### Runs

`runs/index` · Landing

- **Answers:** Which page covers starting, identifying and ending a run?
- **Sections:** Pages
- **Why:** n/a
- **Links:** Runs (`runs/runs`); Run a test (`runs/run-a-test`); Outcomes (`runs/outcomes`); Sites (`fixtures/sites`)
- **From:** NEW

#### Runs

`runs/runs` · Concept

- **Answers:** What is a run, and when does one exist?
- **Owns:** run; run id; when a start becomes a run; what ends a run
- **Sections:** Run · Run start · Refused start · Run end · Run record
- **Why:** Y229 (once the first step or fixture starts there is always a run; the worst fault is to capture no data), Y238 (a run ends when whatever started it is gone; nobody would be there to see an output left on), Y252, Y218 (123) (a run's outcome comes from its own record), Y234 (a run is named by any unique id prefix).
- **Shows:** one `pytest` launch, its run id, and `testerkit show <id>`
- **Needs:** Tests (`tests/tests`)
- **Links:** Run lifecycle (`runs/run-lifecycle`); Outcomes (`runs/outcomes`); Data model (`data/data-model`); Sessions (`data/sessions`); Policies (`profiles/policies`)
- **From:** `pub:concepts/data/sessions`, `draft:sessions-and-runs.md`, `draft:from-test-to-result.md`

#### Run lifecycle

`runs/run-lifecycle` · Concept

- **Answers:** What happens between the command I type and the result I look up?
- **Owns:** the order of events around a test: selection, launch questions, connection and checks, steps, outcome, saving
- **Sections:** Selection · Launch questions · Connection · Steps · Outcome · Saved run
- **Why:** Y198 (checks before step 1), Y32/Y61 (identity is settled once, before step 1), Y229.
- **Shows:** one run of the tutorial project with the session header lines annotated
- **Needs:** Runs (`runs/runs`)
- **Links:** Run selection (`runs/run-selection`); Unit identity (`runs/unit-identity`); Instruments (`stations/instruments`); Outcomes (`runs/outcomes`); Data stores (`data/data-stores`)
- **From:** `pub:concepts/overview/architecture`, `draft:from-test-to-result.md`
- **Note:** Describe what happens at the bench, not pytest's internal order (point 10).

#### Run a test

`runs/run-a-test` · Guide

- **Answers:** How do I start a run from the command line and choose what runs?
- **Sections:** Command · Sequence and profile · Station and fixture · Unit · Partial sequence · Session header
- **Why:** Y97 (`--no-test-profile`, `--no-sequence`), Y119.
- **Shows:** the commands of examples/07 README with their header lines
- **Needs:** Runs (`runs/runs`)
- **Links:** Run selection (`runs/run-selection`); Step selection (`sequences/step-selection`); pytest options (`reference/pytest-options`); Launch (`operator-ui/launch`)
- **From:** `pub:reference/cli`, `pub:how-to/execution/sequences`, `draft:run-tests.md`

#### Run selection

`runs/run-selection` · Concept

- **Answers:** How does a run choose its station, fixture, sequence, profile, part and phase?
- **Owns:** `default_station`, `default_fixture`, `default_sequence`, `default_profile`; the selection order for each kind; the announced reason
- **Sections:** Selection order · Hardware choices · Instruction choices · Conflicts · Announced reason
- **Why:** Y96 ("the only one there is" is used for hardware, and announced; adding a file must not change the answer silently), Y132 (never for instructions), Y119, Y62/Y189 (station by hostname), Y31.
- **Shows:** the header lines `station: bench_01 (hostname)` and `sequence: rail (default_sequence)`
- **Needs:** Runs (`runs/runs`); Projects (`configuration/projects`)
- **Links:** Stations (`stations/stations`); Profiles (`profiles/profiles`); Sequences (`sequences/sequences`); Parts (`parts/parts`); Several products on one bench (`runs/several-products`)
- **From:** `pub:reference/configuration`, `draft:run-tests.md`, `draft:several-products-on-one-bench.md`

#### Several products on one bench

`runs/several-products` · Guide

- **Answers:** How do I keep the right sequence, fixture and part together for each product?
- **Sections:** Part per revision · Profile per product · Checks · Reported identity
- **Why:** Y178, Y69, Y90.
- **Shows:** the draft's two-revision power board
- **Needs:** Run selection (`runs/run-selection`); Profiles (`profiles/profiles`)
- **Links:** UUT drivers (`parts/uut-drivers`); Fixtures (`fixtures/fixtures`)
- **From:** `draft:several-products-on-one-bench.md`
- **Note:** Rewrite the opening: it claims what "somebody" will do (point 16).

#### Launch requests

`runs/launch-requests` · Concept

- **Answers:** Does a run started from a screen, the HTTP API or an AI tool get the same choices as the command line?
- **Owns:** launch request; its fields
- **Sections:** One request · Field names · Launchers · Launch result
- **Why:** Y204, Y216 (one launch request for HTTP, the screens and MCP, with the same field names and every choice the command line has; a field is named after the column it fills), Y218 (200).
- **Shows:** the same run started with `pytest`, `POST /runs` and the launch form
- **Needs:** Run a test (`runs/run-a-test`)
- **Links:** Launch (`operator-ui/launch`); HTTP API (`reference/http-api`); Agent runs (`ai-agents/agent-runs`)
- **From:** `pub:reference/runtime/api`

#### Unit identity

`runs/unit-identity` · Concept

- **Answers:** How does a run know which unit it is testing?
- **Owns:** UUT serial number, part number, revision, lot; `--uut-serial` and related options; identity sources; recent values
- **Sections:** Unit · Identity sources · Launch question · Missing serial · Several sites · Identity in results
- **Why:** Y32, Y61 (identity is settled once, before step 1: what the hardware reports, a flag, a variable, then a question), Y33 (recent values are offered, never a serial; picking the last serial saves one unit's data under another), Y177/Y182, Y179, Y108 (`uut_identity_source`).
- **Shows:** `pytest --uut-serial PB-0001`, then the same run with no serial in a phase that requires one
- **Needs:** Runs (`runs/runs`)
- **Links:** Policies (`profiles/policies`); UUT drivers (`parts/uut-drivers`); Sites (`fixtures/sites`); Traceability (`data/traceability`); Comparable results (`analysis/comparable-results`)
- **From:** `pub:how-to/execution/traceability`, `pub:tutorial/09-production`, `draft:production-runs.md`, `draft:serial-numbers-and-calibration.md`
- **Note:** UUT, never DUT.

#### Required inputs

`runs/required-inputs` · Concept

- **Answers:** How do I make every run record a work order, an operator or another value?
- **Owns:** `required_inputs`; `operator_id`, `uut_lot_number`; `--operator`; per-key options and variables
- **Sections:** Required input · Launch question · Value sources · Operator · Phase policy · Inputs in results
- **Why:** Y202, Y236 (`required_inputs:` says what to ask, and every answer is saved with the run; the phase decides whether a run must have them), Y181 (the operator falls back to the computer's login name), Y180, Y33.
- **Shows:** `required_inputs: {work_order: ...}` asked at launch and given by `--work-order`
- **Needs:** Unit identity (`runs/unit-identity`); Policies (`profiles/policies`)
- **Links:** Production setup (`profiles/production-setup`); Prompts (`tests/prompts`); Project file (`reference/project-file`)
- **From:** `pub:reference/configuration`, `pub:tutorial/09-production`, `draft:production-runs.md`

#### Outcomes

`runs/outcomes` · Concept

- **Answers:** What do passed, failed, errored, done, skipped, terminated and aborted mean?
- **Owns:** outcome; each outcome value; how a step's and a run's outcome follow from what is under them; "never ran"
- **Sections:** Outcome · Judged outcomes · Unjudged outcomes · Early endings · Roll-up · Never ran
- **Why:** Y238 (four words for how a run ended early), Y193 (failed means measured and outside the limit; errored means no verdict was possible), Y225 (a run in which pytest crashes is saved as errored), Y232 (`xfail`), Y218 (75), Y75 (a sequence never judges: its outcome is the worst of its steps).
- **Shows:** one run that contains a step of each outcome, as the run page shows it
- **Needs:** Measurements (`tests/measurements`)
- **Links:** Failures and errors (`sequences/failures-and-errors`); Step records (`data/step-records`); Metrics (`analysis/metrics`); Stop a run (`runs/stop-a-run`)
- **From:** `new:concepts/execution/outcomes`, `pub:concepts/execution/outcomes`, `draft:outcomes.md`
- **Note:** One word for a step that never ran, the same on screens and in the docs (owner question 3).

#### Stop a run

`runs/stop-a-run` · Guide

- **Answers:** How do I stop a run, and what is still switched on afterwards?
- **Sections:** Ctrl-C · Closed terminal · Stopped server · Forced kill · After a stop
- **Why:** Y218 (197) (a timeout or Ctrl-C interrupts a test once; repeating it cut off a long safe-off and left an output on), Y238, Y252.
- **Shows:** Ctrl-C during the Sequences example: the cleanup steps in the output and the saved outcome
- **Needs:** Setup and cleanup (`sequences/setup-and-cleanup`); Outcomes (`runs/outcomes`)
- **Links:** Troubleshooting (`deployment/troubleshooting`); Routes (`fixtures/routes`)
- **From:** `draft:stop-a-run-safely.md`
- **Waits:** a `testerkit stop` command and a Stop button are not in main; write for what exists
- **Note:** State what TesterKit does and does not do; hardware interlocks are the reader's. No invented scenes.

#### Answer a prompt

`runs/answer-a-prompt` · Guide

- **Answers:** A run is waiting for an answer. Where can I give it?
- **Sections:** Terminal · Operator screen · Command line · AI assistant · First answer
- **Why:** Y218 (107), Y218 (112) (the first valid answer counts, and the run decides), Y218 (119) (what was typed before a confirm question appeared is discarded).
- **Shows:** the `led` prompt answered with `testerkit dialogs answer`
- **Needs:** Prompts (`tests/prompts`)
- **Links:** Live run (`operator-ui/live`); Agent runs (`ai-agents/agent-runs`); Command line (`reference/cli`)
- **From:** `pub:how-to/execution/operator-prompts`, `draft:operator-prompts.md`

#### Bench sessions

`runs/bench-sessions` · Concept

- **Answers:** How do I use the station's instruments from a script or a notebook, without a test?
- **Owns:** `testerkit.connect()`; a session without a run
- **Sections:** Bench session · Instruments · Recorded data · Missing verbs · Reservation
- **Why:** no recorded reason: ask the owner (examples/09 README describes the use: interactive work, the same streaming as test code)
- **Shows:** examples/09-instrument-streaming/scripts/live_dmm_monitor.py
- **Needs:** Stations (`stations/stations`); Sessions (`data/sessions`)
- **Links:** Use the bench from Python (`runs/use-the-bench`); Stream a signal (`tests/stream-a-signal`); Reservation (`stations/reservation`); connect (`reference/python-connect`)
- **From:** `pub:how-to/execution/managing-sessions`, `pub:reference/runtime/connect`, `draft:interactive-sessions.md`

#### Use the bench from Python

`runs/use-the-bench` · Guide

- **Answers:** How do I connect, read an instrument and watch it live?
- **Sections:** Connection · Reading · Live view · End of session
- **Why:** see Bench sessions
- **Shows:** examples/09 scripts
- **Needs:** Bench sessions (`runs/bench-sessions`)
- **Links:** Channels (`operator-ui/channels`); Custom pages (`operator-ui/custom-pages`)
- **From:** `pub:how-to/execution/managing-sessions`, `pub:tutorial/10-live-monitoring`, `pub:tutorial/12-continuous-monitoring`, `draft:interactive-sessions.md`

### 10. Operator UI

#### Tour

`operator-ui/tour` · Landing

- **Answers:** What is each screen for, and how do I open the screens?
- **Sections:** Server · Sidebar groups · Screens
- **Why:** Y258 (`serve` hosts the project's own pages), Y208 (page URLs may be short).
- **Shows:** `testerkit serve`, one line per screen
- **Links:** Operator guide (`operator-ui/operator-guide`); Launch (`operator-ui/launch`); Results (`operator-ui/results`)
- **From:** `pub:how-to/overview/operator-ui-tour`, `pub:reference/operator-ui/dashboard`, `draft:operator-ui-tour.md`

#### Operator guide

`operator-ui/operator-guide` · Guide

- **Answers:** I run the tests. How do I start one, answer its questions and test the next unit?
- **Sections:** Start · Questions · Result · Next unit · Problems
- **Why:** Y251 (the launch form offers the profile's phase, a rehearsal or development).
- **Shows:** one unit taken through the launch form, a prompt and the result
- **Links:** Launch (`operator-ui/launch`); Live run (`operator-ui/live`); Answer a prompt (`runs/answer-a-prompt`)
- **From:** `draft:launch-a-test.md`, `draft:watch-a-run-live.md`
- **Note:** NEW. Written for the operator: no Python, no YAML, no pytest words. Found by walk (d).

#### Dashboard

`operator-ui/dashboard` · Screen

- **Answers:** What does the first screen show?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** no recorded reason: ask the owner
- **Shows:** the screen with the tutorial project's data
- **Links:** Launch (`operator-ui/launch`)
- **From:** `pub:reference/operator-ui/dashboard`

#### Launch

`operator-ui/launch` · Screen

- **Answers:** How do I start a run from the browser?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** Y204/Y216, Y251, Y203 (the mock box shows what will run), Y218 (17)/(39), Y218 (37), Y218 (38).
- **Shows:** the screen with the tutorial project's data
- **Links:** Launch requests (`runs/launch-requests`); Rehearsals (`profiles/rehearsals`); Unit identity (`runs/unit-identity`)
- **From:** `pub:reference/operator-ui/launch`, `draft:launch-a-test.md`

#### Live run

`operator-ui/live` · Screen

- **Answers:** What is happening in the run right now?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** Y218 (97) (the live page follows the whole launch with a sites table), Y218 (130).
- **Shows:** the screen with the tutorial project's data
- **Links:** Answer a prompt (`runs/answer-a-prompt`); Sites (`fixtures/sites`)
- **From:** `pub:reference/operator-ui/live`, `draft:watch-a-run-live.md`

#### Results

`operator-ui/results` · Screen

- **Answers:** Where is the list of runs, and how do I filter it?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** Y143 (broken items stay in the list with their problem).
- **Shows:** the screen with the tutorial project's data
- **Links:** Find a run (`analysis/find-a-run`); Refused runs (`data/refused-runs`)
- **From:** `pub:reference/operator-ui/results/list`, `draft:find-and-read-a-run.md`

#### Run page

`operator-ui/run-page` · Screen

- **Answers:** What does one run's page show?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** Y255 (a run's page shows everything collected, with a Sites filter; owner: "it's super inconvenient to filter the other views by a run id"), Y150.
- **Shows:** the screen with the tutorial project's data
- **Links:** Find a run (`analysis/find-a-run`); Step records (`data/step-records`)
- **From:** `pub:reference/operator-ui/results/detail`, `draft:find-and-read-a-run.md`

#### Metrics

`operator-ui/metrics` · Screen

- **Answers:** Where do I see yield, Pareto, Ppk, retest, time loss and asset use?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** no recorded reason: ask the owner
- **Shows:** the screen with the tutorial project's data
- **Links:** Metrics (`analysis/metrics`); Check line health (`analysis/check-line-health`)
- **From:** `pub:reference/operator-ui/metrics`, `draft:yield-and-metrics.md`

#### Measurements

`operator-ui/measurements` · Screen

- **Answers:** How do I look at one measurement across runs and conditions?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** no recorded reason: ask the owner
- **Shows:** the screen with the tutorial project's data
- **Links:** Explore measurements (`analysis/explore-measurements`); Comparable results (`analysis/comparable-results`)
- **From:** `pub:reference/operator-ui/measurements`, `draft:explore-measurements.md`

#### Events

`operator-ui/events` · Screen

- **Answers:** Where is the list of everything that happened?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** no recorded reason: ask the owner
- **Shows:** the screen with the tutorial project's data
- **Links:** Events (`data/events`)
- **From:** `pub:reference/operator-ui/events`

#### Channels

`operator-ui/channels` · Screen

- **Answers:** Where are recorded signals, and how do I watch one live?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** no recorded reason: ask the owner
- **Shows:** the screen with the tutorial project's data
- **Links:** Channels (`data/channels`)
- **From:** `pub:reference/operator-ui/channels/list`, `pub:reference/operator-ui/channels/detail`

#### Files

`operator-ui/files` · Screen

- **Answers:** Where are attached files, and how do I preview one?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** no recorded reason: ask the owner
- **Shows:** the screen with the tutorial project's data
- **Links:** Files (`data/files`)
- **From:** `pub:reference/operator-ui/files`

#### Stations

`operator-ui/stations` · Screen

- **Answers:** What does the Stations screen show about a bench?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** no recorded reason: ask the owner
- **Shows:** the screen with the tutorial project's data
- **Links:** Stations (`stations/stations`)
- **From:** `pub:reference/operator-ui/stations`

#### Parts

`operator-ui/parts` · Screen

- **Answers:** What does the Parts screen show, and which stations fit a part?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** no recorded reason: ask the owner
- **Shows:** the screen with the tutorial project's data
- **Links:** Parts (`parts/parts`); Matching (`stations/matching`)
- **From:** `pub:reference/operator-ui/parts`

#### Fixtures

`operator-ui/fixtures` · Screen

- **Answers:** What does the Fixtures screen show about wiring?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** no recorded reason: ask the owner
- **Shows:** the screen with the tutorial project's data
- **Links:** Fixtures (`fixtures/fixtures`)
- **From:** `pub:reference/operator-ui/fixtures`

#### Instruments

`operator-ui/instruments` · Screen

- **Answers:** Where are the instrument definitions and the physical instruments?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** Y218 (93), Y256 (edit pages are hidden until new editors).
- **Shows:** the screen with the tutorial project's data
- **Links:** Instrument definitions (`stations/instrument-definitions`); Assets (`stations/assets`)
- **From:** `pub:reference/operator-ui/instruments`

#### UUTs

`operator-ui/uuts` · Screen

- **Answers:** Where is the history of each unit?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** no recorded reason: ask the owner
- **Shows:** the screen with the tutorial project's data
- **Links:** Unit identity (`runs/unit-identity`); Failed units (`analysis/failed-units`)
- **From:** `pub:reference/operator-ui/uuts`

#### Tests

`operator-ui/tests` · Screen

- **Answers:** Where are the test files, and can I start one from here?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** no recorded reason: ask the owner
- **Shows:** the screen with the tutorial project's data
- **Links:** Tests (`tests/tests`)
- **From:** `pub:reference/operator-ui/tests`

#### Sequences

`operator-ui/sequences` · Screen

- **Answers:** Where do I see a sequence with the values each layer sets?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** Y218 (12)/(14)/(15)/(35) (owner: "So long as it's clear and shows ... the whole calculated sequence").
- **Shows:** the screen with the tutorial project's data
- **Links:** Sequences (`sequences/sequences`); Setting precedence (`configuration/setting-precedence`)
- **From:** `pub:reference/operator-ui/sequences`

#### Profiles

`operator-ui/profiles` · Screen

- **Answers:** Where do I see what a profile changes?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** no recorded reason: ask the owner
- **Shows:** the screen with the tutorial project's data
- **Links:** Profiles (`profiles/profiles`)
- **From:** `pub:reference/operator-ui/profiles`

#### System designer

`operator-ui/designer` · Screen

- **Answers:** What is the experimental designer for?
- **Sections:** Purpose · Contents · Actions · Filters · Empty state
- **Why:** no recorded reason: ask the owner
- **Shows:** the screen with the tutorial project's data
- **Links:** Matching (`stations/matching`)
- **From:** `pub:reference/operator-ui/designer`
- **Note:** Marked experimental in the product; it saves nothing. Say so in the first sentence.

#### Custom pages

`operator-ui/custom-pages` · Guide

- **Answers:** How do I add my own page to the operator UI?
- **Sections:** Page file · Live data · Shared layout · Load errors
- **Why:** Y258 (owner: "allow hosting NiceGUI or html for users extensions").
- **Shows:** a `ui/bringup.py` page with one live gauge; examples/09 live_monitor_ui.py
- **Needs:** Tour (`operator-ui/tour`)
- **Links:** Channels (`data/channels`); Use the bench from Python (`runs/use-the-bench`); Extension points (`integrations/extension-points`)
- **From:** `pub:how-to/execution/custom-operator-ui`, `draft:build-your-own-operator-page.md`

### 11. Deployment

#### Deployment

`deployment/index` · Landing

- **Answers:** What do I do to take a project to the line and keep it there?
- **Sections:** Pages
- **Why:** n/a
- **Links:** Go live (`deployment/go-live`); Station PC (`deployment/station-pc`); Upgrades (`deployment/upgrades`)
- **From:** NEW

#### Go live

`deployment/go-live` · Guide

- **Answers:** What has to be in place before the first production unit?
- **Sections:** Checklist · Project · Bench · Operators · Data
- **Why:** see the linked pages
- **Shows:** a checklist, each line linked to its home
- **Needs:** Production setup (`profiles/production-setup`)
- **Links:** Station PC (`deployment/station-pc`); Set up a station (`stations/set-up-a-station`); Operator guide (`operator-ui/operator-guide`); Manage data (`data/manage-data`); Stop a run (`runs/stop-a-run`)
- **From:** NEW
- **Note:** NEW. Found by walk (b): the path to production was spread over five topics with no page that lists it.

#### Station PC

`deployment/station-pc` · Guide

- **Answers:** How do I get from a blank PC to an operator pressing Start?
- **Sections:** Installation · Project copy · Station check · Server start · Updates
- **Why:** Y62/Y189 (the station is found by hostname).
- **Shows:** the tutorial project installed on a second PC
- **Needs:** Set up a station (`stations/set-up-a-station`)
- **Links:** Install (`get-started/install`); Tour (`operator-ui/tour`); Upgrades (`deployment/upgrades`)
- **From:** `draft:set-up-a-station-pc.md`
- **Waits:** owner question 5 (operating systems)

#### CI

`deployment/ci` · Guide

- **Answers:** How do I run the tests with no hardware and nobody there?
- **Sections:** Mocks · Prompts · Phase · Exit code
- **Why:** Y218 (120) (in CI an unanswerable question stops the run at once), Y223, Y112.
- **Shows:** a CI job for the tutorial project
- **Needs:** Mocks (`stations/mocks`); Automatic answers (`tests/automatic-answers`)
- **Links:** Phases (`profiles/phases`); Outcomes (`runs/outcomes`)
- **From:** `draft:run-in-ci.md`

#### Upgrades

`deployment/upgrades` · Guide

- **Answers:** What changes when I upgrade TesterKit, and can I still see my old results?
- **Sections:** Upgrade · Old results · Retired settings · Editor schemas
- **Why:** Y71 (no config migration tool; old keys fail at load, naming the replacement), Y157.
- **Shows:** an upgrade with one retired key and one older run file
- **Links:** Refused runs (`data/refused-runs`); Validation (`configuration/validation`); Editor support (`configuration/editor-support`)
- **From:** `draft:upgrade.md`

#### Benchmark

`deployment/benchmark` · Guide

- **Answers:** How fast are the data stores on this machine?
- **Sections:** Command · Report · Reading the numbers
- **Why:** no recorded reason: ask the owner
- **Shows:** `testerkit benchmark`
- **Links:** Performance limits (`reference/performance-limits`)
- **From:** `pub:how-to/data/benchmarking`

#### Network access

`deployment/network-access` · Guide

- **Answers:** Which addresses do TesterKit's servers listen on, and who can reach them?
- **Sections:** Held
- **Why:** Y222 (HTTP works only on the served project; not merged)
- **Shows:** none yet
- **From:** `draft:who-can-reach-testerkit.md`
- **Waits:** owner question 8.

#### Troubleshooting

`deployment/troubleshooting` · Troubleshooting

- **Answers:** I see this message, or my run is missing. What now?
- **Sections:** Refused start · Unexpected result · Missing run · Stuck run · Screens · Help
- **Why:** n/a
- **Shows:** each entry: the message as printed, the cause, the first thing to do, a link
- **Links:** Validation (`configuration/validation`); Refused runs (`data/refused-runs`); Stop a run (`runs/stop-a-run`); Background services (`data/background-services`)
- **From:** `draft:when-something-goes-wrong.md`

### 12. Data

#### Data

`data/index` · Landing

- **Answers:** Which page covers the data question I have?
- **Sections:** Pages
- **Why:** n/a
- **Links:** Data model (`data/data-model`); Data stores (`data/data-stores`); Data directory (`data/data-directory`)
- **From:** `pub:concepts/data/index`, `pub:how-to/data/index`

#### Data model

`data/data-model` · Concept

- **Answers:** How is a saved run organised?
- **Owns:** the nesting run, step, vector, measurement; where inputs, outputs and instruments attach
- **Sections:** Tree · Run · Step · Vector · Measurement · Inputs and outputs · Instruments
- **Why:** Y151 (owner: the data model is one nested shape with parameters at every level), Y58 (measurements carry the role; instrument facts live once per run), Y52 (nested fields are bare).
- **Shows:** a tree drawn first, with an example in every box, from one run of examples/04
- **Needs:** Runs (`runs/runs`)
- **Links:** Step records (`data/step-records`); Sweeps (`tests/sweeps`); Measurements (`tests/measurements`); Run file (`reference/run-file`); Comparable results (`analysis/comparable-results`)
- **From:** `pub:concepts/execution/step-hierarchy`, `pub:concepts/execution/step-manifest`, `draft:runs-steps-vectors-measurements.md`
- **Note:** Technique from TofuPilot's data model page: tree first, example in each box.

#### Step records

`data/step-records` · Concept

- **Answers:** What is saved about each step, including the ones that did not run?
- **Owns:** `step_name`, `step_path`, `step_type`, `step_target`, `step_section`, `step_message`, `step_retry`; planned steps
- **Sections:** Step record · Planned steps · Unrun steps · Message · Attempts
- **Why:** Y138, Y149 (every step of the sequence is in the results, also those left out or never reached), Y76, Y210, Y195, Y176 (explicit reasons are kept on any outcome; replaces the Y147 wording still in decisions/sequences.md), Y148.
- **Shows:** the Steps tab of a run stopped by `on_error`
- **Needs:** Data model (`data/data-model`); Outcomes (`runs/outcomes`)
- **Links:** Steps (`sequences/steps`); Retries (`tests/retries`); Run file (`reference/run-file`)
- **From:** `pub:concepts/execution/step-manifest`

#### Sessions

`data/sessions` · Concept

- **Answers:** What is a session, and how does it differ from a run?
- **Owns:** session; session id
- **Sections:** Session · Sessions and runs · Several sites · Session data
- **Why:** no recorded reason: ask the owner (the old log has no row on why sessions exist; Y218 (80), Y183 only add rules)
- **Shows:** one two-site launch: one session, two runs
- **Needs:** Runs (`runs/runs`)
- **Links:** Sites (`fixtures/sites`); Bench sessions (`runs/bench-sessions`); Events (`data/events`)
- **From:** `pub:concepts/data/sessions`, `pub:how-to/execution/managing-sessions`, `draft:sessions-and-runs.md`
- **Note:** pytest's `scope="session"` is a different word; say so once.

#### Data stores

`data/data-stores` · Concept

- **Answers:** What is stored, in which of the four stores, and what survives a crash?
- **Owns:** the runs, events, channels and files stores; what goes where
- **Sections:** Four stores · Runs · Events · Channels · Files · Crash behavior
- **Why:** no recorded reason: ask the owner (why four stores and why these formats; the old log records rules only)
- **Shows:** the data folder after one run of examples/10, one line per folder
- **Needs:** Runs (`runs/runs`)
- **Links:** Events (`data/events`); Channels (`data/channels`); Files (`data/files`); Data directory (`data/data-directory`); Run file (`reference/run-file`)
- **From:** `pub:concepts/data/data-stores`, `pub:concepts/data/event-sourcing`, `pub:concepts/data/event-log`, `pub:concepts/data/flight-streaming`, `draft:where-your-data-goes.md`
- **Note:** No internals: no process names, no file-rotation detail. What a full disk does is untested; test before writing.

#### Events

`data/events` · Concept

- **Answers:** What is the event record, and what is in it?
- **Owns:** event; event types as groups
- **Sections:** Event · Event groups · Events and runs · Uses
- **Why:** Runs data flow: events are the source of truth (project record). Decision row: no recorded reason: ask the owner
- **Shows:** the events of one short run, in order
- **Needs:** Data stores (`data/data-stores`)
- **Links:** Read events (`data/read-events`); Events (`operator-ui/events`); Events (`reference/event-types`)
- **From:** `pub:concepts/data/event-sourcing`, `pub:concepts/data/event-log`

#### Read events

`data/read-events` · Guide

- **Answers:** How do I list what happened in a run or a session?
- **Sections:** Screen · Agent tool · Python
- **Why:** point 18 (through the API and its wrappers)
- **Shows:** events of one run through the Events screen and `queries.EventStore`
- **Needs:** Events (`data/events`)
- **Links:** Query API (`reference/python-queries`); HTTP API (`reference/http-api`)
- **From:** `pub:how-to/data/querying-events`, `draft:read-events.md`

#### Channels

`data/channels` · Concept

- **Answers:** How are signals over time stored and named?
- **Owns:** channel; stream; channel name plus wiring; channel kinds; `channel://` links
- **Sections:** Channel · Stream identity · Kinds · Sources · Links from readings
- **Why:** Y200, Y218 (22) (stream identity is name plus wiring; asking by name returns all wirings), Y240 (channels are listed by kind, never guessed), Y237.
- **Shows:** `dmm.voltage` from examples/09 and `scope_step` from examples/08
- **Needs:** Data stores (`data/data-stores`)
- **Links:** Stream a signal (`tests/stream-a-signal`); Waveforms (`tests/waveforms`); Read channel data (`data/read-channel-data`); Recorded driver calls (`stations/recorded-calls`); Channel file (`reference/channels-schema`)
- **From:** `pub:concepts/data/three-verbs`, `pub:concepts/data/flight-streaming`, `draft:live-streams.md`
- **Note:** "Channel" also means an instrument input and a switch position; say which is meant.

#### Read channel data

`data/read-channel-data` · Guide

- **Answers:** How do I get a recorded signal back, or follow it live?
- **Sections:** Screen · History · Latest value · Live updates
- **Why:** point 18
- **Shows:** `channels.query`, `channels.latest`, `channels.live` on `dmm.voltage`
- **Needs:** Channels (`data/channels`)
- **Links:** Channels and files (`reference/python-channels-files`); Channels (`operator-ui/channels`)
- **From:** `pub:how-to/data/querying-channels`, `pub:how-to/data/choosing-a-channel-verb`, `draft:read-channel-data.md`

#### Files

`data/files` · Concept

- **Answers:** How are attached files stored and found again?
- **Owns:** file (artifact); `file://` links; file streams
- **Sections:** File · Stored forms · Links from readings · Growing files
- **Why:** no recorded reason: ask the owner
- **Shows:** the four files of examples/10
- **Needs:** Data stores (`data/data-stores`)
- **Links:** Attach a file (`tests/attach-a-file`); Files (`operator-ui/files`); File records (`reference/files-schema`)
- **From:** `pub:how-to/data/capture-an-artifact`, `draft:files-and-images.md`

#### Run configuration

`data/run-configuration` · Concept

- **Answers:** Which files and settings was this run made with?
- **Owns:** the configuration saved with each run (`run_config.json`): file sections, launch settings, overrides, phase; `config_hash`
- **Sections:** Saved configuration · Sections · Launch settings · Phase settings · Uses
- **Why:** phases-design rule 12 (all phase settings, defaults included, are saved so a rule turned on later can find earlier runs that broke it), rule 8; Y50 (no field for why a run is in `development`: the saved mocks, commit and run settings already say it). Why the manifest exists: no recorded reason: ask the owner
- **Shows:** the saved configuration of one production run, section by section
- **Needs:** Runs (`runs/runs`)
- **Links:** Traceability (`data/traceability`); Trace a limit (`limits/trace-a-limit`); Compare two runs (`analysis/compare-runs`); Run configuration file (`reference/run-config-file`)
- **From:** NEW
- **Note:** NEW. Answers "what was it tested with" (walk c).

#### Traceability

`data/traceability` · Concept

- **Answers:** What does a saved run say about the unit, the bench, the people and the code?
- **Owns:** what is saved for tracing: unit, part, station, fixture, instruments and calibration, operator, git commit, software environment, pin and characteristic per measurement
- **Sections:** Unit · Bench · Instruments · Operator · Code version · Environment · Measurement links
- **Why:** Y58, Y42/Y43 (one instrument entry per role), Y108/Y109 (source fields), policy `files_committed` (phases-design rules 3, 4). Environment and SBOM capture: no recorded reason: ask the owner
- **Shows:** one measurement row read left to right
- **Needs:** Data model (`data/data-model`)
- **Links:** Trace a unit (`data/trace-a-unit`); Run configuration (`data/run-configuration`); Calibration (`stations/calibration`); Policies (`profiles/policies`)
- **From:** `pub:how-to/execution/traceability`, `draft:traceability.md`

#### Trace a unit

`data/trace-a-unit` · Guide

- **Answers:** How do I show how a given unit was tested?
- **Sections:** Unit history · Run facts · Environment · Software list
- **Why:** see Traceability
- **Shows:** `testerkit show <run> --env`, the UUTs screen, `testerkit sbom <run>`
- **Needs:** Traceability (`data/traceability`)
- **Links:** UUTs (`operator-ui/uuts`); Find a run (`analysis/find-a-run`); Reports (`analysis/reports`)
- **From:** `pub:how-to/execution/traceability`, `draft:traceability.md`
- **Note:** Verify what `sbom` lists (the run's packages or the current ones) before writing.

#### Data directory

`data/data-directory` · Concept

- **Answers:** Where is my data, and how does TesterKit choose the folder?
- **Owns:** `data_dir`; the project folder and the shared folder; `TESTERKIT_HOME`; `--data-dir`
- **Sections:** Location · Choice order · Project data · Shared data · Folder layout
- **Why:** Y140 (every init tier writes `data_dir: data`; newcomers' practice runs would mix into the machine-wide store), Y141.
- **Shows:** the `testerkit: results -> ...` header line in a new project and after `data promote`
- **Needs:** Data stores (`data/data-stores`)
- **Links:** Manage data (`data/manage-data`); Projects (`configuration/projects`); Project file (`reference/project-file`)
- **From:** `pub:concepts/data/data-stores`, `draft:where-your-data-goes.md`, `draft:keep-move-and-clean-up-data.md`
- **Waits:** the owner's 2026-12-22 decision "shared store by default" changes this page when built

#### Manage data

`data/manage-data` · Guide

- **Answers:** How do I back up, move, merge or free space without losing results?
- **Sections:** Backup · Merge · Promotion · Pruning · Index rebuild
- **Why:** Y218 (179)/(186) (prune deletes an uploading bench's runs only when they were sent), Y218 (183).
- **Shows:** `testerkit data prune --older-than 90d --store runs --dry-run`, `data import`, `data promote`, `data reindex`
- **Needs:** Data directory (`data/data-directory`)
- **Links:** Background services (`data/background-services`); Upgrades (`deployment/upgrades`)
- **From:** `draft:keep-move-and-clean-up-data.md`
- **Note:** Copying during a run, disk use and a network drive are untested: test or leave out; owner question in docs-plan.

#### Storage settings

`data/storage-settings` · Concept

- **Answers:** Which storage settings can I change, and when would I?
- **Owns:** the `channels`, `files`, `session` and `stream` blocks of testerkit.yaml
- **Sections:** Channel settings · File settings · Session settings · Defaults
- **Why:** no recorded reason: ask the owner
- **Shows:** `channels: {display_max_points: ...}` and its effect on a chart
- **Needs:** Data directory (`data/data-directory`)
- **Links:** Project file (`reference/project-file`); Performance limits (`reference/performance-limits`)
- **From:** NEW

#### Time zones

`data/time-zones` · Concept

- **Answers:** In which time zone are results stored and shown?
- **Owns:** UTC storage; station `timezone`; station days; `--utc`
- **Sections:** Stored time · Shown time · Station days · Wrong clock
- **Why:** Project decision "UTC everywhere on disk and in contracts; humans see local time". Decision row: no recorded reason: ask the owner
- **Shows:** one run seen in `testerkit runs` and with `--utc`
- **Needs:** Data model (`data/data-model`)
- **Links:** Stations (`stations/stations`); Metrics (`analysis/metrics`)
- **From:** NEW
- **Note:** NEW.

#### Refused runs

`data/refused-runs` · Concept

- **Answers:** Why is a run file not in my lists, and how do I get it back?
- **Owns:** refused run files (older format, newer format, unreadable, not stored); "Try adding again"
- **Sections:** Refused run · Causes · Notice · Second attempt
- **Why:** Y157 (one notice for runs written by an older TesterKit), Y218 (165)/(168) (`runs add-again` shares one function with the button, HTTP and MCP).
- **Shows:** the Results notice and `testerkit runs add-again`
- **Needs:** Data stores (`data/data-stores`)
- **Links:** Upgrades (`deployment/upgrades`); Results (`operator-ui/results`)
- **From:** NEW
- **Note:** NEW. Not the same as a refused start (Runs).

#### Background services

`data/background-services` · Concept

- **Answers:** What are the TesterKit processes that keep running, and when do I touch them?
- **Owns:** `testerkit daemon status|stop|restart`
- **Sections:** Services · Start and stop · Status · Restart cases
- **Why:** no recorded reason: ask the owner
- **Shows:** `testerkit daemon status` after a run
- **Needs:** Data stores (`data/data-stores`)
- **Links:** Manage data (`data/manage-data`); Troubleshooting (`deployment/troubleshooting`)
- **From:** NEW
- **Note:** NEW. What the user sees and does; no internals.

### 13. Analysis

#### Analysis

`analysis/index` · Landing

- **Answers:** Which page answers my question about results?
- **Sections:** Questions · Pages
- **Why:** n/a
- **Links:** Find a run (`analysis/find-a-run`); Failed units (`analysis/failed-units`); Metrics (`analysis/metrics`); Run configuration (`data/run-configuration`); Compare two runs (`analysis/compare-runs`)
- **From:** NEW
- **Note:** Lists questions, each linked: why did this unit fail; what was it tested with; is the line healthy; what changed between two runs.

#### Find a run

`analysis/find-a-run` · Guide

- **Answers:** How do I find a run and read what happened in it?
- **Sections:** Search · Run summary · Steps · Measurements · Unfinished runs
- **Why:** Y234 (a run is named by any unique id prefix), Y235.
- **Shows:** `testerkit runs`, `testerkit show <id>`, the Results screen
- **Needs:** Runs (`runs/runs`)
- **Links:** Results (`operator-ui/results`); Run page (`operator-ui/run-page`); Refused runs (`data/refused-runs`); Failed units (`analysis/failed-units`)
- **From:** `pub:reference/operator-ui/results/list`, `pub:reference/operator-ui/results/detail`, `draft:find-and-read-a-run.md`

#### Failed units

`analysis/failed-units` · Guide

- **Answers:** A unit failed. What do I look at, and which result is final after a retest?
- **Sections:** Failed reading · Evidence · Unit history · Retest · Final result
- **Why:** Counting rules adopted 2026-12-22 (redesign log): an error or a stop never erases a failure.
- **Shows:** one board that fails `v_rail`, is retested and passes
- **Needs:** Find a run (`analysis/find-a-run`); Outcomes (`runs/outcomes`)
- **Links:** Diagnosis (`analysis/diagnosis`); Comparable results (`analysis/comparable-results`); Retest rate (`analysis/retest-rate`); UUTs (`operator-ui/uuts`); Run configuration (`data/run-configuration`); Traceability (`data/traceability`); Trace a limit (`limits/trace-a-limit`)
- **From:** `draft:when-a-unit-fails.md`
- **Waits:** metrics rules
- **Note:** There is no repair record in the product; say what exists.

#### Diagnosis

`analysis/diagnosis` · Concept

- **Answers:** What does TesterKit report about a failed reading?
- **Owns:** the diagnosis of a run (`testerkit_diagnose`, `GET /runs/{id}/diagnosis`)
- **Sections:** Diagnosis · Same reading elsewhere · Patterns · Report limits · Surfaces
- **Why:** no recorded reason: ask the owner
- **Shows:** the diagnosis of the failed `v_rail` reading from Failed units
- **Needs:** Failed units (`analysis/failed-units`)
- **Links:** Ask an agent about results (`ai-agents/ask-about-results`); Comparable results (`analysis/comparable-results`); MCP tools (`reference/mcp-tools`)
- **From:** `pub:how-to/data/mcp-debug-failures`
- **Note:** NEW as a concept. It has no command and no screen in main; say which surfaces have it. Tell the owner.

#### Comparable results

`analysis/comparable-results` · Concept

- **Answers:** When are two results the same measurement on the same unit under the same conditions?
- **Owns:** the identity of a unit, of a measurement and of a set of conditions in the data; what renaming does
- **Sections:** Same unit · Same measurement · Same conditions · Attempts and retests · Changed limits
- **Why:** Y66 (natural keys), Y58, Y108 (copied values are marked). Why a renamed step starts a new history: no recorded reason: ask the owner
- **Shows:** `v_rail` at 3.17 V and at 3.31 V an hour later, and the fields that say whether they compare
- **Needs:** Data model (`data/data-model`)
- **Links:** Explore measurements (`analysis/explore-measurements`); Yield (`analysis/yield`); Unit identity (`runs/unit-identity`); Retries (`tests/retries`)
- **From:** `draft:what-makes-results-comparable.md`
- **Note:** Rewrite the draft's opening scene as an example with values (point 16).

#### Explore measurements

`analysis/explore-measurements` · Guide

- **Answers:** How does one measurement vary across units, conditions and time?
- **Sections:** Selection · Conditions · Distribution · Trend · Raw values
- **Why:** Owner rule: parametric charts show raw points, never a summary in their place.
- **Shows:** `v_rail` over `vin` on the Measurements screen
- **Needs:** Comparable results (`analysis/comparable-results`)
- **Links:** Measurements (`operator-ui/measurements`); Process capability (`analysis/process-capability`); MCP tools (`reference/mcp-tools`)
- **From:** `pub:reference/operator-ui/measurements`, `draft:explore-measurements.md`

#### Metrics

`analysis/metrics` · Concept

- **Answers:** Which metrics does TesterKit compute, over which runs?
- **Owns:** the metric filters (phase, part, station, lot, profile, dates, period); which runs a metric counts; the unit of counting
- **Sections:** Metrics · Filters · Counted runs · Phases · Unit of counting · Surfaces
- **Why:** Y223 (yield, exports and the cloud all ask for the phase), Y211 (the station filter is `station_hostname`), counting rules adopted 2026-12-22 (a run counts only in the metrics it has something to say about; not built). Owner rule: formulas follow published standard practice.
- **Shows:** `testerkit metrics summary --test-phase production` on the tutorial runs
- **Needs:** Outcomes (`runs/outcomes`); Phases (`profiles/phases`)
- **Links:** Yield (`analysis/yield`); Defect rates (`analysis/defect-rates`); Pareto (`analysis/pareto`); Process capability (`analysis/process-capability`); Retest rate (`analysis/retest-rate`); Time loss (`analysis/time-loss`); Asset utilization (`analysis/asset-utilization`); Metric definitions (`reference/metric-definitions`)
- **From:** `pub:reference/operator-ui/metrics`, `draft:yield-and-metrics.md`
- **Waits:** metrics rules

#### Yield

`analysis/yield` · Concept

- **Answers:** What are first-pass yield, final yield and rolled throughput yield here?
- **Owns:** first-pass yield, final yield, rolled throughput yield, yield trend
- **Sections:** Definition · Counted runs · Example · Reading the number · Surfaces
- **Why:** Owner rule: metric formulas follow published standard practice; cite the standard on the page. Decision row for the formula: no recorded reason: ask the owner
- **Shows:** ten units, two retested, with each yield worked by hand
- **Needs:** Metrics (`analysis/metrics`)
- **Links:** Metric definitions (`reference/metric-definitions`); Metrics (`operator-ui/metrics`)
- **From:** `draft:yield-and-metrics.md`
- **Waits:** metrics rules

#### Defect rates

`analysis/defect-rates` · Concept

- **Answers:** What are DPMO and DPPM here?
- **Owns:** DPMO, DPPM
- **Sections:** Definition · Counted runs · Example · Reading the number · Surfaces
- **Why:** Owner rule: metric formulas follow published standard practice; cite the standard on the page. Decision row for the formula: no recorded reason: ask the owner
- **Shows:** the same ten units
- **Needs:** Metrics (`analysis/metrics`)
- **Links:** Metric definitions (`reference/metric-definitions`); Metrics (`operator-ui/metrics`)
- **From:** `draft:yield-and-metrics.md`
- **Waits:** metrics rules

#### Pareto

`analysis/pareto` · Concept

- **Answers:** Which steps or measurements fail most?
- **Owns:** failure Pareto by part, step and measurement
- **Sections:** Definition · Counted runs · Example · Reading the number · Surfaces
- **Why:** Owner rule: metric formulas follow published standard practice; cite the standard on the page. Decision row for the formula: no recorded reason: ask the owner
- **Shows:** `testerkit metrics pareto --group-by measurement`
- **Needs:** Metrics (`analysis/metrics`)
- **Links:** Metric definitions (`reference/metric-definitions`); Metrics (`operator-ui/metrics`)
- **From:** `draft:yield-and-metrics.md`
- **Waits:** metrics rules

#### Process capability

`analysis/process-capability` · Concept

- **Answers:** What are Ppk and Pp here, and when is there enough data?
- **Owns:** Ppk, Pp; minimum sample count
- **Sections:** Definition · Counted runs · Example · Reading the number · Surfaces
- **Why:** Owner rule: metric formulas follow published standard practice; cite the standard on the page. Decision row for the formula: no recorded reason: ask the owner
- **Shows:** `testerkit metrics ppk` on `v_rail`
- **Needs:** Metrics (`analysis/metrics`)
- **Links:** Metric definitions (`reference/metric-definitions`); Metrics (`operator-ui/metrics`)
- **From:** `draft:yield-and-metrics.md`
- **Waits:** metrics rules
- **Note:** The product computes Ppk, not Cpk; use the product's word.

#### Retest rate

`analysis/retest-rate` · Concept

- **Answers:** How often are units run again?
- **Owns:** retest rate
- **Sections:** Definition · Counted runs · Example · Reading the number · Surfaces
- **Why:** Owner rule: metric formulas follow published standard practice; cite the standard on the page. Decision row for the formula: no recorded reason: ask the owner
- **Shows:** `testerkit metrics retest`
- **Needs:** Metrics (`analysis/metrics`)
- **Links:** Retries (`tests/retries`); Comparable results (`analysis/comparable-results`); Metric definitions (`reference/metric-definitions`)
- **From:** `draft:yield-and-metrics.md`
- **Waits:** metrics rules

#### Time loss

`analysis/time-loss` · Concept

- **Answers:** How much test time went to failed and errored runs?
- **Owns:** time loss; run duration statistics
- **Sections:** Definition · Counted runs · Example · Reading the number · Surfaces
- **Why:** Owner rule: metric formulas follow published standard practice; cite the standard on the page. Decision row for the formula: no recorded reason: ask the owner
- **Shows:** `testerkit metrics time-loss`
- **Needs:** Metrics (`analysis/metrics`)
- **Links:** Metric definitions (`reference/metric-definitions`); Metrics (`operator-ui/metrics`)
- **From:** `draft:yield-and-metrics.md`
- **Waits:** metrics rules

#### Asset utilization

`analysis/asset-utilization` · Concept

- **Answers:** How much is each instrument used?
- **Owns:** instrument time connected
- **Sections:** Definition · Counted runs · Example · Reading the number · Surfaces
- **Why:** Owner rule: metric formulas follow published standard practice; cite the standard on the page. Decision row for the formula: no recorded reason: ask the owner
- **Shows:** the Assets tab of the Metrics screen
- **Needs:** Metrics (`analysis/metrics`)
- **Links:** Metric definitions (`reference/metric-definitions`); Metrics (`operator-ui/metrics`)
- **From:** `draft:yield-and-metrics.md`
- **Note:** Screen only in main; say so.

#### Check line health

`analysis/check-line-health` · Guide

- **Answers:** Is the line healthy today, and what should I look at first?
- **Sections:** Phase and dates · Yield · Top failures · Capability · Excluded runs
- **Why:** see Metrics
- **Shows:** the Metrics screen and the `testerkit metrics` commands on the same data
- **Needs:** Metrics (`analysis/metrics`)
- **Links:** Yield (`analysis/yield`); Pareto (`analysis/pareto`); Metrics (`operator-ui/metrics`)
- **From:** `pub:tutorial/10-live-monitoring`, `draft:yield-and-metrics.md`, `draft:learn/9-read-the-results.md`
- **Waits:** metrics rules

#### Compare two runs

`analysis/compare-runs` · Guide

- **Answers:** What changed between two runs?
- **Sections:** Run pages · Exports · Configuration difference · Measurement difference
- **Why:** point 18
- **Shows:** the draft's changed limit and crash cases
- **Needs:** Find a run (`analysis/find-a-run`)
- **Links:** Run configuration (`data/run-configuration`); Exports (`analysis/exports`)
- **From:** `pub:how-to/data/compare-runs`, `draft:compare-runs.md`

#### Flaky tests

`analysis/flaky-tests` · Guide

- **Answers:** Which tests pass only after a retry?
- **Sections:** Retried steps · Script · Reading the list
- **Why:** point 18 (the draft was rewritten on the Query API after the owner objected to SQL)
- **Shows:** the draft's script on runs with known causes
- **Needs:** Retries (`tests/retries`)
- **Links:** Retest rate (`analysis/retest-rate`); Query API (`reference/python-queries`)
- **From:** `pub:how-to/data/find-flaky-tests`, `draft:find-flaky-tests.md`

#### Reports

`analysis/reports` · Guide

- **Answers:** How do I produce a report of one run, with my own layout?
- **Sections:** Report · Formats · Own template · Printing
- **Why:** no recorded reason: ask the owner
- **Shows:** `testerkit show <id> -f html`, then a template in `reports/templates/`
- **Needs:** Find a run (`analysis/find-a-run`)
- **Links:** Exports (`analysis/exports`); Extension points (`integrations/extension-points`)
- **From:** `pub:how-to/data/export-results`, `draft:export-results.md`

#### Exports

`analysis/exports` · Guide

- **Answers:** How do I get a run out as CSV, JSON, STDF, HDF5, TDMS or MDF4?
- **Sections:** Export command · Format choice · Contents per format · Extras
- **Why:** no recorded reason: ask the owner
- **Shows:** `testerkit export <id> -f stdf`
- **Needs:** Find a run (`analysis/find-a-run`)
- **Links:** Export formats (`reference/export-formats`); External systems (`integrations/external-systems`)
- **From:** `pub:how-to/data/export-results`, `draft:export-results.md`

#### Query from Python

`analysis/query-from-python` · Guide

- **Answers:** How do I read runs, steps and measurements in my own script?
- **Sections:** Query classes · Runs · Measurements · Yield script
- **Why:** point 18; module docstring of `testerkit.queries` (the public read surface the screens use).
- **Shows:** examples/11-querying-data/scripts/analyze.py
- **Needs:** Data model (`data/data-model`)
- **Links:** Query API (`reference/python-queries`); Read events (`data/read-events`); Read channel data (`data/read-channel-data`)
- **From:** `pub:reference/data/query-api`

#### Reference units

`analysis/reference-units` · Guide

- **Answers:** Is it the board or my bench? How do I check the bench with a known unit?
- **Sections:** Held
- **Why:** no recorded reason: ask the owner
- **Shows:** none yet
- **From:** NEW
- **Waits:** golden units design (held; not written until then)
- **Note:** Listed so the gap is visible.

### 14. AI agents

#### AI agents

`ai-agents/index` · Concept

- **Answers:** What can an AI assistant do with TesterKit, and what does TesterKit not do?
- **Owns:** the agent surfaces as a group: MCP server, command line, shipped docs, Agent Skills; the rule that TesterKit never calls a model
- **Sections:** Surfaces · Reading · Acting · Limits on agents · Data sent out
- **Why:** CLAUDE.md philosophy 4 (AI-ready, not AI-dependent: tools and APIs for external agents; the platform does not call LLMs). Rule: every MCP tool has an HTTP equivalent (CLAUDE.md).
- **Shows:** one request to an assistant and the tool calls it makes
- **Links:** Connect an agent (`ai-agents/connect-an-agent`); MCP server (`ai-agents/mcp-server`); Skills (`ai-agents/skills`); Agent runs (`ai-agents/agent-runs`); Docs for agents (`ai-agents/docs-for-agents`)
- **From:** `pub:concepts/overview/ai-integration`, `pub:how-to/overview/mcp-integration`, `draft:ai-agents.md`

#### Connect an agent

`ai-agents/connect-an-agent` · Guide

- **Answers:** How do I set up Claude Code, Claude Desktop, Copilot, Cursor, Codex or Cline?
- **Sections:** Setup command · Written files · Check · Updates
- **Why:** no recorded reason: ask the owner
- **Shows:** `testerkit setup claude-code --print-only`
- **Needs:** AI agents (`ai-agents/index`)
- **Links:** Skills (`ai-agents/skills`); MCP server (`ai-agents/mcp-server`)
- **From:** `pub:how-to/overview/mcp-integration`, `draft:ai-agents.md`

#### MCP server

`ai-agents/mcp-server` · Concept

- **Answers:** What is the MCP server, and which tools does it offer?
- **Owns:** `testerkit mcp serve`; the tools as groups (project files, discovery and matching, runs and prompts, data and metrics)
- **Sections:** Server · Tool groups · HTTP parity · Approval
- **Why:** Y144 (one list, error, paging and filter convention for HTTP and MCP; owner: "API consistency is huge"), Y173, Y218 (24).
- **Shows:** `testerkit_runs` and `GET /runs` returning the same run
- **Needs:** AI agents (`ai-agents/index`)
- **Links:** MCP tools (`reference/mcp-tools`); HTTP API (`reference/http-api`)
- **From:** `pub:how-to/overview/mcp-integration`, `pub:concepts/overview/ai-integration`

#### Skills

`ai-agents/skills` · Concept

- **Answers:** What are the Agent Skills TesterKit ships, and what does each do?
- **Owns:** the shipped Agent Skills; the always-on project instructions
- **Sections:** Skill · Shipped skills · Installation · Updates
- **Why:** Y218 (145)/(146)/(150)/(156) (one datasheet-to-test workflow text; the two had drifted).
- **Shows:** the skill list written by `testerkit setup claude-code`
- **Needs:** AI agents (`ai-agents/index`)
- **Links:** Connect an agent (`ai-agents/connect-an-agent`); Datasheet to tests (`ai-agents/datasheet-to-tests`)
- **From:** `pub:reference/overview/skills`

#### Agent runs

`ai-agents/agent-runs` · Concept

- **Answers:** What happens when an assistant starts a run or answers a prompt?
- **Owns:** runs started by an agent; answers marked as the agent's
- **Sections:** Agent launch · Approval · Agent answers · Passed-on answers · Phase limits
- **Why:** Y218 (83), Y218 (86) (an assistant's own answer is marked as the agent's and accepted only in `development` or with mocks; one it passes on from a person is the operator's), Y204 (no hard-coded mocks for agent launches), Y218 (200).
- **Shows:** an assistant starting the tutorial sequence with mocks and answering `led`
- **Needs:** MCP server (`ai-agents/mcp-server`); Prompts (`tests/prompts`)
- **Links:** Automatic answers (`tests/automatic-answers`); Launch requests (`runs/launch-requests`); Phases (`profiles/phases`)
- **From:** `draft:ai-agents.md`

#### Ask an agent about results

`ai-agents/ask-about-results` · Guide

- **Answers:** How do I have an assistant find runs, explain a failure or compute yield?
- **Sections:** Run search · Failure · Measurement history · Metrics
- **Why:** see MCP server, Diagnosis
- **Shows:** three requests and the tools each uses
- **Needs:** Connect an agent (`ai-agents/connect-an-agent`)
- **Links:** Diagnosis (`analysis/diagnosis`); Metrics (`analysis/metrics`); MCP tools (`reference/mcp-tools`)
- **From:** `pub:how-to/data/mcp-query-runs`, `pub:how-to/data/mcp-debug-failures`, `draft:ask-an-agent-about-results.md`

#### Datasheet to tests

`ai-agents/datasheet-to-tests` · Guide

- **Answers:** How do I have an assistant turn a datasheet into a part, a definition and tests?
- **Sections:** Inputs · Stages · Stopping points · Review
- **Why:** Y218 (145)/(146)/(150)/(156) (a ladder the user stops on).
- **Shows:** the tutorial board's datasheet through the `testerkit-datasheets` skill
- **Needs:** Skills (`ai-agents/skills`); Parts (`parts/parts`)
- **Links:** Describe a part (`parts/describe-a-part`); Write a definition (`stations/write-a-definition`)
- **From:** `pub:how-to/instruments/datasheet-to-test`
- **Waits:** part shape

#### Docs for agents

`ai-agents/docs-for-agents` · Concept

- **Answers:** How does an assistant read these docs?
- **Owns:** `testerkit docs list`, `testerkit docs show`; the docs shipped in the package
- **Sections:** Shipped docs · Commands · Page addresses
- **Why:** Y218 (153)/(157) (the project tool gains docs read). Skills point at the shipped docs instead of carrying a copy (skills/README.md).
- **Shows:** `testerkit docs show sequences/timeouts`
- **Links:** Skills (`ai-agents/skills`); Command line (`reference/cli`)
- **From:** NEW
- **Note:** NEW. Depends on the page addresses of this structure (owner question 1).

### 15. Integrations

#### Integrations

`integrations/index` · Landing

- **Answers:** Which page covers the tool I want to connect?
- **Sections:** Pages
- **Why:** n/a
- **Links:** Results client (`integrations/results-client`); VS Code (`integrations/vs-code`); Grafana (`integrations/grafana`)
- **From:** `pub:integration/index`, `pub:integration/runtime/index`, `pub:integration/data/index`

#### Results client

`integrations/results-client` · Concept

- **Answers:** How do results from LabVIEW, TestStand or my own scripts get into TesterKit?
- **Owns:** `TesterKitClient`; a run built step by step by another program
- **Sections:** Results client · Run builder · Saved on finish · Phase label · Client limits
- **Why:** Y205 (the results client only labels a run with its phase; nothing is enforced, because the steps already happened somewhere else). CLAUDE.md: catch-all results API for any source.
- **Shows:** examples/11-querying-data/scripts/seed_runs.py
- **Needs:** Data model (`data/data-model`)
- **Links:** Record runs from another tool (`integrations/record-external-runs`); Results client (`reference/python-client`); Phases (`profiles/phases`)
- **From:** `pub:integration/data/results-api`, `pub:reference/runtime/client`, `draft:results-from-other-tools.md`

#### Record runs from another tool

`integrations/record-external-runs` · Guide

- **Answers:** How do I write a run from a script, without losing it on a crash?
- **Sections:** Run · Steps and measurements · Finish and abort · Other languages
- **Why:** see Results client
- **Shows:** a 20-line script that records one run
- **Needs:** Results client (`integrations/results-client`)
- **Links:** Find a run (`analysis/find-a-run`)
- **From:** `pub:integration/data/results-api`, `draft:results-from-other-tools.md`
- **Note:** There is no HTTP route that receives a result; say what exists.

#### Test harness

`integrations/test-harness` · Guide

- **Answers:** How do I use TesterKit's measuring and saving from a runner that is not pytest?
- **Sections:** Harness · Vectors · Measurements · Saved run
- **Why:** no recorded reason: ask the owner
- **Shows:** the smallest harness loop
- **Needs:** Results client (`integrations/results-client`)
- **Links:** Test harness (`reference/python-harness`)
- **From:** `pub:integration/runtime/harness`, `draft:your-own-test-runner.md`

#### VS Code

`integrations/vs-code` · Guide

- **Answers:** How do tests, sequence steps and TesterKit files behave in VS Code?
- **Sections:** Test Explorer · Sequence steps · Retried tests · File completion · Debugger
- **Why:** Y221 (VS Code is told a test's final attempt), Y137/Y219 (editors pass paths), Y254.
- **Shows:** the tutorial project opened in VS Code
- **Links:** Debug a test (`tests/debug-a-test`); Editor support (`configuration/editor-support`); Step selection (`sequences/step-selection`)
- **From:** NEW
- **Note:** NEW.

#### Grafana

`integrations/grafana` · Guide

- **Answers:** How do I show TesterKit data on Grafana dashboards?
- **Sections:** Data server · Setup · Shipped dashboards · Export
- **Why:** no recorded reason: ask the owner
- **Shows:** `testerkit grafana setup`, `testerkit grafana serve`
- **Links:** Metrics (`analysis/metrics`); Network access (`deployment/network-access`)
- **From:** `pub:integration/data/grafana`, `pub:how-to/data/grafana-dashboards`, `draft:grafana.md`
- **Note:** No hand-written queries on TesterKit data (point 18). Who can reach the data server: see Network access.

#### Data warehouse

`integrations/data-warehouse` · Guide

- **Answers:** How do I load my run files into a warehouse or a lakehouse?
- **Sections:** Run files · File layout · Load · Schema versions
- **Why:** point 18 (the file format stays documented; local files belong to their owners)
- **Shows:** loading one day of run files
- **Links:** Run file (`reference/run-file`); Data stores (`data/data-stores`)
- **From:** `pub:integration/data/lakehouse-import`, `draft:data-warehouse.md`
- **Note:** Describe the files and how to load them; no queries that ask TesterKit questions.

#### External systems

`integrations/external-systems` · Guide

- **Answers:** How do I send results to an MES, a database or a log system?
- **Sections:** After each run · Script · Exports · Logging
- **Why:** no recorded reason: ask the owner
- **Shows:** a script that reads finished runs through the Query API and posts them
- **Links:** Query from Python (`analysis/query-from-python`); Exports (`analysis/exports`)
- **From:** `pub:integration/data/logging`, `draft:logs-and-external-storage.md`

#### Extension points

`integrations/extension-points` · Concept

- **Answers:** Where can I plug my own code into TesterKit?
- **Owns:** discovery plugins, driver-library observers, `testerkit_serialize`, report templates, project UI pages
- **Sections:** Discovery plugins · Driver libraries · Stored objects · Report templates · UI pages
- **Why:** Y133 (discovery plugins subclass `InstrumentDiscovery` or `FixtureDiscovery`), Y135, Y258.
- **Shows:** a discovery plugin registered by entry point
- **Links:** Find instruments (`stations/find-instruments`); Recorded driver calls (`stations/recorded-calls`); Reports (`analysis/reports`); Custom pages (`operator-ui/custom-pages`)
- **From:** `pub:integration/runtime/instruments`
- **Note:** NEW.

#### TesterKit server

`integrations/server` · Guide

- **Answers:** How do I send this bench's data to a TesterKit server?
- **Sections:** Held
- **Why:** Y218 (129)
- **Shows:** none yet
- **From:** NEW
- **Waits:** server release (held; owner question 7). `testerkit connect`, `testerkit forward` and `server.url` exist in main and have no page until then.

### 16. Configuration

#### Configuration

`configuration/index` · Landing

- **Answers:** How do the files fit together?
- **Sections:** File kinds · Pages
- **Why:** n/a
- **Links:** Projects (`configuration/projects`); Setting precedence (`configuration/setting-precedence`); Validation (`configuration/validation`)
- **From:** `pub:concepts/configuration/index`, `draft:parts-stations-and-fixtures.md`
- **Note:** One diagram of the file kinds with an example name in every box.

#### Projects

`configuration/projects` · Concept

- **Answers:** What is a TesterKit project, and what does testerkit.yaml hold?
- **Owns:** project; `testerkit.yaml`; `name`; the folder convention; the `default_*` keys as a group
- **Sections:** Project · Project file · Folders · Defaults · Several products
- **Why:** Y93 (rules for the whole project live once, in testerkit.yaml), Y64 (the file name is the id; duplicates are a load error), Y10 (behaviour-changing information lives in file content, not in file or folder names).
- **Shows:** the tree and testerkit.yaml of examples/07-profiles
- **Links:** Start a project (`get-started/start-a-project`); Run selection (`runs/run-selection`); Data directory (`data/data-directory`); Project file (`reference/project-file`)
- **From:** `pub:reference/configuration`, `draft:choose-your-starting-point.md`, `draft:several-products-on-one-bench.md`

#### Settings on a test

`configuration/settings-on-a-test` · Concept

- **Answers:** How can a setting sit on the test in code and later move to a file?
- **Owns:** the `testerkit_*` markers as the code form of step settings
- **Sections:** Marker form · File form · Same words · Migration
- **Why:** examples/03 README ("markers can move from decorator to sequence to profile without touching the test function"). Owner rule: anything a marker can express can be written in configuration.
- **Shows:** `testerkit_limits` in examples/03 and the same limit as a step field in 04
- **Needs:** pytest basics (`get-started/pytest-basics`)
- **Links:** Setting precedence (`configuration/setting-precedence`); pytest markers (`reference/pytest-markers`); Steps (`sequences/steps`)
- **From:** `pub:reference/pytest/markers`

#### Setting precedence

`configuration/setting-precedence` · Concept

- **Answers:** When a setting is written in several places, which one applies?
- **Owns:** the order code, sequence, calling step, step, profile, command line; whole-entry replacement; `null` removal
- **Sections:** Order · Equivalent settings · Named entries · Removal · Inspection
- **Why:** Y79, Y218 (76), Y218 (94) (owner: "the profile WINS for EQUIVALENT SETTING. Not magic"); Y79 (half of an old limit joined to half of a new one is a limit nobody wrote); Y74, Y94.
- **Shows:** one limit written in the marker, the sequence and the profile; the value that applies under each
- **Needs:** Steps (`sequences/steps`); Profiles (`profiles/profiles`)
- **Links:** Trace a limit (`limits/trace-a-limit`); Base definitions (`configuration/base-definitions`); Sequences (`operator-ui/sequences`)
- **From:** `pub:concepts/execution/sequences`, `pub:reference/pytest/markers`, `draft:where-a-setting-comes-from.md`
- **Note:** Y218 (191) asks for one page that owns this rule; this is it. Every other page links here.

#### Base definitions

`configuration/base-definitions` · Concept

- **Answers:** How does one file build on another?
- **Owns:** `base:` on stations, fixtures, instrument definitions and parts
- **Sections:** Base · Merge rule · Removal · Templates · Inspection
- **Why:** Y56 (owner: "Not just for stations for everything"), Y63/Y167 (`base:` links designs only), Y78 (keyed maps merge by name, an entry is replaced whole, `null` removes), Y171 (`base:` works only within the project).
- **Shows:** `bench_dmm` building on `generic_dmm`; `testerkit instrument show bench_dmm`
- **Needs:** Projects (`configuration/projects`)
- **Links:** Stations (`stations/stations`); Instrument definitions (`stations/instrument-definitions`); Setting precedence (`configuration/setting-precedence`)
- **From:** NEW

#### Validation

`configuration/validation` · Concept

- **Answers:** When and how does TesterKit tell me a file is wrong?
- **Owns:** `testerkit validate`; load-time errors; the problem format (file, line, field, problem, fix); retired keys
- **Sections:** Checks at load · Validate command · Problem format · Retired keys · Hardware checks
- **Why:** Y215 (never an OK for a file nothing checked), Y126 (validate = files are correct; check = hardware matches files), Y71 (old keys fail at load, naming the replacement), Y143 (broken files are listed with their problem). Owner rule (redesign log): "the earlier you can report errors the better".
- **Shows:** a sequence with `min:` instead of `low:` and the message that names the right word
- **Needs:** Projects (`configuration/projects`)
- **Links:** Editor support (`configuration/editor-support`); Set up a station (`stations/set-up-a-station`); Command line (`reference/cli`)
- **From:** `pub:reference/cli`, `draft:when-something-goes-wrong.md`

#### Editor support

`configuration/editor-support` · Guide

- **Answers:** How do I get completion and error marks for TesterKit files in my editor?
- **Sections:** Schemas · VS Code · After an upgrade
- **Why:** no recorded reason: ask the owner
- **Shows:** `testerkit schema export`, `testerkit schema refresh`
- **Needs:** Projects (`configuration/projects`)
- **Links:** VS Code (`integrations/vs-code`); Validation (`configuration/validation`)
- **From:** NEW

### 17. Reference

#### Reference

`reference/index` · Landing

- **Answers:** Where is the exact name I need?
- **Sections:** Command line · Files · pytest · Python · HTTP and MCP · Stored data · Lists
- **Why:** n/a
- **From:** `pub:reference/index`, `pub:reference/overview/index`, `pub:reference/pytest/index`, `pub:reference/data/index`, `pub:reference/runtime/index`, `pub:reference/instruments/index`

#### Command line

`reference/cli` · Reference

- **Answers:** What does this `testerkit` command take?
- **Owns:** every `testerkit` command and option
- **Sections:** Project · Definitions · Runs · Data · Metrics · Servers · AI setup
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/cli`. Keep (generated); regroup by task
- **Note:** Generated between markers; never hand-edit. Product issues to fix first: `setup show` lists old tool names; `mcp serve --transport sse` is offered and refused.

#### pytest options

`reference/pytest-options` · Reference

- **Answers:** Which options does TesterKit add to `pytest`?
- **Owns:** every option the plugin adds, with its environment variable; the session header lines
- **Sections:** Unit · Station and fixture · Sequence and profile · Phase · Mocks and prompts · Data · Session header
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **Links:** Run a test (`runs/run-a-test`)
- **From:** `pub:reference/overview/pytest-native`. Keep (generated)

#### pytest fixtures

`reference/pytest-fixtures` · Reference

- **Answers:** Which fixtures does TesterKit provide, and what does each return?
- **Owns:** every provided fixture
- **Sections:** Recording · Instruments · Unit and part · Wiring · Run information · Prompts
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **Links:** Tests (`tests/tests`)
- **From:** `pub:reference/pytest/fixtures`

#### pytest markers

`reference/pytest-markers` · Reference

- **Answers:** What does each `testerkit_*` marker take?
- **Owns:** every marker and its arguments
- **Sections:** Markers · Arguments · File equivalents
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **Links:** Settings on a test (`configuration/settings-on-a-test`)
- **From:** `pub:reference/pytest/markers`

#### Environment variables

`reference/environment-variables` · Reference

- **Answers:** Which environment variables does TesterKit read?
- **Owns:** user-facing `TESTERKIT_*` variables
- **Sections:** Run settings · Unit identity · Data location · Tuning
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** NEW
- **Note:** NEW. User-facing variables only; variables TesterKit sets for its own processes stay out.

#### Project file

`reference/project-file` · Reference

- **Answers:** What does each key of testerkit.yaml do?
- **Owns:** every key of testerkit.yaml
- **Sections:** Identity · Defaults · Phases · Required inputs · Names and units · Storage · Sites
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/configuration`. Split the generated page by file kind (generator change)

#### Sequence file

`reference/sequence-file` · Reference

- **Answers:** What does each key of a sequence and a step do?
- **Owns:** every key of `sequences/*.yaml`
- **Sections:** Sequence keys · Step kinds · Step keys · Prompt keys · Sweep entries
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/configuration`. Split the generated page
- **Waits:** Y259 (#220)

#### Profile file

`reference/profile-file` · Reference

- **Answers:** What does each key of a profile do?
- **Owns:** every key of `profiles/*.yaml`
- **Sections:** Profile keys · Step overrides
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/configuration`. Split the generated page

#### Part file

`reference/part-file` · Reference

- **Answers:** What does each key of a part do?
- **Owns:** every key of `parts/*.yaml`
- **Sections:** Part keys · Pins · Signal groups · Characteristics · Bands
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/configuration`, `pub:reference/instruments/schema`. Split the generated page
- **Waits:** part shape

#### Station file

`reference/station-file` · Reference

- **Answers:** What does each key of a station and an instrument entry do?
- **Owns:** every key of `stations/*.yaml`
- **Sections:** Station keys · Instrument keys
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/configuration`. Split the generated page

#### Fixture file

`reference/fixture-file` · Reference

- **Answers:** What does each key of a fixture do?
- **Owns:** every key of `fixtures/*.yaml`
- **Sections:** Fixture keys · Connections · Routes · Sites
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/configuration`. Split the generated page

#### Instrument definition file

`reference/instrument-file` · Reference

- **Answers:** What does each key of an instrument definition do?
- **Owns:** every key of `instruments/*.yaml`
- **Sections:** Definition keys · Channels · Capabilities · Ranges and accuracy · Bands
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/instruments/schema`. Keep, trim to lookup

#### Capability examples

`reference/capability-cookbook` · Reference

- **Answers:** How is this kind of datasheet line written as a capability?
- **Owns:** worked capability entries by instrument type
- **Sections:** Meters · Supplies and loads · Sources · Scopes and digitizers · RF
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/instruments/cookbook`. Keep, trim

#### Asset file

`reference/asset-file` · Reference

- **Answers:** What does each key of an asset do?
- **Owns:** every key of `assets/*.yaml`
- **Sections:** Instrument asset · Station asset · Fixture asset
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/configuration`. Split the generated page

#### Limit fields

`reference/limit-fields` · Reference

- **Answers:** What does each key of a limit do?
- **Owns:** every key of a limit entry, in a file, a marker and `verify`
- **Sections:** Bounds · Tolerance · Bands · Spec link · Function
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/configuration`, `pub:how-to/execution/limits`. Split the generated page

#### Units

`reference/units` · Reference

- **Answers:** Which unit symbols and quantities ship with TesterKit?
- **Owns:** the shipped units table
- **Sections:** Quantities · Units · Prefixes
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/configuration`. Keep (generated table), own page

#### Value lists

`reference/value-lists` · Reference

- **Answers:** Which values may this field take?
- **Owns:** measurement functions, instrument types, directions, comparators, terminals, connectors, ground topologies, match depths
- **Sections:** Functions · Instrument types · Directions · Comparators · Terminals · Connectors
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/instruments/schema`, `pub:reference/data/models`
- **Note:** Generate from the code's enums.

#### Recording functions

`reference/python-verbs` · Reference

- **Answers:** What are the signatures of `verify`, `measure`, `observe` and `stream`?
- **Owns:** the four functions, as fixtures and as imports
- **Sections:** verify · measure · observe · stream
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **Links:** Measurements (`tests/measurements`)
- **From:** `pub:reference/pytest/fixtures`

#### Context

`reference/python-context` · Reference

- **Answers:** Which attributes and methods does `context` have?
- **Owns:** every public member of `context`
- **Sections:** Recording · Reading · Change detection · Run information
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/pytest/fixtures`, `pub:how-to/execution/test-context`

#### Types

`reference/python-types` · Reference

- **Answers:** What are `Limit`, `Waveform`, `XYData`, `Outcome`, `Mock` and the sweep generators?
- **Owns:** the public types and helpers of the `testerkit` package
- **Sections:** Limit · Waveform · XYData · Outcome · Mock · Generators
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/data/models`

#### Channels and files

`reference/python-channels-files` · Reference

- **Answers:** What do `testerkit.channels` and `testerkit.files` offer?
- **Owns:** every public function of both modules
- **Sections:** Channel writes · Channel reads · File writes
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/data/outputs`

#### connect

`reference/python-connect` · Reference

- **Answers:** What does `testerkit.connect()` return, and what can it do?
- **Owns:** `connect()` and the station connection
- **Sections:** connect · Instruments · Reservation · Recording · Events
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/runtime/connect`

#### Results client

`reference/python-client` · Reference

- **Answers:** What are the methods of `TesterKitClient` and its builders?
- **Owns:** `TesterKitClient`, run, step and vector builders
- **Sections:** Client · Run builder · Step builder · Vector builder
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/runtime/client`

#### Query API

`reference/python-queries` · Reference

- **Answers:** Which query classes and methods are there?
- **Owns:** `testerkit.queries`
- **Sections:** Runs · Steps · Measurements · Events · Field references
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/data/query-api`. Keep (generated)

#### Test harness

`reference/python-harness` · Reference

- **Answers:** What does `TestHarness` offer?
- **Owns:** `TestHarness`
- **Sections:** Harness · Vector loop · Measurements
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:integration/runtime/harness`

#### HTTP API

`reference/http-api` · Reference

- **Answers:** Which routes are there, and what does each take and return?
- **Owns:** every HTTP route; the launch request; the error format; paging
- **Sections:** Conventions · Definitions · Runs · Prompts · Data · Metrics · Errors
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **Links:** Launch requests (`runs/launch-requests`)
- **From:** `pub:reference/runtime/api`. Keep (generated)
- **Note:** Conventions: Y144, Y213, Y218 (182).

#### MCP tools

`reference/mcp-tools` · Reference

- **Answers:** Which tools does the MCP server offer, and what does each take?
- **Owns:** every MCP tool and prompt
- **Sections:** Project · Discovery and matching · Runs and prompts · Data · Metrics · Measurement history
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/runtime/api`, `pub:reference/overview/skills`
- **Note:** NEW as its own page; generate from the server.

#### Run file

`reference/run-file` · Reference

- **Answers:** What is in a saved run file?
- **Owns:** the Parquet run file: rows and columns; reading it yourself
- **Sections:** File name · Row kinds · Run columns · Step columns · Measurement columns · Nested values · Reading the file
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **Links:** Data model (`data/data-model`)
- **From:** `pub:reference/data/parquet-schema`
- **Note:** The format stays documented; show opening it with a Parquet library, no SQL against TesterKit's store (point 18).

#### Events

`reference/event-types` · Reference

- **Answers:** Which events are there, and what does each carry?
- **Owns:** every event type; the event file
- **Sections:** Common fields · Session and run · Steps and measurements · Instruments · Channels and files · Prompts · Event file
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/data/event-types`, `pub:reference/data/events-schema`. Keep (generated), merge the two

#### Channel file

`reference/channels-schema` · Reference

- **Answers:** What is in a channel file?
- **Owns:** the channel file layout
- **Sections:** File name · Columns · Kinds
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/data/channels-schema`

#### File records

`reference/files-schema` · Reference

- **Answers:** What is saved beside each attached file?
- **Owns:** the file store layout and the record beside each file
- **Sections:** Folder layout · Record fields
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/data/files-schema`

#### Run configuration file

`reference/run-config-file` · Reference

- **Answers:** What is in the configuration saved with a run?
- **Owns:** `run_config.json`
- **Sections:** Sections · Launch settings · Overrides · Phase
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **Links:** Run configuration (`data/run-configuration`)
- **From:** NEW
- **Note:** NEW.

#### Data models

`reference/data-models` · Reference

- **Answers:** What are the fields of the objects the API returns?
- **Owns:** the generated model reference
- **Sections:** Run · Step · Measurement · Instrument record
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/data/models`. Keep (generated)

#### Export formats

`reference/export-formats` · Reference

- **Answers:** What does each export format hold, and what does it leave out?
- **Owns:** csv, json, stdf, hdf5, tdms, mdf4; report formats html, pdf, json, csv
- **Sections:** Formats · Contents · Omissions · Extras
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:how-to/data/export-results`
- **Note:** NEW.

#### Metric definitions

`reference/metric-definitions` · Reference

- **Answers:** What is the exact formula of each metric?
- **Owns:** the formula, the counted runs and the grouping of each metric
- **Sections:** Yield · Defect rates · Pareto · Capability · Retest · Time
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/operator-ui/metrics`
- **Waits:** metrics rules
- **Note:** NEW. Each formula with the standard it follows.

#### Driver libraries

`reference/driver-libraries` · Reference

- **Answers:** Which driver libraries does TesterKit recognise, and what is recorded from each?
- **Owns:** the recognised driver libraries
- **Sections:** Libraries · Recorded calls · Fallback
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:integration/runtime/instruments`
- **Note:** NEW.

#### Performance limits

`reference/performance-limits` · Reference

- **Answers:** How much data and how fast?
- **Owns:** measured limits of the stores
- **Sections:** Runs · Events · Channels · Files
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/data/performance-limits`

#### Replication

`reference/replication` · Reference

- **Answers:** How do data files reach a server?
- **Owns:** the forwarding format
- **Sections:** Held
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `pub:reference/data/replication`
- **Waits:** server release (owner question 7); the published page stays as it is until then

#### Glossary

`reference/glossary` · Reference

- **Answers:** What does this word mean here?
- **Owns:** no concept; every entry is one sentence and a link to the home page
- **Sections:** Words
- **Why:** n/a (lookup); each entry links to its concept page, where the reason is
- **From:** `draft:glossary.md`
- **Note:** Includes the words that mean two things: fixture, session, channel, conditions, sequence.

## 5. Coverage matrix

Every item of the inventory and its home. "Home" is the page that explains it; "Lookup" is the reference page that lists it. An item marked "held" has a home that is not written yet (section 7).

### testerkit.yaml

| Item | Home | Lookup |
|---|---|---|
| `name`; the folder convention | Projects `configuration/projects` | Project file `reference/project-file` |
| `data_dir` | Data directory `data/data-directory` | Project file `reference/project-file` |
| `default_station`, `default_fixture`, `default_sequence`, `default_profile` | Run selection `runs/run-selection` | Project file `reference/project-file` |
| `mock_instruments` | Mocks `stations/mocks` | Project file `reference/project-file` |
| `phases.<name>` and each policy key | Policies `profiles/policies` | Project file `reference/project-file` |
| `required_inputs.<key>` (message, type, choices, limit) | Required inputs `runs/required-inputs` | Project file `reference/project-file` |
| `multi_site.child_grace_seconds` | Sites `fixtures/sites` | Project file `reference/project-file` |
| `dimensions` | Condition names `limits/condition-names` | Project file `reference/project-file` |
| `units` | Units `limits/units` | Units `reference/units` |
| `channels`, `files`, `session`, `stream` blocks | Storage settings `data/storage-settings` | Project file `reference/project-file` |
| `server.url` | TesterKit server `integrations/server` (held) | Project file `reference/project-file` |
| `profiles` (filled from the folder) | Profiles `profiles/profiles` | Project file `reference/project-file` |

### Sequence file

| Item | Home | Lookup |
|---|---|---|
| file in `sequences/`, id from the file name, `description` | Sequences `sequences/sequences` | Sequence file `reference/sequence-file` |
| `setup`, `steps`/`main`, `cleanup` | Setup and cleanup `sequences/setup-and-cleanup` | Sequence file `reference/sequence-file` |
| step `name`, `test`, `description` | Steps `sequences/steps` | Sequence file `reference/sequence-file` |
| `action` | Actions `sequences/actions` | Sequence file `reference/sequence-file` |
| `sequence` (call step) | Called sequences `sequences/called-sequences` | Sequence file `reference/sequence-file` |
| `prompt` step, `prompts`, prompt `message`, `prompt_type`, `choices`, `unit`, `limit`, prompt `timeout_seconds`, `level` | Prompts `tests/prompts` | Sequence file `reference/sequence-file` |
| `auto_answers`, `auto_answer` | Automatic answers `tests/automatic-answers` | Sequence file `reference/sequence-file` |
| `params`, `{param: name}` | Parameters `sequences/parameters` | Sequence file `reference/sequence-file` |
| `sweeps`, `linear`, `logarithmic`, `repeat` | Sweeps `tests/sweeps` | Sequence file `reference/sequence-file` |
| `limits` | Limits `limits/limits` | Limit fields `reference/limit-fields` |
| `retry` (`max_retries`, `delay`, `when`) | Retries `tests/retries` | Sequence file `reference/sequence-file` |
| `mocks` (`target` and patch values) | Mocks `stations/mocks` | Sequence file `reference/sequence-file` |
| `marks` | Marks `sequences/marks` | Sequence file `reference/sequence-file` |
| `requires` | Dependencies `sequences/dependencies` | Sequence file `reference/sequence-file` |
| `skip` | Skips `sequences/skips` | Sequence file `reference/sequence-file` |
| `on_fail`, `on_error` | Failures and errors `sequences/failures-and-errors` | Sequence file `reference/sequence-file` |
| `timeout_seconds` on a step or a sequence | Timeouts `sequences/timeouts` | Sequence file `reference/sequence-file` |
| `roles` | Roles `stations/roles` | Sequence file `reference/sequence-file` |
| `reserve` | Reservation `stations/reservation` | Sequence file `reference/sequence-file` |
| `characteristics` on a step | Characteristics `parts/characteristics` | Sequence file `reference/sequence-file` |
| `connections` on a step | Connections `fixtures/connections` | Sequence file `reference/sequence-file` |

### Limit entry

| Item | Home | Lookup |
|---|---|---|
| `low`, `high`, `unit`; a `null` limit | Limits `limits/limits` | Limit fields `reference/limit-fields` |
| `comparator` | Comparators `limits/comparators` | Limit fields `reference/limit-fields` |
| `nominal`, `tolerance_pct`, `tolerance_abs` | Tolerances `limits/tolerances` | Limit fields `reference/limit-fields` |
| `guardband_pct` | Guardbands `limits/guardbands` | Limit fields `reference/limit-fields` |
| `bands`, `when` | Bands `limits/bands` | Limit fields `reference/limit-fields` |
| `characteristic`, `spec_ref` | Spec limits `limits/spec-limits` | Limit fields `reference/limit-fields` |
| `callable` | Limit functions `limits/limit-functions` | Limit fields `reference/limit-fields` |

### Profile file

| Item | Home | Lookup |
|---|---|---|
| file in `profiles/`, `description`, `sequence`, `steps`, `stations`, `fixture`, `params` | Profiles `profiles/profiles` | Profile file `reference/profile-file` |
| `test_phase` | Phases `profiles/phases` | Profile file `reference/profile-file` |
| `roles` | Roles `stations/roles` | Profile file `reference/profile-file` |
| `mock_instruments` | Mocks `stations/mocks` | Profile file `reference/profile-file` |
| `auto_confirm` | Automatic answers `tests/automatic-answers` | Profile file `reference/profile-file` |
| `on_fail`, `on_error` | Failures and errors `sequences/failures-and-errors` | Profile file `reference/profile-file` |
| `timeout_seconds` | Timeouts `sequences/timeouts` | Profile file `reference/profile-file` |
| step override keys, `skip: false`, `name: null` | Setting precedence `configuration/setting-precedence` | Profile file `reference/profile-file` |

### Part file

| Item | Home | Lookup |
|---|---|---|
| file in `parts/`, `name`, `part_number`, `revision`, `description`, `datasheet`, `schematic` | Parts `parts/parts` | Part file `reference/part-file` |
| `base` | Base definitions `configuration/base-definitions` | Part file `reference/part-file` |
| `driver` | UUT drivers `parts/uut-drivers` | Part file `reference/part-file` |
| `pins` (`designator`, `net`, `type`, `description`) | Pins `parts/pins` | Part file `reference/part-file` |
| `signal_groups` (`protocol`, `signals`, `parameters`) | Signal groups `parts/signal-groups` | Part file `reference/part-file` |
| `characteristics` (`function`, `direction`, `signals`, `conditions`, `controls`, `attributes`, `unit`, `bands`, `pin`, `pins`, `net`, `signal_group`, `datasheet_ref`, `qualifier`) | Characteristics `parts/characteristics` | Part file `reference/part-file` |

### Station file

| Item | Home | Lookup |
|---|---|---|
| file in `stations/`, `name`, `hostname`, `location`, `timezone`, `manufacturer`, `model`, `revision`, `description` | Stations `stations/stations` | Station file `reference/station-file` |
| `base` | Base definitions `configuration/base-definitions` | Station file `reference/station-file` |
| `instruments.<role>` | Instruments `stations/instruments` | Station file `reference/station-file` |
| role name | Roles `stations/roles` | Station file `reference/station-file` |
| `driver` | Drivers `stations/drivers` | Station file `reference/station-file` |
| `resource_name` | Addresses `stations/addresses` | Station file `reference/station-file` |
| `definition`, `type` | Instrument definitions `stations/instrument-definitions` | Station file `reference/station-file` |
| `serial_number` on a role | Identity checks `stations/identity-checks` | Station file `reference/station-file` |
| `mock`, `mock_config` | Mocks `stations/mocks` | Station file `reference/station-file` |

### Fixture file

| Item | Home | Lookup |
|---|---|---|
| file in `fixtures/`, `name`, `parts`, `stations`, `serialized`, `manufacturer`, `model`, `revision`, `driver`, `resource_name`, `instruments`, `uut_resource_name`, `description` | Fixtures `fixtures/fixtures` | Fixture file `reference/fixture-file` |
| `connections` (`instrument_role`, `instrument_channel`, `instrument_terminal`, `uut_pin`, `net`, `function`, `description`) | Connections `fixtures/connections` | Fixture file `reference/fixture-file` |
| `route` (`switch_role`, `channels`, `settling_ms`) | Routes `fixtures/routes` | Fixture file `reference/fixture-file` |
| `sites` (`name`, `connections`, `uut_resource_name`) | Sites `fixtures/sites` | Fixture file `reference/fixture-file` |
| `base` | Base definitions `configuration/base-definitions` | Fixture file `reference/fixture-file` |

### Instrument definition file

| Item | Home | Lookup |
|---|---|---|
| file in `instruments/`, `manufacturer`, `model`, `name`, `type`, `description`, `datasheet`, `revision`, `driver`, `interfaces`, `form_factor`, `attributes`; shipped `generic_*` templates | Instrument definitions `stations/instrument-definitions` | Instrument definition file `reference/instrument-file` |
| `capabilities` (`function`, `direction`, `signals`, `conditions`, `controls`, `attributes`, `unit`, `bands`, `channels`, `readback`); `range`, `accuracy`, `resolution`; `channels` (`label`, `terminals`, `connector`, `connector_pin`, `ground`, `optional`) | Capabilities `stations/capabilities` | Instrument definition file `reference/instrument-file` |
| `base` | Base definitions `configuration/base-definitions` | Instrument definition file `reference/instrument-file` |

### Asset file

| Item | Home | Lookup |
|---|---|---|
| file in `assets/`; `instrument:`, `station:`, `fixture:`; `serial_number`, `location`; station `hostname` and `instruments`; fixture `sites`, `resource_name`, `uut_resource_name` | Assets `stations/assets` | Asset file `reference/asset-file` |
| `cal_due`, `cal_last`, `cal_certificate`, `cal_lab` | Calibration `stations/calibration` | Asset file `reference/asset-file` |

### pytest fixtures

| Item | Home | Lookup |
|---|---|---|
| one fixture per station role | Instruments `stations/instruments` | pytest fixtures `reference/pytest-fixtures` |
| `verify`, `measure` | Measurements `tests/measurements` | Recording functions `reference/python-verbs` |
| `observe` | Inputs and outputs `tests/inputs-and-outputs` | Recording functions `reference/python-verbs` |
| `stream` | Channels `data/channels` | Recording functions `reference/python-verbs` |
| `context` | Context `tests/context` | Context `reference/python-context` |
| `limits` | Limits `limits/limits` | pytest fixtures `reference/pytest-fixtures` |
| `vectors` | Sweeps `tests/sweeps` | pytest fixtures `reference/pytest-fixtures` |
| `prompt` | Prompts `tests/prompts` | pytest fixtures `reference/pytest-fixtures` |
| `connections`, `pins`, `fixture_manager`, `fixture_config` | Connections `fixtures/connections` | pytest fixtures `reference/pytest-fixtures` |
| `routes` | Routes `fixtures/routes` | pytest fixtures `reference/pytest-fixtures` |
| `instruments`, `instrument`, `instrument_records` | Instruments `stations/instruments` | pytest fixtures `reference/pytest-fixtures` |
| `station_config` | Stations `stations/stations` | pytest fixtures `reference/pytest-fixtures` |
| `part` | Parts `parts/parts` | pytest fixtures `reference/pytest-fixtures` |
| `uut` | UUT drivers `parts/uut-drivers` | pytest fixtures `reference/pytest-fixtures` |
| `mock_instruments` | Mocks `stations/mocks` | pytest fixtures `reference/pytest-fixtures` |
| `run_context` (removed; raises with the replacement) | Context `tests/context` | pytest fixtures `reference/pytest-fixtures` |

### pytest markers

| Item | Home | Lookup |
|---|---|---|
| the marker form of a setting | Settings on a test `configuration/settings-on-a-test` | pytest markers `reference/pytest-markers` |
| `testerkit_limits` | Limits `limits/limits` | pytest markers `reference/pytest-markers` |
| `testerkit_sweeps`, `testerkit_params` | Sweeps `tests/sweeps` | pytest markers `reference/pytest-markers` |
| `testerkit_retry` | Retries `tests/retries` | pytest markers `reference/pytest-markers` |
| `testerkit_prompts` | Prompts `tests/prompts` | pytest markers `reference/pytest-markers` |
| `testerkit_auto_answers` | Automatic answers `tests/automatic-answers` | pytest markers `reference/pytest-markers` |
| `testerkit_mocks` | Mocks `stations/mocks` | pytest markers `reference/pytest-markers` |
| `testerkit_characteristics` | Characteristics `parts/characteristics` | pytest markers `reference/pytest-markers` |
| `testerkit_connections` | Connections `fixtures/connections` | pytest markers `reference/pytest-markers` |

### pytest options

| Item | Home | Lookup |
|---|---|---|
| `--uut-serial`, `--uut-part-number`, `--uut-revision`, `--uut-lot-number` | Unit identity `runs/unit-identity` | pytest options `reference/pytest-options` |
| `--uut-serials`, `--site` | Sites `fixtures/sites` | pytest options `reference/pytest-options` |
| `--station`, `--fixture`, `--sequence`, `--no-sequence`, `--test-profile`, `--no-test-profile` | Run selection `runs/run-selection` | pytest options `reference/pytest-options` |
| `--station-serial` | Assets `stations/assets` | pytest options `reference/pytest-options` |
| `--fixture-serial` | Fixtures `fixtures/fixtures` | pytest options `reference/pytest-options` |
| `--test-phase` | Phases `profiles/phases` | pytest options `reference/pytest-options` |
| `--rehearse` | Rehearsals `profiles/rehearsals` | pytest options `reference/pytest-options` |
| `--operator`; one option per required input | Required inputs `runs/required-inputs` | pytest options `reference/pytest-options` |
| `--mock-instruments`, `--no-mock-instruments` | Mocks `stations/mocks` | pytest options `reference/pytest-options` |
| `--auto-confirm` | Automatic answers `tests/automatic-answers` | pytest options `reference/pytest-options` |
| `--data-dir` | Data directory `data/data-directory` | pytest options `reference/pytest-options` |
| test paths, step ids, `-k`, `-m` with a sequence | Step selection `sequences/step-selection` | pytest options `reference/pytest-options` |
| session header lines | Run lifecycle `runs/run-lifecycle` | pytest options `reference/pytest-options` |
| a passing `assert` counts as passed | Tests `tests/tests` | pytest fixtures `reference/pytest-fixtures` |
| `xfail`, `skip` marks as recorded | Outcomes `runs/outcomes` | pytest markers `reference/pytest-markers` |

### Python

| Item | Home | Lookup |
|---|---|---|
| `verify`, `measure`, `observe`, `stream` imports | Record a value `tests/record-a-value` | Recording functions `reference/python-verbs` |
| `Limit`, comparators | Limits `limits/limits` | Types `reference/python-types` |
| `Waveform`, `XYData` | Waveforms `tests/waveforms` | Types `reference/python-types` |
| `Outcome` | Outcomes `runs/outcomes` | Types `reference/python-types` |
| `Mock` | Mocks `stations/mocks` | Types `reference/python-types` |
| `linear`, `logarithmic`, `repeat` | Sweeps `tests/sweeps` | Types `reference/python-types` |
| `testerkit.channels` (`write`, `write_many`, `declare`, `stream`, `query`, `latest`, `live`, `window`) | Channels `data/channels` | Channels and files `reference/python-channels-files` |
| `testerkit.files` (`write`, `stream`); `testerkit_serialize` | Files `data/files` | Channels and files `reference/python-channels-files` |
| `testerkit.connect()` and the station connection | Bench sessions `runs/bench-sessions` | connect `reference/python-connect` |
| `TesterKitClient` and its builders | Results client `integrations/results-client` | Results client `reference/python-client` |
| `testerkit.queries` (`RunsQuery`, `StepsQuery`, `MeasurementsQuery`, `EventStore`, `FieldRef`) | Query from Python `analysis/query-from-python` | Query API `reference/python-queries` |
| `TestHarness` | Test harness `integrations/test-harness` | Test harness `reference/python-harness` |
| context members (`configure`, `observe`, `changed`, `last`, `params`, `limits`, `connections`, `run`, `station`, `part`) | Context `tests/context` | Context `reference/python-context` |

### Commands

| Item | Home | Lookup |
|---|---|---|
| `init`, `new-test` | Start a project `get-started/start-a-project` | Command line `reference/cli` |
| `validate` | Validation `configuration/validation` | Command line `reference/cli` |
| `schema export`, `schema refresh` | Editor support `configuration/editor-support` | Command line `reference/cli` |
| `discover` | Find instruments `stations/find-instruments` | Command line `reference/cli` |
| `station setup`, `station check` | Set up a station `stations/set-up-a-station` | Command line `reference/cli` |
| `station list|show`, `part list|show`, `fixture list|show`, `instrument list|show` | Base definitions `configuration/base-definitions` | Command line `reference/cli` |
| `fixture setup`, `fixture check` | Wire a fixture `fixtures/wire-a-fixture` | Command line `reference/cli` |
| `instrument new`, `instrument datasheet` | Write a definition `stations/write-a-definition` | Command line `reference/cli` |
| `asset list`, `asset show`, `asset cal` | Track calibration `stations/track-calibration` | Command line `reference/cli` |
| `sequence list|show` | Write a sequence `sequences/write-a-sequence` | Command line `reference/cli` |
| `profile list|show` | Write a profile `profiles/write-a-profile` | Command line `reference/cli` |
| `runs`, `show` | Find a run `analysis/find-a-run` | Command line `reference/cli` |
| `show -f`, report templates | Reports `analysis/reports` | Command line `reference/cli` |
| `show --env`, `sbom` | Trace a unit `data/trace-a-unit` | Command line `reference/cli` |
| `runs add-again` | Refused runs `data/refused-runs` | Command line `reference/cli` |
| `export` | Exports `analysis/exports` | Export formats `reference/export-formats` |
| `metrics summary|trend` | Yield `analysis/yield` | Command line `reference/cli` |
| `metrics pareto` | Pareto `analysis/pareto` | Command line `reference/cli` |
| `metrics ppk` | Process capability `analysis/process-capability` | Command line `reference/cli` |
| `metrics retest` | Retest rate `analysis/retest-rate` | Command line `reference/cli` |
| `metrics time-loss` | Time loss `analysis/time-loss` | Command line `reference/cli` |
| `dialogs list|answer` | Answer a prompt `runs/answer-a-prompt` | Command line `reference/cli` |
| `serve` | Tour `operator-ui/tour` | Command line `reference/cli` |
| `data prune|import|promote|reindex|index` | Manage data `data/manage-data` | Command line `reference/cli` |
| `daemon status|stop|restart` | Background services `data/background-services` | Command line `reference/cli` |
| `data index build|list|prune|rm` | Background services `data/background-services` | Command line `reference/cli` |
| `mcp serve` | MCP server `ai-agents/mcp-server` | Command line `reference/cli` |
| `setup claude-code|claude-desktop|copilot|cursor|codex|cline|show` | Connect an agent `ai-agents/connect-an-agent` | Command line `reference/cli` |
| `docs list|show` | Docs for agents `ai-agents/docs-for-agents` | Command line `reference/cli` |
| `grafana serve|setup|export` | Grafana `integrations/grafana` | Command line `reference/cli` |
| `benchmark` | Benchmark `deployment/benchmark` | Command line `reference/cli` |
| `connect`, `forward` | TesterKit server `integrations/server` (held) | Command line `reference/cli` |

### HTTP routes

| Item | Home | Lookup |
|---|---|---|
| `POST /runs`, the launch request, `GET /runs/{id}/status`, `GET /active` | Launch requests `runs/launch-requests` | HTTP API `reference/http-api` |
| `GET /runs`, `/runs/{id}`, `/runs/{id}/ref`, `/sessions` | Find a run `analysis/find-a-run` | HTTP API `reference/http-api` |
| `GET /runs/refused` | Refused runs `data/refused-runs` | HTTP API `reference/http-api` |
| `GET /runs/{id}/diagnosis` | Diagnosis `analysis/diagnosis` | HTTP API `reference/http-api` |
| `GET /dialogs`, `/dialogs/{id}`, `POST /dialogs/{id}/respond` | Answer a prompt `runs/answer-a-prompt` | HTTP API `reference/http-api` |
| `GET /parts`, `/stations`, `/fixtures`, `/instruments`, `/instruments/types`, `/assets`, `/sequences`, `/profiles` and their single-item routes; `POST /new/{type}`; save and read routes | MCP server `ai-agents/mcp-server` | HTTP API `reference/http-api` |
| `GET /events` | Read events `data/read-events` | HTTP API `reference/http-api` |
| `GET /channels` | Read channel data `data/read-channel-data` | HTTP API `reference/http-api` |
| `GET /files` | Files `data/files` | HTTP API `reference/http-api` |
| metrics and measurement-history routes | Metrics `analysis/metrics` | HTTP API `reference/http-api` |
| `GET /discover` | Find instruments `stations/find-instruments` | HTTP API `reference/http-api` |
| `GET /validate`, `/schema/{type}` | Validation `configuration/validation` | HTTP API `reference/http-api` |
| `GET /open` | Tour `operator-ui/tour` | HTTP API `reference/http-api` |
| `GET /enum-reference` | Datasheet to tests `ai-agents/datasheet-to-tests` | HTTP API `reference/http-api` |
| error format, paging, unknown parameters | MCP server `ai-agents/mcp-server` | HTTP API `reference/http-api` |

### MCP tools

| Item | Home | Lookup |
|---|---|---|
| `testerkit_project` (init, list, get, save, read, new, validate, enum lookup) | MCP server `ai-agents/mcp-server` | MCP tools `reference/mcp-tools` |
| `testerkit_discover` | Find instruments `stations/find-instruments` | MCP tools `reference/mcp-tools` |
| `testerkit_match` | Matching `stations/matching` | MCP tools `reference/mcp-tools` |
| `testerkit_run`, `testerkit_run_status`, `testerkit_dialogs` | Agent runs `ai-agents/agent-runs` | MCP tools `reference/mcp-tools` |
| `testerkit_open`, `testerkit_schema` | MCP server `ai-agents/mcp-server` | MCP tools `reference/mcp-tools` |
| `testerkit_runs`, `testerkit_steps`, `testerkit_events`, `testerkit_sessions`, `testerkit_channels`, `testerkit_files` | Ask an agent about results `ai-agents/ask-about-results` | MCP tools `reference/mcp-tools` |
| `testerkit_metrics` | Metrics `analysis/metrics` | MCP tools `reference/mcp-tools` |
| `testerkit_diagnose` | Diagnosis `analysis/diagnosis` | MCP tools `reference/mcp-tools` |
| `testerkit_input_sets`, `testerkit_input_set_cells`, `testerkit_input_set_days`, `testerkit_input_set_values`, `testerkit_measurement_identities`, `testerkit_station_day_label` | Explore measurements `analysis/explore-measurements` | MCP tools `reference/mcp-tools` |
| prompt `datasheet-to-test` | Datasheet to tests `ai-agents/datasheet-to-tests` | MCP tools `reference/mcp-tools` |
| shipped Agent Skills (`testerkit-tests`, `-stations`, `-parts`, `-mocks`, `-profiles`, `-sites`, `-interactive`, `-capture`, `-data`, `-analysis`, `-debug`, `-datasheets`); project instructions file | Skills `ai-agents/skills` | Skills `ai-agents/skills` |

### Screens

| Item | Home | Lookup |
|---|---|---|
| `/` Dashboard | Dashboard `operator-ui/dashboard` |  |
| `/launch` | Launch `operator-ui/launch` |  |
| `/live/{id}`; the bell and the prompt dialog | Live run `operator-ui/live` |  |
| `/results` | Results `operator-ui/results` |  |
| `/results/{run_id}` and its tabs | Run page `operator-ui/run-page` |  |
| `/metrics` and its tabs | Metrics `operator-ui/metrics` |  |
| `/explore` (Measurements) | Measurements `operator-ui/measurements` |  |
| `/events` | Events `operator-ui/events` |  |
| `/channels`, `/channels/{id}` | Channels `operator-ui/channels` |  |
| `/files`, file preview | Files `operator-ui/files` |  |
| `/stations` | Stations `operator-ui/stations` |  |
| `/parts`, requirements and stations of a part | Parts `operator-ui/parts` |  |
| `/fixtures` | Fixtures `operator-ui/fixtures` |  |
| `/instruments` | Instruments `operator-ui/instruments` |  |
| `/uuts` | UUTs `operator-ui/uuts` |  |
| `/tests` | Tests `operator-ui/tests` |  |
| `/sequences` | Sequences `operator-ui/sequences` |  |
| `/profiles` | Profiles `operator-ui/profiles` |  |
| `/designer` (experimental) | System designer `operator-ui/designer` |  |
| `/docs` (the docs inside the UI); sidebar groups | Tour `operator-ui/tour` |  |
| project pages in `ui/` | Custom pages `operator-ui/custom-pages` |  |

### Stored data

| Item | Home | Lookup |
|---|---|---|
| runs, events, channels, files stores | Data stores `data/data-stores` | Run file `reference/run-file` |
| run, step, vector, measurement rows; inputs, outputs, instruments | Data model `data/data-model` | Run file `reference/run-file` |
| step columns (`step_name`, `step_path`, `step_type`, `step_target`, `step_section`, `step_message`, `step_retry`, `vector_retry`) | Step records `data/step-records` | Run file `reference/run-file` |
| unit, part, station, fixture, operator, git, environment columns; `uut_identity_source`, `identity_source`, `cal_source` | Traceability `data/traceability` | Run file `reference/run-file` |
| `run_config.json`, `config_hash` | Run configuration `data/run-configuration` | Run configuration file `reference/run-config-file` |
| event types | Events `data/events` | Events `reference/event-types` |
| channel files, `channel://` links, kinds | Channels `data/channels` | Channel file `reference/channels-schema` |
| file records, `file://` links | Files `data/files` | File records `reference/files-schema` |
| session id | Sessions `data/sessions` | Events `reference/event-types` |
| folder layout and choice of folder | Data directory `data/data-directory` | Project file `reference/project-file` |
| refused run files; format versions | Refused runs `data/refused-runs` | Run file `reference/run-file` |
| UTC times, station time zone, station days | Time zones `data/time-zones` | Run file `reference/run-file` |
| measured size and speed limits | Performance limits `reference/performance-limits` | Performance limits `reference/performance-limits` |

### Metrics and analysis

| Item | Home | Lookup |
|---|---|---|
| filters, counted runs, phase handling | Metrics `analysis/metrics` | Metric definitions `reference/metric-definitions` |
| first-pass yield, final yield, rolled throughput yield, trend | Yield `analysis/yield` | Metric definitions `reference/metric-definitions` |
| DPMO, DPPM | Defect rates `analysis/defect-rates` | Metric definitions `reference/metric-definitions` |
| Pareto by part, step, measurement | Pareto `analysis/pareto` | Metric definitions `reference/metric-definitions` |
| Ppk, Pp | Process capability `analysis/process-capability` | Metric definitions `reference/metric-definitions` |
| retest rate | Retest rate `analysis/retest-rate` | Metric definitions `reference/metric-definitions` |
| time loss, duration statistics | Time loss `analysis/time-loss` | Metric definitions `reference/metric-definitions` |
| asset utilization | Asset utilization `analysis/asset-utilization` | Metric definitions `reference/metric-definitions` |
| diagnosis of a failed reading | Diagnosis `analysis/diagnosis` | MCP tools `reference/mcp-tools` |
| measurement identity, input sets, attempts | Comparable results `analysis/comparable-results` | MCP tools `reference/mcp-tools` |
| parametric plots and histograms | Explore measurements `analysis/explore-measurements` | Query API `reference/python-queries` |

### Formats

| Item | Home | Lookup |
|---|---|---|
| exports: csv, json, stdf, hdf5, tdms, mdf4 | Exports `analysis/exports` | Export formats `reference/export-formats` |
| reports: html, pdf, json, csv; templates | Reports `analysis/reports` | Export formats `reference/export-formats` |
| SBOM (CycloneDX) | Trace a unit `data/trace-a-unit` | Command line `reference/cli` |
| instrument datasheet (html, pdf) | Write a definition `stations/write-a-definition` | Command line `reference/cli` |
| JSON Schema for the files | Editor support `configuration/editor-support` | Command line `reference/cli` |

### Tooling and integrations

| Item | Home | Lookup |
|---|---|---|
| init tiers bringup, bench, factory | Start a project `get-started/start-a-project` | Command line `reference/cli` |
| discovery backends visa, serial, ni, lxi; discovery plugins | Find instruments `stations/find-instruments` | Command line `reference/cli` |
| recognised driver libraries | Recorded driver calls `stations/recorded-calls` | Driver libraries `reference/driver-libraries` |
| extension points (discovery, driver libraries, stored objects, report templates, UI pages) | Extension points `integrations/extension-points` |  |
| Grafana data server and shipped dashboards | Grafana `integrations/grafana` | Command line `reference/cli` |
| VS Code Test Explorer behaviour | VS Code `integrations/vs-code` |  |
| multi-site launch, shared instrument serving | Sites `fixtures/sites` | pytest options `reference/pytest-options` |
| instrument locks between programs on one PC | Reservation `stations/reservation` |  |
| example projects 01 to 12, `interactive_station.py` | Examples `get-started/examples` |  |

### Environment variables

| Item | Home | Lookup |
|---|---|---|
| `TESTERKIT_UUT_SERIAL`, `_UUT_PART_NUMBER`, `_UUT_REVISION`, `_UUT_LOT_NUMBER` | Unit identity `runs/unit-identity` | Environment variables `reference/environment-variables` |
| `TESTERKIT_FIXTURE_SERIAL` | Fixtures `fixtures/fixtures` | Environment variables `reference/environment-variables` |
| `TESTERKIT_TEST_PROFILE` | Profiles `profiles/profiles` | Environment variables `reference/environment-variables` |
| `TESTERKIT_TEST_PHASE` | Phases `profiles/phases` | Environment variables `reference/environment-variables` |
| `TESTERKIT_MOCK_INSTRUMENTS` | Mocks `stations/mocks` | Environment variables `reference/environment-variables` |
| `TESTERKIT_AUTO_CONFIRM` | Automatic answers `tests/automatic-answers` | Environment variables `reference/environment-variables` |
| `TESTERKIT_<KEY>` per required input | Required inputs `runs/required-inputs` | Environment variables `reference/environment-variables` |
| `TESTERKIT_HOME` | Data directory `data/data-directory` | Environment variables `reference/environment-variables` |
| `TESTERKIT_FILES_BACKEND` | Storage settings `data/storage-settings` | Environment variables `reference/environment-variables` |
| `TESTERKIT_UTC` | Time zones `data/time-zones` | Environment variables `reference/environment-variables` |
| tuning variables (service idle time, orphan timeout, API row limits) | Environment variables `reference/environment-variables` | Environment variables `reference/environment-variables` |
| `TESTERKIT_SERVER_URL`, `TESTERKIT_TOKEN` | TesterKit server `integrations/server` (held) | Environment variables `reference/environment-variables` |

### Value lists

| Item | Home | Lookup |
|---|---|---|
| measurement functions, directions | Characteristics `parts/characteristics` | Value lists `reference/value-lists` |
| instrument types | Instrument definitions `stations/instrument-definitions` | Value lists `reference/value-lists` |
| terminals, connectors, ground topologies | Capabilities `stations/capabilities` | Value lists `reference/value-lists` |
| comparators | Comparators `limits/comparators` | Value lists `reference/value-lists` |
| outcomes | Outcomes `runs/outcomes` | Types `reference/python-types` |
| match depths and match result words | Matching `stations/matching` | Value lists `reference/value-lists` |

### Ideas with no single name in the code

| Item | Home | Lookup |
|---|---|---|
| what the product does and leaves to the reader | What TesterKit is `get-started/what-testerkit-is` |  |
| the pytest ideas TesterKit relies on (test function, fixture, `conftest.py`, marker, parametrize) | pytest basics `get-started/pytest-basics` |  |
| what a pass does and does not establish | Measurement confidence `limits/measurement-confidence` |  |
| one instrument used by several sites | Shared instruments `fixtures/shared-instruments` |  |
| when a run exists and what ends it | Runs `runs/runs` |  |
| what an agent can read and do | AI agents `ai-agents/index` |  |

### Gaps

Found while building the matrix. None is dropped; each has a place or an owner question.

**Things the product names that have no good page to point at, because the product is unfinished there:**

| Gap | Effect on the docs | Place |
|---|---|---|
| `CLAUDE.md` names an OpenHTF adapter as the migration path. The source has none. | "TesterKit vs OpenHTF" cannot promise one. | Owner question 6 |
| A run cannot be stopped from a screen or by a command. `testerkit stop` is designed, not built. | Stop a run describes Ctrl-C and its limits only. | `runs/stop-a-run` |
| Diagnosis of a failed reading exists as an MCP tool and an HTTP route, with no command and no screen. | A test engineer without an agent cannot use it. | `analysis/diagnosis` |
| Matching a part to a station has an MCP tool and a screen, and no command. | Check a match has no command-line section. | `stations/check-a-match` |
| `testerkit mcp serve --transport sse` is offered and then refused. | The command-line reference would list an option that fails. | fix before `reference/cli` |
| `testerkit setup show` lists tool names that no longer exist. | Connect an agent cannot show its output. | fix before `ai-agents/connect-an-agent` |
| `testerkit daemon` reports some of the background services and leaves one out. | Background services cannot say "status lists them all". | `data/background-services` |
| A run file of the oldest format is refused, and no command converts it. | Upgrades has to say the data stays unreadable. | `deployment/upgrades` |
| The help of `--uut-lot-number` says it mirrors `TESTERKIT_UUT_LOT_NUMBER`. No code that reads that variable for the option was found. | Check before writing; fix the help or the option. | `runs/unit-identity` |
| The docstring of the `vectors` fixture uses a `logger` that does not exist. | Do not copy the docstring. | `tests/sweeps` |
| `TESTERKIT_UUT_SERIAL_SITE_<N>` is read only by a class that nothing uses. | Leave out; report as an issue. | `reference/environment-variables` |
| The Pareto by part counts runs with no measurement; yield does not. | The two numbers disagree on the same data. | metrics rules; `analysis/pareto` |
| `signal_groups` on a part: it is not clear that anything reads them. | The page may describe a key with no effect. | check before `parts/signal-groups` |
| `callable` limits work and are in no published page. | New page. | `limits/limit-functions` |
| The scripts in `examples/` teach SQL on the store. | The docs do not link those scripts (point 18); the examples need the Query API. | `get-started/examples` |
| `src/testerkit/ontology/` describes itself as the source of a generated glossary and a concept diagram. Neither generated page was found. | Not placed. Decide whether it is public; if so it feeds `reference/glossary`. | owner, with question 1 |

**Features with no recorded reason.** The contract says "no recorded reason: ask the owner". Point 4 forbids inventing one, so these pages cannot open with a why until the owner gives it (owner question 4):

- Install (`get-started/install`)
- Start a project (`get-started/start-a-project`)
- Tests (`tests/tests`)
- Measurements (`tests/measurements`)
- Waveforms (`tests/waveforms`)
- Attach a file (`tests/attach-a-file`)
- Limit functions (`limits/limit-functions`)
- Change a limit (`limits/change-a-limit`)
- Signal groups (`parts/signal-groups`)
- Recorded driver calls (`stations/recorded-calls`)
- Mocks (`stations/mocks`)
- Matching (`stations/matching`)
- Editor support (`configuration/editor-support`)
- Bench sessions (`runs/bench-sessions`)
- Dashboard (`operator-ui/dashboard`)
- Metrics (`operator-ui/metrics`)
- Measurements (`operator-ui/measurements`)
- Events (`operator-ui/events`)
- Channels (`operator-ui/channels`)
- Files (`operator-ui/files`)
- Stations (`operator-ui/stations`)
- Parts (`operator-ui/parts`)
- Fixtures (`operator-ui/fixtures`)
- UUTs (`operator-ui/uuts`)
- Tests (`operator-ui/tests`)
- Profiles (`operator-ui/profiles`)
- System designer (`operator-ui/designer`)
- Sessions (`data/sessions`)
- Data stores (`data/data-stores`)
- Events (`data/events`)
- Files (`data/files`)
- Run configuration (`data/run-configuration`)
- Traceability (`data/traceability`)
- Storage settings (`data/storage-settings`)
- Time zones (`data/time-zones`)
- Background services (`data/background-services`)
- Diagnosis (`analysis/diagnosis`)
- Comparable results (`analysis/comparable-results`)
- Yield (`analysis/yield`)
- Defect rates (`analysis/defect-rates`)
- Pareto (`analysis/pareto`)
- Process capability (`analysis/process-capability`)
- Retest rate (`analysis/retest-rate`)
- Time loss (`analysis/time-loss`)
- Asset utilization (`analysis/asset-utilization`)
- Reports (`analysis/reports`)
- Exports (`analysis/exports`)
- Reference units (`analysis/reference-units`)
- Connect an agent (`ai-agents/connect-an-agent`)
- Test harness (`integrations/test-harness`)
- Grafana (`integrations/grafana`)
- External systems (`integrations/external-systems`)
- Benchmark (`deployment/benchmark`)

**The decision record itself.** The folder `docs/_internal/decisions/` has files for sequences, limits, profiles, phases, prompts, instruments and execution. Its README says data, reports, screens, command line, HTTP API, VS Code and docs are not carried over yet, so the reasons for those areas are only in the old log. In `decisions/sequences.md` the text of Y147 is out of date: Y176 replaced it.

**Held pages**, listed so that they are not forgotten: Reference units (`analysis/reference-units`), TesterKit server (`integrations/server`), Network access (`deployment/network-access`), Replication (`reference/replication`).

## 6. Existing pages and drafts

### Published pages

Every page under `docs/` on `main`, and where its content goes. "Rewrite as" means one old page becomes one new page. "Merge into" means its content is divided among the pages named, each taking only what it owns. "Regenerate" means the page is written by `scripts/generate_reference_docs.py`; the generator changes, never the page. Every old address redirects to the first page named. "Changed on docs-new" marks a page whose text was already rewritten on that branch in this redesign: take the text from there.

| Published page | Action | New page |
|---|---|---|
| `concepts/configuration/capabilities` (changed on docs-new) | Merge into | `parts/characteristics`, `stations/capabilities`, `stations/matching` |
| `concepts/configuration/fixtures` (changed on docs-new) | Merge into | `fixtures/fixtures`, `fixtures/connections`, `fixtures/wire-a-fixture`, `fixtures/routes` |
| `concepts/configuration/index` | Replace with the landing | `stations/index`, `configuration/index` |
| `concepts/configuration/parts` | Merge into | `parts/parts`, `parts/describe-a-part`, `parts/characteristics`, `parts/pins` |
| `concepts/configuration/stations` | Merge into | `stations/stations` |
| `concepts/data/data-stores` | Merge into | `data/data-stores`, `data/data-directory` |
| `concepts/data/event-log` | Merge into | `data/data-stores`, `data/events` |
| `concepts/data/event-sourcing` | Merge into | `data/data-stores`, `data/events` |
| `concepts/data/flight-streaming` | Merge into | `data/data-stores`, `data/channels` |
| `concepts/data/index` | Replace with the landing | `data/index` |
| `concepts/data/sessions` | Merge into | `runs/runs`, `data/sessions` |
| `concepts/data/three-verbs` | Merge into | `tests/measurements`, `tests/record-a-value`, `tests/inputs-and-outputs`, `data/channels` |
| `concepts/execution/index` (changed on docs-new) | Replace with the landing | `tests/index` |
| `concepts/execution/outcomes` (changed on docs-new) | Rewrite as | `runs/outcomes` |
| `concepts/execution/sequences` | Merge into | `sequences/sequences`, `sequences/steps`, `configuration/setting-precedence` |
| `concepts/execution/step-hierarchy` | Merge into | `tests/sweeps`, `sequences/steps`, `data/data-model` |
| `concepts/execution/step-manifest` | Merge into | `data/data-model`, `data/step-records` |
| `concepts/index` | Delete | the topic landings replace it |
| `concepts/overview/ai-integration` | Merge into | `ai-agents/index`, `ai-agents/mcp-server` |
| `concepts/overview/architecture` | Merge into | `get-started/what-testerkit-is`, `runs/run-lifecycle` |
| `concepts/overview/index` | Delete | the topic landings replace it |
| `concepts/overview/platform-vs-framework` | Merge into | `get-started/what-testerkit-is` |
| `concepts/overview/pytest` | Merge into | `get-started/what-testerkit-is`, `get-started/pytest-basics`, `tests/tests` |
| `concepts/overview/tiers` | Merge into | `get-started/simple-to-advanced`, `get-started/start-a-project` |
| `how-to/configuration/configuring-stations` | Merge into | `stations/stations`, `stations/set-up-a-station`, `stations/instruments`, `stations/find-instruments` |
| `how-to/configuration/custom-drivers` | Merge into | `stations/drivers`, `stations/bring-a-driver` |
| `how-to/configuration/index` | Replace with the landing | `stations/index` |
| `how-to/configuration/mock-mode` (changed on docs-new) | Merge into | `stations/mocks`, `stations/run-without-hardware` |
| `how-to/data/benchmarking` | Rewrite as | `deployment/benchmark` |
| `how-to/data/capture-an-artifact` | Merge into | `tests/attach-a-file`, `data/files` |
| `how-to/data/capture-waveform` | Merge into | `tests/waveforms`, `tests/capture-a-waveform` |
| `how-to/data/choosing-a-channel-verb` | Merge into | `tests/record-a-value`, `tests/stream-a-signal`, `data/read-channel-data` |
| `how-to/data/compare-runs` | Rewrite as | `analysis/compare-runs` |
| `how-to/data/export-results` | Merge into | `analysis/reports`, `analysis/exports`, `reference/export-formats` |
| `how-to/data/find-flaky-tests` | Rewrite as | `analysis/flaky-tests` |
| `how-to/data/grafana-dashboards` | Merge into | `integrations/grafana` |
| `how-to/data/index` | Replace with the landing | `data/index` |
| `how-to/data/mcp-debug-failures` | Merge into | `analysis/diagnosis`, `ai-agents/ask-about-results` |
| `how-to/data/mcp-query-runs` | Merge into | `ai-agents/ask-about-results` |
| `how-to/data/querying-channels` | Merge into | `data/read-channel-data` |
| `how-to/data/querying-events` | Rewrite as | `data/read-events` |
| `how-to/data/stream-live-channel` | Merge into | `tests/stream-a-signal` |
| `how-to/execution/custom-operator-ui` | Rewrite as | `operator-ui/custom-pages` |
| `how-to/execution/index` (changed on docs-new) | Replace with the landing | `tests/index` |
| `how-to/execution/limits` (changed on docs-new) | Merge into | `tests/measurements`, `limits/limits`, `limits/set-a-limit`, `limits/comparators`, `limits/tolerances`, `limits/guardbands`, `limits/bands`, `limits/condition-names`, `limits/vary-a-limit`, `reference/limit-fields` |
| `how-to/execution/managing-sessions` | Merge into | `runs/bench-sessions`, `runs/use-the-bench`, `data/sessions` |
| `how-to/execution/multi-uut-testing` | Merge into | `stations/reservation`, `fixtures/sites`, `fixtures/test-several-units`, `fixtures/shared-instruments`, `fixtures/routes` |
| `how-to/execution/operator-prompts` | Merge into | `tests/prompts`, `tests/ask-the-operator`, `tests/automatic-answers`, `runs/answer-a-prompt` |
| `how-to/execution/profiles` (changed on docs-new) | Rewrite as | `profiles/write-a-profile` |
| `how-to/execution/sequences` (changed on docs-new) | Merge into | `sequences/sequences`, `sequences/write-a-sequence`, `sequences/called-sequences`, `sequences/reuse-a-sequence`, `sequences/parameters`, `sequences/dependencies`, `sequences/failures-and-errors`, `sequences/control-the-flow`, `sequences/step-selection`, `runs/run-a-test` |
| `how-to/execution/spec-driven-testing` | Merge into | `limits/tolerances`, `limits/guardbands`, `limits/spec-limits`, `limits/derive-limits`, `fixtures/use-connections` |
| `how-to/execution/test-context` | Merge into | `tests/inputs-and-outputs`, `tests/context`, `reference/python-context` |
| `how-to/execution/traceability` (changed on docs-new) | Merge into | `stations/calibration`, `fixtures/connections`, `fixtures/use-connections`, `runs/unit-identity`, `data/traceability`, `data/trace-a-unit` |
| `how-to/execution/vector-expansion` | Merge into | `tests/sweeps`, `tests/sweep-a-condition` |
| `how-to/execution/writing-tests` (changed on docs-new) | Merge into | `tests/tests`, `tests/write-a-test` |
| `how-to/index` (changed on docs-new) | Delete | the topic landings replace it |
| `how-to/instruments/datasheet-to-test` (changed on docs-new) | Rewrite as | `ai-agents/datasheet-to-tests` |
| `how-to/instruments/index` | Replace with the landing | `stations/index`, `stations/instrument-definitions` |
| `how-to/overview/index` | Delete | the topic landings replace it |
| `how-to/overview/mcp-integration` | Merge into | `ai-agents/index`, `ai-agents/connect-an-agent`, `ai-agents/mcp-server` |
| `how-to/overview/operator-ui-tour` | Merge into | `operator-ui/tour` |
| `integration/data/grafana` | Merge into | `integrations/grafana` |
| `integration/data/index` | Replace with the landing | `integrations/index` |
| `integration/data/lakehouse-import` | Rewrite as | `integrations/data-warehouse` |
| `integration/data/logging` | Rewrite as | `integrations/external-systems` |
| `integration/data/results-api` | Merge into | `integrations/results-client`, `integrations/record-external-runs` |
| `integration/index` | Replace with the landing | `integrations/index` |
| `integration/runtime/harness` | Merge into | `integrations/test-harness`, `reference/python-harness` |
| `integration/runtime/index` | Replace with the landing | `integrations/index` |
| `integration/runtime/instruments` | Merge into | `stations/instruments`, `stations/drivers`, `stations/bring-a-driver`, `stations/recorded-calls`, `integrations/extension-points`, `reference/driver-libraries` |
| `integration/runtime/pytest-existing` | Rewrite as | `get-started/existing-pytest-project` |
| `overview` | Merge into | `get-started/index`, `get-started/what-testerkit-is` |
| `reference/cli` (changed on docs-new) | Regenerate, split | `configuration/validation`, `runs/run-a-test`, `reference/cli` |
| `reference/configuration` (changed on docs-new) | Regenerate, split | `limits/condition-names`, `limits/units`, `configuration/projects`, `runs/run-selection`, `runs/required-inputs`, `reference/project-file`, `reference/sequence-file`, `reference/profile-file`, `reference/part-file`, `reference/station-file`, `reference/fixture-file`, `reference/asset-file`, `reference/limit-fields`, `reference/units` |
| `reference/data/channels-schema` | Rewrite as | `reference/channels-schema` |
| `reference/data/event-types` | Regenerate | `reference/event-types` |
| `reference/data/events-schema` | Merge into | `reference/event-types` |
| `reference/data/files-schema` | Rewrite as | `reference/files-schema` |
| `reference/data/index` | Replace with the landing | `reference/index` |
| `reference/data/models` | Regenerate, split | `reference/value-lists`, `reference/python-types`, `reference/data-models` |
| `reference/data/outputs` | Rewrite as | `reference/python-channels-files` |
| `reference/data/parquet-schema` | Rewrite as | `reference/run-file` |
| `reference/data/performance-limits` | Rewrite as | `reference/performance-limits` |
| `reference/data/query-api` | Regenerate, split | `analysis/query-from-python`, `reference/python-queries` |
| `reference/data/replication` | Rewrite as | `reference/replication` |
| `reference/index` | Replace with the landing | `reference/index` |
| `reference/instruments/cookbook` (changed on docs-new) | Merge into | `stations/write-a-definition`, `reference/capability-cookbook` |
| `reference/instruments/index` | Replace with the landing | `stations/instrument-definitions`, `reference/index` |
| `reference/instruments/schema` (changed on docs-new) | Merge into | `stations/capabilities`, `reference/part-file`, `reference/instrument-file`, `reference/value-lists` |
| `reference/operator-ui/channels/detail` | Merge into | `operator-ui/channels` |
| `reference/operator-ui/channels/list` | Merge into | `operator-ui/channels` |
| `reference/operator-ui/dashboard` | Merge into | `operator-ui/tour`, `operator-ui/dashboard` |
| `reference/operator-ui/designer` | Rewrite as | `operator-ui/designer` |
| `reference/operator-ui/events` | Rewrite as | `operator-ui/events` |
| `reference/operator-ui/files` | Rewrite as | `operator-ui/files` |
| `reference/operator-ui/fixtures` | Rewrite as | `operator-ui/fixtures` |
| `reference/operator-ui/instruments` | Rewrite as | `operator-ui/instruments` |
| `reference/operator-ui/launch` (changed on docs-new) | Rewrite as | `operator-ui/launch` |
| `reference/operator-ui/live` | Rewrite as | `operator-ui/live` |
| `reference/operator-ui/measurements` | Merge into | `operator-ui/measurements`, `analysis/explore-measurements` |
| `reference/operator-ui/metrics` | Merge into | `operator-ui/metrics`, `analysis/metrics`, `reference/metric-definitions` |
| `reference/operator-ui/parts` | Rewrite as | `operator-ui/parts` |
| `reference/operator-ui/profiles` | Rewrite as | `operator-ui/profiles` |
| `reference/operator-ui/results/detail` | Merge into | `operator-ui/run-page`, `analysis/find-a-run` |
| `reference/operator-ui/results/list` | Merge into | `operator-ui/results`, `analysis/find-a-run` |
| `reference/operator-ui/sequences` | Rewrite as | `operator-ui/sequences` |
| `reference/operator-ui/stations` | Rewrite as | `operator-ui/stations` |
| `reference/operator-ui/tests` | Rewrite as | `operator-ui/tests` |
| `reference/operator-ui/uuts` | Rewrite as | `operator-ui/uuts` |
| `reference/overview/index` | Replace with the landing | `reference/index` |
| `reference/overview/pytest-native` | Regenerate | `reference/pytest-options` |
| `reference/overview/skills` | Merge into | `ai-agents/skills`, `reference/mcp-tools` |
| `reference/pytest/fixtures` | Merge into | `reference/pytest-fixtures`, `reference/python-verbs`, `reference/python-context` |
| `reference/pytest/index` | Replace with the landing | `reference/index` |
| `reference/pytest/markers` (changed on docs-new) | Merge into | `configuration/settings-on-a-test`, `configuration/setting-precedence`, `reference/pytest-markers` |
| `reference/runtime/api` | Regenerate, split | `runs/launch-requests`, `reference/http-api`, `reference/mcp-tools` |
| `reference/runtime/client` (changed on docs-new) | Merge into | `integrations/results-client`, `reference/python-client` |
| `reference/runtime/connect` | Merge into | `runs/bench-sessions`, `reference/python-connect` |
| `reference/runtime/index` | Replace with the landing | `reference/index` |
| `tutorial/01-first-test` | Merge into | `get-started/quickstart`, `get-started/tutorial/plain-test` |
| `tutorial/02-mock-instruments` | Merge into | `get-started/tutorial/plain-test`, `stations/mocks` |
| `tutorial/03-fixtures` | Merge into | `get-started/tutorial/plain-test` |
| `tutorial/04-limits` (changed on docs-new) | Merge into | `get-started/tutorial/saved-measurements`, `get-started/tutorial/limits-and-sweeps`, `limits/set-a-limit` |
| `tutorial/05-configuration` | Merge into | `get-started/tutorial/limits-and-sweeps`, `get-started/tutorial/sequence`, `tests/sweep-a-condition`, `sequences/write-a-sequence` |
| `tutorial/06-specifications` | Merge into | `get-started/tutorial/part`, `limits/spec-limits`, `parts/describe-a-part` |
| `tutorial/07-real-instruments` | Merge into | `get-started/tutorial/station-and-fixture`, `get-started/tutorial/real-instruments`, `stations/set-up-a-station`, `stations/find-instruments` |
| `tutorial/08-capabilities` | Merge into | `get-started/tutorial/station-and-fixture`, `stations/capabilities`, `stations/matching`, `stations/check-a-match` |
| `tutorial/09-production` (changed on docs-new) | Merge into | `get-started/tutorial/profiles-and-phases`, `get-started/tutorial/real-instruments`, `profiles/production-setup`, `runs/unit-identity`, `runs/required-inputs` |
| `tutorial/10-live-monitoring` | Merge into | `get-started/tutorial/results`, `runs/use-the-bench`, `analysis/check-line-health` |
| `tutorial/11-waveforms-and-evidence` | Merge into | `tests/waveforms`, `tests/capture-a-waveform` |
| `tutorial/12-continuous-monitoring` | Merge into | `tests/stream-a-signal`, `runs/use-the-bench` |
| `tutorial/13-parallel-testing` | Merge into | `fixtures/sites`, `fixtures/test-several-units` |
| `tutorial/index` | Merge into | `get-started/index`, `get-started/simple-to-advanced` |
| `tutorial/quickstart` | Merge into | `get-started/quickstart` |

Pages that exist only on docs-new: `concepts/execution/phases` → `profiles/phases`; `concepts/execution/policies` → `profiles/policies`; `concepts/execution/profiles` → `profiles/profiles`; `how-to/execution/retries` → `tests/retries`, `tests/retry-a-step`; `how-to/execution/set-up-a-phase` → `profiles/set-up-a-phase`, `profiles/rehearsals`.

### Drafts

Files in `docs-redesign-drafts/`. A draft is source text, never the page: the contract decides what the page holds. Text that belongs to another page's concept moves there or is cut.

| Draft | Used by | Note |
|---|---|---|
| `ai-agents.md` | `ai-agents/index`, `ai-agents/connect-an-agent`, `ai-agents/agent-runs` |  |
| `ask-an-agent-about-results.md` | `ai-agents/ask-about-results` |  |
| `build-your-own-operator-page.md` | `operator-ui/custom-pages` |  |
| `choose-your-starting-point.md` | `get-started/start-a-project`, `configuration/projects` |  |
| `coming-from-teststand-openhtf-opentap.md` | `get-started/testerkit-vs-teststand`, `get-started/testerkit-vs-openhtf`, `get-started/testerkit-vs-opentap` |  |
| `compare-runs.md` | `analysis/compare-runs` |  |
| `concept-instruments.md` | `stations/instruments`, `stations/roles`, `stations/identity-checks`, `stations/reservation` | closest to the pattern for concept pages; the owner has not accepted it |
| `concept-sequences.md` | `sequences/sequences`, `sequences/setup-and-cleanup`, `sequences/failures-and-errors` | closest to the pattern for concept pages; the owner has not accepted it |
| `data-warehouse.md` | `integrations/data-warehouse` |  |
| `debug-a-test.md` | `tests/debug-a-test` |  |
| `existing-pytest-project.md` | `get-started/existing-pytest-project` |  |
| `explore-measurements.md` | `operator-ui/measurements`, `analysis/explore-measurements` |  |
| `export-results.md` | `analysis/reports`, `analysis/exports` |  |
| `files-and-images.md` | `tests/attach-a-file`, `data/files` |  |
| `find-and-address-instruments.md` | `stations/addresses`, `stations/find-instruments` |  |
| `find-and-read-a-run.md` | `operator-ui/results`, `operator-ui/run-page`, `analysis/find-a-run` |  |
| `find-flaky-tests.md` | `analysis/flaky-tests` |  |
| `fixtures-and-wiring.md` | `fixtures/fixtures`, `fixtures/connections`, `fixtures/wire-a-fixture`, `fixtures/use-connections` |  |
| `from-test-to-result.md` | `tests/tests`, `runs/runs`, `runs/run-lifecycle` |  |
| `glossary.md` | `reference/glossary` |  |
| `grafana.md` | `integrations/grafana` |  |
| `how-far-to-trust-a-result.md` | `limits/guardbands`, `limits/measurement-confidence` |  |
| `install.md` | `get-started/install` |  |
| `instrument-definitions.md` | `stations/instrument-definitions`, `stations/write-a-definition` |  |
| `instrument-drivers.md` | `stations/drivers`, `stations/bring-a-driver`, `stations/recorded-calls` |  |
| `interactive-sessions.md` | `runs/bench-sessions`, `runs/use-the-bench` |  |
| `keep-move-and-clean-up-data.md` | `data/data-directory`, `data/manage-data` |  |
| `launch-a-test.md` | `operator-ui/operator-guide`, `operator-ui/launch` |  |
| `learn/1-measure-a-rail.md` | `get-started/tutorial/plain-test`, `get-started/tutorial/saved-measurements` |  |
| `learn/2-watch-it-fail.md` | `get-started/tutorial/saved-measurements` |  |
| `learn/3-swap-in-your-driver.md` | `get-started/first-real-measurement`, `get-started/tutorial/real-instruments` |  |
| `learn/4-sweep-the-input.md` | `get-started/tutorial/limits-and-sweeps`, `tests/sweep-a-condition` |  |
| `learn/5-move-settings-into-a-sequence.md` | `get-started/tutorial/sequence`, `sequences/write-a-sequence` |  |
| `learn/6-describe-the-part.md` | `get-started/tutorial/part`, `limits/spec-limits`, `parts/describe-a-part` |  |
| `learn/7-connect-real-instruments.md` | `get-started/tutorial/station-and-fixture`, `get-started/tutorial/real-instruments`, `stations/set-up-a-station` |  |
| `learn/8-run-it-in-production.md` | `get-started/tutorial/profiles-and-phases`, `get-started/tutorial/real-instruments`, `profiles/production-setup` |  |
| `learn/9-read-the-results.md` | `get-started/tutorial/results`, `analysis/check-line-health` |  |
| `limits-that-change-with-conditions.md` | `limits/bands`, `limits/condition-names`, `limits/vary-a-limit` |  |
| `limits.md` | `limits/limits`, `limits/set-a-limit`, `limits/comparators`, `limits/tolerances`, `limits/guardbands`, `limits/spec-limits` |  |
| `live-streams.md` | `tests/stream-a-signal`, `data/channels` |  |
| `logs-and-external-storage.md` | `integrations/external-systems` |  |
| `mock-instruments.md` | `stations/mocks`, `stations/run-without-hardware` |  |
| `operator-prompts.md` | `tests/prompts`, `tests/ask-the-operator`, `tests/automatic-answers`, `runs/answer-a-prompt` |  |
| `operator-ui-tour.md` | `operator-ui/tour` |  |
| `order-dependencies-and-stopping.md` | `sequences/dependencies`, `sequences/skips`, `sequences/failures-and-errors`, `sequences/timeouts`, `sequences/control-the-flow` |  |
| `outcomes.md` | `runs/outcomes` |  |
| `parts-stations-and-fixtures.md` | `parts/parts`, `stations/stations`, `fixtures/fixtures`, `configuration/index` |  |
| `phases.md` | `profiles/phases`, `profiles/rehearsals` |  |
| `production-runs.md` | `profiles/production-setup`, `runs/unit-identity`, `runs/required-inputs` |  |
| `profiles.md` | `profiles/profiles`, `profiles/write-a-profile` |  |
| `program-the-board.md` | `tests/program-the-board` |  |
| `quickstart.md` | `get-started/quickstart` |  |
| `read-channel-data.md` | `data/read-channel-data` |  |
| `read-events.md` | `data/read-events` |  |
| `record-a-value.md` | `tests/measurements`, `tests/record-a-value`, `tests/inputs-and-outputs` |  |
| `results-from-other-tools.md` | `integrations/results-client`, `integrations/record-external-runs` |  |
| `retries.md` | `tests/retries`, `tests/retry-a-step` |  |
| `reuse-a-sequence.md` | `sequences/called-sequences`, `sequences/reuse-a-sequence`, `sequences/parameters` |  |
| `run-in-ci.md` | `tests/automatic-answers`, `deployment/ci` |  |
| `run-tests.md` | `sequences/step-selection`, `runs/run-a-test`, `runs/run-selection` |  |
| `runs-steps-vectors-measurements.md` | `data/data-model` |  |
| `sequences.md` | `sequences/sequences`, `sequences/write-a-sequence`, `sequences/steps`, `sequences/actions`, `sequences/parameters`, `sequences/step-selection` |  |
| `serial-numbers-and-calibration.md` | `stations/identity-checks`, `stations/assets`, `stations/calibration`, `stations/track-calibration`, `runs/unit-identity` |  |
| `sessions-and-runs.md` | `runs/runs`, `data/sessions` |  |
| `set-up-a-station-pc.md` | `deployment/station-pc` |  |
| `several-products-on-one-bench.md` | `parts/parts`, `parts/uut-drivers`, `configuration/projects`, `runs/run-selection`, `runs/several-products` |  |
| `several-units.md` | `fixtures/sites`, `fixtures/test-several-units` |  |
| `shared-instruments-and-switching.md` | `stations/reservation`, `fixtures/shared-instruments`, `fixtures/routes` |  |
| `simple-to-advanced.md` | `get-started/simple-to-advanced` | reuse the text; the owner corrected it and has not accepted it |
| `stations.md` | `stations/stations`, `stations/set-up-a-station` |  |
| `stop-a-run-safely.md` | `sequences/setup-and-cleanup`, `runs/stop-a-run` |  |
| `style-guide.md` | every page | Keep. Add the page kinds of section 3 to it and remove its own page-type list. |
| `sweeps.md` | `tests/sweeps`, `tests/sweep-a-condition` |  |
| `test-context.md` | `tests/inputs-and-outputs`, `tests/context` |  |
| `the-pytest-you-need.md` | `get-started/pytest-basics` |  |
| `traceability.md` | `data/traceability`, `data/trace-a-unit` |  |
| `upgrade.md` | `deployment/upgrades` |  |
| `watch-a-run-live.md` | `operator-ui/operator-guide`, `operator-ui/live` |  |
| `waveforms.md` | `tests/waveforms`, `tests/capture-a-waveform` |  |
| `what-makes-results-comparable.md` | `limits/change-a-limit`, `analysis/comparable-results` |  |
| `what-testerkit-is.md` | `get-started/what-testerkit-is` |  |
| `when-a-unit-fails.md` | `analysis/failed-units` |  |
| `when-something-goes-wrong.md` | `configuration/validation`, `deployment/troubleshooting` |  |
| `where-a-limit-comes-from.md` | `limits/trace-a-limit` |  |
| `where-a-setting-comes-from.md` | `configuration/setting-precedence` |  |
| `where-your-data-goes.md` | `data/data-stores`, `data/data-directory` |  |
| `who-can-reach-testerkit.md` | `deployment/network-access` |  |
| `write-a-test.md` | `tests/tests`, `tests/write-a-test` |  |
| `yield-and-metrics.md` | `operator-ui/metrics`, `analysis/metrics`, `analysis/yield`, `analysis/defect-rates`, `analysis/pareto`, `analysis/process-capability`, `analysis/retest-rate`, `analysis/time-loss`, `analysis/asset-utilization`, `analysis/check-line-health` |  |
| `your-own-test-runner.md` | `integrations/test-harness` |  |

The HTML files beside the drafts (`docs-preview.html`, `page-mockup.html`, `page-mockup-compare.html`, `page-mockup-flaky.html`, `widgets.html`) are mock-ups of the look of a page. They hold no page text. Keep them until the site's page template is built, then delete.

The review files in `docs-redesign-reviews/` stay as the source of the findings. They are not page text.

### Pages of the current plan

Each page that docs-plan.md lists, and the pages here that take its place. The findings the plan attaches to a page ("Takes in", with its review codes) go to the pages named; where several are named, each finding goes to the page that owns the concept it is about.

| Plan page | Pages here |
|---|---|
| What TesterKit is | `get-started/what-testerkit-is` |
| Install | `get-started/install` |
| Quickstart | `get-started/quickstart` |
| Choose your starting point | `get-started/start-a-project`, `configuration/projects` |
| Add it to an existing pytest project | `get-started/existing-pytest-project` |
| TesterKit vs TestStand, OpenHTF, OpenTAP | `get-started/testerkit-vs-teststand`, `get-started/testerkit-vs-openhtf`, `get-started/testerkit-vs-opentap` |
| Learn 1. Measure a rail and judge it | `get-started/tutorial/plain-test`, `get-started/tutorial/saved-measurements` |
| Learn 2. Watch it fail | `get-started/tutorial/saved-measurements` |
| Learn 3. Swap in your driver | `get-started/tutorial/real-instruments`, `get-started/first-real-measurement` |
| Learn 4. Sweep the input voltage | `get-started/tutorial/limits-and-sweeps` |
| Learn 5. Move the settings into a sequence | `get-started/tutorial/sequence` |
| Learn 6. Describe the part | `get-started/tutorial/part` |
| Learn 7. Connect real instruments | `get-started/tutorial/station-and-fixture`, `get-started/tutorial/real-instruments` |
| Learn 8. Run it in production | `get-started/tutorial/profiles-and-phases` |
| Learn 9. Read the results | `get-started/tutorial/results` |
| Simple to advanced | `get-started/simple-to-advanced` |
| From test to result | `runs/run-lifecycle` |
| Runs, steps, vectors, measurements | `data/data-model` |
| Phases (two rows in the plan) | `profiles/phases` |
| Outcomes | `runs/outcomes` |
| Where a setting comes from (two rows in the plan) | `configuration/setting-precedence`, `configuration/base-definitions` |
| Parts, stations and fixtures | `parts/parts`, `stations/stations`, `fixtures/fixtures` |
| Sessions and runs | `data/sessions`, `runs/runs` |
| Where your data goes | `data/data-stores`, `data/data-directory` |
| Glossary | `reference/glossary` |
| Projects | `configuration/projects` |
| Sequences (two rows) | `sequences/sequences`, `sequences/write-a-sequence`, `sequences/steps` |
| Profiles (two rows) | `profiles/profiles`, `profiles/write-a-profile` |
| Parts (two rows) | `parts/parts`, `parts/describe-a-part` |
| Stations (two rows) | `stations/stations`, `stations/set-up-a-station` |
| Instruments | `stations/instruments` |
| Instrument definitions (two rows) | `stations/instrument-definitions`, `stations/write-a-definition` |
| Fixtures; Fixtures and wiring | `fixtures/fixtures`, `fixtures/wire-a-fixture` |
| Assets | `stations/assets` |
| Policies | `profiles/policies` |
| Limits (two rows) | `limits/limits`, `limits/set-a-limit`, `limits/comparators`, `limits/tolerances`, `limits/guardbands` |
| Characteristics | `parts/characteristics`, `parts/pins` |
| Sweeps (two rows) | `tests/sweeps`, `tests/sweep-a-condition` |
| Parameters | `sequences/parameters` |
| Dependencies | `sequences/dependencies`, `sequences/skips` |
| Failures and errors | `sequences/failures-and-errors`, `sequences/timeouts` |
| Retries (two rows) | `tests/retries`, `tests/retry-a-step` |
| Prompts; Operator prompts | `tests/prompts`, `tests/ask-the-operator`, `tests/automatic-answers`, `runs/answer-a-prompt` |
| Mocks; Mock instruments | `stations/mocks`, `stations/run-without-hardware` |
| Roles | `stations/roles` |
| Reservation | `stations/reservation` |
| Connections | `fixtures/connections`, `fixtures/use-connections` |
| Routes | `fixtures/routes` |
| Sites; Test several units at once | `fixtures/sites`, `fixtures/test-several-units` |
| Calibration | `stations/calibration`, `stations/track-calibration` |
| Capabilities; Capabilities and matching | `stations/capabilities`, `stations/matching`, `stations/check-a-match` |
| Inputs | `runs/required-inputs`, `limits/condition-names` |
| Units | `limits/units` |
| Data storage | `data/storage-settings`, `data/data-directory` |
| Write a test | `tests/tests`, `tests/write-a-test` |
| Record a value | `tests/measurements`, `tests/record-a-value`, `tests/inputs-and-outputs` |
| Limits that change with conditions | `limits/bands`, `limits/vary-a-limit` |
| Limits from a part spec | `limits/spec-limits`, `limits/derive-limits` |
| Reuse a sequence | `sequences/called-sequences`, `sequences/reuse-a-sequence` |
| Order, dependencies and stopping | `sequences/control-the-flow`, `sequences/setup-and-cleanup` |
| Test context | `tests/context` |
| Waveforms | `tests/waveforms`, `tests/capture-a-waveform` |
| Files and images | `tests/attach-a-file`, `data/files` |
| Live streams | `tests/stream-a-signal`, `data/channels` |
| Change a limit or a spec | `limits/change-a-limit`, `limits/trace-a-limit` |
| Find and address instruments | `stations/addresses`, `stations/find-instruments`, `stations/identity-checks` |
| Instrument drivers | `stations/drivers`, `stations/bring-a-driver`, `stations/recorded-calls` |
| Serial numbers and calibration | `runs/unit-identity`, `stations/assets`, `stations/calibration` |
| Shared instruments and switching | `fixtures/shared-instruments`, `fixtures/routes` |
| From datasheet to tests | `ai-agents/datasheet-to-tests` |
| Run tests | `runs/run-a-test`, `runs/run-selection` |
| Production runs | `profiles/production-setup`, `runs/required-inputs`, `deployment/go-live` |
| Operator UI tour | `operator-ui/tour` |
| Launch a test | `operator-ui/launch`, `operator-ui/operator-guide` |
| Watch a run live | `operator-ui/live` |
| Interactive sessions | `runs/bench-sessions`, `runs/use-the-bench` |
| Traceability | `data/traceability`, `data/trace-a-unit` |
| Build your own operator page | `operator-ui/custom-pages` |
| When a unit fails | `analysis/failed-units` |
| Find and read a run | `analysis/find-a-run` |
| Explore measurements | `analysis/explore-measurements` |
| Yield and metrics | `analysis/metrics`, `analysis/yield`, `analysis/defect-rates`, `analysis/pareto`, `analysis/process-capability`, `analysis/retest-rate`, `analysis/time-loss`, `analysis/check-line-health` |
| Compare two runs | `analysis/compare-runs` |
| Find flaky tests | `analysis/flaky-tests` |
| Read channel data | `data/read-channel-data` |
| Read events | `data/read-events` |
| Export results | `analysis/exports`, `analysis/reports` |
| Ask an agent about results | `ai-agents/ask-about-results` |
| Check the bench with a known unit | `analysis/reference-units` |
| AI agents | `ai-agents/index`, `ai-agents/connect-an-agent`, `ai-agents/agent-runs` |
| Results from LabVIEW, TestStand and scripts | `integrations/results-client`, `integrations/record-external-runs` |
| Your own test runner | `integrations/test-harness` |
| Grafana | `integrations/grafana` |
| Data warehouse | `integrations/data-warehouse` |
| Logs and external storage | `integrations/external-systems` |
| Send results to a TesterKit server | `integrations/server` |
| Stop a run safely | `runs/stop-a-run` |
| Keep, move and clean up your data | `data/manage-data` |
| Upgrade TesterKit | `deployment/upgrades` |
| When something goes wrong | `deployment/troubleshooting` |
| Set up a station PC | `deployment/station-pc` |
| Who can reach TesterKit | `deployment/network-access` |
| Run tests in CI | `deployment/ci` |
| Command line | `reference/cli` |
| Configuration files | `reference/project-file`, `reference/sequence-file`, `reference/profile-file`, `reference/part-file`, `reference/station-file`, `reference/fixture-file`, `reference/asset-file`, `reference/limit-fields` |
| pytest markers | `reference/pytest-markers` |
| Replication | `reference/replication` |
| The 31 reference pages "keep, trim to lookup" | the Reference topic and the Screen pages of Operator UI, as the published-page table above says |

Pages here that the plan has no page for: Examples (`get-started/examples`), Limits (`limits/index`), Limit functions (`limits/limit-functions`), Marks (`sequences/marks`), Signal groups (`parts/signal-groups`), Profiles and phases (`profiles/index`), Editor support (`configuration/editor-support`), Runs (`runs/index`), Run configuration (`data/run-configuration`), Time zones (`data/time-zones`), Refused runs (`data/refused-runs`), Background services (`data/background-services`), Analysis (`analysis/index`), Docs for agents (`ai-agents/docs-for-agents`), VS Code (`integrations/vs-code`), Deployment (`deployment/index`), Environment variables (`reference/environment-variables`), Run configuration file (`reference/run-config-file`).

## 7. Writing order

Batches are sized for one review each. Inside a batch the order is: concept pages, then their guides, then the landing. Each page is written, checked against the code and its contract, and corrected before the next one starts; that is the per-page loop the project's rules require. A page that waits is written when its wait ends and is left out of the sidebar until then.

| Batch | Pages | Why here | Waits |
|---|---|---|---|
| 0. Mechanics | no pages | Owner questions 1 and 2 decide the folders and addresses. Then: the viewer's fixed section list, the packaging rules for the wheel, the reference generator's paths, the redirects, the `summary` line, and the page kinds added to the style guide. | owner questions 1, 2 |
| 1. Pattern | Profiles and phases (8), plus Profile file and the Profiles screen | Four of its pages are written. Moving them into the contracts shows every page kind once: landing, concept, guide, reference, screen. The owner reviews the pattern before volume. | Phases (Y245 (any phase name runs undeclared; not on main)); Policies (Y260 wording in the product's messages (#219)) |
| 2. First steps | Get started except the lessons and the comparison pages (10); Tests (20) | A newcomer's first hour. Simple to advanced sets the stage order. | Install (owner question 5 (which operating systems the docs may promise)); TesterKit vs OpenHTF (owner question 6 (CLAUDE.md names an OpenHTF adapter; the source has none)) |
| 3. Limits and sequences | Limits (16); Sequences (15) | Stages two and three of the growth order. The Sequences concept has a draft. | Limits (limits rule Y230 (#85) for the error on a limit that cannot judge); Guardbands (owner question in docs-plan (a guardband on a one-sided limit; issue 3)); Spec limits (part shape); Derive limits from a part (part shape); Change a limit (part shape; limits rule); Sequences (Y259 `main:` (#220); until then the page uses `steps:`); Setup and cleanup (Y259 (#220)) |
| 4. Bench | Stations and instruments (22); Fixtures (8) | The Instruments concept has a draft. | nothing; Shared instruments (Y241 (until built, the fixture lists a connection for a shared instrument)) |
| 5. Parts and configuration | Parts (6); Configuration (7) | Parts waits as a whole; Configuration does not, and is written first. | Parts (part shape); Describe a part (part shape); Characteristics (part shape) |
| 6. Tutorial | the lessons in Get started (9) | Lessons link to the home of each term, so the homes come first. Each lesson is played back in an empty folder. | 5. The part (part shape (nominal and tolerance on a characteristic; decided 2026-11-16, not built)); 7. Profiles and phases (Y245 for the sentence that any phase name runs undeclared (not on main)); 9. Results (metrics rules (adopted 2026-12-22, not built)) |
| 7. Runs and deployment | Runs (14); Deployment (8) | From a working project to a line. | Stop a run (a `testerkit stop` command and a Stop button are not in main; write for what exists); Station PC (owner question 5 (operating systems)); Network access (owner question 8. Point 20 forbids publishing unfixed security gaps; the draft does. Not written until the owner decides) |
| 8. Data | Data (19) | Needed by Analysis. | Data directory (the owner's 2026-12-22 decision "shared store by default" changes this page when built) |
| 9. Analysis | Analysis (21) | Most of it waits for the counting rules; Find a run, Diagnosis, Comparable results, Explore measurements, Compare two runs, Flaky tests, Reports, Exports and Query from Python do not. | metrics rules for the rest |
| 10. Screens, agents, integrations | Operator UI (22); AI agents (8); Integrations (10) | Screen pages are short and alike; write them together with screenshots from one data set. | Datasheet to tests (part shape); TesterKit server (server release (held; owner question 7). `testerkit connect`, `testerkit forward` and `server.url` exist in main and have no page until then) |
| 11. Reference and closing pages | Reference (40); the three comparison pages; Troubleshooting; Glossary | The generator is changed to write one page per kind of file. Comparison pages, the glossary and troubleshooting link to pages that must exist. | Sequence file (Y259 (#220)); Part file (part shape); Metric definitions (metrics rules); Replication (server release (owner question 7); the published page stays as it is until then); owner question 6 |

**Waits used above:**

- **part shape:** `nominal` and tolerance on a part's characteristic. Decided 2026-11-16, not built.
- **limits rule:** Y230 (#85). Adopted, not built.
- **metrics rules:** which runs each metric counts. Adopted 2026-12-22, not built.
- **Y259 (#220):** a sequence's body is `main:`. Decided, not built; pages use `steps:` until then.
- **Y260 (#219):** the product's messages say "policy". Decided, not built.
- **Y245:** any phase name runs without being declared. Not on `main`: an unknown phase is still an error there.
- **Y241:** shared instruments without a connection entry. Not built.
- **server release**, **golden units design**, **owner questions**: held pages.

Every wait was checked against `main` at `7ae39de0`. Check again when the batch starts.

## 8. What the current plan and drafts got wrong

Said plainly, as the brief asks.

**The plan (docs-plan.md)**

1. **It rearranged the old pages; it did not start from the product.** Its sections "Build tests", "Set up the bench", "Run and operate" are the old how-to folders under new names. The pages inside were chosen by what already existed and what reviews found missing in it.
2. **The owner's "every configuration concept gets a page" was bolted on.** Section "3b Configuration concepts" adds a table of names beside the existing sections. Most rows have status "none" and no contract: no question, no sections, no reason, no example. Nothing says how a 3b page differs from the page of the same name in section 4 or 5.
3. **So concepts have two homes.** Phases, Limits, Sweeps, Sequences, Profiles, Parts, Stations, Fixtures, Retries, Instrument definitions and "Where a setting comes from" each appear twice. The table in section 6 shows them as "two rows". Point 12 asks for one.
4. **It has no rule for what a kind of page contains.** The style guide lists page types, but the plan's pages are not assigned to them, so a writer cannot tell whether "Limits" opens with a definition or with a task. That is why the same corrections kept being made page by page.
5. **Reasons are not attached to pages.** The plan lists review findings per page. It does not list the decision that gives each feature's why, so a writer has to find it or invent it. Point 4.
6. **The tutorial does not follow the examples.** "Learn" swaps in a driver at lesson 3 and reaches sequences at lesson 5, with stations after parts. The examples and Simple to advanced go: plain test, measurements, limits and sweeps, sequences, parts, station and fixture, profiles. Two progressions that disagree teach two orders. Point 5.
7. **Nobody with one board and one meter is served on the first day.** The way to a first real reading runs through lessons on simulated instruments, and instrument addresses come at lesson 7.
8. **The operator has no page.** "Launch a test" and "Watch a run live" are written for the engineer who built the project.
9. **Seven pages have no section** ("Section not settled"), among them stopping a run, upgrading and troubleshooting.
10. **One planned page needs a decision first.** It is held here (owner question 8).
11. **Data and analysis are thin.** One page for all metrics; none for the saved configuration of a run, time zones, refused run files, background services, diagnosis or the metric formulas.
12. **Several surfaces have no page at all:** MCP tools as a reference, environment variables, export formats, the run configuration file, VS Code, extension points, `testerkit docs`, `callable` limits, signal groups, UUT drivers, the launch request, recorded driver calls.

What the plan did well, and what is kept: its mapping of 306 review findings to pages (inherited through section 6), its list of waits, its "Phases first" order, and its questions for the owner.

**The drafts**

1. **Most mix kinds.** A draft named after a concept defines it, walks through a task, tabulates its settings and lists edge cases. The three newest drafts are the ones that hold one kind.
2. **32 of the 90 draft files use "somebody", "someone" or "one day"** to tell what a person does. Point 16.
3. **69 of them end with a section called "Good to know".** The name says nothing when read alone, and the section collects whatever did not fit. Point 13. Each item belongs in a named section, on another page, or nowhere.
4. **Only three have a section named "Related pages",** so the rule that a mention links to the home was not being applied.
5. **Terms arrive before their explanation,** and names in examples are not identified, as the owner's corrections show (the `psu` and `dmm` correction). No draft lists what its reader has already met; the contracts' "Needs" field is the fix.
6. **No draft says which way it opens.** Whether a page starts from the code without the feature or from the thing itself was left to each draft, and the owner had to settle it per page. Point 6 settles it by kind.
7. **Some drafts describe behaviour that has since changed.** The plan's own notes name them (for example a page that still says a production run is demoted).

**The published pages**

They are filed by Diátaxis folder, so one concept is spread over a concept page, a how-to and a tutorial lesson with three wordings. Tutorial lessons 10 to 12 are how-to pages with numbers. The reference for all configuration files is one generated page.

## 9. Questions for the owner

1. **Do the files move into topic folders?** This document proposes `docs/<topic>/<page>.md`, with the kind in the front matter, so the address, the sidebar and `testerkit docs show` all use the topic. It costs: the viewer's fixed list of five sections, the wheel's packaging rules, the generator's output paths, the paths inside the shipped skills and `testerkit init` templates, and a redirect for each of the 130 old addresses. The other choice keeps the five folders and builds the topic sidebar from a list. **Recommendation: move.** A sidebar that disagrees with the addresses has to be kept in step by hand, and agents read the addresses.
2. **Keep both the Tutorial and Simple to advanced, with the tutorial re-cut to the stages of the examples?** **Recommendation: yes.** Simple to advanced is the map on one page; the tutorial is the same route done by hand. The nine drafted lessons are reused, in the new order (section 6).
3. **Two words.** (a) "Measurement" or "reading": the drafts use both for the same thing. **Recommendation:** "measurement" for what is recorded and judged, "reading" for the number an instrument returns. (b) One word for a step that never ran, the same on screens, in the data and in the docs. **Recommendation:** "not run"; it needs a look at what the screens print today.
4. **Reasons that are not on record.** 53 pages have "no recorded reason" (listed in section 5): among them why sessions exist, why there are four stores and why these file formats, the environment and software-list capture, signal groups, reports and exports, the storage settings, the metric formulas' sources, and capability matching's design. **Recommendation:** the owner gives each in a sentence, recorded as a decision, before its page is written; a page is not held for it, but opens without a why until then.
5. **Which operating systems may the docs promise?** Install and Station PC cannot be written without it. **Recommendation:** name only systems on which the examples are run before each release.
6. **The OpenHTF adapter.** `CLAUDE.md` names it; the source has none. **Recommendation:** say on "TesterKit vs OpenHTF" that results come in through the results client, and correct `CLAUDE.md`.
7. **Server pages.** `testerkit connect`, `testerkit forward` and `server.url` are in `main`. **Recommendation:** hold the pages until the server is released, and keep the three names out of the command-line reference's sidebar group until then (they still appear in `--help`).
8. **The network access page.** **Recommendation:** hold it for now.
9. **Questions carried from docs-plan.md stay open,** among them a guardband on a one-sided limit, what is supported for copying data during a run, and where the "section not settled" pages go. This structure answers the last one: Runs, Data and Deployment.

## 10. Checks made on this design

### Five readers walked through the tree

| Reader | Walk | What broke | Change made |
|---|---|---|---|
| A new test engineer with one board and one meter | Get started, Quickstart, then looking for "my meter" | Every early page used simulated instruments; the first address was deep in Stations | **First real measurement** added to Get started; the Get started landing shows two paths |
| An engineer taking a working project to the line | Profiles and phases, then "what else?" | The steps were spread over Profiles, Runs, Stations, Data and Operator UI with no page that lists them | **Go live** added: a checklist whose every line links to a home |
| An analyst asking why a unit failed and what it was tested with | Analysis, Failed units | Nothing told which files and limits the run used | **Run configuration** added to Data; Failed units and the Analysis landing link to it, to Traceability and to Trace a limit |
| An operator | Operator UI | Every page assumed the reader built the project | **Operator guide** added, with no Python, YAML or pytest words |
| An AI agent choosing a page | `testerkit docs list` | Titles alone do not say which page answers a question | a one-line `summary` in every page's front matter, which is its question; **Docs for agents** added |

Still weak after the walks:

- The sidebar is long: 266 pages. It only works if topics are collapsed until opened and guides sit under their concept. If the site cannot nest three levels, Stations and instruments (22 pages) is the first topic to split.
- Sites are in Fixtures because the file that declares them is a fixture. A reader who thinks "run two units" looks in Runs; Runs links there, and the landing of Runs lists it.
- Prompts are in Tests, answering them is in Runs, the dialog is in Operator UI. Each is one home, but it is three places for one bench event.
- Concept pages of 400 to 700 words multiply clicks. That is the cost of one home per concept and short scrolls.

### The owner's points

| Point | Asked | Where it is built in |
|---|---|---|
| 1 | TofuPilot as the model; topic sidebar | 17 topics; each opens with a landing or its concept page; concept and child pages as on TofuPilot (principles 1, 6) |
| 2 | Comprehensive, with the missing explanation | coverage matrix; 18 pages the plan has no page for; each concept on its own page |
| 3 | Every configuration concept has a page, and so do running, data, analysis, operator and agent concepts | matrix sections for every file kind; 105 concept pages |
| 4 | A why for every feature, from the record | "Why" field in every contract; "no recorded reason" where there is none; question 4 |
| 5 | Simple to advanced, following the examples | topic order 2 to 8; tutorial re-cut; "Before this topic" on landings |
| 6 | The kind of page decides the approach | section 3: Lesson and Progression start from the code without the thing; Concept starts with the thing |
| 7 | Concepts grounded; no term before it is explained | Concept part 1; "Needs" field; principle 8 |
| 8 | Each name in an example is identified | rule for every kind (section 3); principle 9 |
| 9 | Everything TesterKit does with a file; instruments and stations apart | Concept part 4; `stations/stations` and `stations/instruments` are two pages |
| 10 | The reader is a test engineer | principle 11; notes on Run lifecycle, Operator guide |
| 11 | Link pytest | `get-started/pytest-basics`; principle 9 |
| 12 | One home | "Owns" field; matrix has one home per item; plan duplicates removed (section 8) |
| 13 | Noun section names, clear alone | checked by script: every section name in the contracts has at most three words; names were read for nouns |
| 14 | No comparisons outside "TesterKit vs" | Comparison kind; "never" lists |
| 15 | No counts, no special example names, no redundancy, no loose definitions | principle 13; Concept part 1 ("by what it is") |
| 16 | No scenes, no AI forms | principle 13; notes on the drafts that have them |
| 17 | Intro on every page; purpose of each topic; short pages | first-paragraph rule; "For" line per topic in section 2; length guides |
| 18 | No SQL; file formats documented | principle 14; `reference/run-file`; notes on Grafana, Data warehouse, Examples |
| 19 | Phases covered well; no policing of names | Profiles and phases topic of eight pages; Y245 wait stated |
| 20 | Nothing forbidden published; method carries over | principle 15, 17; held pages; question 8 |
| 21 | Settled words | principle 16; notes (UUT, vectors, role, definition, asset, policy) |

### What was checked by script

- Every link and every "Needs" entry in the contracts names a page that exists in the tree.
- Every one of the 130 published pages and the 90 draft files has a row in section 6.
- Every row of the coverage matrix names an existing page.
- Section names have at most three words.

Not checked: that each example runs, and that each claim in a "Why" field quotes its decision exactly. A writer opens the decision before using it.
