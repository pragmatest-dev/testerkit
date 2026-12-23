# Build your own operator page

The standard screens fit most benches. Build your own when an operator needs three large buttons and nothing else, or when you want live readings next to your own controls. You write it in Python with [NiceGUI](https://nicegui.io/documentation), the library the standard screens use.

> **Draft note, remove before publishing.** Run and clicked through on 0.7.2 (main `87c5dabd`), 2026-12-23. Screenshot to be added.

## A bring-up page

It has three buttons, a live reading and the last five runs:

```python
# scripts/my_page.py
import testerkit
from nicegui import app, run, ui
from testerkit.queries import RunsQuery
from testerkit.ui import bind_channel_store, channel_data, data_table, page_header, page_layout

station = testerkit.connect("bench_1")


def start():
    station.start()
    bind_channel_store(station.channel_store)
    station.instrument("psu")
    station.instrument("dmm")


app.on_startup(start)
app.on_shutdown(station.stop)


@ui.page("/")
def bringup():
    with page_layout():
        page_header("Bring-up", icon="build")
        reading = ui.label("No reading yet").classes("text-3xl")

        def show(sample):
            reading.text = f"{sample.value} V"

        channel_data("dmm.dc_voltage").subscribe(show)

        async def turn_on():
            await run.io_bound(station.instrument("psu").set_voltage, 5.0)
            await run.io_bound(station.instrument("psu").enable_output)

        async def read():
            await run.io_bound(station.instrument("dmm").measure_dc_voltage)

        async def turn_off():
            await run.io_bound(station.instrument("psu").disable_output)

        with ui.row():
            ui.button("Supply on", on_click=turn_on)
            ui.button("Read", on_click=read)
            ui.button("Supply off", on_click=turn_off)

        with RunsQuery() as query:
            runs = query.list_recent(limit=5)
        data_table(
            columns=[
                {"name": "serial", "label": "Serial", "field": "serial"},
                {"name": "outcome", "label": "Outcome", "field": "outcome"},
            ],
            rows=[
                {"id": r.run_id, "serial": r.uut_serial_number, "outcome": str(r.outcome)}
                for r in runs
            ],
            row_key="id",
        )


ui.run(host="127.0.0.1", port=8138, reload=False, show=False)
```

```bash
PYTHONPATH=. python scripts/my_page.py
```

Open `http://localhost:8138`. The page says "No reading yet". Press **Supply on**, then **Read**, and it says `3.29 V`.

## How it works

- **`connect()` gives you the bench,** as in [a script](interactive-sessions.md). It opens when the page's program starts and closes when it stops.
- **`channel_data("dmm.dc_voltage")` calls your function at each new reading.** The name is the instrument's role and then the driver's method without `measure_`. The **Channels** screen lists the names.
- **`run.io_bound` keeps the page alive.** An instrument can take seconds to answer. Called directly, it would freeze the page for everyone.
- **`RunsQuery` reads saved runs.** Use it for everything already on disk.

`page_layout`, `page_header` and `data_table` make your page look like the standard ones. You can leave them out and use plain NiceGUI.

## Start a test from your page

Don't run tests inside the page. Ask `testerkit serve` to start them. It then saves the run and shows it live:

```python
import requests

answer = requests.post(
    "http://127.0.0.1:8000/api/runs",
    json={"uut_serial_number": "PB-0021", "sequence": "power_board"},
    timeout=10,
)
print(answer.json()["live_url"])
```

Send the operator to that address. The page and the test can't hold the same instruments at once, so a page that starts tests shouldn't call `connect()` for them.

## Good to know

- **Turn outputs off yourself.** Closing the browser changes nothing on the bench, and neither does `station.stop()`.
- **Two people can open the page.** Both then control the same supply.
- **Keep `host="127.0.0.1"`.** NiceGUI listens on the whole network if you leave it out, and your page has no login. See [Who can reach TesterKit](who-can-reach-testerkit.md).
- **Buttons here don't judge or save a result.** Only a run does.
