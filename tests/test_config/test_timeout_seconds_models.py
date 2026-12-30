"""``timeout_seconds``: where it is accepted and what is refused when the file loads (Y218
(192))."""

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


class TestTimeoutSeconds:
    @pytest.mark.parametrize(("model", "base"), [(TestStepConfig, TEST), (ActionStep, ACTION)])
    def test_a_test_and_an_action_step_take_it(self, model: type, base: dict[str, Any]) -> None:
        assert model.model_validate(base).timeout_seconds is None
        assert model.model_validate(base | {"timeout_seconds": 30}).timeout_seconds == 30
        assert model.model_validate(base | {"timeout_seconds": 0.5}).timeout_seconds == 0.5

    def test_a_call_step_takes_it_and_null_removes_it(self) -> None:
        assert (
            SequenceStepConfig.model_validate(CALL | {"timeout_seconds": 30}).timeout_seconds == 30
        )
        removed = SequenceStepConfig.model_validate(CALL | {"timeout_seconds": None})
        assert "timeout_seconds" in removed.model_fields_set and removed.timeout_seconds is None

    def test_the_sequence_the_profile_and_a_profile_step_take_it(self) -> None:
        assert _seq(timeout_seconds=60).timeout_seconds == 60
        assert ProfileConfig.model_validate({"timeout_seconds": 60}).timeout_seconds == 60
        assert ProfileStep.model_validate({"timeout_seconds": 5}).timeout_seconds == 5

    @pytest.mark.parametrize("bad", [0, -1, True, "30", None.__class__, float("nan"), float("inf")])
    def test_it_is_a_positive_number(self, bad: Any) -> None:
        error = _refused(TestStepConfig, TEST | {"timeout_seconds": bad})
        assert "timeout_seconds" in (error.field or "")
        assert "positive number" in error.problem

    @pytest.mark.parametrize(
        ("model", "base"), [(TestStepConfig, TEST), (SequenceStepConfig, CALL), (ProfileStep, {})]
    )
    def test_more_than_a_timer_can_hold_is_refused(self, model: type, base: dict[str, Any]) -> None:
        error = _refused(model, base | {"timeout_seconds": 1e12})
        assert error.field == "timeout_seconds"
        assert "longer than a timer can hold" in error.problem
        assert model.model_validate(base | {"timeout_seconds": 1e9}).timeout_seconds == 1e9

    @pytest.mark.parametrize(
        ("model", "data", "field"),
        [
            (TestStepConfig, TEST | {"timeout_seconds": -3}, "timeout_seconds"),
            (
                ProfileConfig,
                {"steps": {"rail": {"timeout_seconds": -3}}},
                "steps.rail.timeout_seconds",
            ),
            (ProfileConfig, {"steps": {"rail": {"skip": " "}}}, "steps.rail.skip"),
            (TestStepConfig, TEST | {"marks": [{"testerkit_retry": 1}]}, "marks"),
            # a check of the whole model names a field under it, which is added
            (TestStepConfig, TEST | {"timeout": 3}, "timeout"),
            (ProfileConfig, {"steps": {"timeout": {"timeout": 3}}}, "steps.timeout.timeout"),
        ],
    )
    def test_the_message_names_the_field_once(
        self, model: type, data: dict[str, Any], field: str
    ) -> None:
        assert _refused(model, data).field == field

    def test_a_prompt_step_refuses_it_and_points_at_the_prompt(self) -> None:
        error = _refused(PromptStep, PROMPT | {"timeout_seconds": 30})
        assert error.field == "timeout_seconds"
        assert "prompt" in error.problem
        assert "`prompt:`" in (error.fix or "")

    def test_a_prompt_keeps_its_own_timeout_seconds(self) -> None:
        step = PromptStep.model_validate(
            {"name": "a", "prompt": {"message": "go", "timeout_seconds": 20}}
        )
        assert step.prompt.timeout_seconds == 20

    @pytest.mark.parametrize(
        "where",
        ["step", "sequence", "profile", "profile_step"],
    )
    def test_timeout_as_a_key_names_timeout_seconds(self, where: str) -> None:
        model, data = {
            "step": (TestStepConfig, TEST | {"timeout": 5}),
            "sequence": (SequenceConfig, {"id": "s", "timeout": 5}),
            "profile": (ProfileConfig, {"timeout": 5}),
            "profile_step": (ProfileStep, {"timeout": 5}),
        }[where]
        error = _refused(model, data)
        assert error.field == "timeout"
        assert "`timeout_seconds:`" in (error.fix or "")

    @pytest.mark.parametrize("where", ["step", "sequence", "profile_step"])
    def test_a_timeout_mark_is_refused_and_names_timeout_seconds(self, where: str) -> None:
        marks = {"marks": [{"timeout": 600}]}
        model, data = {
            "step": (TestStepConfig, TEST | marks),
            "sequence": (SequenceConfig, {"id": "s"} | marks),
            "profile_step": (ProfileStep, marks),
        }[where]
        error = _refused(model, data)
        assert error.field == "marks"
        assert "`timeout_seconds:`" in (error.fix or "")

    def test_other_marks_still_load(self) -> None:
        assert _seq(marks=[{"slow": None}]).marks == [{"slow": None}]

    def test_the_json_schema_lists_it_on_every_step_but_a_prompt(self) -> None:
        schema = SCHEMA_MAP["sequence"].model_json_schema()
        assert "timeout_seconds" in schema["properties"]
        assert "timeout_seconds" in schema["$defs"]["TestStepConfig"]["properties"]
        assert "timeout_seconds" in schema["$defs"]["ActionStep"]["properties"]
        assert "timeout_seconds" in schema["$defs"]["SequenceStepConfig"]["properties"]
        assert "timeout_seconds" not in schema["$defs"]["PromptStep"]["properties"]
        assert "timeout_seconds" in SCHEMA_MAP["profile"].model_json_schema()["properties"]

    def test_a_profile_gives_a_call_step_a_timeout(self, tmp_path: Path) -> None:
        (tmp_path / "child.yaml").write_text("steps: []\n")
        sequence = _seq(steps=[CALL])
        profile = ProfileConfig.model_validate(
            {"sequence": "buck", "steps": {"a": {"timeout_seconds": 5}}}
        )
        check_profile_steps(
            "p",
            profile,
            sequence,
            tmp_path / "buck.yaml",
            lambda step, file: (_seq(), file),
        )


class TestCascade:
    def test_the_first_place_that_says_wins(self) -> None:
        step = TestStepConfig.model_validate(TEST)
        profile = ProfileConfig.model_validate({"timeout_seconds": 9})
        assert cascade("timeout_seconds", step, profile, _seq(timeout_seconds=3)) == 9
        assert cascade("timeout_seconds", step, None, _seq(timeout_seconds=3)) == 3
        assert cascade("timeout_seconds", step, None, _seq()) is None
