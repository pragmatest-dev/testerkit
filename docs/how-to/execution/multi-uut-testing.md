# Multi-UUT Testing

TesterKit runs multiple UUTs in parallel, one **site** per UUT (see [Sites](../../concepts/configuration/fixtures.md#sites-parallel-uut-positions)). Each site is isolated, and a shared instrument (one physical DMM or PSU) can drive every site without sites colliding on it. This page shows how to define the sites and run them.

> **Prerequisites.** Single-UUT tests already working against your station — multi-UUT is a layer on top, not a replacement (see [tutorial step 7](../../tutorial/07-real-instruments.md)). A fixture YAML defining at least two sites (template in this page). Instruments that can be channel-shared or one physical instrument per site.

## Creating a Multi-Site Fixture

Define sites in your [fixture YAML](../../concepts/configuration/fixtures.md). Write the wiring once under top-level `connections:`; each entry in `sites:` is one UUT position and states only what differs. A site's 0-based position in the list is its `site_index`:

```yaml
# fixtures/dual_board.yaml
stations: [my_station]
uut_resource_name: /dev/ttyUSB0      # fixture-level default
connections:                         # shared; the left site's channels
  vout:
    instrument_role: dmm
    instrument_channel: "1"
    uut_pin: VOUT
  vin:
    instrument_role: psu
    instrument_channel: "1"
    uut_pin: VIN
sites:
  - name: left
  - name: right
    uut_resource_name: /dev/ttyUSB1  # overrides the fixture's
    connections:                     # changes only the fields it names
      vout:
        instrument_channel: "2"
      vin:
        instrument_channel: "2"
```

A connection's name is its key under `connections:`; an inner `name:` is a load error. `instrument_role` names a role in the station's `instruments:`; the old key `instrument:` is a load error. A site entry under a shared key overrides only the fields it names, so `right.vout` is `dmm`, `VOUT`, channel `"2"`. A site entry under a key the shared `connections:` lacks is a connection that site alone has; it must be complete (`uut_pin` or `net`, and `instrument_role`).

`uut_resource_name:` is a UUT control connection string (a COM port, a USB serial number). It is optional; set it when your test code talks to the UUT directly (e.g. to read a serial number over a debug UART) rather than only through instruments. A site that omits it uses the fixture's value. The old key `uut_resource:` is a load error.

`parts:` and `stations:` on the fixture list the part and station definitions it fits; see [How one fixture is chosen](../../concepts/configuration/fixtures.md#how-one-fixture-is-chosen).

The `name:` on each site is optional; omit it and the site is referred to as "site N" by its index. Sites run in parallel. The per-site `instrument_channel` values route each site to its own channel on a shared instrument.

## Running Multi-UUT Tests

A fixture with 2+ sites runs its sites in parallel:

```bash
pytest tests/ \
  --fixture=dual_board \
  --station=stations/my_station.yaml \
  --uut-serials 0=SN001,1=SN002
```

The fixture is chosen once, by the orchestrator (the process you start; it spawns one worker subprocess per site, as in [tutorial Step 13](../../tutorial/13-parallel-testing.md#launching-a-parallel-run)), before any site starts: `--fixture`, then the active profile's `fixture:`, then the project's `default_fixture`, then the only fixture that fits. The orchestrator passes its choice to each worker as `--fixture`, so no worker chooses or prompts again. See [How one fixture is chosen](../../concepts/configuration/fixtures.md#how-one-fixture-is-chosen).

The sites are the parallelism, so pytest-xdist workers (`-n 2`, on the command line or in `addopts`) with a fixture of several sites stop the run before any site starts: run with `-n 0`, or one site with `--site`.

### CLI Options

| Option | Description |
|--------|-------------|
| `--fixture` | Fixture id or path (a fixture with 2+ sites → parallel sites) |
| `--uut-serial` | One serial, for a single-site run; with several sites it stops the run and names `--uut-serials` |
| `--uut-serials` | Per-site assignment — positional (`SN001,SN002`), by index (`0=SN001,1=SN002`), or by name (`left=SN001,right=SN002`); see [Serial Assignment](#serial-assignment) |
| `--site` | Target one site, by index or name, for a single-process run — useful for debugging one UUT position in isolation. Setting `--site` always runs single-process, even against a multi-site fixture; pair it with `--uut-serial` for that site's identity, not `--uut-serials` (see below). |
| `--mock-instruments` | Use mock instruments (each site has its own, and they take turns like real ones) |

## Serial Assignment

`--uut-serials` takes one string, auto-detected as one of three forms. All three need a serial for every site the fixture declares, or the run fails at launch with `No UUT serial for site N`. You cannot leave a declared site idle for one launch; the fixture's `sites:` list is what defines which sites exist for every run against it.

**Positional** — no `=`, one serial per site in list order (first serial → `site_index 0`):
```bash
--uut-serials SN001,SN002
```
Requires the serial count to match the site count exactly — positional means "all of them, in order."

**Indexed** — `site_index=serial` pairs, any order:
```bash
--uut-serials 0=SN001,1=SN002
```

**Named** — `site_name=serial` pairs, resolved against each site's `name:` in the fixture YAML:
```bash
--uut-serials left=SN001,right=SN002
```
Requires every site referenced by name to actually have a `name:` set — a token that doesn't parse as an integer is matched against `name:` only, never against the index. Against a fixture with unnamed sites this fails with `'left' not in fixture's site list (known: [0], [1]).` Use the indexed form (`0=SN001,1=SN002`) for fixtures whose sites have no `name:`.

A single `--uut-serials` string is positional **or** keyed, never both — any `=` in the string switches every entry to keyed parsing, so `SN001,1=SN002` is a parse error rather than a silent partial match.

**Single serial:** Using `--uut-serial` with multiple sites is an error that names `--uut-serials`; each site records its own serial.

## Reading Per-Site Results

After a multi-UUT run, the terminal shows a per-site summary:

```text
============================================================
Multi-UUT Results
============================================================
  site[0]: PASS  1 passed in 2.34s
  site[1]: FAIL  1 failed in 2.51s
============================================================


======================= 2 sites: 1 passed, 1 failed in 2.55s =======================
```

### Execution Timeline

The results UI includes an "Execution Timeline" tab for multi-UUT runs, showing a Gantt chart of step execution across sites. This visualizes:

- Parallel execution across sites (time savings vs sequential)
- Per-step duration and outcome
- Speedup factor (sequential estimate / parallel time)

Access via: `testerkit serve` then navigate to a multi-UUT result detail page.

### Parquet Data

Each measurement row includes `site_index` and `site_name` columns for multi-UUT runs. Query with DuckDB:

```sql
SELECT site_index, site_name, step_name, m.outcome, m.value
FROM read_parquet('<data_dir>/runs/**/*.parquet'), UNNEST(measurements) AS t(m)
WHERE record_type IN ('step', 'vector')
  AND site_index IS NOT NULL
ORDER BY site_index, step_index
```

Per-run parquet files live under `<data_dir>/runs/runs/{date}/{timestamp}_{run_id8}_{serial}.parquet`. `<data_dir>` is the active project's data dir — resolved from `--data-dir` → project `testerkit.yaml` → `TESTERKIT_HOME` → platform default. See [reference/parquet-schema.md](../../reference/data/parquet-schema.md) for the column shape and the `record_type` discriminator (`run` / `step` / `vector`); measurements are nested under the vector rows, and under the step row for a test with no sweep, so filter on `record_type IN ('step', 'vector')`.

### Events

`site_index` and `site_name` are recorded when each worker starts its run, so renaming a site in the fixture YAML later does not change what a historical run's rows say.

See [event-types reference](../../reference/data/event-types.md) for the full field list on each event.

## Sharing One Instrument Across Sites

When two sites map to the same instrument role, TesterKit connects it once and lets every site use it safely. A test reserves the shared instruments it takes as arguments before its setup fixtures run and releases them after its teardown has finished, so two sites never talk to one at the same time and a fixture's teardown can still use it. A test reserves once for the whole step: every sweep value (`testerkit_sweeps`, `@pytest.mark.parametrize`, a sequence step's `sweeps:`) and every retry of it, released after the last one's teardown, so no other site gets in between two values. Values reserve together only when they run one directly after another; when other tests run between two values of one step (a class with `testerkit_sweeps` runs every test once per condition), the instrument is released after each run and reserved again. A failed, skipped, deselected or stopped value neither keeps the reservation past the step nor gives it up early: a failure or skip in the middle lets the remaining values run under it, and `-x` or a stop releases it. If another site holds one, the test waits until that site releases it; the wait has no time limit and stopping the run ends it. After a call to a shared instrument was interrupted (a timeout or Stop), the next call to that instrument waits until the driver has finished the first one. A test does not wait for another site once it is running, and a test that is skipped takes nothing and never waits.
A test takes an instrument by naming its role as an argument. `pins`, `routes` and `fixture_manager` take every instrument and every switch channel of the test's own site; the connections a `testerkit_connections` marker names take theirs. A test that uses a fixture takes what that fixture takes. Two roles that name the same resource share one reservation. A test reserves everything it takes together: if another site holds any of it, the test gives back what it had taken and waits holding none of the rest, so it never keeps an instrument from the others while it waits for one more. Taking what you already hold, a class's instruments included, never waits. A test class keeps from its first test to its last, and releases after its last teardown, only what it names: the roles in `@pytest.mark.usefixtures("psu")` and what its `scope="class"` fixtures of yours take (as an argument, through `usefixtures`, `autouse`, another fixture, or `pins` / `fixture_manager`). Its tests reserve the rest themselves, so another site can use those instruments between two tests of the class, and no other site changes what the class keeps. A class that names nothing reserves per test. You write your test as in the single-UUT case, taking the instruments you use by name.

A sequence keeps instruments for all its steps with `reserve: [psu]` at the top of its file: a launched sequence keeps them for the whole run, a called one for the steps of the call (once per pass of a swept call). The steps inside reserve what they take themselves and never wait for what the sequence already keeps; another site cannot use a reserved instrument between two steps. The reservation starts before the sequence's `setup:` and ends after its `cleanup:`, a stopped run's cleanup included. Nothing is added automatically, not even what `setup:` and `cleanup:` use, so list every instrument that must not change between the steps. When the sites share an instrument that a `setup:` or `cleanup:` step uses and `reserve:` does not name, a warning before the run says so.

**Keep and take in one order.** A class's `usefixtures`, a sequence's `reserve:` and a call keep an instrument while the steps inside take others. If one place keeps `dmm` while a step takes `psu`, and another keeps `psu` while a step takes `dmm` (or a longer loop such as `dmm`, `psu`, `scope`, `dmm`), two sites could wait for each other for ever. The run stops before anything connects and names both places. A whole switch counts as keeping every one of its channels. Fix it by making every place keep and take in the same order, or by keeping all of them at the outer place.

**Runs on one machine wait for each other in the same way.** A run that keeps and takes instruments in an order opposite to a run that is already running on the machine waits, before it takes anything, for that run to end. It says which run (when it started and the instruments) and waits without a time limit; Ctrl-C ends the wait. Runs whose orders agree run side by side. A run that crashed never makes another wait.

**Take your instruments by name.** When the sites share an instrument, a test that takes `instrument` or `instruments` is refused: they reach any instrument while the test runs, so nothing can be reserved for them in advance. The run stops before any site starts and lists every such test, the shared roles and the fix (`def test_x(dmm, psu)` instead of `def test_x(instrument)`). A separate pytest run on the same PC that uses a shared instrument takes turns with the sites too: while a site holds the instrument, that run waits (or, with a zero wait, fails naming the site that holds it), and the sites wait for it. Sites take turns on an instrument when they use the same role name for it; give shared instruments one role name. When a role is shared by name, every other role of the station at the same address is served with it, each with its own driver, so a site that holds one and asks for the other never waits for itself. Roles with different names for one resource that no site shares by name are still treated as shared by this refusal and these checks, but each site connects such an instrument itself, and the sites take turns through the lock file of the address. Reaching a shared instrument or route the test did not take while it runs (`request.getfixturevalue("dmm")` in the test or a fixture, or `pins`, `routes` or `fixture_manager` requested late) fails at once with the same advice; asking for another role name of an instrument the test already holds is allowed. A run with one site is not affected.

**Do not keep a shared instrument in a module, package or session fixture.** When the sites share an instrument, a fixture of yours with `module`, `package` or `session` scope that takes it (directly, through another fixture, or through `pins` / `fixture_manager`) is refused too: between two tests another site could change the instrument and the next test would measure wrongly with no warning. The run stops before any site starts and lists every such fixture, its scope, the shared instrument, the tests that use it and the fix; when a test also takes `instrument`, both refusals are reported together. Fix: give the fixture `scope="class"` and use it from a test class (the class keeps the instrument until its last teardown), or set it up in each test. Sharing is judged by resource, so two role names for one instrument count. TesterKit's own fixtures are never refused.

TesterKit connects a shared role the selected tests take, checks its identity and judges its calibration before any site starts. Each site records the identity check for the shared instruments it uses. If any shared instrument is not the one its role declares, every site stops before step 1 with the same message, and the calibration check and the switch recovery are skipped. A site that finishes disconnects only itself; the shared instrument stays connected for the others.

A mock instrument that the sites share takes turns like a real one: a step that takes it waits while another site's step holds it, and opening all routes of a mocked switch is refused while another site has one reserved or closed. Each site keeps its own mock, so a method you fake on one site never reaches another. Nothing is connected or locked for a mock, so it never blocks a real instrument or another run.

## Channel Streams Per Site

Each site writes its own channel streams. Sites that write the same channel name with the same wiring in one run are one stream per site: each counts its own `sample_offset` from 0, so no site's samples are dropped, and every `channel://` link names its site. The site is its name when the fixture names its sites, else its index; renaming a site starts a new stream. Filter a channel query or page with `site=`; see [Querying channels](../data/querying-channels.md#one-name-several-wirings). The [live page](../../reference/operator-ui/live.md) shows one Channels row per site and stream.

## Sharing One Switch Across Sites

When connections on more than one site carry a [`route`](../../concepts/configuration/fixtures.md#switched-routing) through the same switch, each closed channel is owned by the site process that closed it, across processes:

- A test reserves the channels of its routes before it starts, so a test whose channel another site holds waits, with no time limit, before it starts. Routes that share no channel run side by side. The route closes its relays on first use and finds its instrument and channels already reserved.
- `open_all` on the switch is refused while another process owns channels; the error lists each channel and its owner. Your own routes open at the end of the test, so no `open_all` is needed.
- A test that takes the switch role as an argument holds the whole switch: it waits for other sites' routes to finish, and their routes wait for it. The wait has no turn order: while other sites keep closing channels back to back, the whole-switch test can be passed over until their steps pause. Two roles that name one switch never refuse each other.
- If a site process dies with channels closed, TesterKit opens them at once and logs which site left them. A failed open is retried at the next route on the switch, and a stopping run opens everything still closed. A new session opens every orphaned channel on a switch its selected tests take, before step 1.

The keys are file locks on one PC, and two PCs on the same matrix do not see each other. When the switch is a shared instrument, TesterKit holds those same file locks for the sites, so a separate run on the same PC that uses the switch waits for them, and the sites wait for it. A `close_channels` call you make on the switch yourself is not checked. Details: [What protects a switch](../../concepts/configuration/fixtures.md#what-protects-a-switch).

## Stopping a Multi-Site Run

Stopping a run and ending it without its cleanup are two different actions.

**Stop (Ctrl-C or SIGTERM).** The first stop acts at once, without confirmation, and reaches every site at once. A test that is running is interrupted once, by Ctrl-C: its own `finally:` blocks finish, then the run stops. A later Ctrl-C does not interrupt it again, and a test that catches the Ctrl-C does not keep the run going: no further test starts. The run then waits, with no time limit, until each site has finished its cleanup: fixture teardowns run, instruments are disconnected and the results are saved. Pressing Ctrl-C again does not skip any of it, and a Ctrl-C that arrives while a teardown is running lets that teardown finish before the run stops. Every press, the first included, prints what each site is doing (its test or teardown by name, with or without `pytest -v`, or `finished`), which site holds each shared instrument, and how to end the run now. The exit code is 2 and each site's run is `TERMINATED`. A cleanup that hangs stays until you end the run, and in CI until the job's own timeout does.

**End now (`Ctrl-\` or SIGQUIT).** `Ctrl-\` ends the run at once: each site disconnects its instruments, its run is recorded `ABORTED`, and the rest of its cleanup is skipped. A site still running after `multi_site.child_grace_seconds` (default 5) is killed. Instruments can be left on, so use it when a cleanup hangs and the rig is yours to inspect. The same signal sent with `kill -QUIT <pid>` to the run's process, for a run without a terminal, ends the sites too. The same holds for a run with one site.

A press counts for nothing: there is no limit on stops and no time window, and a Ctrl-C that the terminal delivers to the run and to every site is one stop.

On Windows a stop ends the sites at once, without their cleanup, and there is no `Ctrl-\`.

### When whatever started the run is gone

A run also stops, the same way and with its cleanup, when what started it is gone. This holds for a run with one site and with several. A question asked during cleanup stays open: answer it from the operator UI or with `testerkit dialogs answer` in another terminal. There is no time limit.

| What happened | The run's message |
|---|---|
| The terminal was closed: the window, a dropped ssh connection, a killed `tmux` session, or the shell that started a background job left | `stopped: the terminal was closed` |
| `testerkit serve`, which started the run, ended or was killed | `stopped: testerkit serve, which started this run, has ended` |
| The AI assistant's MCP server, which started the run, ended or lost its connection | `stopped: the assistant that started this run has gone` |
| The main process of a multi-site run was killed (each site's run) | `stopped: the process that started this site has ended` |

A run you stop yourself says `stopped with Ctrl-C` or `stopped by the system (SIGTERM)`.

A run in a terminal says so at its start: `testerkit: closing this terminal stops the run; its cleanup still runs`. A run whose terminal is gone writes no more output; its results are saved as usual.

- **Detached `tmux`, a minimized or frozen window** change nothing: the terminal still exists.
- **`nohup pytest ... &`** goes on when the terminal closes, because you asked for that.
- **A dropped ssh connection** reaches the run only when the ssh server notices it. Set `ClientAliveInterval` on the server, or start long runs from the operator UI or inside `tmux`.
- **A run started by an assistant in an editor** ends when the editor window is reloaded, since that ends the MCP server. Start a run that must survive a reload in a terminal, or from a `testerkit serve` that runs in one.
- **A killed main process takes the shared instruments' connections with it**, so the sites' cleanup cannot reach them and an output can stay on. The run's message names the sequence cleanup steps that broke. The same holds for a run that is itself killed with `kill -9`: nothing can run its cleanup.

All of this is tried on Linux only. macOS and Windows are untested, a closed console window on Windows included.

## Debugging Failures

### Environment Variables

Inside a site's test process these identify the UUT, so your test or a serial-port helper can read them (see also [reference/cli.md → Environment variables](../../reference/cli.md#environment-variables) for the full platform-wide list):

| Variable | Description |
|----------|-------------|
| `TESTERKIT_UUT_SERIAL` | UUT serial for this site |
| `TESTERKIT_UUT_PART_NUMBER` | UUT part number (shared across sites) |
| `TESTERKIT_UUT_REVISION` | UUT revision (shared across sites) |
| `TESTERKIT_UUT_LOT_NUMBER` | UUT lot / batch (shared across sites) |

### Viewing Per-Site Output

When output is piped or logged (not a terminal), site stdout is prefixed with `[site:N]`:

```text
[site:0] PASSED test_voltage
[site:1] FAILED test_voltage - AssertionError: 3.2 < 3.0
```

In a terminal the orchestrator shows one live row per site instead (the site's name, a mark per finished test, done/total, the failed count) and asks each site's operator questions at its keyboard, labelled with the site's name (`[left] Connect the probe?`), one at a time, oldest first. The worker sites have no keyboard. Another answerer (the operator UI, `testerkit dialogs answer`, an agent) can still answer first; the orchestrator then drops that question. The run ends with the `Multi-UUT Results` block and a final line counting the sites by outcome.

### Common Issues

**One site fails:** The other sites keep running to the end. The `Multi-UUT Results` block marks the failed site `FAIL`, and the run exits non-zero.

**One serial for several sites:** `--uut-serial` with a multi-site fixture stops the run before any site starts; give each site its own serial with `--uut-serials`.

**`--site` with `--uut-serials` is refused:** `--site` always runs single-process against the one site you named, so give that unit's serial with `--uut-serial`. When `--uut-serials` comes from the project's `addopts`, `--site` with `--uut-serial` overrides it.

**Sparse launches aren't supported yet:** every site the fixture config declares needs a serial in `--uut-serials` (or all sites share one `--uut-serial`). There is no way to launch a parallel run that leaves some configured sites out and only exercises a subset — target one site at a time with `--site` instead.

**Shared instrument is the bottleneck:** Sites queue for a shared instrument — check the Execution Timeline to see whether sites are waiting on instrument access.

**Orphaned site processes:** On normal teardown or after a stop, TesterKit ends every site subprocess automatically (see [Stopping a multi-site run](#stopping-a-multi-site-run)). A hard kill (e.g. `kill -9` on the parent) bypasses this cleanup and can leave orphaned site processes behind.


## See also

- [CLI reference](../../reference/cli.md) — every flag and environment variable used on this page
- [Configuration reference → Fixture YAML](../../reference/configuration.md#fixture--fixturesidyaml) — field-by-field `sites:` / `connections:` schema
- [Fixtures concept](../../concepts/configuration/fixtures.md) — shared connections, per-site overrides, fixture choice, switch protection
- `examples/12-parallel-sites/fixtures/dual_site_bench.yaml` — a working two-site fixture
- [Operator UI → Results detail](../../reference/operator-ui/results/detail.md) — the Execution Timeline tab in the browser
- [Event types reference](../../reference/data/event-types.md) — full field list for `SiteStarted` / `SiteCompleted` / `SessionStarted` / `RunStarted`

**Related quadrants:**

- [Concepts → Execution](../../concepts/execution/index.md) — concepts entry point for this category
- [Reference](../../reference/index.md) — reference entry point for this category
- [Integration](../../integration/index.md) — integration entry point for this category
- [Tutorial](../../tutorial/index.md) — tutorial entry point for this category
