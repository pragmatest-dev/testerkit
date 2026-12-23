# Program the board

Many boards need firmware before you can test them. Your chip vendor's command line tool already does it. Run that tool from a test, and loading becomes a step of the [sequence](sequences.md): its log and the firmware version are saved with the unit, and no board is tested with the wrong firmware.

If the boards arrive programmed, keep only the version check.

> **Draft note, remove before publishing.** Run on 0.7.2 (main `87c5dabd`), 2026-12-23, on Linux with simulated instruments. Outputs are trimmed to the lines that matter.

## Write the step

This small script stands in for the vendor's tool, so that you can try the example without a board:

```python
# tools/flash.py
"""Stands in for your vendor's tool: flash.py write <image>, or flash.py version."""
import sys
from pathlib import Path

CHIP = Path("chip.txt")  # plays the board's memory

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

Its "firmware" is a text file, `firmware/power_board.bin`, with one line: `1.4.2`. The test runs the tool, then asks the board what it has:

```python
# tests/test_program.py
import subprocess
import sys

TOOL = [sys.executable, "tools/flash.py"]  # your vendor's command goes here


def test_program(observe, tmp_path, image, version):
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

[`subprocess.run`](https://docs.python.org/3/library/subprocess.html#subprocess.run) starts a program and waits for it.

- **`check=True` looks at the exit code.** Without it, a tool that failed looks like one that worked.
- **`timeout=60`** ends a tool that hangs, for example because no board answers.
- **`finally` saves the log in every case.** You need it most when the tool failed.
- **The version comes from the board,** not from the file name. That's what proves it.

## Put it first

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
    test: tests/test_board.py::test_output
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}

cleanup:
  - name: power_off
    action: tests/bench.py::power_off
```

[Turn things on and off](sequences.md#turn-things-on-and-off) has `power_on` and `power_off`. For new firmware, change the `params` line. The quotes matter: YAML reads `1.4` as a number.

## When it goes wrong

| What happened | The step is | Because |
|---|---|---|
| The tool failed or ran out of time | errored | It could be the cable, the programmer or the board |
| The board reports another version | failed | The board answered, and it's wrong |

Both stop the run and switch the board off. An error stops a sequence by default; for a failure, `on_fail: stop` does it. Here the image is missing:

```text
sequences/final.yaml::power_on PASSED
sequences/final.yaml::program FAILED
sequences/final.yaml::output SKIPPED (not started: the run is stopping)
sequences/final.yaml::power_off PASSED
E   subprocess.CalledProcessError: Command '[…]' returned non-zero exit status 1.
```

pytest shows only the exit code. The reason is in the saved log:

```text
connecting to target
error: cannot read firmware/power_board.bin
```

On the run's page, open the **Steps** tab. The log and `firmware_version` are under **Outputs**.

## Don't retry blindly

A second try can hide a bad contact, and some chips have memory that can be written only once. `max_retries: 0` keeps a [retry](retries.md) set for the whole sequence away from this step. If your tool has an exit code for one harmless problem, such as a busy programmer, handle that code in the test and nothing else.

## Good to know

- **`--mock-instruments` doesn't stop the tool.** It replaces instruments, not programs, so a board that's connected is programmed for real.
- **A stop or a time limit can leave a half-written board.** Program it again before you use it.
- **The time limit ends the tool itself,** not other programs the tool has started.
- **Start pytest in the project folder.** `tools/` and `firmware/` are looked up from there.

[Files and images](files-and-images.md) has more about saving files.
