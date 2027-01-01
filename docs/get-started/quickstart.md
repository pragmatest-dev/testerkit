# Quickstart

At the end you have TesterKit installed, one test that passed, and its saved result. You need Python 3.11 or later. **No hardware is used:** the instruments on this page are [mocks](../stations/mocks.md). A mock is an object that takes the place of a driver and returns the values you gave it. A driver is the code that talks to an instrument.

## Requirements

- **Python 3.11 or later.** `python --version` prints yours. On some systems the command is `python3`.
- **[git](https://git-scm.com/downloads)** is optional here. Later, runs in other phases than `development` need committed files, unless you turn that check off.

The [Overview](index.md#suitability) says which operating system TesterKit is tested on.

To try TesterKit without installing it, open the [starter project](https://github.com/pragmatest-dev/testerkit-starter) and click **Open in GitHub Codespaces**. It runs in your browser, with mock instruments.

## Installation

Make a folder for your work. In it, create a [virtual environment](https://docs.python.org/3/library/venv.html), a private place for Python packages, and install TesterKit there:

```bash
python -m venv .venv
source .venv/bin/activate
pip install testerkit
```

On Debian and Ubuntu, install the package `python3-venv` first. On Windows, the second line is `.venv\Scripts\activate`. Activate the environment again in each new terminal.

pytest, the testing library that runs your tests, is installed too. Check the result:

```bash
testerkit --version
```

```text
testerkit, version 0.7.2
```

Some features need an extra package. You can add them at any time, with the name in brackets:

| Command | Adds |
|---|---|
| `pip install "testerkit[pymeasure]"` | PyMeasure, a library of instrument drivers |
| `pip install "testerkit[ni]"` | the Python packages for NI-DAQmx devices and for the NI device search |
| `pip install "testerkit[lxi]"` | the search for LXI instruments on the network |
| `pip install "testerkit[pdf]"` | reports as PDF |

## New project

```bash
testerkit init first_board --tier bringup --no-ai
cd first_board
```

`init` creates the folder `first_board` with a small [project](../configuration/projects.md), and lists its files. `--no-ai` leaves out the setup for an AI assistant, which you can [add later](../ai-agents/connect-an-agent.md). Skip the suggested `uv sync`: it is for people who install packages with `uv`.

`--tier` chooses how much is created:

| Tier | You get | Choose it when |
|---|---|---|
| `bringup` | one test, mock instruments in Python | you are new, or have a new board on the bench |
| `bench` | also a station with its instruments, a part, a fixture and a sequence, as YAML files | you know these files and want examples to change |
| `factory` | also profiles for production, validation and characterization | you are setting up a production test |

In a folder that already has its own station, part, fixture or sequence files, `init` adds no second one of that kind, nor an example that needs the one it left out.

This is the test:

```python
# tests/test_example.py (excerpt)
@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "nominal": 3.3, "unit": "V"})
def test_rail_within_spec(dmm, verify) -> None:
    """``verify`` looks up the ``v_rail`` limit by name."""
    verify("v_rail", float(dmm.measure_dc_voltage()))
```

- `dmm` is the multimeter, a [pytest fixture](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are): a function that prepares something for a test. It is in `tests/conftest.py`, and returns a mock meter that always reads 3.3 V.
- `verify` is a fixture from TesterKit. It saves the reading as `v_rail` and fails the test if it is outside the limit.
- `testerkit_limits` is a marker from TesterKit, a label above a test. It gives the limit for `v_rail`. `nominal` is the expected value, and doesn't decide if the reading passes.

## First run

```bash
pytest -v
```

On Python 3.13, a warning about interruptions appears first. [Timeouts](../sequences/timeouts.md) explains it; it doesn't concern this test. The last lines are:

```text
tests/test_example.py::test_rail_within_spec PASSED                      [100%]

testerkit: phase 'development'
============================== 1 passed in 0.08s ===============================
```

`development` is the [phase](../profiles/phases.md), the stage of testing the product is in. It is the default.

## Saved result

Each time you start `pytest`, TesterKit saves a [run](../runs/runs.md). List them:

```bash
testerkit runs
```

```text
Run ID         Started                    UUT Serial      Project              Station              Outcome    Phase
-------------------------------------------------------------------------------------------------------------------------------
189e76f9-ee00  2026-12-26T01:00:14-0700                   first_board          lab-pc               passed     development
```

Show yours with the start of its ID:

```bash
testerkit show 189e76f9
```

The output ends with the reading and its limit:

```text
Step Results:
   0. test_rail_within_spec: passed (1 measurements)

Measurements:
  v_rail: 3.3 V [passed]  limit 3.2 to 3.4
```

The files are in `data/` in the project, because `init` wrote `data_dir: data` in `testerkit.yaml`. Your practice runs therefore stay out of the folder that projects on this computer share by default. [Find a run](../analysis/find-a-run.md) shows how to search.

## Next steps

- [Tutorial](tutorial/index.md): build this project up to a production test, one lesson at a time.
- [Real instruments](tutorial/real-instruments.md): read your own multimeter. Start here if it is on your bench; [Addresses](../stations/addresses.md) explains how a test finds it.
- [Existing pytest project](existing-pytest-project.md): use TesterKit with tests you already have.
