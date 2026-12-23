# Files and images

A screenshot, a photo of the board or a boot log can explain a failure that a number can't. `observe` saves the file with the test it belongs to.

Without it, the picture is on somebody's memory stick, with a name that made sense that day.

For a trace you want to zoom into, save a [waveform](waveforms.md) and not a picture of one.

## Attach a file

```python
# tests/test_ripple.py
def test_ripple(powered, scope, dmm, observe, verify, tmp_path):
    screen = tmp_path / "screen.png"
    screen.write_bytes(scope.screenshot())
    observe("scope_screen", screen)
    verify("ripple", dmm.measure_ripple(), limit={"high": 0.05, "unit": "V"})
```

- **Give `observe` a `Path`.** The file is copied, so you can delete or overwrite the original.
- **`tmp_path`** is a folder of its own for each test ([pytest: tmp_path](https://docs.pytest.org/en/stable/how-to/tmp_path.html#the-tmp-path-fixture)).
- **Attach before you judge.** A failed `verify` ends the test, and it's the failed board you want the picture of.

On the run's page, the **Measurements** tab has a list of **Artifacts** with a button for each file. A `.png` opens as an image and a `.log` or `.txt` as text.

A file that isn't there stops the test, and the step is [errored](../fundamentals/outcomes.md):

```text
E   FileNotFoundError: [Errno 2] No such file or directory: 'nope.png'
```

## What you can give it

| You have | It's saved as |
|---|---|
| A `Path` | A copy, with the same ending |
| Bytes, such as `scope.screenshot()` | `.bin` |
| A Pydantic model | `.json` |
| A [`Waveform`](waveforms.md), or a list of numbers | A channel, not a file |
| A piece of text | The text itself, not a file |

For an image, write the bytes to a `.png` first, as above. The file then keeps an ending that other programs know.

## Write a log while the test runs

For a serial console, open the file once and add to it:

```python
# tests/test_boot.py
import testerkit.files


def test_boot(powered, console, observe, verify):
    with testerkit.files.stream("uart_log", format="raw") as log:
        observe("uart_log", log)
        for line in console.lines_until("login:"):
            log.write(line)
    verify("boot_time", console.seconds(), limit={"high": 12.0, "unit": "s"})
```

The `observe` line, inside the `with`, links the file to the test. Without it the file is saved, but the test doesn't mention it.

## Good to know

- **A path written as text isn't a file.** `observe("screen", "C:/captures/screen.png")` saves those words and not the picture. Nothing warns you. Use `Path("C:/captures/screen.png")`.
- **Give two files in one test two names.** With the same name both are kept, but the test links only to the last.
- **A test that has files and no reading isn't in the Artifacts list.** Find its files under **Outputs** on the **Steps** tab, or on the **Files** page.
- **`testerkit show` doesn't list files.** Use the run's page.

Formats, and how to save a type of your own, are in the [data reference](../reference/data/index.md).
