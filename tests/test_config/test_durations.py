"""A duration is in seconds and its name ends in ``_seconds`` (Y357)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from testerkit.config_errors import ConfigError
from testerkit.models.data_options import ChannelOptions, StreamTuning
from testerkit.models.test_config import PromptConfig, RetryConfig, SwitchRoute
from testerkit.store import load_project_config

_ROUTE = {"switch_role": "mux", "channels": ["1"]}


@pytest.mark.parametrize(
    ("model", "written", "line"),
    [
        (RetryConfig, {"delay": 0.5}, "delay_seconds: 0.5"),
        (SwitchRoute, _ROUTE | {"settling_ms": 10}, "settling_seconds: 0.01"),
        (SwitchRoute, _ROUTE | {"settling_ms": 0.01}, "settling_seconds: 0.00001"),
        (SwitchRoute, _ROUTE | {"settling_ms": 0}, "settling_seconds: 0"),
        (ChannelOptions, {"sink_flush_interval": 2}, "sink_flush_interval_seconds: 2"),
        (ChannelOptions, {"writer_flush_interval": 1}, "writer_flush_interval_seconds: 1"),
        (ChannelOptions, {"push_max_wait": 0.05}, "push_max_wait_seconds: 0.05"),
        (StreamTuning, {"checkpoint_cadence": 60}, "checkpoint_interval_seconds: 60"),
    ],
)
def test_an_old_key_gives_the_line_to_write(
    model: type[BaseModel], written: dict[str, object], line: str
) -> None:
    with pytest.raises(ValidationError, match=re.escape(f"write `{line}`")):
        model.model_validate(written)


@pytest.mark.parametrize(
    "key", ["frame_push_max_rows", "frame_push_max_wait", "frame_push_queue_max"]
)
def test_a_removed_setting_in_a_project_file_says_to_delete_the_line(
    key: str, tmp_path: Path
) -> None:
    (tmp_path / "testerkit.yaml").write_text(f"name: test\nfiles:\n  {key}: 1\n")
    with pytest.raises(ConfigError) as caught:
        load_project_config(tmp_path)
    assert f"`{key}:` was removed" in str(caught.value)
    assert "delete the line" in str(caught.value)


@pytest.mark.parametrize("seconds", [float("inf"), float("-inf"), float("nan")])
def test_a_wait_that_is_no_length_of_time_is_refused(seconds: float) -> None:
    with pytest.raises(ValidationError, match="settling_seconds"):
        SwitchRoute.model_validate(_ROUTE | {"settling_seconds": seconds})
    with pytest.raises(ValidationError, match="timeout_seconds"):
        PromptConfig(message="Ready?", timeout_seconds=seconds)


def test_the_timeout_of_a_prompt_takes_decimals() -> None:
    assert PromptConfig(message="Ready?", timeout_seconds=2.5).timeout_seconds == 2.5
