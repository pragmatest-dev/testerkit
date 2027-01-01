# Custom pages

Add a page of your own to the operator UI, for example a gauge for the voltage you watch during bring-up. You need a TesterKit project and the [operator UI](tour.md) running with `testerkit serve`. Pages are written in Python with [NiceGUI](https://nicegui.io/documentation), which is installed with TesterKit.

## Page file

Put the page in the project's `ui/` folder. This one shows the last voltage the multimeter read:

```python
# ui/bringup.py
from nicegui import ui

from testerkit.ui import channel_data, create_layout, page_header, page_layout


@ui.page("/bringup")
def bringup():
    create_layout("Bring-up")
    with page_layout():
        page_header("Bring-up", icon="speed")
        with ui.card().classes("w-96"):
            ui.label("Rail voltage, 0 to 5 V")
            reading = ui.label("No reading yet")
            gauge = ui.echart({"series": [
                {"type": "gauge", "min": 0, "max": 5, "detail": {"show": False}, "data": []},
            ]})

    def show(sample):
        reading.text = f"{sample.value:.3f} V at {sample.received_at.astimezone():%H:%M:%S}"
        gauge.options["series"][0]["data"] = [{"value": sample.value}]
        gauge.update()

    channel_data("dmm.dc_voltage").subscribe(show)
```

`@ui.page("/bringup")` sets the address. Restart `testerkit serve` and open `http://127.0.0.1:8000/bringup`. The page isn't in the menu, so bookmark it.

`testerkit serve` loads every `.py` file directly in `ui/` when it starts, except those whose name starts with `_`. While you write a page, `testerkit serve --reload` restarts it each time you save. **A restart stops the runs that were started from the browser.**

## Live data

`channel_data("dmm.dc_voltage")` calls `show` for each new reading. The name is a [channel](../data/channels.md). A test or a script saves readings to it, for example with [`stream`](../tests/stream-a-signal.md); a driver call [saves nothing](../stations/recorded-calls.md). The [Channels](channels.md) screen lists the names in your project.

The page doesn't touch an instrument. It shows what runs and scripts of the same project save, so it says "No reading yet" until one of them saves a reading. **In a project with real instruments, `pytest` controls them.** In the [`07-profiles` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/07-profiles) they are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. Its test saves each voltage with `stream("dmm.dc_voltage", reading)`. To see the gauge move, run a test there in another terminal:

```bash
pytest
```

![The page Bring-up: the reading 3.3 V with its time, above a gauge from 0 to 5 V](../_assets/operator-ui/custom-pages.png)

**The gauge keeps the last reading after a run ends.** The time beside it, in the time zone of the server, says how old it is. Don't use the page to decide that a rail is off.

If two stations of the project have a `dmm` role, the gauge shows the readings of both.

**On a page with many channels, don't draw for every reading.** Keep the newest reading in a variable, and draw from one [`ui.timer`](https://nicegui.io/documentation/timer), such as every 0.1 seconds.

To control instruments from a page, connect to the bench first: see [Use the bench from Python](../runs/use-the-bench.md).

## Own server

A script can show live readings with a server of its own. It connects to the station and calls `bind_channel_store` once at the start, which `testerkit serve` does for the pages in `ui/`. When the server stops, it stops the station:

```python
# scripts/bench_monitor.py
from nicegui import app, ui

import testerkit
from testerkit.ui import bind_channel_store, channel_data

bench = testerkit.connect("bench_01", mock=True)
bench.start()
app.on_startup(lambda: bind_channel_store(bench.channel_store))
app.on_shutdown(bench.stop)


@ui.page("/")
def monitor():
    reading = ui.label("No reading yet")
    channel_data("dmm.dc_voltage").subscribe(
        lambda sample: reading.set_text(f"{sample.value:.3f} V")
    )

    def read():
        volts = bench.instrument("dmm").measure_dc_voltage()
        bench.observe("dmm.dc_voltage", volts, unit="V")

    ui.timer(1.0, read)


ui.run(host="127.0.0.1", reload=False)
```

**Without `mock=True`, it reads the real multimeter,** unless the project's [settings](../stations/mocks.md#whole-bench) ask for mocks.

For [events](../data/events.md) instead of readings, use `subscribe` from `testerkit.ui`. `subscribe(bench.event_store, show_event, replay="none")` calls your function `show_event` with each new event.

## Shared layout

These functions from `testerkit.ui` make the page look like the built-in ones:

| Function | What it adds |
|---|---|
| `create_layout(title)` | the menu and the header bar |
| `page_layout()` | the page area; put your content inside it |
| `page_header(title, icon=...)` | the title line |
| `data_table(columns=..., rows=..., row_key=...)` | a table |
| `format_datetime(time)` | a time in the browser's time zone, for a table column named in `time_columns` |

## Colours and fonts

Your page has the look of the built-in pages once it calls one of `create_layout`, `page_layout`, `page_header` or `data_table`, or draws one of TesterKit's tables or live panels, also with a server of your own.

Name a colour by what it is for, and it matches the built-in pages:

| For | Tailwind classes | CSS variables |
|---|---|---|
| the page; cards and tables; column headings and hover | `bg-surface`, `bg-raised`, `bg-sunken` | `--tk-surface`, `--tk-surface-raised`, `--tk-surface-sunken` |
| lines | `border-line`, `border-line-strong` | `--tk-line`, `--tk-line-strong` |
| the edge of a field or a button | `border-line-control` | `--tk-line-control` |
| text | `text-text`, `text-muted` | `--tk-text`, `--tk-text-muted` |
| links and the chosen tab | `text-accent`, `bg-accent-soft` | `--tk-accent`, `--tk-accent-soft` |
| a filled button | `bg-action`, `bg-action-hover` | `--tk-action`, `--tk-action-hover` |
| outcomes | `text-pass`, `text-fail`, `text-warn`, `text-skip`, `text-run`; a soft ground as in `bg-pass-soft` | `--tk-pass`, `--tk-pass-soft` and so on |
| chart series: lines and fills, not text, because some are light | `bg-chart-1` to `bg-chart-8` | `--tk-chart-1` to `--tk-chart-8` |

```python
ui.label("Out of range").classes("bg-fail-soft text-fail px-2 rounded")
ui.element("div").style("border-left: 3px solid var(--tk-accent)")
```

Corners and shadows have CSS variables only: `--tk-radius` for cards and menus, `--tk-radius-small` for fields and buttons, `--tk-shadow-raised` for what stands on the page and `--tk-shadow` for what floats above it.

The page is grey, and what you read stands on white cards and tables. **Put a chart of your own in a `ui.card()`,** as the example above does, or it stands on the grey page.

A class or a style that you put on an element wins over the built-in look.

**A colour of your own, such as `bg-white` or `#333333`, stays the same when the page is [dark](tour.md#screens), so its text can become unreadable.** Use the names above: each has a light and a dark value. A page with `create_layout` has the light and dark switch in its menu. A page without it stays light.

Importing from `testerkit.ui` also changes NiceGUI's defaults: tabs are compact with the icon beside the word, input fields are compact, and a `ui.echart` takes the colours of the built-in charts. A chart or an element that sets its own keeps it. There are eight chart colours, and a ninth series starts again with the first. Give that one `"lineStyle": {"type": "dashed"}`, as the built-in charts do.

## Load errors

A page that doesn't load is left out, and the server and the other pages still start. The reason is in the output of `testerkit serve`. Here `ui/scope.py` imports a module that doesn't exist (the traceback is shortened):

```text
ui/scope.py did not load and is left out
Traceback (most recent call last):
  ...
  File "ui/scope.py", line 3, in <module>
    import scope_driver
ModuleNotFoundError: No module named 'scope_driver'
```

Its address then says "This page doesn't exist." Modules in the project folder, such as `drivers`, can be imported.

## Related pages

- [Use the bench from Python](../runs/use-the-bench.md): connect to a station and control its instruments.
- [Extension points](../integrations/extension-points.md): the other places where your code can join in.
- [`live_monitor_ui.py`](https://github.com/pragmatest-dev/testerkit/blob/main/examples/09-instrument-streaming/scripts/live_monitor_ui.py): a gauge and a rolling chart, as a script with a server of its own.
