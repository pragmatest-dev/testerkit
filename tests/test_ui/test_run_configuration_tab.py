"""The run page's Configuration tab."""

from __future__ import annotations

from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from nicegui.testing.user_simulation import user_simulation

from testerkit.config_versions import (
    CommitInfo,
    RunConfiguration,
    SectionVersion,
    SettingChange,
)
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from testerkit.ui.pages.results import configuration
from tests.test_read_models import _Meas, _synthetic_run

_MAIN = Path(__file__).parent / "run_page_main.py"
_MARKUP = "<img src=x onerror=alert(1)>"


def _run_in_the_store() -> str:
    path, table = _synthetic_run(
        Path("."),
        [_Meas(value=3.3, outcome="passed")],
        part=f"CFG-{uuid4().hex[:8]}",
        output_dir=resolve_data_dir() / "runs" / "test-run-configuration",
    )
    store = RunStore()
    try:
        store.notify_new_run(path)
    finally:
        store.close()
    return table.column("run_id")[0].as_py()


@pytest.fixture(scope="module")
def run_id() -> str:
    return _run_in_the_store()


async def test_a_run_that_saved_none_says_why(run_id: str) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/results/{run_id}?tab=Configuration")
        await user.should_see("This run saved no configuration.", retries=50)


async def test_changed_files_come_with_their_change_and_panel(
    run_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = RunConfiguration(
        saved="saved",
        commit="e7a41c900000",
        branch="main",
        dirty=True,
        git="found",
        sections=[
            SectionVersion(
                kind="station",
                name=_MARKUP,
                path="stations/bench.yaml",
                state="modified",
                changes=[
                    SettingChange(
                        setting="instruments.dmm.resource_name",
                        entry="dmm",
                        key="resource_name",
                        committed="TCPIP::a",
                        run="b",
                    ),
                    SettingChange(setting="instruments.psu", kind="added", key="instrument psu"),
                ],
                last_change=CommitInfo(
                    commit="e7a41c",
                    date=datetime(2026, 12, 9, tzinfo=UTC),
                    author="Kim",
                    message=_MARKUP,
                ),
            ),
            SectionVersion(
                kind="part",
                name="buck",
                path="parts/buck.yaml",
                state="committed",
                summary="6 characteristics",
            ),
        ],
    )
    monkeypatch.setattr(configuration, "_load", lambda ids: dict.fromkeys(ids, found))
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/results/{run_id}?tab=Configuration")
        for text in (
            "1 file changed and not committed.",
            "dmm resource_name",
            "and 1 more",
            "Not committed",
            "As committed",
            "May have changed",
            "Commit e7a41c9 has another value",
            _MARKUP,
            "instrument psu",
        ):
            await user.should_see(text, retries=50)
        user.find(marker="config-part").click()
        await user.should_see("As in commit e7a41c9")
        await user.should_see("6 characteristics")
        user.find(marker="config-code").click()
        await user.should_see("The project had uncommitted changes")
        user.find(marker="config-command").click()
        await user.should_see("No options that choose the configuration.")


async def test_what_cannot_be_told_is_said_and_the_other_file_named(
    run_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = RunConfiguration(
        saved="saved",
        commit="e7a41c900000",
        dirty=True,
        git="found",
        other_release=("0.1", "0.2"),
        sections=[
            SectionVersion(
                kind="station",
                name="bench",
                state="modified",
                elsewhere=True,
                elsewhere_file="assets/b1.yaml",
                history_cut=True,
                changes=[SettingChange(setting="name", key="name", committed="a", run="b")],
            ),
            SectionVersion(
                kind="sequence",
                name="s",
                state="modified",
                changes=[SettingChange(setting="a", key="a", committed="1", run="2")],
            ),
            SectionVersion(kind="fixture", name="jig", state="committed", problem="unreadable"),
            SectionVersion(kind="part", name="buck", state="same_settings", hidden=True),
        ],
    )
    monkeypatch.setattr(configuration, "_load", lambda ids: dict.fromkeys(ids, found))
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/results/{run_id}?tab=Configuration")
        await user.should_see("settings that were not committed.", retries=50)
        await user.should_see("The definition file is as in commit e7a41c9")
        await user.should_see("The difference comes from another file")
        await user.should_see("b1.")
        await user.should_see("The history here is incomplete")
        await user.should_not_see("Not committed, same settings")
        await user.should_see("Not compared")
        user.find(marker="config-sequence").click()
        await user.should_see("Saved by TesterKit 0.1. This is 0.2")
        user.find(marker="config-fixture").click()
        await user.should_see("The definition file was as committed")
        await user.should_see("Not compared: This version cannot be read by this release")
        user.find(marker="config-station").click()
        user.find(marker="config-part").click()
        await user.should_see("A hidden value (password or token) can't be compared")


async def test_a_load_that_fails_offers_to_try_again(
    run_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(ids: list[str]) -> dict[str, RunConfiguration]:
        raise OSError("no")

    monkeypatch.setattr(configuration, "_load", fails)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/results/{run_id}?tab=Configuration")
        await user.should_see("The configuration could not be loaded.", retries=50)
        monkeypatch.setattr(configuration, "_load", lambda ids: {})
        user.find("Try again").click()
        await user.should_see("This run saved no configuration.", retries=50)


@pytest.mark.parametrize(
    ("live", "saved", "settled"),
    [(True, "never_saved", False), (False, "never_saved", True), (True, "saved", True)],
)
async def test_each_run_keeps_its_own_site_and_a_live_one_is_awaited(
    monkeypatch: pytest.MonkeyPatch, live: bool, saved: str, settled: bool
) -> None:
    second = RunConfiguration.model_validate({"saved": saved})  # the first run is not listed yet
    drawn: list[tuple[str, RunConfiguration]] = []

    async def now(call, *args):
        return call(*args)

    monkeypatch.setattr(configuration.run, "io_bound", now)
    monkeypatch.setattr(configuration, "_load", lambda ids: {"r1": second})
    monkeypatch.setattr(configuration, "render_configuration", lambda c, **_: drawn.extend(c))
    container = nullcontext()
    container.clear = lambda: None  # type: ignore[attr-defined]
    runs = [SimpleNamespace(test_run_id=i) for i in ("r0", "r1")]
    one = runs[1:] if settled else runs
    done = await configuration.load_configuration(
        container,  # type: ignore[arg-type]
        one,  # type: ignore[arg-type]
        {"r0": "Site 0", "r1": "Site 1"},
        live=live,
    )
    assert (done, drawn) == (settled, [("Site 1", second)])
