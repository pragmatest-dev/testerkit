"""``RunRoles``: asking about a role never connects it; two threads connect it once."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace
from typing import Any

import pytest

from testerkit.models.instrument import InstrumentRecord
from testerkit.pytest_plugin import run_instruments
from testerkit.pytest_plugin.helpers import RUN_POOL_KEY, RUN_RECORDS_KEY
from testerkit.pytest_plugin.run_instruments import RunRoles


class _Pool:
    def __init__(self) -> None:
        self.active: dict[str, Any] = {}


def _config() -> Any:
    stash = pytest.Stash()
    stash[RUN_POOL_KEY] = _Pool()  # type: ignore[assignment]
    stash[RUN_RECORDS_KEY] = {
        "dmm": InstrumentRecord(role="dmm", resource_name="R1"),
        "psu": InstrumentRecord(role="psu", resource_name="R2"),
    }
    return SimpleNamespace(stash=stash)


@pytest.fixture
def connects(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []

    def fake_connect(config: Any, pool: _Pool, role: str, record: InstrumentRecord) -> Any:
        calls.append(role)
        time.sleep(0.1)  # a slow connect, so a second thread arrives meanwhile
        pool.active[role] = object()
        return pool.active[role]

    monkeypatch.setattr(run_instruments, "_connect", fake_connect)
    # Calibration has tests of its own; it reads settings that this config doesn't have.
    monkeypatch.setattr(run_instruments, "_judge_calibration", lambda *_: None)
    return calls


def test_membership_length_and_keys_never_connect(connects: list[str]) -> None:
    roles = RunRoles(_config())

    assert "dmm" in roles
    assert "nope" not in roles
    assert len(roles) == 2
    assert sorted(roles) == ["dmm", "psu"]
    assert sorted(roles.keys()) == ["dmm", "psu"]
    assert connects == []


def test_reading_a_role_connects_it_once(connects: list[str]) -> None:
    roles = RunRoles(_config())

    first = roles["dmm"]

    assert roles["dmm"] is first
    assert roles.get("dmm") is first
    assert connects == ["dmm"]


def test_an_unknown_role_is_a_key_error_and_get_gives_the_default(connects: list[str]) -> None:
    roles = RunRoles(_config())

    with pytest.raises(KeyError):
        roles["nope"]
    assert roles.get("nope") is None
    assert connects == []


def test_two_threads_asking_for_one_role_connect_it_once(connects: list[str]) -> None:
    config = _config()
    seen: list[Any] = []

    def ask() -> None:
        seen.append(RunRoles(config)["dmm"])

    threads = [threading.Thread(target=ask) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert connects == ["dmm"]
    assert len(seen) == 4 and all(driver is seen[0] for driver in seen)
