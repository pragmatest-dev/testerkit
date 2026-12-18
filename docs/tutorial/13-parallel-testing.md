# Step 13: Parallel Testing

**Goal:** Scale one bench from one UUT to two, tested at the same time, with no changes to test code.

## Prerequisites

- [Step 7: Real Instruments](07-real-instruments.md) — station YAML, instrument channels
- [Step 9: Production Ready](09-production.md) — fixture YAML, pin-to-instrument mapping, sequence limits

## The scenario

One bench, two UUT positions, tested in parallel. Each position is a **site** (see [Sites](../concepts/configuration/fixtures.md#sites-parallel-uut-positions)). A fixture that declares two or more sites turns a bare `pytest` invocation into a parallel run: no test rewrite, no per-UUT script, and no `--fixture` flag once the project's `default_fixture` names it.

A site's identity is its **0-based position in the fixture's `sites:` list** — `site_index`. It's never a field you set; it's just where the site sits in the list. Each site can also carry an optional `name:` label — a human-readable tag like `left` that has no bearing on execution order. A name that is only digits (`"1"`) is rejected, because `--site` reads a number as an index; use `pos1` or similar.

## Growing a fixture to two sites

A single-UUT fixture wires `connections:` directly. A multi-UUT fixture keeps one shared `connections:` block and adds `sites:` — an ordered list, one entry per UUT position. Each site states only what differs from the shared wiring:

```yaml
# fixtures/dual_site_bench.yaml
name: Dual-Site Bench Fixture
description: >-
  Two-UUT parallel fixture — left/right sites share the bench's psu
  and dmm but land on different instrument channels.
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
    connections:                   # changes only the fields it names
      vout:
        instrument_channel: "2"
      vin:
        instrument_channel: "2"
```

A connection's name is its key under `connections:`; an inner `name:` is a load error. `instrument_role` names a role in the station's `instruments:` (the old key `instrument:` is a load error). A site entry under a shared key overrides only the fields it names, so `right.vout` is `dmm`, `TP_VOUT`, channel `"2"`. `left` has no `connections:` of its own, so it uses the shared wiring unchanged.

`stations: [bench_dual]` lists the station definitions this fixture accepts; a run on any other station stops at session start, before the first test, with one error that names the list. This fixture has no `parts:` list, so it fits any part; `parts: [<part>]` restricts it to the listed part definitions. `left` is `site_index 0`, `right` is `site_index 1` — list position, not an authored field. Both sites route to the same instrument roles (`dmm`, `psu`) on the station, but each lands on its own `instrument_channel` — `left` on channel `"1"`, `right` on channel `"2"`. One physical DMM, one physical PSU, two UUT positions, no collision.

Two or more sites makes this fixture **multi-site**, which is what fans a bare `pytest` invocation into parallel execution. One site is just the single-UUT case you already know — `connections:` directly on the fixture without `sites:`. If your test code talks to each UUT directly (a debug UART, say), set `uut_resource_name:` on the fixture and override it per site. For the full field-by-field schema, see [Fixture YAML reference](../reference/configuration.md#fixture--fixturesidyaml); for the design rationale behind sites and shared instruments, see [Fixtures → Multi-UUT scaling](../concepts/configuration/fixtures.md#multi-uut-scaling-sites-shared-instruments-switching).

## The station and the test don't change

The station YAML declares `psu` and `dmm` exactly as a single-UUT bench would — it has no idea there are two sites:

```yaml
# stations/bench_dual.yaml
name: Dual-Site Bench
instruments:
  psu:
    type: psu
    driver: drivers.PSU
    resource_name: TCPIP::192.168.1.101::INSTR
    mock_config:
      set_voltage: 5.0
      set_current: 0.5
      measure_voltage: 5.0
      measure_current: 0.042
  dmm:
    type: dmm
    driver: drivers.DMM
    resource_name: TCPIP::192.168.1.102::INSTR
    mock_config:
      measure_dc_voltage: 3.3
      measure_dc_current: 0.042
```

Neither does the test:

```python
# tests/test_dual_rail.py

def test_vout_within_spec(verify, psu, dmm, context) -> None:
    """5 V PSU input -> ~3.3 V DMM readback, on this site's connections."""
    psu.set_voltage(5.0)
    psu.set_current(0.5)
    for _ in context.connections:
        verify("vout", dmm.measure_dc_voltage())
```

```yaml
# sequences/dual_rail.yaml
steps:
  - name: vout_within_spec
    test: tests/test_dual_rail.py::test_vout_within_spec
    connections: [vout]
    limits:
      vout: {low: 3.2, high: 3.4, unit: V}
```

`testerkit.yaml` sets `default_sequence: dual_rail`, `default_station: bench_dual` and `default_fixture: dual_site_bench`, so a bare `pytest` runs this [sequence](../how-to/execution/sequences.md) on that station and fixture.

`context.connections` iterates the connections the step's `connections: [vout]` list resolved for *this site* — see the [`connections` fixture reference](../reference/pytest/fixtures.md#connections--function). The test never names `left`, `right`, a channel, or an index; it just reads `dmm` and `psu` through its own site's wiring. The site-specific channel routing lives entirely in the fixture YAML from the previous section — that's what let the station and test files stay unmodified while the fixture grew from one site to two.

## Launching a parallel run

`pytest.ini` assigns a serial to each named site by default, so a bare `pytest` is already a complete parallel run:

```ini
# pytest.ini
[pytest]
addopts = --mock-instruments --uut-serials left=SN-A,right=SN-B
```

With two or more sites, the process you start (the **orchestrator**) chooses the fixture once, then spawns one **worker** subprocess per site; each worker runs the full test session against its own site's connections. In the output below, `[site:N]` prefixes each worker's lines, and `fixture: ... (--fixture)` is each worker confirming the fixture the orchestrator passed it.

```cli
cd examples/12-parallel-sites
uv run pytest -q
```

```text
[site:0] fixture:  dual_site_bench   (--fixture)
[site:1] fixture:  dual_site_bench   (--fixture)
[site:0] .                                                                        [100%]
[site:0] 1 passed in 0.43s
[site:1] .                                                                        [100%]
[site:1] 1 passed in 0.43s

============================================================
Multi-UUT Results
============================================================
  site[0]: PASS  1 passed in 0.43s
  site[1]: PASS  1 passed in 0.43s
============================================================


========================== 2 sites: 2 passed in 1.56s ==========================
```

That is what a run shows when its output is piped or logged. In a terminal the orchestrator instead redraws one row per site in place, each with a mark per test as it finishes (`.` passed, `F` failed, `E` errored), done/total and the failed count. The block stays at the bottom of the terminal as it updates, and one final copy remains when the sites finish. Then each failed site's own failure details (pytest's `FAILURES` or `ERRORS` section through its short summary) print under the site's name; passing sites print nothing extra. The run ends with the `Multi-UUT Results` block and the final line shown above:

```text
left   ..                                             2/2  0 failed  passed
right  ..                                             2/2  0 failed  passed
```

If a test asks the operator a question, the orchestrator asks it at your keyboard, labelled with the site's name (`[left] Connect the probe?`). Questions from several sites queue one at a time, oldest first, and the rows are erased while one shows. Each answered question stays in the scrollback as one line, such as `[left] Connect the probe? → Continue`. The operator UI, `testerkit dialogs answer` and an agent can still answer; the first valid answer wins.

A fixture with 2+ sites is what triggers this. The orchestrator chooses the fixture once, before any site starts ([how one fixture is chosen](../concepts/configuration/fixtures.md#how-one-fixture-is-chosen)), then spawns one worker subprocess per site and passes its choice to each as `--fixture`, so no worker chooses again. Each worker runs the full test session against its own site's connections. In the piped form, `[site:N]` prefixes each worker's stdout as it streams back — the two lines interleave as the workers run concurrently, so `[site:1]` sometimes reports before `[site:0]`; the order isn't guaranteed. The `fixture:` line is each worker confirming the choice the orchestrator passed it. Below the per-site output, the `Multi-UUT Results` block is the orchestrator's own summary once both workers exit.

The final line is the orchestrator's own pytest line. It counts the sites by outcome (`2 sites: 2 passed`, or `3 sites: 2 passed, 1 failed`), not tests, since the workers did the collecting.

## Reading the result

Two workers means two independent runs, each with its own serial:

```cli
uv run testerkit runs --limit 5
```

```text
Run ID     Started                    UUT Serial      Project              Station              Outcome
----------------------------------------------------------------------------------------------------------
437bdc0e   2026-07-01T18:00:00-0600   SN-B            parallel-sites-example bench_dual           passed
7fa161df   2026-07-01T18:00:00-0600   SN-A            parallel-sites-example bench_dual           passed
```

Site 0 (`left`) ran as `SN-A`, site 1 (`right`) ran as `SN-B`. Each run's parquet carries the `site_index` / `site_name` it was recorded with at run start — `SN-A` recorded `site_index=0, site_name="left"`, `SN-B` recorded `site_index=1, site_name="right"`. This matters: rename a site in the fixture YAML next month and this run's rows still read the name that was active when it ran. See [Multi-UUT testing → Parquet Data](../how-to/execution/multi-uut-testing.md#parquet-data) for the DuckDB query shape over those columns.

Give it a few seconds before querying — the data lands a few seconds after the summary prints. If `testerkit runs` comes back empty right after the run, re-run the command.

## Experimenting with serial assignment

`pytest.ini`'s `addopts` is a default, not a lock — any `--uut-serials` / `--site` / `--uut-serial` on the command line overrides it for that invocation.

**Positional** — one serial per site, in fixture list order (`left` gets the first):

```cli
uv run pytest -q --uut-serials SN1,SN2
```

```text
[site:0] .                                                                        [100%]
[site:0] 1 passed in 0.42s
[site:1] .                                                                        [100%]
[site:1] 1 passed in 0.42s

============================================================
Multi-UUT Results
============================================================
  site[0]: PASS  1 passed in 0.42s
  site[1]: PASS  1 passed in 0.42s
============================================================


========================== 2 sites: 2 passed in 1.56s ==========================
```

**Indexed** (`site_index=serial`, any order) and **named** (`site_name=serial`) produce the same 2-worker run — only how the serial maps to a site differs:

```cli
uv run pytest -q --uut-serials 0=SN1,1=SN2
uv run pytest -q --uut-serials left=SN1,right=SN2
```

**Single-lane** — target one site, single-process, no orchestrator:

```cli
uv run pytest -q --site left --uut-serial SN1
```

```text
.                                                                        [100%]
1 passed in 0.43s
```

No `[site:N]` prefix, no `Multi-UUT Results` banner — this ran in the current process. It still records exactly as `left` would inside a parallel run (`site_index=0, site_name="left"`), which makes it the right tool for debugging one UUT position without waiting on its neighbor. `--site` always runs single-process, even against a multi-site fixture; pair it with `--uut-serial` (singular), not `--uut-serials`.

## Why the shared instrument doesn't collide

`psu` and `dmm` are one physical box each in this example, shared by both sites. A step that needs a shared instrument waits until the other site's step releases it, so `left` and `right` never talk to it at the same instant — you didn't write a lock anywhere in `test_dual_rail.py` for that to be true. Mock instruments are the one exception: under `--mock-instruments` each site gets its own mock state, so a fault injected on one site's `dmm` never leaks into the other's.

For sync points, per-site environment variables, and debugging a hung or failing site, see [Multi-UUT testing](../how-to/execution/multi-uut-testing.md) — the full reference this chapter walked through.

## You've completed the tutorial

You've taken a suite from a bare `conftest.py` with one mock fixture through production traceability, live monitoring, and now parallel execution across multiple UUT positions on one bench. The full worked example for this step lives in [`examples/12-parallel-sites`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/12-parallel-sites) — clone it, wipe its `data/` directory, and re-run any of the commands above against real output of your own.

## Next Steps

- [Multi-UUT testing](../how-to/execution/multi-uut-testing.md) — the full recipe: sync points, environment variables, debugging failures
- [Fixtures → Multi-UUT scaling](../concepts/configuration/fixtures.md#multi-uut-scaling-sites-shared-instruments-switching) — the design behind sites, shared instruments, and switched routing
- [Configuration reference](../reference/configuration.md#fixture--fixturesidyaml) — fixture YAML field-by-field
- [CLI reference](../reference/cli.md) — every `testerkit` command

← [Step 12: Continuous Monitoring](12-continuous-monitoring.md)  |  [Tutorial index](index.md)
