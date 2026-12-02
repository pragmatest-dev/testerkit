"""Switch protection as it behaves TODAY (L4-7): five characterization tests.

Each test pins what the route engine does before per-channel ownership
(L4-8): the lock key is the switch ROLE name, so "the same switch" in two
processes means the same role name (the lock contends) and "two role names on
one fake switch" means the lock does not (the fake switch is the shared
hardware, a log file). Resource names are unique per test; nothing moves
``TESTERKIT_HOME``. Cases 2-5 are deleted in L4-11; case 1 moves to
``test_switch_protection.py``.
"""

from __future__ import annotations

import signal
from pathlib import Path
from uuid import uuid4

import pytest

from tests.test_instruments.switch_children import (
    ChildSpec,
    go_when_armed,
    read_log,
    read_result,
    start,
    wait_for,
)


def _spec(tmp_path: Path, name: str, switch_role: str, **kwargs) -> ChildSpec:
    return ChildSpec(
        switch_role=switch_role,
        log_path=str(tmp_path / "switch.log"),
        result_path=str(tmp_path / f"{name}.result"),
        **kwargs,
    )


def _role() -> str:
    return f"FAKE::{uuid4().hex}::INSTR"


def _join(*procs, timeout: float = 30.0) -> None:
    for proc in procs:
        proc.join(timeout)
        assert proc.exitcode == 0, f"child exited with {proc.exitcode}"


def test_1_switch_lock_is_released_at_each_tests_teardown(tmp_path: Path) -> None:
    """The route's switch lock frees at ``deactivate_all`` (test teardown), not at session end."""
    role = _role()
    first = _spec(
        tmp_path,
        "a",
        role,
        deactivate_all_first=True,
        ready_path=str(tmp_path / "a.ready"),
        release_path=str(tmp_path / "a.release"),
    )
    proc_a = start(first)
    wait_for(first.ready_path)  # A closed its route, ran teardown, and is still alive
    second = _spec(tmp_path, "b", role, lock_timeout=0.5)
    proc_b = start(second)
    assert read_result(second)["error"] is None
    Path(first.release_path).write_text("go", encoding="utf-8")
    _join(proc_a, proc_b)


def test_2_a_second_process_on_the_same_switch_waits_then_fails_resource_in_use(
    tmp_path: Path,
) -> None:
    """Same role name in two processes: the second waits ``lock_timeout`` and gets ResourceInUse."""
    role = _role()
    holder = _spec(
        tmp_path,
        "a",
        role,
        ready_path=str(tmp_path / "a.ready"),
        release_path=str(tmp_path / "a.release"),
    )
    proc_a = start(holder)
    wait_for(holder.ready_path)
    waiter = _spec(tmp_path, "b", role, lock_timeout=0.3, channels=["102"])
    proc_b = start(waiter)
    result = read_result(waiter)
    assert result["error"] == "ResourceInUse"
    Path(holder.release_path).write_text("go", encoding="utf-8")
    _join(proc_a, proc_b)


def test_3_two_processes_closing_on_one_switch_reach_the_driver_interleaved(
    tmp_path: Path,
) -> None:
    """Two role names on one fake switch: nothing serializes the driver calls."""
    go = str(tmp_path / "go")
    arm_a, arm_b = str(tmp_path / "a.armed"), str(tmp_path / "b.armed")
    a = _spec(tmp_path, "a", _role(), delay=0.5, go_path=go, armed_path=arm_a, channels=["101"])
    b = _spec(tmp_path, "b", _role(), delay=0.5, go_path=go, armed_path=arm_b, channels=["102"])
    proc_a, proc_b = start(a), start(b)
    go_when_armed(go, a, b)
    _join(proc_a, proc_b)
    closes = [c for c in read_log(a.log_path) if c["call"] == "close_channels"]
    assert len(closes) == 2
    first, second = sorted(closes, key=lambda c: c["begin"])
    assert second["begin"] < first["end"], "driver calls ran one at a time"


def test_4_two_processes_can_each_close_the_same_channel_with_no_error(tmp_path: Path) -> None:
    """Two role names on one fake switch, one channel: both close it, neither errors."""
    go = str(tmp_path / "go")
    arm_a, arm_b = str(tmp_path / "a.armed"), str(tmp_path / "b.armed")
    a = _spec(tmp_path, "a", _role(), go_path=go, armed_path=arm_a, channels=["101"])
    b = _spec(tmp_path, "b", _role(), go_path=go, armed_path=arm_b, channels=["101"])
    proc_a, proc_b = start(a), start(b)
    go_when_armed(go, a, b)
    assert read_result(a)["error"] is None
    assert read_result(b)["error"] is None
    _join(proc_a, proc_b)
    closes = [c for c in read_log(a.log_path) if c["call"] == "close_channels"]
    assert [c["channels"] for c in closes] == [["101"], ["101"]]


@pytest.mark.skipif(not hasattr(signal, "SIGKILL"), reason="needs SIGKILL")
def test_5_a_process_killed_with_a_route_closed_leaves_the_relay_closed(tmp_path: Path) -> None:
    """A killed holder never opens its channel; the lock frees; nothing acts on the closed relay."""
    role = _role()
    victim = _spec(
        tmp_path,
        "a",
        role,
        ready_path=str(tmp_path / "a.ready"),
        release_path=str(tmp_path / "a.release"),
    )
    proc_a = start(victim)
    wait_for(victim.ready_path)
    proc_a.kill()
    proc_a.join(30)
    successor = _spec(tmp_path, "b", role, lock_timeout=2.0, channels=["102"])
    proc_b = start(successor)
    assert read_result(successor)["error"] is None
    _join(proc_b)
    log = read_log(victim.log_path)
    assert [c["call"] for c in log if c["pid"] == proc_a.pid] == ["close_channels"]
    assert "open_channels" not in [c["call"] for c in log if c["channels"] == ["101"]]
