"""The durations of ``testerkit forward`` and ``testerkit connect`` are in seconds (Y370)."""

from __future__ import annotations

from typing import Any

import pytest
from click.testing import CliRunner

from testerkit.cli import forward_cmd, main
from testerkit.renamed import FORWARD_OPTIONS, FORWARD_VARIABLES

_FORWARD = ["forward", "--url", "http://server.invalid", "--token", "t"]


class _Enough(Exception):
    """Ends the command's loop after its first pass."""


def _settings_the_pushers_get(monkeypatch: pytest.MonkeyPatch, args: list[str]) -> dict[str, Any]:
    """Run ``forward`` with pushers that start nothing, and return what each was given."""
    got: dict[str, Any] = {}

    def fake(name: str) -> type:
        class Pusher:
            def __init__(self, *_args: Any, settings: Any, **_kwargs: Any) -> None:
                got[name] = settings

            def start(self, *_args: Any) -> None: ...

            def stop(self) -> None: ...

        return Pusher

    def one_pass(*_args: Any, **kwargs: Any) -> None:
        got["timeout"], got["policy"] = kwargs["timeout"], kwargs["policy"]
        raise _Enough

    for name in ("LivePusher", "EventsLivePusher", "FilesLivePusher", "ChannelsLivePusher"):
        monkeypatch.setattr(forward_cmd, name, fake(name))
    monkeypatch.setattr(forward_cmd, "_forward_all_once", one_pass)
    result = CliRunner().invoke(main, [*_FORWARD, *args])
    assert isinstance(result.exception, _Enough), result.output
    return got


def test_the_seconds_of_the_options_reach_the_pushers(monkeypatch: pytest.MonkeyPatch) -> None:
    got = _settings_the_pushers_get(
        monkeypatch,
        [
            "--timeout-seconds=7",
            "--channel-flush-age-seconds=8",
            "--live-linger-seconds=0.25",
            "--live-files-linger-seconds=2",
            "--live-events-linger-seconds=3",
            "--live-channels-linger-seconds=4",
            "--live-channels-descriptor-refresh-seconds=5",
        ],
    )
    assert got["timeout"] == 7
    assert got["policy"].channel_flush_age_seconds == 8
    assert got["LivePusher"].linger_seconds == 0.25
    assert got["FilesLivePusher"].linger_seconds == 2
    assert got["EventsLivePusher"].linger_seconds == 3
    assert got["ChannelsLivePusher"].linger_seconds == 4
    assert got["ChannelsLivePusher"].descriptor_refresh_seconds == 5


@pytest.mark.parametrize(("old", "new"), FORWARD_OPTIONS.items())
def test_an_old_option_gives_the_new_one(old: str, new: str) -> None:
    result = CliRunner().invoke(main, [*_FORWARD, old, "5"])

    assert result.exit_code == 2
    assert f"{old} is now {new}" in result.output
    assert ("takes seconds now, not milliseconds" in result.output) == old.endswith("-ms")


def test_connect_refuses_its_old_option() -> None:
    result = CliRunner().invoke(main, ["connect", "--timeout", "5"])

    assert result.exit_code == 2
    assert "--timeout is now --timeout-seconds" in result.output


@pytest.mark.parametrize(("old", "new"), FORWARD_VARIABLES.items())
def test_an_old_variable_that_is_set_stops_the_command(
    old: str, new: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(old, "1000")

    result = CliRunner().invoke(main, [*_FORWARD, "--once"])

    assert result.exit_code == 2
    assert f"{old} is now {new}" in result.output
    assert ("takes seconds now, not milliseconds" in result.output) == old.endswith("_MS")
