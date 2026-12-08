"""The UI runner passes the part number as ``--uut-part-number`` (Y31, Y96)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from testerkit.api.models import LaunchRequest
from testerkit.api.runner import TestRunner
from testerkit.data.data_dir import resolve_data_dir


class _FakeProcess:
    stdout = None
    returncode = 0

    async def wait(self) -> int:
        return 0


def _launched_command(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, request: LaunchRequest
) -> list[str]:
    captured: list[str] = []

    async def fake_exec(*cmd: str, **_kwargs: Any) -> _FakeProcess:
        captured.extend(cmd)
        return _FakeProcess()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    async def launch() -> None:
        runner = TestRunner(data_dir=resolve_data_dir())
        launched = await runner.start(request, tmp_path)
        async for _ in runner.stream(launched.run_id):
            pass

    asyncio.run(launch())
    return captured


def test_the_part_number_becomes_the_uut_part_number_flag(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cmd = _launched_command(
        monkeypatch,
        tmp_path,
        LaunchRequest(
            uut_serial_number="SN1", station_definition="bench", uut_part_number="PN-100"
        ),
    )

    assert "--uut-part-number=PN-100" in cmd
    assert not any(arg.startswith("--part") for arg in cmd)


def test_the_revision_becomes_the_uut_revision_flag(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cmd = _launched_command(
        monkeypatch,
        tmp_path,
        LaunchRequest(
            uut_serial_number="SN1",
            station_definition="bench",
            uut_part_number="PN-100",
            uut_revision="B",
        ),
    )

    assert "--uut-revision=B" in cmd


def test_no_revision_adds_no_flag(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cmd = _launched_command(
        monkeypatch,
        tmp_path,
        LaunchRequest(
            uut_serial_number="SN1", station_definition="bench", uut_part_number="PN-100"
        ),
    )

    assert not any(arg.startswith("--uut-revision") for arg in cmd)


def test_no_part_number_adds_no_flag(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    cmd = _launched_command(
        monkeypatch, tmp_path, LaunchRequest(uut_serial_number="SN1", station_definition="bench")
    )

    assert not any(arg.startswith("--uut-part-number") for arg in cmd)
