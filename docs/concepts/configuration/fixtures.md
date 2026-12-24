# Fixtures

A **fixture** in TesterKit is a YAML file at `fixtures/<name>.yaml` that maps UUT pins to station instruments. It's the bridge that lets a test say "measure the voltage at pin `VOUT`" without knowing which DMM channel `VOUT` happens to be wired to on this particular bench.

> **Naming collision.** "Fixture" overloads. Throughout this page, "fixture" means **hardware test fixture** — the YAML pin-map. When the test signature has `def test_x(pins, dmm, verify): ...`, the names `pins`, `dmm`, `verify` are **pytest fixtures** — Python objects the [pytest plugin](../../reference/pytest/fixtures.md) synthesizes (in part from your hardware fixture YAML). When this page needs the pytest sense it says "pytest fixture".

## What fixtures model

Three things have to line up before a test can measure anything:

1. The **part** declares pins (`VIN`, `VOUT`, `GND`) and their measurable characteristics (output voltage, current draw, etc.).
2. The **station** declares instruments by role (`dmm`, `psu`, `eload`) and where each is physically connected (a VISA address, a serial port).
3. The **fixture** declares which station instrument (and channel) is currently wired to which part pin.

```mermaid
%%{init: {'flowchart': {'curve': 'stepBefore'}}}%%
flowchart LR
    subgraph Part
        VIN[VIN]
        VOUT[VOUT]
    end

    subgraph Fixture
        F_VIN["VIN → psu.1"]
        F_VOUT["VOUT → dmm"]
    end

    subgraph Station
        PSU[psu]
        DMM[dmm]
    end

    VIN --- F_VIN
    VOUT --- F_VOUT
    F_VIN --- PSU
    F_VOUT --- DMM
```

The fixture is the only piece that changes when you move a board from one bench to another. The part stays the same (it's the device). The station stays the same (it's the bench). The fixture re-maps which pins are on which channels — and every test runs unchanged.

This is also what makes a measurement traceable: every value flows through a named fixture connection (`VOUT`, not `dmm channel 1`), and the recorded measurement row carries the UUT-side pin and, whenever a fixture is chosen and the pin has a connection, the fixture connection name. Six months later you can ask "which board's `VOUT` was reading 3.5 V?" — the pin and connection fields are the fields you filter on.

## When you need a fixture

| Setup | Fixture? |
|---|---|
| One UUT, one bench, you remember which instrument is on which pin | Optional: the `dmm` / `psu` per-role pytest fixtures from your station YAML are enough |
| Multiple parts on the same bench, or one part across multiple benches | Required: the pin-map is what lets the test code stay portable |
| Multiple UUTs running in parallel | Required: see [Multi-UUT scaling](#multi-uut-scaling-sites-shared-instruments-switching) |
| Production traceability: every measurement records its UUT-side pin and signal path | Required: a chosen fixture supplies the `fixture_connection`, `instrument_role` and `instrument_channel` fields on the parquet row (see [How a measurement reaches the row](#how-a-measurement-reaches-the-row)) |

A run asks for a fixture only when a selected step needs one: its test takes the `pins` or `fixture_manager` pytest fixture, or carries `testerkit_connections` in the form that names connections or uses `"all"` channels. A part never forces a fixture: the `testerkit_characteristics` marker alone does not ask for one, and a test that iterates connections under it with no fixture chosen fails with an error saying so. A run whose steps need none never loads a fixture. See [How one fixture is chosen](#how-one-fixture-is-chosen).

For development without any fixture, see [Mock mode](../../how-to/configuration/mock-mode.md) and the per-role auto-fixtures in [TesterKit fixtures](../../reference/pytest/fixtures.md#per-role-auto-fixtures).

## Data model

A fixture YAML loads into a [`FixtureDefinition`](../../reference/data/models.md#fixturedefinition). The file name is the fixture's id (`fixtures/power_board_bench.yaml` is `power_board_bench`); an `id:` key is an error. Two top-level shapes:

- **Single-UUT**: `connections:` directly on the fixture
- **Multi-UUT**: `sites:` with one [`FixtureSite`](../../reference/data/models.md#fixturesite) per UUT position, on top of shared `connections:`

Both share the same [`FixtureConnection`](../../reference/data/models.md#fixtureconnection) shape underneath.

### `FixtureDefinition` fields

| Field | Description |
|---|---|
| `name` | Optional display name |
| `base` | Optional. The fixture definition this one builds on; see [A fixture built on another](#a-fixture-built-on-another) |
| `parts` | Optional list of part definition names this fixture wires (a part family is a definition name in the list). Every `uut_pin` in the fixture must exist on every listed part. Omitted = any part. An empty list is a load error. |
| `stations` | Optional list of station definition names (file names under `stations/`) this fixture can be wired to. A chosen station that is not in the list, and has no listed station among its `base:` chain, stops the run with one error naming the list (see [How one station is chosen](stations.md#how-one-station-is-chosen)). Omitted = any station. An empty list is a load error. |
| `uut_resource_name` | Optional UUT-side connection string (a COM port, USB serial number, etc.) for tests that talk to the UUT directly |
| `connections` | Named UUT-pin to instrument-channel pairings. Single-UUT shape; on a multi-site fixture, the connections every site shares. |
| `sites` | Ordered list of UUT positions. Each site states only what differs from the shared `connections`. |
| `serialized`, `manufacturer`, `model`, `revision` | Optional description of the physical fixture. `serialized: true` marks a fixture whose physical copies each carry a serial label. A run records `fixture_manufacturer` and `fixture_model`. |
| `driver`, `resource_name`, `instruments` | Optional. Make the fixture active: a controller of its own and built-in instruments. See [Serialized and active fixtures](#serialized-and-active-fixtures). |
| `description` | Free-form documentation |

The retired keys `part_id`, `part_family`, `part_revision` and `uut_resource` are load errors that name the replacement (`parts:` and `uut_resource_name:`). A part's revision is checked on the part, not the fixture.

### `FixtureConnection` fields

A connection is the addressable unit: one UUT-side signal path. Its name is its key under `connections:`; an inner `name:` is a load error.

| Field | Description |
|---|---|
| `instrument_role` | Role of the instrument: a key in the station's `instruments:`, or in the fixture's own [`instruments:`](#serialized-and-active-fixtures). Required. The old key `instrument:` is a load error. |
| `instrument_channel` | Channel on the instrument (`"1"`, `"CH2"`, `"ai0"`) |
| `instrument_terminal` | Physical terminal on the channel (`hi`, `lo`, `sense_hi`, `sense_lo`, `signal`). Optional. |
| `uut_pin` | Part pin this connection is wired to (must match a `pins.<name>` key on every part the fixture lists) |
| `net` | Schematic net name. Alternative to `uut_pin` when matching by net rather than physical pin. |
| `function` | Optional [`MeasurementFunction`](capabilities.md#measurementfunction) the connection is for. See [Two connections on one pin](#two-connections-on-one-pin). |
| `route` | Optional `SwitchRoute` for switched signal paths: `switch_role` (station role of the switch), `channels` (crosspoints to close) and `settling_ms` (wait after closing, default 0). The old key `switch:` is a load error. See [Switched routing](#switched-routing). |
| `description` | Free-form documentation |

Run `testerkit fixture list` to list the fixtures in a project and `testerkit fixture show <name>` to print one merged with the definitions it builds on. `show` prints `fixture: <id>`, then the YAML, which leaves out `base:`. For a fixture that builds on another, a comment naming each file it merged follows the id line, for example `# bench_07 (fixtures/bench_07.yaml), built on base_bench (fixtures/base_bench.yaml)`. A second comment line names the folder those paths are relative to: the project folder, or the current folder when no `testerkit.yaml` is found. A file that fails to load is listed as `<name>  (problem: <file>: <field>: <what is wrong>)` and the command exits 0. The same data is served at `GET /api/fixtures` and `GET /api/fixtures/{id}`.

## Single-UUT shape

The simplest fixture: each UUT pin gets one connection, one instrument, one channel.

```yaml
# fixtures/simple_bench.yaml
name: "Power Board Test Fixture"
parts: [power_board]
stations: [bench_1]

connections:
  VIN:
    uut_pin: VIN
    net: VIN_5V
    instrument_role: psu
    instrument_channel: "1"
    instrument_terminal: hi
  VOUT:
    uut_pin: VOUT
    net: VOUT_3V3
    instrument_role: dmm
    instrument_channel: "CH1"
  GND:
    uut_pin: GND
    instrument_role: psu
    instrument_channel: "GND"
```

A test addresses each connection by its `uut_pin` through the `pins` [pytest fixture](../../reference/pytest/fixtures.md#pins--session):

```python
def test_output_voltage(pins, verify):
    pins["VIN"].set_voltage(5.0)
    pins["VIN"].enable_output()
    verify("output_voltage", pins["VOUT"].measure_voltage())
```

`pins["VIN"]` returns the `psu` instrument (because the fixture says `VIN` is on role `psu`), or a routed proxy when the connection has a [`route`](#switched-routing). TesterKit does not drive the instrument for you: the driver call decides what it measures, and `pins[...]` does not pass the channel to it. `pins.channel("VIN")` returns the connection's `instrument_channel` (`"1"`), or `None` when the connection has none. Pass it to your own driver call when the driver wants one:

```python
def test_output_voltage(pins, verify):
    channel = pins.channel("VOUT")
    verify("output_voltage", pins["VOUT"].measure_voltage(channel))
```

(`measure_voltage(channel)` is your driver's signature, not a TesterKit method.) To reach a connection by its name instead of its pin, use the [`fixture_manager` pytest fixture](../../reference/pytest/fixtures.md): `get_instrument_for_connection(name)` and `get_channel_for_connection(name)`.

## Worked example

A complete single-UUT setup, four files:

```yaml
# parts/power_board.yaml
name: "Power Board"
pins:
  VIN:  {designator: "J1.1", type: power}
  VOUT: {designator: "J1.3", type: signal}
  GND:  {designator: "J1.2", type: ground}
characteristics:
  output_voltage:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
    bands:
      - value: 3.3
        accuracy: {pct_reading: 5}
```

```yaml
# stations/bench_1.yaml
name: "Bench 1"
instruments:
  psu:
    type: psu
    driver: drivers.my_psu.MyPsu        # your own driver class
    resource_name: "GPIB0::5::INSTR"
  dmm:
    type: dmm
    driver: drivers.my_dmm.MyDmm        # your own driver class
    resource_name: "TCPIP::192.168.1.100::INSTR"
```

```yaml
# fixtures/power_board_bench.yaml
parts: [power_board]
connections:
  VIN:
    uut_pin: VIN
    instrument_role: psu
    instrument_channel: "1"
  VOUT:
    uut_pin: VOUT
    instrument_role: dmm
  GND:
    uut_pin: GND
    instrument_role: psu
    instrument_channel: "GND"
```

```python
# tests/test_power_board.py
def test_output_voltage(pins, verify):
    pins["VIN"].set_voltage(5.0)
    pins["VIN"].enable_output()
    verify("output_voltage", pins["VOUT"].measure_voltage())
```

Run it:

```bash
pytest tests/ \
  --station=stations/bench_1.yaml \
  --fixture=power_board_bench \
  --uut-serial=SN001
```

The recorded measurement row carries `characteristic=output_voltage` (from the part spec, by matching the measurement name) and `uut_pin=J1.3` (the `designator` of pin `VOUT` in the part). `fixture_connection`, `instrument_role` and `instrument_channel` come from the pin's connection, as shown in [How a measurement reaches the row](#how-a-measurement-reaches-the-row).

## Two connections on one pin

A fixture holds one connection per `(pin, function)`. Two connections on one pin that both omit `function:`, or that give the same one, are a load error naming both:

```text
connections `vout_a` and `vout_b` both wire pin `VOUT` with no `function:`
```

To wire one pin to different instruments for different measurements, give each connection its own `function:`:

```yaml
# fixtures/power_board_two_functions.yaml
connections:
  vout_dc:
    uut_pin: VOUT
    function: dc_voltage      # DMM measures the DC level
    instrument_role: dmm
  vout_ac:
    uut_pin: VOUT
    function: ac_voltage      # Scope captures the ripple
    instrument_role: scope
    instrument_channel: "1"
```

How a lookup picks among them:

- A characteristic with a `function` takes the connection with the same `function`. Connections whose `function` differs are skipped. If none match exactly, a connection with no `function` serves.
- A characteristic with no `function` considers every connection on the pin, whether or not it carries a `function`. One connection on the pin serves it; two or more are ambiguous.
- More than one candidate is an error naming the candidates, and the fix line says to add `function:` or give the characteristic one. Entry order in the YAML never decides.

`pins["VOUT"]` has no function to match on. With two connections on `VOUT`, it raises the same error; reach each by connection name through `fixture_manager`, or iterate `connections` under `testerkit_characteristics`, which carries the characteristic's `function`.

## A fixture built on another

`base:` names another fixture definition to build on, the same way [stations](stations.md#a-station-design-built-on-another) and [parts](parts.md) do:

```yaml
# fixtures/rail_bench.yaml
connections:
  VIN: {uut_pin: VIN, instrument_role: psu}
  GND: {uut_pin: GND, instrument_role: dmm}
```

A variant of it:

```yaml
# fixtures/rail_bench_hv.yaml
base: rail_bench
connections:
  VIN:
    uut_pin: VIN
    instrument_role: hv_psu     # replaces the base's VIN connection whole
  GND: null                     # removes the base's GND connection
```

`connections` merge by name: an entry the variant names replaces the inherited one whole, a new name is added, and `name: null` removes an inherited connection (removing a name the base lacks is an error). Any other key the variant states replaces the base's, and `key: null` clears an inherited key. The id comes from the variant's file name.

## How a measurement reaches the row

Two paths put fixture fields on the measurement row.

**Direct `pins[...]` access**, the test above:

1. `pins["VOUT"]` returns the `dmm` instrument. Its `measure_voltage()` runs on the driver you configured.
2. `verify("output_voltage", ...)` matches the measurement name against the characteristic `output_voltage` in the part spec. That characteristic is on pin `VOUT`, so the row records `characteristic=output_voltage` and `uut_pin=J1.3`, the part pin's `designator` (see the [worked example](#worked-example)), not the pin key `VOUT`.

When a fixture is chosen and the pin has a connection, the row also gets `fixture_connection`, `instrument_channel` and `instrument_role` from it. Iterating the connections (below) records the connection's `uut_pin` key instead of the part pin's name. A measurement name that matches no characteristic gets none of the fields.

**Iterating connections**: a test that uses the [`testerkit_characteristics` / `testerkit_connections`](../../reference/pytest/markers.md#testerkit_characteristics) markers loops over the fixture connections through the [`connections` pytest fixture](../../reference/pytest/fixtures.md#connections--function) (or `context.connections`). Inside each iteration the row records `fixture_connection`, `instrument_role` and `instrument_channel` from that connection, and `uut_pin` is the connection's `uut_pin` value (the pin key, e.g. `VOUT`), not the part pin's `designator`:

```python
@pytest.mark.testerkit_characteristics(["output_voltage"])
def test_per_pin(connections, dmm, verify):
    for conn in connections:
        verify("output_voltage", dmm.measure_voltage())
```

That is the traceability payoff: parquet rows know which signal path each measurement came through when the test iterates its connections.

**Streams** follow the same rule. A stream an instrument records while a connection of its role is active in a `connections` iteration carries that connection's `instrument_channel` and `uut_pin`, like a measurement. A stream read outside an iteration carries neither. A name read through two wirings (two pins, two instrument channels, or with and without a role) is two streams, each listed and charted on its own. A test that declares its own channel with `channels.declare(...)` (a named, timestamped sample series; see [Choosing a channel verb](../../how-to/data/choosing-a-channel-verb.md)) can pass `instrument_role=`, `instrument_channel=` and `uut_pin=` itself. `channels.write`, `channels.write_many`, `channels.stream` and `stream(...)` take the same `instrument_role=`, `instrument_channel=` and `uut_pin=` keywords, and the stream they write is the name plus those values. A wired `declare` followed by a write with the same keywords is one stream; a write without them is the name's unwired stream. Each stream numbers its samples from 0.

## Multi-UUT scaling: sites, shared instruments, switching

Three independent features scale the single-UUT shape to multiple boards.

### Sites: parallel UUT positions

A **site** is one parallel UUT position on the bench: the same concept STDF calls `SITE_NUM` and NI TestStand calls a "test socket." When the bench has multiple identical positions and you test them in parallel, write the wiring once under top-level `connections:` and list the sites. A site states only what differs:

```yaml
# fixtures/dual_site_bench.yaml — from examples/12-parallel-sites
stations: [bench_dual]
connections:                       # shared; the left site's channels
  vout:
    instrument_role: dmm
    instrument_channel: "1"
    instrument_terminal: hi
    uut_pin: TP_VOUT
    net: VOUT_3V3
  vin:
    instrument_role: psu
    instrument_channel: "1"
    instrument_terminal: hi
    uut_pin: TP_VIN
    net: VIN_5V
sites:
  - name: left
  - name: right
    uut_resource_name: /dev/ttyUSB1
    connections:                   # changes only the fields it names
      vout:
        instrument_channel: "2"
      vin:
        instrument_channel: "2"
```

Each site's connections are the shared ones with that site's changes applied:

- A site entry under a shared key overrides only the fields it names; every other field is the shared connection's. Here `right.vout` is `dmm`, `TP_VOUT`, terminal `hi`, channel `"2"`.
- A site entry under a key the shared `connections:` lacks is a connection that site alone has. It must be complete: `uut_pin` (or `net`) and `instrument_role`. An incomplete one is a load error naming the site and the connection.
- `uut_resource_name` on a site is that site's UUT connection string. A site that omits it uses the fixture's `uut_resource_name`.
- The one-connection-per-`(pin, function)` rule is checked for each site's merged connections.

TesterKit runs each site in parallel; each site's test sees only its own connections. A site's 0-based position in the list is its `site_index`: never authored, always the list position, so there is no field to typo or get out of sync with the actual order. A bare `connections:` with no `sites:` is site_index 0 with no list around it. The list is what makes a fixture multi-site, and its length is the site count; a site exists because it has an entry.

`name:` is an optional human label ("left", "right") for a site that otherwise has no identity beyond its index. It is recorded on every row that site produces at run start, so renaming a site in the fixture YAML later does not change what a historical run's rows say. Fixture loading rejects a bare-integer name (`name: "1"`) and duplicate names: `--site` and `--uut-serials` resolve a token as an index first and a name second, so a numeric name would be unreachable. Use a non-numeric label (`"S1"`, `"pos1"`) for a silkscreen-style number.

A `sites:` list with one entry is not treated as multi-site: the run stays single-process and `pins[...]` resolves that site's merged connections. See [Multi-UUT testing](../../how-to/execution/multi-uut-testing.md) for the operational guide: CLI serial assignment, per-site parquet columns, and the events that carry `site_index` / `site_name`.

### Shared instruments

When multiple sites reference the same instrument role (e.g. both sites' `dmm` connections point at the bench's single DMM), TesterKit treats it as a **shared** instrument. A real instrument connects once and is shared across the parallel site workers; each one calls it as if it owned it. Sites take turns on an instrument when they use the same role name for it. Roles with different names for one `resource_name` are not connected once: each site connects it itself, so give the sites one role name. The refusal and checks described below still treat such roles as shared. Each site connects only the instruments its own tests use. (Under `--mock-instruments`, each worker keeps its own mock but the sites take turns on it as on a real instrument.)

Reservation is per **resource** (the VISA address, COM port, or other connection identifier). A test reserves what it takes before its setup fixtures run and releases it after its teardown has finished, so a fixture's teardown can still use the instrument. It reserves once for the whole step: every sweep value and every retry of it, released after the last one's teardown, so no other site gets in between two values. What a test takes:

- **A role argument** (`def test_x(dmm)`) is that instrument. A switch role is the whole switch.
- **`pins`, `routes` and `fixture_manager`** are every instrument and every switch channel of the test's own site, never the rest of the switch.
- **`connections`** the test names with a `testerkit_connections` marker are those connections' instruments and channels.

A fixture the test uses counts as the test taking what that fixture takes. A test class keeps from its first test to its last, and releases after its last teardown, only what it names: the roles in `@pytest.mark.usefixtures("psu")` and what the `scope="class"` fixtures of yours that its selected tests use take (as an argument, through `usefixtures`, `autouse`, another fixture, or `pins` / `fixture_manager`). Its tests reserve the rest themselves, so another site can use those instruments between two tests of the class. A class that names nothing reserves per test.

When another site holds something the test takes, the test waits, with no time limit, until that site releases it or you stop the run; a test does not wait for another site's instrument or route once it is running. A test that is skipped (`skip`, `skipif`, or a sequence step whose `requires:` is unmet) takes nothing and never waits. Two roles of one station that name the same resource share one reservation, so a test using both never waits on itself, and taking what you already hold never waits. A test that takes several instruments reserves them all together: when another site holds any of them, the test gives back what it had taken and waits holding none of the rest, so it never keeps an instrument from the others while it waits for one more; what a class already keeps stays kept and is never waited for. Two values of one step reserve together only when they run one directly after another: when other tests run between them (a class with `testerkit_sweeps` runs every test once per condition), the instrument is released after each run and reserved again. Roles on separate resources run at the same time. A test that cannot get what it takes is recorded as an error, "resource unavailable", and the run does not read as passed.

Because a test reserves only what it names, **a run whose sites share an instrument refuses a test that takes `instrument` or `instruments`**: they reach any instrument by name while the test runs, so nothing can be reserved in advance. The run stops before any site starts, and the message lists every such test, the shared roles and the fix: take the instruments you use by name (`def test_x(dmm, psu)`). The same goes for reaching a shared instrument or route the test did not take while it runs: `request.getfixturevalue("dmm")` in the test or in a fixture, or `pins`, `routes` or `fixture_manager` requested late. It fails at once with the same advice, naming what to add to the test's arguments. A run with one site shares nothing and is unaffected.

A fixture of yours with `module`, `package` or `session` scope that takes a shared instrument is refused the same way, before any site starts: it would keep the instrument between tests, where another site could change it and the next test would measure wrongly with no warning. The message lists every such fixture, its scope, the shared instrument, the tests that use it and the fix: give the fixture `scope="class"` and use it from a test class, or set it up in each test. When a test also takes `instrument`, both refusals are reported together. TesterKit's own fixtures are never refused, and a run with one site is unaffected.

### Switched routing

For a single instrument fanned out to multiple UUT positions through a relay matrix, add a `route` to the connection:

```yaml
# fixtures/power_board_matrix.yaml
connections:
  vout:
    uut_pin: VOUT
    instrument_role: dmm
    route:
      switch_role: matrix       # station role of the switch instrument
      channels: ["r0c0"]        # crosspoints to close
      settling_ms: 10
```

A route closes on first use. The test reserved the routed instrument and the route's channels before it started, so when it first touches that connection's instrument (through `pins[...]`, `routes.for_pin(...)` or inside a `connections` iteration), TesterKit closes the listed channels without waiting for anyone, waits `settling_ms`, then lets the call through. It opens the route's channels at the end of the test. The switch is your driver: it implements `close_channels(channels)`, `open_channels(channels)` and `open_all()`, and TesterKit calls those.

#### What protects a switch

Closing a relay can connect a supply to a load, so a closed route is owned:

- **Per channel, across processes.** A test reserves the channels of its routes before it starts, and the process that closes a channel owns it. Roles on two stations that name the same physical matrix (the same VISA address or port) share that ownership, so they collide as they should. Routes that do not share a channel run side by side.
- **A conflicting test waits before it starts.** A test whose channel another process has reserved waits, with no time limit, until that process releases it. It never waits partway through the test. The one exception is a channel closed by code outside the test run, such as a script that drives the switch directly: nothing reserved it, so a route that needs it waits inside the test up to the 30-second lock timeout and then fails.
- **Whole-switch use.** A test that takes a (non-mocked) switch role as an argument holds the whole switch for the test. It waits, with no time limit, while another process has a channel reserved or closed, and other processes' routes on that switch wait for it. The wait has no turn order: while other processes keep reserving or closing channels one after another, the whole-switch test can be passed over until their steps pause, so it ends when the other work ends. `open_all` on the switch is refused while another process owns channels; the error lists each channel and its owner. Your own routes need no `open_all`: they open at the end of the test.
- **Teardown opens only your own routes**, by channel. It never calls `open_all`.
- **After a crash**, the dead process's closed channels stay recorded as orphaned. The next route that wants such a channel opens it before closing, and a new session whose selected tests take that switch opens every orphaned channel on it before step 1.
- **A failed open leaves the channels orphaned.** If opening a route fails, its channels are recorded as orphaned and the next user of the switch opens them first.
- **The routed instrument is reserved** for the test too, so no other test uses it while the route is closed.
- **A switch shared across sites is protected by the process that serves it.** The same rules apply, and the serving process holds the same file locks for its sites, so a separate run on the same PC and the sites exclude each other. A departed site's channels are opened at once and logged, a failed open is retried at the next route on the switch, and a stopping run opens everything still closed.
- **A mocked switch, or one with no `resource_name`, is not protected.**

Three limits:

1. Only routes, `open_all` and whole-switch (role fixture) use are gated. A `close_channels` or `open_channels` call you make on the switch yourself goes straight to your driver unchecked, and a driver reached some other way (its own handle, a vendor panel) is not seen at all.
2. Protection covers processes on one PC. Two PCs driving the same matrix do not see each other.
3. Opening an orphaned channel is automatic. If the dead process left that relay closed to hold power on a load, the next session opens it.

## How one fixture is chosen

The fixture is chosen once, before the run starts. The session header prints the result:

```cli
fixture:  power_board_bench   (the only fixture that fits)
```

The order, first match wins:

1. `--fixture <id-or-path>`
2. the active [profile](../../how-to/execution/profiles.md)'s `fixture:`
3. the project's `default_fixture`
4. the only fixture that fits. This tier runs only when a selected step needs a fixture (see [When you need a fixture](#when-you-need-a-fixture)).

```bash
pytest tests/ \
  --station=bench_1 \
  --fixture=power_board_bench \
  --uut-serial=SN001
```

The parenthesis names the tier: `--fixture`, `profile`, `default_fixture`, `the only fixture that fits`, or `chosen at the prompt`. A name that matches no file is an error; an explicit choice never falls back. When `--fixture` and the profile disagree, `--fixture` wins with a warning.

A fixture **fits** when its `parts:` lists the chosen part (or a definition the part builds on with `base:`), its `stations:` lists the chosen station (or one it builds on), every `uut_pin` exists on every part it wires, and every `instrument_role` and `route.switch_role` exists on the station or the fixture. Each name in `stations:` must be a station definition id; an unknown name is a load error naming the fixture and the station, so `testerkit validate` reports it and the run does not start. A chosen fixture that does not fit stops the run with an error naming the fixture, the connection and the missing pin or role. When no fixture fits and a step needs one, the error names that step. When several fit:

- In the `development` test phase the run stops with an error listing them. Pass `--fixture` or set `default_fixture`.
- In other phases the operator is asked "Which fixture is on the bench?"; a headless run stops with the same error.

Stations do not pin a fixture themselves.

## Checking the wiring

A wiring or continuity check on the hardware is an ordinary test step. Nothing is built in beyond the identity checks TesterKit makes when it connects each instrument; `testerkit fixture check` confirms that the files fit (each pin is on the part, each role on the station or fixture), not that the wires are good. Protect it with `on_fail: stop` and make the steps that depend on it require it:

```yaml
# sequences/power_board.yaml
steps:
  - name: wiring
    test: tests/test_wiring.py::test_vin_vout_continuity
    on_fail: stop
  - name: output_voltage
    test: tests/test_power_board.py::test_output_voltage
    requires: [wiring]
```

A failed `wiring` step ends the run before `output_voltage` starts; the steps that did not start are recorded as "Never Ran". See [Sequences](../execution/sequences.md) for `requires:` and `on_fail:`.

## Serialized and active fixtures

Advanced. A fixture with wiring only (everything above) needs none of this. Two additions apply to a fixture that is a physical unit with its own serial label, or one that carries hardware of its own.

### A fixture copy

An asset in `assets/` with a `fixture:` key records one physical copy of a fixture definition:

```yaml
# assets/dual_site_bench_FX-0007.yaml — any file name works
fixture: dual_site_bench
serial_number: "FX-0007"           # quoted: a serial is text
location: Lab A
uut_resource_name: /dev/ttyUSB0
sites:
  right:                           # a site name from the definition's `sites:`
    uut_resource_name: /dev/ttyUSB1
```

Name the copy on the command line, or in the environment as `TESTERKIT_FIXTURE_SERIAL`:

```bash
pytest tests/ --fixture=dual_site_bench --fixture-serial FX-0007
```

- The serial must belong to an asset of the chosen fixture, or of a fixture it builds on with `base:`. An asset of another fixture stops the run with an error naming both.
- A serial no asset has is recorded as given, as a copy with no record yet.
- The asset's `uut_resource_name`, its per-site `uut_resource_name` (keyed by site name; an unknown site name is an error), and its `resource_name` and built-in instruments' `resource_name` / `serial_number` replace the definition's. `resource_name` is allowed only when the fixture definition has a `driver:`; on a fixture with none it is a load error.
- A fixture asset may also record the fixture's own calibration: `cal_due`, `cal_last`, `cal_certificate` and `cal_lab`, the same fields as an instrument asset. They are stored and shown by `testerkit asset show` and set by `testerkit asset cal`; a run does not read them.
- A run records `fixture_serial_number`, `fixture_manufacturer` and `fixture_model`.

`serialized: true` on the definition marks a fixture whose copies carry serial labels. It is descriptive: it does not make `--fixture-serial` required.

### An active fixture

A fixture with `driver:` or `instruments:` is **active**: it has a controller of its own, built-in instruments, or both.

```yaml
# fixtures/load_board.yaml
parts: [power_board]
manufacturer: Acme
model: LB-100
driver: drivers.load_board.LoadBoard     # the fixture's own controller, your class
resource_name: "ASRL/dev/ttyUSB2::INSTR"
instruments:                             # built-in instruments: same role entries as a station's
  eload:
    type: electronic_load
    driver: drivers.eload.MyELoad
    resource_name: "TCPIP::192.168.1.150::INSTR"
connections:
  VOUT:
    uut_pin: VOUT
    instrument_role: eload
```

- **One role namespace.** Fixture roles and station roles share it. A role on both the chosen station and the chosen fixture is a load error naming both files; see [Where an instrument belongs](stations.md#where-an-instrument-belongs).
- **The controller's role is the fixture's id.** Here `load_board`. Its reported model is checked against the fixture's `model`, and (for a `serialized: true` fixture in a phase that requires `fixture_serial_recorded`) its serial against the `--fixture-serial` you gave. A mismatch stops the run like an instrument [identity check](../../tutorial/07-real-instruments.md#identity-check), and so, outside `development`, does a controller that can report its identity and does not answer. The controller connects once, at session start, before any fixture-serial prompt: a serial it reports is recorded as the run's `fixture_serial_number` without a prompt (for a `serialized: true` fixture in a phase that requires `fixture_serial_recorded`; a serial you also give must match it). If it reports none, the phase's policy decides whether you are asked. That first connection is the one your tests use, and it is closed when the session ends or when session start fails.
- **Roles become test arguments** when a station is chosen, whichever way the fixture is chosen: by `--fixture`, a profile's `fixture:` or `default_fixture`, or because it is the only fixture that fits and a step needs wiring. `def test_load(eload, verify)` then works. A test that takes a fixture-owned role when the run did not choose that fixture errors with a message naming the fixture the role belongs to and saying to pass `--fixture` or set `default_fixture`. Taking a role does not choose the fixture.
- **No `sites:`.** An active fixture that has `sites:` is rejected at load: "can't be shared across sites yet". Move the instruments to the station.
- **pytest only.** The Python `connect()` call does not connect a fixture's instruments.

Write the fixture's file from the bench with `testerkit fixture setup NAME`: it scans for the fixture's own controller or ID chip or reader, then scans instruments and asks which are built into this fixture. It refuses a fixture with `base:`; edit that file by hand.

```cli
$ testerkit fixture check load_board --station bench_01 --part power_board --fixture-serial LB-0042
fixture: load_board
  wiring: fits station bench_01
  eload: reachable; identity reported; calibration config, due 2027-01-15 (409 days)
  load_board: reachable; identity reported; calibration none, no date
```

`fixture check` reads the files to check that every connection's pin is on the part and every `instrument_role` is on the station or the fixture; an active fixture is also connected. It exits 1 on any problem. The days remaining depend on the day you run it.

## See also

- [Parts](parts.md) — what pins and characteristics get declared on the UUT side
- [Stations](stations.md) — what instruments and roles get declared on the bench side
- [Capabilities](capabilities.md) — the function / direction / signal model that drives matching (and the `function:` field on connections)
- [Tutorial step 9 — Production ready](../../tutorial/09-production.md) — first hands-on with fixtures + per-test config
- [How-to — Configuring stations](../../how-to/configuration/configuring-stations.md) — the station YAML reference
- [How-to — Multi-UUT testing](../../how-to/execution/multi-uut-testing.md) — sites, shared instruments, parallel workers in practice
- [TesterKit fixtures](../../reference/pytest/fixtures.md) — the `pins`, `instruments`, `instrument`, `fixture_manager`, `connections` pytest fixtures that read this YAML
- [Configuration reference](../../reference/configuration.md) — fixture YAML schema field-by-field
- [CLI reference](../../reference/cli.md#testerkit-fixture-group) — `testerkit fixture list`, `show`, `setup` and `check`
- [How-to — Configuring stations](../../how-to/configuration/configuring-stations.md#a-second-copy-of-the-same-station) — a station copy works the same way as a fixture copy
