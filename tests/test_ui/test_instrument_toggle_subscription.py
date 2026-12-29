"""An instrument toggle that is refused its instrument says so and stays disconnected.

One whose cross-process status cannot be subscribed (a ``ConfigError`` from the event
subscription) still builds and works for this session, and releases a half-made subscription.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from nicegui.testing.user_simulation import user_simulation

from testerkit.config_errors import ConfigError
from testerkit.instruments.locks import ResourceInUse
from testerkit.ui.shared import components, event_binding
from testerkit.ui.shared.components import InstrumentToggle
from tests.test_ui import instrument_toggle_state

_MAIN = Path(__file__).parent / "instrument_toggle_main.py"


async def _build(monkeypatch: pytest.MonkeyPatch, subscribe) -> InstrumentToggle:
    monkeypatch.setattr(event_binding, "ui_subscribe", subscribe)
    instrument_toggle_state.built.clear()
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/toggle")
    return instrument_toggle_state.built[0]


async def test_a_config_error_from_the_subscription_leaves_a_working_button(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fails(*_a: object, **_k: object) -> None:
        raise ConfigError(problem="the event store is not reachable")

    toggle = await _build(monkeypatch, fails)
    assert toggle._unsub is None
    assert toggle._btn.text == "Connect"


async def test_a_second_subscription_failure_releases_the_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    released: list[str] = []
    calls: list[str] = []

    def subscribe(*_a: object, **kwargs: object):
        calls.append(str(kwargs.get("event_type")))
        if len(calls) == 2:
            raise ConfigError(problem="no second subscription")
        return lambda: released.append("role")

    toggle = await _build(monkeypatch, subscribe)
    assert released == ["role"] and toggle._unsub is None


async def test_an_instrument_in_use_is_named_and_stays_disconnected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refused(role: str) -> None:
        raise ResourceInUse("GPIB::16::INSTR")

    toggle = await _build(monkeypatch, lambda *_a, **_k: lambda: None)
    toggle._station = SimpleNamespace(instruments={}, instrument=refused)  # type: ignore[assignment]
    told: list[str] = []
    monkeypatch.setattr(components.ui, "notify", lambda message, **_k: told.append(message))

    toggle._toggle()

    assert "GPIB::16::INSTR" in told[0] and toggle._btn.text == "Connect"
