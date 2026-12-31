# Extension points

An extension point is a place where TesterKit runs code or reads a template that you wrote. For example, `testerkit discover` can also find a load box that speaks a protocol of its own.

You don't need one for a new instrument: a [driver](../stations/drivers.md) is a plain Python class that you name in the station file.

## Discovery plugins

`testerkit discover` finds instruments through [backends](../stations/find-instruments.md#backends) such as VISA. A discovery plugin adds one of yours:

```python
# bench_tools/discovery.py
from testerkit.instruments.discovery import InstrumentDiscovery, InstrumentInfo


class LoadBoxDiscovery(InstrumentDiscovery):
    name = "loadbox"

    def discover(self) -> list[str]:
        return ["loadbox://192.168.1.120"]

    def get_info(self, resource_name: str) -> InstrumentInfo | None:
        return InstrumentInfo(manufacturer="Acme", model="LB-4", serial="LB4-0012")
```

`discover` returns the addresses that answer, and `get_info` the identity behind one of them, or `None`. Here both are fixed values, so nothing is contacted. In yours, ask the instrument, and only for its identity: a scan can run while the instrument is in use.

TesterKit finds the class through an [entry point](https://packaging.python.org/en/latest/specifications/entry-points/), a line in the `pyproject.toml` of the package that contains it:

```toml
[project.entry-points."testerkit.discovery"]
loadbox = "bench_tools.discovery:LoadBoxDiscovery"
```

Install the package next to TesterKit, for example with `pip install -e .` in the package's folder, and scan:

```bash
testerkit discover --protocol loadbox
```

This is part of the output:

```text
LOADBOX: Found 1 instrument(s)
------------------------------------------------------------
  Acme LB-4 (SN: LB4-0012) (loadbox://192.168.1.120)
```

`testerkit discover` without an option and `testerkit station setup` ask the plugin too.

For a [test fixture](../fixtures/fixtures.md) that can identify itself, for example with an ID chip, use the base class `FixtureDiscovery` in the same way. `testerkit fixture setup` asks those plugins, and `testerkit discover` doesn't.

**A plugin whose package can't be imported is left out without a message.** Name it, and the scan refuses the name and lists the ones it knows, so you see which plugins were loaded:

```bash
testerkit discover --protocol loadbox
```

If the plugin's `discover` raises an `ImportError`, the scan says `Not searched.` and the error's text, so name the missing package and the command that installs it there. If `get_info` raises one, the scan lists what was found as `could not identify`, then says `Not identified.` and the text. After another error in either, it says `No instruments found`.

## Driver libraries

TesterKit [records the calls](../stations/recorded-calls.md) a test makes to a driver. What it records from a driver library, such as PyMeasure, is decided by an observer. You can replace the observer of a library that TesterKit [recognises](../reference/driver-libraries.md):

```python
# bench_tools/observers.py
from testerkit.instruments.observer import DriverObserver


class SpectrometerObserver(DriverObserver):
    driver_libraries = ["seabreeze"]

    def on_call(self, name, args, kwargs, result) -> None:
        if name == "intensities":
            self.emit.read(f"{self.role}.spectrum", result, method=name)
```

```toml
[project.entry-points."testerkit.observers"]
seabreeze = "bench_tools.observers:SpectrometerObserver"
```

`on_call` runs after each method call, with its result. `emit.read` saves a reading in a [channel](../data/channels.md), here `spectrometer.spectrum` for an instrument named `spectrometer`. Without this observer, `intensities()` is not recorded, because the name doesn't start like a reading.

**A library that TesterKit doesn't recognise can't have an observer of its own.** For one, and for your own drivers, give the methods [names that are recorded](../stations/recorded-calls.md#recorded-calls), such as `read_spectrum`.

## Stored objects

When a test records an object with `observe`, TesterKit saves it as a [file](../data/files.md). For a class of your own, you choose the format with a method, `testerkit_serialize`. [Attach a file](../tests/attach-a-file.md#your-own-objects) has an example.

For a class you can't change, register a function in `conftest.py`, the file pytest loads before the tests. `Trace` stands for that class:

```python
# tests/conftest.py
from pathlib import Path

from scope_tools import Trace

from testerkit.data.files import register_serializer


def write_trace(trace: Trace, dest: Path) -> None:
    dest.write_text("\n".join(str(point) for point in trace.points))


register_serializer(Trace, extension=".txt", mime="text/plain", write=write_trace)
```

`dest` is the path to write to. `mime` is the [media type](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/MIME_types) saved with the file. A registered function also replaces a built-in format, but not a class's own `testerkit_serialize`.

## Report templates

A [report](../analysis/reports.md) is made from an HTML template. Put your own in `reports/templates/` of the project, written for [Jinja](https://jinja.palletsprojects.com/en/stable/templates/):

```html
<!-- reports/templates/short.html -->
<h1>{{ data.uut_serial_number }}: {{ data.outcome }}</h1>
<table>
  {% for m in data.measurements %}
  <tr><td>{{ m.measurement_name }}</td><td>{{ m.value | fmt_value }} {{ m.unit }}</td><td>{{ m.outcome }}</td></tr>
  {% endfor %}
</table>
```

Name it without `.html`, in the project folder:

```bash
testerkit show da1a1d56 -f html -t short -o short.html
```

A template named `default` replaces the built-in report. An unknown name ends in a Python traceback, whose last line has `Template 'nope' not found` and the places that were searched.

## UI pages

`testerkit serve` also shows the pages in the project's `ui/` folder. A page is a Python file written with NiceGUI, the library the built-in pages use. If one doesn't load, the others still do. [Custom pages](../operator-ui/custom-pages.md) shows how to write one.

## Related pages

- [Find instruments](../stations/find-instruments.md): the scan and its built-in backends.
- [Recorded driver calls](../stations/recorded-calls.md): what is saved without an observer of yours.
- [Reports](../analysis/reports.md): make a report of a run.
- [Custom pages](../operator-ui/custom-pages.md): a page with live readings.
