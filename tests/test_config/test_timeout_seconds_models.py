"""``timeout_seconds``: where it is accepted and what is refused when the file loads (Y218
(192))."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from testerkit.cli.validate import validate_project
from testerkit.config_errors import ConfigError
from testerkit.execution.profile_steps import check_profile_steps
from testerkit.execution.sequence import cascade
from testerkit.models.config_problem import config_error_from_validation
from testerkit.models.project import ProfileConfig, ProfileStep
from testerkit.models.sequence import (
    ActionStep,
    CallStep,
    PromptStep,
    SequenceConfig,
    SequenceStep,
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
    @pytest.mark.parametrize(("model", "base"), [(SequenceStep, TEST), (ActionStep, ACTION)])
    def test_a_test_and_an_action_step_take_it(self, model: type, base: dict[str, Any]) -> None:
        assert model.model_validate(base).timeout_seconds is None
        assert model.model_validate(base | {"timeout_seconds": 30}).timeout_seconds == 30
        assert model.model_validate(base | {"timeout_seconds": 0.5}).timeout_seconds == 0.5

    def test_the_sequence_the_profile_and_a_profile_step_take_it(self) -> None:
        assert _seq(timeout_seconds=60).timeout_seconds == 60
        assert ProfileConfig.model_validate({"timeout_seconds": 60}).timeout_seconds == 60
        assert ProfileStep.model_validate({"timeout_seconds": 5}).timeout_seconds == 5

    @pytest.mark.parametrize("bad", [0, -1, True, "30", None.__class__, float("nan"), float("inf")])
    def test_it_is_a_positive_number(self, bad: Any) -> None:
        error = _refused(SequenceStep, TEST | {"timeout_seconds": bad})
        assert "timeout_seconds" in (error.field or "")
        assert "positive number" in error.problem

    @pytest.mark.parametrize(
        ("model", "data", "field"),
        [
            (SequenceStep, TEST | {"timeout_seconds": -3}, "timeout_seconds"),
            (
                ProfileConfig,
                {"steps": {"rail": {"timeout_seconds": -3}}},
                "steps.rail.timeout_seconds",
            ),
            (ProfileConfig, {"steps": {"rail": {"skip": " "}}}, "steps.rail.skip"),
            (SequenceStep, TEST | {"marks": [{"testerkit_retry": 1}]}, "marks"),
            # a check of the whole model names a field under it, which is added
            (SequenceStep, TEST | {"timeout": 3}, "timeout"),
            (ProfileConfig, {"steps": {"timeout": {"timeout": 3}}}, "steps.timeout.timeout"),
        ],
    )
    def test_the_message_names_the_field_once(
        self, model: type, data: dict[str, Any], field: str
    ) -> None:
        assert _refused(model, data).field == field

    def test_a_call_step_refuses_it_and_says_why(self) -> None:
        error = _refused(CallStep, CALL | {"timeout_seconds": 30})
        assert error.field == "timeout_seconds"
        assert "whole called sequence" in error.problem
        assert "steps inside the called sequence" in (error.fix or "")

    def test_a_prompt_step_refuses_it_and_points_at_the_dialog(self) -> None:
        error = _refused(PromptStep, PROMPT | {"timeout_seconds": 30})
        assert error.field == "timeout_seconds"
        assert "dialog" in error.problem
        assert "`prompt:`" in (error.fix or "")

    def test_a_prompt_dialog_keeps_its_own_timeout_seconds(self) -> None:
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
            "step": (SequenceStep, TEST | {"timeout": 5}),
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
            "step": (SequenceStep, TEST | marks),
            "sequence": (SequenceConfig, {"id": "s"} | marks),
            "profile_step": (ProfileStep, marks),
        }[where]
        error = _refused(model, data)
        assert error.field == "marks"
        assert "`timeout_seconds:`" in (error.fix or "")

    def test_other_marks_still_load(self) -> None:
        assert _seq(marks=[{"slow": None}]).marks == [{"slow": None}]

    def test_the_json_schema_lists_it_on_test_and_action_steps_only(self) -> None:
        schema = SCHEMA_MAP["sequence"].model_json_schema()
        assert "timeout_seconds" in schema["properties"]
        assert "timeout_seconds" in schema["$defs"]["SequenceStep"]["properties"]
        assert "timeout_seconds" in schema["$defs"]["ActionStep"]["properties"]
        assert "timeout_seconds" not in schema["$defs"]["CallStep"]["properties"]
        assert "timeout_seconds" not in schema["$defs"]["PromptStep"]["properties"]
        assert "timeout_seconds" in SCHEMA_MAP["profile"].model_json_schema()["properties"]

    def test_a_profile_cannot_give_a_call_step_a_timeout(self) -> None:
        sequence = _seq(steps=[CALL])
        profile = ProfileConfig.model_validate(
            {"sequence": "buck", "steps": {"a": {"timeout_seconds": 5}}}
        )
        with pytest.raises(ConfigError, match="a call step, which has no `timeout_seconds:`"):
            check_profile_steps(
                "p",
                profile,
                sequence,
                Path("sequences/buck.yaml"),
                lambda step, file: (_seq(), file),
            )

    def test_validate_names_a_call_step_with_a_timeout(self, tmp_path: Path) -> None:
        (tmp_path / "testerkit.yaml").write_text("name: demo\n")
        (tmp_path / "sequences").mkdir()
        (tmp_path / "sequences" / "bad.yaml").write_text(
            "steps:\n  - {name: a, sequence: child, timeout_seconds: 5}\n"
        )
        (result,) = validate_project(tmp_path, [Path("sequences/bad.yaml")]).files
        assert result.status == "FAIL"
        assert "whole called sequence" in result.errors[0]


class TestCascade:
    def test_the_first_place_that_says_wins(self) -> None:
        step = SequenceStep.model_validate(TEST)
        profile = ProfileConfig.model_validate({"timeout_seconds": 9})
        assert cascade("timeout_seconds", step, profile, _seq(timeout_seconds=3)) == 9
        assert cascade("timeout_seconds", step, None, _seq(timeout_seconds=3)) == 3
        assert cascade("timeout_seconds", step, None, _seq()) is None
