# Changelog

All notable changes to TesterKit are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Pre-1.0 note: the public API is unstable. Breaking changes are possible in any
0.x release and will be called out in this changelog.

## [Unreleased]

### Added

- The run list can be asked for one project ([#462](https://github.com/pragmatest-dev/testerkit/issues/462)). `testerkit runs`, `GET /api/runs`, `testerkit_runs` and `RunsQuery` take `project_name` and `git_remote`, and the **Results** screen has a **Project** filter. A name matches without regard to capitals, and the SSH and HTTPS addresses of one repository match. With both, a run that saved no address counts by its name; `git_remote` without `project_name` gives only the runs that saved no project name: runs of named projects are left out.
- A filter with several choices, such as **Project** on **Results**, keeps its height when one value is chosen, and no longer says "All projects" under it then.
- Runs are found by serial number and by instrument ([#165](https://github.com/pragmatest-dev/testerkit/issues/165), Y424). `testerkit runs`, `GET /api/runs`, `testerkit_runs` and `RunsQuery` take `instrument_role` and `instrument_serial_number`, and the **Results** screen has fields for them, for the unit's serial number and for the dates. A value matches the whole number and `*` stands for any characters (`A-1*`), also in `uut_serial_number`. Upper and lower case differ, and the instrument filters leave out mocks.
- A run's **Measurements** table has an **Inputs** column when the run has inputs, showing the ones that differ between the readings of a step, a retry first; hover shows all, and on a phone a tap does ([#436](https://github.com/pragmatest-dev/testerkit/issues/436)). The **Vectors** column of **Steps** counts a step's vectors, and the row of one vector names it after the step.
- The **Results** table puts the runs of one launch with several sites under one line, which folds and opens all sites; it starts folded when every site passed or ended done ([#388](https://github.com/pragmatest-dev/testerkit/issues/388)).
- **Launch Test** has a serial number field per site when the fixture has several; Enter goes to the next, and a number given twice is marked before the start ([#388](https://github.com/pragmatest-dev/testerkit/issues/388)).
- A run's page shows a run while it goes on ([#388](https://github.com/pragmatest-dev/testerkit/issues/388)): the current step and how many are done, the step in progress as a row of **Measurements**, operator questions, what pytest printed (**Output**), and on **Files** each file being written with `testerkit.files.stream`. It opens on **Measurements** while the run goes on.
- A prompt can show a picture: `image:` in a sequence's `prompt:` step and in a test's `testerkit_prompts` marker names a file in the project ([#377](https://github.com/pragmatest-dev/testerkit/issues/377), Y218). The operator screens show it, the terminal prints its path, and an AI agent gets it with the prompt. PNG, JPEG, GIF and WebP pictures are accepted. One that is missing or can't be shown is an error before the first step, also in `testerkit validate`. See [Pictures](docs/tests/prompts.md#pictures).
- A prompt's picture is saved once for each data folder, in `files/_content/`, not once for each run ([#376](https://github.com/pragmatest-dev/testerkit/issues/376), Y218). `testerkit data prune` leaves it alone, and now removes, after a day, the part files that a stopped save left there.
- The operator UI can be dark. The last line of the sidebar chooses **Device**, **Light** or **Dark**; it starts on Light, and the browser remembers the choice. A page of your own with fixed colours can be hard to read in dark: use the [named colours](docs/operator-ui/custom-pages.md#colours-and-fonts).
- `channels.query` for a name that no channel has warns `No channel named "..."`, and `EventStore.events` for an event type that doesn't exist warns `No event type named "..."` ([#160](https://github.com/pragmatest-dev/testerkit/issues/160), Y432). The answer stays empty.
- `channels.query(start=, end=)` and the `since=` of `EventStore.events`, `sessions` and `on_event` also take a time as text, such as `"2026-12-24"`; without an offset it is UTC ([#160](https://github.com/pragmatest-dev/testerkit/issues/160)).
- `prompt` with a name that no marker declares shows the marker to write ([#160](https://github.com/pragmatest-dev/testerkit/issues/160)).
- The top bar of the operator UI shows the git branch of the project. When it changes under unsaved changes, it turns amber, the editor names both branches, and **Save** says which branch the changes go to ([Another git branch](docs/operator-ui/editing.md#another-git-branch)). Before, they were saved on the other branch without a word.
- An open list of stations, parts, fixtures, instruments, tests, sequences or profiles is drawn again when a file of the project changes, with its filter, sorting and page kept.
- Fixtures `inputs`, `outputs`, `configure` and `run`: the parts of `context` of the same name (Y395).

### Fixed

- The newest samples of a channel are in every answer: when two queries came at the same moment, one of them could miss them for an instant.
- Ctrl-\ records the end of the run, and gives the instruments their full time to disconnect, also when the computer's clock is set forward meanwhile. Before, the process could end too early; the run was then recorded as aborted a little later.
- A runs, events or channels service that starts again answers once it has read the files written to disk while none ran; before, the first answers could hold only a part ([#457](https://github.com/pragmatest-dev/testerkit/issues/457), [#454](https://github.com/pragmatest-dev/testerkit/issues/454), Y335).
- Samples a `channels.stream` sink still holds are saved when the session ends before its block does ([#452](https://github.com/pragmatest-dev/testerkit/issues/452)). A write to a channel store that is closed raises `RuntimeError`; before, the samples were lost without a message. A block that a sink's timer could not save, such as text mixed with numbers, raises at the sink's next `write` or `close`.
- Several processes of one session that record the same channel, such as the workers of a launched run with `-n`, each keep all their samples ([#198](https://github.com/pragmatest-dev/testerkit/issues/198)). Before, one overwrote the other's file. Each has its own files, and the Channels chart draws a line for each.
- Runs saved with `TesterKitClient` record the project's name and its git commit, branch and repository address, as pytest runs do, so the project filters find them ([#462](https://github.com/pragmatest-dev/testerkit/issues/462)).
- A run stays in the list of runs while a step is retried ([#460](https://github.com/pragmatest-dev/testerkit/issues/460)); before, it was missing from the retry until it ended.
- An instrument no longer stays **In Use** on a page of your own after the process that connected it was killed ([#456](https://github.com/pragmatest-dev/testerkit/issues/456)).
- The **Files** screen shows a file that is being written with `testerkit.files.stream` as live also when the screen is opened after it was started, and a file whose session ended while it was being written says **not closed**, there and on a run's page, whose **Files** tab reads the same list ([#360](https://github.com/pragmatest-dev/testerkit/issues/360)).
- `observe(name, recording)` links what the test or vector recorded, not the whole channel of the session and not only one sample ([#126](https://github.com/pragmatest-dev/testerkit/issues/126), Y423). The link has `sample_offset` and `sample_count`; links saved before stay valid. A link to something recorded before the test stays as given.
- A list of lists, such as `[[1, 2], [3, 4]]`, is saved as it is by `observe` and `channels.write`; before, the second list was read as the time between samples and the call failed. `([samples], seconds)` still gives the time.
- `testerkit data prune` keeps the events of a run that has no saved run file, also when they were sent, and deletes the other event files of that day ([#58](https://github.com/pragmatest-dev/testerkit/issues/58)). They are the only record of the run. The files and channels of its session are kept with them.
- `testerkit data prune` keeps a run's `packages.json` as long as the run ([#195](https://github.com/pragmatest-dev/testerkit/issues/195)).

### Fixed in the Grafana dashboards

- **Asset Utilization** names the instrument in its panels of activity, sessions and recent operations ([#466](https://github.com/pragmatest-dev/testerkit/issues/466)). Before, the name was empty for a connection or a reservation. The column **method**, which only the calls of 0.7 filled, is gone. Run `testerkit grafana setup` again.
- **First-Pass Yield Over Time** is the first-pass yield, as `testerkit metrics yield` counts it ([#134](https://github.com/pragmatest-dev/testerkit/issues/134), Y420). It was the share of runs that passed, so the line on an existing dashboard changes once `testerkit grafana setup` has run again.
- The number that was called **Overall Yield** is **Pass Rate**, and **Yield by hostname and station definition** is **Pass rate by hostname and station definition**. Both count the runs that passed, failed or errored.
- Choosing a phase, part, station, event type or instrument at the top of a dashboard filters its panels; before, they showed an error. Each pie shows one slice for each row.
- `testerkit grafana setup` gives an existing data source the new address and says so. `testerkit[grafana]` installs `python-dateutil`, which the data server needs.

### Fixed in the pages of `testerkit serve`

- The part, instrument and fixture pages show what their file says: a characteristic's bands and an instrument's signals with each value, accuracy and unit, and a fixture's sites with their connections. **Launch Test** on a test's page keeps the test ([#163](https://github.com/pragmatest-dev/testerkit/issues/163)).
- The notice about runs that can't be listed on **Results** is headed with how many are missing, its table shows the cause, and its button is **Recover**. The notice, the reasons and the command say "listed" where they said "added", name a full disk, and give the cause on the page without a folder path. A run listed as aborted whose real end could not be saved is not counted as missing: it has its own line, and `end_not_saved` in the HTTP API and the AI tools ([#239](https://github.com/pragmatest-dev/testerkit/issues/239)).
- The lists of values come from their source ([#244](https://github.com/pragmatest-dev/testerkit/issues/244)). The **Event type** filter of **Events** offers every type, not 15, and can be searched. The **Phase** lists of **Metrics**, **Measurements** and the profile editor offer `development`, the project's `phases:` and the phases of the saved runs, and a phase named in the address is kept. The pages no longer listen for `instrument.read`, an event removed in 0.2.0.
- Nothing says **Ready** any more on the Dashboard's station cards or for an instrument on a station's page, where nothing was checked ([#274](https://github.com/pragmatest-dev/testerkit/issues/274)). `testerkit station check` checks a station.
- A part's **Stations** page says **Compatible**, not **Ready**, for stations that only matched the part's capabilities ([#163](https://github.com/pragmatest-dev/testerkit/issues/163), [#274](https://github.com/pragmatest-dev/testerkit/issues/274)).
- **Pass Rate (page)** on **Results** counts only runs that passed, failed or errored, and is rounded instead of cut off ([#273](https://github.com/pragmatest-dev/testerkit/issues/273)).
- A click on a column heading of **Results** and **UUTs** sorts all rows, not only the page ([#273](https://github.com/pragmatest-dev/testerkit/issues/273)). **Ended** sorts too. **Steps** of Results no longer has an arrow. The order is in the address.

### Changed

- **Breaking:** a channel file holds a record (a dict sample) whole, as one [struct](https://arrow.apache.org/docs/python/data.html#struct-arrays) column `value`, instead of a column for each field. A script that opens channel files itself reads `value.volts` where it read `volts`. A field can have any name: one called `received_at`, `sampled_at`, `session_id`, `driver_method`, `sample_offset` or `sample_interval_seconds` took the place of TesterKit's own column, or was refused, and is now saved as written. Files saved before are read as they are, and `testerkit forward` sends what it sent.
- **Breaking:** PyArrow 21 or later is needed, to read together record files whose fields differ.
- **Breaking:** Python uses the names of the saved data ([#229](https://github.com/pragmatest-dev/testerkit/issues/229), [#230](https://github.com/pragmatest-dev/testerkit/issues/230), [#236](https://github.com/pragmatest-dev/testerkit/issues/236), Y278). Change your scripts. An old keyword or an old field name, passed or read, is an error that gives the new one. The rows of the metrics have the new names also in the answers of the HTTP API and the AI tools and in `--json`, where a program that reads them has to change. Saved data, requests, the column headings and the commands' options stay as they are.
- **Breaking:** the last saved names and answers that said one thing in two ways have one name ([#466](https://github.com/pragmatest-dev/testerkit/issues/466)):

  | Where | Old | New |
  |---|---|---|
  | events `step.*` | `retry` | `step_retry` |
  | events `vector.*`, `measurement.recorded` and `output.recorded` | `retry` | `vector_retry`; `output.recorded` has `step_retry` too |
  | the CSV and JSON export and the CSV report | `retry`, the attempt of the step or of the vector | `step_retry` and `vector_retry` |
  | events `route.closed` and `route.opened` | `connection_name` | `fixture_connection` |
  | events `instrument.connected`, `.disconnected`, `.identity_verified`, `.reserved` and `.released`, and the table of `testerkit events` | `role` | `instrument_role` |
  | the step of a paused run, over HTTP and MCP | `retry`, the attempt of the vector or of the step | `step_retry` and `vector_retry` |
  | `ParquetBackend.get_vectors` | `retry` | `vector_retry` |
  | the unit in the JSON export and in `testerkit show -f json` | `uut.serial` | `uut.serial_number` |
  | event `instrument.identity_verified`, in `expected` and `actual` | `serial` | `serial_number` |
  | the answers of `testerkit discover --json`, the HTTP API and the MCP tool, and `InstrumentInfo` in Python | `serial` | `serial_number` |
  | filter of events: HTTP, MCP, Python and `testerkit events` | `role`, `--role` | `instrument_role`, `--instrument-role` |
  | answers about matching, requirements and capabilities | `part_id`, `station_id`, `fixture_id` | `part_definition`, `station_definition`, `fixture_definition` |
  | a channel in `testerkit channels`, the HTTP API and MCP | `last_updated` | `last_updated_at` |

  Attempts count from 0, as before. Events saved by 0.7.0 or newer are read under the new names, and the first start after the upgrade rebuilds the indexes of events and channels once. An old filter, option, field of `InstrumentInfo` or field of an event class is an error that gives the new name. The event types `instrument.set` and `instrument.configured`, which only runs from before 0.8.0 have, still open, but TesterKit has no code left that writes one; `create_instrument_activity` in `testerkit.ui.components`, which showed them, is gone. The run page and VS Code say `step retry` or `vector retry`.
- `testerkit station setup` and `testerkit fixture setup` print what the scan could not search or identify, as `testerkit discover` does ([#466](https://github.com/pragmatest-dev/testerkit/issues/466)).
- A channel is one file for each writer and day, and samples are added to it while they are recorded ([#199](https://github.com/pragmatest-dev/testerkit/issues/199), Y450). Before, every write made a new file, up to one a second for each channel, which made the list of channels slow to build again. `testerkit forward` sends a file in parts while it grows, and `testerkit data prune` keeps a file that is still being written; `testerkit data promote` leaves channel and event files that are still being written in the project folder. The first start after the update builds the list of channels again.
- The column of `testerkit metrics` that shows a part number, and the header of the pareto by part, are **Part number**.
- Reading a channel that doesn't exist is a `404` over HTTP and an error over MCP, as for an unknown run; before, it was an empty answer.
- **Breaking:** a scan for instruments over HTTP is `POST /api/discover` ([#441](https://github.com/pragmatest-dev/testerkit/issues/441), Y429); a `GET` is a `405`.
- **Breaking:** the file addresses of the HTTP API ([#239](https://github.com/pragmatest-dev/testerkit/issues/239), Y428). `GET /api/files` is the list of files, which was `GET /api/files/catalog`, and `GET /api/files/content?uri=...` is the file itself, which was `GET /api/files?uri=...`.
- A run that can't be shown has one of the codes `older_format`, `newer_format`, `damaged_file`, `not_saved` or `other` on HTTP, MCP and the command line ([#239](https://github.com/pragmatest-dev/testerkit/issues/239), Y430); `damaged_file` was `unreadable`, and `other` was `not_stored`. The counts in `summary` have the same names.
- **Breaking:** a computer's name is called **Hostname**, and **Station** is only a station that someone set up ([#144](https://github.com/pragmatest-dev/testerkit/issues/144), Y408):
  - The metrics and the **Measurements** screen count by two values, the hostname and the station definition (the name of the station file, empty without one). Two station files on one computer now have their own rows. Every row of the metrics has a new `station_definition`, and every filter by `station_hostname` has a `station_definition` filter beside it, in Python, the HTTP API, the AI tools and `testerkit` (`--station-definition`).
  - The `ppk`, `trend`, `retest` and `time-loss` tables of `testerkit metrics` and of the **Metrics** screen have the two columns too. The two retest and time-loss charts add them to a day that two of them share. `testerkit metrics pareto` no longer cuts a long name.
  - The Grafana dashboard **Station Comparison** counts by both, and the `runs` table it reads has `station_hostname`. A `cell` for the raw readings that was saved before has no `station_definition`: it is refused, so choose the cell again.
  - In `testerkit metrics yield` the column **Station** is now **Hostname**, and **Station definition** is new beside it. On the **Metrics** and **Measurements** screens the **Station** filter is now **Hostname**.
  - Lists of runs, the run page, `testerkit show` and reports no longer put the computer's name under **Station**: without a station it is empty. They show it as **Hostname**, also the Dashboard, `testerkit runs` and `testerkit runs --refused`. The new column changes where the columns of `testerkit runs` start.
- **Breaking:** `testerkit.ui.components` no longer has `create_channel_values_panel` and `create_event_timeline`; no page used them ([#388](https://github.com/pragmatest-dev/testerkit/issues/388)).
- **Breaking:** TesterKit closes a switch route only where the test says so ([#431](https://github.com/pragmatest-dev/testerkit/issues/431), Y412, Y439). Before, the first use of a connection's `instrument` closed it. Using it while the route isn't closed, or saving a reading for that connection, is now an error; a value already read is saved. Before: `pins["VOUT"].instrument.measure_dc_voltage()`. After: the same line inside `with routes.for_pin("VOUT"):`.
- **Breaking:** `fixture_manager.route(role)` closes no route any more ([#431](https://github.com/pragmatest-dev/testerkit/issues/431), Y412). Before, it closed the route of the loop's connection; now it raises `RouteNotClosedError` while that route isn't closed. Call it inside `with routes.for_pin(connection.uut_pin):`.
- **Breaking:** `routes.activate`, `deactivate`, `deactivate_all` and `active_routes` are now `routes.close`, `open`, `open_all` and `closed_routes` ([#431](https://github.com/pragmatest-dev/testerkit/issues/431), Y439). The old names are errors that give the new ones.
- **Breaking:** a call to your driver records nothing ([#149](https://github.com/pragmatest-dev/testerkit/issues/149), Y438). Before, calls were saved in channels by their method names, and as `instrument.set` and `instrument.configured` events. Before: `dmm.measure_voltage()` filled the channel `dmm.voltage`. After: `channels.write("dmm.voltage", dmm.measure_voltage(), instrument_role="dmm")`, or `observe`. Saved channels and events still open.
- **Breaking:** `station.configure` of `connect()` is removed: it sent nothing to the instrument ([#445](https://github.com/pragmatest-dev/testerkit/issues/445), Y440). Before: `station.configure("psu", current_limit=0.5)`. After: `station.instrument("psu").set_current_limit(0.5)`, with your driver's method.
- A run saves `instrument.connected` only for the instruments it connected, and lists only those ([#449](https://github.com/pragmatest-dev/testerkit/issues/449), Y443). Before, it also listed the rest of the station with `connected: false`. The station file saved with the run has them all.
- **Breaking:** in a run, `testerkit.connect()` follows `require_real_hardware` as `instrument()` does: a mock role is an error in a phase with that rule ([#451](https://github.com/pragmatest-dev/testerkit/issues/451)). Before: it gave the mock. After: use the real instrument, or turn the rule off for the phase.
- The MCP starting file for a driver is a plain class that uses PyVISA ([#290](https://github.com/pragmatest-dev/testerkit/issues/290), Y425).
- **Breaking:** `testerkit data index prune` is now `testerkit data index clean`; the old name is an error that says so. `prune` now means only deleting data: before, leaving out the word `index` deleted runs ([#447](https://github.com/pragmatest-dev/testerkit/issues/447)).
- **Breaking:** every run file is now saved in `<data folder>/runs/<date>/` ([#82](https://github.com/pragmatest-dev/testerkit/issues/82)). Before, the runs of `pytest` went into `runs/runs/<date>/`. Change your scripts that look there. No file is moved: results saved by 0.7 stay where they are and are still listed, pruned, promoted and uploaded.
- **Breaking:** on a computer that uploads, `testerkit data prune` keeps the files and channels that were not uploaded, and says how many and why. Before, it deleted them by age. Files that every `forward` leaves out with `--no-files`, and channels with `--no-channels`, are still deleted by age ([#453](https://github.com/pragmatest-dev/testerkit/issues/453), Y447).
- `testerkit forward --full-check` looks through every date folder once and sends what was not sent before.
- The first `testerkit forward` after the upgrade reads every date folder of channels once, and sends those that it has no note of.
- `testerkit forward` uploads the later channel files of a session that runs for days, and a recording that ran for days. Before, once other sessions had started on later days, they were never sent.
- Samples that a session of several days writes after the channels service stopped are in the answers again. Before, they were on disk and missing until `testerkit data reindex` ([#454](https://github.com/pragmatest-dev/testerkit/issues/454)).
- `testerkit forward` uploads the runs saved through `TesterKitClient` too. Before, it left them on the computer, and its first pass after the upgrade sends the ones already saved.
- **Breaking:** on a computer that uploads, `testerkit data prune` deletes runs saved through `TesterKitClient` once they are on the server, like any other run. Before, it always kept them. Deleting can't be undone: run it with `--dry-run` first.
- The indexes of events and channels are built and caught up faster: the events index keeps its sessions, open prompts and runs to save for a batch of events at a time, and saved channel files go in in groups ([#357](https://github.com/pragmatest-dev/testerkit/issues/357)). A saved channel file that can't be read or converted is left out with a warning, and the others are indexed. A file that the system does not let TesterKit read, such as one without permission, is passed, named in the service's log and tried again at every catch-up. A database or disk error stops the catch-up, which is run again later.
- Channel files are named `{name}_{session8}-{writer8}_{n}.arrow`, and a `channel://` link names its writer in `writer_key` ([#198](https://github.com/pragmatest-dev/testerkit/issues/198)). `testerkit channels --json`, `GET /api/channels/{channel_id}` and `testerkit_channels` give each sample its `writer_key`, and take one to read one writer (`--writer-key` on the command line). Files and links saved by 0.7 are still read.
- Event files are named `{session_id}-{writer8}_{n}.arrow` in place of `{session_id}-{pid}.arrow`: one set of files for each writer, so a writer never overwrites another's. A file now also ends at the UTC date change, and its header entry `testerkit.process` names the writing process. Files saved by 0.7 are still read ([#356](https://github.com/pragmatest-dev/testerkit/issues/356), Y360, Y361, Y362).
- The operator UI, messages, the VS Code extension and the documentation call a mock instrument "mock", no longer "simulated" or "stand-in" ([#238](https://github.com/pragmatest-dev/testerkit/issues/238), Y279).
- The `testerkit.ontology` module, a list of concepts that nothing in TesterKit used, is removed ([#238](https://github.com/pragmatest-dev/testerkit/issues/238), Y279).
- **Breaking:** a reading gets its pin, fixture connection, instrument and channel only from `connection=` in `verify` or `measure`, or from a loop over connections ([#427](https://github.com/pragmatest-dev/testerkit/issues/427), Y295). Before, a reading with the name of a characteristic got them from its name. Its characteristic and limit are as before. Its history starts new once, since the pin is part of it: see [Upgrading](docs/deployment/upgrades.md#pins-of-readings). `PartContext.get_pin_info` and the `fixture` argument of `PartContext` are gone.
- A run names its mock instruments at the start of the `pytest` run, in `testerkit show`, on the run's page and in the HTML and PDF report ([#110](https://github.com/pragmatest-dev/testerkit/issues/110)). Only mocks the run used are named, each site's own. Where the run also used real instruments, each measurement known to come from a mock says so, as in `(mock: dmm)`. The line at the start of a run names the mocks of the station, and the methods that `mocks:` replace in the collected tests; those methods are not named after the run. A run that is going on, just ended or was killed names them too. A role the run used both as a mock and as the real instrument is named as a mock. The report's table of instruments says `(mock)` beside each one. Runs saved by 0.7 show the mocks too.
- **Breaking:** `testerkit init` with a `--tier` (or `--starter`) other than the project's own refuses and changes nothing ([#161](https://github.com/pragmatest-dev/testerkit/issues/161)). `init` makes no git repository inside another one, no longer lists `uv.lock` in `.gitignore`, and with `--discover` says what it searched and found. It writes no starter station, part, fixture or sequence beside your own, nor an example that needs one it left out. The "Next:" line of `testerkit test new` runs the new test, which passes as written, with instruments named too ([#424](https://github.com/pragmatest-dev/testerkit/issues/424)).
- Two connections on one pin with the same `function:` now say what to do when one only feeds the pin: leave out its `function:` ([#180](https://github.com/pragmatest-dev/testerkit/issues/180)).
- **Breaking:** a sequence parameter declared without a value, such as `supply:`, has to be given one ([#267](https://github.com/pragmatest-dev/testerkit/issues/267), Y409). Before, the test got `None` and the run went on. Now the run stops before the first step if a step that is going to run refers to the parameter. Give it a default, or pass it from the sequence that calls this one. `--collect-only` now lists every step and warns. A narrowed run that leaves those steps out goes on, and so does one that leaves out a step whose test argument gets no value. `testerkit validate` passes the file with a note.
- **Breaking:** `context.configure` after a `verify`, `measure` or `observe` in the same step or vector is an error, also with the same value ([#125](https://github.com/pragmatest-dev/testerkit/issues/125), Y417). A number that a prompt saves as a measurement counts too; an `observe` in a fixture's setup doesn't (Y446). Before, the readings already taken were saved with the new value. Set inputs before the first reading, or use a sweep.
- **Breaking:** `verify` judges and `measure` only records, also in the [results client](docs/integrations/results-client.md) and `TestHarness` ([#446](https://github.com/pragmatest-dev/testerkit/issues/446), Y441). Change `step.measure`, `vector.measure` and `harness.measure` to `verify` where the reading has to be judged. A limit passed to `measure` is an error that names `verify`. A `harness.measure` of a name with a limit in `limits` saves the limit and no longer judges.
- **Breaking:** a function of `TestHarness` that returns a list, tuple or array without names saves it as one output named after the step ([#434](https://github.com/pragmatest-dev/testerkit/issues/434), Y414). Before, the values took the names of the limits in their order, so a value could be checked against the wrong limit. A named tuple is saved by its own names. In a step with limits a warning says that nothing was checked, also for one number that finds no limit. A value in a dict that isn't a number no longer stops the entries after it from being recorded.
- **Breaking:** `context.inputs` and `context.outputs` replace `context.params`, `get_param`, `observations` and `get_observation`, and `TestVector.inputs` and `.outputs` replace its `params` and `observations` (Y395). Both are read-only: `context.inputs.get("temp", 25)`. A name that isn't there, in brackets, is a `KeyError` that gives the closest one. An old name is an error that gives the new one. Saved results, events and the HTTP API don't change.
- **Breaking:** the maps beside them have the same words ([#234](https://github.com/pragmatest-dev/testerkit/issues/234)): `TestVector.param_units` and `param_source_methods` are `input_units` and `input_source_methods`; `observation_units`, `observation_pins` and `observation_source_methods` are `output_units`, `output_pins` and `output_source_methods`. An old name is an error that gives the new one.
- The screens say **mock** for what takes the place of an instrument ([#233](https://github.com/pragmatest-dev/testerkit/issues/233)): the **Mock Hardware** box of **Launch Test** is **Mock instruments**, and **Launch with Mocks** is **Launch with mock instruments**.
- **Breaking:** `context.changed` is `False` for a name that the test never set, with a warning, and `context.last` without a default warns about such a name ([#160](https://github.com/pragmatest-dev/testerkit/issues/160), Y410). Before, a misspelled name was `True` once and then `False`, without a word.
- **Breaking:** a fixture and the part of `context` with the same name are the same thing ([#426](https://github.com/pragmatest-dev/testerkit/issues/426)). `limits` and `context.limits` give the limit `verify` would use right now, also one that only the part file states; iterating lists the limits written for the test. The members of `context` that only TesterKit used are gone. A test or a `conftest.py` that uses an old name that has a new one gets an error that gives it.

  | Old | New |
  |---|---|
  | `context.get_limit(name)` | `context.limits.get(name)` |
  | `context.limits[name]` as written, with its bands | `context.limits[name]`, worked out |
  | `context.limits.for_characteristic(id)` | `{name: limit for name, limit in context.limits.items() if limit.characteristic == id}` |
  | the fixture `station_config` | `station` |
  | the fixture `fixture_config` | `fixture`, also `context.fixture` |
  | `context.configure_all(values)`, `context.observe_all(values)` | `context.configure` or `context.observe` for each entry |
  | `context.child`, `set_params`, `set_observations`, `configured_params`, `configured_units`, `configured_source_methods`, `observed_units`, `observed_source_methods` | gone, without a new name |

- The **Live Run** page is gone: a run has one page, on **Results** ([#388](https://github.com/pragmatest-dev/testerkit/issues/388)). **Launch Test**, the list of running tests, the bell and the link printed at launch open it, and an old `/live/<id>` address leads to it.
- **Breaking:** `uut_identity_source` says who or what gave the serial number or part number, in the same words as other saved values ([#231](https://github.com/pragmatest-dev/testerkit/issues/231), Y280): `operator`, `agent_relayed`, `agent`, `config` or `reported`, no longer `entered`. A number given by an option or a variable in a CI job is `config`, and a prompt that an AI agent answers is `agent_relayed` or `agent`. Runs saved before still say `entered`, so a filter for `operator` doesn't find them.
- **Breaking:** the queries of runs, events, sessions, files and metrics are closer over the HTTP API, the AI tools and the commands ([#382](https://github.com/pragmatest-dev/testerkit/issues/382), Y144, Y218). Runs, events, sessions and files have `total`, and a `next_cursor` that reads the older entries as `cursor` with the same filters; sessions take `limit`. Events take `until`, in UTC. Runs take `since`, `until`, `profile_id` and `sequence_id` over the HTTP API and the AI tools too, and `testerkit runs` takes `--profile-id` and `--sequence-id`. Events are listed in the order they were saved. They still differ in how a command reads a date or a time without an offset (local time), in what `testerkit metrics pareto` shows, and in how many runs a command lists. What scripts and programs have to change:

  | Where | Old | New |
  |---|---|---|
  | `testerkit runs --json` | a list | `{"runs": [...], "total": ...}` |
  | `testerkit runs --refused --json` | a list | `{"summary": ..., "runs": [...]}` |
  | answers of events and sessions | `count` | `total` |
  | `GET /api/active` | had `count` | only `active_runs` |
  | times in `testerkit runs --json` | `2026-12-25 20:41:19-07:00` | `2026-12-25T20:41:19-07:00` |
  | `testerkit metrics pareto` | `--top` | `--top-n` |
  | the raw readings of a cell (`input-set-values`), and `InputSetValuesRequest` | `outcome` | `measurement_outcome` |
  | `testerkit_runs` action `get` | `{"run": {...}}`, the run's facts and its file's path | what `GET /api/runs/{run_id}` returns: the run with its steps and readings, without `run` around it and without the path |
  | `testerkit_runs` action `get` for a run that doesn't exist | `{"run": null}` | an error, as over the HTTP API |

- **Breaking:** Python uses the names of the saved data ([#229](https://github.com/pragmatest-dev/testerkit/issues/229), [#230](https://github.com/pragmatest-dev/testerkit/issues/230), [#236](https://github.com/pragmatest-dev/testerkit/issues/236), Y278). Change your scripts. An old keyword or an old field name, passed or read, is an error that gives the new one. The rows of the metrics have the new names also in the answers of the HTTP API and the AI tools and in `--json`, where a program that reads them has to change. This change itself leaves saved data, requests, the column headings and the commands' options as they are; other entries rename some of those, such as `--uut-serial` to `--uut-serial-number`.
- **Breaking:** inputs and outputs read back from saved results have the type they were saved with. Before, the type was guessed from how the value looked: the text `"0012"` came back as 12.0, the text `"true"` as `True`, and the whole number 5 as 5.0. Change a script, or a program that reads the HTTP API or the AI tools, that counts on the guess, such as one that does arithmetic on a number that was recorded as text. A list or a dictionary now comes back as one, not as text, and `0`, `False` and an empty text are no longer missing while a run is running. This is so for `get_measurements`, the steps and vectors, the input values of measurement rows, and the reports and pages that show them. A date and time, a `Decimal` or `None` that a test gives as an input is saved as text, and a tuple as a list, so they come back that way. Results saved by 0.7 come back the same way. The saved files are unchanged; the index of runs is built again the first time.
- The AI tools' fields that have a fixed set of values list them in their schemas, such as `action` of `testerkit_project` and `testerkit_metrics`, `kind` of `testerkit_channels` and `event_type` of `testerkit_events`, and so do the same parameters of the HTTP API and the `--help` of the commands ([#246](https://github.com/pragmatest-dev/testerkit/issues/246)). Which values are accepted has not changed.
- In a project with a `testerkit.yaml`, the project folder is importable in a test run and in every command, so `drivers/` and other modules there need no `pythonpath = ["."]` ([#185](https://github.com/pragmatest-dev/testerkit/issues/185)). The folder is searched last, after the `pythonpath` entries, the installed packages and the standard library, so a project imports the same modules as before. A module in another folder, such as `src/`, still needs `pythonpath`.
- `testerkit discover` says when a source could not search because a package is missing, and gives the install command, where it said `No instruments found` ([#417](https://github.com/pragmatest-dev/testerkit/issues/417)). It also says when `pyvisa-py` can't search for HiSLIP instruments for want of `zeroconf`. HTTP and MCP have it in a new field, `problems`; `--json` writes it to standard error.
- **Breaking:** the settings `files.frame_push_max_rows`, `files.frame_push_max_wait` and `files.frame_push_queue_max` are removed ([#306](https://github.com/pragmatest-dev/testerkit/issues/306)). They did nothing, and nothing works differently. A `testerkit.yaml` that has one of them is an error: delete the line.
- **Breaking:** a run's project name is the `name` written in `testerkit.yaml`, and empty without one; lists show a dash ([#442](https://github.com/pragmatest-dev/testerkit/issues/442), Y434). Before, it was taken from the git address or a folder name, and a project named `testerkit` counted as unnamed. Runs saved before keep their name.
- `testerkit init` no longer hides pytest's warning about a test that returns a value ([#435](https://github.com/pragmatest-dev/testerkit/issues/435), Y415). Projects made before keep the `filterwarnings` line until you delete it.
- `testerkit validate` shows a `note:` for a fixture that connects a characteristic at some of its pins and not at all of them, in `--json`, HTTP and MCP too, as `notes` of each file. The file passes, and runs are as before ([#428](https://github.com/pragmatest-dev/testerkit/issues/428)).
- `testerkit validate` lists the problems of all files in one run, in MCP and HTTP too. While `testerkit.yaml` has one, it lists all of that file and stops there. The upgrade guide has a section for 0.7 to 0.8 ([#295](https://github.com/pragmatest-dev/testerkit/issues/295)).

  | Where | Old | New |
  |---|---|---|
  | filters of `RunsQuery`, `StepsQuery` and `MeasurementsQuery` | `phase`, `part`, `station`, `lot`, `profile`, `sequence` | `test_phase`, `uut_part_number`, `station_hostname`, `uut_lot_number`, `profile_id`, `sequence_id` |
  | `RunsQuery.list_recent` | `serial` | `uut_serial_number` |
  | `TesterKitClient.start_run`, `RunBuilder` | `uut_serial`, `operator` | `uut_serial_number`, `operator_id` |
  | `TestRun`, such as `context.run` and what `run.finish()` returns | `id`, `profile` | `run_id`, `profile_id` |
  | `RunSummary`, from `list_runs` and `get_run` | `test_run_id`, `operator` | `run_id`, `operator_id` |
  | `UUT`, also from your own UUT provider | `serial`, `part_number`, `revision`, `lot_number` | `uut_serial_number`, `uut_part_number`, `uut_revision`, `uut_lot_number` |
  | the rows of the metrics: `yield`, `pareto`, `ppk`, `trend`, `retest` and `time_loss` | `part`, `station`, `phase`, `sequence` | `uut_part_number`, `station_hostname`, `test_phase`, `sequence_id` |
- Docs, examples, the `testerkit init` test and error messages loop over the `connections` argument (Y394). It is the same object as `context.connections`, which keeps working.
- **Breaking:** a limit of a test or step that names a characteristic the run's part doesn't have stops the run before its first step, with the name that is close to it. At the top of a sequence, and in a marker on a class or module, it is a warning, and the test that judges by it is errored. `testerkit validate` says the same.
- **Breaking:** `len(connections)`, `connections.keys()`, `connections.values()` and `if connections:` are errors where a loop over `connections` is one, instead of giving nothing.
- **Breaking:** a band of `bands:` that states only a tolerance, under a limit with `characteristic:`, is an error when the file is loaded: name the characteristic in the band.
- A switch first connected during a test opens what a run that died left closed, as one connected before the first step does. A relay that no route used stayed closed.
- `for_characteristic` doesn't visit an instrument under the step's `connections:` whose `function:` is another than the characteristic's.
- An instrument that is busy when a test first uses it says to take it as an argument of the test, so that it is waited for.
- `"name" in connections` is true for every name that `connections["name"]` finds, also a connection the step doesn't list. It was false for one, which skipped the checks under it. With no fixture selected it is an error, as `connections["name"]` is.
- **Breaking:** a loop over a characteristic gives only connections whose `function` fits it, also when the step or test lists `connections:`. Before, a listed voltmeter was looped over for a `dc_current` characteristic, and 3.3 V was saved as 3.3 mA and judged. A listed connection of another function is left out of the loop. Where none of the listed ones fits, the loop is an error before it measures, and `testerkit validate` warns. List the connection that measures it, or leave `function` off the connection when it measures the characteristic another way. `connections["name"]` gives any connection, as before.
- **Breaking:** a limit only judges; it no longer decides which pins a loop visits (Y393). A limit that names a characteristic adds no connection to the test and reserves no instrument, and a limit with only a tolerance no longer takes the characteristic of another limit. A step or test whose loop got its pins from a limit now lists the characteristic (`characteristics:` or `testerkit_characteristics`), or loops over `connections.for_characteristic("rail_3v3")`, which needs no list.

  Before:

  ```yaml
  - name: rail
    test: tests/test_rail.py::test_rail
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
  ```

  After, with the measurement named after its characteristic:

  ```yaml
  - name: rail
    test: tests/test_rail.py::test_rail
    characteristics: [rail_3v3]
    limits:
      rail_3v3: {tolerance_pct: 2}
  ```

  A limit with only a tolerance under a characteristic's name is about that characteristic, also outside a loop and at the top of a sequence. A step may list fewer characteristics than its limits name; before, that was an error. A band that states only a tolerance takes no characteristic from the fields beside `bands`: name it in the band.

- **Breaking:** without a sequence, tests with one name in different files are now different steps. They were saved as one step, with one outcome. In the results of a run, the failures by step, the history of a reading, rolled yield and the Measurements screen, each file's test counts by itself, and a list that shows both adds the file, as in `test_voltage (tests/test_a.py)`. Grouped answers from the queries, the HTTP API and the AI tools have a new `step_target` field that names the file and function; it is empty for a step of a sequence. In your own queries, group by `step_target` as well as `step_path`. HDF5 and TDMS exports give each such test its own group, named with its file. The CSV export says which test a reading is from in a new column, `step_target`, the last of the fixed columns: the others keep their names and places, and the `input_` and `output_` columns after it move by one. The JSON export has `step_target` on each step. The step records of a run's answer have `step_target` too. The input-set reads (cells, days, values and sets; HTTP, AI tools, `testerkit` commands and Python) take an optional `step_target` to read one file's test. Runs that were already saved as merged stay merged.
- **Breaking:** saved runs, events and channels have new names, with one new version of their formats (run file `0.3`, events `0.4`, channel file `0.3`). Data saved by 0.7.x still opens, under the new names. Scripts, filters and tools that read these names must change. Other tools that read a folder with files of both versions (DuckDB and pandas by default) show the renamed fields of one of them as empty, without a warning.

  | Where | Old | New |
  |---|---|---|
  | a measurement: run file, Python, queries, exports, answers | `timestamp`, `measurement_timestamp` | `measured_at` |
  | `value_type` of an input or output | `scalar:float`, `scalar:int`, `scalar:bool`, `scalar:str`, `scalar:datetime` | `float`, `int`, `bool`, `str`, `datetime` |
  | `value_type` of a list of one type | `list` | `list[float]`, `list[list[float]]`, `list[int]` and so on; `list` stays for mixed values |
  | value fields of an input or output | `value_double`, `value_text`, `value_timestamp` | `value_float`, `value_str`, `value_datetime` |
  | durations | `duration_s`, `avg_duration_s`, `min_duration_s`, `max_duration_s`, `p95_duration_s`, `total_time_s`, `pass_time_s`, `fail_time_s`, `error_time_s`, `avg_s`, `min_s`, `max_s`, `p95_s` | the same names ending in `_seconds` |
  | a run that couldn't be saved | `last_attempt` | `last_attempted_at` |
  | `value_type` of a channel | `scalar:float` and so on, `array:float` and so on, `array:any`, `struct` | `float`, `list[float]`, `list`, `dict` |
  | the site of a channel | `site`, a name or a number: `channels.query` and its like, `?site=`, `testerkit_channels`, the channel files and events | `site_index`, the site's number from 0 |
  | a channel's samples and streams | `source_method`, `sample_interval`, `first_seen` | `driver_method`, `sample_interval_seconds`, `first_seen_at` |
  | writing a channel | `source=`, `sample_interval=` | `driver_method=`, `sample_interval_seconds=` |
  | event of a site that ended | `error_message` | `message` |
  | `instrument.reserved` | `waited_ms`, in milliseconds | `waited_seconds`, in seconds |
  | event types | `test.steps_discovered`, `test.step_started`, `test.step_ended`, `test.vector_started`, `test.vector_ended` | `steps.discovered`, `step.started`, `step.ended`, `vector.started`, `vector.ended` |
  | | `test.measurement`, `test.observation` | `measurement.recorded`, `output.recorded` |
  | | `fixture.instrument_connected`, `fixture.instrument_disconnected`, `fixture.identity_verified` | `instrument.connected`, `instrument.disconnected`, `instrument.identity_verified` |
  | | `site.completed`, `sync.release`, `instrument.configure`, `channel.checkpoint`, `file.checkpoint` | `site.ended`, `sync.released`, `instrument.configured`, `channel.checkpointed`, `file.checkpointed` |

  A filter with an old event type, and an old parameter or option `site` of a channel read, is an error that gives the new one. A link or a file that 0.7 saved with a site's name still opens, and the Channels pages show that name. The Channels pages show a site by its number (`Site 0`); a run's page shows its name. In Python, `Measurement.timestamp` is `Measurement.measured_at`; an old field name passed to `Measurement` or to an event class is an error that gives the new one. The `input_set_code` of the same conditions is the same as before, and the event classes are `OutputRecorded` (was `Observation`), `SiteEnded`, `SyncReleased`, `InstrumentConfigured`, `InstrumentIdentityVerified`, `ChannelCheckpointed` and `FileCheckpointed`.
- **Breaking:** a query during an index build gives everything or an error, never a part ([#120](https://github.com/pragmatest-dev/testerkit/issues/120), Y335). After `testerkit data reindex`, a rebuild or an upgrade, a read of channels, events, files or runs could answer from a half-built index, or with nothing. Now it waits. A call that returned at once can block: commands show the files read, the total and the seconds on the error output; Python gives one warning, and raises `testerkit.IndexNotReadyError` after 60 seconds without a further file or when the service stops. The HTTP API answers `503` with `Retry-After` after 10 seconds, and the MCP tools answer with an error. The operator UI does not wait and says in the header that lists are incomplete; the page of a run or a channel that is not read yet, and a filter on such a session, say that the index is being built in place of "not found". `index_built()` is now on `EventStore`, `testerkit.channels` and `testerkit.files` too. A test run does not wait: its prompts take answers and a subscription gets new events while an index is built.
- The values `testerkit_params` gives are saved as the readings' inputs in a plain `pytest` run too, as in a sequence ([#284](https://github.com/pragmatest-dev/testerkit/issues/284)). A limit that depends on such a value now sees it. The marker also works on a test class and in a module's `pytestmark`, where the test's own marker wins per name; before, pytest stopped with `fixture not found`.
- A passing `assert` in a helper file of the tests folder counts as judging ([#158](https://github.com/pragmatest-dev/testerkit/issues/158), Y390): the test is `passed`, and no longer `done`. An `assert` below a folder named `drivers` does not count, and neither does one in another module that only shares a helper file's name.
- **Breaking:** a test that calls `pytest.fail()` is `failed`, and no longer `errored`, for the step and the run ([#127](https://github.com/pragmatest-dev/testerkit/issues/127), Y388). It acts like every other failure: it follows `on_fail`, so a sequence now goes on with the next step where it went straight to its cleanup steps. If you relied on the sequence ending, write `on_fail: stop` on the step or at the top of the sequence. A retry with `when: failed` now repeats such a test, and one with `when: errored` no longer does. In the Python client, `pytest.fail()` inside a step is `failed` too. In a fixture it stays `errored`, and so do a timeout of the pytest-timeout plugin, TesterKit's own refusals, such as an instrument that isn't reserved. Saved runs stay as they are.
- **Breaking:** a missing expected error or warning is `failed`, and no longer `errored` ([#401](https://github.com/pragmatest-dev/testerkit/issues/401), Y396): `pytest.raises` or `pytest.RaisesGroup` with nothing raised or the wrong group, `pytest.warns` or `pytest.deprecated_call` with no warning or another one, and a `unittest` unexpected success. It follows `on_fail`, so a sequence now goes on where it went straight to its cleanup steps. If a protection check must end the sequence, write `on_fail: stop` on its step. Saved runs stay as they are.
- **Breaking:** a step or vector whose turn never came is `not_started` in `testerkit show`, the reports and their JSON, in place of `never_ran`, and "Not Started" on the run's page, in place of "Never Ran" and the count "Not Run" ([#249](https://github.com/pragmatest-dev/testerkit/issues/249), Y378). The saved outcome stays empty. Under such a step `testerkit show`, the reports, the run's page and the VS Code extension leave out the `not started:` that the saved message starts with.
- While a run is going, a step still to come has no status on the run's page, in place of "Waiting"; a screen reader gets "Not started" (Y379). The VS Code extension lists it without a word until the run has ended.
- **Breaking:** `CalibrationInfo` has `due` and `last`, in place of `due_date` and `last_cal`, such as in `record.calibration.due` (Y377). Asset files, saved data and the API keep `cal_due` and `cal_last`.
- **Breaking:** Ppk has one row per step and set of conditions (the inputs of the reading); before, readings of one name were pooled over steps and sweep points. Of a unit measured more than once, by a retry or another run, only the first reading counts. `testerkit metrics ppk --readings`, the `readings` parameter of the HTTP route and of `testerkit_metrics`, and **Readings of each unit** on the Ppk tab choose `first`, `last` or `all`. Each row has its step, conditions, the choice and the number of readings left out. Readings of runs that haven't ended are no longer used.
- **Breaking:** yield, retest rate, time loss and the Pareto by part and by step decide from the runs, also those without a reading, whether to leave out `development` runs. A production run that errored before its first reading now hides development runs; before, they could be counted with it and raise the yield. Ppk and Pareto by measurement still decide from the readings.
- The retest table of `testerkit metrics retest` and of the **Retest** tab says **Units** (was **Serials**) and **Avg retests** (was **Avg Ret** and **Avg retries**). The cards of the **Yield** tab have one width, and **Units without an attempt** shows only when there are any.
- **Breaking:** the retest rate and the average retests give other numbers ([#133](https://github.com/pragmatest-dev/testerkit/issues/133), Y391). A retest is a further run of the same unit with the same sequence, on any day and at any station: before, a retest on another day or station was missed, and a unit that ran two sequences once each counted as retested. A unit is in the row of its first run, so the rate of a past day can rise. Stopped runs don't count, runs without a reading do, and the station, lot, profile and date filters choose units by their first run.
- **Breaking: yield is counted by the usual rules, so past yield figures change** (Y244, Y246, Y249). An attempt is a run that passed, failed or errored (a stopped run is not one). A unit's first attempt is its first ever for its part, phase and sequence, and a station, lot, profile or date filter chooses which first attempts count without making a later attempt a first one. Final yield is the units that eventually passed, not the units whose latest run passed. A unit that went through several sequences or phases is good only if it passed in each; before, passing any one of them was enough, so a unit that passed `ict` and failed `fct` showed 100 % first-pass and final yield. Yield is counted from every run, also one that recorded no measurement. The yield trend counts attempts, so stopped runs no longer lower it.
- Sequence is a filter of the Metrics page, `testerkit metrics` (`--sequence-id`), `/api/metrics/*` and `testerkit_metrics` (`sequence_id`) and the Python queries (`sequence`); runs without one are `(no sequence)`. Yield and trend rows are per sequence, and yield rows gain `total_yield`, `runs_per_unit`, `attempts`, `attempt_units` and `units_without_attempt`.
- **Breaking:** DPPM is gone: `dppm` is removed from yield rows, the CLI, the HTTP API, MCP and the Metrics page. It counted runs, not units. DPMO stays.
- The Metrics page's Phase filter offers `development` and the phases found in the runs, not a fixed list.
- **Breaking:** time loss gives other numbers ([#133](https://github.com/pragmatest-dev/testerkit/issues/133), Y229): it counts every run that has ended, also one without a reading, such as a run that errored before its first one. Before, such a run was left out, so the total and the error time were too low. This is so in `testerkit metrics time-loss`, the HTTP API, MCP and the **Time loss** tab.
- **Breaking:** matching compares the whole of what a part needs ([#138](https://github.com/pragmatest-dev/testerkit/issues/138), Y313), in `testerkit match`, the HTTP API, the MCP tool and the operator screens, so a station that was `compatible` can now be `partial` or `incompatible`. The values in a part's `bands` and their conditions are compared; before, they weren't, and a 500 V value matched a 10 V meter. Ranges are compared as a whole, not their middle, and a condition outside what the instrument states isn't covered. A condition that only one side has is listed under `unchecked`, also when the instrument doesn't mention it at all (`temperature` and `humidity` under `conditions` or a band's `when` of an instrument are around the instrument and not the unit's, so they aren't compared; `unchecked` names the instrument's range, Y399), so a phase with `bands_covered` can give new warnings. `bands_covered` also stops a run for a point outside the conditions the instrument states, or in a gap of a condition of a part's band, and `problems` says which. A missing characteristic written only in `bands` is named with its values, such as `dc_voltage output, 500 V`. An end that a `comparator` leaves out, such as 10 under `GELT`, isn't covered by it, and a part's range needs no cover there. The part's signals choose among an instrument's bands, the instrument's `default` of a condition counts when the part states none, and a unit written beside a range or `options` counts wherever it stands, also for a `when:` range that takes the unit of its sibling.
- **Breaking:** one meter channel may serve several characteristics, and a supply channel or other source serves those of one pin of the part ([#162](https://github.com/pragmatest-dev/testerkit/issues/162), Y313, Y397): it supplies the voltage, delivers the current and reads both back, and a source-measure unit measures there too. Pins of one net are one pin. The instrument is chosen to cover as many characteristics as possible, and then with as few readbacks, gaps and unchecked points as possible, whatever the order in the files or the names. Before, each capability was used once and the first fitting one was taken. A new list `notes` says when one meter serves characteristics on different pins, through a switch of the station or by moving the probe. A supply's readback is used only when nothing else measures, and is marked `readback`; before, it could take the place of a multimeter. A supply channel that sources one pin no longer counts for an input on another.
- **Breaking:** each policy of a phase is named `require_` and the thing required (Y270, Y382, [#285](https://github.com/pragmatest-dev/testerkit/issues/285)). An old name in `testerkit.yaml` is an error that gives the new one. Messages call each of these a policy.

  | Old | New |
  |---|---|
  | `unit_serial_recorded` | `require_uut_serial_number` |
  | `required_inputs_recorded` | `require_inputs` |
  | `verify_limit_configured` | `require_limits` |
  | `files_committed` | `require_committed_files` |
  | `all_steps_selected` | `require_all_steps` |
  | `fixture_serial_recorded` | `require_fixture_serial_number` |
  | `instruments_in_calibration` | `require_calibration` |
  | `measurements_linked_to_spec` | `require_characteristics` |
  | `bands_covered` | `require_band_coverage` |

- **Breaking:** `require_characteristics` needs a characteristic on every reading (Y386). A pin alone, which met `measurements_linked_to_spec`, no longer does.
- **Breaking:** a policy in `testerkit.yaml` takes `true` or `false`. A quoted value such as `"false"`, or a key with no value, is an error ([#285](https://github.com/pragmatest-dev/testerkit/issues/285)).
- **Breaking:** a `characteristic` that the part in use does not have is an error, also with `characteristic=` or in a limit that states its own values ([#285](https://github.com/pragmatest-dev/testerkit/issues/285)).
- A reading saves the characteristic that the test names, with `characteristic=`, the marker or a loop, also without a limit, also with `TestHarness.measure` ([#285](https://github.com/pragmatest-dev/testerkit/issues/285)).
- A run started over HTTP or MCP that is refused gives the reason in its status, and a phase that `testerkit.yaml` does not list gives a `warning` in the start's answer and the status ([#285](https://github.com/pragmatest-dev/testerkit/issues/285)).
- **Breaking:** the profile view over HTTP and MCP gives a step that calls a sequence `kind: sequence`, as the sequence file writes it, where it gave `call` ([#242](https://github.com/pragmatest-dev/testerkit/issues/242)).
- Two new policies, on in every phase but `development`: `require_real_hardware` (no mock instruments and no `mocks:`) and `require_operator_answers` (no auto answers). A phase that turns one off may use them and its runs are saved in that phase; the start of the run says so ([#285](https://github.com/pragmatest-dev/testerkit/issues/285)). Before, only `development` allowed either.
- Any phase name runs, with the default policies of every phase but `development`; before, a name not under `phases:` stopped the run. One line at the start says that it is not listed, with the nearest listed name, and `testerkit validate` warns of such a `test_phase:` of a profile.
- **Breaking:** `require_operator_answers` decides whether an AI agent's own answer at a prompt is taken. Before, it was taken in `development` or with mock instruments. Now a phase with the policy does not take it, with mocks too, and a start with a value the agent chose itself stops and names it. `development` has the policy off, so agents answer there as before, also with real instruments; their answers are saved as `agent`. To keep them a person's, write `require_operator_answers: true` under `phases.development`.
- `development` asks like any other phase: which fixture or part number, when several fit, and the serial number of the unit where its `require_uut_serial_number` is on. It stops where nobody can answer.
- The warnings of `testerkit validate` are in `--json`, `GET /api/validate` and the MCP tool too, as `warnings` of each file: the file, the field, the problem and the fix ([#394](https://github.com/pragmatest-dev/testerkit/issues/394)). Before, only the terminal showed them. A warning about a `when:` name or an instrument type that is a synonym is now a `warning:` line of its file, not a Python warning, and the warnings about an unused param and a profile without a sequence say what to do. A warning about a `when:` name in a test's marker is given once, with the test and the key as its field.
- `testerkit validate` warns when a name in `channels:` of a capability or `pins:` of a characteristic looks like a range, such as `CH1:4`, `Dev1/ai0:3` or `CH1-CH4`: it is read as one name, and the warning gives the list to write (Y385). `J1-4` and `1-4` give no warning, and neither does a text that holds more than one range, such as an address.
- **Breaking:** where a setting or a limit of a profile comes from is `sequence_default`, `profile_default`, `removed_by_profile` or `removed_by_step` in the HTTP API and MCP, with underscores in place of spaces (Y384). The Profiles page still shows them as words.
- **Breaking:** `testerkit metrics summary` is `testerkit metrics yield`, `GET /api/metrics/summary` is `GET /api/metrics/yield`, and `action="summary"` of the MCP tool `testerkit_metrics` is `action="yield"` (Y381). The old command, action and address are errors that give the new one; over HTTP the old address answers 404.
- **Breaking:** `testerkit validate` says `passed` or `failed` for each file, in place of `OK` and `FAIL` (Y380): in the terminal, in `--json`, in `GET /api/validate` and in the MCP tool. A script that reads `status` must read the new words.
- **Breaking:** the background helpers are called services (Y372, Y373). `testerkit daemon` is `testerkit service`, with `status` and `stop`. `restart` is gone: use `stop`, and a stopped service starts again by itself when something needs it. An old command is an error that gives the new one, and an old variable that is set stops a program that would use a service. Messages and screens say "service". The durations among these variables take decimals.

  | Old | New |
  |---|---|
  | `testerkit daemon status`, `testerkit daemon stop` | `testerkit service status`, `testerkit service stop` |
  | `testerkit daemon restart` | `testerkit service stop` |
  | `TESTERKIT_DAEMON_IDLE_TIMEOUT` | `TESTERKIT_SERVICE_IDLE_TIMEOUT_SECONDS` |
  | `TESTERKIT_DAEMON_SPAWN_TIMEOUT` | `TESTERKIT_SERVICE_SPAWN_TIMEOUT_SECONDS` |
  | `TESTERKIT_DAEMON_CPU_CAP` | `TESTERKIT_SERVICE_CPU_CAP` |
  | `TESTERKIT_RUN_ORPHAN_TIMEOUT` | `TESTERKIT_RUN_ORPHAN_TIMEOUT_SECONDS` |
- **Breaking:** `testerkit new-test NAME` is `testerkit test new NAME` (Y371). The old command is an error that gives the new one, with what you typed. `testerkit test` alone says that tests are run with `pytest` and how to create one.
- **Breaking:** every duration of `testerkit connect` and `testerkit forward` is an option that ends in `-seconds`, in seconds, with decimals allowed, and its variable ends in `_SECONDS` (Y370). An old option is an error that gives the new one, and an old variable that is set stops the command. **The five that were in milliseconds now take seconds: divide the number by 1000.** `replication.select_due_writers` takes `max_age_seconds` in place of `max_age_s`.

  | Old | New | Old variable | New variable |
  |---|---|---|---|
  | `--timeout` (`connect`, `forward`) | `--timeout-seconds` | | |
  | `--interval` | `--interval-seconds` | | |
  | `--channel-flush-age` | `--channel-flush-age-seconds` | `TESTERKIT_FORWARD_CHANNEL_FLUSH_AGE` | `TESTERKIT_FORWARD_CHANNEL_FLUSH_AGE_SECONDS` |
  | `--event-flush-age` | `--event-flush-age-seconds` | `TESTERKIT_FORWARD_EVENT_FLUSH_AGE` | `TESTERKIT_FORWARD_EVENT_FLUSH_AGE_SECONDS` |
  | `--live-linger-ms` (0) | `--live-linger-seconds` (0) | `TESTERKIT_LIVE_LINGER_MS` | `TESTERKIT_LIVE_LINGER_SECONDS` |
  | `--live-max-gate-s` | `--live-max-gate-seconds` | `TESTERKIT_LIVE_MAX_GATE_S` | `TESTERKIT_LIVE_MAX_GATE_SECONDS` |
  | `--live-min-interval-s` | `--live-min-interval-seconds` | `TESTERKIT_LIVE_MIN_INTERVAL_S` | `TESTERKIT_LIVE_MIN_INTERVAL_SECONDS` |
  | `--live-keepalive-after` | `--live-keepalive-after-seconds` | `TESTERKIT_LIVE_KEEPALIVE_AFTER_S` | `TESTERKIT_LIVE_KEEPALIVE_AFTER_SECONDS` |
  | `--live-files-linger-ms` (0) | `--live-files-linger-seconds` (0) | `TESTERKIT_LIVE_FILES_LINGER_MS` | `TESTERKIT_LIVE_FILES_LINGER_SECONDS` |
  | `--live-files-ended-grace-s` | `--live-files-ended-grace-seconds` | `TESTERKIT_LIVE_FILES_ENDED_GRACE_S` | `TESTERKIT_LIVE_FILES_ENDED_GRACE_SECONDS` |
  | `--live-events-linger-ms` (0) | `--live-events-linger-seconds` (0) | `TESTERKIT_LIVE_EVENTS_LINGER_MS` | `TESTERKIT_LIVE_EVENTS_LINGER_SECONDS` |
  | `--live-channels-linger-ms` (1000) | `--live-channels-linger-seconds` (1) | `TESTERKIT_LIVE_CHANNELS_LINGER_MS` | `TESTERKIT_LIVE_CHANNELS_LINGER_SECONDS` |
  | `--live-channels-descriptor-refresh-ms` (1000) | `--live-channels-descriptor-refresh-seconds` (1) | `TESTERKIT_LIVE_CHANNELS_DESCRIPTOR_REFRESH_MS` | `TESTERKIT_LIVE_CHANNELS_DESCRIPTOR_REFRESH_SECONDS` |

- **Breaking:** the settings that are a duration are in seconds and end in `_seconds` (Y357): `delay` of a retry is `delay_seconds` (also in `testerkit_retry`), `settling_ms` of a switch route is `settling_seconds` (`settling_ms: 10` is `settling_seconds: 0.01`), and `sink_flush_interval`, `writer_flush_interval`, `push_max_wait` and `checkpoint_cadence` are `sink_flush_interval_seconds`, `writer_flush_interval_seconds`, `push_max_wait_seconds` and `checkpoint_interval_seconds`. An old key is an error that gives the line to write. The `timeout_seconds` of a prompt takes decimals.
- **Breaking:** `channels:` of a capability and `pins:` of a characteristic take one name or a list of names (Y356). A range such as `CH[1:4]` or `1:4`, and several names in one text such as `CH1, CH2`, are errors that give the list to write (of more than eight names, the first two and the last). Before, `CH1, CH2` was one channel.
- **Breaking:** in an instrument file, `connector_pin:` is `connector_pins:`, and each terminal takes one pin or a list of them (Y355). The old key is an error: rename it. Several pins in one text, such as `"9, 10, 11"`, are an error too: write a list.
- **Breaking:** the list of condition names in `testerkit.yaml` is `condition_names:`, not `dimensions:` (Y352). The old key is an error. Rename it.
- **Breaking:** options of `pytest` and `testerkit` and environment variables say which thing they name: a serial number is `-serial-number` (Y353), and a station, fixture or part file is `-definition` (Y354). An old option is an error, and so is an old variable that is set. Change it in your scripts, `addopts` and CI:

  | Old | New |
  |---|---|
  | `--uut-serial` | `--uut-serial-number` |
  | `--uut-serials` | `--uut-serial-numbers` |
  | `--fixture-serial` | `--fixture-serial-number` |
  | `--station-serial` | `--station-serial-number` |
  | `--station` | `--station-definition` |
  | `--fixture` | `--fixture-definition` |
  | `testerkit fixture check --part` | `testerkit fixture check --part-definition` |
  | `TESTERKIT_UUT_SERIAL` | `TESTERKIT_UUT_SERIAL_NUMBER` |
  | `TESTERKIT_UUT_SERIAL_SITE_<index>` | `TESTERKIT_UUT_SERIAL_NUMBER_SITE_<index>` |
  | `TESTERKIT_FIXTURE_SERIAL` | `TESTERKIT_FIXTURE_SERIAL_NUMBER` |

- Every page of the operator UI has the look of the editors ([#317](https://github.com/pragmatest-dev/testerkit/issues/317), Y298): one title line, one kind of tabs, fields and tables, a dark side menu, and colours that mean the same everywhere. What the pages show and do is the same. A page of your own gets the look from `page_layout()`, `page_header()`, `data_table()` or `create_layout()`, and also from one of TesterKit's tables, `create_event_timeline` or `create_channel_values_panel`. It can use the theme's names, such as `text-muted` or `var(--tk-accent)`. Charts, tabs and input fields of your own pages change with it unless they set their own.
- The charts have eight new colours, picked so that lines stay apart on white and on dark, also for most colour-blind readers ([#317](https://github.com/pragmatest-dev/testerkit/issues/317)). Before, two of the eight could look the same to them. From the ninth line on a colour repeats, and the line or box is now dashed, on a channel's page and in Measurements. A `ui.echart` on a page of your own gets the new colours, but not the dashes. The names `--tk-chart-1` to `--tk-chart-8` are the same.
- On a page of your own with that look, NiceGUI's named colours, such as `primary` and `negative`, are the theme's; the ones you set with `ui.colors()`, or with `app.colors()` on NiceGUI 3.6 or newer, stay yours. A `ui.header()` of your own has the theme's main colour as its ground, with dark text in dark mode, and starts at the left edge; before, it left room for a side menu, also on a page without one. In dark mode the main colour is light, so white text on a button of your own is harder to read.
- The operator UI has a new style: a cool grey page with the data on white cards, the chosen tab joined to what it shows, darker edges on fields and buttons, a visible ring on whatever the keyboard is on, and one font, Geist (Y403). Pages are arranged as before. New names for your own pages: `--tk-line-control`, `--tk-action`, `--tk-action-hover`, `--tk-radius`, `--tk-radius-small` and `--tk-shadow-raised`. All earlier names stay.
- **Breaking:** TesterKit needs NiceGUI 3.5 or newer. An environment that holds NiceGUI below 3.5 can't install this version.
- The instructions and the skills for data, debugging and analysis that `testerkit setup` writes tell an AI assistant to use TesterKit's tools when it has them, and the command line otherwise ([#224](https://github.com/pragmatest-dev/testerkit/issues/224)). Before, they preferred the command line. Run the setup again to replace them in a project.
- `testerkit setup copilot --no-mcp` adds the skills and instructions without `.vscode/mcp.json`. The VS Code extension uses it, because it gives Copilot the tools itself ([#224](https://github.com/pragmatest-dev/testerkit/issues/224)).
- The MCP server marks its 18 tools that only read, such as `testerkit_runs`, so an AI assistant can tell them from tools that change something; whether it asks you first depends on the assistant. `testerkit_run`, `testerkit_prompts`, `testerkit_project` and `testerkit_discover` don't have the mark ([#224](https://github.com/pragmatest-dev/testerkit/issues/224)).
- **Breaking:** the MCP tool `testerkit_runs` only reads: its action `try_adding_again` is gone ([#224](https://github.com/pragmatest-dev/testerkit/issues/224)). It still lists the refused runs. To add them again, run `testerkit runs recover`, or use **Recover** on the Results page or `POST /api/runs/refused/recover`.
- **Breaking:** `testerkit runs add-again` is `testerkit runs recover`, and the old name is an error that says so; `POST /api/runs/refused/try-adding-again` is `/api/runs/refused/recover`, and its answer counts `recovered` and `still_missing` ([#239](https://github.com/pragmatest-dev/testerkit/issues/239), Y430). It tries to read or save the runs that are missing from the list, and repeats no test.
- **Station** shows the station's name with its serial number, such as `Power bench · BENCH-1`, in `testerkit runs` and `testerkit show`, in the HTML and PDF reports, on the dashboard, in Results and on the run page ([#144](https://github.com/pragmatest-dev/testerkit/issues/144), Y359). Two benches built from one station file can be told apart. Without a name it shows the name of the station file, and without a station file the hostname. Before, `testerkit runs`, `testerkit show` and the reports showed the name of the station file and the dashboard the hostname, also for a named station.
- The tests that run now are in the top bar, beside the bell, as a number such as **2 running** (Y366, [#363](https://github.com/pragmatest-dev/testerkit/issues/363), [#367](https://github.com/pragmatest-dev/testerkit/issues/367)). A click lists every running test of the project, wherever it was started, with its serial number, step and station. A click on one opens its readings, or the live page when it waits for an answer. **ACTIVE TESTS** in the sidebar is gone: it showed run IDs, pushed the menu down, and opened the event log.
- The text for AI agents says what the code does ([#74](https://github.com/pragmatest-dev/testerkit/issues/74)): `testerkit show` takes a run ID and no session ID, `testerkit validate` also checks `sequences/` and `profiles/`, and a retest rate is not given per serial number.
- **Breaking:** rolled throughput yield is 0% when a step failed or errored and never passed ([#130](https://github.com/pragmatest-dev/testerkit/issues/130)). Before, that step was left out, so the number was too high. A step that nothing judged is still left out.
- **Breaking:** Ppk converts readings and limits to the unit of the latest reading ([#329](https://github.com/pragmatest-dev/testerkit/issues/329)), in `testerkit metrics ppk`, the HTTP API, MCP, the Metrics page and `histogram()`. Before, readings in V and mV with limits of the same number went into one mean. A unit that doesn't convert has a row of its own. The table and the page have a new column `Unit`, and each result has `measurement_unit`.
- **Breaking:** the CSV, JSON, HDF5 and TDMS exports hold the values that `observe` saved in a test without conditions ([#386](https://github.com/pragmatest-dev/testerkit/issues/386)). Before, they were missing. A file of the same run can now have more `output_` or `out_` columns, and in JSON and HDF5 a test without measurements has a vector for its values.
- A second `observe` of a name in one test, vector or run, with another value, gives a warning ([#125](https://github.com/pragmatest-dev/testerkit/issues/125), Y338). The last value is kept, as before. **Breaking:** a project whose pytest settings turn warnings into errors now stops at that call. Use two names, or `stream` for many values.
- **Breaking:** when a test loops over `vectors` and a pytest fixture's `params` or `pytest_generate_tests` repeat it, each repeat has vector indexes of its own and `vector_retry` 0 ([#327](https://github.com/pragmatest-dev/testerkit/issues/327)). Two repeats of two vectors are vectors 0 to 3. Before, they were saved as retries of one another. A real retry still counts up. A test that calls `configure()` under the name of a fixture param before its loop also has one vector without readings for each repeat, which holds the param's value.
- **Breaking:** a test class inside another test class is a step of the outer one, such as `TestOuter/TestInner/test_in`, and a failure in it fails the outer class ([#320](https://github.com/pragmatest-dev/testerkit/issues/320), Y75). Before, it was saved beside the outer class as `TestInner/test_in`, and the outer class could pass. A profile key or a saved view that names such a test by its path needs the new path.
- `testerkit history`, and the same over MCP and HTTP, converts readings and limits to the unit of the reading it is about ([#328](https://github.com/pragmatest-dev/testerkit/issues/328)). Before, readings in V and mV were compared as if they had one unit. A reading in a unit that doesn't convert is named and left out of the numbers.
- The sequence editor, also on a profile's tab, shows a limit with the comparator `NE` as `≠ 3.3 V` ([#330](https://github.com/pragmatest-dev/testerkit/issues/330)). Before, it showed `= 3.3 V`, the opposite. The judging was right.
- **Breaking:** every loop over `context.connections` visits every connection, also the second one in a test ([#176](https://github.com/pragmatest-dev/testerkit/issues/176), Y314). Before, it visited what the first had left, usually nothing, so its checks were skipped and the test passed; such a test can now fail. The same holds for one saved `for_characteristic(...)`. After a loop, also one left with `break`, the connection that was active before it is active again, so a reading after the loop is no longer saved with that pin. `next(context.connections)` is not possible any more; write `next(iter(context.connections))`.
- A run whose process is killed right after it starts is listed as `aborted`, with its failed readings ([#122](https://github.com/pragmatest-dev/testerkit/issues/122), Y229). Before, a run killed in about its first second left nothing. The run, the start of each step and every failed or errored reading are saved as they happen.
- **Breaking:** `testerkit data prune` keeps the runs that this version can't show (older or newer format, damaged, not added) and says how many ([#123](https://github.com/pragmatest-dev/testerkit/issues/123), Y336). Before, it deleted them by age like the others. A scheduled prune no longer deletes them, so they take disk space until you run `testerkit data prune --store runs --older-than <days> --refused`, which deletes those and no other run.
- A fixture that was still starting when Ctrl-C came or a time limit ran out starts again for the cleanup step that uses it ([#372](https://github.com/pragmatest-dev/testerkit/issues/372)). Before, that step failed with a bare `AssertionError` before its first line and switched nothing off. What the interrupted start had registered with `request.addfinalizer` now runs, once.
- A sequence can list the parts it is for with `parts:`, as a fixture does ([#111](https://github.com/pragmatest-dev/testerkit/issues/111), Y332). A run on another part stops before any instrument is connected, also for a called sequence; a part built on a listed one with `base:` is allowed, and a run with no part warns. The sequence editor has a field for it, and `testerkit validate` reports a part that doesn't exist and a profile whose fixture and sequence have no part in common.
- **Breaking:** `on_fail`, `on_error` and `timeout_seconds` at the top of a profile need a sequence ([#113](https://github.com/pragmatest-dev/testerkit/issues/113), Y333). A run that uses such a profile and has no sequence stops before the first test and names the settings. Before, they did nothing, without a message. Add `sequence:` to the profile, or remove them; for `on_fail: stop` run `pytest -x`. `testerkit validate` warns about it.
- **Breaking:** an instrument that a test asks for by name, with `instrument("dmm")`, has to be in calibration as one taken as an argument does, in a phase with `instruments_in_calibration` ([#257](https://github.com/pragmatest-dev/testerkit/issues/257)). Before, the run gave a warning and could pass. Now the step is errored before the test gets the instrument, and the run stops.
- **Breaking:** `station.instrument()` of `connect()` reserves an instrument before it connects it ([#259](https://github.com/pragmatest-dev/testerkit/issues/259), Y294). Before, the driver was opened first, and after `ResourceInUse` a second request returned it without a reservation, so two programs controlled one instrument. Now every request raises until the other program lets go, and the driver is never opened. A plain request for an instrument connected with `reserve=False` reserves it. The **Connect** button on an operator page names the holder and stays disconnected.
- **Breaking:** `TESTERKIT_MOCK_INSTRUMENTS`, `TESTERKIT_CHANNELS_SYNC_PUSH` and `TESTERKIT_UTC` take `1`, `true`, `yes`, `on` and `0`, `false`, `no`, `off` in any case; empty is not set, and any other word is an error ([#114](https://github.com/pragmatest-dev/testerkit/issues/114)). Before, `TESTERKIT_MOCK_INSTRUMENTS=true` turned mocks off and the real instruments were opened, and an empty value did too.
- `TESTERKIT_UUT_LOT_NUMBER` is saved as the run's lot number also when the lot is not a required input ([#114](https://github.com/pragmatest-dev/testerkit/issues/114)). Before, the lot was saved empty.
- **Breaking:** a script that uses `connect()` follows `mock_instruments` from `testerkit.yaml`, the default profile and `TESTERKIT_MOCK_INSTRUMENTS`, as a test run does ([#258](https://github.com/pragmatest-dev/testerkit/issues/258), Y283). Before, it opened the real instruments also with `mock_instruments: true`. Write `mock=False` for real ones. A run has one value: `connect()` in a run uses it, and a `mock=` that differs is an error, also `mock=True` in a run on real instruments. The value is saved on the `session.started` event.
- **Breaking:** `measure` and `verify` in a pytest fixture are an error, in its setup and its teardown, at every scope ([#325](https://github.com/pragmatest-dev/testerkit/issues/325), Y348). Nothing is saved for the reading and the test is errored. This includes `setup_method` and `setUpClass`, and a prompt for a number with a `limit:` asked there. Take the reading in the test; a fixture can hand the test a function that measures. Before, the reading was saved in a step of its own, without its test or condition.
- **Breaking:** the CSV report has a column `limit_nominal`, which holds the nominal limit, in place of `nominal`, which was always empty, and a new column `limit_comparator`, both as in the CSV export ([#331](https://github.com/pragmatest-dev/testerkit/issues/331)).
- **Breaking:** `testerkit data prune` of runs, files or channels stops and deletes nothing when a run folder can't be read, a link in one leads nowhere, `runs` or a date folder is a link to an empty folder (as with a disk that isn't connected), or a folder below a date folder is a link ([#350](https://github.com/pragmatest-dev/testerkit/issues/350)). Before, it went on without the runs there, and could delete data they use.
- **Breaking:** a negative `multi_site.child_grace_seconds` in `testerkit.yaml` is an error ([#190](https://github.com/pragmatest-dev/testerkit/issues/190)). Before, it was accepted and the sites were ended at once. Give 0 or more.
- **Breaking:** a sequence step that names a method of a `unittest.TestCase` runs it as pytest does, with `setUp`, `tearDown`, `setUpClass`, `tearDownClass` and `addCleanup` ([#322](https://github.com/pragmatest-dev/testerkit/issues/322)). Before, none of them ran, and a step could pass although its `setUp` would have failed. `skipTest`, `@unittest.skip` and `@unittest.expectedFailure` now mean what they mean in pytest. The method gets no pytest fixtures as arguments any more, so one that takes `verify` or `context` is refused before the first step: take it with an autouse fixture, `self.verify = verify`. `timeout_seconds` counts the method alone, not `setUp` and `tearDown`. In an `IsolatedAsyncioTestCase` step, `verify` and `measure` record on the step.
- **Breaking:** a station asset gives a `resource_name` for every role that has one in the station file, also an identical one such as an alias ([#254](https://github.com/pragmatest-dev/testerkit/issues/254), Y323). Before, a role left out kept the first bench's address without a message, and a run on the second bench could control the first bench's instrument. Now a run and `testerkit station check` stop before any instrument is connected, and `testerkit validate` and the station editor report it. An asset with the same `hostname` as the station file is not affected. Add the missing addresses; `testerkit validate` lists them.
- **Breaking:** a filter for an event type that doesn't exist is an error that names the closest one, in `testerkit events`, the HTTP API, the MCP tool, the Events page and `on_event` ([#307](https://github.com/pragmatest-dev/testerkit/issues/307), Y325). Before, the answer was empty. Use a type from the [Events reference](docs/reference/event-types.md). Event files that hold such a type still open.
- **Breaking:** the event types that nothing ever wrote are gone: `fixture.uut_scanned`, `fixture.calibration_warning`, `diagnostic.warning` and `diagnostic.error`, and the fields `row_counts` of `run.materialized` and `site_names` of `session.started` ([#307](https://github.com/pragmatest-dev/testerkit/issues/307), Y325). A program that waited for one never got it. Event files from 0.7.0 on still open, also with `sync.arrived` and `sync.release`, which only runs from before 0.8.0 have.
- **Breaking:** a run started in a folder inside the project, such as `tests/`, now uses the project's settings, profile, mock setting, fixture, station, assets and definitions ([#100](https://github.com/pragmatest-dev/testerkit/issues/100), [#254](https://github.com/pragmatest-dev/testerkit/issues/254), Y284), so its result can change. Before, it ignored most of `testerkit.yaml`: limits were missing, `mock_instruments: true` was ignored the real instruments were opened, and a second bench used the first bench's addresses. `connect()`, `testerkit station check`, `testerkit validate`, the other commands, the MCP tools and the operator pages and editors find the project the same way. A profile key that names a test outside the folder is no longer an error there. Now stopped before the first test: a run whose start folder and pytest root folder are in two different projects, and a `--station` or `--fixture` path, or a link, to a file of another project, also when the run has no project. A `--data-dir` you type is unchanged.
- **Breaking:** `testerkit.connect()` uses the same station and addresses as a test run on that computer. Before, it took the station file's addresses also on a second bench, so a script could control the first bench's instrument. Now the station asset with this computer's `hostname` replaces them, and an asset that leaves out an address stops it, also with `mock=True`. Without a name, it chooses as a run does: the computer's `hostname` before `default_station`, or the only station. Refused now, as in a run: a station that is only a base, a mistake in any station or asset file of the project, and, without a name, a mistake in any profile and files that disagree about this computer. These raise `ConfigError`, also when no station can be chosen. A name with no station file still raises `FileNotFoundError`.
- **Breaking:** an AI agent's start that sends `inputs`, a serial number or a part number has to say in `relayed` which of them it only passes on from a person (`testerkit_run`, and `POST /api/runs` with `started_by: agent`). `[]` means the agent chose them all. Without it the start is refused ([#250](https://github.com/pragmatest-dev/testerkit/issues/250), Y282).
- **Breaking:** `testerkit_prompts` needs `answered_by` to answer a prompt: `agent_relayed` for a person's answer that the agent passes on, `agent` for its own. There is no default, and `operator` is refused over MCP ([#250](https://github.com/pragmatest-dev/testerkit/issues/250)).
- **Breaking:** a saved value says who or what gave it: `operator`, `agent_relayed`, `agent`, `auto_answer`, `code` or `config`. Required inputs were all saved as `operator`; one given by a CI job is now `config`, and an answer an agent passes on is `agent_relayed`. In a run an agent started, `uut_identity_source` is `agent` or `agent_relayed` for a serial or part number the agent sent ([#250](https://github.com/pragmatest-dev/testerkit/issues/250), Y280).
- **Breaking:** a value from `params:` or `sweeps:` of a sequence or a profile is saved with the source `config`, where it was saved as `code`, so a filter on `source_method = "code"` finds fewer values. A value that `configure()` replaces is `code`, and an answer handed to a step with `{output: ...}` keeps the source of the answer. Data saved by 0.7 keeps what it says ([#349](https://github.com/pragmatest-dev/testerkit/issues/349), Y280).
- A cleanup step that waits for an instrument says which run holds it, and that `reserve:` keeps the instrument until cleanup has ended. Before, it waited without a word while the output stayed on. Messages about an instrument in use also give the run ID of the holder when it is known.
- **Breaking:** a `limit` on one of the `required_inputs` in `testerkit.yaml` is an error. It was accepted and never checked, so any answer passed. Remove it; to judge an answer, ask for it in a step with `prompt:`.
- **Breaking:** the results client and `TestHarness.measure` refuse a limit that can't judge a value, as `verify` does ([#85](https://github.com/pragmatest-dev/testerkit/issues/85)): the reading is `errored` and the call raises `ConfigError`. Write `low` or `high` in place of `nominal` alone, or add `comparator="EQ"` or `"NE"`, which take `nominal` only. A client script saves the reading only if it calls `finish()` or `abort()`, so call `abort()` when an error stops it.
- **Breaking:** `EQ` or `NE` with a `nominal` of NaN is refused, also by `verify` ([#85](https://github.com/pragmatest-dev/testerkit/issues/85)). Give `nominal` a value.
- **Breaking:** a plain dictionary in `TestHarness(limits=...)` now judges the reading, as one in `config["limits"]` does ([#85](https://github.com/pragmatest-dev/testerkit/issues/85)). Before, it was ignored. A dictionary that isn't a valid limit is an error.
- **Breaking:** a run, step or vector that ended and was saved without an outcome, as an older results client could, is `done`. A step that never ran or was cut off reads as before. `testerkit show`, `testerkit runs --json`, the Results list, the run page and the HTTP API give `done`, and `--outcome done` finds it. Before, most of them gave no outcome. `testerkit show` gives `running` for a run that hasn't ended. Loading such a file in Python gave `passed` for the run, and for a step or vector without an outcome, also when it hadn't ended; each is now `done` if it ended, and has no outcome if not. The saved files don't change.
- **Breaking:** STDF exports have other test numbers, bins and flags, so a program that reads them has to be set up again ([#109](https://github.com/pragmatest-dev/testerkit/issues/109), Y304). A test number is now calculated from the step, the reading, its pin and its sweep values, instead of from the position of the step. Numbers, text, true and false from a pytest fixture's `params` and from `pytest_generate_tests` count as sweep values do; any other value doesn't, and the export warns. An object as a sweep value doesn't count either, nor bytes, a set or a list that holds one: readings that differ only in it share one number, and the export warns (Y345). Before, it counted as the text Python prints for it, which could change the number with every run. Failed readings and units are now marked as failed. Bin 1 is only a run that passed; a done, stopped or errored run was in bin 1 and is now in bin 0 as "no pass/fail result". The end time and the git commit are filled in. A value of NaN or infinity from a sweep, a pytest fixture's `params` or `pytest_generate_tests`, and a value or limit too large for STDF, now stop the export. See [STDF](docs/reference/export-formats.md#stdf).
- **Breaking:** STDF exports keep characters outside ASCII ([#319](https://github.com/pragmatest-dev/testerkit/issues/319), Y346). A serial number, unit or other text that held one is written differently: `SN-µ1` is `SN-<U+00B5>1` and the unit `µV` is `uV`. Spaces, tabs and line ends at the start or end of a text are written as codes too, except around a unit. Before, they were `SN- 1` and `V`, and the ends were removed, all without a warning. The export now warns about each text that it writes differently or cuts at 255 characters. See [Characters](docs/reference/export-formats.md#characters).
- **Breaking:** a project's own fixture can have the name of any of TesterKit's, and TesterKit no longer uses it for its own work ([#280](https://github.com/pragmatest-dev/testerkit/issues/280)). Before, one called `context`, `part`, `station_config`, `fixture_config`, `instrument_records` or `mock_instruments` could make every test error, and where it didn't, TesterKit used it too. If you replaced one of these to change what TesterKit does, choose with `--station`, `--fixture`, `--uut-part-number` or `--mock-instruments` instead. A fixture such as `pins` that gets TesterKit's `pins` through a helper function is an error; take it as an argument, `def pins(pins):`.
- **Breaking:** an instrument that the chosen fixture routes through is a switch, also when its `type` isn't `switch` ([#116](https://github.com/pragmatest-dev/testerkit/issues/116), Y316). A test that takes it waits for other runs' routes, `open_all()` is refused while another run has a route closed, sites can share it as a switch, and a run with several sites first opens the channels that a killed run left closed, as a run with one site already did. Before, this needed `type: switch`. Nothing to change in your files; if a test calls `open_all()` while other runs use the switch, open only your own channels.
- A test class whose fixture keeps channels of a switch, and one of whose tests takes the whole switch, holds the whole switch from its first test ([#116](https://github.com/pragmatest-dev/testerkit/issues/116)). Before, two such runs could each keep a channel and wait for the whole switch for ever, also with `type: switch`. Other runs may now wait longer.
- **Breaking:** the check for places that keep and take instruments in opposite orders knows that a whole switch and one of its channels are in each other's way ([#116](https://github.com/pragmatest-dev/testerkit/issues/116)). A class that keeps a channel while a test in it takes the supply, and one that keeps the supply while a test takes the whole switch, are refused in one run, and one of two such runs waits for the other to end. Before, they could wait for each other for ever. Let both take the instruments in the same order.
- A test that waits for a whole switch no longer keeps its address meanwhile ([#116](https://github.com/pragmatest-dev/testerkit/issues/116)). Before, with a meter and a switch at one address, it and a run that kept a channel and then took the meter could wait for each other for ever.
- **Breaking:** `testerkit station check` fails a role without a driver when nothing answers `*IDN?` at its address, and exits 1 ([#135](https://github.com/pragmatest-dev/testerkit/issues/135)). Before, an address with nothing there could be called reachable. An instrument on such a role that doesn't answer `*IDN?` at all now fails the check too: give the role a `driver`.
- With no VISA library, `testerkit discover`, `station check`, `station setup`, `fixture setup` and a run say so and how to get one ([#146](https://github.com/pragmatest-dev/testerkit/issues/146)). A role without a driver uses whichever VISA library is installed, no longer only `pyvisa-py`.
- **Breaking:** The LXI and serial scans give VISA addresses (`TCPIP::<ip>::INSTR`, `ASRL/dev/ttyUSB0::INSTR`), and a serial port's USB adapter is no longer reported as an instrument, so setup doesn't write it ([#147](https://github.com/pragmatest-dev/testerkit/issues/147)). `pip install "testerkit[ni]"` installs the package for the NI scan. The LXI scan lists IPv4 addresses only. Setup asks once about an address that two scans return.
- **Breaking:** `--protocol` with an unknown name is an error that lists the known ones, with exit code 2, on `discover`, `station setup` and `fixture setup` ([#304](https://github.com/pragmatest-dev/testerkit/issues/304), [#147](https://github.com/pragmatest-dev/testerkit/issues/147)). Before, the command scanned nothing. Correct the name in scripts that pass it.
- **Breaking:** `channels.live` and `channels.window` give the `value` column as values, not as JSON text ([#136](https://github.com/pragmatest-dev/testerkit/issues/136)): numbers for a numeric channel, as `channels.query` returns them. A list channel gives the list, with its spacing in `sample_interval_seconds`, in `live`, `window` and `latest` too. Code that decoded each value with `json.loads` has to stop doing so.
- **Breaking:** `pins["VOUT"]` now gives the connection at the pin, not the instrument, and `pins.channel()` is gone ([#101](https://github.com/pragmatest-dev/testerkit/issues/101), Y293). Calling a driver method on it is an error that shows the new form:

  ```python
  # Before
  pins["VOUT"].measure_dc_voltage(pins.channel("VOUT"))

  # Now
  vout = pins["VOUT"]
  vout.instrument.measure_dc_voltage(vout.instrument_channel)
  ```

  `connections["vout_measure"]` and a loop over `connections` or `context.connections` give the same object, with `instrument` and `instrument_channel`. A name works without listing it in the step. `context.connections` is no longer `None` in a test without connections. TesterKit warns when a driver method with a `channel` argument used another channel than the wired one; before, the reading was saved under the wired channel without a word. An instrument that a test reaches through `pins`, `connections` or a connection its step lists, also one that comes from a characteristic, is now connected and reserved before the test; one that a test looks up with `context.connections["load"]` without listing it is at the lookup. A test that checked `context.connections is not None` before a loop should drop the check: a loop with nothing to visit is an error.

- **Breaking:** taking the `connections` argument now asks for wiring, as taking `pins` does, so a run that started before may not start, or may ask which fixture: where no `--fixture`, profile or `default_fixture` names one, the only fixture that fits is chosen, none that fits is an error, and several are an error or a question ([#101](https://github.com/pragmatest-dev/testerkit/issues/101)). Name the fixture with `--fixture` or `default_fixture`. A test whose `testerkit_connections` gives channels, such as `dmm=["1"]`, needs none.
- **Breaking:** the `connections` argument takes the instruments of what its step lists (`characteristics:` or `connections:`), as a test that takes `context` does, and of all the site's connections when nothing is listed or a listed name can't be read before the test ([#101](https://github.com/pragmatest-dev/testerkit/issues/101), Y400). An instrument it takes that is offline or can't be connected stops the run, also when the test doesn't use it, and one that another run holds is waited for. Connect it, mock it with `mock: true`, or list on the step what the test measures.
- `verify` and `measure` take `connection=`, also those imported from `testerkit`, so a reading outside a loop is saved with its pin, instrument and channel ([#101](https://github.com/pragmatest-dev/testerkit/issues/101), Y295).
- A step or marker that lists `connections` or `characteristics`, with a test that uses none of their connections, now gives a warning; before, the step was errored ([#155](https://github.com/pragmatest-dev/testerkit/issues/155), Y296). A limit that names a characteristic asks for nothing.
- **Breaking:** a fixture in a test file or test class with the name of an instrument of the station is now an error, as in `conftest.py`, also a wrapper such as `def dmm(dmm):`, and `testerkit validate` fails it; before, it replaced the instrument without a word ([#106](https://github.com/pragmatest-dev/testerkit/issues/106), Y302). Give it its own name, such as `def my_dmm(dmm):`.
- **Breaking:** the button that ends a run from a prompt is **Stop run**, and it asks once before it does ([#241](https://github.com/pragmatest-dev/testerkit/issues/241), Y276). Closing the window with Esc leaves the prompt open, as before. "Cancel" is no longer a word for ending a run, and the old names are not kept:

  | Old | New |
  |---|---|
  | `testerkit prompts answer <id> --cancel` | `--stop` |
  | `cancelled` in an answer over HTTP or MCP | `stopped` |
  | `TESTERKIT_USE_AUTO_ANSWERS=cancel` | `stop` |
  | saved `response_type` `cancelled` | `stopped` |
  | `testerkit.prompts.PromptCancelledError` | `PromptStoppedError` |

  The variable now takes only these words, in any case: `1`, `true`, `yes`, `on` (on); `0`, `false`, `no`, `off` (off); `stop`. Empty is not set. Any other word, `cancel` included, ends the launch with an error before anything connects (before, it turned auto answers on). Events saved by 0.7.0 or newer that say `cancelled` are read as `stopped`.

- **Breaking:** an answer that TesterKit gives by itself is an "auto answer" everywhere ([#227](https://github.com/pragmatest-dev/testerkit/issues/227), Y275). The `auto_answer:` and `auto_answers:` keys stay. The old names of the switch are not kept, and using the option, the profile key, the launch field or the Python argument says the new one:

  | Old | New |
  |---|---|
  | `pytest --auto-confirm` | `pytest --use-auto-answers` |
  | `TESTERKIT_AUTO_CONFIRM` | `TESTERKIT_USE_AUTO_ANSWERS` |
  | `auto_confirm:` in a profile | `use_auto_answers:` |
  | `auto_confirm` in a launch request and in MCP `testerkit_run` | `use_auto_answers` |
  | saved source `stand_in` | `auto_answer` |
  | `testerkit.prompts` `ask(stand_in=...)`, `NO_STAND_IN`, `auto_confirm_active` | `ask(auto_answer=...)`, `NO_AUTO_ANSWER`, `auto_answers_active` |

  `TESTERKIT_AUTO_CONFIRM` is no longer read: rename it in CI settings. Events and runs saved by 0.7.0 or newer that say `stand_in` are read as `auto_answer`; the files are not changed.

- **Breaking:** a question to the operator is a "prompt" and replying is "answer" on every surface ([#228](https://github.com/pragmatest-dev/testerkit/issues/228), Y274). The old names are not kept:

  | Old | New |
  |---|---|
  | `testerkit dialogs list`, `testerkit dialogs answer` | `testerkit prompts list`, `testerkit prompts answer` |
  | MCP `testerkit_dialogs`, `action="respond"`, `dialog_id` | `testerkit_prompts`, `action="answer"`, `prompt_id` |
  | HTTP `GET /api/dialogs`, `/api/dialogs/{dialog_id}` | `GET /api/prompts`, `/api/prompts/{prompt_id}` |
  | HTTP `POST /api/dialogs/{dialog_id}/respond` | `POST /api/prompts/{prompt_id}/answer` |
  | the `dialogs` list of those answers | `prompts` |
  | events `dialog.opened`, `dialog.answer_offered`, `dialog.responded` | `prompt.opened`, `prompt.answer_offered`, `prompt.answered` |
  | event fields `dialog_id`, `dialog_type` | `prompt_id`, `prompt_type` |
  | type `input` | `text` or `number` |
  | `testerkit.data.events` `DialogOpened`, `DialogAnswerOffered`, `DialogResponded`, `DialogAnswer` | `PromptOpened`, `PromptAnswerOffered`, `PromptAnswered`, `PromptAnswer` |

  Events saved by 0.7.0 or newer are read under the new names, and the first start after the upgrade rebuilds the events index. Event files are now schema 0.3: an earlier TesterKit that shares the data folder leaves them unread. A saved `input` prompt whose event does not say whether it asked for text or a number (the event of its answer) has no `prompt_type`. Asking for events by an old name, as in `testerkit events --event-type dialog.opened`, is an error that gives the new name.
- **Breaking:** in a `for v in vectors` loop, a vector that passed a reading and then raised or was stopped is saved with what ended it (`errored`, `failed` or `terminated`), not as `passed` ([#312](https://github.com/pragmatest-dev/testerkit/issues/312)).
- **Breaking:** a whole number between 2⁵³ and 2⁶³, either sign, among a run's inputs or outputs is given out exactly, not as a rounded decimal number: `9007199254740993` was `9007199254740992.0` ([#343](https://github.com/pragmatest-dev/testerkit/issues/343)). This is so in `StepsQuery`, `testerkit steps` and `show`, the reports, the HTTP API and MCP, also for the values that `include` adds to the values of an input set. Charts, and groups of `parametric` and `histogram` by an input or output, still round it.

### Removed

- The System Designer (`/designer`) has no **Auto-Match** button any more. It guessed the wiring from pin names and could tie the grounds of isolated supplies together. Wire by clicking a pin, then a terminal.

### Fixed

- A run saved with `TesterKitClient` has the name of the computer in `station_hostname`, as every other run has. Before, it was empty, and the metrics showed all these runs under the station `unknown`.
- With `files.backend` set, the list of files has every file and `testerkit forward` uploads them. Before, a file saved while no service was running was missing from the list, and none was uploaded. The files service is restarted when the place changes. A folder of `files.backend` that is not there, such as an unmounted share, is an error and not an empty list, and `forward` still sends the runs. A page of a file no longer stops the other pages while a slow place answers ([#194](https://github.com/pragmatest-dev/testerkit/issues/194)).
- A program that was started before TesterKit was updated no longer stops the services of the new version. It says that TesterKit was updated and which program to restart, and a run that is going keeps saving its data. Before, the old and the new program stopped each other's services again and again, and lists of runs came back empty or failed ([#207](https://github.com/pragmatest-dev/testerkit/issues/207)).
- `testerkit forward` uploads a run that lasted for days: it is filed under the day it started, which the upload no longer read.
- `testerkit data prune` deletes both files of a run that is in both run folders. Before, the first prune kept the second and reported a run this version can't show.
- `inputs` of a run started over HTTP or by an AI assistant takes a number as well as text, such as `{"ambient_temp": 23.4}`. Before, a number was refused.
- The **Catalog** tab of the Instruments page lists every file in `instruments/`, also several of one type, and a click opens that file ([#461](https://github.com/pragmatest-dev/testerkit/issues/461)). Before, it listed only the first of each type.
- `testerkit validate`, the sequence editor and the start of a run report a step whose comparator needs a value the part's band lacks at a planned condition ([#333](https://github.com/pragmatest-dev/testerkit/issues/333)).
- Reading or forwarding a streamed record with a list named `value` and a `sample_interval_seconds` field keeps every field ([#405](https://github.com/pragmatest-dev/testerkit/issues/405)).
- Checking whether a process is running on Windows no longer risks sending it Ctrl+C ([#421](https://github.com/pragmatest-dev/testerkit/issues/421)).
- The runs index keeps inputs and outputs with names such as `switch_channel` and `heater_resource`. Reading vectors from Parquet also keeps those inputs ([#412](https://github.com/pragmatest-dev/testerkit/issues/412)).
- A chart's axis no longer starts or ends with a number of 16 digits, such as `3.1073973343483576` on **Measurements** ([#414](https://github.com/pragmatest-dev/testerkit/issues/414)). An end worked out from the data has no label.
- A station or fixture given by file path (`--station-definition config/bench2.yaml`) has its section in the run configuration, with the files of that path and its `base:` files. Before, a file outside `stations/` or `fixtures/` had no section, and a file with the name of one inside was recorded as that one ([#409](https://github.com/pragmatest-dev/testerkit/issues/409)).
- A record in a channel keeps every field ([#175](https://github.com/pragmatest-dev/testerkit/issues/175), Y311). A field that a later write added was lost without a message, a write that left one out stopped the test with a `KeyError`, and an empty first value fixed the field as text.
- The editors open with NiceGUI 4, which a new install gets: `/sequences/<id>/edit` answered with an error and `/project/edit` stayed empty. `testerkit serve --reload` starts with it too. NiceGUI 3.5 and newer still work.
- With the newest FastAPI, building the server's app twice in one process adds the API once.
- A copied, moved or renamed project folder keeps its runs, events, channels and files: TesterKit builds the indexes of runs, events and channels again from the files. Before, a copy could report runs as not added and ask you to remove "one copy" of a file that existed once. The message for a real second copy now names both files.
- Ppk no longer shows a small mean or sigma, such as 0.2 uA saved in amperes, as 0.
- Failures by measurement and the step times of `timing_stats` identify a step by its path, as the failures by step do. Two calls of one sequence were one row, and one step's time was left out. A row of the failures by measurement is now named like `cold/rail_5v: v_rail` and has a `step_path`.
- A run stopped during the settling time of a switch route opens the relays. They stayed closed, because the route was noted only after the wait.
- A committed station, part or other definition file in a git submodule is saved with the run as committed ([#390](https://github.com/pragmatest-dev/testerkit/issues/390)). It was saved as modified.
- A step with limits on characteristics at different pins no longer warns in every run about "a loop over `context.connections`" ([#365](https://github.com/pragmatest-dev/testerkit/issues/365)). The warning came also when the test has no such loop. A check in a loop that is at the pin of another characteristic still stops the step, and the error names both pins.
- A programmatic `TestHarness.step()` that raises outside a vector now records the exception on the step and rolls its outcome up to the run, rather than reporting a completed step ([#406](https://github.com/pragmatest-dev/testerkit/issues/406)).
- `--no-test-profile` now skips both `TESTERKIT_TEST_PROFILE` and the project's `default_profile`. Giving it with `--test-profile` is an error. The launch form also offers **(none)** when the server sets the variable ([#361](https://github.com/pragmatest-dev/testerkit/issues/361)).
- The Measurements chart keeps the same legend order and colours when reloaded with the same conditions. Numeric inputs are ordered by value ([#395](https://github.com/pragmatest-dev/testerkit/issues/395)).
- A sequence step with `retry` now retries a failed or errored `unittest` subtest even when the method calls `skipTest` afterwards ([#371](https://github.com/pragmatest-dev/testerkit/issues/371)). Before, the step recorded the failure but stopped after one attempt.
- `testerkit validate` reports a `default_station` or a `default_fixture` in `testerkit.yaml` that names no file, with the message a run gives, instead of passing the project ([#355](https://github.com/pragmatest-dev/testerkit/issues/355)). A `default_station` given as a path to an existing file is accepted, as a run accepts it. Before, only the run found it, before its first test.
- The bell is amber while a question waits for an answer. It stayed blue, and only its shape changed.
- **Breaking:** a value marked `skip`, or `skipif` with a true condition, is left out of a test's own `vectors` loop, and its vector is listed as skipped with the reason (Y350). Before, the mark was ignored and the test ran the value. Any other mark on a value of such a loop, such as `xfail`, is now an error. A `{value, id, marks}` entry in the `sweeps` of a sequence or of its steps now means what it means in a profile (Y350); before, the test got the dictionary.
- **Breaking:** `Waveform` and `XYData` refuse an argument they don't know, such as `to=` for `t0=`, and `Waveform` refuses two different units ([#124](https://github.com/pragmatest-dev/testerkit/issues/124), Y337). Before, they were dropped without a message. `measure` and `verify` given a curve say to save it with `observe`.
- **Breaking:** `testerkit export <session id>` writes one file for each run of the session, in every format ([#118](https://github.com/pragmatest-dev/testerkit/issues/118), Y334). Before, a session with several units gave one CSV file with every reading under one serial number, and in the other formats one run only. A script that expects one file for a session now gets one for each run.
- **Breaking:** the JSON export has a vector for each pass and each attempt, with its own `params` ([#338](https://github.com/pragmatest-dev/testerkit/issues/338)). Before, the readings of a swept class or of a called sequence in a sweep were in one vector, beside the condition of the first pass, and so were those of all attempts. A vector's `index` is now numbered as in HDF5 and MDF4, counting on through the passes, and `retry` of a test without vectors is the attempt of the step.
- **Breaking:** a test that takes `vectors` gets the values of `@pytest.mark.parametrize` as pytest gives them ([#352](https://github.com/pragmatest-dev/testerkit/issues/352)). Before, `pytest.param(5)` arrived as `(5,)` and was saved so, a dictionary arrived as its method `values` and stopped the test, and a `{value, id}` entry of a sweep did too. Readings of `pytest.param` values are now saved under the value, so their condition and STDF test number differ from before.
- The Results page, the Measurements page and the past readings in an editor no longer miss a run that has just ended. An open page could show it as still running, or not at all, until reloaded ([#321](https://github.com/pragmatest-dev/testerkit/issues/321)).
- The live page of a run that stopped early keeps the progress bar where the run ended and says how far it got, such as **6 of 10 steps**. Before, the bar jumped to full ([#364](https://github.com/pragmatest-dev/testerkit/issues/364)).
- **Breaking:** **Profile** on the Launch page starts at the profile the run will use, such as **development (default)**, and **(none)** runs without a profile. Before, **(none)** ran the default profile without saying so. A default profile with a sequence now fixes the **Sequence** field. A link with an empty `test_profile=` means no profile ([#334](https://github.com/pragmatest-dev/testerkit/issues/334)).
- In a short window, such as a panel of VS Code, a table keeps its header and some rows and the page scrolls. Before, a table could shrink until no row showed ([#373](https://github.com/pragmatest-dev/testerkit/issues/373)).
- An STDF export writes a part count record, `PCR`, which the standard requires ([#326](https://github.com/pragmatest-dev/testerkit/issues/326)). Before, a strict reader could refuse the file or show no part count.
- A test class whose sweep holds values that are equal in Python, such as `1`, `True` and `1.0`, saves each pass with its own value. Before, they were saved as one pass with the first value.
- Ctrl-C or Stop during the delay before a retry, in a sequence run, ends the delay at once and tears down every fixture (the delay of a `flaky` marker written in code still runs to its end first). The delay ran to its end, and the module and session fixtures were then never torn down, which could leave an output on.
- Sites that save a file under the same name at the same moment each keep their own, as `packages.json`, `packages_2.json` ([#139](https://github.com/pragmatest-dev/testerkit/issues/139)). Before, one could replace the other's, so a run had no package list or run settings.
- `testerkit sbom` and `testerkit show --env` give the packages the run used, not those installed now. `pytest` saves them with each run, as `packages.json`. A run without that file says so: `sbom` writes nothing and exits 1 ([#139](https://github.com/pragmatest-dev/testerkit/issues/139)).
- With `pytest --data-dir`, the run's configuration file is saved in that folder with the run; before, it went to the project's data folder. Files saved there by earlier versions stay where they are and are listed as before ([#139](https://github.com/pragmatest-dev/testerkit/issues/139)).
- An event is left out as late when it happened after its session ended, by the event's own time, not by when it arrived or which file holds it ([#63](https://github.com/pragmatest-dev/testerkit/issues/63)). Before, a rebuilt events index could hold events that live writing had dropped, or drop events that a sweep's or site's own process wrote before the end. An end that TesterKit writes for a dead or silent session makes nothing late, and a run's own `run.ended` is never late. A late event is not on the Events page or in `testerkit events`, and stays in the event files. One that was already listed leaves the list when the end arrives. The background service's log gets one line for each such session. The events index rebuilds once on the first start, and the event files don't change.
- A run whose serial number has a character such as `/` in it, or is very long, stays in the results ([#350](https://github.com/pragmatest-dev/testerkit/issues/350)). Before, it went missing when the runs index was built again, and a very long serial number could not be saved. Such characters are replaced in the file name only; the serial number is unchanged. Runs that an earlier version left in a subfolder named after their start time and ID come back without their files being moved. Runs saved with a serial number ending in `.tmp` stay hidden. The names of files saved with `observe` or `testerkit.files` follow the same rule.
- A run whose process was killed is ended as `aborted` within seconds, also when the background services were killed with it or ended its session first ([#121](https://github.com/pragmatest-dev/testerkit/issues/121)). It could stay `RUNNING` for 15 minutes.
- A step whose time limit runs out no longer ends the whole session with pytest's `INTERNALERROR` in rare cases. It happened when the time ran out between two lines of Python.
- When a `unittest` test method and its `tearDown` both fail, the step's message shows both errors ([#370](https://github.com/pragmatest-dev/testerkit/issues/370)). Before, the error of `tearDown` was shown nowhere, and the run said `errored` without a reason.
- The `testerkit-stations` skill tells an agent to take all safe wiring readings before it judges them, and the `testerkit-analysis` skill to compare runs with `testerkit history` ([#369](https://github.com/pragmatest-dev/testerkit/issues/369)).
- With several sites, a second stop that comes right after the first reaches the sites too. It could get lost.
- A time limit ends a test that is inside a `subtests.test()` block. The block recorded it and went on, so the rest of the test ran with no limit.
- A run that records a whole number outside the signed 64-bit range, such as a register value of `0xFFFFFFFFFFFFFFFF`, is no longer missing from all results ([#343](https://github.com/pragmatest-dev/testerkit/issues/343), Y342). The run file has its digits in `value_text`, and the HTTP API, the CLI, MCP and the JSON, HDF5 and TDMS exports give it as text.
- A run whose file can't be written is no longer lost without a word ([#343](https://github.com/pragmatest-dev/testerkit/issues/343), Y342). `testerkit runs` and the Results screen say so, and it is listed as `Not saved` with the cause. It is saved from its events when the runs service starts and connects to the events service, or with `testerkit runs add-again`. Runs lost this way before come back, as far as their events still exist.
- A run that ended while the events service was restarting no longer stays missing until the next restart.
- After `testerkit daemon restart events`, or after the events service was killed, runs are saved again and a killed run is ended, without a restart of the runs service ([#343](https://github.com/pragmatest-dev/testerkit/issues/343)). A run is no longer missed when the events service is killed while it builds its index.
- A run whose `run.ended` comes after the end of its session no longer stays `running` for ever.
- A run that keeps failing to be saved records its cause once, not at every try.
- The list no longer lags the run file by several seconds for a run with many readings.
- A run is no longer saved short, such as with 1 of its 10 readings and as passed, when it ends while the events index is being built again, for example after an upgrade ([#343](https://github.com/pragmatest-dev/testerkit/issues/343)). The file is written only when the events service has read every event file, and until then the run waits. For the same reason, a run or a session whose end is not read yet is no longer closed as aborted or abandoned.
- **Breaking:** a run with an event that can't be read is listed as `Not saved` and names the event's type; before, it was saved without that event ([#343](https://github.com/pragmatest-dev/testerkit/issues/343)).
- **Breaking:** A numpy number or bool, such as a sweep value from `numpy.arange`, is saved as that number, not as text such as `np.int64(1)`. A sweep over numpy integers or `float32` values starts a new history once, because older runs hold that text ([#109](https://github.com/pragmatest-dev/testerkit/issues/109)).
- A stop during a `unittest.TestCase` in a run without a sequence now runs `tearDown` and the `addCleanup` functions; before, both were skipped and an output could stay on ([#105](https://github.com/pragmatest-dev/testerkit/issues/105)).
- A closed terminal (SIGHUP) now interrupts a script that uses `connect()`, so its `finally` runs as after `kill`; before, the script ended at once ([#105](https://github.com/pragmatest-dev/testerkit/issues/105)). A repeated SIGHUP, or one that comes while a `finally` runs after Ctrl-C, `kill` or `input()` finding its input ended, doesn't cut it short; a `finally` reached normally or after another error is still cut. At an interactive Python prompt a closed terminal ends the process as before.
- Reading a channel no longer fails now and then with `connection has an unfinished result`, which also left samples out of live views until their file was complete. When the programs of two or more sessions died, the sessions are ended again.
- `station.observe` on a `connect()` station saves a `Waveform`, as `observe` does in a test; before, it raised `ValueError` ([#269](https://github.com/pragmatest-dev/testerkit/issues/269)).
- For contributors: a part that one of our own tests makes active no longer stays active after its pytest session ([#302](https://github.com/pragmatest-dev/testerkit/issues/302)).
- For contributors: a test that sends stop signals to its own process waits until the site runs, so it no longer kills the test worker on a busy computer ([#297](https://github.com/pragmatest-dev/testerkit/issues/297)).
- For contributors: the notes and comments no longer describe `TESTERKIT_SKIP_DAEMON_NOTIFY`, which nothing reads ([#173](https://github.com/pragmatest-dev/testerkit/issues/173)).
- **Breaking:** JSON, HDF5 and TDMS exports give each step its own outcome and end time. A test class or a called sequence gave them to its last step, which could say `failed` although it passed, and a run saved before still exports those wrong values. A swept test or class had the outcome of its last vector only, so it could say `passed` after a failed one. HDF5 and TDMS no longer stop at a step without an outcome ([#318](https://github.com/pragmatest-dev/testerkit/issues/318)).
- **Breaking:** the start time in an MDF4 file is that of the run, not of the export, and `testerkit export` no longer replaces a file in a read-only folder. A run without a station exports to STDF, TDMS and HDF5; before, the export ended in a traceback. TDMS also holds text conditions and outputs, as text channels. An MDF4 file now holds the serial number, part number, run ID, start time and outcome. An export that fails says why in one line, writes no file and leaves an earlier file of the same name as it was. **Breaking:** MDF4 and HDF5 keep every vector, and of a repeated reading the last one. A retried test, and a test without its own sweep in a swept class, now export to HDF5; before, the export stopped. An MDF4 file of a swept class has a sample for each pass, not only for the last, also for a `vectors` loop in the class, and the limits of a retried reading are those of its last attempt. `testerkit export` says which readings it left out ([#119](https://github.com/pragmatest-dev/testerkit/issues/119)).
- The Overview of a run counts passed, failed, errored and not run steps separately, and its pass rate counts only passed and failed steps. A retried step counts once, by its last attempt, there, in `testerkit show` and on the Results screen, and `show` says `running` for a step that has not ended ([#129](https://github.com/pragmatest-dev/testerkit/issues/129)).
- The vectors of a stopped sweep that never ran are listed, with their values and the reason, by `testerkit show`, the run page and the HTML and PDF reports ([#128](https://github.com/pragmatest-dev/testerkit/issues/128)).
- A run's saved configuration lists only the mock option that was given, `--mock-instruments` or `--no-mock-instruments` ([#293](https://github.com/pragmatest-dev/testerkit/issues/293)).
- Commands say what is wrong and what to do: `testerkit data prune` outside a project is refused in one line, `testerkit serve` says that its port is in use before it starts and names `--port`, `testerkit asset cal` names the changed file and says to commit it when git tracks it, and the notice about one run that is not shown says "it", not "they" ([#171](https://github.com/pragmatest-dev/testerkit/issues/171)).
- **Breaking:** `testerkit serve --port` refuses a port above 65535. The server started on another port than the one it printed: 70000 became 4464 ([#171](https://github.com/pragmatest-dev/testerkit/issues/171)).
- **Breaking:** `--since` and `--until` of `testerkit metrics` count runs by when they started, as `testerkit runs` does, so the same command can count other runs than before ([#132](https://github.com/pragmatest-dev/testerkit/issues/132)). A time or `4h` counts from that moment, and a `--since` date from midnight at its start on this computer (UTC with `--utc`); before, only whole days were compared, on a date turned into UTC first. An `--until` date includes its day. A week or month that begins before `--since` shows the runs inside the window; it was left out. In HTTP, MCP and Python a date is still the station's day, itself included, and a date with a time now counts from that time, not from whole days.
- **Breaking:** `testerkit runs --until` with a date alone includes that day, as `testerkit metrics` does; it stopped at midnight as the day started, so the same command now lists more runs ([#132](https://github.com/pragmatest-dev/testerkit/issues/132)). For the old result, give the time, such as `2026-12-28T00:00:00`.
- **Breaking:** in Python, `RunsQuery().list_recent` and `count` read `since` and `until` as the metrics do: a date is the station's day, itself included, and a date with a time without an offset is UTC. Before, `until` a date left out the runs of that day, and a date or a time without an offset was read by this computer's clock. The outcome counts of the **Metrics** screen include the **Until** date, which they left out ([#132](https://github.com/pragmatest-dev/testerkit/issues/132)).
- **Breaking:** the HTML and PDF report shows each measurement's unit, conditions, retry and limit, colours each outcome as the run page does, lists every step with its outcome, and says `not connected` for an instrument that no test connected. The `Low` and `High` columns are one `Limit` column, and a limit that nothing checked says `(not judged)`. A template of your own that reads `data.step_notes` now gets every step, not only those with a message or outputs. A step's name there has its section and retry behind it, such as `power_on [setup]` or `test_x, retry 1`, and its outcome is `never_ran` or `running`, not empty. In the report, the operator UI and the timeline, `done` is grey, because nothing was judged; it was green like `passed`. Skipped, waiting and never run have a grey outline ([#143](https://github.com/pragmatest-dev/testerkit/issues/143)).
- `testerkit metrics pareto` and the **Pareto** tab say why nothing is ranked when what failed has no part number (by part) or no step path (by step), and name another grouping. They said only that nothing was found ([#131](https://github.com/pragmatest-dev/testerkit/issues/131)).
- **Breaking:** **Connected (s)** on the **Assets** tab counts each connection once; it showed about twice the real time. **Since** and **Until** on that tab are days of the computer that runs `testerkit serve`, not UTC days, and **Until** counts up to the end of that day: later connections are left out, and one still open is counted up to then ([#278](https://github.com/pragmatest-dev/testerkit/issues/278)).
- On the Metrics screen, **Refresh** and a run that ends read the open tab again, one load at a time ([#279](https://github.com/pragmatest-dev/testerkit/issues/279)).
- A profile that doesn't load is reported once, for its own file. Sequences and other profiles are still checked against the profiles that load ([#305](https://github.com/pragmatest-dev/testerkit/issues/305)).
- **Breaking:** `testerkit validate` reports what stopped or troubled a run while it said OK: a sweep outside the bands of a part's characteristic, a `characteristic` the part doesn't have, a `callable` function that doesn't exist and a sequence param nothing uses (a warning). Add a band that covers the value or change the sweep, write one of the part's characteristics, and write the name of a function the module has. A run now stops before the first test on a sweep outside the bands, where it errored the step. A save of a sequence over HTTP or MCP names a test that doesn't exist ([#153](https://github.com/pragmatest-dev/testerkit/issues/153)).
- **Breaking:** a fixture connection on another `net` than its pin's, and a characteristic on a pin that is not under `pins`, are refused by `testerkit validate` and before a run. Write the pin's `net` in the connection, or correct the pin in the part; list every pin of a characteristic under `pins` ([#115](https://github.com/pragmatest-dev/testerkit/issues/115)).
- **Breaking:** a `testerkit.yaml` inside `stations/`, `parts/` or another kind folder is no longer read as the project file: it is an error. Rename the file ([#260](https://github.com/pragmatest-dev/testerkit/issues/260)).
- **Breaking:** one serial for two sites is refused before the start; give each site its own. Serials in pytest's `addopts` are saved with each site's run instead of an empty serial, so take made-up serials out of `addopts` ([#117](https://github.com/pragmatest-dev/testerkit/issues/117)).
- **Breaking:** A repaired event file that `testerkit forward` reads while it is still being copied back keeps its place in the list of files to send, so its events are no longer lost. `forward` now clears such a file only on a pass after the one that first read the repair, so `--once` takes two runs ([#214](https://github.com/pragmatest-dev/testerkit/issues/214)).
- A damaged event file is no longer called "still being written" when another program has the process number of the one that wrote it ([#215](https://github.com/pragmatest-dev/testerkit/issues/215)).
- A damaged event file whose name ends in a long number no longer stops `testerkit forward` and `testerkit data prune` ([#216](https://github.com/pragmatest-dev/testerkit/issues/216)).
- An event file damaged so that reading it asks for too much memory now gives the events service the events before the damage ([#217](https://github.com/pragmatest-dev/testerkit/issues/217)).
- `testerkit daemon stop` no longer leaves a new events service running. The runs service stops first, and it never starts the events service ([#299](https://github.com/pragmatest-dev/testerkit/issues/299)).
- `testerkit daemon status`, `stop` and `restart` include the files service ([#270](https://github.com/pragmatest-dev/testerkit/issues/270)).
- `last_n` (`testerkit channels --last-n`, HTTP and MCP too) gives the newest samples when a group of samples shares one time, and as many as asked for when that many exist ([#277](https://github.com/pragmatest-dev/testerkit/issues/277)).
- With `max_hz`, `channels.live` and `channels.window` also deliver the last samples of a recording ([#136](https://github.com/pragmatest-dev/testerkit/issues/136)).
- **Breaking:** with `files.backend` elsewhere, a second file of the same name gets `_2` and no longer replaces the first; no empty folders are left under `files/` ([#193](https://github.com/pragmatest-dev/testerkit/issues/193)).
- **Breaking:** `pytest` uses the `channels:` settings of `testerkit.yaml` ([#266](https://github.com/pragmatest-dev/testerkit/issues/266)).
- A running run's measurements show their inputs and outputs, as after the run. A step that a crash cut off now also keeps in the saved results what it had recorded ([#210](https://github.com/pragmatest-dev/testerkit/issues/210)).
- The table on a channel's page follows new samples ([#209](https://github.com/pragmatest-dev/testerkit/issues/209)).
- `observe(..., level="run")` saves the value on the run, as `context.observe` does; it ended in a `TypeError`. `testerkit show` lists the inputs and outputs saved on the run ([#169](https://github.com/pragmatest-dev/testerkit/issues/169)).
- **Breaking:** a limit given to `measure` no longer makes its test `passed`: the step and the run are `done`, as nothing was judged. `testerkit show` marks such a limit `(not judged)`. A run counts as good in yield only when it `passed`, so the yield of tests that only use `measure` can drop; use `verify` to judge a reading ([#112](https://github.com/pragmatest-dev/testerkit/issues/112)).
- `files.write` and `files.stream` in a `connect` block save in its session. They stopped with `No active session_id.` unless `session_id=` was given ([#281](https://github.com/pragmatest-dev/testerkit/issues/281)).
- **Breaking:** test harness: the last try of a retried vector counts for the step and the run. A reading outside its limit left them `failed` also when the retry passed. Every `run_vector` block counts, so repeat a vector with `run_with_retry`; Ctrl-C and `SystemExit` in a block leave it `terminated` ([#283](https://github.com/pragmatest-dev/testerkit/issues/283)).
- **Breaking:** Results client: an exception that leaves a step or vector is saved on it, a failed `assert` as `failed` and any other as `errored`, with its text, and Ctrl-C or `SystemExit` as `terminated`, as in a `connect` block. The run was saved as `passed` if the script caught the error and called `finish()` ([#108](https://github.com/pragmatest-dev/testerkit/issues/108)).
- **Breaking:** Results client: a finished run, and a step, in which nothing was judged is `done`. A run without an outcome was listed as `RUNNING` for good; `testerkit runs` now lists such a saved run as `done` ([#282](https://github.com/pragmatest-dev/testerkit/issues/282)).
- **Breaking:** the Events page reads **Since** in the browser's time zone, not as UTC; add `Z` to mean UTC, also in a saved address. The page lists the newest first, with milliseconds, and has a session filter; with a role filter it, HTTP and MCP return the newest matches. Session names and channel charts use the browser's time zone, the Tests page counts the steps of a sequence for their test, and the empty Assets tab says what to do ([#170](https://github.com/pragmatest-dev/testerkit/issues/170)).
- **Breaking:** **UUT History** lists the runs with the same serial number and part number, no longer those of another part number; a run without a part number lists those without one. To see every run of a serial number, use `testerkit runs --uut-serial-number <serial>`, which lists 20 unless you set `--limit`. The tab lists the newest 100 and says when there are more ([#272](https://github.com/pragmatest-dev/testerkit/issues/272)).
- `testerkit setup show` lists the tools the MCP server registers, and the server's instructions name only files TesterKit reads (no `config.yaml`, no `_mock`). `testerkit_open`, `testerkit open` and `GET /api/open` give the address of the `testerkit serve` that serves the project (`GET /api/open` gives the address of its own request); `testerkit_open` takes `project` and `testerkit open` takes `--project` ([#166](https://github.com/pragmatest-dev/testerkit/issues/166)).
- **Breaking:** `testerkit_open`, `testerkit open` and `GET /api/open` answer "not found" for a part, station, fixture or run that the project does not have. They gave an address for any name. Give the name of a file without `.yaml`, or the id of a stored run, and the project's folder as `project` or `--project` when it is not the working folder ([#166](https://github.com/pragmatest-dev/testerkit/issues/166)).
- **Breaking:** the launch page keeps **Start Test** off while a required input that the run's phase requires is empty, or a value is wrong. A blank one started the run, which asked for it. Type the value in the form. Each required input is marked **required** or **optional** with its unit, and a number that is not one, such as `1,5`, is named under its field. A launch refused before its run opens shows the reason at the top of the live page ([#164](https://github.com/pragmatest-dev/testerkit/issues/164)).
- A prompt that can't be asked, because `CI` is set, its name or its auto answer is wrong, or there is no terminal, shows the message and the line of the test, without TesterKit's own source code ([#303](https://github.com/pragmatest-dev/testerkit/issues/303)).
- The message for an unquoted `off`, `on`, `yes` or `no` in a prompt's `choices` says that YAML reads the word as true or false and to put it in quotes ([#93](https://github.com/pragmatest-dev/testerkit/issues/93)).
- The message for a `required_inputs` key `part` names `--uut-part-number`. It named `--part`, which is refused ([#308](https://github.com/pragmatest-dev/testerkit/issues/308)).
- **Breaking:** a `required_inputs` entry of `prompt_type: choice` refuses a value outside its `choices` from a flag, variable or launch request, before the run opens. Any text was saved. Give one of the choices, written the same way, or add the value to `choices` ([#178](https://github.com/pragmatest-dev/testerkit/issues/178)).
- **Breaking:** a sequence step whose `test:` names a test class is refused before the first step, and by `testerkit validate`. It ran none of the class's tests and passed. Name one test: `file.py::Class::test_name`. A test of a nested class cannot be named; move the class to the top level. An `action:` may still name a class ([#252](https://github.com/pragmatest-dev/testerkit/issues/252)).
- **Breaking:** a failing `unittest.TestCase` test is saved as `failed`, or `errored` for another error, with its message, and a `skipTest` as `skipped`. They were saved as `done`, so yields and results change ([#251](https://github.com/pragmatest-dev/testerkit/issues/251)).
- **Breaking:** saved values and verdicts change where a sequence step sets a swept name in its own `params:`: the step saves, and its limits are judged at, the value its test got. It saved the value of the sweep. A step that also sweeps that name saves each of its vectors; it saved none. `testerkit validate` checks bands the same way ([#253](https://github.com/pragmatest-dev/testerkit/issues/253)).
- **Breaking:** in a sequence, `-k` picks other steps: it finds a step by the name of its test as well as by its own name, so `-k name` can run, and `-k "not name"` leave out, more than before. A choice that leaves no step says which steps the sequence has, and names `--no-sequence` for a test the sequence does not run ([#157](https://github.com/pragmatest-dev/testerkit/issues/157)).
- `pytest --lf` in a sequence runs the failed vectors of a step with a sweep. It left such a step out ([#292](https://github.com/pragmatest-dev/testerkit/issues/292)).
- **Breaking:** `testerkit show` and queries report a test or vector that `skip`, `skipif` or a fixture skips as `skipped`, with its reason, and vectors whose setup errors, and expected failures that are not run, as `errored` or `skipped`. They reported all of these as never run, with no outcome. A session in which `skip` or `skipif` leaves out every test still saves no run ([#141](https://github.com/pragmatest-dev/testerkit/issues/141)).
- An unknown key in `retry:` or another entry at the top of a sequence, or in a profile, names the nearest key and lists the keys that are allowed there, as in a step ([#296](https://github.com/pragmatest-dev/testerkit/issues/296)).
- **Breaking:** a number written with an exponent in a YAML file, such as `1e6` or `2.5e1`, is read as a number. It was text, so a `when:` condition written that way never matched and its band was not used ([#95](https://github.com/pragmatest-dev/testerkit/issues/95)). The same holds in `params`, `sweeps` and the answers of prompts. A value that is meant as text and looks like such a number, such as a part number `1E5`, needs quotes.
- **Breaking:** a test argument or sweep called `limit_low`, `limit_high`, `guardband_pct`, `guardband_abs`, `comparator` or `char_id` is a condition like any other. It replaced the field of a limit taken from the part, so a value far outside the part's limit could pass, or it ended the test with a `TypeError` ([#94](https://github.com/pragmatest-dev/testerkit/issues/94)).
- **Breaking:** a limit that cannot judge anything is an error, where it was accepted and every value passed or failed: a number as `nominal` alone without `comparator: EQ` or `NE`, `EQ` or `NE` without a `nominal`, also in a prompt's `limit:` and on a part band with only `low` and `high`, a number as the right answer of a text or choice prompt, and, in a `verify` call, an empty limit or one with only a unit or a `characteristic`. Files and markers are checked when they load and by `testerkit validate`; a limit in the call, or returned by a `callable:`, when the line runs. So is a tolerance without a `nominal` or a `characteristic`, also without a part, and a limit passed to `TestHarness.measure`. A sequence, profile or marker that wrote `{nominal: 3.3}` to mean "exactly 3.3" adds `comparator: EQ` ([#85](https://github.com/pragmatest-dev/testerkit/issues/85)).
- A limit with `comparator: LE`, `LT`, `GE` or `GT` beside `bands:` and no end of its own says to put the comparator into each band. It advised writing the end beside the bands ([#177](https://github.com/pragmatest-dev/testerkit/issues/177)).
- **Breaking:** a limit field that would have no effect is refused when the file is loaded, and by `testerkit validate`: `low`, `high`, `nominal`, a tolerance, `characteristic` or `comparator` beside `callable`, where the function was never called or the field was ignored, and `low`, `high`, a tolerance or a guardband beside `comparator: EQ` or `NE`, also in a `verify` call. ([#264](https://github.com/pragmatest-dev/testerkit/issues/264)).
- **Breaking:** every band of a limit is a complete limit ([#90](https://github.com/pragmatest-dev/testerkit/issues/90), Y347). Of the fields beside `bands:`, only `unit` holds for a band too. A band took `characteristic`, `comparator` and the tolerance from them: now state them in each band. A band without `low` has no lower limit, also under a `low` beside `bands:`, and a `guardband_pct`, `guardband_abs` or `spec_ref` there applies only when no band fits, and the file is refused when the fields there other than `unit` can't judge. A band that states nothing to judge by is refused when the file is loaded, and so are a band in a unit of another quantity than the limit's and bands inside a band, which were ignored. A `unit` beside `bands:` now holds for the limit that a `callable` returns: 3000 under `mV` was judged as 3000 in the reading's unit. `testerkit validate` warns about a tolerance with nothing to apply to also in a project without a part. A `comparator` or a tolerance beside `bands:` and a `callable` is refused, as it is without bands.
- **Breaking:** when a reading and its limit differ only in the prefix, such as V and mV, the limit is converted to the reading's unit, where the bare numbers were compared: 0.06 V passed a limit of 50 mV. A `unit=` that differs from the unit of the limit in the same call is converted too, and no longer raises `ValueError` without saving the reading. Two units that don't convert, such as V and A, are saved and end the step as an error, as does a reading without a unit under limits that state two different ones, the part's unit among them. This also holds for another reading in the same test: in a test of `rail` (V), marked with `testerkit_characteristics`, `v_ripple` under a limit in mV needs `unit=`. A limit with its own numbers beside `characteristic` and no unit is in the characteristic's unit, and `TestHarness.measure` follows the same rules ([#88](https://github.com/pragmatest-dev/testerkit/issues/88), [#99](https://github.com/pragmatest-dev/testerkit/issues/99)).
- **Breaking:** a unit of a part band, of its `accuracy`, and beside `tolerance_abs` or `guardband_abs` on a limit from the part is converted to the unit of the characteristic. It was ignored, so a 50 mV tolerance allowed 50 V. A characteristic without a unit takes the one of its band. A unit that doesn't convert is refused, by `testerkit validate` too. A reading without a unit under a tolerance or guardband in mV, on a part in V, is now an error: write `unit=` in the call ([#91](https://github.com/pragmatest-dev/testerkit/issues/91)).
- **Breaking:** an unknown unit in a call with a limit, or in a limit returned by a function, saves the reading and ends the step as an error, where it gave a warning or nothing. `measure` and `verify` treat units alike ([#265](https://github.com/pragmatest-dev/testerkit/issues/265)).
- **Breaking:** a `unit` that has no effect is refused: beside `callable`, and beside `characteristic` alone or with only `tolerance_pct` ([#264](https://github.com/pragmatest-dev/testerkit/issues/264)).
- A guardband and the ends of a tolerance are worked out in decimals, so 3.3 ±0.05 ends at 3.35 and 3.3 less 0.1 is 3.2.
- **Breaking:** pasting rows of a datasheet into the part editor refuses a column heading with another unit, such as `Min mV`, and two columns for the same value, where the numbers were taken as they stood.
- The pages on comparators and measurements say that `9.91E37`, which many instruments send for "no valid reading", is judged like any number, so a limit needs a `high` where that would be wrong ([#97](https://github.com/pragmatest-dev/testerkit/issues/97)).
- **Breaking:** `testerkit validate`, MCP, HTTP and the editors' check lay each profile over its sequence, so they fail a profile that they passed and that stops a run: a sweep or param the test does not have, or of another type, a `{param:}` nobody declares, `requires:` of a later or unknown step, a band gap under the profile's sweep, a `fixture:`, `stations:` or `test_phase:` that does not exist, and, without a sequence, a `steps:` key that matches no test or two, or a sweep of an unknown name. Tests are read, not run. A mistake of the sequence is reported once, at the sequence, and its profiles say `not counted: the sequence has a problem`. Each profile shows its own numbers of vectors. A band gap that a profile's `sweeps:` or `params:` makes is reported, by the run too, at the profile's file and `steps.<step>.sweeps` or `.params`. A profile that does not load gives one line ([#153](https://github.com/pragmatest-dev/testerkit/issues/153)). Where the project's pytest settings leave a key uncertain, and where the profile's phase does not run with its mocks or auto-confirm, the answer is a note.
- **Breaking:** a profile's `roles:` for a step changes the step's `roles:` name by name, as `limits:` does, and `name: null` removes one. It replaced the whole map, so a step that swapped two instruments could end with both names on one. A profile that relied on that to drop the step's other names writes `name: null` for each, and `roles: {}` now changes nothing ([#102](https://github.com/pragmatest-dev/testerkit/issues/102)).
- **Breaking:** `testerkit validate` fails two things that stop a run and that it passed: a `default_profile` that has no file in `profiles/`, and a name under `connections:` that no fixture has. It warns of a role under a step's `roles:` that the test doesn't take and that no Python file of the project writes.
- Many open pages no longer slow `testerkit serve` down. The bell in the header and the active tests in the menu were drawn again each second on every open page, and each time took longer the more pages were open. They are now drawn when they change.
- Headers and messages count one thing as one: `1 profile`, not `1 profiles`.
- A profile's `name: null` under `params:` or `prompts:` removes what only the step sets. The run stopped with "the base has no" that name ([#213](https://github.com/pragmatest-dev/testerkit/issues/213)).
- An error about a setting that a profile states names the profile's file and `steps.<step>.<field>`, inside a called sequence too. It named the sequence's file, or no file.
- A channel that starts with an integer saves the floats that follow. They were lost, with one warning. From the first float on, the channel holds floats for the rest of the session ([#301](https://github.com/pragmatest-dev/testerkit/issues/301)).
- The message for a limit with `low` above `high` writes whole numbers without `.0`.
- An error about one setting names it once. It read `steps.rail.timeout_seconds.timeout_seconds`, and the same for `skip` and `marks`.
- `testerkit serve` no longer logs "The parent slot of the element has been deleted" for a page that was closed before it connected.
- The operator UI no longer throws away what is clicked or typed while its connection to `testerkit serve` is down: the page holds it, also what it was sending when the connection was found dead, and sends it once the server knows the page again. **Save** is refused, naming the field, when a field shows typed text that the server never got.
- `MeasurementsQuery.parametric` no longer fails when `group_by` names a column that is empty for a row, such as `sequence_id` for a run without a sequence: such rows are grouped under `""`.
- The message for sweep lists of different length that change together names the two, gives their numbers of values and says how to fix it. The message for a name swept in two items of `sweeps:` uses the same words.
- **Breaking:** a limit with a value that can never be right is refused when it is loaded: `low` above `high`, a negative `tolerance_pct` or `tolerance_abs`, both tolerances together (the second was ignored), `guardband_pct` below 0 (it widened the limit), and `guardband_pct` above 100 on a two-sided window. This covers markers, sequences, profiles, bands and `{param:}` values ([#86](https://github.com/pragmatest-dev/testerkit/issues/86)).
- **Breaking:** a band in a part file takes `low`, `high`, `nominal` and `typical`, from the
  datasheet's columns of those names. `value` and `range` are refused in them, and `qualifier`
  anywhere in a part file. For `value`, write `nominal` if it was a target, and `high` or `low`
  if it was a maximum or a minimum; for `range`, `low` and `high`. Also refused: `low` / `high`
  with `accuracy`, a `nominal` outside its own `low` / `high`, and `accuracy` without a numeric
  `nominal`. `LE`, `LT`, `GE`, `GT`, `EQ` or `NE` on a band with only `nominal` is an error. **Verdicts change:** `nominal` or `typical` alone no longer judges. Before, a
  limit that only named such a characteristic passed just the exact `value`, and a band with only a
  `range` passed every reading; both are now recorded unjudged, or stop the test in a phase that
  requires limits. `derive_limit` and `context.get_limit` return `None` for such a band.
  Instrument files are unchanged. See [Upgrade TesterKit](docs/deployment/upgrades.md)
  ([#89](https://github.com/pragmatest-dev/testerkit/issues/89)).
- `name: null` under `limits:` records the value without judging it also when no other limit has that name: on a step, at the top of a sequence, in a profile over a step's own limit, and when only the part's characteristic has the name. The row carries no limit from the part either. `testerkit_limits(name=None)` on a test works in a sequence and in `testerkit validate`. The "has no limit" warning also suggests a name written as `null` ([#255](https://github.com/pragmatest-dev/testerkit/issues/255)).

### Added

- The units `%/V`, `%/A`, `%/degC` and `ppm/degC`, also written `%/°C` and `ppm/°C`, for line and load regulation and temperature coefficients ([#184](https://github.com/pragmatest-dev/testerkit/issues/184)). If your `testerkit.yaml` has one of them under `units:`, delete that line: it is an error now.
- `testerkit show <run_id> --json` prints the run's results as JSON to standard output and writes no file ([#183](https://github.com/pragmatest-dev/testerkit/issues/183)). It is what `-f json` writes into its file. `-f` still writes a file.
- A **Configuration** tab on a run's page: each settings file the run used, compared with the run's git commit, with the settings that differ when a file wasn't committed, then the test code. It needs `testerkit serve` to be started in the project's folder.
- A **Versions** tab for stations, fixtures, parts, instrument definitions, profiles, sequences and `testerkit.yaml`: each commit of the file and each version that runs used and git does not have, with what changed, the units that ran with it, and **Use this version**, which fills the editor and saves nothing. Observed stations and fixtures now have a page. It needs `testerkit serve` to be started in the project's folder. For a project without a `name` in `testerkit.yaml`, runs are found by its git remote address alone, and without one none is listed.
- `Waveform` takes `unit=`, saved with the curve ([#124](https://github.com/pragmatest-dev/testerkit/issues/124), Y337). Before, it was dropped without a message. `attributes={"unit": ...}` still works.
- TesterKit's warnings in a `pytest` run are saved with the run, as `warning.raised` events with the step they belong to ([#345](https://github.com/pragmatest-dev/testerkit/issues/345), Y324). The run page and the Live run screen show their number; `testerkit show`, the HTML, PDF and JSON reports, the HTTP API and the MCP tool list them. Warnings of other libraries, those your code raises and those that `filterwarnings` or `-W` filters out are not saved, and no outcome changes. Runs saved before have none. See [Events](docs/data/events.md#warnings). With `-X tracemalloc`, pytest's warnings summary no longer shows the "Object allocated at" lines, for any warning: Python doesn't pass them on to the function that saves warnings.
- An editor for the project settings, `testerkit.yaml`, under **Project** in the operator UI ([#190](https://github.com/pragmatest-dev/testerkit/issues/190)): the defaults of a run, what each phase must meet, the required inputs, condition names and your own units. It changes only the lines you edit. Passwords in addresses aren't shown.
- `guardband_abs`, a margin as an amount in the limit's unit, which comes off each end. It goes wherever `guardband_pct` goes; both on one limit are refused. `derive_limit` and `PartContext.get_limit` take it too ([#87](https://github.com/pragmatest-dev/testerkit/issues/87)).
- A warning when a limit that a sequence or profile states on a step was never asked for by `verify`, such as `v_rial` for `v_rail`. It names the limit and what the step measured, and changes no outcome ([#98](https://github.com/pragmatest-dev/testerkit/issues/98)).
- Every key, option, parameter, field and value has a description. The reference pages, `--help` (also for arguments), the MCP tools, `/api/docs` and the schemas from `testerkit schema export` show it ([#298](https://github.com/pragmatest-dev/testerkit/issues/298)).
- `testerkit docs show`, MCP `testerkit_project(action="read", path="docs:<page>")` and the `/docs` pages of the operator UI accept the old address of a page that has moved and show the new page.
- The operator UI opens a sequence. `/sequences/{id}/edit` shows every step with a line for each measurement, its limits and its number of vectors, and sets each step's and the whole sequence's properties (needs, on fail, on error, retry, timeout, connections or roles, skip, description), with undo and **Save** as in the part editor. A **Params** tab has a line for each argument of a step's test or called sequence, with its default, and edits the sequence's own params; a list typed as `[1, 2]` is sent as one value, a number with a leading zero such as `007` as text, and a field offers the sequence's params and the answers of earlier prompts. A prompt has a **Prompt** tab for its text, kind of answer, choices and what is right. A **Sweep** tab, on a step and on the whole sequence, adds, orders and removes loops, changes names together or separately, and gives values as a list, a linear or log range or a repeated value, with the values and the number of vectors shown. Limits are typed in the list (with paste from a spreadsheet as one undo step) or on a **Limits** tab, from the part, as low and high, as a nominal with a tolerance, or as record only; an unknown measurement name gets a note with a near one. Steps are added from the project's tests, functions and sequences, or as a prompt; moved by dragging or with arrows; renamed, given another test, duplicated, skipped and deleted. A rename or delete follows through to `requires:`, `{output:}`, `auto_answers:` and the `steps:` of profiles. A row of the sequence list opens it, and **New** makes one.
- The sequence editor has a tab for each profile that names the sequence, with the number of its
  changes. The tab shows the run as that profile has it: changed steps and values with the old ones
  struck through, skipped steps, the whole run's settings, vector counts and past readings judged
  by its limits. An entry that is the same as the sequence is listed in grey and not counted.
  Where the window has no room for the list of changes, the line under the list opens it.
 The **Sequence** tab shows the file's own
  values, and says where the default profile changes a step, such as **Own limit: production ›**.
- A profile is changed on its tab: the params, properties and prompts of a step, and for the whole run
  the phase, description, stations, fixture, mock instruments, auto answers, on fail, on error and
  step timeout. Only what differs from the sequence is written to the profile, one undo step each,
  and **↺** takes a value, a step's changes or all of the profile's changes to the sequence back. **+ Profile** makes one; **Duplicate**, **Name**
  and **Delete profile** copy, rename and delete it, the last two not while it is the
  `default_profile`. A profile's page has **Edit**, and **New** on the Profiles page asks which
  sequence the profile is for and opens it there.
- **Compare**, at the right end of the sequence editor's tabs, shows every profile of a sequence
  side by side: a line for the whole run and each step, and in the panel what each place gives the
  picked step, with a line that opens it on that tab.
- A step's limits and sweeps are changed on a profile's tab, with the fields, forms, paste and loop
  controls of the **Sequence** tab. A changed cell shows the sequence's value struck through; the
  **Limits** tab lists what states each limit, the unused ones struck; a profile's limit
  replaces one set in the `verify` call, and for a value that is only recorded the tab says that
  it has no effect; past readings
  are compared with the sequence's limit; and the **Sweep** tab shows what the sequence has, with
  **↺**.
- Where a test's markers cannot be read without running it, the sequence editor says **in the
  test** for a limit, a retry, connections or a sweep that they may set, not that there is none,
  and shows no weaker marker's value in its place.
- The sequence editor shows past readings under each limit and on a **History** tab: how many of the last units would fail the limit being typed, and which, each linking to its run.
- The editor pages read a file again that changed outside them and has no unsaved changes, and
  say so. A file with unsaved changes keeps them: **Save** is refused, and **Read it again** drops
  them. A change that went into several files is dropped from all of them, and the question names
  them.
- The sequence editor lists a name from a module-wide `testerkit_limits` marker only under the
  tests that measure it. On a phone the small links have a larger area to touch, a **Save** that
  cannot be used is no longer reached with the keyboard, and the serial links in History have more
  contrast.
- Messages about a value of the wrong kind say number, text, true or false and list, not Python's
  type names, and name the sweeps that change together in backticks.
- The operator UI edits parts. `/parts/{id}/edit` shows a part's specs, pins, buses and settings, with undo and redo; **Save** shows the change to each file before it writes. Past readings are drawn on the condition row a run would take at the conditions they recorded, and on none when those are not all known. A part file, pin, spec or bus can be renamed, keeping the file's comments; a change that has to remove a comment says so before the save. Unsaved changes are held by `testerkit serve` until saved, per browser tab, a new file that was never saved can be dropped, and typed text and the cursor stay while the page redraws. The part page has an **Edit** button and the parts list a **New** button.
- The operator UI edits assets. `/assets/edit` lists every physical item with its calibration, soonest to run out on top, and adds, changes, renames and deletes asset files, saving as the part editor does. An asset's page and the Instruments Inventory tab have an **Edit** button.
- The operator UI edits instrument definitions. `/instruments/{id}/edit` shows what a model measures and supplies, with the values your parts need on each range, and its channels; it renames them only when nothing is wired to them. A definition's page has an **Edit** button and the Instruments page a **New** button.
- The operator UI edits stations. `/stations/{id}/edit` shows each role as a card with its address, calibration and wired channels, compares the stations side by side, and renames or deletes a role only when nothing names it. A station's page has an **Edit** button and the Stations page a **New** button.
- Every editor page says which kind of file it shows (Part, Instrument, Station, Fixture), in its top bar and in the browser tab's title, and the sidebar marks the section of the page on every page.
- The operator UI edits fixtures. `/fixtures/{id}/edit` draws the wires from a part's pins to a station's channels, through switches and per site: pick a pin, then a terminal. A wire is renamed or deleted only when nothing that names it would break. A fixture's page has an **Edit** button and the Fixtures page a **New** button.
- The list between `setup:` and `cleanup:` in a sequence file may be written `main:`; `steps:` means the same, and neither warns. A file, save or launch with both is refused, and the JSON schema refuses it too. Results call the list `main` with either word, and a save keeps the word the file uses.
- Whatever an agent can read through an MCP tool can be read from the command line under the same name: `testerkit events`, `history`, `steps`, `channels`, `match`, `open` and the rest, `testerkit schema show` and `schema enums`, `docs show template:<name>`, `discover --protocol`, `prompts --data-dir`, and the run filters on `testerkit runs` ([#186](https://github.com/pragmatest-dev/testerkit/issues/186)).
- `GET /api/runs` and MCP `testerkit_runs` find runs by `uut_serial_number`, `uut_part_number`, `uut_lot_number`, `station_definition`, `station_hostname`, `test_phase` and `outcome`.
- `GET /api/runs/{run_id}` gives the run's `message`, `sequence_id`, `profile_id` and `fixture_definition`, each step attempt's `step_retry`, `vector_outer_index` and `duration_s`, and each reading's `vector_index` and `vector_retry`.
- A run in a terminal says at its start that closing the terminal stops it and that its cleanup still runs. `testerkit serve` says that stopping it stops its runs and waits for their cleanup.
- `POST /api/runs` answers 503 while `testerkit serve` is stopping, and the operator UI says that it starts no more runs.
- `testerkit serve` hosts the project's own pages: a NiceGUI page in `ui/<name>.py` is served beside the built-in ones. `testerkit.ui` also exports `create_layout`, the menu and header of the built-in pages. The `testerkit-interactive` skill has a complete live bench panel to start from.
- `include_incomplete` on `GET /api/runs/{run_id}`, `/steps` and `/steps/tree`, on MCP `testerkit_steps` and `testerkit_project(action="get", type="run")`, and on `StepsQuery.tree_for_run`: also returns the steps that are running, waiting or never ran. During a run, a step with no start time and no outcome is waiting, and one that has started and not ended is running. The steps of `GET /api/runs/{run_id}` carry `message`, which says why a step never ran.
- `/api/docs` and the OpenAPI document describe the answer of the files catalog, events, sessions, channels, discovery, schema, save, read, new, validate, open and enum routes. The answers themselves are unchanged.
- A run's status (`GET /api/runs/{run_id}/status`, `GET /api/active`, MCP `testerkit_run_status`) carries `sequence_id`, the sequence the run follows. A caller that named no sequence can now see that a profile or `default_sequence` chose one.
- Failure history: MCP `testerkit_history` and `GET /api/runs/{run_id}/history` give the evidence for why a reading failed. For each failed reading of a run (or one measurement at every condition) they return a table of every reading like it (same step, measurement name, characteristic and pin) with what was recorded about each run, each variable's averages with how often chance looks as strong, the variables that always changed together, and what was never recorded, with one table of every check of every run. They name no cause: an agent or a person finds it in the evidence and confirms it with a test. It reads stored runs only and calls no model. The `testerkit-debug` skill starts a limit failure here.
- On CPython 3.13 the run header warns once that an interruption (Ctrl-C, a step timeout) can skip a `finally` / `with` in the same function as a `while` loop ([CPython #130279](https://github.com/python/cpython/issues/130279)). Put safe states in fixture teardown or `cleanup:` steps; Python 3.12 or 3.14 avoid it.
- `on_error: continue | stop` on a sequence step, at the top of a sequence or profile, and in a profile's `steps:` entry (see Changed). It shows in `profile show`, the profile pages and the MCP and HTTP profile views with the layer it comes from. A step that both failed and errored (a missed limit, then a teardown that breaks) stops the run if either `on_fail` or `on_error` says `stop`; what is recorded for it stays as it was. A call step counts as failed if the final attempts of its steps (cleanup included) hold a failure, and as errored if they hold an error, and stops its caller if either key says `stop`. A missed limit the test caught stops nothing, and an expected failure (`xfail`) stops nothing.
- `timeout_seconds` (a positive number of seconds) limits what it is written on: one attempt of a `test:` or `action:` step, one pass of the sequence a step calls, or the whole sequence at the top of a sequence or profile ([#262](https://github.com/pragmatest-dev/testerkit/issues/262)). A sequence's limit covers setup, sweeps, retries and delays, never cuts off cleanup steps, and is not a default for the steps: when it runs out, the running step is ERRORED naming the sequence and the rest does not start. A step that runs past its own limit is ERRORED with a message naming the step and the limit, and `on_error` decides what next; a cleanup step can time out and the next one still runs. The clock covers one attempt at one sweep value of the test body: not instrument reservation, fixture setup or teardown (which do count for a sequence), and it stops while a prompt waits for a person. A test is interrupted once: its own `finally:` blocks and `with` exits run to their end with no second limit, and a test that catches the timeout and carries on still ends ERRORED with the timeout message; cleanup that must have a limit belongs in a `cleanup:` step with its own `timeout_seconds`. A Ctrl-C after the timeout does not interrupt that test again (the run stops once it has ended). A Stop or Ctrl-C that interrupts the step ends the clock on every platform, and one that only notes itself (a cleanup step is running) leaves the limit in force. A step in a sequence called from `setup:` ends its call by its own `on_error`. TesterKit enforces it itself (a signal timer on Linux and macOS in the main thread, a thread exception elsewhere), with no plugin to install. A sequence's limit also ends the delay before a retry: no further attempt starts, and the step is ERRORED. The delay of a `flaky` marker written in code runs to its end first. When the time runs out in a teardown or between two steps, nothing is cut off, but the run or the call step is ERRORED all the same, and pytest exits non-zero. A value too long for a timer is refused when the file loads. A prompt step refuses it, and `marks: [{timeout: N}]` and `timeout:` are load errors that name `timeout_seconds`. A call stuck in vendor code that never returns to Python stops only when it returns.
- A sequence file takes `setup:` and `cleanup:` lists beside `main:`. They hold any kind of step, a step name is unique across the three lists, and they work everywhere steps are listed: `sequence show`, the run plan and manifest, the sequence list and profile detail (HTTP, MCP, the operator UI), profile `steps:` entries (by step name), `requires:` and `{output:}`, narrowing by `-k` or a test path (running one step still runs the setup and cleanup of the sequences around it), called sequences, sweeps (they run on every pass) and inline sequences (the refusals for `marks:` and for Python text in `callable:` cover them). Every cleanup step is attempted, whatever the others did and whether or not a setup step ran, and whenever the run ends through pytest's own handling (not after an internal error from a plugin hook, nor when the process is killed): normally, after a failure, `on_fail: stop`, `pytest -x` or `--maxfail`, an operator Stop, Ctrl-C and SIGTERM (a first stop during cleanup lets it finish). A failed setup step skips the setup steps after it and every step in `main:`. A stop inside a called sequence runs its cleanup, then the caller's. A stop before the first step starts runs no cleanup. Ctrl-C and SIGTERM never skip cleanup, however often they come; each further one prints which cleanup step is running. `on_fail: stop`, `requires:` and `{output:}` on a cleanup step are refused when the file loads (a profile entry for one too). Every instrument the run uses, cleanup included, is connected before step 1 and stays connected until cleanup ends. Not in this release: stopping several sites at once and waiting for their cleanup (a stopped site is still ended by the orchestrator after its grace period), and a site that loses its shared-instrument connection when interrupted.
- A sequence step can be `action:` instead of `test:`: code that does something and is not meant to judge, allowed in `setup:`, `main:` and `cleanup:`. It runs exactly like a `test:` step and takes the same keys except `limits:` (a load error that says to use `test:`); it inherits the sequence's limits, records `step_type` `action`, rolls up and retries like a test, and is DONE when nothing was judged. If its code judges (takes `verify`, or an `assert` runs), the verdict counts and a warning says to use `test:`: at `testerkit validate` and run start when the function takes `verify`, otherwise when it judges; once per step.
- Stored results say which part of a sequence a step was in: a new field `step_section` (`setup`, `main` or `cleanup`) beside `step_type`, on step events, plan entries and the run Parquet's step, vector and measurement rows, and in the local index's `steps`, `vectors` and `measurements` views. A step of a called sequence carries its own section in that sequence and the call step the section it sits in; steps that never started or were skipped carry it too. It is empty for plain pytest runs and for runs recorded before it. `StepsQuery.list_for_run`, `list_vectors_for_run` and `list_for_session` take `step_section` (one value or a list), `MeasurementsQuery` filters take a `step_section` facet, the CSV export has a `step_section` column and the JSON export a `step_section` key on each step, `testerkit show` marks each step's section, `testerkit show -f csv|json|html` and the run returned by the HTTP API and the MCP run tool carry it (a `step_section` column or key per measurement, and on each step), and the run page's steps table gains a Section column when the run has setup or cleanup steps. The column is additive: files and indexes from before still read, and the local index is rebuilt once under a new name (its content fingerprint changes). The `steps` and `measurements` read models (`run_detail`, and the `steps` and `measurements` tables the cloud stores) gain `step_section`; the slim read models are unchanged.
- Every run saves the configuration it used as one `run_config.yaml` in the files store: a map of each file's project path to its text exactly as written. It holds `testerkit.yaml` and the profile, station, part, fixture, instrument definition and sequence files the run used, with the files they build on with `base:` and the sequences they call; an inline sequence or profile is at `sequences/_inline/inline.yaml` or `profiles/_inline/inline.yaml`, and a file from outside the project at `<kind folder>/_outside/<file name>`, without the path it had; the folder names `_inline` and `_outside` are reserved, and two outside files of one kind and file name stop the run before it starts. Launch options and environment values are not saved. Whether a file was committed is worked out when it is shown, from the run's git commit. It holds no test code and no asset records, and it is saved whether or not the files are committed. Nothing is redacted: a password written in one of these files is in it. The run row gains a nullable `config_hash`, a SHA-256 over the path and the text of each saved file with CRLF line ends counted as LF, so a changed comment changes it and the line ends of a checkout don't; the phase, the serial numbers, the git state and any option that doesn't change which files are used don't; runs written before it read it as NULL. The run also gains a nullable `run_config_uri`, the address of that file (`file://<date>/<session>/run_config.yaml`), on every row of the run file: `testerkit data prune` keeps the file as long as the run is there, and `testerkit data promote` copies it with the run ([#195](https://github.com/pragmatest-dev/testerkit/issues/195), [#358](https://github.com/pragmatest-dev/testerkit/issues/358)). Only the `runs` read models change fingerprint.
- `testerkit_run`, `POST /api/runs` and `LaunchRequest` take `keyword` (pytest `-k`, one argument) and a list `test_path` (each item refused if it starts with `-`).
- The launch result carries `live_url` (the run's live page) while `testerkit serve` is running on the machine; `testerkit serve` records where it listens in `serve.json` under the TesterKit home and removes it on exit.
- A launch naming a station whose `hostname:` is not this machine is refused with a clear reason before it starts.
- `testerkit_run`, `POST /api/runs` and `LaunchRequest` take `inline_sequence` and `inline_profile`: a whole sequence and/or profile (the file schemas) given in the launch, validated in memory and run without saving anything to the project. Each rides to the pytest process, and its per-site children, as a run-scoped file under `<data_dir>/files/_inline/<run_id>/`, and is recorded as an `inline` section of the run's config manifest (the run's `sequence_id` and `profile_id` are `inline`). Only the launching user can read those files, and they are deleted when the run ends; `testerkit data prune` removes any a stopped launcher left behind. Each excludes its named field (`sequence` / `no_sequence`, `test_profile` / `no_test_profile`). An inline sequence with a call step is refused (422). An inline profile's `auto_confirm` and `mock_instruments` count in the agent-launch check, and the MCP approval shows the bodies. They run in a project with no station, part, fixture or instrument files.
- An inline sequence or profile body with `marks:` (sequence top level, a step, or a profile step) is refused with a 422 (the plugin refuses it too if the run's environment variable is set by hand): pytest evaluates string `skipif`/`xfail` conditions, so marks are not accepted in inline bodies for now. Committed files are unchanged.
- In an inline sequence or profile body, a `callable:` limit must be the dotted name of a function (`my_limits.vout`); Python text (`"Limit(high=...)"`) is refused with a 422, and by the plugin too. A launch can name code that is already on the machine, but cannot contain code. Committed files keep both forms.

### Changed

- The operator UI's sidebar folds away in a window 1180 pixels wide or narrower, and the menu button at the top left opens it. On a narrow window the run page has a short summary and tight rows, and its **Steps** tab leaves out the columns that do not fit. On a phone its **Measurements** tab is a list with one line for each value, which shows the value's place between its limits. Documentation pages no longer run off a phone's screen.
- **Breaking:** `guardband_pct` on a limit with one end is applied without a `comparator` too. Until now it was ignored there, without a message, so a unit near such a limit can now fail ([#87](https://github.com/pragmatest-dev/testerkit/issues/87)).
- **Breaking:** a `limit=` in a `verify` call is a default. A limit for the same measurement at the top of a sequence, on a step or in a profile now applies over it, and `null` there records the reading without judging it. Before, the limit in the call applied over every file, so a run can now fail where it passed, or pass where it failed. To keep the numbers of the call, take the limit out of the file. The sequence editor lets you type over a limit set in the call ([#99](https://github.com/pragmatest-dev/testerkit/issues/99)).
- A run that waits for an answer without a terminal prints the whole command that answers it, for example `testerkit prompts answer <id> --confirm`.
- The operator UI no longer runs a project's test files to check an edit: it reads them. `testerkit validate` still imports them.
- The operator UI no longer imports a project's driver files to check a station: it reads them. A driver from an installed package is not checked there. `testerkit validate` still imports them.
- `testerkit validate` checks a sequence's steps against their tests as `pytest` does: a `sweeps:` name the test has no argument for is an error, and a test argument that gets no value is a `warning:` line.
- **Breaking:** a sweep with no values (`[]`) in a sequence is refused by `testerkit validate` and before a run starts; it passed with `0 vectors`.
- An error in a sequence step names the step and not its place in the list: `steps.rail.limits`, where it said `steps.0.limits`.
- **Breaking:** a value that can never be right is refused by `testerkit validate`, by a run before it starts, by a save over HTTP or MCP and by the editors, with one message. Refused now: a range whose `low:` is above its `high:`; a negative accuracy, resolution or `sigma:` of a simulated reading; an asset whose `cal_due:` is before its `cal_last:`; a switch route with no channel, one channel twice or a negative `settling_ms:`; a switch channel, instrument channel or terminal that the instrument definition does not list; and a unit of another quantity on a `dc_voltage`, `ac_voltage`, `dc_current`, `ac_current` or `resistance` capability of an instrument. A project that holds one stops loading that file: run `testerkit validate` and change what each line says. A project made by `testerkit init` with a bench holds one: in `fixtures/example_fixture.yaml`, write `instrument_channel: "1"` in place of `ch1`, a channel the meter does not have. See [Values that are refused](docs/configuration/validation.md#refused-values).
- **Breaking:** a swept value of another type than the default it stands for is refused like a
  param's value, by `testerkit validate`, before a run starts and in the editor: in a sequence's
  `sweeps:` or those of a call, against the default of the param, and in a step's `sweeps:`,
  against the default of the test's argument. Before, the run passed the value to the test. Write
  values of the default's type.
- `testerkit validate` and the sequence editor warn about a sequence's limit that states only a
  tolerance (`{tolerance_pct: 3}`) with no `nominal` and no characteristic. A run with a part
  loaded stops the step that judges it; give `nominal`, or name a `characteristic:`.
- **Breaking:** a prompt with no text (an empty or blank `message:`), and a `limit:` on a prompt with nothing to judge by (`limit: {}`), are refused like the values above: the answer could never be judged, or the operator was asked nothing. Write the text, give the right answer or a bound, or drop `limit:`.
- A file that is not YAML is reported as `line N is not valid YAML`, without the parser's own words.
- Messages about a definition file that does not load no longer start with "Value error, ".
- `testerkit validate` refuses a fixture asset whose `sites:` name a site the fixture does not have.
- A new entry that an editor or a save writes into a file follows the entries beside it: one line for each setting when they are written so, one line in brackets when they are. With none beside it, an entry of more than two settings gets a line for each. Text is quoted only when YAML needs it or its neighbours do it.
- A definition file that is not YAML is reported by name and line by `testerkit validate` and the editor pages; before, `validate` could stop with a traceback.
- `GET /api/runs` and MCP `testerkit_runs(action="list")` no longer have `file_path` in a run. It was always empty over HTTP.
- **A run ends when whatever started it is gone** (Linux; macOS and Windows are untested). When its terminal closes (also for a background job whose shell has left), when `testerkit serve` or the AI assistant that started it ends or is killed, or when the main process of a multi-site run is killed, the run now does what Ctrl-C does: it is TERMINATED and its cleanup runs, however long it takes. Before, a closed terminal ended the run with no cleanup, and a run whose `serve` or assistant had gone went on. A run started with `nohup` still goes on.
- Stopping `testerkit serve` (Ctrl-C, SIGTERM, a closed terminal) refuses new launches, stops its runs and keeps the website up until their cleanup has ended. There is no time limit: a service manager needs one set to none (`TimeoutStopSec=infinity` with systemd).
- Under pytest-xdist, a worker starts no further test once the run is stopped, a stopped worker keeps its instruments connected until its fixtures' teardowns have run, so a teardown can switch off, and its run says what stopped it instead of always Ctrl-C.
- A run whose output is gone (`pytest | tee` when `tee` ends, a closed terminal) goes on and records its own result. Before, only a sequence run did, and any other run ended ERRORED.
- A stopped run's message says what stopped it (`stopped with Ctrl-C`, `stopped by the system (SIGTERM)`, `stopped: the terminal was closed`, and so on) instead of `KeyboardInterrupt`.
- **Breaking:** a site of a multi-site run has a pipe from the main process as its standard input, also when the run's own standard input is not a terminal.
- A run's results show everything the run collected, in tabs, in place of the links to the Events, Channels and Files screens:
  - **Files**: every file the run saved, once, as a grid of previews (a small curve, picture, video frame or the first lines of text, with type and size) under the step that saved it, instead of a row of buttons under the measurements. A step's files appear when it ends, during the run. A file from a step without a measurement was missing, and others were repeated for every measurement of their step.
  - **Channels**: the channels the run recorded, and the waveforms its steps captured.
  - **Events**: the run's event log.
  - A measurement's **Saved** column opens the files and captures its step saved under the same conditions.
- A run's Measurements tab fills in while the run is going. It stayed empty until the run ended, and so did the measurement counts on Overview.
- The results page of a multi-site launch has a **Sites** filter: show one site, several or all of them in the same tabs, with a Site column and the same step's rows, files and captures next to each other. `?site=` keeps the choice in the address.
- **Breaking (HTTP and MCP):** `POST /api/save/{entity_type}/{entity_id}` and `testerkit_project(action="save")` no longer replace a definition with what is sent. A field left out stays, `null` removes it (where the file gives `null` a meaning, as in a profile's `limits` or `mock_config`, it is written), and a list that is sent is the whole new list. An `id` that is not a plain file name is refused. Saving over an existing file needs the `version` that `get` returns: without it the save is refused (422), and with an old one, or for a file that is gone, with 409. `preview: true` returns the diff and writes nothing; a save returns `diff` and the new `version`. `get` and list rows of stations, parts, sequences, fixtures, instruments, assets and profiles carry `version`.
- Saving a definition, asset or profile changes only the lines that differ: comments, key order, quoting and list indentation stay, and a list of steps, sites or bands is changed item by item. A save that would not load, or fails part way, leaves the original file; before, it could leave a cut-off file that still validated. A file that does not load, a read-only file, and a change that would lose a comment are refused. `testerkit station setup` and `fixture setup` write nothing if the file changed while they asked their questions.
- **Breaking (operator UI):** the New and Edit buttons for stations, parts, fixtures and instruments are gone, and so are their pages (`/stations/new`, `/stations/<id>/edit` and the like), until new editors replace them. Each detail page names the YAML file to edit, and empty lists name a command or a file.
- **Breaking (operator UI):** System Designer writes no file. It still draws wiring and shows the fixture YAML to copy, and says on the page that nothing is saved.
- A definition or asset file that does not load no longer stops the fixture page, the part page, the instrument pages or Launch from opening. Each works with the other files and names the broken one, in one line or in its error card; a run still refuses to start until the file is fixed.
- `verify` with no value (`None`) now raises, with or without a limit (also `name: null`), after recording the measurement as errored: the step is errored with a message naming the measurement, pytest reports the test as failed and exits non-zero. It used to pass in pytest and run the rest of the test. Retries (`when: errored`) and `on_error` apply; in a `vectors` loop it ends the loop, as any other error does, whatever `on_fail` says. A mocked reading with no configured value is such an empty reading.
- `NaN` now fails every limit, `NE` included (it used to pass `NE` and a limit with only a nominal).
- `NaN` and infinity are kept in stored results (they were saved as no value). `testerkit show`, the HTML and CSV reports and the run page print them, and statistics leave them out. All JSON that TesterKit sends writes them as the words `"NaN"`, `"Infinity"` and `"-Infinity"`: stored events, the HTTP API, MCP, the JSON report and export, and the CLI's `--json`, which wraps the same answers as HTTP. `null` means an empty reading. In the event files, a field that takes any value (such as inputs and outputs) holds the number as `{"$numberDouble": "NaN"}`, so that it differs from the text `"NaN"`; lists and dicts in run files (`value_json`) and the files store's `.json` files hold it the same way, and in pages, reports, CSV, the CLI and run and step answers they read `NaN` or `Infinity`. Files that older versions wrote with a bare `NaN` are still read.
- Every `required_inputs` answer is saved with its run, as an input of the run itself, and failure diagnosis compares it between units. A `number` is saved as a number with the prompt's `unit`, and a flag or variable that is not a number stops the run before step 1. Before, only `operator_id` and `uut_lot_number` were saved; any other answer, such as a room temperature, was lost when the run ended.
- `testerkit runs`, the operator UI, HTML reports and the failure history show the first 12 characters of a run id (`3f9a1c2b-4d5e`) instead of 8, so two runs rarely look the same. Paste it back wherever a run id is taken. File names keep 8.
- **Breaking:** FastAPI 0.130 or newer is required. The API routes no longer use `ORJSONResponse`,
  which newer FastAPI deprecates; a NaN value is served as the word `"NaN"`.
- **Breaking (HTTP and MCP):** a reading has one set of names everywhere, the stored ones. `GET /api/runs/{run_id}`, its `/history`, and the MCP tools that answer the same return `measurement_value`, `measurement_unit` and `measurement_outcome` instead of `value`, `unit` and `outcome`, as `/measurements` and `/metrics/input-set-*` already did. `GET /api/events` filters by `event_type`, as MCP does, instead of `type`. Report files keep their names.
- **Breaking (HTTP and MCP):** `GET /api/runs/{run_id}/steps`, `/steps/tree`, `/measurements` and MCP `testerkit_steps` no longer return `file_path`, the location of the run file on disk.
- **Breaking:** `retry` and `testerkit_retry` take `when: failed` (a missed limit or `assert`) or `when: errored` (no verdict was possible) in place of `on`. Left out, both are retried. A file that still uses `on` stops at load with an error naming `when`. An empty reading counts as errored and is now retried.
- **Breaking:** a run is no longer relabelled `development`. Outside `development`, a run with mocks
  (mock instruments, one mocked role, or a test's or sequence's `mocks:`) or auto-confirm on does
  not start, nor does one that misses a requirement knowable at launch; every problem is listed at
  once. `--test-phase` naming `development` over a profile of another phase runs its settings
  without the rules.
- **Breaking:** pytest-xdist workers (`-n 2`, also from `addopts`) with a fixture of several sites
  are refused in every phase, before any site starts: every site ran once per worker, past the
  launch check. Run with `-n 0`, or one site with `--site`.
- **Breaking:** `--uut-serial` no longer defaults to `UUT001`; a serial nobody gave is saved empty. Yield,
  retest, diagnosis and the run page treat each run with no serial as a unit of its own.
- Metrics filter by test profile: a Profile filter on `/metrics`, `--profile-id` on `testerkit metrics`,
  `profile_id` on `/api/metrics/*` and `testerkit_metrics`, and `profile=` on the query methods.
- **Breaking:** STDF export writes `MODE_COD` `D` for a `development` run and for a rehearsal (was always `P`).
- `--rehearse` (and `rehearse` on the launch request, MCP `testerkit_run` and the launch page) holds
  a run to its phase's rules and saves it in that phase with `run_rehearsal: true`
  ([#313](https://github.com/pragmatest-dev/testerkit/issues/313), Y292). A run counts only when it
  is neither a rehearsal nor in `development`: metrics leave rehearsals out, also under a phase
  filter. Programs that read Parquet, exports or Grafana queries themselves must check `run_rehearsal`
  (`run_rehearsal IS NOT TRUE`). The failure history of a rehearsal's reading compares it with the
  runs that count. Lists of runs show `Rehearsal of <phase>`.
- The results client records `development` when no phase is passed, and warns on a phase name that
  `testerkit.yaml` does not declare.
- `testerkit runs` and `testerkit show` print each run's phase. `required_inputs:` are asked after the
  launch check, so a run that does not start asks for nothing. The check for committed files covers
  drivers named in instrument definitions and the calibration records. A question nobody can answer
  under `CI` names the flag, the variable and the requirement, and does not suggest auto-confirm
  where it cannot answer. The warning for a `verify` with no limit names a similar name that has one.
- A file git was told to ignore changes in (`skip-worktree`, `assume-unchanged`) and a loaded file that
  is a link to outside the repository are not committed. A launch that goes on past a collection error
  is checked too, and every site's serial is checked before any site starts. A unit serial of only
  spaces is none. Auto-confirm is read at launch and holds for the run.
- **Breaking:** `phases.<phase>.require: [...]` in `testerkit.yaml` is replaced by one yes/no setting per
  requirement (`phases.production.instruments_in_calibration: true`). A setting left out keeps its
  default, so a line left out no longer switches a requirement off; loading a `require:` list fails and
  says what to write instead. `development` now requires nothing by default, `verify_limit_configured`
  included. New settings `files_committed` and `all_steps_selected`, on in every other phase.
- The `-dirty` mark on `git_commit` means a file git tracks differs or is marked for git to ignore its
  changes, or the run loaded a file git does not track or a link to outside the repository. Other untracked files (exports, notes) no longer count.
- `testerkit show` prints each measurement's limit and the input values it was taken at
  (`dropout_voltage: 0.203 V [failed]  limit <= 0.198  at load_current=0.15`), and rounds
  floating-point tails.
- Looking up one run (`testerkit show`, `GET /api/runs/{run_id}`, MCP, the run page,
  `RunsQuery.get`) waits while a new or rebuilt index is still reading the run files. Before, a
  run that was safely stored could be answered with "No run found".
- A run started through MCP, `POST /api/runs` or the operator UI uses the Python installation of
  the TesterKit server that starts it, not `uv run`. `uv run` could build a second environment in
  the project and run the tests with another TesterKit version, without the instrument drivers
  installed beside the server. It no longer needs `uv`. If you kept drivers only in a project's
  `uv` environment, start the server from that environment (`uv run testerkit serve`).
- **Breaking:** test paths narrow the project's `default_sequence` instead of turning it off, as they already narrow `--sequence` and a profile's sequence. `pytest tests/test_rail.py` runs the default sequence's steps in that file, with the sequence's limits, sweeps and retries. `--no-sequence` (`no_sequence` in a launch) gives the plain run of the path, and a path with no step of the default sequence is an error that says so.
- A sequence step can be selected by the id pytest prints: `pytest sequences/buck.yaml::idle` runs that step, `'sequences/buck.yaml::load[vin=5]'` one vector and `sequences/buck.yaml::sub/rail` a step inside a call, each with what it requires and the setup and cleanup around it. `pytest sequences/buck.yaml` runs the whole sequence, as `--sequence buck` does. The id or file also chooses the sequence; another `--sequence` or profile sequence beside it is an error.
- Narrowing a sequence that loops (top-level `sweeps:`) brings back what the kept steps require from their own pass only. Before, `-k` on one temperature also ran the required steps, setup and cleanup of the others.
- `xfail` is recorded as pytest records it, in plain runs and sequences. A test pytest reports as expected to fail (the mark, a matching `raises=`, `pytest.xfail()`) records its step `passed` with the message `expected failure: <reason>` (before: `failed` or `errored`); a strict `xfail` that passes records `failed` (before: `passed` or `done`); a non-strict one that passes records `passed`; `xfail(run=False)` records `skipped`, also as the first or only test (before: `errored`, not started or no run). A measurement that missed its limit keeps its own `failed` row. Stops, `requires:` and calls follow the recorded outcome. A step that runs past `timeout_seconds` is `errored` whether or not it is marked `xfail`, and is retried the same way.
- **Breaking:** a fixed value now beats a weaker sweep of the same name, and only that name stops
  sweeping. A value in a profile's `steps:` entry replaces a sweep in the sequence step or the code,
  and a value in a sequence step replaces a sweep in the code, `@pytest.mark.parametrize`
  included: `{vin: [5, 9, 12], load: [1, 2, 5]}` with `load: 2` runs 5/2, 9/2 and 12/2. Before,
  the weaker sweep won, and a `@parametrize` naming the value was dropped whole. A sweep in a
  stronger place still replaces a weaker value; where one place gives both, the sweep wins. A
  stronger sweep also takes only its own name out of a paired `@parametrize`.
- **Breaking:** in a plain pytest run a profile's `steps.<test>` entry combines with the code as in
  a sequence run: its `mocks` and `sweeps` replace the code's, and `[]` clears them. Before, mocks
  merged by target and sweeps multiplied. A profile that adds one mock to those in code must now
  list them all.
- **Breaking:** a sequence step that errors now stops the run by default. `on_fail` now covers failures only (a measurement that missed its limit, or a failed `assert`; default `continue`), and the new `on_error` covers errors (an exception other than a failed `assert`, a fixture error, an empty reading such as `verify("vout", None, limit=...)`; default `stop`). Existing sequences stop at their first error where they used to carry on, and an exception in a test body is now an error where the stop message used to call it "failed". To keep the old behaviour write `on_error: continue` at the top of the sequence or of a profile. `on_error` goes in every place `on_fail` does (any step including a call, the top of a sequence or profile, a profile's `steps:` entry), takes the same order, and `on_error: stop` on a cleanup step is a load error. Retries come first. A call step follows its result: a failed call uses `on_fail`, an errored one `on_error`. The run message names the setting, for example ``run stopped after `soak` errored (on_error: stop)``. Plain pytest without a sequence is unchanged.
- `reserve:` holds from before a sequence's `setup:` until after its `cleanup:` (a stopped run's cleanup included), and when the sites share an instrument that a `setup:` or `cleanup:` step uses and `reserve:` does not name, a warning before the run says so.
- Stopping a run waits for its cleanup, and ending it without cleanup is a separate action. Ctrl-C and SIGTERM, however often they come, stop the run and always let cleanup finish; the first press stops the run at once, without confirmation, and every press, the first included, prints what is running (the test or teardown by name, and for a multi-site run each site's, also without `-v`) and that `Ctrl-\` ends the run now. A running test is interrupted once, by Ctrl-C; its own `finally:` finishes, then the run stops, and a later press does not raise in it again. A multi-site run sends the first stop to every site at once and waits with no time limit (before, the sites were asked one after another and each was killed 5 seconds after its request, even in the middle of its cleanup), and prints what each site is doing and which site holds each shared instrument. `Ctrl-\` (SIGQUIT, also `kill -QUIT`) ends the run now, for one site and for many: instruments are disconnected within `multi_site.child_grace_seconds` (now applies after `Ctrl-\`), the rest of cleanup is skipped, the run is recorded `ABORTED`, and the exit code is 2. Nothing is counted, so one Ctrl-C that a terminal delivers to the run and to every site is one stop. A Ctrl-C during a fixture teardown lets that teardown finish and then stops the run; a test that catches a Ctrl-C does not keep the run going (no further test starts, and the run stops when that test has ended). A site's tool that the test runs no longer fails the test on Ctrl-C and no further test starts. `Ctrl-\` disconnects each instrument on a thread of its own (so one blocked driver does not hold up the others), before it records the run and prints; `kill -QUIT` also works for a run started in the background, where SIGQUIT is inherited as ignored. A child process a test forks gets the default signal behaviour, so cleanup that terminates it does not hang after a Ctrl-C. A site's left-over processes holding its output no longer keep a finished run waiting. On Windows a stop ends the sites without cleanup and there is no `Ctrl-\`.
- A run that is interrupted or stopped early now ends (its end time, `RunEnded`) after its fixture teardowns, not before: teardown errors and anything recorded in teardown are part of the run. Runs that end by themselves are unchanged, except that the last step's `instrument.released` event is now recorded (before, the run ended without it). Under pytest-xdist the controller ends each worker 10 seconds after a stop, so a worker's run is recorded at the stop, before its fixtures come down. If ending the run itself fails, the run is recorded `ABORTED`.
- A failing `verify` inside a `for v in vectors:` loop follows the step's `on_fail`, as vectors
  run as separate tests already do. With `continue` (the default, and the rule in a plain pytest
  run) the failure is recorded, the loop goes on to the next vector, and the test fails when its
  body ends, listing every failed limit. Before, the first failure ended the loop and the later
  vectors never ran. With `on_fail: stop`, or under pytest's `-x`, the first failure still ends
  it. The lines after a failing `verify` now run too: check its result
  (`if verify(...).outcome == "failed": continue`) when they depend on it, and do not wrap it in
  `try` / `except LimitFailure` or `pytest.raises`. An `assert` or any other error still ends
  the loop.
- **Breaking:** when the sites of a multi-site run share an instrument, a selected test that takes `instrument` or `instruments` is refused before any site starts. The message lists every such test, the shared roles and the fix: take the instruments you use by name (`def test_x(dmm, psu)`). Sites take turns on an instrument when they use the same role name for it; roles with different names for one resource are still treated as shared by this refusal and these checks, though each site connects it itself. Reaching a shared instrument or route the test did not take while it runs (`request.getfixturevalue("dmm")` in the test or a fixture, or `pins`, `routes` or `fixture_manager` requested late) fails at once with the same advice. A run with one site is not affected. A fixture of yours with `module`, `package` or `session` scope that takes a shared instrument (directly, through other fixtures, or through `pins` / `routes` / `fixture_manager`) is refused the same way, listing every such fixture, its scope, the shared instrument, the tests that use it and the fix (class scope, or set it up per test); both refusals are reported together. Sharing is judged by resource, and TesterKit's own fixtures are never refused.
- A test now reserves what it takes before its setup fixtures run and releases it after its teardown has finished: the instruments of its role arguments (a switch role is the whole switch), the instruments and switch channels of all its site's connections for `pins`, `routes` and `fixture_manager` (never the rest of the switch), and those of the connections a `testerkit_connections` marker names, through other fixtures too. Everything is taken in one order (instruments by resource, then switches by address, a switch's channels sorted) and waited for without limit; a test does not wait for another site once it is running, except for a channel closed by code outside the test run, which still waits up to 30 seconds and then fails. A skipped test (`skip`, `skipif`, an unmet `requires:`) takes nothing and never waits. A route closes its relays on first use and finds its instrument and channels already reserved, so a route whose channel another site holds no longer waits 30 seconds and then fails: the test waits before it starts. A whole-switch test waits for other sites' routes instead of failing at once; routes that share no channel run side by side. A fixture's teardown can still use the instrument. A class that holds instruments takes them, and everything its tests take, before its first test sets up.
- **Breaking:** the `sync` fixture and `station.sync()` are removed, with the cross-site sync coordinator; a test that used them must drop the `sync` argument. `SyncArrived` and `SyncRelease` stay readable in older event logs but nothing emits them.
- The development phase alone no longer allows an agent's answer to a prompt; the run takes agent answers only with mock instruments.
- An agent-started launch (MCP `testerkit_run`, or HTTP with `started_by: "agent"`) with real instruments is refused if auto-confirm is on from the request, `TESTERKIT_AUTO_CONFIRM`, pytest `addopts` / `PYTEST_ADDOPTS`, or the profile. The launch refuses what it can see (the request, `TESTERKIT_AUTO_CONFIRM`, `PYTEST_ADDOPTS`, a profile the request or `PYTEST_ADDOPTS` names); the run applies the same rule to the settings pytest resolved, `addopts` in `pytest.ini` / `pyproject.toml` included, before anything connects or is reserved, and the launch result shows its reason. A multi-site launch is refused once, before any site starts. Runs a person starts are unchanged.
- `test_path` refuses a target that starts with `-` (it would be read as a pytest option).
- `sequence_id` joins the measurement summary key, in the scope group right after `test_phase`
  (scope = `uut_part_number`, `station_hostname`, `test_phase`, `sequence_id`). Runs of different sequences at the same step path now fall in separate
  cells and fold separately; a run with no sequence keys on NULL. The input-set cells, days and
  values calls take a `sequence_id` filter on the Query API, HTTP routes and MCP tools. The
  `measurements_run_summary` and `measurements_day_summary` read models change fingerprint, so
  the local index rebuilds once and the cloud re-derives them.
- A step or class that needs an instrument another holder has reserved now waits, with no time limit, until the holder releases it or the operator stops the run (before, a site contending for a shared instrument failed at once with `ResourceInUse`). Stop ends the wait on both the instrument-server and the file-lock paths.
- A test class keeps, from before its first test until after its last teardown, the roles it names with `@pytest.mark.usefixtures("psu")` and what its `scope="class"` fixtures of yours take (as an argument, through `usefixtures`, `autouse`, other fixtures, or `pins` / `fixture_manager`), so another site cannot change them between two tests of the class. Its tests reserve every other instrument themselves, so another site can use those between two tests. A class that names nothing reserves per test.
- A test reserves what it takes once for the whole step: every sweep value (`testerkit_sweeps`, `@pytest.mark.parametrize`, a sequence step's `sweeps:`) and every retry, released after the last one's teardown. Values reserve together when they run one directly after another; when other tests run between two values, the instrument is released after each run and reserved again. A failure or skip in the middle lets the other values run under the reservation; `-x`, a stop, or the end of the step releases it.
- A sequence can keep instruments for all its steps: `reserve: [psu]` at the top of its file keeps them for the whole run when it is launched, and for the steps of the call (each pass of a swept call) when another sequence calls it. Another site cannot use them between two steps; the steps reserve the rest themselves. The roles follow a call's `roles:`.
- A run whose classes, sequence `reserve:` and calls keep and take instruments in opposite orders (two-way or longer loops, a whole switch against its channels, across every site) is refused before anything connects, naming the places.
- A run that keeps and takes instruments in an order opposite to a run already running on the machine waits for it before it takes anything, naming that run; Ctrl-C ends the wait. Runs with agreeing orders run side by side, and a crashed run never makes another wait.
- Mock instruments take turns like real ones: in a multi-site run the instrument server grants the sites turns on every shared mocked role (reserved as `mock:<role>`, no driver and no lock file), each site keeps its own mock so a faked method stays in its site, and opening all routes of a mocked switch is refused while another site has a channel reserved or closed. Single-site mock runs reserve nothing.
- A step reserves everything it takes together: when another site holds any of it, the step gives back what it had taken and waits holding none of the rest (before: one at a time in a fixed order, keeping the earlier ones while it waited for a later one). What an outer level, such as a class, keeps stays kept and re-taking it never waits. The wait is recorded as one reservation, not one per attempt.
- A run in progress reaches the operator UI and queries sooner, and a long sequence no longer
  slows it down: the runs service refreshes only the steps that changed, not every step of the
  run, each time something happens.
- Opening one run's steps, vectors and measurements reads only that run's records, so it no
  longer gets slower as results build up.
- After a restart, the events service catches up on new event files several times faster.
- A limit written in test code no longer needs a `unit`: `limit={"low": 0, "high": 2}` and
  `Limit(low=0, high=2)` work, and take the `unit=` of the `verify` call when it has one.
- `verify` and `measure` warn about a unit TesterKit does not know, such as a typo. The reading is
  recorded with the unit as written. With a limit, the step is also an error.

### Fixed

- The operator UI shows a prompt's line breaks, so a list of things to do reads as a list and needs one Confirm.
- The `testerkit-parts` and `testerkit-datasheets` skills say that limits come from a characteristic's `bands:` and that stations are compared by its `signals:`. The datasheets skill named `specs`, a key that no longer exists, in some places. The skills say "UUT" throughout ([#167](https://github.com/pragmatest-dev/testerkit/issues/167)).
- `testerkit validate` no longer stops at the first asset that fails a check against other files (a missing station or definition, a serial or hostname used twice). The error is reported on the asset's file and every other file is still checked.
- MCP `testerkit_project(action="validate")` on a project other than the current folder no longer reads the current folder's `testerkit.yaml`, assets or instrument definitions.
- `testerkit validate .` checks the project, the same as `testerkit validate` without a path. It checked every YAML file below the project folder, such as those in `.venv`. MCP `testerkit_project(action="validate")` and `GET /api/validate` no longer require `path`, and check the project without one ([#174](https://github.com/pragmatest-dev/testerkit/issues/174)).
- A test whose `prompt` fixture has no auto answer under auto-confirm fails with the prompt and how to fix it, without a traceback through TesterKit's own files. The step is recorded as errored ([#187](https://github.com/pragmatest-dev/testerkit/issues/187)).
- An unknown key inside `retry:`, a limit, a band or a prompt of a sequence step lists the keys of that entry and suggests the nearest one. Before, the message listed the keys of the step (#206).
- `testerkit setup cline` writes `~/.cline/data/settings/cline_mcp_settings.json`, the file Cline reads. Before, it wrote to VS Code's own settings folder, so Cline never got the tools.
- **Breaking:** `on_fail: null`, `on_error: null` and `timeout_seconds: null` cancel an inherited setting, at a profile's top, in its `steps:` entry and on a sequence step. They were read as left out, so an inherited time limit still stopped a step whose profile cancelled it. The calculated profile views show such a setting as removed, and a saved or inline sequence or profile keeps the `null`. A key with nothing after it (`timeout_seconds:`) is a `null` too: in an existing file it now cancels the inherited setting.
- A sequence or profile read as JSON (HTTP, MCP) leaves out an `on_fail`, `on_error` or `timeout_seconds` that the file does not write, instead of giving it as `null`, so what is read can be saved back without cancelling anything.
- A save of a sequence or profile over HTTP or MCP keeps the `null`s that cancel an inherited `on_fail`, `on_error` or `timeout_seconds`. Any save removed the ones it did not mention. A `null` sent for one of these keys is now written; it no longer removes the key, and a save cannot take such a key out of the file.
- **Breaking:** a `when:` name in a part characteristic's bands that no param, sweep or `parametrize` of the test supplies is an error. A misspelled name was ignored, so a wider band without that `when:` judged the value and a failing unit could pass. A sequence step's own limit entry is checked at load and by `testerkit validate`; every other use is checked when the measurement is taken, before the value is judged.
- **Breaking:** the same holds for a `when:` name in the bands of a limit itself, in a `testerkit_limits` marker or a profile entry for a plain test, and for the conditions passed to `PartContext.get_limit`. A test's own `testerkit_limits` entry is checked when the run starts.
- A reading whose limit cannot be decided (a `when:` name with no value, or no band for the values) is recorded as errored before the step errors. It was recorded nowhere.
- `testerkit data prune` could delete events that never reached the server. It now keeps a date folder that holds a file it cannot read to its end (no read permission, damaged, or half written), and a folder that holds an event the server rejected, which `testerkit forward` now lists in `runs/_forward_conflicts.jsonl`. An event rejected before this release is not on that list.
- `testerkit forward` no longer passes over an event file it cannot read. It moved on past it, so once the file could be read its events were never sent and `testerkit data prune` could delete them. It now sends what it can read, keeps sending the other files, and sends the whole file again once it can be read, also after it was moved away or replaced. A file a running process is still writing is read again on the next pass. A server may not take events that arrive late: until it reports all of them stored, `data prune` keeps their folder and says so. A file with a damaged header no longer stops every event upload. If an older version could not read some event files, run `testerkit forward` before you repair them: it only remembers a file it has found unreadable.
- `testerkit data prune` says how many event date folders older than the cutoff it kept, why, and which file keeps each, and when waiting will not help. It said only `Nothing to prune.` while every folder with events `testerkit forward` had not sent stayed on disk.
- An instrument is never refused because of a guess about its driver. TesterKit wraps drivers from any library, and one whose `query` isn't SCPI, whose `manufacturer`, `model` or `serial` is something other than an identity, or that raises its library's own error when asked, now runs on the station file, with a warning when a declared model or serial number could not be checked. Before, some of these ended the run with a traceback, and an unusual or incomplete answer could count as a wrong instrument. A clear difference still stops the run in every phase: the driver gives a manufacturer and a model, or `*IDN?` answers with the four standard fields. Any other answer can confirm what the station file declares but never stops the run. A serial number of `0` means "none" (IEEE 488.2). When the serial number came from the station file, the run records it and says so (`identity_source: config`).
- A driver whose `disconnect()` or `close()` raises its library's own error (a VISA error) no longer stops the other instruments from being disconnected or leaves the run unfinished. The failure is a warning naming the role. `testerkit station check` and `fixture check` print such an error on its role's line instead of ending in a traceback.
- Stopping a station that a web page's server started no longer fails before its event log and stores are closed (`was created in a different Context`).
- A step's `timeout_seconds` does not count while a debugger is attached (VS Code, PyCharm, `breakpoint()`). Pausing longer than the limit used to hang the run on Continue, and its cleanup never ran. A step that really hangs under a debugger needs a Stop.
- "View Waveform" on a run's results opens the plot. It failed for every stored `Waveform` and `XYData`. A waveform kept in a channel is plotted too; it had only a download link.
- A `Waveform` returned by an instrument driver is saved to a channel, with its sample spacing, start time and unit, as `observe` does. It was saved as a file, and twice when the test also observed it.
- A channel gives back what was saved, or says why it cannot:
  - numpy scalars (`np.float64`, `np.float32`, `np.int64`, `np.bool_`) are stored as ordinary numbers and booleans. `np.float64` (what `np.mean` returns) raised `KeyError` into the test; the others were stored as structs.
  - A list takes its type from all its elements: `[1, 2.5]` was stored as `[1, 2]`. A list, or a `write_many`, mixing text, booleans and numbers raises `ValueError`.
  - An int written to a float channel is stored as a float (it was refused) when that is exact. An int outside the 64-bit range raises `ValueError` naming the channel, not `OverflowError`. A dict field that was first an int refuses a float instead of cutting it down.
  - A value read from an instrument that cannot be stored now warns, once per channel and reason, instead of being dropped silently.
  - Text reads back as text: `"12"`, `"true"`, `"null"` came back changed or broke the query. The channel index is rebuilt once. In raw SQL (`testerkit data`, Grafana) a text value is now JSON-quoted, and numeric-looking text is no longer read as a number.
  - Reading sessions of a channel whose types differ raises an error naming each type and a session, saying to pass `session_id` (HTTP 409, MCP tool error). When the sessions wrote different kinds it also says to pass `kind`, naming the kinds present. Booleans and numbers were merged silently.
  - Channels are listed and chosen by kind: `number`, `bool`, `text`, `list`, `dict`. `GET /api/channels`, `ChannelClient.channels()` and the Channels page list a stream once per kind, each with its `kind`; `channels.query`, `latest`, `live`, `window`, `GET /api/channels/{channel_id}`, `testerkit_channels` and the channel page take `kind` (a wrong name is an error listing the five). The page of a name holding several kinds opens on the kind written last, with a switch beside the name. A channel with nothing to draw, such as text, shows its table and no empty chart. The Type column and filter show kinds, not value types, and the list's URL parameter `value_type` is now `kind`.
  - The channel list (`GET /api/channels`, `testerkit_channels`, the Channels page) still names every channel after the channels service restarts. It came back with only the channels written since; their data was never affected.
  - A second session writing a stream that is already known is read by wiring and kind as soon as it writes, not only once its first file has closed.
- A station, part, fixture or instrument file holding only plain text or a list is reported like any other invalid file; before, it stopped `get` and the whole list with an internal error.
- An installed TesterKit could record a step that only takes readings (`measure`, or a `verify` with no limit in `development`) as **passed** instead of **done**, and so a run of only such steps. This happened in projects that set `enable_assertion_pass_hook = true`, which `testerkit init` writes: pytest rewrites the `assert` statements of installed plugins and packages, and TesterKit counted them, its own included, as verdicts. Only a passing `assert` in the project's own code counts now, not one in TesterKit or in an installed package. Runs recorded before keep the outcome they were saved with.
- A run saved while the runs service was starting could be dropped from the run list until the
  service restarted (issue 141).
- A run file announced to the runs service by a relative path, or through a linked data folder,
  is indexed once; its measurements were counted twice after a restart of the service.
- A session that is still running is no longer closed for being quiet (a long soak step, an unanswered prompt, a sleeping laptop, Ctrl-Z), which dropped everything it wrote afterwards. A session whose opening process died without ending it is closed once no process running it is alive. The quiet-time rule now applies only to sessions run on another machine.
- An event file cut off mid-write (a killed process) keeps its complete events; most cuts made
  the whole file unreadable.
- A run that had just ended (stopped, failed or passed) could be reported as ABORTED (live view,
  run status, event log): the runs service saw its process gone before the run's own end had
  reached it. It now marks a run ABORTED only once that process's event file is read to its end
  and holds no end for the run, and a run's own end stands.
- On pytest 9.2 a run with a station no longer warns that each instrument role fixture is
  wrapped by `@staticmethod` (a project with `filterwarnings = error` could not start at all).
- A run that starts a data daemon no longer raises `ResourceWarning: subprocess N is still
  running`, which failed a test under `filterwarnings = error`.
- A Ctrl-C, SIGTERM or step timeout that arrives while TesterKit is taking an instrument lock can no longer strand the lock, which made the cleanup steps that power equipment off fail with a `Deadlock` error. It is held for the take and acted on as soon as it ends; one that arrives while waiting for a busy lock still acts at once. TesterKit now requires `filelock` 3.24 or newer.
- Making a new project where another one was moved away from a few seconds earlier could end its first run with a lock timeout, and store nothing. The moved project's daemons, on quitting, deleted the new project's daemon files.
- A project folder copied while its background daemons run no longer uses the original's daemons, which stored the copy's new runs in the original project with no message. The copy starts its own and leaves the original's running. A daemon started by an earlier version does not record its folder: once after upgrading, close TesterKit in the original and wait five minutes before copying it, so its daemons have stopped (`testerkit daemon stop --all` leaves the files daemon running).
- A date or `period` the API cannot use is a `422` that names the parameter, on HTTP and MCP. On the metrics routes a bad date gave a `500` or no data, and an unknown `period` read as daily. A date is `2026-01-31` or `2026-01-31T14:00:00Z`; the metrics routes no longer take other forms, such as `2026/01/31` or `2026-1-31`. A bad id is the same `422` for events and sessions, which gave a `500`, and for dialogs, which gave a `400`; so is a `uri` that is not `file://` on `GET /api/files`.
- Recording a run's git commit no longer takes a lock in your repository. A run killed at that moment left `.git/index.lock` behind, and `git commit` then refused to work until it was deleted.
- Runs that start together on a busy computer no longer crash with `The file lock ... could not be acquired`. Each run that got no answer from a data service restarted it, even one another run had just restarted, and a run waited 10 seconds for a start that may take 30.
- `testerkit station check` and `fixture check` find the project's own drivers, as a run and `testerkit validate` do. They reported `No module named 'drivers'` unless `PYTHONPATH` was set.
- MCP answers an argument that does not exist, or that it cannot use, with a problem object as HTTP does, not plain text.
- MCP `testerkit_steps` answers `404` for a run it has no steps for, as HTTP does; it gave an empty list.
- `GET /api/discover` takes `protocols`, as MCP does; it was refused as an unknown parameter.
- MCP reads an instrument definition from the `project` it is given, not from the folder it runs in.
- MCP `testerkit_project(action="new")` and `POST /api/new` return the new definition's `id`.
- A step or vector that was running when its run was aborted (a later vector of a swept test too) was listed as never run or as its earlier vectors read, and its readings were not shown. It reads `aborted` and keeps its readings.
- `run.abort(reason)` in the Python client saved no run. It saves the run as aborted, with the reason and what was recorded so far.
- `context.changed` returned False after the setup it guarded had failed, so a retry or the next vector skipped the setup and could pass at the wrong condition. A value is now remembered only when the test asked about it, and forgotten when the vector breaks (an error, an empty reading or a failed `assert`; a missed limit does not count) right after it changed.
- A `choice` prompt in the operator UI opened with the first choice selected, so OK without looking recorded it. Nothing is selected now, and OK is refused until the operator picks an answer.
- A crash inside pytest (a broken `conftest.py` hook or plugin, or output closed early, with `-n` too) saved the unfinished run as passed. It is now errored, with the message `pytest crashed: ...`; a sequence whose `cleanup:` steps did not run stays aborted.
- A `conftest.py` fixture with the name of a station instrument is refused: the run stops when it lists the tests, before anything connects, `testerkit validate` reports it, and saving the station warns. A test read from the `conftest.py` fixture while the run recorded the station's instrument. Give a wrapper its own name that takes the role.
- The committed-files check and the recorded commit read the project's own repository: `GIT_*` variables of a git hook or CI step are ignored. A fixture serial number is stripped of spaces, as a UUT serial number is, and `testerkit show` lists a reading's conditions by name.
- `testerkit show` and its reports: a retried step lists only its own readings (the counts were multiplied); readings are in the order taken; the terminal and HTML report state why a step ended as it did and the values it observed; the instruments are listed in JSON and HTML; the CSV report has `vector_index`, `retry` and an `input_<name>` column per sweep input.
- `testerkit export` names only the files it wrote, and says when it wrote none (a run with no readings). In its CSV, `retry` now counts the attempts of a test that is not swept, and limits read without floating-point tails (3.4485) in CSV and JSON.
- A retry that recovers is no longer saved as errored when the first attempt broke in a fixture's setup.
- A test that passes, or runs without judging anything, and then fails in a fixture's teardown is saved as errored, with the reason. The run was errored but the test was not. A test that had failed stays failed.
- A failed `verify` no longer prints TesterKit's own source. `verify` of text says to use `assert` or `observe`.
- An unquoted serial number is no longer suggested back as the number YAML read (`0123` is read as 83).
- Uneven sweep lists stop collection with one line. A sweep on a class runs its passes in the order written: the first layer changes slowest and lists keep their order. A value listed twice in one list still runs both its passes together (`[25, 85, 25]` runs 25, 25, 85).
- `testerkit` commands import what pytest's `pythonpath` setting adds, so `station check` loads the project's `drivers/`; `testerkit init` writes the setting.
- `testerkit init <name>` names the project `<name>`, and a bare project's next steps write a first test. `testerkit station check` also takes `--station`.
- The `--mock-instruments` help names the profile's `mock_instruments`, and `testerkit forward` gives the `connect --url` form.
- A shared instrument whose `driver:` is only in its definition file connects with that driver on a multi-site run, as on a single site. The run used to stop with a failed connect.
- `@pytest.mark.testerkit_retry(1)` is refused with the named form to write. The positional number used to be ignored, so nothing was retried.
- Recording one measurement name twice in a step errors the step and run instead of failing them: the mistake is in the test, not the unit. `DuplicateMeasurementError` is no longer an `AssertionError`.
- A run finished with `TesterKitClient` shows in `testerkit runs` at once when the runs service is already up. It used to stay out until the service restarted. `finish()` does not start, stop or replace a service, and waits at most 2 seconds for one that does not answer.
- `TestHarness.run_vector` used without `harness.step()`, or outside pytest, records its vector rows, inputs and observed values. The vectors go in one step named by `step_name`, which closes with the run.
- `--site` with `--uut-serials` is refused. Both serials used to be dropped and the run saved as `UUT001`. Serials from a project's `addopts` still give way to `--site` with `--uut-serial`.
- Under mock instruments, a step's `mocks:` target that the role's driver class does not have now warns, naming the closest name the class has. A misspelled method used to be accepted without a word, so the faked fault never happened and the step passed. The mock is installed either way: a driver may set a name when it starts, and then the warning can be ignored. Nothing is checked when the driver cannot be imported or makes up attributes (`__getattr__`).
- A retry of the last test of a run whose fixture failed in teardown stays in that run. The run used to split in two: one stayed running and the other passed without the failed teardown.
- `GET /api/runs/{id}` and the MCP `get` action list the instruments each step used. The lists were always empty.
- `context.connections.for_characteristic(...)` visits a connection that several characteristics share, for each of them. Only the first one listed had it, so a loop over another ran zero times and its check was skipped while the test passed. A loop over connections with none to visit now raises a `ConfigError`. Tests that passed because checks were skipped can now fail.
- A check is no longer stored as a reading of another characteristic's pin. Limits on several characteristics make `context.connections` visit all their pins, and one `verify` in that loop was recorded at each of them. It now raises a `ConfigError` naming the check, its pin and the active connection's pin, and pytest's warnings summary names the steps set up this way.
- Leaving nested loops over connections with `break` no longer keeps a connection active for the tests that follow, which stored their readings at that connection's pin.
- A run without a controlling terminal (CI, Windows) that is stopped as its last test ends no longer exits 1 with `ValueError: I/O operation on closed file`; printing the stop message no longer turns pytest's output capture off and on.
- VS Code's test view shows the final attempt of a retried test or step. Before, one that failed once and then passed on a retry showed as an error, because VS Code's Python extension keeps the first result it sees. The run's own record was right and is unchanged.
- A step that ended ERRORED with no exception (an empty reading, `verify("vout", None, limit=...)`) never stopped a run, whatever its `on_fail`. It now follows `on_error`.
- `dir()` of a shared instrument another site holds the reservation of returns an empty list instead of raising `TypeError`.
- A call to a shared instrument that another site holds the reservation of raises `ResourceInUse` in the caller, like a reservation does, instead of a `RuntimeError` carrying its text; setup's reset of the stand-ins and the harness's reset between vectors skip such an instrument.
- `testerkit data index build` indexes a run file copied into an older date folder, for example from another bench, and returns as soon as the runs index is up to date. Before, it waited 15 seconds and reported such a file as not indexed; only `--rebuild` found it.
- `testerkit runs` waits while a new or rebuilt runs index is still reading the run files, and says so, instead of listing too few runs or "No test runs found".
- An events service that had closed an abandoned session now stops when idle. It had counted itself as one of its own users, so it kept running, and kept its index open, until the computer restarted.
- A runs service that had just started could refuse a `testerkit data prune` sent at that moment as an unknown request.
- `retry:` in a sequence or profile now beats `@pytest.mark.flaky` in the test's code (before, the code's mark won).
- `testerkit profile show --json` (and the HTTP and MCP profile views) no longer fails on a valid profile that removes a limit, or answers a prompt, only the test's code defines.
- A param, sweep or role a profile writes for a call step that the called sequence does not declare is now the same load error the call step gives (before, the run and `testerkit validate` passed it).
- A step that mocks an instrument method (`mocks:` or `testerkit_mocks`) no longer leaves the method empty for the steps after it: a stand-in gets back the `mock_config` value it held before the step, also after a retry or a sweep.
- A Ctrl-C while a step's retry waits for its instrument, or while step 1 waits, no longer skips cleanup after an earlier attempt ran, and always tears the session's fixtures down and disconnects the instruments (with or without `setup:` and `cleanup:`).
- Closing the pipe that reads pytest's output (`pytest | tee log`, then Ctrl-C) no longer cuts cleanup short. A run whose cleanup is still cut short by an error reads ABORTED.
- The run's message names each cleanup step that ended errored or failed once, by its path (`kid/off2`), not one that passed on a retry or was stopped at a prompt, and keeps the stop reason first when the stop comes after a broken step. A cleanup step that breaks in its teardown now counts when it is the last one.
- A step named `off`, `on`, `yes` or `no` in a sequence file says to quote it. The action warning follows a `-W ignore` filter, and `-k` with an item a `conftest.py` hook added no longer fails. Running a sequence over `--tx ... --dist load` is documented as unsupported.
- `skip:` on a setup or cleanup step, from the sequence file or a profile, now skips it (it ran before).
- A narrowed run (`-k`, a path, `--deselect`, `--lf`) keeps the setup and cleanup steps around the steps it runs, and `--ff` and `--lf` no longer reorder a sequence's steps out of file order (cleanup ran before setup).
- A Ctrl-C while the first step waits for an instrument another process holds ends the wait at once and runs no cleanup; a later step waiting runs cleanup as before.
- A Ctrl-C or SIGTERM during cleanup prints which cleanup step is running, at every press, and never interrupts it or skips the rest (a second one used to).
- A failing call in `cleanup:` no longer stops a swept sequence after its first pass under a top-level `on_fail: stop`.
- A stopped run stays TERMINATED when its cleanup breaks, as it did; the run's message now names each cleanup step that errored or failed after the reason for the stop, and the end of the run prints them (also for a run nobody stopped, which is ERRORED). The docs no longer say TERMINATED means the rig is safe.
- In a sequence, a step of another test file that came after a called sequence ended itself with `on_fail: stop` errored with "previous item was not torn down properly". The previous file's fixtures are now torn down before that step sets up.
- A step interrupted by Ctrl-C or SIGTERM in its body is recorded TERMINATED (it was ERRORED), and one interrupted in its setup now has its own TERMINATED record, as one stopped at a prompt there already did.
- An interrupt while `start_instrument_server()` hands the roles over is undone: the server stops and the session keeps its lock files, so it can still reserve its own instrument.
- `start_instrument_server()` never lets go of what the session holds (the server takes over the lock files it already has, so another run cannot slip in and a failed or interrupted start leaves the session holding), refuses to start over a channel another run reserved, and `holds_reservation` is right after an interrupted release.
- On a served instrument or switch: a call with an argument that cannot be sent raises in the caller and keeps the reservation, a release interrupted behind a stuck call is still sent, `start_instrument_server()` works after the session reserved the instrument and keeps other processes off a served switch as a whole, a take without a wait no longer gives up on a busy command gate, which guards one short command and not a reservation (and a waiting take no longer gives up after 30 s), and a handed-over role is not refused through another name of its address.
- A site that holds a shared address under one role name can call through another role name for the same address without being refused (a client now identifies itself when it connects).
- Closing one of a client's two connections to a served switch no longer frees the whole switch or a reserved channel the client still holds through the other connection (it also happened before the lock-file work).
- When a role is shared by name, every other role of the station at the same address is served with it, so one owner holds the address's lock file: a site that holds one name and asks for the other no longer waits for itself, the outer level of nested reservations keeps the lock when a step inside takes the same address under two names, a mocked role never takes a lock file, and a forced stop no longer frees a lock file while a driver call is still running. A separate run waiting for a served address now keeps its turn (a second lock file per key) so two sites handing the instrument back and forth cannot starve it, a site that dies cannot undo a relay the next site just closed, a wait for the switch gate ends when the site is stopped, and an interrupted client never reads another call's reply or keeps an instrument it gave up waiting for.
- A test that takes no shared instrument no longer errors at setup while another site holds one: setup asks a shared instrument only while the site holds it.
- A site that holds one role of an instrument and asks for another role at the same address no longer waits for itself.
- The instrument server takes the machine's lock file only for a real role that has a `resource_name`: a mock session's server (`connect(..., mock=True)`) and a role with no address take none.
- A site stopped (Ctrl-C) while it waits for a shared instrument, or in a call to one, can still use shared instruments in its teardown: the connection stays, what the site holds stays held, and a wait it gave up takes nothing.
- A multi-site launch and a separate run on the same PC now exclude each other on an instrument or switch the sites share: the process that serves the instrument holds the machine's lock file for whatever a site holds (the instrument, a switch's whole-switch key, reserved and closed channels, command gate), so the other run waits, or fails naming the holding site, and the sites wait for it. The file is freed when the site disconnects or dies, or the run stops or crashes. `ResourceInUse` now names the holding site.
- A refused or timed-out instrument reservation is recorded as an errored step, "resource unavailable", and the run no longer reads as passed (before, the step left no record).
- Two roles that name one resource share one reservation, on the instrument server and the file-lock path, instead of one role blocking the other.
- A test that uses `pins`, `routes` or `fixture_manager` no longer needs its instruments taken by name to connect them: the roles of all its connections, and the switches they route through, are connected and checked before step 1 (each site connects only its own).
- A failed reservation of any kind, on the first test or a later one, is one errored step, "resource unavailable", with no second error; the test sets up no other fixture.
- Two roles that name one served switch no longer refuse each other's whole-switch use or routes within one session.
- A shared instrument no longer errors every test after the first at setup: a driver
  attribute that does not exist now reaches the caller as `AttributeError`, as on a local
  driver, so `hasattr(instrument, "reset_mock_state")` is `False` instead of raising.
- The last event of a session that is still open is reported correctly after the events service
  restarts. Before, it could be an older event.
- When the database inside the runs service fails, the service is replaced by itself and the runs
  it was storing appear, complete, a few seconds later. Before, it went on answering every
  request with an error until a new client connected, and a finished run was closed as failed.
- The runs service no longer crashes when one run records an input or output while another run
  is being read ("Attempting to dereference an optional pointer that is not set"). The cause is
  a DuckDB 2.0.1 fault in reading stored maps; TesterKit no longer stores any.
- Asking for the steps of a run that has started and finished none answers an empty list. It answered "not found" (`GET /api/runs/{run_id}/steps`, `/steps/tree`, MCP `testerkit_steps`).
- A run looked up by its full id is that run. Only the first 8 characters were compared, so a mistyped id could show another run without saying so. A shorter start of the id, of any length, still finds the run when only one run has it. When several do it is an error that names two of them (HTTP and MCP: 422), where one of them was shown before. An empty id finds nothing. The status of a run (`GET /api/runs/{run_id}/status`, MCP `testerkit_run_status`) takes a short id too.
- `testerkit show` on a run that does not exist prints the message to stderr and exits 1, as it already did with `-f`.
- The instructions the MCP server gives an agent show their part and station examples again, also in an installed copy. They said "example file not found".
- Recording a measurement name twice in one vector no longer advises `allow_repeat=True`, which `measure` and `verify` do not take. It names the `vectors` fixture, separate names and `stream`.
- `testerkit validate` counts a step's vectors pass by pass, as the run does, when its sweep uses a param that the sequence loops over or that a calling sequence passes, and reports a value that is wrong only in a later pass ([#92](https://github.com/pragmatest-dev/testerkit/issues/92)).
- A failing test method of a class that has a retry no longer crashes a sequence run with an internal error, which also skipped the cleanup steps and left outputs on. It is retried like a test function ([#312](https://github.com/pragmatest-dev/testerkit/issues/312)).
- In a sequence, `q` at the debugger's prompt (`breakpoint()` or `--pdb`) ends the step, later steps don't start, the cleanup steps run and the run is saved as terminated. It ended the run at once and left outputs on ([#103](https://github.com/pragmatest-dev/testerkit/issues/103), Y299).
- With `pytest --pdb`, no test is retried in that run, and the run says so when a step has a retry. A step with a retry stopped the run with `--reruns incompatible with --pdb`, without cleanup, so outputs stayed on. A `verify` typed at the prompt is saved with the step being debugged, not as a step of its own. In a sequence, an error between two steps, as from a broken hook in `conftest.py`, no longer skips the cleanup steps ([#104](https://github.com/pragmatest-dev/testerkit/issues/104), Y300).
- A skipped vector makes `context.changed` forget the change, as an error does, so the next vector sets the value again. The next vectors could be measured at the old setting and saved with the new one ([#107](https://github.com/pragmatest-dev/testerkit/issues/107), Y303).
- **Breaking:** `kill` on a script that uses `connect()` stops it as Ctrl-C does: its `finally` runs while the instruments are connected, they are then closed, nothing after the `with` block runs and the exit code is not 0. It closed the instruments first, so the script's switch-off never reached them, and the script went on to exit 0 ([#105](https://github.com/pragmatest-dev/testerkit/issues/105), Y301).
- A run no longer hangs for ever, with its cleanup steps never run, when a step's `timeout_seconds` runs out while a result is being saved. The step is interrupted right after the saving ([#310](https://github.com/pragmatest-dev/testerkit/issues/310)).

## [0.7.4] - 2026-12-26

### Fixed

- TesterKit no longer stops a program that is not its own. A background service that died left its process number behind; once the system gave that number to another program, opening the project or `testerkit daemon stop` stopped that program. TesterKit now checks that the process is its own service for that folder. A service also stops counting a finished client whose number was reused, which kept it running. `psutil` is now a dependency, so `testerkit benchmark` always reports CPU and memory ([#276](https://github.com/pragmatest-dev/testerkit/issues/276)).

## [0.7.3] - 2026-12-25

### Security

- A file address with `..` in it (`GET /api/files`, `GET /api/runs/{run_id}/ref`), or a path in an
  older `_ref/` reference, could read a file outside TesterKit's data folder, and `GET /api/read`
  could read from a folder beside the project whose name starts with the project's. Such an address
  now reads as not found (`/api/read`: refused).
- `GET /api/read`, `GET /api/validate`, `POST /api/save` and `POST /api/new` work only on the project
  the server was started in. `project` can be left out, and naming another folder is refused (422);
  before, any folder on the machine could be named. MCP still takes `project`. A definition saved
  with a path in its id (`../x`) is refused too. `testerkit serve` listens only on this machine
  unless you give `--host`, whose help now says what that opens up.

## [0.7.2] - 2026-12-19

### Fixed

- A test whose `subtests` fail is recorded as failed (or errored). Before, a plain `assert` or
  any other error inside `with subtests.test(...)` failed the test in pytest but its step and
  run were recorded as `passed` or `done`; only a failing `verify` was recorded correctly. In a
  `vectors` loop the failure is recorded on the vector that was running. An operator Stop at a
  prompt inside a subtest now ends the run.

## [0.7.1] - 2026-12-19

### Added

- The runs index fingerprint now also covers the SQL that computes index values and a
  `DERIVATION_VERSION`, so a change to how a value is computed builds a new index from the run
  files; a golden-corpus test fails if rows change without the fingerprint changing. Every new
  runs index also records a `derivation_fingerprint` (a hash of just those value-deciding parts) in
  its `_index_meta`, so a later release can tell whether an old index holds the values a new build
  would compute.
- Refused runs are visible and recoverable. The Results page banner names four reasons (older
  format, newer format, damaged, not added) with a plain sentence and next step each, a **Show
  runs** link expands a table (serial, project, hostname, started, reason), and **Try adding
  again** re-reads the refused files. `testerkit runs --refused` lists them with the real cause
  and `testerkit runs add-again` tries them again; the same two actions are
  `GET /api/runs/refused`, `POST /api/runs/refused/try-adding-again` and the `refused` and
  `try_adding_again` actions of `testerkit_runs`. Trying again only re-reads files; it never
  deletes one.
- The events index is smaller: new indexes store the event payload zstd-compressed in DuckDB's
  newer storage format, keep only the primary key (the 12 secondary indexes are gone), and answer
  open questions from a small table kept up at write time. Event reads return the same results;
  existing benches build one fresh events index on the next start (6.9 to 1.28 GiB on a 5M-event
  corpus).

- `testerkit data prune` now removes the pruned sessions from the event index too (their events
  and open/ended records), keeping sessions whose events are not yet uploaded, then rebuilds the
  index file so the disk space is returned. The events data process restarts for the rebuild.

- `testerkit data prune --store runs` (and `all`) now prunes runs in both run folders
  (`runs/runs/<date>` and `runs/<date>`) and removes the pruned runs from the runs index; before,
  it could not reach the runs pytest records and left pruned runs listed. A bench that never
  uploads prunes by age. A bench that uploads deletes a run older than the cutoff only when the
  uploader's list of sent runs holds its id and content hash (no date folder is assumed finished),
  prints how many it kept and why, and never deletes runs not on the list, runs the server set aside,
  runs saved through the Python client, or damaged run files.
  A bench that never uploads prunes by age but keeps damaged run files too.
  Runs are pruned last, so a `--store all` prune keeps the files and channel data of runs that are
  still stored.

### Fixed

- Sequences run on pytest 9.1 and 9.2. pytest now collects the test files a sequence's steps
  name, and each step runs under the module (and class) pytest collected, so fixtures in a
  `conftest.py` of any folder, in the module and in the class reach the step the way they do in
  a plain run. Before, a step whose fixture came from a subfolder `conftest.py` stopped on
  pytest 9.1 and later with "argument ... is not a fixture and gets no value", and on 9.2 a swept
  step printed an extra line per vector and the progress percentage did not advance. Step names
  and ids (`sequences/x.yaml::step[k=v]`), run order, `-k` and recorded data are unchanged. A
  step's `roles:` re-point uses pytest's `register_fixture` on 9.1 and later.
- A prompt at the terminal no longer drives pytest's private capture manager: it puts the
  process's own stdin, stdout and stderr back for its duration. A test file that fails to
  import is reported under its own path in a sequence run (before, under the sequence file).

- TesterKit no longer depends on most of pytest's private parts, so a pytest release is less
  likely to break it. Where pytest offers no public way, a run now stops with the one line to add
  to `pyproject.toml`, or pytest reports the mistake later, instead of crashing. `testerkit init`
  writes that line (`enable_assertion_pass_hook = true`) into new projects.
- With two questions open at one terminal, an answer typed to the second could be thrown away
  until it timed out, when the first was answered elsewhere just as the second appeared. On
  Python 3.11 and 3.12 a second question could also take up to 13 s to appear.
- When the instrument server stops just as a site finishes, it opens every switch route still
  closed before it returns. Before, it could return while a route was still being opened.
- The MCP server starts with FastMCP 4. Before, `testerkit mcp serve` failed on import.
- TesterKit can be imported with `filelock` 4.5 and newer. A fresh install of 0.7.0 picks that
  version up and fails on `import testerkit`, the `testerkit` command and `pytest`, because it used
  a private `filelock` module that no longer exists.
- A TDMS stream's "file ended" event has its file size again with newer npTDMS versions, which
  hold writes back until the file is closed.
- When `testerkit data prune` removes the stored copy of a run, a good second copy of that run
  (refused as a duplicate) is now added at once, whether or not a runs data process is running.
- A damaged derived index is no longer taken for a lock conflict because its folder name
  contains "lock" (for example `clock`): only DuckDB's own lock messages, Linux and Windows,
  count, with the path ignored.
- The catch-up scan finds deleted run files on Windows (stored paths use a backslash there).
  Not run on Windows.
- Files pruning no longer reads a leftover `*.tmp.parquet` file.
- `testerkit data promote` and `data import` copy to a temporary name and rename it into place,
  so a stopped copy never leaves a half-written file under its final name. A file already in the
  destination counts as "already there" only when its size and hash match; otherwise it is left
  alone, reported, and promote no longer suggests deleting the project folder.
- Re-running `data promote` after it failed partway (for example while dropping the indexes) now
  finishes: it re-indexes and removes `data_dir` from `testerkit.yaml` instead of stopping at
  "Nothing to promote".
- `data promote` names the leftover project folder instead of printing an `rm -rf` command, and
  quotes the folder in its `data import` hint. It says the project switched to the global store
  only when it removed `data_dir`, and mentions starter runs only when there were some.
- `testerkit data prune --store runs` treats a bench as uploading as soon as any uploader file
  exists (the cursor of any store, the watermarks or the set-aside log), so runs waiting for a
  first upload that has not finished are no longer deleted by age.
- The forwarder keeps a run's or file's entry in its sent lists until that date folder is gone from
  the bench (before, until it was older than its scan window), and saves the lists once per pass,
  also when a pass fails part-way. `testerkit data import` and `testerkit data promote` make the
  destination's next forward pass check every date folder of all four stores, also when a forward
  pass is running during the copy, and send only what its lists do not hold. `data import` no
  longer copies the source bench's upload records. After changing servers, run
  `testerkit forward --once --no-cursor` and let it finish before pruning.
- `testerkit data prune --store channels` (and `all`) no longer deletes channel data that stored
  runs use: it reads the channel links from the run files in both run folders instead of asking
  the runs index, which is empty while it builds and has no row for a run it refused, and it
  matches channel names with spaces or other quoted characters. Like files pruning, it deletes
  nothing and names the file when a run file cannot be read. Files and channels pruning share one
  read of the run files.
- `testerkit data prune` now tells the events and runs indexes what it removed even when a later
  deletion fails, and every prune also drops index rows for files that are no longer on disk, so a
  prune that was killed is repaired by the next one. Sessions that still have an event file keep
  their rows; nothing is dropped when the store folder is missing or unreadable.
- A client that needs a data daemon while `data prune` rebuilds a large events index now waits
  for the rebuild (saying so once, up to 30 minutes) instead of failing after 10 seconds.
- `testerkit data prune --store runs` on a bench that never uploads no longer deletes damaged run
  files; they are kept and listed as "damaged, cannot be read".
- A second copy of a run in the same batch is no longer refused before the first copy has been
  stored: if the first fails, the second is stored. A copy refused as a duplicate is tried again
  when the stored copy's file is removed, and the message no longer says trying again will not
  help.
- A lock conflict on a derived index file (for example `testerkit data index list` open while
  a data process starts) is no longer treated as a damaged index: it waits briefly, then reports
  the lock error. The index file is never deleted for that reason.
- A run file that could not be recorded as refused (disk full) no longer leaves the run stuck
  and the runs process from idling out; the write is retried on the same schedule.
- `testerkit data prune` now also removes the open-dialog entries of pruned event sessions, and
  works in a data folder whose path contains an apostrophe.
- A failed index statement while adding a run is reported with its real cause instead of
  "Current transaction is aborted".
- `testerkit data prune` could delete files that a stored run still refers to; it now keeps
  them. Links held inside a run's outputs were not being found, and runs in
  `runs/runs/<date>` were not read, so `data promote` also carried data that only skipped
  starter runs reference. If any run file cannot be read, files pruning now deletes nothing and
  names that run, because the files it uses are unknown.
- In 0.7.0, runs recorded by pytest could be missing from Results after the runs index was
  rebuilt. The run files were never affected; this version lists them again. The runs scan now
  reads both `runs/<date>` and `runs/runs/<date>`.
- Ppk and trend count every reading: two identical readings of one measurement in a step are no
  longer merged into one in the measurements views, stored or live.
- A full runs-index rebuild is about 4x faster (10,000 runs: 123 s to 30 s). Each run file's footer
  is read once per batch, the batch is read into memory once for all tables, ingest records are
  written in one statement per batch, and batches are 500 files. The index it builds is identical.
- DuckDB is now 2.0.1 (`duckdb>=2.0.1`), which fixes silent event-index row loss after a crash
  (DuckDB #26106). The indexes rebuild once on first start. An older TesterKit cannot open
  indexes written by this version and builds its own. The fingerprints of the measurements_run_summary,
  measurements_day_summary and input_sets_catalog read models change (results identical).
- A run file the index cannot add is now recorded with its real cause and which run it is,
  instead of every such file reading "Current transaction is aborted". A file written by a newer
  TesterKit is listed (as "newer format") rather than left uncounted, and no longer risks being
  stored half-way. A run that fails to store right after a test is recorded at once, not at the
  next daemon start. Deleting a refused run file clears it from the notice.
- A run file whose run id is already stored from a different file is refused as "not added"
  (naming the file that holds it) instead of silently merging into that run and double-counting
  its measurements. Benches already hit get correct counts when this release rebuilds the runs
  index on first start.
- A run file that is briefly unreadable (in use, access denied, network or cloud-sync error) is
  retried about ten times over a minute before it is listed as "not added" with the system error,
  and a "not added" run whose cause was temporary is tried again when the runs data process
  starts (first after 5 minutes, then doubling to a 1-day cap, for up to 15 tries).
- A run file whose rows are damaged is listed as "damaged", not "not added", and a failure
  writing the index itself (disk full) is no longer blamed on the run file. A run whose file is
  briefly unreadable stays visible as live until it is added. `testerkit data index build` prints
  the same one-sentence-per-reason notice as `testerkit runs`. `testerkit runs --refused` rejects
  `--limit`, `--since` and `--until`, and `testerkit runs --data-dir X add-again` uses X.
- The runs index now records a refused run's identity (run id, start time, serial, project,
  station) at refusal, so this release rebuilds the runs index once.
- **Breaking:** `testerkit data index build --rebuild` now requires `--store
  runs|events|channels|files|all` to say which current index to discard; without it the command
  lists the choices with the number of files each would rebuild from.
- **Breaking:** `testerkit data prune` now requires `--store` (`channels`, `files`, `events`,
  `runs`, repeatable, or `all`); it used to default to channels, files and events, and its option
  was called `--type`.
- `testerkit data index list`, `build`, `rm` and `prune`, the older-index hint after `testerkit
  setup`, and `testerkit data reindex` now cover all four indexes (runs, events, channels, files),
  with output labelled by store. Same rules for each: explicit command only, the current version
  is never removed, `prune` keeps anything seen in the last 30 days, and nothing is removed
  automatically.
- One `--store runs|events|channels|files|all` option (repeatable) on `data reindex`, `data index
  list`, `data index build`, `data index prune` and `data prune`. Left out, a command acts on all
  four stores, except `data prune` and `data index build --rebuild`, where it is required. Plain
  `testerkit data index build` now builds all four indexes (it did runs and events and ignored
  `--store`). `data import`, `data promote` and `data index rm` take no `--store`.
- **Breaking:** `testerkit data promote` carries all of the project's data in all four stores
  (runs, events, channels, files); `--with-events` is removed because events are always carried.
  It still skips starter runs and the channel, file and event data only they reference, and it now
  also carries data no run references and the runs saved through the Python client (`runs/<date>`),
  which it used to leave out. A run this version cannot read (an older or newer data format, or a
  damaged file) stays in the project folder with the data only it uses; promote prints how many
  and why, a damaged file no longer stops it, and it no longer suggests deleting the folder while
  any remain. Its closing message names the folder and says that once a TesterKit version can read
  those runs, `testerkit data import <folder>` brings them in along with the starter runs. The
  global store's indexes rebuild after the copy, as after `data import`. Promote runs once: its
  help no longer says it can be re-run, because `data_dir` is gone from `testerkit.yaml` after the
  first run.

- `/uuts` pages its rows (newest-tested first, 50 a page, like Results) instead of loading
  every UUT ever seen, so it opens fast on a long history.
- `/explore` opens faster on a long history: its Phase list now comes from the runs (the
  same list as the Results filter) instead of grouping every measurement ever recorded
  (about 650 ms → 100 ms at 100,000 runs).
- Metrics and every live-overlay read no longer scan the whole history to hide a run that is both
  in flight and already stored, so those reads stay flat as runs accumulate. A run's rows now
  also land in one transaction on the single-file and fallback ingest paths.
- A run that was stored but never announced as materialized (the runs daemon was killed in
  between) is now announced when it is re-dispatched, so it stops being replayed and having
  its parquet rewritten every time the daemon attaches.

## [0.7.0] - 2026-12-11

### Added

- `testerkit_project` MCP actions `new` (copy a shipped generic instrument definition to
  `instruments/<id>.yaml`), `validate` (what `testerkit validate --json` returns) and
  `read path="docs:<page>"` (what `testerkit docs show` prints) (Y218 (150), (153)).
- `testerkit_project` `save` takes `type="profile"` (Y218 (157)); `new` and `validate` have HTTP
  routes, `POST /api/new/{entity_type}` and `GET /api/validate`. `validate` takes the project root
  explicitly and no longer changes the working directory; `testerkit validate --json` and the
  action share one function.
- A multi-site run at a terminal (Y218 (148), (149)): the parent redraws one live row per site
  (name, a mark per finished test, done/total, failed count; built with Rich, now a dependency)
  and asks each site's operator question at its keyboard, labelled `[left] ...`, one at a time,
  oldest first. Workers get no stdin there. Piped or logged output keeps the `[site:N]` lines.
- A docs drift test (Y218 (135)-(138)): `tests/test_docs_accuracy.py` reads the user-facing docs
  with Sybil and checks every YAML example through the product's own loaders (the first-line
  comment names its file; `(under key:)` marks an excerpt, merged onto a valid file of the kind and
  loaded with zero errors, so a stale key or a repeated key in any example fails; `(invalid)` marks
  a deliberately wrong one that must be rejected, with the error text in the `text` fence right
  after it matching the real one), that Python examples parse and their `testerkit` imports resolve, that every fence has
  a one-word info string (the in-app viewer shows any other block as plain text), that
  no name removed since v0.6.0 appears in docs, skills or agent briefs, and that every relative
  link, anchor and cited repo path exists. The three `yaml invalid` fences use the new convention.
  `tests/docs_known_drift.toml` lists the examples that still need a rewrite (keyed by page:line
  and check) and may only shrink; a pre-commit hook runs the test on docs-only commits. The
  viewer's heading ids equal `github-slugger`'s for every heading (a code span keeps its `<id>`
  text; `②`, `²` and `½` are dropped), pinned against fixtures from the real pipeline.
- A stream is its producer plus its signal (Y218 (104)): in a multi-site launch the site (its name,
  else its index) is part of a stream's identity, so sites that write the same name and wiring in
  one session are separate streams, each counting its own `sample_offset` from 0, where before the
  second site's samples were dropped as duplicates. The site is one more input to the 8-hex wiring
  tag, empty outside multi-site launches, so every other stream keeps its tag, file name and link.
  Links, filters and `ChannelDescriptor` / `ChannelStarted` / `ChannelEnded` gain an optional
  `site` (`?site=` on `/api/channels` and the channel detail page, `site=` on `channels.query` and
  `testerkit_channels`); the registry gains a `site` column, so the channels index rebuilds. The
  live page's Channels tab shows one row per site and stream.
- Operator prompts travel on the event log (Y218 (107)): a run asks by emitting `DialogOpened`
  (now with `choices`, `input_type` and `agent_answers_allowed`, flushed at once), and any process
  that shares the project can answer by emitting the new `DialogAnswerOffered` (dialog id, answer,
  `answered_by` of `operator` or `agent`). The asking run is the only judge: it takes the first
  valid offer and records `DialogResponded` as before; an offer that does not fit the question,
  and an agent's own answer where the run does not allow one (Y218 (86): development phase or mock
  instruments only), stay unmatched and the question stays open. Every open question of the
  project is visible to every answerer (optionally narrowed by run or session): the operator UI,
  the `testerkit_dialogs` MCP tool (`list`, `get`, `respond`), the `/api/dialogs` routes, the new
  `testerkit dialogs list` and `testerkit dialogs answer` commands, and the run's own terminal,
  where the keyboard and offers race and the first wins. A question closes on its
  `DialogResponded` (flushed at once, so it closes while the run is still going), its run's
  `RunEnded` or its session's `SessionEnded`. An agent's own accepted answer is recorded with
  `source_method` `agent` and `response_type` `agent_answered`. A prompt's `timeout_seconds` now
  also ends a terminal prompt. Every run publishes its question and waits, however it was started
  (Y218 (112)); a run with no keyboard prints one line naming the question and
  `testerkit dialogs answer <id> ...`; pytest's output capture is handed back around a prompt (as its
  own `pdb` does), so the question shows and the keyboard is read at a plain `pytest`, without `-s`.
  The keyboard is read by a background thread into a queue (Y218 (114)), only while a prompt is
  open, so a test's own `input()` or `pdb` keeps its lines; every wait is bounded, so Ctrl-C works
  at a prompt on Windows too. Lines already typed when a prompt appears (a barcode scanner, a
  paste) are kept for a text, number or choice prompt, but a confirm discards them so a stray
  Enter cannot confirm a prompt nobody saw (Y218 (119)). From the moment another answerer (the
  UI, MCP, HTTP or the CLI) takes a question, everything typed at the keyboard is discarded until
  the next prompt appears, and the terminal says the question was answered elsewhere and the
  typing was discarded; a question the keyboard answered itself still carries typed-ahead lines to
  the next prompt (Y218 (125)). On Windows (where the keyboard is read one line at a time) the
  line in flight when a prompt closes can still be taken by the test's own `input()` or debugger,
  or kept for the next prompt. Ctrl-D at a prompt that offers can still be answered by an offer, and at a terminal
  the next prompt reads the keyboard again. An
  answer that does not fit the question is refused up front with one error over HTTP (422), MCP and
  the CLI.
- Under `CI` (the standard environment variable, truthy) a prompt with no `timeout_seconds` and no
  `TESTERKIT_AUTO_CONFIRM` stand-in stops the whole run the way a prompt timeout does, wherever it
  is asked (Y218 (120), (121)): at session start (the built-in identity prompts and the fixture
  choice) the run ends before any test, and inside a test or a fixture's setup or teardown the step
  is `terminated`, no later test runs, nothing is retried, and the run's message names `TESTERKIT_AUTO_CONFIRM`. Set the switch,
  pass the identity flags and `--fixture`, or give the prompt a `timeout_seconds`. Every other run
  (an agent's shell, an IDE, a station, a launch) still publishes and waits.
- `testerkit_run_status` and `GET /api/runs/{run_id}/status` answer for any run in the project
  (Y218 (115)), however it was started (the operator UI, MCP, HTTP, a terminal, an agent's own shell,
  CI), read from the event log. The object mirrors the runs table (Y218 (118)): `outcome` (the run's
  outcome; empty while it runs), `message`, `started_at`, `ended_at`, with `progress_pct` and
  `current_step`; `status` is only `pending`, `running` or `ended`, derived from them, so a failing
  unit (ended, outcome `failed`) is no longer mixed with a run that could not finish (ended,
  outcome `errored`). A run whose process died without recording its end reads `ended` with outcome
  `aborted` (the outcome the runs daemon's orphan sweep records for it, within about half a
  minute) instead of `running` forever; a launched process's exit code never decides a run's
  outcome (Y218 (123)): once the run recorded anything, its own record is the answer. A launch
  that ended before any run started (a usage error, no tests collected) reads `ended` with no
  outcome and a message such as "launch ended before a run started: pytest exit 4 (usage
  error)". `testerkit_run_status`
  takes `project`; without it, over HTTP and MCP, the project the server was started in. A launcher
  record for a run that has not written its first event still answers.
- `DialogOpened` gains an optional `suggestions` (Y218 (113)): the recent values for an input prompt.
  The operator UI shows them as its editable dropdown again; `testerkit dialogs list` and the
  `testerkit_dialogs` tool list them for an agent to offer.
- `LaunchRequest` (HTTP `POST /api/runs`, MCP `testerkit_run`, the launch form) takes `inputs`, a
  name-to-value map for the project's `required_inputs:`; each is the value of that input's
  `--<name>` flag, a value given is not asked, and a name the project does not declare is
  refused before the run starts.
- The channel detail page keeps its live tail on whatever the number of streams (Y218 (98)): each
  live point goes to its own stream's series by the live batch's `wiring` tag, a stream that
  appears mid-session gets a new series, and a page narrowed to one wiring tails only that
  wiring. `ChannelSample` carries that `wiring` tag.

- `channels.write`, `channels.write_many`, `channels.stream`, `Context.stream` (and the `stream`
  fixture and `testerkit.stream`) take keyword-only `instrument_role`, `instrument_channel` and
  `uut_pin`, with the meaning they have on `channels.declare`. The stream written is the name plus
  these values, with no default taken from a `declare`: a wired `declare` followed by a write with
  the same keywords is one stream with its unit and data.

### Changed

- A multi-site pytest run's final line counts sites, for example `2 sites: 2 passed`. In a
  terminal, a failed site's failure details print after the live rows, and answered questions
  stay in the scrollback.
- `unused_params` counts a param referenced by a sequence limit or by `auto_answers` as used
  (shipped in 5417529f).
- The datasheet-to-test workflow is one text, the `testerkit-datasheets` skill's
  `test-pipeline.md`; the MCP `datasheet-to-test` prompt returns that file. It climbs the
  examples' ladder (one test, sequence, part spec, station and instruments, profiles), uses MCP
  calls throughout, picks an existing project first, and saves every instrument definition flat
  (`instruments/<id>.yaml`, quick entry's id stays `{manufacturer}_{model}`) (Y218 (145), (146),
  (150), (155), (156)).
- Heading ids are GitHub's everywhere (Y218 (137)): the in-app docs viewer produces the ids
  GitHub and pragmatest.com produce (lowercase, punctuation dropped, spaces to hyphens, repeats
  numbered `-1`, `-2`), the reference generator no longer writes `{#id}` anchors, and the links
  between pages use the new ids. Anchor URLs of the reference pages change (`#model-limit` is now
  `#limit`; `#cli-show` is now `#testerkit-show`).
- Review fixes (batch 18): the terminal re-show of a still-open question drains the terminal before
  it stops discarding; the launch stream's cap message says what to do next; after the cap the
  live page header follows the sites table until every site has ended; the instrument toggle also
  survives a `testerkit.yaml` that does not load; `.claude/agents/audit-*` pin a model.
- Terminal prompts: one lock order in the keyboard reader (a second prompt opening could deadlock with the reader thread or a question taken elsewhere). The launch stream waits for a run's record to end for the runs daemon's configured orphan timeout plus a minute (measured by the clock, query time included), and the live page then shows the run as still running with the stated message rather than as an error. Pages that follow the event log degrade (no live updates) when the log's cursor cannot be read, instead of failing. The prompt bell keeps saying prompts are unavailable while a retry runs on a broken project.
- The prompt bell (`testerkit serve`) starts from ONE open-questions query against the events
  index (a `dialog.opened` with no `dialog.responded` whose run and session have not ended; Y218
  (130)), then follows only the events that arrive after it: it no longer replays the project's
  whole history of dialog, run-end and session-end events into the server, and what it holds
  follows the open questions, not the project's age. `GET /api/dialogs`, `testerkit_dialogs` and
  `testerkit dialogs` read the same single query (`EventStore.open_dialog_events`). The server
  opens the subscription in the background, so a page build never waits on the events daemon;
  the bell shows no questions for the moment it takes.
- A multi-site launch id reports its site runs rolled up (Y218 (131)): `running` while any
  site's run runs, `ended` once all have, the most severe site outcome, and a short per-site
  `message` such as `3 sites: 2 passed, 1 failed`, from the stored site runs of the launch's
  session. It applies to `/api/active`, `GET /api/runs/{id}/status`, `testerkit_run_status`, the
  launch stream and the live page, and never reads "launch ended before a run started" when
  site runs exist. The launch stream sends `complete` only when the run has ended (a launch
  whose process died before the run recorded its end keeps reporting progress until the runs
  daemon's sweep ends it). `/api/active` asks the event log only about runs not yet ended, keeps
  the 50 most recent ended launches, and answers from what the launcher knows for a run whose
  record cannot be read.
- When another answerer takes one of several questions open at one terminal, the terminal prints
  the notice and shows a question still open again (`Still waiting: ...`); typing is discarded
  until that re-show (Y218 (132)). A `UnansweredInCIError` is built with the field `prompt`
  (keyword-only `field`, `problem`, `fix`; the prompt's message is in `problem`), and pytest's
  "Interrupted:" line for a run a prompt stopped gives the prompt's own reason (an operator
  Stop, a timeout, or a CI prompt nobody can answer).
- (breaking) The live runs wire version (`POST /ingest/live/runs/{run_id}`) goes from 1 to 2:
  its document columns changed since v0.6.0, so a v0.6.x bench and a 0.7 server (or the reverse)
  must be upgraded together (Y218 (133)). On the server's `422 unsupported live wire version N`
  the forwarder stops retrying that route (runs, events, channels and files alike), logs ONE
  error naming the wire version it speaks (and the version the server accepts, when its
  rejection names it: `unsupported live wire version 2; this server accepts 1`, Y218 (139)) and
  that the older side must be upgraded, keeps what it has queued, and asks again every 5 minutes, resuming once the versions match. The Python surface
  `testerkit.data.live_channels.Key` is replaced by `StreamId`.
- Review fixes (batch 16): a page's live subscriptions end when its client is deleted, not on a
  websocket drop it reconnects from; the header bell reads "Connecting to prompts..." (or the
  last failure) rather than "No dialogs waiting" while it does not know; the launch stream
  stops waiting after five minutes for a run record that never ends; a run's `ended_at` is its
  latest end event and `started_at` its earliest start by their own clocks, not by arrival; a
  store failure no longer reports a launch as "ended before a run started"; a subscription with
  `replay="none"` fails (rather than streaming the whole log) when its cursor cannot be read. A
  keyboard answer racing another answerer's offer inside about a millisecond may lose
  typed-ahead lines, never record a wrong answer (documented, Y218 (140)).
- A `channel://` link to a sample written before wiring that matches several streams reports
  "this link predates wiring and matches N streams", where N counts the streams of the name (not the
  rows at the offset), and the artifact viewer offers the whole channel's link; the ref endpoint
  marks it (`"kind": "link_notice"`). A row that read one name at several pins of a site links that
  site's streams only. A fixture site's stream is named by `site_label`: its name, else its
  index; renaming a site starts a new stream. `window` history rows carry their own stream's site.
- The data folder is settled from the project's `testerkit.yaml` `data_dir:` alone, for every
  reader: the operator UI pages, the MCP tools, the CLI daemon commands, the reports and the pytest
  plugin all resolve it the same way, so a broken profile or station never moves it to the global
  folder, and a `testerkit.yaml` that does not load is an error, not a silent fallback. With no
  project found, or one that names no `data_dir:`, the global per-user folder still applies. When
  the project cannot be read the header bell says "Prompts unavailable: <error>" and tries again
  after a short pause, so a file fixed while the server runs recovers without a restart. A `testerkit.yaml` that does not load is one error
  shape everywhere: the CLI prints it and exits 1, an MCP tool or HTTP route answers the 422
  problem, and a page shows the error card naming the file, the problem and the fix (the live
  updates of an open page are skipped with a log line). `server.url`, `files.backend`, the
  `session:` options, `default_station` and retention ownership are read from `testerkit.yaml`
  alone too, so a broken profile no longer silently sends artifacts to the local folder.
  `GET /api/runs/{run_id}/status`, `testerkit_run_status` and every other MCP tool read the same
  folder (a `testerkit.yaml` that does not load answers a 422 problem).
- A dialog of an unnamed site in a multi-site launch is titled with its index ("Site 1"), as a
  named one is with its name. A choice question with no choices is refused up front with a clear
  message. `testerkit dialogs list`, `GET /api/dialogs` and `testerkit_dialogs` check the end of each
  waiting question's run and session with one narrow read each, whatever the project's history.
- (breaking) A run's status is now `pending`, `running` or `ended` with an `outcome`, `message`,
  `started_at` and `ended_at` (it was `completed` or `failed`, which mixed a failing unit with a
  broken run): `GET /api/runs/{run_id}/status`, `testerkit_run_status` (Y218 (118)), and the same
  vocabulary for `GET /api/active`, the live page's launch stream and `TestRunner.list_active()`
  (`ActiveRun`, Y218 (122)): each entry carries `status`, `outcome`, `message`, `started_at`,
  `ended_at`, `progress_pct`, `current_step`, `uut_serial_number` and `station_definition`, and the
  stream's `complete` event carries `status` `ended` with the run's own `outcome` and `message`
  (Y218 (123)). A run whose process died reads `aborted` (the runs daemon's orphan sweep records
  it); read `outcome` and `message`.
- Workers of a launched multi-site run carry the launch session (Y218 (84), (97)): the orchestrator
  takes its session id from `_TESTERKIT_SESSION_ID`, so the live page shows each site's question
  (also one asked before its run exists), and **Answer** opens that site's question. (A fix: a
  launched run's workers were refused the launch session before.)
- Live page and saves, review fixes of the launch page (Y218 (97)): `/live/<id>?site=<name>` opens
  (the Site filter is set from the link, and hidden with the Site column when the launch has one
  site); the Channels and Streams rows relabel their Site when it becomes known; the sites table
  counts a retried step once and a step skipped before it ran as done, and shows the Run link on
  the run's own id; the per-site results links appear for a launch opened from a run id once every
  site's run has ended. The in-place save of a station or fixture (CLI) follows the same rules as
  the UI save: a removal of something the base holds is written `null` (an emptied `connections` or
  `instruments` map one `null` per entry), and one the base does not hold is deleted; saving a file
  whose `base:` names no definition is refused. A call whose steps were all skipped carries no
  message even when its first step was narrowed out at collection.
- The HTTP prompt queue is removed: the MCP server no longer opens a dialog port, `TESTERKIT_API_URL`
  is gone, and `POST /api/dialogs`, `GET /api/dialogs/{id}/wait` and the launch-session queue
  matching with it. A launched run no longer reads its launcher's standard input.
- Live-stream fixes (Y218 (106)): `channels.latest` keeps the newest batch of each stream, where
  it kept one per name, so a name written through two wirings or sites no longer hides one;
  `latest`, `live` and `window` take `site=` and the wiring keywords (`instrument_role`,
  `instrument_channel`, `uut_pin`) and narrow like `query`; live rows carry a `site` column; and a
  single-process run that selects a site with `--site` records the site on its streams.
- The live page of a launch (`/live/<launch id>`) follows the launch's session, so it shows every site:
  a sites table leads the page (site, UUT serial, status, current step, the question the site waits
  on with an Answer button, a link to its run), the Events, Channels and Streams tabs cover every
  site with a Site column and a Site filter (kept in the URL), and "View Full Results" is one link per
  site's run. A run id of one site opens its launch's page.
- A call that is not skipped itself but whose steps are all skipped records its call row SKIPPED with no
  message (each step keeps its own reason), not a never-ran row.
- Saving a station, part, fixture or instrument definition built on `base:` writes only that file's own
  values, through one sparse save: saving after a load copies nothing inherited into the file, an
  inherited entry the save removes is written `name: null` in every keyed map (a fixture's
  `connections` too, not only a station's `instruments`), and a cleared inherited key is kept as
  `key: null` and reads back as cleared. The fixture edit page and the designer no longer freeze
  inherited values into the child fixture.
- The instrument edit page (`/instruments/<type>/edit`) and its Edit button are removed until the editor
  release: it edited fields the definition lacks and its save rebuilt the definition from seven
  fields. Edit instruments in their YAML; `testerkit instrument new` scaffolds one (Y218 (93), (105)).
  Creating an instrument opens its detail page.
- Definition lists are the single-fetch body (breaking). `GET /parts`, `/stations`, `/fixtures`,
  `/instruments`, the MCP list tools and `--json` of the CLI list commands return each entry as
  `GET /<kind>/{id}` does (merged values and `files`); `base`, `connection_count` and
  `characteristics_count` are gone from the rows.
- A `mocks:` entry's target role is connected and identity-checked before step 1, like the roles a
  step names.
- A role reached by name (`instruments["dmm"]`, `instrument("dmm")`) that fails to connect errors the
  step that asked and stops the run, with a message naming the role, its address and why. It is
  still a `ConfigError`. A mismatch and a connect failure are recorded as written, without a
  `ConfigError:` prefix.
- An instrument server opens the orphaned channels of a lazily served switch at its first connect,
  before it serves any request.
- A session whose steps are all skipped records a SKIPPED run and exits 0.
- A call skipped by its own `skip:` records that reason on its row.
- Skipping a step that another step requires is no longer a load error: the requiring step is
  skipped at run time (`requires 'x', which was skipped`), and the profile view and
  `testerkit validate` list those steps. A call counts as skipped when every step in it is.
- A step that states `skip: false` inside a call that is skipped is not run and is no error; the
  profile view says why.
- A run launched through the shared launcher (HTTP, the operator UI, MCP) with several sites gives
  each site its own run id, as `testerkit run` does.
- A channel read through several wirings is several streams (breaking). A stream is a channel name
  plus its wiring (`instrument_role`, `instrument_channel`, `uut_pin`): one `ChannelStarted` and one
  `ChannelEnded` per stream, one registry row per stream and session. Each stream counts its own
  `sample_offset` from 0 per session, contiguous within the stream: a sample is identified by
  `(name, instrument_role, instrument_channel, uut_pin, session, sample_offset)`.
  - A `channel://` link to one sample names the stream's whole wiring (`instrument_role`,
    `instrument_channel`, `uut_pin`, each when the stream has it) and resolves to exactly that
    sample. A sample link always lists all three fields (an empty value for a field the stream has
    none of), so an unwired link matches the unwired stream exactly; a whole-channel link stays
    short. A sample link with none of them (recorded before wiring existed) resolves to the name's
    only stream in that session; when the name has several, reading it returns "this link predates
    wiring and matches N streams" with a link to the name (Y218 (92), (103)). Sample links now
    resolve through the channels daemon client too (`ChannelClient.query` takes `sample_offset`). Checkpoint links carry the wiring too, and so do the links that name a stream without
    pinning one sample (`write_many` of several samples, a sink's `uri`, a row link at one pin): they
    now carry `instrument_role` and `instrument_channel` beside `uut_pin`. A row that read one name
    through several pins still links the name alone. The index's window dedup keys by stream.
  - A wired stream writes `{name}~{8 hex}_{session8}.arrow`; the 8 hex characters are the first of
    the SHA-256 of `instrument_role`, `instrument_channel` and `uut_pin` joined by U+001F. An
    unwired stream keeps `{name}_{session8}.arrow`. The channels index forks a new epoch and
    rebuilds from the segment files. `~` is no longer allowed in a channel name (the error is the
    one `/` and `..` give).
  - `channels.query`, `GET /api/channels/{name}` and `testerkit_channels` take `instrument_role`,
    `instrument_channel` and `uut_pin`. A value is an exact match; an empty value selects the
    streams that have none of that field. A `channel://` URI can carry the same filters, and a
    checkpoint URI carries `uut_pin=` when its stream has one.
  - A query of a name that matches several streams returns `{"channel_id", "streams": [{"instrument_role",
    "instrument_channel", "uut_pin", "data"}, ...]}`; one match keeps `{"channel_id", "data"}`. With
    `session_id`, only the streams that session wrote count. In-process, several streams come back
    merged in time order.
  - `GET /api/channels`, `GET /api/channels/_recent` and the MCP channel list return a list with one
    entry per stream (they were keyed by name); each stream's `recent` block holds that stream's own
    samples.
  - `/channels` lists one row per stream and `/channels/{name}` charts one series per stream. Labels
    read `v_sense · TP1`, `v_sense · dmm:ch1`, `v_sense · dmm`, or the bare name. A row that read a
    name at two pins links the name with no pin. A wiring filter that matches nothing, or a chart
    with no samples, shows a card that names the cause and how to clear it.
  - Every live sample batch the channels daemon fans out carries a `wiring` column (the stream's
    eight-character wiring tag, empty for an unwired stream), so `channels.window`'s history and live
    seam, the live feed's replay tracking and `testerkit forward`'s live outbox key by stream
    (session, wiring), and two wirings of one name drop no rows. `channels.live` and
    `channels.latest` still deliver every wiring of the name together. The live push request
    (`POST /ingest/live/channels`, wire version 2) carries the same `wiring` tag and `site` on
    every descriptor, chunk and gap (Y218 (124)), and `testerkit forward` keys descriptors,
    attributes and gap tracking per stream (channel, session, wiring), so two streams of one name
    are two descriptors with their own chunks and gaps. (breaking) the wire version went from 1
    to 2; the server must accept the two new fields.
- `channels.window(dur=)` is renamed `duration=` (breaking): the old keyword raises
  `window() no longer takes 'dur'; use 'duration'`.

- `testerkit grafana serve` answers from the daemons' indexes instead of reading the data files, so a
  dashboard's cost no longer grows with history. A SQL statement now reads one store (the run
  tables together, or `events`, or `channels`); a statement that joins across stores is refused with
  an error naming the tables. The Event Log dashboard's recent-sessions table drops its
  `channel_samples` column for that reason. The `--refresh-seconds` option is removed: it only
  re-read the event and channel files on a timer, and new rows now appear on the next query.
- The forwarder reads the last few days of date folders instead of the whole history each poll; the
  first pass, with no `_forward_watermarks.json`, reconciles everything once.
- Instrument definitions (phase L5). Breaking changes:
  - Definitions are looked up only in the project's `instruments/` folder. The six shipped
    `generic_*` definitions are templates, not a lookup root and not a `base:` target: copy one
    with `testerkit instrument new [NAME] --from generic_dmm` (the copy leaves `model` empty).
    `testerkit init` copies the two its starter uses. Examples 06 and 07 carry copies; example
    `06-station-catalog` is now `06-station-instruments`, and `docs/reference/catalog` and
    `docs/how-to/catalog` are `instruments`.
  - A definition's `base:` follows the one merge rule stations use: channels and attributes merge
    by name, capabilities replace whole, and every unstated key (`model`, `driver`, `datasheet`,
    `revision`, `interfaces`) is inherited.
  - A `scaffold:` key is a load error; `datasheet:` and `revision:` are optional keys. A type
    synonym (`scope`) loads as its canonical name with a warning.
  - A role's `type` may be left out when its `definition` gives one; a role with neither is an
    error everywhere a station is read or saved.
  - An identity mismatch stops the run in every test phase (it was a warning). The model of the
    role's definition and the role's `serial_number` are compared with what the instrument
    reports; the manufacturer is recorded, never compared. The mismatch closes the driver. An
    instrument that reports nothing warns. Two real roles of one definition with no
    `resource_name` or `serial_number` each are a configuration error at session start.
    `IdentityVerified` records what was expected and what the instrument reported.
  - Observers key on driver libraries: `detect_protocol` is `detect_driver_library`,
    `get_observer_class(driver_library)`, and the `observer_protocols` attribute is
    `driver_libraries`. No alias is kept.
  - Matching compares ranges in standard units and reports an operating point no band covers as
    unspecified. A run checks band coverage only when a phase's `require:` lists `bands_covered`
    (in no built-in list): then a gap stops the run before step 1 and an operating point the bands
    can't be checked against warns; match responses list those as `unchecked`. `GET /api/match` for
    all stations no longer fails; its response lists `compatible`, `partial` and `incompatible`
    stations. Ad-hoc requirement keys `range_min` / `range_max` are `low` / `high`. The MCP
    `discover` key `catalog_ref` is `definition`.
  - A limit failure names the measurement: `vout = 12.0 V fails limit 3 ≤ vout ≤ 3.6 V`.
  - New commands: `testerkit instrument list`, `show` and `new`.

- Data epoch 0.2. The runs, event envelope, event catalog, channel and file stores all move from
  schema 0.1 to 0.2. Renamed: run columns `part_id`, `station_id`, `fixture_id` to
  `part_definition`, `station_definition`, `fixture_definition` (`station_type` is gone); step
  columns `step_node_id` to `step_target`, with new `step_type` (`step_module`, `step_file`,
  `step_class` and `step_function` are gone); measurement `characteristic_id` to `characteristic`
  and `instrument_name` to `instrument_role` (`instrument_resource` is gone); instrument entries
  `name`, `id`, `resource` to `role`, `definition`, `resource_name`, with new `identity_source`,
  `cal_source` and `connected`; channel and file `resource` to `instrument_resource_name`
  (null when there is no instrument source) and channel `method` to `source_method`. The event
  payloads follow. Data written at 0.1 is refused, not migrated: runs, events, channels and files
  stamped 0.1 are skipped and do not appear in any view, `testerkit data promote` and the Grafana
  server read only 0.2 files, and the runs and events daemons log
  `Skipping unsupported (unstamped/unknown) schema in <path>` once per refused file. The 0.2
  stamp is unreleased, so the `run.started` event no longer carries `custom_metadata` under the
  same stamp, and the 0.2 golden corpus was re-frozen to match.

- Every mistake in a definition file fails with the file, the field and the fix. Phase F
  behaviour changes:
  - A key repeated at one level of a YAML file is a load error naming the file, line and key
    (`duplicate key`). Every read of a definition file goes through the same strict reader.
  - Two definition files that resolve to one id are a load error naming both paths, including a
    project definition with the id of a shipped one. To vary a shipped definition, give it a new
    file name and `base: <id>`. A definition file that fails to load is an error, not skipped.
    Examples 06 and 07 renamed their `generic_dmm` / `generic_psu` catalog files to `bench_dmm` /
    `bench_psu` with `base:` of the shipped definition.
  - Limits check their bounds: `LT` / `LE` take only `high`, `GT` / `GE` take only `low`; a
    wrong-side or missing bound is an error. `min`, `max`, `above` and `below` are not limit
    keys, and the error names the replacement.
  - Keys in one sweep layer must have equal lengths; the error names the first two keys that
    differ and both lengths.
  - A profile that contains `addopts` fails to load. Profile `runner.addopts` never took
    effect; project-wide options go in `pytest.ini` or `pyproject.toml`, per-run options on the
    command line. The report header line is `testerkit: profile=<name>`.
  - Marks under `runner.markers` are placed ahead of inline decorators, so for a single-valued
    mark such as `timeout` the config value wins.
  - When profiles exist, none is selected and `default_profile` is not set, `pytest` runs with
    no profile (it no longer errors) and the report header prints
    `testerkit: no profile (available: <names> — use --test-profile <name>)`.
  - A config error raised while pytest starts prints as a usage error (exit code 4) with the
    file, field and fix, not as an `INTERNALERROR` traceback.
  - The operator UI list pages (stations, parts, fixtures, instruments, catalog, profiles) show
    a definition file that did not load as a row with its one-line problem, and a "N with
    problems" chip (`?status=problems`). A page that needs the definition (dashboard, launch
    page, designer, edit pages, part requirements and part stations) shows an error card with
    the file, field, problem and fix instead of failing, and the launch page refuses to launch.
  - The HTTP list routes and MCP list tools for stations, parts and instrument assets return
    `{<kind>: [...], problems: [...]}` (no `count`). The detail route of a definition that did
    not load answers 422 `application/problem+json` with `type: definition-not-loaded`; the MCP
    match tool returns that problem object.
  - Limits from a marker, sidecar or profile keep their `comparator`; before, every config limit
    was judged as `GELE`. Config `retry`, `connections` and `characteristics` beat the decorators
    in the code, as config limits already did.
  - Every profile file is checked when the project loads, selected or not: `addopts`, an
    `extends` cycle, an unknown parent, a name that is also declared inline in `testerkit.yaml`.
  - `pytest-rerunfailures` is a runtime dependency, so `retry:` and `testerkit_retry` retry for
    anyone who installs TesterKit.
  - `usefixtures` in a profile's or sidecar's `runner.markers` is a load error; pytest picks a
    test's fixtures before config marks apply. Put `@pytest.mark.usefixtures(...)` on the test,
    or use an autouse fixture in `conftest.py`.
  - A schema error in `testerkit.yaml` or a profile file is a load error naming the file and
    field, and `pytest` exits with code 4; it was ignored before. A limit error raised while a
    file loads is a config error too, and a broken sibling file no longer breaks the load of a
    valid one. A broken station file found while pytest starts is an error, not skipped.
  - The Profiles page and `/profiles/<name>` show a profile with `addopts`, a cycle, an unknown
    parent or config `usefixtures` as a problem, and `flatten_profile_chain` raises the same
    error text.
  - `testerkit validate` in a project also reports one id in two files and a project file
    shadowing a shipped definition, each with file and fix.
  - MCP `get` for a station, fixture, part or catalog entry returns the problem object the HTTP
    route answers with (422) when the definition did not load, and `GET /api/instruments/types`
    answers 200 with `problems` like the other list routes.
  - A part file listed twice by id is an error on every page that uses parts (launch, designer,
    edit and fixture pages), not silently the first file. A problem row on a list page starts its
    Problem cell with the file's project-relative path.

- `/metrics` daily, weekly and monthly buckets and its Since / Until (and the Pareto by Part and
  by Step bounds) follow station days. Before, the buckets were the date in the runs daemon's
  own operating-system time zone while the pickers sent a UTC date, so the two disagreed.
  Assets reads its dates as UTC dates. The Yield trend axis and the Retest and Time loss
  Period column and axis now show the same day label as the Measurements page, such as
  `Day (station time, America/Los_Angeles)` or `UTC day`.

- The Measurements page (`/explore`) is rebuilt around input-set cells. It draws one measurement
  across runs as one summary cell per input set (min-max bar, mean ± standard deviation box, mean
  tick, failure count, limits), with four presets (Conditions, Multi-vari, Trend, Stations),
  Group by station, part, outcome or phase, panels by an input with a shared Y range, a
  worst-first table with a margin column, a "narrow by" prompt, a drill-down from a cell to its
  trend by day, a day's raw values and the run, a "development hidden" chip, and an "Include
  retried attempts" switch. It reads through `MeasurementsQuery` and replaces the old raw-row
  scatter, line, bar and histogram chart, so the raw-row Y/X/Chart/Bins/Limit controls and their
  URL parameters are gone; the facet filters are replaced by Measurement, Part, Station, Phase,
  Since, Until, Outcome and a Conditions picker. See `docs/reference/operator-ui/measurements.md`.

- `testerkit.ui.subscribe` takes a `replay=` argument (default `"matching"`, as before; `"none"`
  delivers only events that arrive after subscribing). `testerkit.ui.data_table`'s `on_row_click`
  accepts any `Callable[[dict], Any]`, and a click in the row-selection cell of a table with
  selection on now ticks the row without firing `on_row_click`.

- Recording and sequence changes at data epoch 0.2 (unreleased, so no migration):
  - Run, step and vector rows carry a message (`run_message`, `step_message`,
    `vector_message`): why the record ended as it did (a skip reason, `fail("why")` or assertion
    text, `ExcType: message`, a prompt cancel's text, `not started: <why>`). A failure judged by
    limits has none. `testerkit runs` and the results page show a notice, "N run files ... not
    shown ... still on disk", for files written at data format 0.1.
  - The plan holds one entry per step, with its sweep definitions and `step_type`. Steps that
    never started, steps narrowed away by `-k` or a test path, and unrun sweep vectors are derived
    as records with a message; a test path selects into calls. A swept step's row carries the
    `step_target` without its `[variant]` id.
  - The run row carries `inputs` and `outputs` (the top sequence's params, and values written
    with `level="run"`); a call step's `params:` are inputs on its group row. Every recorded
    input and output carries `source_method` (`code`, `operator`, `stand_in`). Parquet files no
    longer carry file-level `custom_metadata`.
  - One `context` fixture serves every level; `configure` and `observe` take `level="run"` and
    `source_method=`. The `run_context` fixture and `harness.run_context` are gone, and a
    `prompt:` step takes `level: run`.
  - The auto-answer switch (`--auto-confirm`, `TESTERKIT_AUTO_CONFIRM`) sets `test_phase` to
    `development` at run start. A prompt has no default timeout; only `timeout_seconds` ends it.
  - A call step takes only `name`, `description`, `on_fail`, `skip`, `requires`, `params`, `sweeps`
    and `roles`; its `on_fail` is `continue` or `stop` (`propagate` is an error). `{param:}` is
    accepted in limit `low`, `high`, `nominal` and `characteristic:`. A sequence may declare
    `roles:` and carry a `description:`; a step's `roles:` re-point reaches every request for the
    role in that step. `requires:` is met only by PASSED or DONE. A name may be in both `params:`
    and `sweeps:`.
  - A one-sided comparator on a spec or tolerance limit takes the matching edge of the window.
    Condition names are free and matched exactly; the names file keeps units only, and
    `dimensions:` in `testerkit.yaml` is an opt-in list of names used for typo warnings.
  - A station file with no `hostname:` or `resource_name:` that another station uses as `base:`
    is a template and is not picked as the only station. A profile's `stations:` list is named in
    the error when no station can be detected. `name:` is optional on stations and parts. The
    part-folder workflow is gone. Duplicate definition ids are checked at pytest start. Every API
    object for a definition carries `id`, MCP returns what HTTP returns, and `/api/fixtures`,
    `/api/profiles` and `/api/instruments` list routes exist.
- Config redesign, runs and instruments. Breaking changes:
  - The Python range helpers match the YAML generators: `linear(start=, stop=, count=)` or
    `linear(start=, stop=, step=)`, `logarithmic(start=, stop=, count=)` and
    `repeat(value=, count=)`, keyword arguments only (a positional call is a `TypeError` naming the
    keyword form). `linspace`, `arange`, `logspace` and `geomspace` stay importable and raise a
    `TypeError` naming the replacement.
  - `resource=` is now `instrument_resource_name=` on `channels.declare`, `ChannelStore.declare`,
    `write` and `write_many`, and `FileStore.write`; the old keyword raises a `TypeError` naming the
    new one. `TesterKitClient.start_run` takes `station_definition=`, and `station_id=` raises a
    `TypeError`. `ResourceInUse.resource` is now `.key`; the lock-holder note carries
    `station_definition` and `key` (a note written with `station_id` / `resource` is still read for
    one release). The instrument server and its site clients cross the wire with this record, so
    they must run the same TesterKit version.
  - `skip:` is a step field in a sequence file for test, call and prompt steps (`true` or a reason),
    and a profile can skip or un-skip a step with `skip: true|false|reason`. It always becomes
    pytest's skip mark, and the recorded reason names the file that set it. When every selected
    test is skipped this way (a sequence run or a plain profile run), the run is opened once at
    the end of collection, each step is recorded SKIPPED with its reason, the run is SKIPPED and
    pytest exits 0. `marks: [{skip: ...}]`
    is a load error that points at `skip:`.
  - Instruments are connected, identity-checked, calibration-judged and have orphaned switch
    channels reopened before step 1, not at first use. A role shared across sites is served by the
    instrument server. A switch served that way is protected there: a second holder is refused with
    a message naming who holds it.
  - MCP `testerkit_run` no longer takes `test` and returns `{run_id, status}` at once; it takes the
    same fields as the launch form. `testerkit_run_status` reports a launched run. The HTTP, UI and
    MCP launches share one path and answer a refusal with the same problem body.
  - One match object is returned by `GET /api/match` and the MCP match tool, and MCP get-run
    returns the HTTP body. A definition's JSON carries `files` (the chain of files merged) and no
    longer `base`.
  - A request body that does not validate answers 422 `application/problem+json` of type
    `request-not-valid` with one entry per field, and a bad query parameter names the parameter.
    A save error, an `include:` pointer and a parameter error say which file, field and fix.
  - The launch form asks the inputs the chosen sequence or profile `require:`s, keeps a
    profile-bound sequence, and mirrors its state into the URL. A launch that fails inside the
    background run ends the run as failed with the reason.

### Added

- Three read-only Query API calls for the Measurements page, each with an HTTP route and an MCP
  tool: `MeasurementsQuery.input_sets(identity)` (`POST /api/metrics/input-sets`,
  `testerkit_input_sets`: each input set of a measurement as its `input_set_code` and full
  set), `MeasurementsQuery.measurement_identities(part=, station=)`
  (`GET /api/metrics/measurement-identities`, `testerkit_measurement_identities`: the
  measurements seen on each part and station) and `MeasurementsQuery.input_set_days(request)`
  (`POST /api/metrics/input-set-days`, `testerkit_input_set_days`: the cells of
  `input_set_cells` one station day at a time, oldest first). With these the MCP server had 18
  tools (19 with `testerkit_station_day_label`, below).

- HTTP and MCP access to input-set cells, and raw values of one input set over the local index:
  `POST /api/metrics/input-set-cells`, `POST /api/metrics/input-set-values`, the MCP tools
  `testerkit_input_set_cells` and `testerkit_input_set_values`, and
  `MeasurementsQuery.input_set_values`. The raw-values request takes an input set code, an
  optional station `day` and an optional `include` list of `{role, name}` input and output fields
  whose values on each row's vector come back in the row's `inputs` / `outputs`. In both
  requests `test_phase` is a list of phases, so a cell folded across phases drills down to
  exactly those rows. These routes and tools apply no default phase filter.
- Read models: measurement summaries for the measurements chart. `measurements_run_summary`
  holds one run's statistics (`row_count`, `n`, `mean`, `m2`, `vmin`, `vmax`) per measurement
  identity (step, name, characteristic ID, pin), input set, station day, part, station, phase,
  outcome, attempt (`final` or `retried`) and limit set, built over the per-attempt rows so an
  in-body retry keeps each attempt's own inputs. A vector attempt is `retried` when the run's
  vector records hold the same point with a strictly higher (vector retry, step retry), so a
  retry that errored before measuring still supersedes. Step-scope rows have no vector record
  to rank against, so they are always `final`.
  NULL, NaN and infinite values stay out of the statistics and are counted in `row_count`.
  `m2` is a two-pass sum of squared deviations, so a spread beyond about 1e154 gives `+inf`
  instead of failing the run with "VARPOP is out of range".
  `measurements_day_summary` folds those rows across runs by day, exactly (pairwise merge, no
  sum of squares), in DuckDB and BigQuery dialects, with a BigQuery constant-false `MERGE`
  that replaces a list of distinct (org, day) pairs in one statement (a single org-day is a
  list of one; an empty or duplicate list is refused). An input set is carried as a
  16-hex-digit code; the new
  `input_sets_catalog` holds the full set behind each code, and
  `measurement_combinations_catalog` lists the part and station each measurement was seen on.
  `derive_run` returns `measurements_run_summary` and the two catalogs' rows
  (`CatalogDelta.input_sets`, `CatalogDelta.measurement_combinations`). `merge_stats` merges
  summary statistics in Python, and `input_set_cells_select` builds the cell query.
- Local runs index: three plain views, `measurements_run_summary`, `measurements_day_summary`
  and `input_sets_catalog`, over the existing measurement, vector and run tables (no new
  summary table). The index stores each measurement's input set and its code as two new
  columns of its measurement rows, computed once at ingest. `MeasurementsQuery.input_set_cells`
  reads cells (one measurement identity over a window of days, final attempts unless asked)
  from the views. The local runs index rebuilds once on upgrade.
- Read models: three at-rest models for the cloud's BigQuery tables (`runs_at_rest`,
  `steps_at_rest`, `measurements_at_rest`), each the full local read model minus the bench-local
  `file_path`. `measurements_at_rest` rows nest the carrier's inputs joined per attempt
  (including `vector_retry`), so an in-body vector retry keeps each attempt's own inputs.
  `steps_at_rest` carries the run's own `run_started_at`. `derive_run` returns their rows on
  `DerivedRun` (`runs_at_rest`, `steps_at_rest`, `measurements_at_rest`). Every existing model's
  fingerprint is pinned by a test; the station-time fields below moved fifteen of them.
- Station days. Summary days are now each station's local calendar date, not the UTC date, on
  the Measurements page and on `/metrics`. A run records `station_utc_offset_minutes` (minutes
  east of UTC, from the run's own start time; validated -720 to +840) and `station_timezone`
  (IANA name, a label only) on `RunStarted`, the run Parquet and the run read models; a run
  with no offset counts on its UTC day, and runs written before this release (their Parquet has
  neither column, and is read as having no offset; files from before `machine_id` likewise read
  it as empty, where a batch of only such files used to fail) keep their UTC
  days (a later change of zone affects runs started afterwards only). The name comes from the new
  core dependency `tzlocal` and is left empty when it cannot be found or disagrees with the
  offset. A station file's new optional `timezone:` (an IANA name, checked with `zoneinfo`)
  overrides the machine's clock for both fields. `read_models.station_day_expr` is the one day
  expression (DuckDB and BigQuery) behind the per-run summary day, the raw-values day, `since`
  and `until`, and the `/metrics` daily, weekly and monthly buckets. The per-run summary, the
  run, step, vector and measurement read models, their slim and at-rest forms and the
  catalogs that read run context have new fingerprints, so the local runs index rebuilds once
  and the cloud re-derives. `MeasurementsQuery.station_day_label(part=, station=, since=, until=)`
  (`GET /api/metrics/station-day-label`, the MCP tool `testerkit_station_day_label`, now 19
  tools) returns the axis label (`Day (station time, America/Los_Angeles)`, `UTC day`, ...);
  when only some runs in view recorded an offset the label ends `; older runs in UTC`
  (`Day (station time, America/Los_Angeles; older runs in UTC)`). `since` and `until`
  (station days) scope the label to the view's window, so older runs outside it add no
  suffix; the Measurements page passes its window. The Assets tab keeps UTC dates and its
  caption and empty state now say "On this tab Since and Until are UTC dates."
  Since and Until on the Measurements page and `/metrics` use a plain station-date input
  (`station_date_input`) that passes the date through unconverted.
  `station_day_label` takes a value or a list for `part` and `station` (the HTTP route takes
  repeated `part` / `station` parameters), so `/metrics` labels exactly the parts and stations
  picked; the MCP tool returns `{"error": ...}` for a malformed `since` or `until`.
- Live runs: the wait between two pushes of a run (the last projection's wall time divided by
  the CPU share, 20 times the cost at the default) is now capped at 5 seconds, so a slow run
  projection on a busy machine no longer holds the live view back for up to about 20 seconds.
  New flags `--live-cpu-share` (default 0.05) and `--live-max-gate-s` (default 5), env
  `TESTERKIT_LIVE_CPU_SHARE` and `TESTERKIT_LIVE_MAX_GATE_S`. The per-push debug line adds
  `projection_ms` and `gate_ms`; the summary at exit adds `gate_capped`.
- Live runs: new setting `--live-min-interval-s` (default 3.5 seconds, 0 turns it off), env
  `TESTERKIT_LIVE_MIN_INTERVAL_S`: the shortest wait between two pushes of a run. It bounds the
  push rate, and so the cloud write cost per watched run, however fast the bench folds. A lone
  change after a quiet period still goes out at once; the floor only constrains the next push
  after one went out. `gate_ms` in the per-push debug line shows the wait actually set.
- Live channels: `testerkit forward` (with `--channels` and live on, not `--once`) sends the
  server channel samples the moment the bench produces them (`POST /ingest/live/channels`), from
  the channels daemon's batch fan-out (`ChannelClient.on_channel_batch("*")`), live from now, with
  no new events, fields or polling. Samples go out as columnar chunks under their local column
  names (`sample_offset`, `received_at`, `sampled_at`, `value`, `source_method`, `unit`,
  `sample_interval`); a `sample_offset` jump within a stream (the daemon's lossy
  fan-out) is sent as a gap; each stream (`(channel, session, wiring)`) first sends a descriptor read
  from the channel registry (`value_type`, `unit`, `hostname`, `instrument_role`,
  `instrument_resource_name`, `attributes`). Every sample carries a session: rows without one are logged and skipped.
  Updates go out when produced and coalesce while a request is in flight. Tunables
  `--live-channels-linger-ms`, `--live-channels-max-in-flight`, `--live-channels-max-writes`,
  `--live-channels-chunk-max-bytes`, `--live-channels-max-buffer-bytes`,
  `--live-channels-descriptor-refresh-ms` (env `TESTERKIT_LIVE_CHANNELS_*`); a full buffer turns
  new samples into gaps and logs a count; a 404 drops the pending updates; a failure never affects the
  durable upload. Wire models and `ChannelsOutbox` in `testerkit.data.live_channels`.
- Live events: `testerkit forward` (live on, not `--once`) sends the server each event's local
  envelope the moment it is produced (`POST /ingest/live/events`: `id`, `event_type`,
  `occurred_at`, `received_at`, `session_id`, `run_id`, `writer_key`, `event_offset`; no
  payload), from `EventStore.on_event`, live from now, with no new events and no polling. The
  same events the durable forward sends qualify; events already covered by its cursor are
  dropped. Updates go out when produced and coalesce while a request is in flight. Tunables
  `--live-events-linger-ms`, `--live-events-max-in-flight`, `--live-events-max-writes`,
  `--live-events-max-body-bytes`, `--live-events-max-buffer` (env `TESTERKIT_LIVE_EVENTS_*`); a
  full buffer drops the oldest pending and logs a count; a 404 drops the pending updates; a failure never
  affects the durable upload. Wire models in `testerkit.data.live_events`.
- Live files: `testerkit forward` (with `--files` and live on) sends the server a live
  feed of files while the bench produces them (`POST /ingest/live/files`), from signals the
  bench already emits, with no new events and no polling. Every file is keyed by its `uri`
  (the local catalog key) and entries carry the local catalog columns under their local names
  (`size_bytes`, `extension`, `instrument_role`, `instrument_resource_name`, `attributes`, ...). Each catalog
  row the files daemon commits becomes an `on_bench` entry; a streaming file is keyed by the
  uri that rides every frame: a `streaming` entry from its first frame (`file.started` adds
  `name`/`format`), tail chunks carrying only the new bytes (progress-only for tdms/h5), gaps
  where the daemon's frame queue dropped frames, and an `ended` entry with the final size and
  the committed catalog columns. Updates go out
  when produced and coalesce while a request is in flight. Tunables
  `--live-files-linger-ms`, `--live-files-max-in-flight`, `--live-files-chunk-max-bytes`,
  `--live-files-max-writes` (env `TESTERKIT_LIVE_FILES_*`). URIs already in the durable files
  cursor are not announced; a 404 drops the pending updates; a failure never affects the durable upload.
- `testerkit.data.files.catalog_manager.subscribe_catalog` (committed catalog rows) beside
  `subscribe_frames`; the files catalog daemon now fans committed rows out to subscribers.
- `testerkit.data.live_files`: the live files wire models.
- `testerkit forward --live-vector-bucket-width` (env `TESTERKIT_LIVE_VECTOR_BUCKET_WIDTH`,
  default 16): sweep points per live chunk document. A wider chunk is fewer documents written
  but a larger rewrite per change; the per-push debug line and the exit summary (which now logs
  the width) show the effect in documents and bytes.
- `testerkit.data.live_projection.PartitionedAccumulator`: the live pusher's partition-indexing
  accumulator, and an `accumulator_factory` argument on `AccumulatorPool` so a consumer can fold
  into a subclass.

### Changed

- Measurement analytics (`MeasurementsQuery` yield, pareto, Ppk, trend, retest and time loss;
  `RunsQuery.pareto` and `StepsQuery.pareto`, the Part and Step lenses; the `GET /api/metrics/`
  routes summary, pareto, ppk, trend, retest and time-loss; `testerkit_metrics`;
  `testerkit metrics`; the Metrics page) now hide the `development` phase by default only when
  the data in view (under the part, station and date filters) holds another phase. A view with
  only `development` runs shows them, so development-only projects no longer get empty metrics.
  An explicit `phase` is unchanged and `phase="all"` still includes everything. The Metrics
  page no longer forces `production` when no Phase is picked, and shows a "development hidden"
  chip when the rule hid development. `testerkit metrics pareto --phase all` now works for the
  Part and Step lenses (it matched no runs before).
- Read models: the `measurements_catalog` and `inputs_measurements_catalog` identity grows from step and name to step, name, characteristic and pin (`measurements_catalog` rows gain `characteristic` and `uut_pin`; `inputs_measurements_catalog` rows gain `step_path`, `characteristic` and `uut_pin`). Both fingerprints move, so a server that keys catalog collections by fingerprint writes new collections and flips its pointer. Every other read model's fingerprint is unchanged.
- Live runs: each push of a run with many collected-but-not-yet-run vectors (a long sweep, or a
  run with `-k`/`-m` deselecting most of it) now costs much less. The rows for items that have
  not run are projected once and reused instead of rebuilt on every push, only one step doc per
  step path is built for them, and the live pusher keeps one in-memory DuckDB connection instead
  of opening one per query batch. What is sent is unchanged. Measured in `projection_ms`, which
  sets the wait between pushes, so the live view of such a run updates sooner.
- Live channels now wait 1 second after the first unsent sample before sending (default
  `--live-channels-linger-ms 1000`), so a request carries about a second of samples instead of
  one batch. Set it to 0 to send as soon as produced. An explicit 0 now also works for
  `--live-linger-ms`, `--live-files-linger-ms` and `--live-events-linger-ms`, and beats a
  non-zero environment value.
- Channel display reduction is M4 everywhere, replacing LTTB. `max_points` on
  `ChannelStore.query` / `ChannelIndex.query` / `channels.query` / `testerkit_channels` and the
  operator UI channel chart now reduce a window with M4 (`m4_table` in
  `testerkit.data.channels.window`, shared with testerkit-server; numeric channels use
  tsdownsample's `M4Downsampler` / `NaNM4Downsampler`): the time range is cut into
  buckets and each keeps its first, last, minimum and maximum row, so single-sample spikes
  survive and nothing is smoothed. The result has at most `max_points` rows and may have fewer.
  Stored channels are never reduced. New `channels.display_max_points` in `testerkit.yaml`
  (default 20000): the channel page draws every row up to it and reduces above it (it was a
  fixed 1,000-row LTTB cap). `decimate_table` / `lttb_indices` are removed.

- `testerkit forward` now sends every event type, including `run.materialized`, which it used to
  drop. The server's accumulator ignores it and runs are no longer derived from events on ingest.
- The live-run partition bookkeeping and the 16-point bucket constant moved out of the core
  `EventAccumulator` (`VECTOR_BUCKET_WIDTH`, `partition`, `take_dirty_parts`, `ghost_entries`) into
  `testerkit.data.live_projection.PartitionedAccumulator`; `live_rows.bucket_for` and `to_live_docs`
  take the width (`DEFAULT_VECTOR_BUCKET_WIDTH`). The local accumulator's output is unchanged.
- The `/ingest/files` multipart `meta` now carries `created_at`, the file's bench
  creation time (UTC, timezone-aware), so the server records when the bench made the file.
  `FileRecord` gains a required `created_at` field.
- The `/ingest/files` multipart `meta` now carries the local files-catalog columns under their
  local names (`uri`, `name`, `session_id`, `run_id`, `mime`, `extension`, `size_bytes`,
  `instrument_role`, `instrument_resource_name`, `attributes`, `schema_version`, `created_at`). The invented `step_path` and the
  `sidecar` copy are gone.

- Live run updates are sent as soon as they happen. The 1 s / 5 s watched-unwatched
  throttle and the fixed 30 s heartbeat are gone; changes that arrive while a push is in
  flight are coalesced into one follow-up, any acknowledged push renews the server lease,
  and a header-only keep-alive goes out only after a quiet period. The server's `watched`
  flag is ignored. The pusher now sleeps until an event or a deadline instead of polling.
- New `testerkit forward` settings (flag / env / default): `--live-linger-ms`
  `TESTERKIT_LIVE_LINGER_MS` (0), `--live-max-in-flight` `TESTERKIT_LIVE_MAX_IN_FLIGHT` (1),
  `--live-keepalive-after` `TESTERKIT_LIVE_KEEPALIVE_AFTER_S` (45; keep below the server's
  `TK_LIVE_LEASE_S`), `--live-chunk-max-bytes` `TESTERKIT_LIVE_CHUNK_MAX_BYTES` (4 MiB),
  `--live-max-writes` `TESTERKIT_LIVE_MAX_WRITES_PER_PUSH` (400). Per-push DEBUG log line and
  a summary at forward exit.

### Fixed

- Metrics: the headline cards (yield, runs, failed) follow the page's filters, and a section with
  nothing to show says why and what to change (the filter or the date range) instead of staying
  blank.
- The Results page no longer errors when runs exist, and the Tests page no longer errors when
  runs have mixed last-run times.
- A multi-site prompt that cannot be asked at the terminal (stdin closed, say) is logged and the
  progress block resumes; the question stays open to answer from the UI or `testerkit dialogs`.
- The Lot filter on the Metrics page now applies. It was never read, so every tab ignored it.
  `MeasurementsQuery` (every analytics method, including the development-rule checks),
  `RunsQuery.pareto` and `StepsQuery.pareto` take an optional `lot` (matched on
  `uut_lot_number`); the Yield, Pareto, Ppk, Retest and Time loss tabs and the "development
  hidden" chip pass it, and Assets stays unfiltered. The same filter is available as `--lot` on
  the `testerkit metrics` subcommands, a `lot` query parameter on the `/api/metrics/*` routes
  and a `lot` argument on `testerkit_metrics`.
- The "Debug failures via MCP" recipe now says where the facts come from: an errored step's
  exception text is not stored in any event (read it in the pytest output), the session id is on
  the run row, the step start time is on the step row, channel ids come from `channel.started`
  events, and `testerkit_sessions` does not map a run to its session. It also states the `limit`,
  `last_n`, scalar `observe()` and run-id prefix semantics.
- Step and vector queries, reports and run detail no longer fail when a vector is retried inside
  a step ("Map keys must be unique"). Each attempt keeps its own inputs, and step rows now carry
  `vector_retry`. The local index rebuilds once after upgrading.
- Events and channels: a row's offset is now taken at the moment it is written. Event offsets are
  taken under the same lock as the append, so rows from several threads emitting into one log
  (the channel checkpoint timer, the runs daemon's sweeps) reach the file in offset order; before,
  a higher offset could be written first and `testerkit forward` then skipped the lower one for
  good. An event that fails to build, or a channel write refused for a type or unit conflict, no
  longer uses up offsets, so each writer's offsets have no holes.
- Live view: the run header is sent whenever the current step changes, so the banner and
  "Running now" show the step that is actually running (without the old fixed heartbeat it
  could lag by up to the keep-alive period).
- Live view: a step that has run is no longer shown as never started. A collected test that did
  not run (for example one parametrized variant, or a test deselected with `-k`) has the same
  live row as an executed step of the same path, and it used to overwrite that step's row, so a
  running parametrized step showed no outcome or start time. The executed step's row now wins; a
  path with only never-run tests is sent as before.
- Tests: set `AWS_EC2_METADATA_DISABLED` so constructing an S3 file backend no longer waits ~14 s
  probing the EC2 metadata endpoint for credentials off AWS.

## [0.6.0] - 2026-10-03

Batching forwarder. Works against servers without the channel row-cap change; there
each batch lands as 2,000-row objects instead of one.

### Added

- `testerkit forward` flush knobs, each also settable by environment variable:
  `--channel-flush-bytes` (4 MiB) / `--channel-flush-age` (60 s) and
  `--event-flush-bytes` (1 MiB) / `--event-flush-age` (60 s). `--once` always flushes
  everything.
- `testerkit.replication`: `ChannelScanner`, `read_channel_file`,
  `parse_channel_segment_path`, `WalScanner`, `select_due_writers`; `read_segments`
  takes an optional `scanner`.

### Changed

- Channel segments forward in batches: each stream (one channel in one session) is
  coalesced, in numeric sequence order, into one request once it holds 4 MiB or its
  oldest file is 60 s old, instead of one request per segment. Up to four streams
  upload in parallel, one request in flight per stream. A stream stops at the first
  segment it cannot read; one unreadable for over 10 minutes with later segments
  behind it is skipped with a warning.
- Events hold each writer's pending rows until 1 MiB or 60 s (by `occurred_at`),
  then send them all in ascending order.
- The channels cursor (`channels/_forward_cursor.json`) is now the highest segment
  sequence number sent per stream, saved once per pass; a 0.5.x cursor is converted
  on first read. Directory listings and event WAL files already fully sent are no
  longer re-read on every poll.
- **Freshness:** the cloud channels page and `/events` now lag the bench by up to
  about 65 s (60 s hold plus one poll). The live run view is unchanged.
- Corrected stale text about server dedup: the server dedups channels and events by
  the per-stream offset high-water mark, not by `rel_path`. A batched channel upload
  sends a range name as `rel_path` (`{date}/{channel}_{session}_{lo}-{hi}.arrow`);
  segments without `sample_offset` still go one per request under their real path.

## [0.5.3] - 2026-10-03

### Fixed

- `testerkit forward` sends channel segments in numeric order. Segment files past
  `_999` (`_1000` …) sorted before `_101` as text, and the server then treated
  segments `_101`–`_999` of that stream as already received and dropped them.
  Channel sessions with more than 1,000 segments forwarded by 0.5.2 can be
  missing those segments in the cloud; the local data is intact.

## [0.5.2] - 2026-10-02

Pairs with the TesterKit Cloud server that serves from the shared read models
below; the forwarding changes need that server.

### Added

- **Live view.** `testerkit forward` pushes runs that are still executing to the
  server's live view (on by default; `--no-live` to skip). It is best-effort on its
  own thread: a failed push is dropped and never delays the durable forward.
- `testerkit.data.read_models`: the shared read-model definitions TesterKit Cloud
  serves from (slim runs/steps/measurements facts and catalogs), carrying
  `measurement_timestamp`, the carrier's nested inputs, `characteristic_id`,
  `uut_pin`, `uut_part_number`, `station_hostname`, `git_branch` and
  `uut_lot_number`.
- `testerkit forward` uploads every available artifact by default — the event
  WAL, closed channel segments, new file blobs and finished run Parquet. The
  `--channels` / `--files` / `--runs` flags now only limit a pass (`--no-*`).
- Events forward in byte-bounded chunks (`--max-bytes`, default 16 MiB, or
  `$TESTERKIT_FORWARD_MAX_BYTES`), so a large backlog drains incrementally;
  `--no-cursor` re-seeds a fresh server, relying on server-side dedup.
- Runs the server quarantines (conflict / rejected) are logged to
  `<data_dir>/runs/_forward_conflicts.jsonl`.
- Channel segments are forwarded with their `rel_path`, so a re-forward is an
  idempotent no-op on the server.

### Changed

- **Breaking (forwarding):** events are posted to `/ingest/events` (was
  `/ingest`), and the separate per-run events upload is gone (the event WAL
  already carries every run's events). Forward to a server at this version.
- `testerkit forward` requires a connection: run `testerkit connect`, or pass
  `--url`/`--token` (or `$TESTERKIT_SERVER_URL`/`$TESTERKIT_TOKEN`).
  `testerkit connect` now stores the server's direct ingest URL.
- Local index: every stored table is `X_materialized` behind a public view `X`
  (the step-vectors view is now `vectors`). Existing data dirs rebuild their
  derived index from Parquet automatically on first open.

### Fixed

- A fused sweep step's start/end now span every sweep point, not only the last
  call (#83); while a later point runs, the step reads as still running.
- Live view: the run header is re-sent as a 30 s heartbeat, so a busy run no
  longer shows "Stalled" mid-run and the current step stays current.
- Materialized runs carry their `ended_at`.
- Marker names are de-duplicated when joined.
- `testerkit forward` uploads files again: each upload now carries the file's
  `uri` (the server rejected every file without it), and identical bytes under
  a new `uri` are uploaded instead of skipped, since the server stores each
  `uri` as its own file.

## [0.5.1] - 2026-09-18

### Fixed

- Upgrading over a 0.4.x data dir no longer crashes the channels index daemon
  (`BinderException: 8 columns but 9 values`). Channels/files derived indexes
  are now content-addressed and additive, like runs/events — existing data
  loads with no manual clearing.

### Changed

- `machine_id` is now session-only: removed from channels/files rows (join on
  `session_id`); still on events and run parquet.
- Env var `TESTERKIT_URL` → `TESTERKIT_SERVER_URL`.

## [0.5.0] - 2026-09-18

### Added

- Replication groundwork for store-and-forward (GH-62 / GH-63): events carry a
  `replicated` flag that is exempt from the terminal fence (alongside `derived`),
  the fence is now enforced identically on both the live and file-ingest paths, and
  the events `do_put` ack reports a per-batch disposition (inserted / deduped /
  rejected) so a forwarder can advance its cursor on accepted rows only.
- `TESTERKIT_RUN_ORPHAN_TIMEOUT` env override for the runs-daemon orphan-sweep
  timeout (ops tuning + tests).
- Public replication surface `testerkit.replication` (GH-65) for store-and-forward:
  `read_segments()` reads a data dir's event WAL past a per-writer cursor, and
  `ingest_replicated()` ingests those events into another data dir exactly-once
  (id-keyed dedup), returning a `BatchDisposition`. The one sanctioned direct
  reader of the raw event IPC files; everything else reads via the Query API.
- `testerkit connect` — an RFC 8628 device-authorization CLI to enroll a machine
  with a TesterKit cloud server: prints a link (code embedded) to approve in a
  browser, then stores the issued machine token + server URL in the global
  credential store so a bare `testerkit forward` works afterward with no flags
  or env vars.
- `testerkit forward` — store-and-forward a bench's data (event WAL) to a
  central server, advancing a durable cursor only on server-accepted rows.
  Channel segments and file blobs forward opt-in via `--channels` / `--files`
  (experimental — their server ingest endpoints are still landing).
- `machine_id` — a stable per-machine identifier (uuid4 at
  `<global-home>/machine_id`), captured at session start and recorded on runs,
  channels, and files for machine/station disambiguation. Additive/nullable;
  the at-rest schema stays `0.1`.

### Changed

- Replica-aware orphan sweep (GH-64): producer pid liveness is applied only when
  the producer ran on this host (a replicated session's pid is meaningless here);
  a verified-live local producer is never force-closed for being quiet (fixes a
  pre-existing over-abort); inactivity is measured from event source time, not
  receive time. A late real `run.ended` after a synthetic abort now re-hydrates the
  run from the event log and overwrites the aborted result instead of leaving it
  stuck as aborted.
- Swept-step outcome now escalates worst-wins when variants collapse to one
  served step row: a swept test with a failed variant correctly reports the
  step as failed (previously an arbitrary pick could show it passed).

### Fixed

- `configure()` / `observe()` units now reliably reach parquet — they were
  dropped at the vector-end and class-swept-only step grains.

## [0.4.0] - 2026-07-18

**Litmus is now TesterKit.** Releases through 0.3.1 shipped as `litmus-test`;
from 0.4.0 the package is `testerkit`. Version numbering continues unbroken.

### Changed

- **BREAKING** `litmus` → `testerkit` everywhere: PyPI dist, import package, CLI,
  `TESTERKIT_*` env vars, `testerkit.yaml`, agent skills, MCP server. **No aliases.**
  The data-dir key changed too; existing local data is not migrated (pre-1.0).

### Added

- Class-hoisted instrument fixtures hold their reservation for the whole class
  (sequence), not just per method — reentrant, so the lock never drops between methods.
- Brand marks in the operator UI (sidebar wordmark, header mark, favicon).

### Fixed

- Flight daemon thread pools capped (~96 → ~56 per daemon).
- Event export + HTTP/MCP daemon-warm route through the EventStore seam.
- Metrics UI: empty phase filter means ALL phases, not none.
- `testerkit init` merges an existing `.vscode/settings.json` instead of skipping it.
- AI read surface split into the `testerkit-data` skill (no raw parquet).

## [0.3.1] - 2026-07-06

Out-of-the-box: a fresh `testerkit init --starter` runs, surfaces live and finished runs
across every reader, and enables the VS Code Test Explorer with no setup.

### Added

- Live in-flight runs: the runs materializer launches with the pytest session, so a run materializes without a reader. `testerkit runs`, the HTTP API, and MCP tools show in-flight runs as `RUNNING`.
- `testerkit init` enables the VS Code pytest Test Explorer in the generated `.vscode/settings.json`.
- `testerkit init` gains `--no-input` / `--no-ai` for headless scaffolding.

### Changed

- Starter is one vectorized test now: a single inline `testerkit_sweeps` + `testerkit_limits(characteristic=…)` test (`test_output_voltage[3.3]/[5.0]/[5.5]`), no sidecar, spec-driven limit, swept `vin` recorded as an input.
- Starter `testerkit.yaml` drops internal tuning knobs it never sets.

### Fixed

- `testerkit init` no longer hangs in Codespaces/CI (skips the AI-setup prompt under `--no-input`/`--no-ai`/`CI`/`CODESPACES`).
- `testerkit init --starter` instrument assets use `id == role` so calibration joins the station.
- `testerkit validate` detects file types by structural shape — bare `testerkit validate` on a fresh starter used to fail 3 of 6 files.
- Per-test route cleanup no longer requests a fixture during teardown (`PytestRemovedIn10Warning`).
- `testerkit-tests` skill: `observe` is for output evidence, `stream` its live sibling, never an input.
- Stale `psu.yaml`/`dmm.yaml` asset names in `docs/tutorial/quickstart.md`.

## [0.3.0] - 2026-07-06

Execution-grain and schema-versioning release. Steps and vectors get a clean
at-rest grain — a step carries its own measurements; vectors exist only as
condition points (sweeps / inner loops). The at-rest schema starts a distinct
pre-1.0 line (baseline `0.1`) with read-time version dispatch, `slot` becomes
`site` throughout, and instruments gain per-step reservations. (The analytics
suite moves to 0.4.0.)

Pre-1.0: this release rewrites the at-rest schema, and the schema stays on a
0.x line — each minor is a breaking epoch that battle-tests the version
apparatus, so 1.0 is earned later, not frozen now. Regenerate `data/` from
fresh `0.1` artifacts; older parquet is read via version dispatch or quarantined.

### Changed

- **BREAKING** `slot` → `site` everywhere: 0-based `site_index` (always present, default 0) and frozen `site_name`; CLI flags and STDF `SITE_NUM` follow.
- **BREAKING** step executions de-fused — one row per execution, retries counted as occurrences instead of overwriting the prior attempt.
- **BREAKING** `uut_serial` → `uut_serial_number` at rest and in the API.
- **BREAKING** measurement storage reshaped to the step/vector grain — a step carries its own measurements, and per-row values move out of wide per-field columns into three nested `LIST<STRUCT>` columns: `inputs`, `outputs`, `measurements` (one struct per value). Downstream readers of the old flat columns must read the nested columns or query through `MeasurementsQuery`.
- **BREAKING** dynamic input/output fields drop their `in_`/`out_` name prefixes at rest; discovery is role-based (EAV), so a user's unprefixed field names no longer disrupt the query surface. Reference a field by `(role, name)` (`FieldRef`) instead of a prefixed column name.
- **BREAKING** at-rest schema reset to a `0.1` baseline — a distinct pre-1.0 line, not frozen; `parent_path` dropped (derived from `step_path`).
- Timestamps are UTC at every server boundary; clients translate at their own edge (UI / CLI / MCP).

### Added

- At-rest schema versioning: a `0.1` baseline registry, whitelist-dispatch readers at all four store boundaries, and an opt-in forward-migrate sink. Newer-stamped files are deferred (a newer daemon re-reads them); unreadable ones are quarantined — never a hard crash.
- Instrument reservations: re-entrant, timeout-aware resource locks, per-step reserve/release auto-wrap, step-duration server leases, and `instrument.reserved` / `instrument.released` events. Per-step/vector instrument sets are recorded at rest.
- AI-skills reimagined: 11 focused Agent Skills (`testerkit-<domain>/SKILL.md`) installed per-tool by `testerkit setup` (Claude Code/Codex/Cursor/Copilot, native); a new `testerkit docs show` CLI streaming the shipped docs; removal of the old `testerkit refs` CLI / workflows / command stubs.

### Fixed

- Parts page shows run counts and "Observed" rows — observation now keys on the hardware `uut_part_number`, not the config-slug `part_id`.
- Run-detail measurement counts (Overview + Steps tabs) under the reshaped grain.
- Channel-detail live refresh under the default `testerkit serve` (the channels Flight→UI bridge was previously wired only on `--reload`).
- The runs daemon self-heals a corrupt `_index.duckdb` at boot (rebuild from parquet) instead of crash-looping to a blank UI.
- `/explore` defaults its X axis to a per-measurement occurrence `index` and centers a single-valued axis, so non-swept measurements plot instead of showing an empty chart.
- `/explore` no longer emits Quasar "Anchor: target not found" console errors.

## [0.2.1] - 2026-06-26

Improved documentation: a corpus-wide accuracy pass across the reference,
how-to, and operator-UI docs, plus the bug fixes it surfaced.

### Fixed

- Catalog variant `bands:` now append to the base signal instead of replacing it.
- `data_dir` no longer falls back to a hardcoded `./results`; it resolves through `testerkit.yaml`.
- Events filter and Channels list subscribe to `channel.started` (the retired `instrument.read` returned nothing).
- Grafana measurement views and dashboards work against the schema-2.0 layout.
- MCP and skill prompts no longer use a retired event type or invalid sidecar YAML.
- `testerkit setup copilot` writes installer-agnostic `testerkit mcp serve` to `.vscode/mcp.json`.

### Changed

- Measurements (`/explore`) Part/Station/Phase filters use the operator-facing URL keys `part`/`station`/`phase`, matching Metrics. Old `?part_id=` URLs no longer apply.

## [0.2.0] - 2026-06-22

Data-architecture release. A fourth store (FileStore) joins Runs,
Events, Channels for blobs / waveforms / streaming captures. Three
test-author verbs — `observe`, `verify`, `stream` — replace ad-hoc
measurement recording with a typed, routeable surface. The operator UI
gains entity-observed-view across inventory pages, two new pages
(UUTs, Profiles), and an AST-driven Tests rewrite.

A follow-on pass deepens the execution data model (vector-grained,
chronological parquet + EAV), the programmatic read surface (query
measurements by role + name; consistent, typed query/store interfaces
with fool-proof lifecycles), and the quality metrics (Ppk, RTY,
DPMO/DPPM).

### Added

- **FileStore** at `testerkit.data.files` — session-keyed artifact store
  with `files.write(name, value)` returning a `file://` URI. Typed
  serializer registry (bytes, Pydantic, ndarray, Waveform, PIL.Image,
  DataFrame, Arrow IPC) with `register_serializer(...)` for custom
  types and a pickle fallback that warns.
- **Streaming sink** — `files.stream(name, format=...)` for multi-chunk
  captures. Four built-in formats: `raw`, `jsonl`, `tdms`, `h5`.
- **Three test-author verbs.** `observe` records without judgment and
  routes by value shape (scalars/arrays → ChannelStore, blobs →
  FileStore). `verify` records a scalar measurement and judges against
  a limit (non-scalar raises pointing at `observe`). `stream` explicitly
  routes a sample to ChannelStore. All three available as Context
  methods + bare pytest fixtures.
- **Channel start/end events** — `ChannelStarted` / `ChannelEnded`
  bracket every channel session.
- **File start/end events** — `FileStarted` / `FileEnded` bracket
  every streaming sink session. Live consumers range-read the file
  directly via the path in `FileStarted`.
- **Typed event payload columns** — 22 IDs and names (channel_id,
  uut_serial, role, outcome, etc.) promoted from JSON payload to
  typed DuckDB columns, enabling WHERE pushdown. Measured: 2.74×
  speedup on `outcome=failed` filter over 10k events.
- **Live waveform plot** on `/channels/{id}` updates push-style as
  samples arrive.
- **`XYData` model** for paired-array data (IV curves, eye diagrams,
  S-parameter sweeps).
- **Entity-observed-view across operator UI** — stations, parts,
  fixtures, instruments list pages merge YAML-configured + observed-
  in-runs entities with a Configured/Observed chip and filter.
- **New `/uuts` page** — one row per distinct UUT serial in run history.
- **New `/profiles` list + detail pages** — profile registry with
  extends-chain rendering and resolved YAML view.
- **Rewritten `/tests` page** — AST-driven file-level layout with
  per-test panels, run history, and an "Observed in history" section
  for orphaned step paths. Detail page at `/tests/{path}` with Code +
  Sidecar YAML tabs.
- **`/files` operator page** at the DATA STORES nav — list every
  FileStore artifact with mime / size / session filters. Per-artifact
  detail page with mime-switched viewers (image, JSON pretty-print,
  JSONL table, CSV table, NPZ Waveform chart, NPY stats, hex
  download). `?download=1` forces Content-Disposition save.
- **`testerkit_files` MCP tool + `GET /api/files/catalog`** — list
  FileStore artifacts (uri / session / run filters, newest-first) from
  agents and HTTP, mirroring the existing `/files` byte-server.
- **Mock noise spec** — a station `mock_config` value shaped
  `{nominal, sigma}` returns a fresh `random.gauss(nominal, sigma)` draw
  each call, so mock measurements vary run-to-run (real distributions /
  Cpk / yield) instead of one repeated value.
- **Spec-limit overlay on `/explore`** — when the Measurement filter is
  narrowed to one measurement and Y is `measurement_value`, scatter /
  line charts overlay that measurement's low/high limits from its most
  recent run as black dashed lines that track the X axis (a step band
  when the limit is condition-indexed, flat when constant).
- **`/channels` list filters** — Channel ID contains / Type /
  Instrument / Since-Until, URL-mirrored. Live-poll + in-place row
  mutation pattern preserved.
- **`/channels/{id}` chart groups by session** — scalar channels with
  samples from multiple runs render one series per session, distinct
  color per session, legend (scrolling, under the plot) labelled
  `<uut_serial> · <YYYY-MM-DD HH:MM:SS>`. A **Time | Index** x-axis
  toggle (URL-shared via `?x_mode=`) overlays sessions by sample index
  for shape comparison. An activity-driven badge reads `● live` while
  samples arrive, `○ idle` otherwise. Single-session and waveform
  overlays unchanged.
- **`/results/{run_id}` "View this run's" card** — Events, Channels,
  and Files deep-link buttons all carry the run's session into the
  target page (URL-only scoping via `session_filter_banner`).
- **`/launch?test_profile=<name>`** — query param now wires through
  to `LaunchRequest.test_profile` and `--test-profile=` on the pytest
  cmdline. New "Profile" dropdown on the launch form.
- **User-facing API surface re-organization.** 22 names promoted
  across `testerkit` top-level + new `testerkit.queries` submodule + new
  `testerkit.ui` helpers:
  - `from testerkit import connect, observe, verify, stream, Mock, Waveform, XYData, Outcome, TesterKitClient`
  - `from testerkit.queries import RunsQuery, StepsQuery, MeasurementsQuery, EventStore`
  - `from testerkit.ui import page_layout, data_table, subscribe, channel_data, bind_channel_store, ...`

  Deep paths still work; docs / examples / tutorials swept (47
  files) to use the shallow paths. Verbs (`observe` / `verify` /
  `stream`) are now importable functions in addition to the pytest
  fixture form.
- **Examples 08–11** ship four end-to-end demos of the data
  architecture: waveform evidence (`observe(Waveform)` + `verify`
  derived scalars), continuous monitoring (`channels.stream` + live
  UI), artifacts + byte streams (`observe` PIL/bytes/Pydantic +
  `files.stream`), querying data (consumer-side via
  `RunsQuery` / `MeasurementsQuery` / `EventStore`). New tutorial
  steps 11–12 + four how-to pages teach the pattern.
- **Query measurements by role + name.** `MeasurementsQuery` selects via
  `FieldRef` / `FieldRole` (e.g. `parametric(y="v_rail")`),
  scoping to a measurement by role + name instead of the fused wide columns.
- **RTY + DPMO/DPPM on the yield tab.** Rolled throughput yield
  (`∏` per-step first-pass rate), defects-per-million-opportunities
  (opportunity = a measurement, matching the failure-pareto), and
  defective-parts-per-million, surfaced as headline cards + on the CLI /
  MCP / HTTP yield summary. A pooled `MeasurementsQuery.yield_overall`
  computes the headline numbers over the whole filtered set (distinct
  serials once; RTY as the pooled per-step product).
- **`format_number()`** shared UI formatter — `g`-format numeric display
  that strips IEEE float-repr noise (e.g. limits `0.04 – 0.06`, not
  `…0600000000000005`).
- **`scripts/seed-demo-data.py`** — official maintained script that
  generates a representative analytics dataset (multiple parts / serials /
  stations, realistic failures + measurement spread, backdated over a
  multi-day window) so the metrics screenshots and dashboards show real data.
- **Optional-close store contract + lean `Store` Protocol.** `RunStore` /
  `EventStore` / `ChannelStore` / `FileStore` are construct-and-reuse;
  `with` / `close()` are optional, and `EventStore` + `ChannelStore` carry
  `weakref.finalize` nets so a forgotten `close()` can't leak the
  in-process resources.
- **Vector-grained execution model.** `VectorStarted` / `VectorEnded`
  events + retry-aware step events; measurements nested under the vector
  in a chronological-telling parquet with an EAV projection. Observation
  pinning records `uut_pin` on output lanes.

### Changed

- **`testerkit benchmark` reports concurrency per store, measured honestly.**
  The write-throughput sweep (1 → 2 → 4 writers) now runs for **events,
  channels, files, and runs** — each with its own scaling curve and
  per-writer efficiency — instead of a single runs-only sweep collapsed into
  one headline factor (dropped). Two measurement fixes: the round wall is now
  the true overlapped span (`max(end) − min(start)` across workers, not the
  slowest worker's self-timed loop, which overstated throughput); and the
  runs workers no longer perform a synchronous `notify_new_run` the real
  `save_test_run` path never does (that phantom ACK was artificially
  serializing the runs sweep). New `report.json` key `concurrency_by_store`
  (replaces `concurrency_sweep`).
- **Metrics are per-phase now.** The quality dashboards (Yield / Pareto /
  Cpk / Retest) default to **`phase = production`** and the **last 30 days**
  instead of "all phases except development, all time" — production is the
  only phase where FPY / Cpk / pareto are meaningful (development is mock /
  dirty-git data; characterization deliberately drives out-of-spec). The
  Phase filter switches it. The empty state names the cause ("No production
  runs in the window — change the Phase filter or widen the date range")
  rather than the misleading "No measurements yet."
- **BREAKING — `product` → `part` and `dut` → `uut` rename.** The
  type/definition entity is now **Part** and the physical instance is
  now **UUT** (unit under test), aligning with ASAM AoPart / STDF /
  ATML terminology and generalizing beyond electronics. Renamed
  across the YAML schema (`products/` → `parts/`), pytest fixtures,
  event/parquet fields (`uut_serial`, `uut_part_number`), parquet
  columns, operator-UI routes (`/parts`, `/uuts`), and the HTTP / MCP
  query surfaces. Pre-1.0, there is no compatibility shim: existing
  `product_*` / `dut_*` YAML and parquet must be regenerated or
  migrated.
- **Operator-readable session labels everywhere.** Pages that displayed
  session UUID prefixes now resolve to `<uut_serial> · <YYYY-MM-DD
  HH:MM:SS>` via a shared lookup helper (`/channels` data tab,
  `/files` detail Session field, the session filter banner on
  `/events` / `/channels` / `/files`). Banner distinguishes the
  filter-active state (blue) from the session-not-found state (amber)
  so stale bookmarks have explicit copy.
- **Session URL param standardized to `?session_id=`** across
  `/channels`, `/channels/{id}`, `/files`, `/events`, `/results/{run_id}`
  deep-links. Bookmarks using the prior `?session=` form on `/channels`
  no longer carry; deep-link from a fresh `/results/{run_id}` to
  rebuild.
- **`namespace=` parameter parity.** `files.write` and `files.stream`
  now accept `namespace=` matching the existing `channels.write` /
  `channels.stream` / `observe` / `verify` / `stream` surfaces. An
  artifact recorded via `observe(name, value, namespace="psu")` and
  one recorded via `files.write(name, value, namespace="psu")` land at
  the same effective name.
- **`FileStore` serves artifact bytes by URI** via `read(uri)` /
  `read_range(uri, ...)` / `open_input(uri)`. The UI service,
  materializer, `/files-static` route, and HTTP API read through these.
- Channel detail Sequences tab renamed to Capabilities (the tab's
  content was always station capabilities; sequences are deferred).
- ChannelStore schema: `timestamp` → `received_at` (store-side, always
  present) + new nullable `sampled_at` (hardware-side); `samples` →
  `value` (unify scalar/array payload column); `properties`/`attrs` →
  `attributes`; typed leaf-types (`bool`, `int`, `float`, `str` for
  scalar and array shapes).
- Materializer auto-promotion: observation-only vectors now produce
  `DONE` rows in the parquet measurement table instead of disappearing
  from the analytical view.
- Two new operator-UI reference pages (`uuts.md`, `profiles.md`) bring
  the total to 18. Four reference pages updated for the chip + filter.
  Tests reference page rewritten for the AST layout.
- **BREAKING — `Cpk` / `Cp` → `Ppk` / `Pp`.** The capability metric computes
  `STDDEV_SAMP` (overall, long-term σ) — which is Ppk/Pp's basis, not
  within-subgroup Cpk/Cp — so it was renamed for honesty across
  `MeasurementsQuery`, the CLI command, the MCP action, the `/metrics/ppk`
  route, the operator-UI tab, and the docs. True Cpk (within-subgroup /
  I-MR σ) is deferred to v0.3.0.
- **BREAKING — measurements queried by role + name.** The fused
  `out_<name>` / `in_<name>` wide columns are dropped;
  `RunStore.get_measurements` and the run-detail read surface return
  role-split inputs / outputs.
- **BREAKING — channel schema: `data_type` → `value_type`** (cross-store
  datatype-name consistency) and channel `offset` → `sample_offset`. A
  channel's `unit` is unified with the channel descriptor and fails loud
  on conflict (matching `stream`).
- **Scalar `units` → `unit`** across the recording verbs and models
  (collections stay plural); `unit=` is accepted on every recording verb.
- **Consistent query/store interfaces.** Uniform query method names + a
  shared `dynamic_attrs` decoder; typed `Row` returns + `ColumnSchema`
  describe-columns; `FileStore`'s `data_dir` is now the private
  keyword-only `_data_dir` (an infrastructure path, not user-facing).
- `execution/logger.py` → `run_scope.py` (and the `logger` fixture →
  `_run_scope`); `StreamCheckpoint` split into `ChannelCheckpoint` +
  `FileCheckpoint`; store-lifecycle events renamed for grammatical
  consistency.
- The ~3k-line `cli.py` monolith split into a `cli/` package; the System
  Designer page marked experimental. `run_id` is now in the per-run
  parquet filename (prevents silent overwrite).

### Removed

- `InstrumentRead` event class — per-sample events at DAQ rates flooded
  the EventStore. Sample data lives in ChannelStore; start/end events
  (`ChannelStarted` / `ChannelEnded`) replace it.
- `StreamFrameIndex` event class — same flood problem at chunk rate.
  Live consumers read the file directly.
- Dormant measurement-ref struct slot on the run schema (unused).

### Fixed

- **Live-channel UI panels deliver on the event loop.** Channel-data
  callbacks fired on the Flight reader thread, mutating NiceGUI elements
  off the loop; they now marshal through the UI loop (same contract the
  event path already used).
- `/channels/{id}` 500 error on pure-scalar channels.
- **`/explore` default axes pick a real parameter.** A measurement-
  scoped URL with no axis params fell through to the first schema
  column — often an id like `characteristic_id` for X and a stimulus
  input for Y. X now prefers a swept `in_*` input (then `vector_index`
  / time, never an `*_id`); Y prefers `measurement_value`.
- `Context.stream` and `channels.write` did not emit `ChannelStarted`
  (only the observer path did). All writer paths now emit it.
- `/live/{run_id}` Streams panel showed streams from all runs;
  subscription now scopes by `run_id`.
- **`observe()` URIs reach parquet `out_*` columns.** Before this
  fix, `context.observe("uut_photo", img)` wrote the file to
  FileStore but the URI lived only on `Context._observations` —
  `logger.log_measurement` projected `out_*` from
  `vector.observations` (empty), so the operator UI's Measurements
  tab showed no artifacts. Now `observe` mirrors to the active
  vector at write time.
- **Warm-query perf gates stabilized.** Two single-shot perf timers
  flaked under suite load (~30% of full runs). Hard caps (100ms / 200ms)
  unchanged; sampling now takes the
  min over 11 calls so transient spikes don't trip the gate.
- **`StepBuilder` propagates `PASSED` step outcomes** on the default-vector
  (`step.measure()`) path. Previously only `FAILED` propagated, so a passing
  step written via the catch-all `TesterKitClient` results API ended
  `outcome=None` — excluded from step counts and leaving the run outcome
  `None`. Now consistent with the explicit `step.vector()` path.
- **Yield headline cards are pooled.** They previously combined the
  per-(part × station × period) rows, which broke RTY (multiplied as a
  product across groups) and Final Yield (double-counted serials across
  groups, so Final < FPY). `yield_overall` computes them over the whole
  filtered set instead.
- **Daemon write-path resilience.** A daemon killed mid-write reacquires a
  fresh one and resends the un-acked batches (idempotent via
  `ON CONFLICT (id) DO NOTHING`); subscribers resume from their cursor; a
  spawn that times out fails fast and surfaces the crash reason.

### Deferred to v0.3.0

- **Local shared-memory transport** (item 22) — PoC measured 2×
  latency over Flight loopback, not the 3–10× estimated. Revisit on
  symptoms (UI lag traced to transport; >10 kHz capture saturation).
- **Consumer SDK `testerkit.live`** (item 20) — store APIs are
  available; higher-level consumer surface not yet designed.
- **Hardware video encoder formats** (item 23) — `mp4` / `wav` /
  `flac` handlers on top of the streaming-sink machinery.
- **Channels + files as test INPUTS** — current verbs are producer-only;
  a first-class input surface (`channels.read` / `files.read`) lands
  in v0.3.0.
- **Analytics metrics release** — true Cpk (within-subgroup / I-MR σ,
  distinct from the overall-σ Ppk shipped here), per-measurement SPC
  control charts (I-MR / X̄-R + Western Electric rules), yield cross-tab by
  station / fixture / operator, and a generic `pareto(by=measure)`. Roadmap:
  `docs/_internal/explorations/0.3.0-analytics-metrics.md`.

## [0.1.3] - 2026-05-24

Documentation-heavy release. Full per-screen reference for the operator
UI plus a Diátaxis × topic reorg that lands every doc page in a
predictable `<quadrant>/<category>/<topic>.md` cell, with cross-quadrant
"See also" navigation between them.

### Added

- **16 per-screen reference pages** under `docs/reference/operator-ui/`
  — every NiceGUI page (Dashboard, Launch Test, Live monitor, Results
  list/detail, Metrics, Measurements, Events, Channels list/detail,
  System Designer, Stations, Parts, Fixtures, Instruments, Tests)
  documented from the running source. Each carries a cropped
  testid-anchored screenshot.
- **Cropped UI screenshots** via new `scripts/regenerate-ui-screenshots.py`
  (Playwright + headless `testerkit serve`) — manifest-driven, PNGs commit
  into `docs/_assets/operator-ui/`.
- **Tour bridge** at `docs/how-to/overview/operator-ui-tour.md` —
  orientation map of all 14 sidebar entries.
- **Diagnostic how-tos**: `find-flaky-tests`, `compare-runs`,
  `export-results`, `operator-prompts`, plus two MCP-driven recipes
  (`mcp-query-runs`, `mcp-debug-failures`).
- **Grafana integration** reference at `docs/integration/data/grafana.md`
  (pgwire data source + ten shipped dashboards).
- **Live API explorer** subsection in `reference/runtime/api.md`
  covering Swagger UI / ReDoc / OpenAPI JSON.
- **Tutorial step 10** expanded with Results + Metrics walkthroughs.
- Pre-commit hook `screenshot-drift-reminder` — non-blocking nudge to
  rerun the screenshot script when a UI file with a manifest-tracked
  testid changes.

### Changed

- **Docs reorg — Diátaxis × topic matrix.** 64 file moves into
  per-category subdirectories (`overview/` / `configuration/` /
  `execution/` / `data/` / etc.) so the matrix axis is consistent across
  quadrants. Same path tail across quadrants gives natural cross-links:
  `concepts/configuration/fixtures.md` ↔
  `how-to/configuration/configuring-stations.md` ↔
  `reference/configuration.md`. Filename prefixes (`testerkit-`,
  `catalog-`, `why-`) dropped — directory carries the namespace. Three
  former "why-" concept pages rewritten to read as concept references,
  not blog posts.
- **In-app docs viewer** now supports nested subdirectory pages: route
  changed to `{page:path}`, `_parse_section_outline` switched to
  `rglob`, sidebar groups render as accordion (current page's group
  auto-expands).
- **Operator-UI table cleanup**: dropped run UUIDs from operator-facing
  tables (operators identify runs by UUT serial + start time, not
  UUID). Events page Session filter changed from free-text input to
  autocomplete dropdown labelled `<timestamp> • <client>` (pytest /
  jupyter / etc.). Live monitor's Run ID kept but de-emphasized (still
  copyable for URL bookmarking).
- `docs/_assets/` now bundled into the wheel (was missing — operator-UI
  screenshots wouldn't render on `pip install`ed copies).
- Generator path table (`scripts/generate_reference_docs.py`) updated
  for the 5 moved generated reference pages; pre-commit drift-hook
  regex follows.

### Fixed

- **Test race**: a run-status test helper polled for `RunStarted` then
  read partially-materialised steps; it now waits for the run to
  finalise (`ended_at IS NOT NULL`) before reading.
- **System Designer auto-save**: edits to a fixture silently failed to
  save — the save raised an error that was swallowed, so changes weren't
  persisted. Auto-save now writes the fixture correctly.
- Docs viewer's `/docs/_assets/` path was being gobbled by the
  `{page:path}` catch-all and returning HTML instead of PNGs. Mounted
  as static files before the dynamic route.

## [0.1.2] - 2026-05-19

First installable PyPI release. Both 0.1.0 and 0.1.1 wheels shipped without
`testerkit/data/` due to an over-broad `data` exclude pattern in
`pyproject.toml`, so the bundled pytest plugin failed to import on every
fresh install; those releases are yanked.

### Added

- `verify(...)` and `logger.measure(...)` accept a plain dict for `limit=`
  (coerced via `Limit.model_validate`). Tutorials and examples now use the
  dict form; `from testerkit import Limit` stays available for the model object.
- `verify_requires_limit: bool | None` on `ProfileConfig` — set to `False`
  on a characterization profile to route `verify()` to record-only
  semantics when no limit resolves (instead of `MissingLimitError`).
- `testerkit refs list` / `testerkit refs show <topic>` — stream curated reference
  docs (`tiers`, `verify`, `mocks`, `profiles`) to stdout. CLAUDE.md
  templates now point agents at this CLI instead of baking absolute paths.

### Fixed

- Packaging: scoped the `data` exclude pattern in `pyproject.toml` to
  `/data` (top-level only) so `src/testerkit/data/` ships in the wheel.
- Run outcome stamping is now retry-aware. A test that errors on attempt 1
  and passes on the `testerkit_retry` retry stamps the RUN as `passed`
  (matching pytest-rerunfailures, STDF MIR.RTST_COD, and Jenkins flaky-
  test-handler conventions). The errored attempt's step row stays in
  the run for retest / flake analysis.

## [0.1.0] - 2026-04-15

Initial public release on PyPI as `testerkit`.

### Added

- Pytest-native hardware tests — plain `def test_*` functions with
  fixtures and markers for vector expansion, limit checking, measurement
  recording, retries, and mock injection
- Station / fixture / part / sequence YAML configuration, loaded through a
  single store layer with Pydantic validation
- Instrument fixtures resolved from station config (no `conftest.py`
  boilerplate required)
- `--mock-instruments` mode for hardware-free development
- Parquet result storage with per-step instrument traceability
  (serial, cal due date, firmware)
- DuckDB-backed analytics layer over the Parquet silver/gold layout
- Operator UI (`testerkit serve`) built on NiceGUI
- FastAPI HTTP API and MCP server, with parity between the two
- Capability matching (`testerkit_match`) against an instrument catalog
- CLI: `testerkit init`, `discover`, `station init`, `new-test`, `serve`, `runs`,
  `show`, `instrument list`, `mcp serve`, `setup`
- Optional extras for output formats (`stdf`, `hdf5`, `tdms`, `mdf4`),
  transports (`s3`, `gcs`, `azure`, `sftp`), and integrations (`pymeasure`,
  `ni`, `lxi`, `grafana`, `pdf`, `sbom`)

[Unreleased]: https://github.com/pragmatest-dev/testerkit/compare/v0.7.4...HEAD
[0.7.4]: https://github.com/pragmatest-dev/testerkit/compare/v0.7.3...v0.7.4
[0.7.3]: https://github.com/pragmatest-dev/testerkit/compare/v0.7.2...v0.7.3
[0.7.2]: https://github.com/pragmatest-dev/testerkit/compare/v0.7.1...v0.7.2
[0.7.1]: https://github.com/pragmatest-dev/testerkit/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/pragmatest-dev/testerkit/compare/v0.6.0...v0.7.0
[0.5.1]: https://github.com/pragmatest-dev/testerkit/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/pragmatest-dev/testerkit/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/pragmatest-dev/testerkit/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/pragmatest-dev/testerkit/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/pragmatest-dev/testerkit/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/pragmatest-dev/testerkit/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/pragmatest-dev/testerkit/compare/v0.1.3...v0.2.0
[0.1.3]: https://github.com/pragmatest-dev/testerkit/compare/v0.1.2...v0.1.3
[0.1.2]: https://github.com/pragmatest-dev/testerkit/releases/tag/v0.1.2
[0.1.1]: https://github.com/pragmatest-dev/testerkit/releases/tag/v0.1.1
[0.1.0]: https://github.com/pragmatest-dev/testerkit/releases/tag/v0.1.0
