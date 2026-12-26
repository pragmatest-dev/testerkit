# TesterKit

TesterKit is Python software for testing electronic hardware, on the bench and in production. You write the tests in Python. TesterKit connects the instruments, compares readings with limits, saves the results, and has browser screens for operators, the people who run the tests. Without it, each test project needs its own code for that work. With it, your test code holds only what is specific to your product.

This is one test from the [`02-verify` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/02-verify). It applies 5 V to a board and checks its 3.3 V supply rail:

```python
# tests/test_rail.py (excerpt)
V_RAIL = {"low": 3.2, "high": 3.4, "unit": "V"}


def test_rail_within_spec(verify, psu, dmm) -> None:
    """Source 5 V into the rail input and log the output voltage."""
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
```

The test is run by pytest, a testing library for Python. `verify`, `psu` and `dmm` are [pytest fixtures](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are): functions that prepare something a test needs. pytest finds each one by its name in the brackets, calls it, and passes what it returns to the test.

- `V_RAIL` is the limit: the reading passes from 3.2 V to 3.4 V, both ends included.
- `psu` and `dmm` give the test the power supply and the multimeter. The example defines them in [`conftest.py`](https://docs.pytest.org/en/stable/reference/fixtures.html#conftest-py-sharing-fixtures-across-multiple-files), the file where pytest looks for shared fixtures. The example needs no hardware: both instruments are [mocks](../stations/mocks.md), objects that take the place of drivers and return the values you gave them, and the multimeter always reads 3.31 V.
- `verify` comes from TesterKit. It saves the reading under the name `v_rail`, with its limit, then fails the test if the reading is outside.

The example never switches the supply off. [Write a test](../tests/write-a-test.md) shows how a test leaves a real bench safe.

## Design principles

- **Use established libraries.** TesterKit builds on tools that already do their job well, and adds what hardware testing needs.
- **AI-native.** Tests, settings and results use formats and libraries that AI assistants already know. Assistants can work with TesterKit through [its tools](../ai-agents/index.md), which are commands an assistant can call. TesterKit never calls an AI model itself.
- **Everything is a file.** Tests are Python. The instruments on a bench (a [station](../stations/stations.md)), the specification of a product (a [part](../parts/parts.md)) and the tests to run in order (a [sequence](../sequences/sequences.md)) are YAML, a plain text format for settings. [Limits](../limits/limits.md) can be in Python or YAML. You own these text files, can edit them in any editor and can keep them in version control. AI assistants understand them easily. Results are files too, in the open formats [Parquet](https://parquet.apache.org/) and [Arrow](https://arrow.apache.org/docs/format/Columnar.html).
- **Start simple.** The first test needs no hardware, no account and no server to set up. You add a station, a part or a sequence when the project needs it.
- **Hard to misuse.** Mistakes are reported as early as possible, and before the run starts when they can be. For example, a misspelled setting in the sequence you run stops `pytest` before the first test.

## Built on pytest

The first two principles led to [pytest](https://docs.pytest.org/en/stable/). It is the [most used testing library in Python](https://lp.jetbrains.com/python-developers-survey-2024/), so AI assistants know it well, and so do many Python developers. It is designed to be extended, and has a large ecosystem of [plugins](https://docs.pytest.org/en/stable/reference/plugin_list.html), packages that add features to it. Editors support it too: [VS Code](https://code.visualstudio.com/docs/python/testing), with its Python extension, finds, runs and debugs pytest tests.

TesterKit is a pytest plugin. It extends pytest with the concerns of hardware testing: instruments, stations, limits, sequences, measurements, operator screens, and traceability, the record of how each unit was tested. Your tests are still pytest tests, and you start them with `pytest`.

## Saved results

After a test has ended, you can look up what a unit measured, against which limits. Every time your tests run, TesterKit saves a [run](../runs/runs.md) for each unit: the results of testing that unit once. This is part of a run of the test above, for the unit under test (UUT) with serial number SN001:

```text
  UUT Serial: SN001
  Outcome: passed
  Started: 2026-12-25T16:42:13-0700

Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
```

A run also records the versions of Python and TesterKit, and the commit of your test code when the project is in a git repository. When it uses a station file, it records the station and its instruments. A finished run is a Parquet file.

[Events](../data/events.md), the record of what happened during the run, and [channel data](../data/channels.md), a signal recorded over time, are saved as Arrow. [Attached files](../data/files.md), such as a photo of the board, keep their own format.

By default all of it is stored [in a folder on the computer that runs the tests](../data/data-directory.md). You can look at it in the operator screens and from Python.

## Suitability

TesterKit is for teams who test hardware and can write Python. It is free and open source under the [Apache 2.0 licence](https://github.com/pragmatest-dev/testerkit/blob/main/LICENSE). It needs Python 3.11 or later. Its automated tests run on Linux, and on no other system.

You supply the [driver](../stations/drivers.md) for each instrument, the Python class that talks to it. It can come from a library, from the instrument's manufacturer or from you.

Something else fits better when:

- **You need stable software.** TesterKit is alpha software, and names and settings can still change between versions.
- **Nobody on the team writes Python.** Limits and the order of tests can be in YAML, but tests and drivers are code.
- **You need exact timing.** Tests run as ordinary Python on a PC, which can't guarantee it. Let an instrument do the timed part, and read the result from it.
- **You need a safety function.** A test can switch outputs off when it ends, but not if the PC loses power. Protect people and equipment in hardware.
- **You test only software.** Without instruments, limits or readings to save, pytest alone is enough.

## Next steps

- [Quickstart](quickstart.md): install TesterKit, run a test and find its result.
- [Tutorial](tutorial/index.md): follow one board from a plain pytest test to a production run.
- [Existing pytest project](existing-pytest-project.md): add TesterKit to tests you already have.
