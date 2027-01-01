"""The **Versions** tab of a definition's page."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from nicegui.testing.user_simulation import user_simulation

from testerkit.config_history import Detail, History, Unit, Version, VersionText
from testerkit.config_versions import CommitInfo, SettingChange
from testerkit.ui.pages import versions

_MAIN = Path(__file__).parent / "config_pages_main.py"
_MARKUP = "<img src=x onerror=alert(1)>"
_WHEN = datetime(2026, 12, 9, 12, tzinfo=UTC)


def _history(number: int) -> History:
    commits = [
        Version(
            key=f"c{i}",
            source="commit",
            current=i == 0,
            commit=CommitInfo(
                commit=f"abc{i:04}", date=_WHEN, author="Kim", message=f"{_MARKUP} {i}"
            ),
            sha=f"abc{i}",
            units=[
                Unit(serial_number=f"SN{n}", outcome="failed", run_id=f"r{n}", last=_WHEN)
                for n in range(2 if i == 0 else 0)
            ],
            runs=2 if i == 0 else 0,
            first=_WHEN,
            last=_WHEN,
        )
        for i in range(number)
    ]
    return History(kind="station", name="gone_bench", git="found", versions=commits)


async def test_the_versions_of_an_observed_station(monkeypatch: pytest.MonkeyPatch) -> None:
    change = SettingChange(setting="location", key="location", committed="a", run="b")
    described: list[list[str]] = []

    def describe(history: History, keys: list[str], **_: Any) -> dict[str, Detail]:
        described.append(list(keys))
        return {key: Detail(changes=[change], compared=True) for key in keys}

    monkeypatch.setattr(versions, "is_observed", lambda kind, name: True)
    monkeypatch.setattr(versions, "load_history", lambda *a, **k: _history(20))
    monkeypatch.setattr(versions, "describe_versions", describe)
    monkeypatch.setattr(versions, "version_text", lambda *a, **k: VersionText(text="name: A\n"))
    monkeypatch.setattr(
        versions,
        "reusable_text",
        lambda *a, **k: VersionText(why_not="Its base file has changed since"),
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/stations/gone_bench")
        for text in (
            "Observed",
            "No file in this project. 20 commits.",
            f"{_MARKUP} 0",
            "Current",
            "2 failed",
            "name: A",
            "SN1",
        ):
            await user.should_see(text, retries=50)
        # Only the versions shown are compared.
        assert [len(keys) for keys in described] == [15]
        await user.should_not_see(f"{_MARKUP} 19")
        user.find("Older versions").click()
        await user.should_see(f"{_MARKUP} 19", retries=50)
        assert [len(keys) for keys in described] == [15, 5]


async def test_a_definition_with_nothing_to_show_says_why(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(versions, "is_observed", lambda kind, name: True)
    empty = History(kind="station", name="gone_bench", unsaved_runs=3)
    monkeypatch.setattr(versions, "load_history", lambda *a, **k: empty)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/stations/gone_bench")
        await user.should_see("No version can be shown.", retries=50)
        await user.should_see("3 runs used it")


async def test_the_page_says_what_cannot_be_read_or_told(monkeypatch: pytest.MonkeyPatch) -> None:
    history = _history(2)
    history.unreadable = "stations/base.yaml can't be read"
    history.versions[0].current = False
    history.versions[0].uncommitted_runs = 2
    history.versions[0].hidden = True
    monkeypatch.setattr(versions, "is_observed", lambda kind, name: True)
    monkeypatch.setattr(versions, "load_history", lambda *a, **k: history)
    monkeypatch.setattr(versions, "describe_versions", lambda *a, **k: {})
    monkeypatch.setattr(versions, "version_text", lambda *a, **k: VersionText(text="name: A\n"))
    monkeypatch.setattr(versions, "reusable_text", lambda *a, **k: VersionText(why_not="x"))
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/stations/gone_bench")
        for text in (
            "stations/base.yaml can't be read, so no version is marked Current.",
            "2 of these runs were not committed, with the same settings as this version.",
            "A hidden value (password or token) can't be compared",
        ):
            await user.should_see(text, retries=50)


async def test_a_project_no_run_can_be_found_for_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(versions, "is_observed", lambda kind, name: True)
    empty = History(kind="station", name="gone_bench", runs_not_findable=True)
    monkeypatch.setattr(versions, "load_history", lambda *a, **k: empty)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/stations/gone_bench")
        await user.should_see("No runs can be shown.", retries=50)
        await user.should_see("This project has no name and no git remote address")
        await user.should_see("Set `name:` in testerkit.yaml.")
        await user.should_not_see("No versions yet.")


async def test_an_observed_page_no_run_can_be_found_for_says_why(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(versions, "is_observed", lambda kind, name: False)
    monkeypatch.setattr(versions, "get_project_name", lambda root: None)
    monkeypatch.setattr(versions, "get_git_remote", lambda root: None)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/stations/gone_bench")
        await user.should_see("No runs can be shown.", retries=50)
        await user.should_see("Set `name:` in testerkit.yaml.")
