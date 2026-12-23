# Coverage check: the product

Lens: from code to docs. Code: checkout at 2ee6bd5f (src/testerkit). Plan and issue list: docs/_internal/explorations/docs-redesign.md.
Paths are under src/testerkit/ unless they start with docs/ or drafts/ (= docs/_internal/explorations/docs-redesign-drafts/).

How it was checked: the inventory was taken by importing the CLI, models, API app and public modules and by reading the source. Most claims were **read, not run**; what was run is marked "run". All 13 topic drafts were read. Of the published pages, only those named below were read; a "COVERED" on another page means its title and question own the subject, not that I checked its detail. The learn drafts 1-9 were not judged for detail.

Verdicts: COVERED, HIDDEN (page planned, its question does not say so), MISSING (new page), THIN (page exists, detail is missing), REFERENCE ONLY.

## 1. MISSING, ranked by harm

### 1.1 Keep, move and clean up your data (Run and operate)
Question: "How do I free disk space, back up, or move my results without losing any?"
- Commands: `data prune`, `import`, `promote`, `reindex`, `data index` (cli/data_cmd.py; rules in data/retention.py).
- Today this sits in docs/how-to/execution/managing-sessions.md, which the plan sends to "Interactive sessions". That is the wrong home.
- `prune` deletes for good. It works only on a folder set as `data_dir` in testerkit.yaml or inside the project (retention.py `_is_project_owned`). On the shared default folder it refuses. No page says so.
- No page mentions backup. No page says whether a network share is allowed. I found no code that answers it, so the owner has to.

### 1.2 Upgrade TesterKit (Run and operate)
Question: "What happens to my old results, and what must I update together?"
- After a data-format change old runs are skipped, not migrated, so they vanish from lists. Only docs/concepts/data/data-stores.md says so.
- Belongs here: `runs --refused`, `runs add-again`, `schema refresh`, mixed versions on one data folder, bench and server together.

### 1.3 Open the operator screens to other PCs (Run and operate)
Question: "How do I use the screens from another PC, who can then do what, and how do I start them at boot?"
- `serve` listens on 127.0.0.1 by default; `--host` opens it (cli reference only).
- There is no login in api/ or ui/. The same port has routes that start runs, answer prompts and write YAML (`POST /api/runs`, `/api/dialogs/{id}/respond`, `/api/save/...`). No page says this.
- `grafana serve` listens on 0.0.0.0 by default (grafana/cli.py:51). Two pages list the default; neither says it opens the results to the network.
- Nothing about starting at boot.

### 1.4 Send results to a TesterKit server (Connect other tools)
Question: "How do I connect this bench to a server and keep it uploading?"
- `connect` and `forward` are only in docs/reference/cli.md and docs/reference/data/replication.md. The planned "Logs and external storage" asks "How do I sync data out?" and is about your own copy job.
- Must say: enrol once; `forward` is meant to run as a standing service (cli/forward_cmd.py docstring), so it needs starting at boot; where the token is kept (`credentials` in the TesterKit home folder); the URL order --url, environment, testerkit.yaml, saved config; runs saved by the Python client are not uploaded.
- Publish only when the server is open to users. Until then the reference is enough.

### 1.5 When something goes wrong (Reference, or Run and operate)
Question: "I see this message, or my run isn't there. What now?"
- 85 messages in the code tell the user to do something (section 5.12). Most are good enough alone. The page is for what a message cannot fix: a run missing from the list, a refused run, a stuck background service (`daemon status`, `daemon restart`: cli.md only), a damaged index (`data index build --rebuild`), an instrument that does not answer.

### 1.6 Run tests in CI (Connect other tools)
Question: "How do I run these tests with no hardware and nobody there?"
- Parts are spread over operator-prompts, mock-mode, configuring-stations and pytest-existing. Needs mocks, `--auto-confirm`, what a prompt does when `CI` is set, `-n 0` with a sequence, and the exit-code caveat (issue 28).
- A section of "Run tests" is an acceptable alternative.

## 2. THIN, ranked by harm

| # | Harm | Page | Missing detail | Right answer in |
|---|---|---|---|---|
| 1 | Lost data | Results from LabVIEW, TestStand and scripts (docs/reference/runtime/client.md, docs/integration) | Nothing is saved until `run.finish()`. A script that crashes before it leaves no run. `run.abort()` saves nothing; the docs give it one table row | client.py `RunBuilder.finish`, `abort` |
| 2 | Lost data | Live streams (docs/how-to stream-live-channel) | Samples reach disk every 100 rows or 1 s, so a crash can lose the last part. A slow live view loses its oldest samples (queue 10,000) while the saved file stays whole | models/data_options.py; data/channels/store.py `push_drops` |
| 3 | Lost data | Data clean-up (managing-sessions.md) | `prune` refuses on the shared folder. The page says events not yet uploaded are kept, but not what follows: a bench that never uploads never frees its events, and `prune` prints no reason. (Runs on such a bench do prune by age, as the page says) | data/retention.py lines 119-147, 232-252, 702 |
| 4 | Hang | drafts/order-dependencies-and-stopping.md | `timeout_seconds`: no limit unless you set one; must be above 0; the clock pauses at a prompt; `finally` blocks are not limited; on Windows it takes effect only when Python code next runs, so a blocked instrument read is not cut off | execution/step_timeout.py |
| 5 | Hang | docs/reference/configuration.md | `on_error` and `timeout_seconds` are missing from the sequence and step key tables | models/test_config.py |
| 6 | Wrong conclusion | drafts/serial-numbers-and-calibration.md | It says the run knows which meter tested a unit, not where to look. The results page does not show it and `show` lists none (issue 58). It is in the HDF5 export and the saved run file. Also missing: `testerkit asset cal`, and the 30-day warning | data/exporters/hdf5.py `_INSTRUMENT_ATTRS`; instruments/lifecycle.py |
| 7 | Wrong conclusion | Instrument drivers (custom-drivers.md) | Driver calls are recorded by method name: `measure_ read_ get_ query_ fetch_` as readings, `set_ write_` as settings, `configure_ setup_ init_` as set-up. Any other name is not recorded, silently. For the general observer; known libraries have their own | instruments/observers/generic.py |
| 8 | Wrong conclusion | Export results | What each format leaves out: instruments, limits, waveforms, run inputs, attempts; what an empty run gives (issue 61); STDF is always marked production (issue 68) | data/exporters/ |
| 9 | Wrong conclusion | Results from LabVIEW | The client's test phase is a label; nothing is checked. Examples use `production` | client.py |
| 10 | Confusing | Traceability; docs/reference/cli.md | `testerkit sbom` lists the packages installed now, not at the time of the run (bug 1) | sbom.py `generate_cyclonedx` |
| 11 | Confusing | docs/reference/configuration.md | No section for `session:`, `channels:`, `files:`, `stream:`, `server:`. Defaults: a session is closed after 900 s of silence plus 300 s grace | models/data_options.py, models/project.py |
| 12 | Wasted time | docs/how-to/data/capture-waveform.md | Says the channel page thins above 1,000 points; the setting is 20,000 | models/data_options.py:89; ui/pages/channels/detail.py |
| 13 | Wasted time | docs/integration/data/logging.md, docs/reference outputs.md | Paths say `runs/{date}`; pytest runs are in `runs/runs/{date}`, so a copy job written from the page finds none | data folder layout |
| 14 | Wasted time | Export results | Your own report template: `-t name` reads `reports/templates/<name>.html` in the folder you run from. No page says so, or lists the fields | reports/core.py:401-425 |
| 15 | Wasted time | docs/reference/data/replication.md | Says TesterKit ships no upload loop, then documents `testerkit forward` | cli/forward_cmd.py |
| 16 | Wasted time | docs/reference/cli.md:880 | Documents `TESTERKIT_SKIP_DAEMON_NOTIFY`. No source file reads it | search of src/ and tests/conftest.py |

SQL still taught on published pages (against the docs rule): traceability, Grafana, lakehouse, logging, multi-uut, tutorial 09, and "Query by phase" in cli.md. The traceability page also imports from `testerkit.analysis`; the public module is `testerkit.queries`.

## 3. HIDDEN: extend the page's question

| Page | Add |
|---|---|
| Traceability | The software a run used: `show --env`, `sbom`; everything about one unit: the UUTs screen |
| Production runs | `phases.<phase>.require` and its seven checks; `required_inputs` (each becomes a `--<name>` option) |
| Sequences, or Configuration files | `testerkit validate` and editor completion (`schema export`, `schema refresh`). Neither has a home |
| Serial numbers and calibration | `asset list`, `asset show`, `asset cal` |
| Find and read a run | Refused runs; stopped and unfinished runs |
| Export results | Report formats and your own template |
| Instrument drivers | What is recorded from your driver without any code |
| Instrument drivers | Teach discovery about your own bus (`testerkit.discovery`) and recording about your own library (`testerkit.observers`). Neither is documented. One section |
| Run tests | Ctrl-C and Ctrl-\; on Windows a stop ends the sites without cleanup |
| Parts | Several revisions of one part, and how `--uut-revision` picks |
| Limits that change with conditions | `dimensions:` and `units:` in testerkit.yaml |
| AI agents | Run a sequence or profile without saving it; answer prompts with `testerkit dialogs`; which tools can start a run |
| Choose your starting point | `init --discover`, `new-test` |
| Stations | `timezone:` and what a "station day" is in metrics |
| Launch a test | The Tests and Sequences screens |

## 4. Would not write

| Not written | Why |
|---|---|
| Page for `benchmark` | Nobody's question; option table is enough |
| Pages for buffer and queue settings, daemon variables | Defaults fit; one table in Configuration files |
| Guide to the roughly 45 `forward` options | One "you need only these" line, then the table |
| `data index` epochs | Internals; only `--rebuild` belongs in "When something goes wrong" |
| Replication functions | For people who build a server |
| Internal variables (`_TESTERKIT_*`, shared instrument, inline) | The code itself says not to set them |
| `set_prompt_handler`, enum and save routes, designer internals | Reference at most |
| `docs list/show`, `setup show` | One line each |
| Page on writing SQL against the data | Against the docs rule; the file format stays in Reference |

## 5. Full inventory

### 5.1 Commands (cli/)

| Command | Verdict | Page |
|---|---|---|
| init, new-test | HIDDEN | Choose your starting point |
| serve | MISSING | 1.3; basic use COVERED in Operator UI tour |
| runs | COVERED | Find and read a run |
| runs --refused, runs add-again | HIDDEN | Find and read a run; 1.2 |
| show (-f, -v, --utc) | COVERED | Find and read a run; Export results |
| show -t | THIN 14 | Export results |
| show --env, sbom | HIDDEN, THIN 10 | Traceability |
| export (csv json stdf hdf5 tdms mdf4) | THIN 8 | Export results |
| metrics summary, pareto, ppk, retest, time-loss, trend | COVERED | Yield and metrics |
| discover | COVERED | Find and address instruments |
| station setup, check, list, show | COVERED | Stations |
| fixture setup, check, list, show | COVERED | Fixtures and wiring |
| part list, show | COVERED | Parts |
| profile list, show | COVERED | Profiles |
| sequence list, show | COVERED | Sequences |
| instrument new, list, show, datasheet | COVERED | Instrument definitions |
| asset list, show, cal | HIDDEN | Serial numbers and calibration |
| validate | HIDDEN | Sequences or Configuration files |
| schema export, refresh | HIDDEN | same |
| dialogs list, answer | COVERED | Operator prompts (draft) |
| connect, forward | MISSING | 1.4 |
| data prune, import, promote, reindex | MISSING | 1.1 |
| data index build, list, prune, rm | REFERENCE ONLY | `--rebuild` in 1.5 |
| daemon status, restart, stop | MISSING | 1.5 |
| grafana serve, setup, export | COVERED | Grafana; add the 0.0.0.0 warning |
| mcp serve, setup (claude-code, claude-desktop, cline, codex, copilot, cursor) | COVERED | AI agents |
| setup show, docs list, docs show, benchmark | REFERENCE ONLY | Command line |

### 5.2 pytest options

| Option | Verdict | Page |
|---|---|---|
| --uut-serial, --uut-part-number, --uut-revision, --uut-lot-number, --operator | COVERED | Production runs; revision choice HIDDEN in Parts |
| --uut-serials, --site | COVERED | Test several units at once |
| --station, --station-serial, --fixture, --fixture-serial | COVERED | Stations; Fixtures and wiring |
| --sequence, --no-sequence, --test-profile, --no-test-profile | COVERED | Sequences; Profiles |
| --test-phase, --<required input> | HIDDEN | Production runs |
| --mock-instruments, --no-mock-instruments | COVERED | Mock instruments |
| --auto-confirm | COVERED | Operator prompts; 1.6 |
| --data-dir | COVERED | Where your data goes |
| --part (retired) | REFERENCE ONLY | none |

### 5.3 YAML files and keys (models/)

| File: keys | Verdict | Page |
|---|---|---|
| instrument: id, manufacturer, model, driver, interfaces, channels, base | COVERED | Instrument definitions |
| instrument: capabilities, bands, accuracy, resolution, controls, conditions | COVERED | Capabilities and matching |
| part: pins, characteristics, signal_groups, base, revision | COVERED | Parts; Limits from a part spec. Revision HIDDEN |
| station: hostname, base, instruments, mock, mock_config, resource_name, serial_number | COVERED | Stations; Mock instruments |
| station: timezone | HIDDEN | Stations |
| fixture: connections, sites, route (settling_ms), uut_resource_name, serialized | COVERED | Fixtures and wiring; Shared instruments and switching |
| asset: serial_number, cal_due, cal_last, cal_certificate, cal_lab, location | COVERED | Serial numbers and calibration |
| project: data_dir | COVERED | Where your data goes |
| project: default_station, _fixture, _sequence, _profile, mock_instruments | COVERED | Where a setting comes from |
| project: phases, required_inputs | HIDDEN | Production runs |
| project: dimensions, units | HIDDEN | Limits that change with conditions |
| project: server | MISSING | 1.4 |
| project: session, channels, files, stream, multi_site | REFERENCE ONLY, THIN 11 | Configuration files |
| profile: all keys | COVERED | Profiles |
| sequence: roles, reserve, setup, steps, cleanup, action, prompt, sequence (call), params | COVERED | Sequences; Reuse a sequence |
| sequence: on_fail, on_error, timeout_seconds | THIN 4, 5 | Order, dependencies and stopping |
| sequence: limits, sweeps, retry, prompts, mocks, auto_answers, marks | COVERED | the page named after each; marks in Sequences |

### 5.4 Markers

| Marker | Verdict | Page |
|---|---|---|
| testerkit_limits, _sweeps, _mocks, _retry, _prompts, _auto_answers | COVERED | Limits; Sweeps; Mock instruments; Retries; Operator prompts |
| testerkit_characteristics | COVERED | Limits from a part spec |
| testerkit_connections | COVERED | Fixtures and wiring |

### 5.5 Fixtures

| Fixture | Verdict | Page |
|---|---|---|
| verify, measure, observe, limits | COVERED | Record a value; Limits |
| vectors | COVERED | Sweeps |
| context | COVERED | Test context |
| stream | COVERED, THIN 2 | Live streams |
| prompt | COVERED | Operator prompts |
| instrument, instruments, per-role fixtures, station_config | COVERED | Stations; Instrument drivers |
| instrument_records | REFERENCE ONLY | pytest |
| pins, routes, connections, fixture_config, uut, part | COVERED | Fixtures and wiring; Parts |
| fixture_manager, mock_instruments | REFERENCE ONLY | pytest |
| run_context (removed, raises) | REFERENCE ONLY | none |

### 5.6 Python

| Name | Verdict | Page |
|---|---|---|
| verify, measure, observe, stream, Limit, Outcome, Waveform, XYData, Mock | COVERED | Record a value; Outcomes; Waveforms; Mock instruments |
| linear, logarithmic, repeat | COVERED | Sweeps |
| connect | COVERED | Interactive sessions |
| TesterKitClient, start_run, step, vector, finish, abort | THIN 1, 9 | Results from LabVIEW |
| TestHarness (step, run_vector, run_with_retry, run_all, prompt) | COVERED | Your own test runner |
| Context methods | COVERED | Test context |
| queries: RunsQuery, StepsQuery, MeasurementsQuery | COVERED | Section 7; full list in Python |
| queries: EventStore | COVERED | Read events |
| channels: declare, write, write_many, stream, latest, live, window, query | COVERED | Live streams; Read channel data |
| files: write, stream | COVERED | Files and images |
| ui: all ten | COVERED | Build your own operator page |
| prompts: ask, auto_answer, errors | COVERED | Operator prompts |
| prompts: set_prompt_handler, get_prompt_handler | REFERENCE ONLY | undocumented today |
| replication functions | REFERENCE ONLY | Stored data |
| entry points testerkit.discovery, testerkit.observers | HIDDEN | Instrument drivers |

### 5.7 HTTP routes (/api)

All are REFERENCE ONLY (HTTP and MCP) except what a page must explain:

| Route | Extra page |
|---|---|
| POST runs, dialogs/{id}/respond, save/{type}/{id}, new/{type} | 1.3 (no login) |
| runs, runs/refused, try-adding-again, /measurements, /steps, /steps/tree, /ref, /status | Find and read a run |
| sessions, events, active | Read events |
| channels, channels/_recent, files, files/catalog | Read channel data; Files and images |
| parts, stations, fixtures, profiles, sequences, instruments, assets, match, discover | section 5 pages |
| metrics/*, input-set routes, measurement-identities, station-day-label | Yield and metrics; Explore measurements |
| schema, validate, enum, enum-reference, open, read, docs, redoc, openapi.json | none |

There is no route to submit a finished result. "Results from LabVIEW" must say so: use the Python client.

### 5.8 MCP tools

| Tools | Verdict | Page |
|---|---|---|
| project, discover, match, run, run_status, dialogs, open, schema | COVERED | AI agents. Say that run starts a real run |
| runs, steps, metrics, channels, events, sessions, files | COVERED | Ask an agent about results |
| measurement_identities, input_sets, input_set_cells, input_set_days, input_set_values, station_day_label | HIDDEN | Ask an agent about results |
| prompt datasheet_to_test | COVERED | From datasheet to tests |

### 5.9 Screens

| Screen | Verdict | Page |
|---|---|---|
| / , sidebar | COVERED | Operator UI tour |
| /launch; /live/{id} | COVERED | Launch a test; Watch a run live |
| /results, /results/{id} (Overview, Steps, Measurements, Timeline, UUT History) | COVERED | Find and read a run |
| /metrics (Yield, Pareto, Ppk, Retest, Time loss, Assets) | COVERED | Yield and metrics; name the Assets tab |
| /explore | COVERED | Explore measurements |
| /channels, /events, /files | COVERED | Read channel data; Read events; Files and images |
| /uuts | HIDDEN | Traceability |
| /tests, /sequences | HIDDEN | Launch a test |
| /profiles, /parts, /stations, /fixtures, /instruments (list, new, edit) | COVERED | page of each entity |
| /instruments/{id} SCPI Commands and Simulation tabs | REFERENCE ONLY | Operator UI screens |
| /designer | REFERENCE ONLY | Operator UI screens |
| Your own page (testerkit.ui) | COVERED | Build your own operator page. The page is detailed; the module's own docstring is wrong (bug 4) |

### 5.10 Environment variables

| Variables (TESTERKIT_ prefix) | Verdict | Page |
|---|---|---|
| HOME | COVERED | Where your data goes |
| UUT_*, FIXTURE_SERIAL, TEST_PHASE, TEST_PROFILE, MOCK_INSTRUMENTS, AUTO_CONFIRM | REFERENCE ONLY | Command line; one line in 1.6 |
| SERVER_URL, TOKEN | MISSING | 1.4 |
| FORWARD_*, LIVE_* | REFERENCE ONLY | Command line |
| FILES_BACKEND, CHANNELS_SYNC_PUSH, UTC, DAEMON_IDLE_TIMEOUT, DAEMON_SPAWN_TIMEOUT, MEASUREMENTS_*_LIMIT | REFERENCE ONLY | Command line |
| DAEMON_CPU_CAP, RUN_ORPHAN_TIMEOUT (900 s) | REFERENCE ONLY | undocumented; add to the table |
| RUNS_DAEMON_DEBUG, MARKER_NAMES, REWRITER_TAG, STATUS_FILE, internal ones | none | do not document |
| SKIP_DAEMON_NOTIFY | none | remove from cli.md (THIN 16) |

### 5.11 Exports, extras, skills, examples

| Item | Verdict | Page |
|---|---|---|
| csv, json, stdf, hdf5, tdms, mdf4 | THIN 8 | Export results |
| Reports html, pdf, json, csv | COVERED | Export results |
| Extras: pdf, stdf, hdf5, tdms, mdf4, all-exporters | HIDDEN | Export results (one install table) |
| Extras: ni, lxi, pymeasure | HIDDEN | Find and address instruments; Instrument drivers |
| Extras: grafana, sbom, benchmark | COVERED / REFERENCE ONLY | Grafana; Command line |
| 10 Grafana dashboards | COVERED | Grafana |
| 12 shipped skills (analysis, capture, data, datasheets, debug, interactive, mocks, parts, profiles, sites, stations, tests) | COVERED | AI agents; list in HTTP and MCP |
| Examples 01 to 12 | HIDDEN | Some pages link one; I found no page that lists them all. Link each from its topic page; list in Quickstart's "next" |
| examples/interactive_station.py | HIDDEN | Interactive sessions |
| examples/scripts (demo_duckdb.py, demo_queries.sql, query_results.py) | none | They teach SQL; do not link, replace with the query API |

### 5.12 Messages that tell the user to act (85)

| Group | Verdict | Page |
|---|---|---|
| Station, fixture or part not chosen (`--station`, `--fixture`, `default_fixture`, `--uut-part-number`, `--uut-revision`) | HIDDEN | Run tests: how each is picked |
| Conflicts between `--sequence`, `--no-sequence`, `--test-profile`, `--test-phase`, inline ones | COVERED | Profiles; Sequences |
| Several sites (`--uut-serials` formats, counts, names, `--site`) | COVERED | Test several units at once |
| Fixture serial, wrong fixture, cabling | COVERED | Fixtures and wiring; Serial numbers and calibration |
| Sequence under xdist: `-n 0` | HIDDEN | Sequences; 1.6 |
| `auto_answer` missing | COVERED | Operator prompts |
| Missing extra (pdf, hdf5, tdms) | HIDDEN | Export results |
| Index, epoch, refused runs, promote, import | MISSING | 1.1, 1.2, 1.5 |
| connect, forward, token, expired code | MISSING | 1.4 |
| "Next:" hints from init, station setup, fixture setup, setup | COVERED | the message is enough |

## 6. Product bugs not in the issue list (1 to 68)

1. **Wrong record.** `testerkit sbom <run>` says it exports the run's software environment, but lists the packages installed on this machine now (sbom.py `generate_cyclonedx` calls `_installed_packages()`). Read, not run.
2. **Lost data.** `run.abort("reason")` in the Python client saves nothing, by design per its docstring, and also throws the reason away: the argument is never used (client.py:347-358). Read, not run. Whether an aborted unit should leave a run is a question for the owner.
3. `testerkit data prune` on the shared data folder ends in a Python traceback (`PermissionError: Refusing to prune`). cli/data_cmd.py catches only `ValueError`. Run, as a dry run on an empty folder outside a project.
4. Events are never pruned on a bench that never uploads, and `prune` does not say why (data/retention.py:241-252, 702). Read, not run.
5. `forward` tells the user to run `testerkit connect <web-app-url>`, but `connect` takes the address only as `--url` (cli/forward_cmd.py:3654, cli/connect_cmd.py:151). Read, not run.
6. The `testerkit.ui` docstring example binds to `"latest"`, which docs/ says does not work (ui/__init__.py). Read, not run.
7. `TESTERKIT_SKIP_DAEMON_NOTIFY` is documented and does nothing. The repo's own CLAUDE.md relies on it too. By search.
