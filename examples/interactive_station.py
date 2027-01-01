"""Interactive station monitor + control with NiceGUI.

Canonical example of a TesterKit station UI. Demonstrates:

- **Channel data** via ``channel_data`` — PSU readback, DMM readings,
  scope waveforms all update live from any process (this UI, pytest, scripts)
  that saves them. A driver call saves nothing by itself: this UI saves what it
  reads with ``station.observe``.
- **Session events** via ``ui_subscribe`` — instrument activity log and
  session table stream cross-process events from the shared EventStore.
- **Instrument control** — connect/disconnect, apply settings, take readings.

Run it in the folder of an example that names a ``default_station``::

    cd examples/06-station-instruments && uv run python ../interactive_station.py

Then in another terminal, run pytest to see events + channel data appear live::

    cd examples/06-station-instruments && uv run pytest --use-auto-answers
"""

from __future__ import annotations

import asyncio
import sys
from dataclasses import dataclass, field
from pathlib import Path

from nicegui import app, background_tasks, run, ui

# Ensure the parent repo is importable when running from examples/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import testerkit

# ``connect()`` returns a ``StationConnection`` context manager; the
# type is reached via ``testerkit.connect.StationConnection`` only when a
# script needs an explicit type annotation.
from testerkit.connect import StationConnection
from testerkit.data.channels.models import ChannelSample
from testerkit.models.station import StationInstrumentConfig
from testerkit.ui import bind_channel_store, channel_data
from testerkit.ui.components import create_instrument_activity, create_session_table
from testerkit.ui.shared.components import InstrumentToggle

# ---------------------------------------------------------------------------
# UI channel definitions — what the user wants to show, per instrument type.
# No TesterKit internals needed.  The user knows their instruments.
# ---------------------------------------------------------------------------


@dataclass
class ReadChannel:
    """A readable channel shown as a button + live readback."""

    label: str  # Button / display label
    method: str  # Driver method to call
    channel: str  # Channel ID suffix (role.{channel})


@dataclass
class SetChannel:
    """A settable parameter shown as a number input."""

    label: str
    method: str  # Driver method to call
    default: float = 0.0


@dataclass
class CardLayout:
    """Describes the UI for one readback instrument."""

    reads: list[ReadChannel] = field(default_factory=list)
    sets: list[SetChannel] = field(default_factory=list)


# The demo knows its instruments.  No prefix parsing needed.
_CARD_LAYOUTS: dict[str, CardLayout] = {
    "psu": CardLayout(
        reads=[
            ReadChannel("Voltage", "measure_voltage", "voltage"),
            ReadChannel("Current", "measure_current", "current"),
        ],
        sets=[
            SetChannel("Voltage", "set_voltage", 5.0),
            SetChannel("Current", "set_current", 0.5),
        ],
    ),
    "dmm": CardLayout(
        reads=[
            ReadChannel("Voltage", "measure_voltage", "voltage"),
            ReadChannel("DC Voltage", "measure_dc_voltage", "dc_voltage"),
            ReadChannel("Current", "measure_current", "current"),
            ReadChannel("DC Current", "measure_dc_current", "dc_current"),
            ReadChannel("Resistance", "measure_resistance", "resistance"),
        ],
    ),
    "eload": CardLayout(
        reads=[
            ReadChannel("Voltage", "measure_voltage", "voltage"),
            ReadChannel("Current", "measure_current", "current"),
        ],
        sets=[
            SetChannel("Current", "set_current", 0.5),
        ],
    ),
}


# ---------------------------------------------------------------------------
# Station — one physical station, initialized once at app startup
# ---------------------------------------------------------------------------

_station: StationConnection | None = None


def _get_station() -> StationConnection:
    """Return the station, raising if not yet initialized."""
    assert _station is not None, "Station not initialized"
    return _station


def _init_station() -> None:
    global _station
    _station = testerkit.connect(mock=True)  # the station a run would choose
    _station.start()
    if _station.channel_store:
        bind_channel_store(_station.channel_store)


def _shutdown_station() -> None:
    global _station
    if _station is not None:
        _station.stop()
        _station = None


app.on_startup(_init_station)
app.on_shutdown(_shutdown_station)


def _save(station: StationConnection, name: str, value: object) -> None:
    """Put what a driver returned in a channel; a mock with no value returns nothing."""
    if value is not None:
        station.observe(name, value)


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------


@ui.page("/")
def main_page() -> None:
    station = _get_station()
    ui.add_css(Path(__file__).parent / "static" / "station.css")
    config = station.config

    with ui.header().classes("bg-surface text-text border-b border-line items-center px-6"):
        ui.label(config.name).classes("text-lg font-semibold")

    with ui.column().classes("w-full max-w-7xl mx-auto p-6 gap-6"):
        # Build instrument cards from station config
        inst_configs = config.instruments or {}
        readback = []
        scopes = []
        for role, inst_config in inst_configs.items():
            if inst_config.type == "scope":
                scopes.append((role, inst_config))
            elif inst_config.type in _CARD_LAYOUTS:
                readback.append((role, inst_config))

        for i in range(0, len(readback), 2):
            with ui.row().classes("w-full gap-6"):
                for role, ic in readback[i : i + 2]:
                    _build_readback_card(station, role, ic)

        for role, ic in scopes:
            _build_scope_card(station, role, ic)

        store = station.event_store
        assert store is not None
        with ui.card().classes("w-full"):
            ui.label("Instrument Activity").classes(
                "text-lg font-semibold mb-2",
            )
            create_instrument_activity(store)

        with ui.card().classes("w-full"):
            ui.label("Station Sessions").classes(
                "text-lg font-semibold mb-1",
            )
            create_session_table(store, height="130px")


# ---------------------------------------------------------------------------
# Readback instrument card (PSU, DMM, ELoad)
# ---------------------------------------------------------------------------


def _build_readback_card(
    station: StationConnection,
    role: str,
    inst_config: StationInstrumentConfig,
) -> None:
    desc = inst_config.description or role.upper()
    layout = _CARD_LAYOUTS.get(inst_config.type, CardLayout())

    with ui.card().classes("flex-1"):
        with ui.row().classes("items-center justify-between w-full mb-2"):
            ui.label(desc).classes("text-lg font-semibold")
            toggle = InstrumentToggle(station, role)

        reading = ui.label("No reading").classes(
            "text-xl font-mono text-muted mb-2",
        )

        def _on_sample(sample: ChannelSample) -> None:
            try:
                val = float(sample.value)
            except (TypeError, ValueError):
                return
            stem = sample.channel_id.removeprefix(f"{role}.")
            reading.text = f"{stem}: {val:.4f}"
            reading.classes(
                remove="text-muted",
                add="text-pass",
            )

        for ch in layout.reads:
            channel_data(f"{role}.{ch.channel}").subscribe(_on_sample)

        ui.separator()

        if layout.sets:
            with ui.row().classes("items-end gap-4 mt-2"):
                set_inputs: dict[str, ui.number] = {}
                for ch in layout.sets:
                    inp = ui.number(ch.label, value=ch.default)
                    inp.classes("w-28")
                    set_inputs[ch.method] = inp

            def _apply() -> None:
                if not toggle.ensure():
                    return
                for method, inp in set_inputs.items():
                    getattr(toggle.driver, method)(inp.value)
                ui.notify("Applied", type="positive")

            ui.button("Apply", on_click=_apply).props(
                "color=primary dense outline",
            ).classes("mt-2")

        if layout.reads:
            with ui.row().classes("gap-2 mt-3"):
                for ch in layout.reads:

                    def _read(fn: str = ch.method, name: str = ch.channel) -> None:
                        if not toggle.ensure():
                            return
                        _save(station, f"{role}.{name}", getattr(toggle.driver, fn)())

                    ui.button(ch.label, on_click=_read).props(
                        "color=primary dense outline",
                    )


# ---------------------------------------------------------------------------
# Scope card
# ---------------------------------------------------------------------------


def _build_scope_card(
    station: StationConnection,
    role: str,
    inst_config: StationInstrumentConfig,
) -> None:
    desc = inst_config.description or role.upper()

    with ui.card().classes("w-full"):
        with ui.row().classes("items-center justify-between w-full mb-2"):
            ui.label(desc).classes("text-lg font-semibold")
            toggle = InstrumentToggle(station, role)

        chart = ui.echart(
            {
                "xAxis": {
                    "type": "value",
                    "name": "Sample",
                    "boundaryGap": False,
                },
                "yAxis": {
                    "type": "value",
                    "name": "V",
                    "min": "dataMin",
                    "max": "dataMax",
                },
                "series": [
                    {
                        "type": "line",
                        "data": [],
                        "smooth": True,
                        "lineStyle": {"width": 2},
                        "symbol": "none",
                        "areaStyle": {"opacity": 0.08},
                    }
                ],
                "grid": {"top": 30, "bottom": 30, "left": 50, "right": 20},
                "animation": False,
            }
        ).classes("w-full h-48")

        status = ui.label("No waveform").classes(
            "text-sm font-mono text-muted",
        )
        acq_count = [0]

        def _on_waveform(sample: ChannelSample) -> None:
            val = sample.value
            if isinstance(val, dict):
                samples = val.get("samples", [])
                dt = val.get("sample_interval_seconds", 0)
            elif isinstance(val, list):
                samples = val
                dt = sample.sample_interval_seconds or 0
            else:
                return
            if not samples:
                return
            acq_count[0] += 1
            chart.options["series"][0]["data"] = [[i, v] for i, v in enumerate(samples)]
            chart.update()
            vpp = (max(samples) - min(samples)) * 1000
            status.text = f"Acq #{acq_count[0]}: {len(samples)} pts, {vpp:.1f} mVpp, dt={dt:.1e}s"
            status.classes(
                remove="text-muted",
                add="text-accent",
            )

        channel_data(f"{role}.waveform").subscribe(_on_waveform)

        running = {"active": False, "task": None}

        def _fetch() -> None:
            _save(station, f"{role}.waveform", toggle.driver.fetch_waveform("CH1"))

        async def _continuous() -> None:
            while running["active"]:
                if not toggle.connected:
                    await asyncio.sleep(0.1)
                    continue
                await run.io_bound(_fetch)
                await asyncio.sleep(0.05)

        def _start() -> None:
            if running["active"] or not toggle.ensure():
                return
            running["active"] = True
            running["task"] = background_tasks.create(_continuous())
            run_btn.props(remove="color=positive", add="color=negative")
            run_btn.text = "Stop"

        def _stop() -> None:
            running["active"] = False
            if running["task"]:
                running["task"].cancel()
                running["task"] = None
            run_btn.props(remove="color=negative", add="color=positive")
            run_btn.text = "Run"
            acq_count[0] = 0

        with ui.row().classes("gap-2 mt-2"):

            def _single() -> None:
                if not toggle.ensure():
                    return
                _fetch()

            ui.button("Single", on_click=_single).props(
                "color=primary dense outline",
            )
            run_btn = ui.button(
                "Run",
                on_click=lambda: _stop() if running["active"] else _start(),
            ).props("color=positive dense")


ui.run(title="TesterKit Station Monitor", port=8080, reload=True)
