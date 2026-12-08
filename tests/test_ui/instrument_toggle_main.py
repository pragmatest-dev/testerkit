"""NiceGUI simulation entry point for the instrument toggle's subscription test."""

from types import SimpleNamespace
from uuid import uuid4

from nicegui import ui

from testerkit.ui.shared.components import InstrumentToggle
from tests.test_ui import instrument_toggle_state


@ui.page("/toggle")
def toggle_page() -> None:
    station = SimpleNamespace(session_id=uuid4(), event_store=object(), instruments={})
    instrument_toggle_state.built.append(InstrumentToggle(station, "psu"))  # type: ignore[arg-type]


ui.run(storage_secret="simulated secret")
