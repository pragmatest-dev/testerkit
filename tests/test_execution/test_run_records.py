"""A run that could block another on the same machine waits for it: records of running runs,
liveness from a held lock, stale records, and the wait."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from filelock import FileLock

from testerkit.pytest_plugin import run_records
from testerkit.pytest_plugin.nesting import Edge, Nesting, channel_node, whole_node
from testerkit.pytest_plugin.run_records import RunRecord, start_run


@pytest.fixture(autouse=True)
def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path))
    return tmp_path


def _order(*pairs: tuple[str, str]) -> Nesting:
    return Nesting(
        edges={
            (a, b): Edge(source=a, target=b, holder=f"keeps {a}", taker=f"takes {b}")
            for a, b in pairs
        }
    )


def _files(home: Path, pattern: str) -> list[Path]:
    return sorted((home / "locks" / "running").glob(pattern))


def test_a_run_with_no_order_to_keep_leaves_no_record(_home: Path) -> None:
    assert start_run(Nesting()) is None
    assert _files(_home, "*.json") == []


def test_a_record_lasts_until_the_run_ends(_home: Path) -> None:
    running = start_run(_order(("dmm", "psu")))
    assert running is not None
    assert len(_files(_home, "*.json")) == 1
    running.end()
    assert _files(_home, "*.json") == []
    # The run's own lock file is gone. The gate's stays with filelock 4, which keeps lock files.
    assert [p for p in _files(_home, "*.lock") if p.name != "gate.lock"] == []


def test_runs_with_one_order_run_side_by_side() -> None:
    first = start_run(_order(("dmm", "psu")), say=pytest.fail)
    second = start_run(_order(("dmm", "psu"), ("dmm", "scope")), say=pytest.fail)
    assert first is not None and second is not None
    first.end()
    second.end()


def test_a_run_in_the_opposite_order_waits_and_names_the_run() -> None:
    first = start_run(_order(("dmm", "psu")))
    assert first is not None
    said: list[str] = []
    polls: list[float] = []

    def sleep(seconds: float) -> None:
        polls.append(seconds)
        if len(polls) == 3:
            first.end()  # the first run ends while the second waits

    second = start_run(_order(("psu", "dmm")), say=said.append, sleep=sleep)
    assert second is not None and len(polls) == 3
    assert len(said) == 1  # told once, not on every poll
    assert str(first.record.run_id) in said[0] and f"pid {first.record.pid}" in said[0]
    assert "dmm" in said[0] and "psu" in said[0] and "Ctrl-C" in said[0]
    second.end()


def test_a_run_that_takes_a_whole_switch_waits_for_one_that_keeps_a_channel_of_it() -> None:
    """Neither run names what the other does: a channel here, the whole switch there."""
    first = start_run(_order((channel_node("sw", "101"), "psu")))
    assert first is not None
    said: list[str] = []
    second = start_run(
        _order(("psu", whole_node("sw"))), say=said.append, sleep=lambda _: first.end()
    )
    assert second is not None and len(said) == 1
    second.end()


def test_ctrl_c_ends_the_wait_and_leaves_no_record(_home: Path) -> None:
    first = start_run(_order(("dmm", "psu")))
    assert first is not None

    def interrupt(_: float) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        start_run(_order(("psu", "dmm")), say=lambda _: None, sleep=interrupt)
    assert len(_files(_home, "*.json")) == 1  # only the first run's
    first.end()


def test_a_record_whose_lock_is_free_is_ignored_and_cleaned(_home: Path) -> None:
    dead = RunRecord(
        run_id=uuid4(),
        pid=1,
        started_at=datetime.now(UTC),
        edges=tuple(_order(("dmm", "psu")).edges.values()),
    )
    folder = _home / "locks" / "running"
    folder.mkdir(parents=True)
    (folder / f"{dead.run_id}.json").write_text(dead.model_dump_json())
    (folder / f"{dead.run_id}.lock").touch()
    running = start_run(_order(("psu", "dmm")), say=pytest.fail)
    assert running is not None
    assert not (folder / f"{dead.run_id}.json").exists()
    assert not (folder / f"{dead.run_id}.lock").exists()
    running.end()


def test_a_held_lock_means_the_run_is_running(_home: Path) -> None:
    folder = _home / "locks" / "running"
    live = RunRecord(
        run_id=uuid4(),
        pid=1,
        started_at=datetime.now(UTC),
        edges=tuple(_order(("dmm", "psu")).edges.values()),
    )
    folder.mkdir(parents=True)
    (folder / f"{live.run_id}.json").write_text(live.model_dump_json())
    held = FileLock(folder / f"{live.run_id}.lock", is_singleton=False)
    held.acquire()
    records = run_records._live_records()
    assert [r.run_id for r in records] == [live.run_id]
    held.release()
    assert run_records._live_records() == []
