# Tiers — Start Simple, Grow When You Need To

`pytest` passes right after `pip install testerkit` and `testerkit init <name> --tier bringup`: one test, one inline limit, mock fixtures, no station, no part, no hardware. Everything past that is opt-in. A project can stay at that level for its whole life, and that is a correct outcome.

```bash
testerkit init my_project --tier bringup
cd my_project
pytest -v
```

```text
tests/test_example.py::test_rail_within_spec PASSED                      [100%]

============================== 1 passed in 0.06s ===============================
```

## What each `--tier` writes

| Tier | Command | Files it adds |
|------|---------|---------------|
| bringup | `testerkit init <name> --tier bringup` | `testerkit.yaml` (`data_dir: data`, `mock_instruments: true`), `tests/conftest.py` with mock `dmm` and `psu` fixtures, `tests/test_example.py` with its limit inline |
| bench | `testerkit init <name> --tier bench` (same as `--starter`) | `stations/starter.yaml`, `parts/example_part.yaml`, `fixtures/example_fixture.yaml`, a swept `tests/test_example.py`; `testerkit.yaml` gains `data_dir: data`, `default_fixture` and `mock_instruments: true`. The project has one station, so pytest picks it and says so (`station:  starter   (the only station definition)`) |
| factory | `testerkit init <name> --tier factory` | the same files as bench, plus `profiles/production.yaml`, `profiles/validation.yaml` and `profiles/characterization.yaml` (each sets `test_phase:` only) and a `phases:` block in `testerkit.yaml` with the production requirements |

The bringup, bench and factory `testerkit.yaml` files carry `data_dir: data`, so first runs stay in the project's own `data/` folder. `testerkit data promote` copies them (runs, events, channels and files) to the global store later; it skips runs from the scaffold's example part, station, fixture and serials, and the data only those runs reference, unless you pass `--include-starter`. It leaves in `data/` any run this version cannot read, and says how many and why. A project without `data_dir` (`init` with neither `--tier` nor `--starter`) writes runs to the global store from the start.

## Each step is opt-in

The test body in `tests/test_example.py` does not have to change as you add files:

- **Bringup.** A limit is an inline `@pytest.mark.testerkit_limits(...)` marker or a `limit=` argument to `verify`. Instruments are `MagicMock` fixtures you write in `conftest.py`. [Tutorial steps 1 to 4](../../tutorial/01-first-test.md).
- **A station.** `stations/*.yaml` declares the bench's instruments; TesterKit registers a fixture per instrument role (`dmm`, `psu`), so you delete the matching `conftest.py` fixtures. [Step 7](../../tutorial/07-real-instruments.md), [stations](../configuration/stations.md).
- **A part.** `parts/*.yaml` carries the characteristics a test checks against, so a limit can be `{"characteristic": "output_voltage"}` instead of literal `low` / `high`. [Step 6](../../tutorial/06-specifications.md), [parts](../configuration/parts.md).
- **A fixture.** `fixtures/*.yaml` maps UUT pins to instrument channels. [Fixtures](../configuration/fixtures.md).
- **Profiles.** `profiles/*.yaml` set the phase, fixture and per-step overrides for one scenario; `--test-profile` selects one by name. [Profiles](../../how-to/execution/profiles.md).

## Two kinds of mock

- **Bringup.** You write the `conftest.py` fixture yourself, with a `MagicMock` or with [`Mock` around a driver class](../../tutorial/02-mock-instruments.md). `mock_instruments` comes from `testerkit.yaml`, the environment or a command-line flag.
- **Station.** The station YAML declares each instrument's `mock_config:` (its canned return values), and `pytest --mock-instruments` substitutes a mock built from it. The same station file backs the mock run and the bench run. [Mock mode](../../how-to/configuration/mock-mode.md).

## When to stop

A project with five tests and inline limits is done. Do not add `parts/` until a test wants a limit sourced from a part spec instead of a literal `low` / `high`. Do not add `profiles/` until a real recurring split, such as validation versus production or a second part variant, needs one. Adding a layer is a choice you make when the layer below starts to hurt. TesterKit does not require it.

## See also

- [Tutorial: Quick Start](../../tutorial/quickstart.md) — the bringup scaffold, hands-on
- [Tutorial: Step 2, Running Without Hardware](../../tutorial/02-mock-instruments.md)
- [Tutorial: Step 6, Part Specifications](../../tutorial/06-specifications.md) and [Step 7, Real Instruments](../../tutorial/07-real-instruments.md)
- [Tutorial: Step 13, Parallel Testing](../../tutorial/13-parallel-testing.md) — multi-UUT sites
- [How-to: Profiles](../../how-to/execution/profiles.md)
- [Architecture](architecture.md) — how parts, stations, fixtures and the pytest plugin fit together
- [Platform vs framework](platform-vs-framework.md)
