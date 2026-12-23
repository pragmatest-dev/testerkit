# Simulated bench: build contract (decision A9)

Status: decisions complete (A9 to A14), not built. Choices marked (c) are the coordinator's; the owner can change them.
Branch: from `build/failure-history`. Scope: the LP2985 demo slice, in the general shape.

## Three kinds of run

| Kind | What it is | Use |
|---|---|---|
| Mock | fixed or noisy answers, no part | the default; does the test run? force one exact reading |
| Simulated bench | instruments that share one part and its wiring | readings that follow from the settings; practise finding a fault |
| Hardware | real instruments, including a HIL rig | real units |

## Terms and the option (A10)

`--simulate-uut`: see A10 for its behavior. The session header says `UUT and instruments: simulated`.

- **Mock:** the driver is replaced; its methods return set answers. `--mock-instruments`, `mock:`, `mocks:`.
- **Simulate:** the driver runs, and something answers it. `--simulate-uut`; a driver's own `simulate=True` fits.

Text that calls a mock "simulated" today, to correct in this build: `mcp/server.py` (two descriptions of
`mock_instruments`), `models/station.py` (error text for `mock: true`), `ui/pages/parts/stations.py` ("use
simulation"), and in docs `overview.md`, `tutorial/index.md`, `tutorial/09-production.md`,
`how-to/execution/writing-tests.md`, `how-to/instruments/datasheet-to-test.md`,
`how-to/configuration/custom-drivers.md` (test marker comment), `integration/runtime/pytest-existing.md`.
`docs/redesign` has its own copies.

## Who owns what

| Piece | Owner |
|---|---|
| Real drivers | the user, unchanged; a driver cannot tell the bench is simulated |
| Simulated instruments | an outside library; `scpi-sim` first, optional extra, exact version pinned |
| Part model | the user's project, one Python class |
| Wiring, marking | TesterKit |

## Part model

One method: the volts at each driven pin and the amps each load asks for go in; the volts at each output pin
and the amps into the part at each pin come out. It knows no instrument, wiring or SCPI.

## Wiring

- Read from the fixture's normal `connections:`, `route:` and `sites:`. No new keys.
- The instrument's type says whether a connection drives, loads or reads a pin. The fixture cannot: two
  connections on one pin may not both say `dc_voltage`.
- DC volts and amps per pin only. No waveforms, AC or RF. No stable answer is an error that says so.

## Faults (A13)

- The wiring code holds a resistance per connection (lead: a meter on the pin sees the drop) and per pin
  (contact: it does not), zero unless set, read again for every reading.
- No command, configuration key or public documentation sets one. A private demo script outside the project does.
- The demo passes when the agent, not told about a fault, names the bench and the check that confirms it.

## Choosing and marking (A10, A14)

- `--simulate-uut`; `simulate_uut` on MCP `testerkit_run` and `POST /api/runs`, because an agent starts the
  demo's runs (c). No environment variable, project default, profile key or launch-page box in this build (c).
- Checked before anything connects, all problems listed together with the line that fixes each: no
  `simulation:` in the part or an instrument definition, a role with no definition, no fixture, a part with its
  own `driver:`, `--mock-instruments`, any role with `mock: true` (c), the optional extra not installed.
- Outside `development` the run does not start. The phases design is not built yet, so this build makes that
  one check itself and its build takes the check over.
- A step's `mocks:` still works, to force one reading.
- Stored: `uut_simulated` on the run; `simulated` on each instrument. Empty in older files, read as "not
  recorded", never as "real". The cloud has to learn both; tell its agent before merging.
- Shown: session header (`UUT and instruments: simulated`), `testerkit show`, the runs list, the run page, MCP.
- `testerkit_diagnose` compares simulated readings only with simulated ones, and says so.
- An error in the part model stops the run with that error. In the trial the driver only saw a timeout.

## Reaching the instruments

- The station file is unchanged. TesterKit gives each driver the simulated instrument's address instead of its
  own, through HiSLIP. Measured with only an address, as TesterKit passes it: raw socket timed out for all three
  drivers tried (they need line endings set); HiSLIP and VXI-11 worked for all three.
- Not known: whether NI-VISA accepts the address, which carries a port in the form PyVISA-py reads. Try it on
  Windows before calling the feature general.
- A driver that does not use VISA cannot be reached this way: the run stops and names the role (c).
- One simulated bench per run, shared by its sites, started before the first connection and always stopped (c).

## `scpi-sim`

- Imported in one file, so it can be replaced.
- It has no hook for current readings, and the trial replaced a private function (`Multimeter._input`) and read
  another (`PowerSupply._channels`). A change offered to the project would remove both; ask the owner first.
- The electronic load (about 30 lines) stays in the demo project.

## Trial, 2026-12-22

Outside the repo, in `~/sim-bench-trial` (criteria written before the run). As shipped, dropout read 1 mV at
150 mA instead of 180 mV with no error, because a part is not told what its output delivers. With our wiring
(37 lines) and its instruments: dropout, ground current, lead, contact, supply current limit, a buck converter,
a routed meter and two sites all right; PyMeasure's E36312A and 34401A drivers unchanged; 0.2 ms a reading; no
thread leak. The dry run's tests, unchanged, through TesterKit: 18 passed; with a 0.16 ohm VIN contact only
dropout at 150 mA failed (203.3 mV, limit 198); 18 passed after the repair. TesterKit recorded those runs as
real instruments (`mocked: false`). Not tried: Windows, scopes, two supplies both in current limit, a real
non-SCPI driver.

## Acceptance

- The trial's three runs, repeated through the built feature, with the runs marked simulated.
- New tests share one started bench; report the seconds they add.
- A project without the optional extra installed behaves exactly as today.

## Build order

1. `simulation:` in the part and instrument definition models, with schema and generated reference.
2. The wiring code and the one file that imports `scpi-sim`; tests against the trial's numbers.
3. `--simulate-uut`, its checks, start and stop, MCP and HTTP.
4. The two stored fields, everywhere a run is shown, and `testerkit_diagnose`.
5. The wording corrections above, and a how-to page.
6. The demo project: part model, electronic load, private fault script; then a fresh agent run.

Steps 3 and 4 ship together: a simulated run must never be saved unmarked.
