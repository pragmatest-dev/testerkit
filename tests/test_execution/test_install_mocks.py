"""A step's mock gives back what the instrument held before it."""

from __future__ import annotations

from typing import Any, cast

from testerkit.execution.mocks import install_mocks
from testerkit.instruments.mocks import Mock
from testerkit.instruments.proxy import InstrumentProxy
from testerkit.models.test_config import MockEntry


class _Dmm:
    def read(self) -> float:
        return 1.5


def _step(fixture: Any, value: float) -> None:
    """Install one mock the way a step does, then run its cleanup."""
    cleanups = []
    install_mocks(
        {"dmm.read": MockEntry.model_validate({"target": "dmm.read", "return_value": value})},
        resolve_fixture=lambda name: fixture,
        register_cleanup=cleanups.append,
    )
    assert fixture.read() == value
    for cleanup in reversed(cleanups):
        cleanup()


def test_stand_in_keeps_its_station_value_after_a_step_mocks_it() -> None:
    dmm = cast(Any, Mock(object, read=50))
    _step(dmm, 7)
    assert dmm.read() == 50


def test_stand_in_behind_the_proxy_keeps_its_station_value() -> None:
    class _Observer:
        def on_call(self, *a: object) -> None: ...
        def on_getattr(self, name: str, attr: object) -> object:
            return attr

        def on_setattr(self, name: str, value: object) -> None: ...

    dmm = InstrumentProxy(cast(Any, Mock(object, read=50)), "dmm", cast(Any, _Observer()))
    _step(dmm, 7)
    assert dmm.read() == 50


def test_stand_in_keeps_its_value_across_repeated_steps() -> None:
    dmm = cast(Any, Mock(object, read=50))
    for value in (7, 8, 9):
        _step(dmm, value)
    assert dmm.read() == 50


def test_stand_in_method_without_a_station_value_stays_unset() -> None:
    dmm = cast(Any, Mock(object))
    _step(dmm, 7)
    assert dmm.read() is None


def test_real_driver_gets_its_own_method_back() -> None:
    dmm = _Dmm()
    _step(dmm, 7)
    assert dmm.read() == 1.5
    assert "read" not in vars(dmm)
