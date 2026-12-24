# The pytest you need

TesterKit runs your tests with **pytest**, a test tool made for Python software. You need a small part of it. This page has that part, then the places where TesterKit does something else.

- **New to pytest?** Read it all. It takes a few minutes.
- **Know pytest already?** Start at [What TesterKit changes](#what-testerkit-changes). Some habits don't carry over.

The links go to pytest's own documentation, for when you want more.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Just enough pytest

### A test is a function whose name starts with `test_`

```python
# tests/test_rail.py
def test_rail_is_on(dmm):
    volts = dmm.measure_dc_voltage()
    assert volts > 3.2
```

Type `pytest` in the project folder. It looks in `tests/` for files named `test_*.py`, finds the functions named `test_*` and runs each one, from the top of the file down. There's no list to keep up to date. A function called `check_rail` is never run, and nothing tells you. [How pytest finds tests](https://docs.pytest.org/en/stable/explanation/goodpractices.html#conventions-for-python-test-discovery)

### `assert` is the check

`assert` is plain Python for "this must be true". If it isn't, the test stops there and has failed. If the function gets to its end, pytest says it passed. [More on assert](https://docs.pytest.org/en/stable/how-to/assert.html#asserting-with-the-assert-statement)

### A fixture is something a test asks for by name

`test_rail_is_on` has `dmm` in its brackets. pytest reads that name, finds a function called `dmm` that is marked as a fixture, runs it and passes the result to the test:

```python
# tests/conftest.py
import pytest

from drivers.bench import DMM


@pytest.fixture
def dmm():
    return DMM("TCPIP::192.168.1.100::INSTR")
```

- **The name is the only link.** You don't import a fixture or call it. [Asking for fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html#requesting-fixtures)
- **`conftest.py` is where shared fixtures live.** pytest reads it by itself, and every test in that folder can use what's in it. [conftest.py](https://docs.pytest.org/en/stable/reference/fixtures.html#conftest-py-sharing-fixtures-across-multiple-files)
- **Each test gets a fresh one,** unless the fixture says to share it, as in `@pytest.fixture(scope="session")`. [Sharing a fixture](https://docs.pytest.org/en/stable/how-to/fixtures.html#scope-sharing-fixtures-across-classes-modules-packages-or-session)
- **To turn something off afterwards, use `yield`** in place of `return`. The lines after it run when the test is over, whatever happened. [Cleaning up with yield](https://docs.pytest.org/en/stable/how-to/fixtures.html#yield-fixtures-recommended)

> **"Fixture" also means the thing that holds your board.** In these docs that one is always a file in `fixtures/`, or a "test fixture". The [Glossary](../fundamentals/glossary.md#the-bench) has both. See [Fixtures and wiring](../set-up-the-bench/fixtures-and-wiring.md).

### A marker is a setting above the test

A line that starts with `@pytest.mark.` belongs to the test below it. In plain pytest it mostly labels a test. TesterKit's own markers carry settings, such as `@pytest.mark.testerkit_retry(max_retries=2)`. [More on markers](https://docs.pytest.org/en/stable/how-to/mark.html)

### Run less than everything

| You type | What runs |
|---|---|
| `pytest` | Every test |
| `pytest tests/test_rail.py` | One file |
| `pytest tests/test_rail.py::test_rail_is_on` | One test |
| `pytest -k rail` | Tests with `rail` in their name, or in the name of their file |
| `pytest -v` | Every test, with a line for each |

[Choosing what to run](https://docs.pytest.org/en/stable/how-to/usage.html#specifying-which-tests-to-run)

### The exit code is the one-number answer

When pytest ends, it hands a number to whatever started it, such as a script or a build server. `0` means nothing failed and `1` means something did. The others mean the tests didn't all run: `2` stopped early, `4` could not start, `5` found nothing to run. [All exit codes](https://docs.pytest.org/en/stable/reference/exit-codes.html#exit-codes)

## What TesterKit changes

pytest was made to answer "is this software right?". On a bench there are three questions: is the unit good, did the bench work, and what were the numbers? Most of the differences below come from that.

### The saved outcome is the result, not the word pytest prints

pytest has passed and failed. TesterKit saves an [outcome](../fundamentals/outcomes.md) with more words, and the two can disagree:

| In the test | pytest says | The saved step says | Why |
|---|---|---|---|
| A reading misses its limit, or an `assert` is false | `FAILED` | **failed** | Something was judged, and it was bad |
| Any other error, such as a timeout or a typo | `FAILED` | **errored** | The unit was never judged |
| `pytest.fail("…")` | `FAILED` | **errored** | Only a missed limit or a false `assert` is a verdict on the unit |
| `verify` gets `None` from a driver | `PASSED` | **errored** | pytest only notices a test that stops, and this one doesn't |
| Nothing was judged | `PASSED` | **done** | A test that checks nothing proves nothing |
| A failed `verify` is caught by `try` or `pytest.raises` | `PASSED` | **failed** | The reading was judged when it was taken. Catching the error doesn't change it |

### Exit code 0 doesn't mean the unit is good

The exit code follows the word pytest prints. An empty reading can print `PASSED` and still be saved as errored. See [When pytest and TesterKit disagree](../fundamentals/outcomes.md#when-pytest-and-testerkit-disagree). And if a `skip:` in your files leaves out every step, the run is saved as skipped and the exit code is `0`, with nothing tested. A script that ships units must read the saved run.

### Use `verify` for a reading, not `assert`

`assert volts > 3.2` can fail the test, but the voltage, the limit and the unit of measure aren't saved. `verify("v_rail", volts)` judges the same number, saves all of it, and can take its limit from a file. Keep `assert` for things that aren't a number, such as a firmware version. See [Record a value](../build-tests/record-a-value.md).

### Leave out `xfail`

pytest's [`xfail`](https://docs.pytest.org/en/stable/how-to/skipping.html#xfail-mark-test-functions-as-expected-to-fail) marks a test you expect to fail, and pytest then doesn't count the failure. TesterKit follows it, so the step and the run say **passed** while the reading inside says failed. The step's message says `expected failure:` and your reason. With `strict=True`, a test that passes after all is saved as failed. That's fine for a known bug in software. On a unit it hides a missed limit.

### Instruments can come from the station file

With a [station](../set-up-the-bench/stations.md), every instrument name in it is a fixture. You won't find a `def dmm` anywhere: the station file made it.

- **It's one connection for the whole run,** made before the first test, so a missing meter is found at once and not an hour later. If it can't connect, no test runs.
- **A setting stays on from test to test.** A plain pytest fixture starts fresh each time. This one doesn't.
- **An instrument has one home.** When you add a station, delete the fixtures with the same names from `conftest.py`. Until you do, the run doesn't start.

### With a sequence, pytest runs the file and not the folder

A [sequence](../build-tests/sequences.md) lists the steps, in order. When one is chosen, that list is what runs. `default_sequence` in `testerkit.yaml` chooses one every time you type `pytest`.

- **A new test doesn't run by itself.** Add a step for it.
- **The names change.** `tests/test_rail.py::test_rail` becomes `sequences/board_check.yaml::rail`. Both work on the command line. The [Sequences](../build-tests/sequences.md#run-one-step) page has more.
- **Choosing narrows the list.** A path, `-k` or `-m` picks steps, and these come back with them: the steps they need, `setup` and `cleanup`. That's how a supply gets turned on for a single step.
- **`-k` looks at the step's name, not the test's.** If the step `rail` runs `test_v_rail`, use `-k rail`. `-k test_v_rail` finds nothing. A path and `-m` do look at the test.
- **Steps you left out are saved as skipped,** and the run can still say passed. That's for `development`: in a [phase that counts](../fundamentals/phases.md), such a run doesn't start.
- **An error stops the run; a missed limit doesn't.** pytest alone carries on after both. After an error the bench can't be trusted, so the next readings mean nothing. [Change it](../build-tests/order-dependencies-and-stopping.md).
- **The order is fixed,** and the steps can't be split over several processes with `pytest -n`, because one step can depend on the one before it.

To get plain pytest back for one run, add `--no-sequence`.

### Use a sweep, not `parametrize`

pytest's [`parametrize`](https://docs.pytest.org/en/stable/how-to/parametrize.html#pytest-mark-parametrize-parametrizing-test-functions) also runs a test with several values, and TesterKit saves those values too. A [sweep](../build-tests/sweeps.md) differs in two ways that matter on a bench:

- **The first line changes slowest,** so you list the chamber first. With stacked `parametrize` lines, it's the one nearest the function.
- **On a class, the whole class runs at 25 °C and then at 85 °C.** `parametrize` runs the first test at both temperatures, then the second test at both, and you wait for the chamber every time.

### Retries are saved, all of them

pytest has no retry of its own. With `testerkit_retry` you see `RERUN` and then `PASSED`, and the first attempt stays in the results as failed. Only fixtures made for that one test are made again, so a supply shared by the whole run keeps the state the failed attempt left it in. See [Retries](../build-tests/retries.md).

### A test can wait for a person

pytest shuts off the keyboard while a test runs, so Python's `input()` fails. TesterKit's [prompts](../build-tests/operator-prompts.md) work without any extra flag. On a build server, where `CI` is set and nobody can answer, a prompt with no answer ready stops the run at once.

## Who is talking?

A failure prints a lot. `pytest --tb=short` prints less. Find the lines that start with `E`, and look at how they begin.

**pytest** can't find something you asked for. There's no error name, and the heading says `ERROR at setup`:

```text
_ ERROR at setup of test_noscope _
E       fixture 'scope' not found
```

Look at the spelling, at `conftest.py` and at the station file. pytest doesn't know about stations, so it won't mention them.

**TesterKit** judged a reading, or can't use something you wrote. The name starts with `testerkit.`, and there is often a `Fix:` line:

```text
E   testerkit.execution.verify.LimitFailure: output_voltage = 3.05 V fails limit 3.135 ≤ output_voltage ≤ 3.465 V
```

```text
E   testerkit.config_errors.ConfigError: vout: verify('vout', ...) has no limit, and phase 'validation' has requirement 'verify_limit_configured' (built in)
E     Fix: give it a limit (pass limit=, or set one in the sequence, a profile or a part characteristic), or write `vout: null` under limits to record it without judging
```

The first is about the unit. The second is about your files. It stops the step in any phase except `development`, which saves the reading without judging it and prints a warning.

**Your own code,** or a driver you installed, broke. The name is an ordinary Python error, and the lines above it name your file and line:

```text
tests/test_retry.py:7: in test_typo
    def test_typo(dmm): dmm.measure_volts()
                        ^^^^^^^^^^^^^^^^^
E   AttributeError: 'DMM' object has no attribute 'measure_volts'
```

If nothing ran at all, look for a line that starts with `ERROR:`. This one is TesterKit's, and an instrument was off:

```text
ERROR: stations/bench_1.yaml: instruments.psu: instrument at TCPIP::192.168.1.101::INSTR could not connect: no reply at TCPIP::192.168.1.101::INSTR
  Fix: check the address, the cabling and that the instrument is on, or run with --mock-instruments
```

The full lists are in the reference: [TesterKit's fixtures](../reference/pytest/fixtures.md), [its markers](../reference/pytest/markers.md) and [pytest with TesterKit](../reference/overview/pytest-native.md).

OPEN: the topic map has no place for this page. Other pages link to it as if it were in Get started.

WAITS: a fix. Today, in an installed TesterKit, a step that only records readings without judging them is saved as passed, not done, and so is a run of nothing but such steps.
