---
name: testerkit-stations
description: Use when a user wants to set up the bench — work out which instruments a part needs, plan and check the connections, declare a station's instruments and roles, wire in a bring-your-own driver, discover connected hardware, or route UUT pins to instrument channels with a fixture.
---

# Setting up a station

A station is `stations/<id>.yaml` — the bench's instrument roster, one entry
per role (`psu`, `dmm`, `scope`, ...). The file name is the station id; the
file has no `id:` key, and `name:` is an optional label that defaults to the id. TesterKit ships **no drivers**. Every
`driver:` you write points at a class the user already has — PyVISA, PyMeasure,
a vendor SDK, or a plain class with `connect()`/`disconnect()`.

Don't scaffold a station for a request that doesn't need one — a bare
`verify`/`observe` test needs no instrument at all (`testerkit-tests`).

## 0. No bench yet: plan it with the user

Skip this when the instruments and the wiring are already given. Otherwise do it before
any YAML. Choosing instruments is your own engineering judgment; TesterKit needs nothing
for it.

1. **List what has to be sourced and measured,** from the limits: quantity, range, and the
   accuracy the tightest limit needs. Give the few hardest ones first.
2. **Scan first, then ask about the rest.** `testerkit discover` lists the instruments that
   answer, and `testerkit instrument list` what earlier work in this project described. Show
   what was found and which measurement each could serve, and have the user confirm it is
   theirs to use. A scan sees only what the installed drivers reach, so an empty one does not
   mean an empty bench. Then ask by measurement: "I need to read ground current from 1 µA to
   1 mA. What do you have for that?"
3. **Answer with a choice per measurement:** the instrument, why it is good enough (its
   accuracy against the limit), and what it cannot do. For a gap, say which limits stay
   untested and what kind of instrument would close it. Check a model's accuracy in its
   datasheet when a limit is close; do not quote it from memory.
4. **Propose the connections** as a table (instrument terminal, pin, why) with a small
   drawing. Include the return leads, remote sense, where a current meter breaks the
   circuit, and the capacitors the part's datasheet asks for. Give each supply a voltage and
   current limit that a wrong lead cannot turn into damage. Wait for the user's agreement.
5. **Add each instrument to the project's library,** `instruments/<id>.yaml`, with what it
   can do, not only its make and model: `testerkit-datasheets`, quick entry for a well-known
   model. The next bench starts from it. Then write the station and the fixture (§2, §4)
   from the agreed table.
6. **Let the run guide the wiring with one prompt,** outputs off (`testerkit-interactive`):
   the whole connection list, one per line, and a single Confirm. Not a prompt per lead: a
   click proves nothing, the check in step 7 does. Ask again only where the work has to stop,
   such as a change of wiring between two tests. Keep it in a bring-up sequence, not in every
   run.
7. **Check the wiring before the first real test,** as an ordinary test: low voltage, low
   current limit, one lead's effect at a time. A confirm only says that somebody clicked.
   Collect all readings that can be taken safely before judging them with `verify`,
   so the first failed check does not prevent the other readings from being taken.
   Stop immediately if a safety limit or the agreed safe procedure requires it.
   When a reading is wrong, name the leads whose exchange explains all the readings, then
   have the user move them and run the check again. Never correct for it in code.

`testerkit match` compares a part with written station and instrument definitions, the same
way every time. Use it once those files exist; it is not needed to plan, and it finds nothing
in a definition that lists no capabilities. One supply channel serves what a part asks at one
pin (voltage, current, readback); each further powered pin needs its own channel. A part's `temperature` and `humidity` are the
unit's, so they are not compared with an instrument's `conditions` or band `when`; the match
lists the instrument's range under `unchecked`, for the user to check where it stands.

## 1. Pick the shape (the decision that matters)

| The user wants to… | write |
|---|---|
| declare what's on the bench (a PSU, a DMM, at these addresses) | `stations/<id>.yaml` — this skill |
| map a specific UUT pin to a specific instrument channel | `fixtures/<name>.yaml` — §4 below |
| spec what the UUT itself measures/tolerates | `testerkit-parts` |
| swap real instruments for canned returns at run time | `--mock-instruments` / `testerkit-mocks` |

## 2. Write the station YAML

```yaml
# stations/bench_01.yaml
name: Bench 01
instruments:
  psu:
    type: psu
    driver: drivers.PSU                          # dotted path: module.Class
    resource_name: TCPIP::192.168.1.101::INSTR   # PyVISA resource string
    definition: generic_psu                      # optional — see §5; first copy it: testerkit instrument new --from generic_psu
    mock_config:
      set_voltage: 5.0
      measure_current: 0.042
  dmm:
    type: dmm
    driver: drivers.DMM
    resource_name: TCPIP::192.168.1.102::INSTR
    definition: generic_dmm                      # first copy it: testerkit instrument new --from generic_dmm
    serial_number: "MY12345678"                  # optional — the unit this role must find; quoted text
    mock_config:
      measure_dc_voltage: 3.31
```

Each `instruments:` key is a **role**; the pytest plugin auto-registers it as
a fixture — a test signature just names it, no conftest entry needed:

```python
def test_rail_within_spec(verify, psu, dmm) -> None:
    psu.set_voltage(5.0)
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

Each instrument needs `type`, or a `definition` that gives one. A real-hardware entry
also needs one of `resource_name`, `driver`, `definition` or `serial_number` (or
`mock: true`); with none it fails validation at load, naming which to set. `driver:` resolves as a dotted import path
(`importlib.import_module`) — the user's own package, or a third-party path
like `pymeasure.instruments.keithley.Keithley2400`. If `driver:` is unset but
`resource_name:` is a VISA string, TesterKit opens it as a raw PyVISA resource instead.

## 3. Discover what's connected

```bash
testerkit discover              # scan VISA/NI/serial/LXI, print *IDN? results
testerkit discover --visa --json
testerkit station setup         # interactive: scans, asks, shows the differences, writes on confirm
testerkit station check bench_01   # connects every role without tests; exit 1 on a failing role
```

`testerkit discover` is read-only. `testerkit station setup` scans the instrument
discovery plugins (`--protocol NAME`, repeatable, limits it) and asks only what a
scan cannot know: the station id, a role per instrument (`skip` leaves it out; a role
already at that `resource_name` keeps its name), the type of a model with no
definition in the project, and a calibration due date per instrument that reports a
serial (blank skips). It lists what differs and writes only after you confirm
(`--yes` skips the question); comments in the station file are kept.
It writes roles with `type`, `definition` and `resource_name`, a definition file for
a new model, and an instrument asset (`assets/<definition>_<serial>.yaml`) for each
due date. When the station file has no `hostname:`, it also writes this machine's name
there, so the file is selected on this machine. It writes no `driver:` and no
`mock_config:`; add them before a run needs them. A new file is a second station
definition: on this machine its `hostname:` selects it, and on any other machine pass
`--station-definition <id>`.

`testerkit station check [NAME] [--station-serial-number S]` connects each role as a run does
and prints reachability, where identity and calibration came from, and the
calibration date. It chooses the station and copy exactly as a run does and names
them on its first line. When the station already exists and either has a copy record
or its `hostname:` names another machine, `station setup` writes this machine's facts
into a station asset record, never into the shared station file.

An **asset** is one physical copy: `assets/<any name>.yaml` with exactly one of
`instrument:`, `station:` or `fixture:` naming its definition, plus a quoted
`serial_number`. An instrument asset (`cal_due`, `cal_last`, `cal_certificate`,
`cal_lab`, `location`) is found at connect by the serial the driver reports and the
role's `definition:`, never by role name. A station asset (`hostname`,
`instruments.<role>.{resource_name, serial_number}`, `location`) is a second bench of
the same design; `--station-serial-number S` names it. It states a `resource_name` for every
role that has one in the station file, also an identical one such as an alias, or the run,
`testerkit.connect()`, `station check` and `validate` refuse it (not needed when both files have the same
`hostname`). `station setup` writes the addresses it finds; add a role that the scan missed by hand. A bench instrument belongs in the
station's `instruments:`; one that leaves with a fixture belongs in the fixture's
(roles share one namespace; a duplicate is a load error).

## 4. Wire pins to instruments — a fixture (only past one bench/one UUT)

Skip this for a single UUT on a single bench remembered by hand — the
per-role `psu`/`dmm` fixtures from §2 are enough. Reach for a fixture once a
part runs on more than one bench, or a bench runs more than one part:

```yaml
# fixtures/buck_3v3_bench.yaml
parts: [buck_3v3]
connections:
  vin_source: {uut_pin: TP_VIN, instrument_role: psu, instrument_channel: CH1}
  vout_measure: {uut_pin: TP_VOUT, instrument_role: dmm, instrument_channel: "1"}
```

The test then gets the connection, and passes its channel to its instrument.
TesterKit never fills the channel in:

```python
def test_output(pins, verify):
    vout = pins["TP_VOUT"]            # or connections["vout_measure"], or a loop
    reading = vout.instrument.measure_dc_voltage(vout.instrument_channel)
    verify("v_rail", reading, limit={"low": 3.2, "high": 3.4}, connection=vout)
```

Teach the forms in this order, only as far as the user needs: their own instrument
fixture; the station's role (`dmm`); a UUT pin (`pins["TP_VOUT"]`); a wire by name
(`connections["vout_measure"]`, also for a pin with two connections); a spec of the
part (`for connection in connections.for_characteristic("rail_3v3"):`, or a sequence
step that lists `characteristics:` and a plain loop; a limit adds no pins, and
such a loop gets only connections whose `function:` fits the characteristic, also
from listed `connections:`; any connection is still taken by name). `connection=` in `verify` / `measure` saves the pin, instrument and
channel with the reading; a loop does that by itself. Without either a reading has no
pin, also when its name is a characteristic of the part. Use `dmm` directly for setup,
power and calls that read many channels at once.

A connection with a `route:` goes through a switch, and TesterKit closes no route by
itself. The test closes it around the use; using the instrument or saving a reading for
the connection while it is open is an error:

```python
def test_output(pins, routes, verify):
    with routes.for_pin("TP_VOUT"):
        vout = pins["TP_VOUT"]
        verify("v_rail", vout.instrument.measure_dc_voltage(), connection=vout)
```

Switch outputs off in a cleanup through the instrument itself (`psu`), which is not checked,
never by closing the route again onto a live supply.

Put the signals in a known state in a `setup:` step before testing starts (switch the supply
off through the instrument itself, then call the switch's `open_all()`): a killed run can
leave relays closed.

Wire a supply directly to its pin, not through a `route:`, when it must stay on over
several tests, steps or a class fixture. A route opens at the end of its `with` block and
at the latest at the end of each test, and each sequence step is a test: the relay opens
under load, the next step measures an unpowered unit without a message, and `reserve:`
doesn't prevent it. If the supply has to be switched, switch it on and off inside one
`with` block, with the switch-off in a `finally:`.

`uut_pin` references a pin key from the part spec — write the part
(`testerkit-parts`) before the fixture. `parts: [..]` scopes the fixture to the
listed parts (every `uut_pin` must exist on each); omit it for any part.
`testerkit fixture check NAME [--station-definition ID] [--part-definition ID] [--fixture-serial-number S]` checks
from the files that the wiring fits. An active fixture's own roles are also connected
and reported like `station check` (exit 1 on a failure); a passive fixture is not
connected. `--fixture-serial-number` (env `TESTERKIT_FIXTURE_SERIAL_NUMBER`)
names the fixture copy at run time.

A fixture with `driver:` / `resource_name:` / `instruments:` of its own is **active**
(advanced; pytest only, no `sites:`). `testerkit fixture setup NAME` writes it from
the bench; see the fixtures concept page.

## 5. Catalog — optional capability matching

`instruments/<id>.yaml` describes a make/model independent of any project
(capabilities, channels, an optional catalog-level `driver` default).
`definition:` on a station role links to it, and covers `driver:`
when the station entry omits one. Skip it for a one-bench project — it
earns its keep once you're matching a part against several candidate
stations (MCP `testerkit_match(part_definition=...)`).

## 6. No hardware yet

`--mock-instruments` swaps every declared role for a bare `Mock`, seeded
from that role's `mock_config:` (method name → static return). That's the
station-level default; per-test overrides for one test (an OVP fault path)
are `testerkit-mocks`, not this skill.

## 7. Save, validate, run

```bash
testerkit validate stations/bench_01.yaml   # or: testerkit validate (scans instruments/, assets/, parts/, stations/, fixtures/, sequences/)
testerkit station list                      # one station id per line
testerkit station show bench_01             # the station as YAML, `base:` applied
pytest --station-definition=bench_01
pytest --mock-instruments --station-definition=bench_01
```

A run uses one station. One station file in the project (templates not counted): pytest takes it.
More than one: `--station-definition <id>` (or `--station-serial-number <serial>`), a station asset
naming this machine's hostname, a `hostname:` in a station file that matches the
machine, or `default_station:` in `testerkit.yaml` picks it, in that order. A
station that a station asset names is not a template; `--station-definition` on a template is an error. The pytest
header says which rule chose it:

```
station:  bench_01   (--station-definition)
```

`base: <other_station_id>` builds a different design on another: same-named
roles replace the inherited role whole, new names add, `<role>: null` removes.
A second physical bench of the same design is not a `base:` file.

A station file with no `hostname:` and no `resource_name:` on any role, that
another station names as its `base:`, is a **template**: a design with no bench
behind it. `pytest` does not count a template when it looks for the one station, so a
template plus one bench runs on the bench. `testerkit station list` still prints it,
marked `(base of bench_01)`. A base that has a `hostname:` or a `resource_name:` is a
bench in its own right and stays selectable.

```yaml
# stations/bench_design.yaml  (template: no hostname, no resource_name)
instruments:
  dmm: {type: dmm, driver: drivers.DMM}
```

```yaml
# stations/bench_01.yaml
base: bench_design
instruments:
  dmm: {type: dmm, driver: drivers.DMM, resource_name: "TCPIP::192.168.1.102::INSTR"}
```

A sequence that declares `roles:` must name only roles the station has; a step's
`roles: {dmm: dmm_b}` points that step's `dmm` at the station's `dmm_b`
(`testerkit-tests`).

MCP equivalent (agent writing on the user's behalf) — call the schema before
any save:

```python
testerkit_schema(yaml_type="station")
testerkit_project(action="save", type="station", id="bench_01", content={...}, project=project_root)
```

Saving over a file that exists needs its `version`: `get` it first and pass `version=` to `save`. `content` then holds only what changes (a field left out stays, `null` removes it, a list is sent whole), and `preview=True` returns the diff without writing.

## Gotchas

- `--station-definition <id>` or `default_station:` naming a file that does not exist stops
  the run: `--station-definition 'nope' matches no station definition (found: ...)`. It
  never falls back to the only station.
- A fixture's or profile's `stations:` list is checked once at session start; a
  station outside it stops the run with one error naming the list. A profile with a
  `stations:` list also needs a station: when none can be detected, the run stops
  with the error "no station can be detected, and the profile's stations: lists [...]".
- Two files in one definition folder (`stations/`, `parts/`, `fixtures/`,
  `sequences/`, `profiles/`, `instruments/`) with the same id stop `pytest` at
  session start: `station id 'x' is also defined in <other file>`.
- `testerkit station list` prints a file that fails to load as a `problem`
  line and still exits 0; a run that does not name its station loads every
  station file for the `hostname:` match, so one broken file stops it.

- Several station files and nothing selects one → the run stops before any
  test: `station: 2 station definitions found (a, b) and nothing selects one`.
  Pass `--station-definition <id>` or set `default_station`.
- No station file at all → an instrument-named fixture (`psu`) fails as a
  missing pytest fixture, not a clear "no station" error.
- A role's `serial_number:` and its definition's `model` are compared with what the
  instrument reports; a mismatch stops the run in every phase.
- A station or fixture YAML that fails Pydantic validation aborts test
  collection — fix the file, don't work around it.

## Deeper
Read the docs:
```bash
testerkit docs show stations/set-up-a-station
testerkit docs show stations/bring-a-driver
testerkit docs show stations/stations
testerkit docs show fixtures/fixtures
```
Sibling skills: `testerkit-tests` (verbs, right-sizing), `testerkit-parts` (UUT pins +
characteristics), `testerkit-mocks` (per-test mock overrides), `testerkit-sites`
(multi-UUT fixtures, `--site`).
