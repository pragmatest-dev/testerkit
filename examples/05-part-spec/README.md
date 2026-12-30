# Stage 5 — Part YAML drives spec-aware limits

The part is a first-class artifact: characteristics declare each
parameter's nominal value once (`rail_3v3 = 3.3 V`), and the
sequence's limits are named after the characteristic and add a tolerance. The resolver
reads the band from the part at measurement time.

The bench is still the conftest from stages 2-4. This chapter shows
the **spec layer in isolation** — change `rail_3v3` in the part
YAML and every test recomputes its limit band, no station YAML, no
fixture YAML, no connection iteration. Stage 6 introduces those.

## Diff from stage 4

- Added `parts/buck_3v3.yaml` — characteristics (`rail_3v3`,
  `input_voltage`, `idle_current`) + the UUT pin map.
- Replaced raw `low: / high:` limits in `sequences/rail.yaml` with
  `rail_3v3: {tolerance_pct: 2}` at the top of the sequence, one definition for
  every step that measures `rail_3v3`.
- One test, `test_rail_inline_marker`, carries the same limit in a
  `testerkit_limits` marker.
- Same `conftest.py` from stages 2-4 — `psu` / `dmm` fixtures are
  still hand-written and mocked under `--mock-instruments`.

No station YAML, no fixture YAML, no connection iteration — those
arrive in stage 6.

## Run it

```bash
cd examples/05-part-spec
uv run pytest -v
```

## Why reference the part spec

Naming each measurement after a part characteristic gives every measurement
row two things it couldn't have with absolute `low/high` numbers:

1. **Single source of truth for the value.** Change `rail_3v3`'s
   nominal in `parts/buck_3v3.yaml` and every test recomputes its
   limit band. No hunting through test files to update numbers.
2. **Traceable rows.** Each Parquet row carries `characteristic`.
   Queries can aggregate by characteristic across many runs; reports
   can link back to the spec document.

## The gap this stage leaves

Instrument fixtures still come from `conftest.py`, and the test code
has to know whether to call `psu.measure_current` vs.
`dmm.measure_dc_voltage` per measurement. Stage 6 swaps the conftest
for a station YAML (instruments declared once), adds a fixture YAML
(pin↔channel routing), and introduces `context.connections` iteration so
the test body asks "what's the next thing to measure on this
characteristic" instead of naming the instrument explicitly.
