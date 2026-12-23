# Run tests in CI

CI is a server that runs your tests each time someone changes the project, with no bench and nobody watching. It catches a broken test before it reaches the line. It says nothing about any unit.

## Set it up

```bash
testerkit validate
pytest -v --sequence board_check --mock-instruments --uut-serial CI
```

- **`testerkit validate`** finds mistakes in your files, and drivers that don't load.
- **`--mock-instruments`** replaces every instrument in the [station file](../set-up-the-bench/stations.md) with a mock. The values come from [`mock_config`](../build-tests/mock-instruments.md).
- **`--uut-serial CI`** gives these runs a serial number that no real unit has.
- **`--sequence`** matters more than it looks. See [the exit code](#dont-trust-a-green-tick-alone).

On GitHub, that is:

```yaml
# .github/workflows/tests.yml
name: tests
on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install -r requirements.txt
      - run: testerkit validate
      - run: pytest -v --sequence board_check --mock-instruments --uut-serial CI
```

The commands were run as shown. The workflow file itself has not been run on GitHub.

These runs are [`development`](../fundamentals/phases.md), so they stay out of production numbers.

## Don't trust a green tick alone

A CI server looks at pytest's **exit code**: 0 is green, anything else is red ([the full list](https://docs.pytest.org/en/stable/reference/exit-codes.html#exit-codes)). But an empty reading can print `PASSED` and still be saved as errored. See [When pytest and TesterKit disagree](../fundamentals/outcomes.md#when-pytest-and-testerkit-disagree).

Here `dmm` has no `mock_config`, so the meter returns nothing. In plain pytest:

```text
tests/test_board.py::test_rail PASSED
tests/test_board.py::test_led PASSED
2 passed            → exit code 0, green
```

TesterKit saved that run as errored, and the server never knew. The same two tests through a sequence:

```text
sequences/board_check.yaml::rail PASSED
sequences/board_check.yaml::led PASSED
step 'led' errored and its `on_error` is `stop`
2 passed            → exit code 1, red
```

So run a [sequence](../build-tests/sequences.md) in CI, and don't set `on_error: continue` in it.

| Exit code | Usually means |
|---|---|
| 0 | Everything passed. Also when a `skip:` in your files left out every step, and in plain pytest an empty reading |
| 1 | A test failed. In a sequence, also a step that errored |
| 2 | The run was stopped, for example at a prompt nobody could answer |
| 4 | A wrong option, a station that doesn't load, or an instrument that didn't connect |
| 5 | No test matched, so nothing was tested |

**Test reports have the same gap.** `--junitxml=report.xml` writes [a file most servers can show](https://docs.pytest.org/en/stable/how-to/output.html#creating-junitxml-format-files). For the red run above it says 2 tests, 0 failures and 0 errors. Go by the exit code.

## Prompts

Nobody is there to press Confirm. CI servers set a variable called `CI`, and TesterKit then ends the run at the first question instead of waiting all night:

```text
sequences/asks.yaml::seat FAILED
the prompt 'Seat the board' has no timeout_seconds and CI is set, so nothing would answer it
```

Add `--auto-confirm`. It presses Confirm on plain messages. Any other question needs an answer written in the sequence; see [Operator prompts](../build-tests/operator-prompts.md#run-without-an-operator).

## Prove that a bad unit fails

A test that can't fail is worse than none, and CI is a good place to find out. Fake one bad reading in a second sequence and expect red:

```yaml
# sequences/bad_board.yaml
steps:
  - name: rail
    test: tests/test_board.py::test_rail
    mocks:
      - {target: psu.measure_voltage, return_value: 2.0}
```

```bash
pytest --sequence bad_board --mock-instruments --uut-serial CI; test $? -eq 1
```

The last part turns it round: the line succeeds only if pytest ends with 1.

Then break the test on purpose once, and check that this line goes red.

## Good to know

- **Never point CI at real instruments** unless the bench is safe with nobody in the room. If the server kills the job, [cleanup doesn't run](stop-a-run-safely.md#what-stays-on).
- **The results vanish with the server.** To keep them, tell your CI service to save the data folder.
- **`pytest -n 2`** spreads tests over several processes, and saves one run for each. A sequence refuses it.
- **Your drivers aren't tested here.** A mock replaces the whole driver. `validate` only checks that it loads.
