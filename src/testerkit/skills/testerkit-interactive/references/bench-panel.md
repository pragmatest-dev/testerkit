# A live bench panel

A page the engineer keeps open while working: live readings, a few controls, the part's
limits. It goes in the project's `ui/` folder and `testerkit serve` hosts it.

This file is all you need. TesterKit does the parts below; do not read its source to check.

| Need | Use | Not |
|---|---|---|
| Server, port, address | `ui/<name>.py` with `@ui.page("/<name>")`, then `testerkit serve` | `ui.run()`, a script of your own |
| Connect, check identity, load drivers | `testerkit.connect(station)`, `station.instrument(role, reserve=False)` | building drivers yourself |
| Share the bench with tests | `station.reservation(role)` around each short job | holding the bench while idle |
| Run the bench | the class the tests use, in `drivers/` | a second copy of the power-up sequence |
| Save the readings | nothing: every driver call through the station is saved as a channel | a file of your own |
| Limits, and in spec or not | `part.get_limit(...)`, then `value in limit` | typing a limit in, comparing `low` and `high` |
| Header, menu, page width | `create_layout`, `page_layout`, `page_header` | your own |

## 1. One bench class, shared with the tests

How this bench powers up, reads and turns off belongs in one plain class that knows nothing
of pytest or the page. The tests, the panel and a debugger all use it, so they do the same
thing. If the tests keep such code in `conftest.py`, move it here and have the fixture use it;
run the tests once to show nothing changed.

```python
# drivers/buck_bench.py
class BuckBench:
    def __init__(self, psu, eload, dmm):  # the station's role names
        self.psu, self.eload, self.dmm = psu, eload, dmm

    def set(self, volts, amps):
        self.psu.set_voltage(volts)
        self.psu.output_on()
        self.eload.set_current(amps)

    def read(self):
        return {
            "vin": self.psu.measure_voltage(),
            "vout": self.dmm.measure_dc_voltage(),
            "load": self.eload.measure_current(),
        }

    def off(self):
        self.eload.set_current(0)
        self.psu.output_off()
```

```python
# tests/conftest.py
@pytest.fixture
def bench(psu, eload, dmm):
    bench = BuckBench(psu=psu, eload=eload, dmm=dmm)
    yield bench
    bench.off()
```

What only a test does (`context.configure`, `context.observe`, `verify`) stays in the tests.

## 2. The page

Keep this shape; change the station, the class and the readings.

```python
# ui/buck.py
"""testerkit serve, then http://localhost:8000/buck"""

import asyncio
import threading
import time
from collections import deque
from contextlib import ExitStack, contextmanager

import testerkit
from nicegui import app, run, ui
from testerkit.config_errors import ConfigError
from testerkit.instruments.locks import ResourceInUse
from testerkit.parts.context import PartContext
from testerkit.ui import create_layout, page_header, page_layout

from drivers.buck_bench import BuckBench

station = testerkit.connect("buck_bench")
part = PartContext.from_file("parts/buck_5v.yaml")
one_job = threading.Lock()  # a click and the reader are one session, so a reservation lets both in
status = {"text": "Connecting"}
points = deque(maxlen=600)  # (time, reading), newest last


@contextmanager
def bench(timeout=0):
    """The bench for one short job. ResourceInUse while a test has any of its instruments."""
    with one_job, ExitStack() as held:
        for role in station.config.instruments:
            station.instrument(role, reserve=False)
            held.enter_context(station.reservation(role, timeout=timeout))
        yield BuckBench(**station.instruments)


def read():
    with bench() as b:
        points.append((time.time(), b.read()))


def apply(volts, amps):
    with bench(timeout=2) as b:
        b.set(volts, amps)


def off():
    with bench(timeout=2) as b:
        b.off()


async def read_forever():
    while True:
        try:
            await run.io_bound(read)
            status["text"] = "Live"
        except ResourceInUse:
            status["text"] = "Paused: a test has the bench"
        except Exception as error:
            status["text"] = f"Cannot read the bench: {error}"
        await asyncio.sleep(1)


@app.on_startup
async def start():
    await run.io_bound(station.start)
    app.state.buck = asyncio.create_task(read_forever())


@app.on_shutdown
async def stop():
    app.state.buck.cancel()
    await asyncio.to_thread(station.stop)


def vout_limit(now):
    """The limit at this setting; None when the part is off or has no limit here."""
    if now["vin"] < 4.5:
        return None
    try:
        return part.get_limit("output_voltage", load_current=round(now["load"], 2))
    except ConfigError:
        return None


@ui.page("/buck")
def page():
    create_layout("Buck bench")
    with page_layout():
        page_header("Buck bench", icon="speed")
        ui.label().bind_text_from(status, "text")
        with ui.row().classes("items-start gap-4"):
            volts = ui.number("Input voltage", value=12, suffix="V", validation={
                "4.5 to 18 V": lambda v: v is not None and 4.5 <= v <= 18})
            amps = ui.number("Load", value=0, suffix="A", validation={
                "0 to 3 A": lambda v: v is not None and 0 <= v <= 3})

            async def click(job, *values):
                try:
                    await run.io_bound(job, *values)
                except Exception as error:
                    ui.notify(str(error), type="negative")

            async def set_clicked():
                if volts.validate() and amps.validate():
                    await click(apply, volts.value, amps.value)

            ui.button("Set", on_click=set_clicked).classes("mt-3")
            ui.button("Off", on_click=lambda: click(off)).props("outline").classes("mt-3")
        with ui.element("div").classes("w-full grid grid-cols-1 md:grid-cols-2 gap-4"):
            card("vout", "Output voltage", "V", limit=vout_limit)
            card("vin", "Input voltage", "V")
            card("load", "Load current", "A")


def card(name, title, unit, factor=1, limit=None):
    with ui.card().classes("w-full"):
        ui.label(title)
        value = ui.label("-").classes("text-3xl font-semibold")
        verdict = ui.label()
        chart = ui.echart({
            "animation": False,
            "grid": {"left": 60, "right": 16, "top": 8, "bottom": 24},
            "xAxis": {"type": "time"},
            "yAxis": {"type": "value", "scale": True},
            "series": [{"type": "line", "showSymbol": False, "data": []}],
        }).classes("w-full h-40")

    def paint():
        if not points:
            return
        now = points[-1][1]
        value.set_text(f"{now[name] * factor:.5g} {unit}")
        value.classes(add="" if status["text"] == "Live" else "opacity-40",
                      remove="opacity-40" if status["text"] == "Live" else "")
        applies = limit(now) if limit else None
        if applies is not None:
            good = now[name] in applies
            edges = [f"{text} {edge * factor:.5g}" for text, edge in
                     (("min", applies.low), ("max", applies.high)) if edge is not None]
            verdict.set_text(f"{'In spec' if good else 'Out of spec'}: {', '.join(edges)} {unit}")
            verdict.classes(replace="text-green-700" if good else "text-red-700")
        elif limit:
            verdict.set_text("No limit at this setting")
            verdict.classes(replace="text-slate-500")
        chart.options["series"][0]["data"] = [[t * 1000, p[name] * factor] for t, p in list(points)]
        chart.update()

    ui.timer(1, paint)
```

## What goes wrong

- **`min=`/`max=` on `ui.number` change the value.** 30 typed into `max=16` becomes 16 and is
  applied. Use `validation=` and `validate()`, which refuse it. Refuse unsafe combinations too
  (heat: volts across the part times amps).
- **A limit holds only at its conditions.** Elsewhere say "No limit at this setting", and never
  judge with the output off. Where only the maximum counts, pass `comparator=Comparator.LE`
  (`testerkit.models.enums`), as the tests do.
- **Go through every characteristic in the part file.** Judge each one the readings can give, also one
  worked out from two of them (dropout is input minus output): add it to what `read()` returns and
  give it a card. Tell the user which ones the panel does not judge.
- **Show what your own `read()` returned.** Readings taken together stay together and are surely
  from this bench. `channel_data("dmm.dc_voltage")` hears every station that has a `dmm` role.
- **Read once a second.** Every reading and reservation is stored while the page is open. Say so if
  the user hunts something shorter than that.
- **Drivers block.** Call them inside `run.io_bound`, never directly in a click.
- **A test turns the outputs off when it ends.** Show it; do not turn them on again.

## Show it, then check it

1. Run `testerkit serve` in the background (`--port` when 8000 is taken). A page that did not
   load is named in its output with the error.
2. The moment the page loads, before any check, write to the user: the address, that readings are
   live, and to leave Set alone until you say the controls are checked. They can watch it meanwhile.
3. In a browser: set a value and see the readings follow; try one value that must be refused; look
   at one screenshot. With no browser tool, run a short Playwright script with
   `uv run --no-project --with playwright python <script>`. If no browser starts, say what you
   could not check. Never search the disk for one.
4. Run the bench's tests once with the page open. They pass, and the page pauses and resumes.
5. Turn the outputs off, and tell the user the controls are ready.
