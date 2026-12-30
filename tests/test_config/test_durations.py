"""A duration is in seconds and its name ends in ``_seconds`` (Y357)."""

from __future__ import annotations

import re

import pytest
from pydantic import BaseModel, ValidationError

from testerkit.models.data_options import ChannelOptions, StreamTuning
from testerkit.models.test_config import PromptConfig, RetryConfig, SwitchRoute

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


@pytest.mark.parametrize("seconds", [float("inf"), float("-inf"), float("nan")])
def test_a_wait_that_is_no_length_of_time_is_refused(seconds: float) -> None:
    with pytest.raises(ValidationError, match="settling_seconds"):
        SwitchRoute.model_validate(_ROUTE | {"settling_seconds": seconds})
    with pytest.raises(ValidationError, match="timeout_seconds"):
        PromptConfig(message="Ready?", timeout_seconds=seconds)


def test_the_timeout_of_a_prompt_takes_decimals() -> None:
    assert PromptConfig(message="Ready?", timeout_seconds=2.5).timeout_seconds == 2.5
