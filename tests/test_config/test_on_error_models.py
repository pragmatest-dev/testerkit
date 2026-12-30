"""``on_error``: where it is accepted and what is refused when the file loads (Y218 (190))."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.execution.profile_steps import check_profile_steps
from testerkit.execution.sequence import cascade
from testerkit.models.config_problem import config_error_from_validation
from testerkit.models.project import ProfileConfig, ProfileStep
from testerkit.models.sequence import (
    ActionStep,
    PromptStep,
    SequenceConfig,
    SequenceStepConfig,
    TestStepConfig,
)
from testerkit.schema_export import SCHEMA_MAP

T = "tests/test_rail.py::test_rail"
TEST = {"name": "a", "test": T}
ACTION = {"name": "a", "action": T}
CALL = {"name": "a", "sequence": "child"}
PROMPT = {"name": "a", "prompt": "ok"}


def _seq(**fields: Any) -> SequenceConfig:
    return SequenceConfig.model_validate({"id": "buck"} | fields)


def _refused(model: type, data: dict[str, Any]) -> ConfigError:
    with pytest.raises(ValidationError) as caught:
        model.model_validate(data)
    return config_error_from_validation(caught.value, Path("x.yaml"))


class TestOnError:
    @pytest.mark.parametrize(
        ("model", "base"),
        [
            (TestStepConfig, TEST),
            (ActionStep, ACTION),
            (SequenceStepConfig, CALL),
            (PromptStep, PROMPT),
        ],
    )
    def test_every_step_kind_takes_on_error(self, model: type, base: dict[str, Any]) -> None:
        assert model.model_validate(base).on_error is None
        assert model.model_validate(base | {"on_error": "continue"}).on_error == "continue"
        assert model.model_validate(base | {"on_error": "stop"}).on_error == "stop"
        with pytest.raises(ValidationError):
            model.model_validate(base | {"on_error": "halt"})

    def test_the_sequence_the_profile_and_a_profile_step_take_on_error(self) -> None:
        assert _seq(on_error="continue").on_error == "continue"
        assert ProfileConfig.model_validate({"on_error": "stop"}).on_error == "stop"
        assert ProfileStep.model_validate({"on_error": "continue"}).on_error == "continue"
        with pytest.raises(ValidationError):
            ProfileConfig.model_validate({"on_error": "halt"})

    def test_on_error_stop_on_a_cleanup_step_is_refused_like_on_fail(self) -> None:
        for step in (TEST, CALL):
            with pytest.raises(ValidationError) as caught:
                _seq(cleanup=[step | {"on_error": "stop"}])
            error = config_error_from_validation(caught.value, Path("sequences/buck.yaml"))
            assert error.field == "cleanup.a.on_error"
            assert "every cleanup step runs" in error.problem
            assert "remove `on_error:`" in (error.fix or "")

    def test_on_error_continue_on_a_cleanup_step_is_fine(self) -> None:
        _seq(cleanup=[TEST | {"on_error": "continue"}])

    def test_the_json_schema_lists_on_error_where_on_fail_is(self) -> None:
        schema = SCHEMA_MAP["sequence"].model_json_schema()
        assert "on_error" in schema["properties"]
        for step in ("TestStepConfig", "ActionStep", "SequenceStepConfig", "PromptStep"):
            assert "on_error" in schema["$defs"][step]["properties"]
        assert "on_error" in SCHEMA_MAP["profile"].model_json_schema()["properties"]

    def test_the_profile_cannot_make_a_cleanup_step_stop_on_an_error(self) -> None:
        sequence = _seq(cleanup=[TEST | {"name": "off"}], steps=[TEST])
        profile = ProfileConfig.model_validate(
            {"sequence": "buck", "steps": {"off": {"on_error": "stop"}}}
        )
        with pytest.raises(ConfigError, match="cannot say `on_error: stop`"):
            check_profile_steps(
                "p", profile, sequence, Path("sequences/buck.yaml"), lambda *a: None
            )


class TestCascade:
    """One place says the order: the step, then the profile's top level, then the sequence's."""

    def test_the_first_place_that_says_wins(self) -> None:
        step = TestStepConfig.model_validate(TEST | {"on_error": "continue"})
        profile = ProfileConfig.model_validate({"on_error": "stop"})
        sequence = _seq(on_error="stop", on_fail="stop")
        assert cascade("on_error", step, profile, sequence, "stop") == "continue"
        assert cascade("on_fail", step, profile, sequence, "continue") == "stop"
        assert (
            cascade(
                "on_error",
                TestStepConfig.model_validate(TEST),
                profile,
                _seq(on_error="continue"),
                "stop",
            )
            == "stop"
        )

    def test_a_missing_profile_and_nothing_stated_give_the_default(self) -> None:
        step = TestStepConfig.model_validate(TEST)
        assert cascade("on_error", step, None, _seq(), "stop") == "stop"
        assert cascade("on_fail", step, None, _seq(on_fail="stop"), "continue") == "stop"
