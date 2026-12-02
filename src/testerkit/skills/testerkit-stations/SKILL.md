---
name: testerkit-stations
description: Use when a user wants to set up the bench — declare a station's instruments and roles, wire in a bring-your-own driver, discover connected hardware, or route DUT pins to instrument channels with a fixture.
---

# Setting up a station

A station is `stations/<id>.yaml` — the bench's instrument roster, one entry
per role (`psu`, `dmm`, `scope`, ...). The file name is the station id; the
file has no `id:` key, and `name:` is an optional label that defaults to the id. TesterKit ships **no drivers**. Every
`driver:` you write points at a class the user already has — PyVISA, PyMeasure,
a vendor SDK, or a plain class with `connect()`/`disconnect()`.

Don't scaffold a station for a request that doesn't need one — a bare
`verify`/`observe` test needs no instrument at all (`testerkit-tests`).

## 1. Pick the shape (the decision that matters)

| The user wants to… | write |
|---|---|
| declare what's on the bench (a PSU, a DMM, at these addresses) | `stations/<id>.yaml` — this skill |
| map a specific DUT pin to a specific instrument channel | `fixtures/<name>.yaml` — §4 below |
| spec what the DUT itself measures/tolerates | `testerkit-parts` |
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
    serial_number: MY12345678                    # optional — the unit meant for this role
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

One of `resource_name`, `driver`, or `mock: true` is required per instrument — a
real-hardware entry with none of the three fails validation at load, naming
which to set. `driver:` resolves as a dotted import path
(`importlib.import_module`) — the user's own package, or a third-party path
like `pymeasure.instruments.keithley.Keithley2400`. If `driver:` is unset but
`resource_name:` is a VISA string, TesterKit opens it as a raw PyVISA resource instead.

## 3. Discover what's connected

```bash
testerkit discover              # scan VISA/NI/serial/LXI, print *IDN? results
testerkit discover --visa --json
testerkit station init          # interactive: discovers, then prompts for a role per instrument
```

`testerkit discover` is read-only. `testerkit station init` walks each discovered
instrument, asks for a role, and writes `stations/<id>.yaml` (each role has
`type` = the role you typed, `resource_name`, and `driver` when you gave one) plus
one asset file per instrument, `assets/<role>.yaml`, so it attaches to that
role. `init` writes no `mock_config:`;
add it before a `--mock-instruments` run needs values. The new file is a second
station definition, so pass `--station <id>` afterwards.

## 4. Wire pins to instruments — a fixture (only past one bench/one DUT)

Skip this for a single DUT on a single bench remembered by hand — the
per-role `psu`/`dmm` fixtures from §2 are enough. Reach for a fixture once a
part runs on more than one bench, or a bench runs more than one part:

```yaml
# fixtures/buck_3v3_bench.yaml
part_id: buck_3v3
connections:
  vin_source: {name: vin_source, uut_pin: TP_VIN, instrument: psu, instrument_channel: CH1}
  vout_measure: {name: vout_measure, uut_pin: TP_VOUT, instrument: dmm, instrument_channel: "1"}
```

`uut_pin` references a pin key from the part spec — write the part
(`testerkit-parts`) before the fixture. `parts: [..]` scopes the fixture to the
listed parts (every `uut_pin` must exist on each); omit it for any part.

## 5. Catalog — optional capability matching

`instruments/<id>.yaml` describes a make/model independent of any project
(capabilities, channels, an optional catalog-level `driver` default).
`definition:` on a station role links to it, and covers `driver:`
when the station entry omits one. Skip it for a one-bench project — it
earns its keep once you're matching a part against several candidate
stations (MCP `testerkit_match(part_id=...)`).

## 6. No hardware yet

`--mock-instruments` swaps every declared role for a bare `Mock`, seeded
from that role's `mock_config:` (method name → static return). That's the
station-level default; per-test overrides for one test (an OVP fault path)
are `testerkit-mocks`, not this skill.

## 7. Save, validate, run

```bash
testerkit validate stations/bench_01.yaml   # or: testerkit validate (scans stations/, parts/, fixtures/, instruments/)
testerkit station list                      # one station id per line
testerkit station show bench_01             # roles with type, definition, resource_name
pytest --station=bench_01
pytest --mock-instruments --station=bench_01
```

A run uses one station. One station file in the project (templates not counted): pytest takes it.
More than one: `--station <id>`, a `hostname:` that matches the machine, or
`default_station:` in `testerkit.yaml` picks it, in that order. The pytest
header says which rule chose it:

```
station:  bench_01   (--station)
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

## Gotchas

- `--station <id>` or `default_station:` naming a file that does not exist stops
  the run: `--station 'nope' matches no station definition (found: ...)`. It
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
  Pass `--station <id>` or set `default_station`.
- No station file at all → an instrument-named fixture (`psu`) fails as a
  missing pytest fixture, not a clear "no station" error.
- `serial_number:` is stored but not yet checked against the instrument's
  `*IDN?` reply.
- A station or fixture YAML that fails Pydantic validation aborts test
  collection — fix the file, don't work around it.

## Deeper
Read the docs:
```bash
testerkit docs show how-to/configuration/configuring-stations
testerkit docs show how-to/configuration/custom-drivers
testerkit docs show concepts/configuration/stations
testerkit docs show concepts/configuration/fixtures
```
Sibling skills: `testerkit-tests` (verbs, right-sizing), `testerkit-parts` (DUT pins +
characteristics), `testerkit-mocks` (per-test mock overrides), `testerkit-sites`
(multi-UUT fixtures, `--site`).
