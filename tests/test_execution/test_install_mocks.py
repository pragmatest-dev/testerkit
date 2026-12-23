"""A step's mock gives back what the instrument held before it."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest

from testerkit.execution.mocks import install_mocks
from testerkit.instruments.lifecycle import load_and_connect
from testerkit.instruments.mocks import Mock
from testerkit.instruments.proxy import InstrumentProxy
from testerkit.models.instrument import InstrumentRecord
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


class _Asked:
    """A driver with its own ``__getattr__``, as one that forwards to its instrument has."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def read(self) -> float:
        return 1.5

    def __getattr__(self, name: str) -> Any:
        self.asked.append(name)
        raise AttributeError(name)


def test_a_real_driver_with_getattr_is_not_asked_for_anything_extra() -> None:
    driver = _Asked()
    _step(driver, 7)
    assert driver.asked == []
    assert driver.read() == 1.5


def test_a_real_driver_behind_the_proxy_is_not_asked_for_anything_extra() -> None:
    class _Observer:
        def on_call(self, *a: object) -> None: ...
        def on_getattr(self, name: str, attr: object) -> object:
            return attr

        def on_setattr(self, name: str, value: object) -> None: ...

    driver = _Asked()
    dmm = InstrumentProxy(driver, "dmm", cast(Any, _Observer()))
    _step(dmm, 7)
    assert "mock_values" not in driver.asked


class _Built:
    """Attributes and channels an instance only has once it is created."""

    def __init__(self) -> None:
        self.gain = 1
        self.ch_1, self.ch_2 = 1, 2


class _Numbered:
    def __init__(self) -> None:
        for number in (1, 2):
            setattr(self, f"ch_{number}", number)


class _HandsItselfOut:
    def __init__(self) -> None:
        _Numbered.__init__(self)  # pyright: ignore[reportArgumentType]


def _open(self: Any) -> None:
    self.handle = 1


class _Borrowed:
    open = _open


def _mocked_dmm(driver: type, **mock_config: Any) -> Any:
    record = InstrumentRecord(
        role="dmm",
        resource_name="",
        driver=f"{driver.__module__}.{driver.__qualname__}",
    )
    return load_and_connect(record, mock=True, mock_config=mock_config)


@pytest.mark.parametrize(
    ("driver", "target"),
    [(_Dmm, "dmm.raed"), (_Dmm, "dmm.inst.read"), (_Built, "dmm.gian")],
)
def test_stand_in_refuses_a_mock_of_what_the_driver_lacks(driver: type, target: str) -> None:
    entry = MockEntry.model_validate({"target": target, "return_value": 1})
    with pytest.raises(AttributeError, match="has no attribute"):
        install_mocks(
            {target: entry},
            resolve_fixture=lambda name: _mocked_dmm(driver),
            register_cleanup=lambda cleanup: None,
        )


@pytest.mark.parametrize(
    ("driver", "attr", "mock_config"),
    [
        (_Dmm, "read", {}),
        (_Asked, "anything", {}),
        (_Dmm, "query", {"query": "x"}),
        (_Built, "gain", {}),
        (_Built, "ch_2", {}),
        (_Numbered, "ch_1", {}),
        (_HandsItselfOut, "ch_1", {}),
        (_Borrowed, "handle", {}),
    ],
    ids=[
        "in-the-driver",
        "driver-makes-up-names",
        "in-mock_config",
        "set-in-init",
        "set-in-init-by-unpacking",
        "set-by-setattr",
        "self-handed-on",
        "method-from-outside",
    ],
)
def test_stand_in_takes_a_mock_the_driver_can_answer(
    driver: type, attr: str, mock_config: dict[str, Any]
) -> None:
    dmm = _mocked_dmm(driver, **mock_config)
    entry = MockEntry.model_validate({"target": f"dmm.{attr}", "return_value": 7})
    cleanups: list[Any] = []
    install_mocks(
        {f"dmm.{attr}": entry},
        resolve_fixture=lambda name: dmm,
        register_cleanup=cleanups.append,
    )
    assert getattr(dmm, attr)() == 7
    for cleanup in cleanups:
        cleanup()


def test_stand_in_checks_the_driver_its_definition_names(monkeypatch: pytest.MonkeyPatch) -> None:
    definition = SimpleNamespace(driver=f"{__name__}._Dmm")
    monkeypatch.setattr("testerkit.execution.mocks.resolve_catalog_ref", lambda ref: definition)
    record = InstrumentRecord(role="dmm", resource_name="", definition="bench_dmm")
    dmm = load_and_connect(record, mock=True)
    with pytest.raises(AttributeError, match="has no attribute"):
        install_mocks(
            {"dmm.raed": MockEntry.model_validate({"target": "dmm.raed", "return_value": 1})},
            resolve_fixture=lambda name: dmm,
            register_cleanup=lambda cleanup: None,
        )
