# Run tests in CI

At the end of this page, a CI server checks your project after every change. CI (continuous integration) means that a server runs the tests automatically, with nobody at the bench. A pass shows that the files are valid and the tests run. It says nothing about a unit.

You need a [station file with mock values](../stations/run-without-hardware.md) and a [`requirements.txt`](station-pc.md#installation) that lists the project's packages.

The output here is from the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments). This is a workflow for GitHub:

```yaml
# .github/workflows/tests.yml
name: tests
on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: "3.12"
      - run: pip install -r requirements.txt
      - run: testerkit validate
      - run: pytest -v --mock-instruments --use-auto-answers --test-phase development
```

On another CI server, use the last three commands.

No station file names the CI server, so the run uses `default_station` from `testerkit.yaml` or, without one, the only station file. With several station files and no default, the run doesn't start. Add the station to the `pytest` command, for example `--station-definition bench_01`.

## Mocks

`--mock-instruments` replaces every instrument of the station with a [mock](../stations/mocks.md), an object that takes the place of a driver and returns the values in the station file. On the command line, it overrides the setting in `testerkit.yaml` and in the profile. An instrument that your own `conftest.py` creates is replaced only if that code [asks for it](../stations/mocks.md#mock).

**A mocked run doesn't load your drivers.** With a misspelled driver in the station file, it still passes. `testerkit validate` loads them and finds the mistake:

```text
stations/bench_01.yaml failed
stations/bench_01.yaml: instruments.dmm.driver: driver 'drivers.DMMM' could not be loaded: module 'drivers' has no attribute 'DMMM'
  Fix: correct the import path, or install the package that provides it
```

## Prompts

A [prompt](../tests/prompts.md) is a question to the operator. CI servers such as GitHub's set the environment variable `CI`. A prompt without its own time limit then stops the run at once, because nobody is there to answer it. The example's sequence asks the operator to pick a fixture variant:

```text
prompt: the prompt 'Pick a fixture variant' has no timeout_seconds and CI is set, so nothing would answer it
```

`--use-auto-answers` confirms plain messages. Any other prompt needs an [auto answer](../tests/automatic-answers.md#an-auto-answer-for-each-prompt) in the sequence.

## Phase

A [phase](../profiles/phases.md) is the stage of testing the product is in. By default only `development` allows mocks and auto answers. If your default profile has another phase, such as `production`, the run doesn't start. The message has a line for each problem, such as:

```text
ERROR: phase 'production': the run does not start:
  - policy 'require_real_hardware' (built in): mock instruments are on (--mock-instruments, on the command line or in addopts). Fix: turn them off for this run, or set `require_real_hardware: false` under phases.production in testerkit.yaml
  - policy 'require_operator_answers' (built in): auto answers are on. Fix: drop --use-auto-answers / TESTERKIT_USE_AUTO_ANSWERS / the profile's use_auto_answers, or set `require_operator_answers: false` under phases.production in testerkit.yaml
```

`--test-phase development` keeps the profile's limits and saves the run as `development`.

## Exit code

The server decides by the exit code of each command: 0 is a success, anything else a failure. For `pytest`:

| Exit code | Meaning |
|---|---|
| 0 | the tests passed |
| 1 | a test failed or had an error, such as a mock without a value |
| 2 | the run was stopped, for example at a prompt, or a sequence doesn't fit its tests |
| 4 | the run didn't start, for example because of its phase or a wrong setting |
| 5 | no test was selected |

pytest lists [all its codes](https://docs.pytest.org/en/stable/reference/exit-codes.html). `testerkit validate` ends with 1 if a file is wrong.

To see each step in the CI server's own list of results, add `--junitxml=results.xml` to the `pytest` command. pytest then writes a [JUnit file](https://docs.pytest.org/en/stable/how-to/output.html#creating-junitxml-format-files), a format that CI servers read.

To see that a bad reading fails, [give a mock a failing value](../stations/run-without-hardware.md#failing-value) once.

## Related pages

- [Outcomes](../runs/outcomes.md): what TesterKit saves for a run that failed or stopped.
- [Validation](../configuration/validation.md): what `testerkit validate` checks.
- [Set up a station PC](station-pc.md): bring the checked project to a bench.
