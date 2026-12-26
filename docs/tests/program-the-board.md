# Program the board

At the end of this page, a step of your [sequence](../sequences/sequences.md) loads firmware with your chip vendor's command line tool, saves the tool's log and checks the version the board reports.

The files go into a copy of the [`04-sequence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence), whose instruments are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. If your boards arrive programmed, keep only the version check.

## Step

This script stands in for the vendor's tool, so you can run the page without a board:

```python
# tools/flash.py
"""Stands in for your vendor's tool: flash.py write <image>, or flash.py version."""
import sys
from pathlib import Path

CHIP = Path("chip.txt")  # stands in for the board's memory

if sys.argv[1] == "version":
    print(CHIP.read_text().strip())
else:
    image = Path(sys.argv[2])
    print("connecting to target", flush=True)
    if not image.exists():
        sys.exit(f"error: cannot read {image}")
    CHIP.write_text(image.read_text())
    print(f"programmed {image.name}, verify ok")
```

Its firmware is a text file, `firmware/power_board.bin`, with the line `1.4.2`. The test runs the tool, then asks the board for its version:

```python
# tests/test_program.py
import subprocess
import sys

TOOL = [sys.executable, "tools/flash.py"]  # your vendor's command goes here


def test_program(observe, tmp_path, image, version) -> None:
    log = tmp_path / "flash.log"
    try:
        with log.open("w") as out:
            subprocess.run(
                [*TOOL, "write", image],
                stdout=out, stderr=subprocess.STDOUT, timeout=60, check=True,
            )
    finally:
        observe("flash_log", log)

    reply = subprocess.run(
        [*TOOL, "version"], capture_output=True, text=True, timeout=10, check=True
    )
    found = reply.stdout.strip()
    observe("firmware_version", found)
    assert found == version
```

[`subprocess.run`](https://docs.python.org/3/library/subprocess.html#subprocess.run) starts a program and waits for it. `check=True` raises an error when the tool reports one. `timeout=60` ends a tool that hangs. `finally` saves the log also when the tool fails.

Because it judges the version, it is a test. An [action](../sequences/actions.md) is for steps without a verdict and warns if it judges.

**`--mock-instruments` doesn't replace the tool.** It replaces instruments only, so a connected board is programmed also in a run with mocks.

## Step position

Put the step after the one that turns the supply on, and before every test that needs the firmware:

```python
# tests/bench.py
import time


def power_on(psu) -> None:
    psu.set_voltage(5.0)
    psu.set_current_limit(0.5)
    psu.enable_output()
    time.sleep(0.5)  # until your rail has settled


def power_off(psu) -> None:
    psu.disable_output()
```

```yaml
# sequences/final.yaml
setup:
  - name: power_on
    action: tests/bench.py::power_on

steps:
  - name: program
    test: tests/test_program.py::test_program
    params: {image: firmware/power_board.bin, version: "1.4.2"}
    on_fail: stop
    retry: {max_retries: 0}

  - name: output
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}

cleanup:
  - name: power_off
    action: tests/bench.py::power_off
```

Check that 5 V and 0.5 A suit your board. `test_rail_within_spec` is the example's own test of the 3.3 V rail.

`params` gives `test_program` its `image` and `version`. Keep the quotes: without them, YAML reads a version such as `1.4` as a number, which never equals the text from the board.

Run it from the project folder with `pytest --sequence final`. `testerkit show <run id>` prints, among other lines (the file's address is shortened):

```text
   1. program [steps]: passed
      observed flash_log=file://…/flash_log.log, firmware_version=1.4.2 at image=firmware/power_board.bin, version=1.4.2
```

## Failure handling

| What happened | Outcome of the step |
|---|---|
| The tool reported an error or ran out of time | errored |
| The board reports another version | failed |

Both stop the sequence here, and `power_off` still runs, also when `power_on` itself breaks. An error does so by default, a failure because of `on_fail: stop`. With the firmware file missing, pytest prints:

```text
sequences/final.yaml::power_on PASSED                                    [ 25%]
sequences/final.yaml::program FAILED                                     [ 50%]
sequences/final.yaml::output SKIPPED (not started: the run is stopping)  [ 75%]
sequences/final.yaml::power_off PASSED                                   [100%]
```

pytest prints FAILED for both outcomes; `testerkit show` tells errored from failed. pytest names only the tool's exit status. The tool's own message is in `flash_log`, on the **Files** tab of the [run's page](../operator-ui/run-page.md):

```text
connecting to target
error: cannot read firmware/power_board.bin
```

## Retry caution

A [retry](retries.md) runs the whole test again, so it writes the board again. Some chips have memory that can be written only once. `max_retries: 0` keeps a retry that is set for the whole sequence away from this step.

A stop or a timeout can leave the board partly written. Program it again before you use it.

## Related pages

- [Setup and cleanup](../sequences/setup-and-cleanup.md): when `power_off` runs.
- [Inputs and outputs](inputs-and-outputs.md): how the version and the parameters are saved.
- [Attach a file](attach-a-file.md): more on saving logs.
