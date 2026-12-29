# Attach a file

At the end of this page, a photo, a log and a file of your own format are saved with the run, and you can open them on its page. [Inputs and outputs](inputs-and-outputs.md) explains `observe`, which saves them. For an oscilloscope trace, use a [waveform](capture-a-waveform.md), which you can plot.

The files are those of a copy of the [`10-artifacts-and-byte-streams` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/10-artifacts-and-byte-streams), where Python code stands in for a power supply and a camera.

Two of the tests use the supply through `powered_psu`, the fixture from [Write a test](write-a-test.md#safe-exit) that switches it off, also after an error. Create a `conftest.py` with it, starting with `import time` and `import pytest`. The example's supply class lacks three functions that the fixture calls:

```python
# drivers/psu.py (excerpt)
class PSU:
    ...  # the rest stays the same

    def set_current_limit(self, amps: float) -> None: ...
    def enable_output(self) -> None: ...
    def disable_output(self) -> None: ...
```

**For a real supply, fill them with your library's calls;** as they stand, they do nothing.

## One file

Give `observe` a name and a Python [`Path`](https://docs.python.org/3/library/pathlib.html#basic-use):

```python
# tests/test_photo.py
from drivers import snapshot_uut

from testerkit import Limit

RAIL = Limit(low=4.75, high=5.25, unit="V")


def test_rail_with_photo(observe, verify, powered_psu, tmp_path) -> None:
    photo = tmp_path / "uut.png"
    snapshot_uut().save(photo)
    observe("uut_photo", photo)

    verify("v_rail", powered_psu.measure_voltage(), RAIL)
```

`snapshot_uut`, from the example's `drivers` folder, draws a picture in place of a camera. `tmp_path` is a [pytest fixture](https://docs.pytest.org/en/stable/how-to/tmp_path.html#the-tmp-path-fixture), a new folder for each test.

TesterKit copies the file and keeps its ending, here `.png`. The test may then change or delete the original.

**Attach before you judge.** A failed `verify` stops the test, so an `observe` after it never runs.

**A path written as text saves only the text,** without a warning: `observe("uut_photo", "uut.png")`. Use `Path("uut.png")`.

**Give each file in a test its own name.** With the same name twice, both files are kept, but the run's **Files** tab shows only the last, and TesterKit gives a warning.

A file that doesn't exist stops the test, and the test is errored:

```text
FileNotFoundError: [Errno 2] No such file or directory: 'nope.png'
```

## Growing file

To save a log while the test runs, open it with `testerkit.files.stream` and write to it:

```python
# tests/test_supply_log.py
import time

import testerkit.files


def test_supply_log(observe, powered_psu) -> None:
    with testerkit.files.stream("supply_log", format="jsonl") as log:
        observe("supply_log", log)
        for _ in range(5):
            volts, amps = powered_psu.measure_voltage(), powered_psu.measure_current()
            log.write({"voltage": volts, "current": amps})
            time.sleep(0.1)
```

With `format="jsonl"`, each `write` adds one line of JSON. With `format="raw"`, it adds bytes as they are, such as those from a serial port. Text must be encoded first: `line.encode()`.

Call `observe` inside the `with` block, before the first `write`. If an error then stops the test, what was written is saved and the test refers to it. Without `observe`, the file is on the [Files screen](../operator-ui/files.md), but not on the run's **Files** tab.

## Your own objects

`observe` also takes these values directly:

| Value | Saved as |
|---|---|
| Bytes | `.bin` |
| An image from the [Pillow](https://pillow.readthedocs.io/en/stable/) library | `.png` |
| A data object (model) from the [Pydantic](https://docs.pydantic.dev/latest/) library | `.json` |
| A pandas table | `.parquet` |

For a class of your own, add a method that writes the file:

```python
# tests/test_cal_table.py
class CalTable:
    testerkit_extension = ".csv"
    testerkit_mime = "text/csv"

    def __init__(self, gain: float, offset: float) -> None:
        self.gain = gain
        self.offset = offset

    def testerkit_serialize(self, dest) -> None:
        dest.write_text(f"gain,offset\n{self.gain},{self.offset}\n")


def test_cal_table(observe) -> None:
    observe("cal_table", CalTable(1.0002, 0.0013))
```

TesterKit calls `testerkit_serialize` with the `Path` to write to. Without that method, an object that TesterKit has no format for is saved as a Python pickle, `.pkl`, and a warning names its class.

## Result page

Run `pytest`, then `testerkit serve`, and open the run under **Results**. Its **Files** tab shows a card for each file, under the test that saved it.

Common image formats such as `.png` and `.jpg`, text (`.txt`, `.log`), JSON, PDF, HTML, video and `.bin` files open on the page. Others, such as `.csv`, `.jsonl` and `.tif`, open in a new browser tab or are downloaded, as your browser decides.

## Related pages

- [Files](../data/files.md): where files are stored.
- [Files screen](../operator-ui/files.md): find a file without knowing its run.
- [Stream a signal](stream-a-signal.md): record numbers over time.
