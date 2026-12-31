"""A test that takes ``connections`` takes the instruments of what its step lists (Y400)."""

from __future__ import annotations

import textwrap
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from testerkit.instruments.locks import (
    ResourceMeta,
    acquire_resource,
    clear_holder,
    release_resource,
)
from tests.test_execution.inner_run import INI, run_pytest

pytest_plugins = ["pytester"]

_DRIVERS = """
from pathlib import Path


class Meter:
    manufacturer = "Acme"
    model = "M1"
    serial = "SN-1"

    def __init__(self, resource_name=""):
        pass

    def read(self):
        return 3.3

    def disconnect(self):
        pass


class Load(Meter):
    def __init__(self, resource_name=""):
        if Path("offline").exists():
            raise OSError("no answer")
"""

_PART = """
name: Board
characteristics:
  rail: {function: dc_voltage, direction: output, unit: V, pin: VOUT, bands: [{nominal: 3.3}]}
pins:
  VOUT: {designator: "1", net: VOUT}
  VIN: {designator: "2", net: VIN}
"""

_FIXTURE = """
connections:
  vout: {instrument_role: dmm, instrument_channel: "1", uut_pin: VOUT}
  load: {instrument_role: eload, instrument_channel: "1", uut_pin: VIN}
"""


@pytest.fixture
def load_resource() -> Iterator[str]:
    name = f"FAKE::{uuid4().hex}::INSTR"
    yield name
    clear_holder(name)


def _project(pytester: pytest.Pytester, load_resource: str, test_source: str) -> None:
    pytester.makeini(INI)
    (pytester.path / "drivers.py").write_text(_DRIVERS)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    for folder, name, text in (
        ("parts", "board", _PART),
        ("fixtures", "mx", _FIXTURE),
        (
            "stations",
            "bench",
            "instruments:\n"
            f"  dmm: {{type: dmm, driver: drivers.Meter, resource_name: FAKE::{uuid4().hex}}}\n"
            f"  eload: {{type: eload, driver: drivers.Load, resource_name: {load_resource}}}\n",
        ),
    ):
        (pytester.path / folder).mkdir()
        (pytester.path / folder / f"{name}.yaml").write_text(text)
    pytester.makepyfile(test_x=textwrap.dedent(test_source))


def _run(pytester: pytest.Pytester) -> pytest.RunResult:
    return run_pytest(
        pytester,
        "--station-definition=bench",
        "--fixture-definition=mx",
        f"--uut-serial-number={uuid4().hex}",
    )


_LISTED = """
    from pathlib import Path

    import pytest

    @pytest.mark.testerkit_characteristics("rail")
    def test_x(connections):
        assert not Path("released").exists()
        assert [c.instrument.read() for c in connections] == [3.3]
"""


def test_an_unused_instrument_that_is_offline_does_not_stop_the_run(
    pytester: pytest.Pytester, load_resource: str
) -> None:
    _project(pytester, load_resource, _LISTED)
    (pytester.path / "offline").touch()
    _run(pytester).assert_outcomes(passed=1)


def test_an_unused_instrument_that_another_run_holds_is_not_waited_for(
    pytester: pytest.Pytester, load_resource: str
) -> None:
    _project(pytester, load_resource, _LISTED)
    with _held(pytester, load_resource):
        _run(pytester).assert_outcomes(passed=1)


def test_a_lookup_of_a_busy_unlisted_connection_says_what_to_list(
    pytester: pytest.Pytester, load_resource: str
) -> None:
    _project(
        pytester,
        load_resource,
        _LISTED.replace("== [3.3]", "== [3.3]\n        connections['load'].instrument.read()"),
    )
    with _held(pytester, load_resource):
        result = _run(pytester)
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*as an argument of the test (`eload`)*"])


def test_what_the_message_advises_waits_for_the_instrument(
    pytester: pytest.Pytester, load_resource: str
) -> None:
    test = """
        from pathlib import Path

        import pytest

        @pytest.mark.testerkit_characteristics("rail")
        def test_x(connections, eload):
            assert Path("released").exists()
            assert connections["load"].instrument.read() == 3.3
    """
    _project(pytester, load_resource, test)
    with _held(pytester, load_resource):
        _run(pytester).assert_outcomes(passed=1)


@pytest.mark.parametrize(
    "mark",
    ["", '@pytest.mark.testerkit_characteristics("{param: which}")'],
    ids=["nothing listed", "a name the run can't read before the test"],
)
def test_with_nothing_known_to_be_listed_it_takes_every_connection(
    pytester: pytest.Pytester, load_resource: str, mark: str
) -> None:
    test = f"""
        import pytest

        {mark}
        def test_x(connections):
            pass
    """
    _project(pytester, load_resource, test)
    (pytester.path / "offline").touch()
    result = _run(pytester)
    assert result.ret != 0
    assert "could not connect" in result.stdout.str() + result.stderr.str()


class _held:
    """Another run holds the instrument at *resource*, and lets go after a while so that a
    test that waits for it ends; ``released`` then says that it waited."""

    def __init__(self, pytester: pytest.Pytester, resource: str) -> None:
        self._released = pytester.path / "released"
        self._resource = resource
        self._lock = None
        self._timer = threading.Timer(8, self._release)

    def _release(self) -> None:
        if self._lock is not None:
            self._released.touch()
            release_resource(self._resource, self._lock)
            self._lock = None

    def __enter__(self) -> None:
        other = ResourceMeta(
            pid=1,
            session_id=uuid4(),
            station_definition="bench",
            role="eload",
            acquired_at=datetime.now(UTC),
        )
        self._lock = acquire_resource(self._resource, other)
        self._timer.start()

    def __exit__(self, *exc: object) -> None:
        self._timer.cancel()
        self._release()
