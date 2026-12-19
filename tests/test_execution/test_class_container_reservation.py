"""Class-container instrument reservation.

A pytest class that hoists an instrument to class scope
(``@pytest.mark.usefixtures``) holds that instrument for the lifetime of the
class *container step* — not just per method. The per-method reserve is
reentrant, so the file lock never drops in the gap between two methods of the
same class. Method-scoped fixtures (requested as a method parameter) keep their
per-step grain.

These tests drive the container helpers in the pytest plugin directly against a
real file-lock :class:`InstrumentPool`, and prove the cross-method hold by
showing a second pool cannot reserve the role until the container closes.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from testerkit.data.data_dir import resolve_data_dir
from testerkit.execution import _state
from testerkit.execution.run_scope import RunScope
from testerkit.instruments.locks import ReservationError, ResourceInUse
from testerkit.instruments.pool import InstrumentPool
from testerkit.models.instrument import InstrumentRecord
from testerkit.pytest_plugin import hooks, reservation
from testerkit.pytest_plugin.reservation import RESERVATION_FAILURE


@pytest.mark.usefixtures("dmm")
class _ClassHoldsDmm:
    def test_a(self): ...
    def test_b(self): ...


@pytest.mark.usefixtures("psu", "dmm")
class _ClassHoldsTwo:
    def test_a(self): ...


@pytest.mark.usefixtures("not_a_role")
class _ClassHoldsUnknown:
    def test_a(self): ...


class _ClassHoldsNothing:
    def test_a(self): ...


def _real_record(role: str = "dmm", resource: str = "GPIB::16::INSTR") -> InstrumentRecord:
    return InstrumentRecord(role=role, resource_name=resource, mocked=False)


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    """Lock files to a temp dir; reset plugin state between tests."""
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "testerkit_home"))
    # The container helper resolves outer-dim sweep values off the item stash;
    # these tests carry no sweeps, so short-circuit to "unswept".
    monkeypatch.setattr(hooks, "_outer_values_for", lambda item: ())
    # No station or fixture file: a test takes only the roles in its closure.
    monkeypatch.setattr(
        reservation, "_wiring", lambda config: reservation._Wiring(None, {}, frozenset())
    )
    yield
    _state.set_instrument_pool(None)
    _state.set_current_run_scope(None)
    _state.set_registered_instrument_roles(frozenset())


def _item(cls, *takes: str) -> Any:
    """Minimal stand-in for a pytest ``Item`` — only the attrs the container
    helper reads. *takes* are the fixtures the test itself requests."""
    item = SimpleNamespace(
        cls=cls,
        execution_count=1,
        callspec=None,
        getparent=lambda _kind: SimpleNamespace(nodeid=f"tests/test_x.py::{cls.__name__}"),
        fixturenames=list(takes),
        stash=pytest.Stash(),
        config=SimpleNamespace(
            stash=pytest.Stash(), pluginmanager=SimpleNamespace(get_plugin=lambda _name: None)
        ),
        get_closest_marker=lambda _name: None,
        iter_markers=lambda name=None: iter(()),
    )
    item.session = SimpleNamespace(items=[item])
    return item


def _begin(logger: RunScope, item: Any) -> None:
    """What a test goes through before its call: reserve, then its container opens."""
    _state.set_current_run_scope(logger)
    hooks._reserve_before_setup(item)
    hooks._ensure_class_container(logger, item)


class TestClassScopedRoleDetection:
    def test_single_class_fixture(self):
        _state.set_registered_instrument_roles(frozenset({"dmm", "psu"}))
        assert hooks._class_scoped_instrument_roles(_ClassHoldsDmm) == ["dmm"]

    def test_multiple_sorted(self):
        _state.set_registered_instrument_roles(frozenset({"dmm", "psu"}))
        assert hooks._class_scoped_instrument_roles(_ClassHoldsTwo) == ["dmm", "psu"]

    def test_unknown_role_excluded(self):
        _state.set_registered_instrument_roles(frozenset({"dmm", "psu"}))
        assert hooks._class_scoped_instrument_roles(_ClassHoldsUnknown) == []

    def test_no_class_fixture(self):
        _state.set_registered_instrument_roles(frozenset({"dmm", "psu"}))
        assert hooks._class_scoped_instrument_roles(_ClassHoldsNothing) == []

    def test_none(self):
        assert hooks._class_scoped_instrument_roles(None) == []


class TestContainerHold:
    def _setup_pool(self) -> tuple[RunScope, InstrumentPool]:
        logger = RunScope(uut_serial="SN1", station_definition="st1")
        _state.set_registered_instrument_roles(frozenset({"dmm", "psu"}))
        pool = InstrumentPool(
            session_id=logger.test_run.session_id, event_log=None, channel_store=None
        )
        pool._records["dmm"] = _real_record()
        _state.set_instrument_pool(pool)
        return logger, pool

    @staticmethod
    def _contender() -> InstrumentPool:
        p = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        p._records["dmm"] = _real_record()
        return p

    def test_hold_spans_methods(self):
        logger, pool = self._setup_pool()
        contender = self._contender()

        # Method A enters → container opens → dmm reserved for the sequence.
        _begin(logger, _item(_ClassHoldsDmm))
        with pytest.raises(ResourceInUse):
            contender.reserve("dmm", timeout=0)

        # Method A's own per-step reserve/release is a reentrant increment;
        # releasing it must NOT drop the container's outer hold.
        pool.reserve("dmm", step_index=0, step_retry=0)
        pool.release_reservation("dmm", step_index=0, step_retry=0)
        with pytest.raises(ResourceInUse):
            contender.reserve("dmm", timeout=0)

        # Method B of the SAME class → container stays open, still held.
        _begin(logger, _item(_ClassHoldsDmm))
        with pytest.raises(ResourceInUse):
            contender.reserve("dmm", timeout=0)

        # Container closes → hold released → contender can now reserve.
        hooks._close_open_class_container(logger)
        contender.reserve("dmm", timeout=0)
        contender.release_reservation("dmm")

    def test_transition_to_new_class_releases_prior(self):
        logger, _ = self._setup_pool()
        contender = self._contender()

        _begin(logger, _item(_ClassHoldsDmm))
        with pytest.raises(ResourceInUse):
            contender.reserve("dmm", timeout=0)

        # A different class with no dmm fixture → prior container closes and
        # releases before the new one opens.
        _begin(logger, _item(_ClassHoldsNothing))
        contender.reserve("dmm", timeout=0)
        contender.release_reservation("dmm")

        hooks._close_open_class_container(logger)

    def test_no_class_fixture_takes_no_hold(self):
        logger, _ = self._setup_pool()
        contender = self._contender()

        # Class declares no instrument at class scope → container takes no lock.
        _begin(logger, _item(_ClassHoldsNothing))
        contender.reserve("dmm", timeout=0)
        contender.release_reservation("dmm")

        hooks._close_open_class_container(logger)


class TestOneOrderForTheWholeClass:
    """A class takes what it names, and its tests take their own instruments themselves."""

    @staticmethod
    def _open(*items: Any) -> tuple[RunScope, InstrumentPool]:
        logger = RunScope(uut_serial="SN1", station_definition="st1")
        _state.set_registered_instrument_roles(frozenset({"dmm", "psu", "scope"}))
        pool = InstrumentPool(
            session_id=logger.test_run.session_id, event_log=None, channel_store=None
        )
        # Resource order is dmm, psu, scope: not the order the class and its tests ask in.
        for role, resource in {"psu": "BBB::1", "dmm": "AAA::1", "scope": "CCC::1"}.items():
            pool._records[role] = _real_record(role, resource)
        _state.set_instrument_pool(pool)
        for item in items:
            item.session.items = list(items)
        _begin(logger, items[0])
        return logger, pool

    @staticmethod
    def _held(logger: RunScope) -> list[str]:
        return getattr(logger, hooks._OPEN_CLASS_ATTR)[0]["held"].roles

    def test_the_tests_roles_are_not_taken_with_the_class(self):
        class Holds(_ClassHoldsDmm):
            pass

        Holds.pytestmark = [pytest.mark.usefixtures("psu")]  # type: ignore[attr-defined]
        logger, _ = self._open(_item(Holds), _item(Holds, "scope"), _item(Holds, "dmm"))
        assert self._held(logger) == ["psu"]
        hooks._close_open_class_container(logger)

    def test_another_classs_tests_add_nothing(self):
        logger, _ = self._open(_item(_ClassHoldsDmm), _item(_ClassHoldsNothing, "scope"))
        assert self._held(logger) == ["dmm"]
        hooks._close_open_class_container(logger)

    def test_a_class_that_holds_nothing_keeps_per_step_reservations(self):
        logger, _ = self._open(_item(_ClassHoldsNothing, "dmm"))
        assert self._held(logger) == []
        hooks._close_open_class_container(logger)


_SHARED_DRIVER = """
class FakeInstrument:
    def __init__(self, resource=""):
        self.resource = resource
    def connect(self): pass
    def disconnect(self): pass
    def reset_mock_state(self): pass
"""

# Resource order is dmm, psu. The class holds psu and its test then takes dmm.
_HOLD_THEN_TAKE = """
import time
import pytest

@pytest.mark.usefixtures("psu")
class TestHold:
    def test_method(self, dmm):
        time.sleep(1)

def test_both(dmm, psu):
    time.sleep(1)
"""


@pytest.mark.xfail(
    run=False,
    reason="a class that keeps the psu and takes the dmm inside waits on a test that takes both "
    "unless a step takes all it needs together: waits on the all-together take in reserve_all",
)
def test_two_sites_do_not_deadlock_on_a_class_hold(tmp_path: Path) -> None:
    """Two real site processes share both instruments and both finish."""
    tag = uuid4().hex[:8]
    (tmp_path / "fakedrv.py").write_text(_SHARED_DRIVER)
    (tmp_path / "test_body.py").write_text(_HOLD_THEN_TAKE)
    (tmp_path / "station.yaml").write_text(
        "name: Shared\ninstruments:\n"
        f"  dmm: {{type: dmm, driver: fakedrv.FakeInstrument, resource_name: 'AAA-{tag}::1'}}\n"
        f"  psu: {{type: psu, driver: fakedrv.FakeInstrument, resource_name: 'ZZZ-{tag}::2'}}\n"
    )
    (tmp_path / "fixture.yaml").write_text(
        "connections:\n"
        "  c_dmm: {instrument_role: dmm, instrument_channel: '1'}\n"
        "  c_psu: {instrument_role: psu, instrument_channel: '1'}\n"
        "sites: [{name: left}, {name: right}]\n"
    )
    path = os.pathsep.join([str(tmp_path), os.environ.get("PYTHONPATH", "")])
    with open(tmp_path / "out.txt", "w+") as out:
        proc = subprocess.Popen(
            [
                sys.executable, "-m", "pytest", str(tmp_path / "test_body.py"),
                f"--fixture={tmp_path / 'fixture.yaml'}",
                f"--station={tmp_path / 'station.yaml'}",
                f"--uut-serials=SN-{tag}-A,SN-{tag}-B",
                f"--data-dir={resolve_data_dir()}",
                "-p", "no:cacheprovider",
            ],
            stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            env={**os.environ, "PYTHONPATH": path},
        )  # fmt: skip
        try:
            code = proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            proc.terminate()  # the orchestrator stops its sites
            proc.wait(timeout=30)
            pytest.fail("the two sites wait on each other")
        out.seek(0)
        text = out.read()
    assert code == 0, text
    assert "site[0]: PASS" in text and "site[1]: PASS" in text, text


class TestRefusedClassReservation:
    """A refused class reservation still opens the container (holding nothing), so the
    method's "resource unavailable" step record lands under the class path."""

    def test_refusal_opens_the_container_and_holds_nothing(self, monkeypatch):
        logger = RunScope(uut_serial="SN1", station_definition="st1")
        _state.set_registered_instrument_roles(frozenset({"dmm"}))
        pool = InstrumentPool(
            session_id=logger.test_run.session_id, event_log=None, channel_store=None
        )
        pool._records["dmm"] = _real_record()
        _state.set_instrument_pool(pool)
        other = InstrumentPool(session_id=uuid4(), event_log=None, channel_store=None)
        other._records["dmm"] = _real_record()
        other.reserve("dmm", timeout=0)

        def refuse(role, timeout=0, **kw):
            raise ResourceInUse("GPIB::16::INSTR")  # what a bounded wait would end in

        monkeypatch.setattr(pool, "reserve", refuse)
        item = _item(_ClassHoldsDmm)
        _state.set_current_run_scope(logger)
        hooks._reserve_before_setup(item)
        # The failure waits for the test's first fixture after the run's, which raises it.
        failure = item.stash[RESERVATION_FAILURE]
        assert isinstance(failure, ReservationError) and "resource unavailable" in str(failure)
        hooks._ensure_class_container(logger, item)

        stack = getattr(logger, hooks._OPEN_CLASS_ATTR)
        assert [state["name"] for state in stack] == ["_ClassHoldsDmm"]
        assert not stack[0]["held"]
        assert [s.step_path for s in logger.test_run.steps] == ["_ClassHoldsDmm"]
        assert not pool.holds_reservation("dmm")
        hooks._close_open_class_container(logger)
        other.release_reservation("dmm")
