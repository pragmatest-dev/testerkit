"""``setup:`` and ``cleanup:`` beside ``steps:``, and the ``action:`` step: what loads and what
is refused when the file loads."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner
from pydantic import ValidationError

from testerkit.api.config_lists import list_sequences_response
from testerkit.cli import main
from testerkit.cli.validate import validate_project
from testerkit.config_errors import ConfigError
from testerkit.execution.inline import (
    check_inline_limits,
    check_inline_marks,
    check_inline_sequence,
)
from testerkit.execution.profile_steps import check_profile_steps
from testerkit.execution.sequence import check_requires, load_called
from testerkit.models.config_problem import config_error_from_validation
from testerkit.models.project import ProfileConfig
from testerkit.models.sequence import ActionStep, SequenceConfig, TestStepConfig
from testerkit.schema_export import SCHEMA_MAP
from testerkit.store import load_sequence

T = "tests/test_rail.py::test_rail"


def _seq(**lists: Any) -> SequenceConfig:
    return SequenceConfig.model_validate({"id": "buck"} | lists)


def _refused(**lists: Any) -> ConfigError:
    with pytest.raises(ValidationError) as caught:
        _seq(**lists)
    return config_error_from_validation(caught.value, Path("sequences/buck.yaml"))


class TestTheThreeLists:
    def test_setup_and_cleanup_load_beside_steps(self) -> None:
        seq = _seq(
            setup=[{"name": "power_on", "test": T}],
            steps=[{"name": "rail", "test": T}],
            cleanup=[{"name": "power_off", "test": T}],
        )
        assert [s.name for s in seq.all_steps] == ["power_on", "rail", "power_off"]
        assert [(sec, i) for sec, i, _ in seq.listed_steps()] == [
            ("setup", 0),
            ("main", 0),
            ("cleanup", 0),
        ]
        assert seq.section_of("power_on") == "setup"
        assert seq.section_of("rail") == "main"
        assert seq.section_of("power_off") == "cleanup"

    def test_a_step_name_is_unique_across_the_three_lists(self) -> None:
        error = _refused(setup=[{"name": "x", "test": T}], cleanup=[{"name": "x", "test": T}])
        assert "'x' is used twice" in error.problem
        assert "`setup:`, `steps:` and `cleanup:`" in (error.fix or "")

    def test_the_json_schema_has_the_lists_and_the_action_key(self) -> None:
        schema = SCHEMA_MAP["sequence"].model_json_schema()
        assert {"setup", "main", "steps", "cleanup"} <= set(schema["properties"])
        action = schema["$defs"]["ActionStep"]
        assert "action" in action["properties"]
        assert "limits" not in action["properties"]


class TestCleanupRefusals:
    def test_on_fail_stop_on_a_cleanup_step_is_refused(self) -> None:
        error = _refused(cleanup=[{"name": "off", "test": T, "on_fail": "stop"}])
        assert error.field == "cleanup.off.on_fail"
        assert "every cleanup step runs" in error.problem
        assert "remove `on_fail:`" in (error.fix or "")

    def test_on_fail_stop_on_a_cleanup_call_is_refused(self) -> None:
        error = _refused(cleanup=[{"name": "kid", "sequence": "child", "on_fail": "stop"}])
        assert error.field == "cleanup.kid.on_fail"

    def test_on_fail_continue_on_a_cleanup_step_is_fine(self) -> None:
        _seq(cleanup=[{"name": "off", "test": T, "on_fail": "continue"}])

    def test_requires_on_a_cleanup_step_is_refused(self) -> None:
        error = _refused(
            steps=[{"name": "a", "test": T}],
            cleanup=[{"name": "off", "test": T, "requires": ["a"]}],
        )
        assert error.field == "cleanup.off.requires"
        assert "'a'" in error.problem
        assert "sequence of their own" in (error.fix or "")

    def test_an_output_reference_in_a_cleanup_step_is_refused_with_requires(
        self, tmp_path: Path
    ) -> None:
        seq = _seq(
            setup=[{"name": "ask", "prompt": {"message": "Level?", "prompt_type": "number"}}],
            cleanup=[{"name": "off", "test": T, "params": {"level": {"output": "ask"}}}],
        )
        with pytest.raises(ConfigError) as caught:
            check_requires(seq, tmp_path / "buck.yaml")
        assert caught.value.field == "cleanup.off.params"
        assert "every cleanup step runs" in caught.value.problem

    def test_a_step_may_require_a_setup_step_and_not_a_cleanup_step(self, tmp_path: Path) -> None:
        ok = _seq(
            setup=[{"name": "on", "test": T}],
            steps=[{"name": "a", "test": T, "requires": ["on"]}],
        )
        check_requires(ok, tmp_path / "buck.yaml")
        late = _seq(
            steps=[{"name": "a", "test": T, "requires": ["off"]}],
            cleanup=[{"name": "off", "test": T}],
        )
        with pytest.raises(ConfigError, match="comes later"):
            check_requires(late, tmp_path / "buck.yaml")


class TestAction:
    def test_an_action_is_a_step_that_takes_the_test_keys(self) -> None:
        seq = _seq(
            setup=[{"name": "on", "action": T, "params": {"v": 5}, "retry": {"max_retries": 1}}],
            steps=[{"name": "go", "action": T, "sweeps": [{"v": [1, 2]}]}],
            cleanup=[{"name": "off", "action": T}],
        )
        assert all(isinstance(s, ActionStep) for s in seq.all_steps)
        assert isinstance(seq.setup[0], ActionStep) and seq.setup[0].test == T
        assert not isinstance(seq.setup[0], TestStepConfig)

    def test_limits_on_an_action_are_refused_as_an_unsupported_key(self) -> None:
        error = _refused(steps=[{"name": "go", "action": T, "limits": {"v": {"low": 1}}}])
        assert error.field == "steps.go.limits"
        assert "takes no `limits:`" in error.problem
        assert "use `test:`" in (error.fix or "")

    def test_an_unknown_key_lists_what_an_action_takes_without_limits(self) -> None:
        error = _refused(steps=[{"name": "go", "action": T, "bogus": 1}])
        assert "an action step takes:" in (error.fix or "")
        assert "`action`" in (error.fix or "") and "`limits`" not in (error.fix or "")

    def test_a_step_with_test_and_action_says_so(self) -> None:
        error = _refused(steps=[{"name": "go", "test": T, "action": T}])
        assert "more than one of (test, action)" in error.problem
        assert "`action:`" in (error.fix or "")


class TestUnknownKeys:
    @pytest.mark.parametrize(
        ("step", "field", "takes", "nearest"),
        [
            (
                {"test": T, "retry": {"max_attempts": 3}},
                "retry.max_attempts",
                "`retry:` takes: `max_retries`, `delay_seconds`, `when`",
                "max_retries",
            ),
            (
                {"action": T, "retry": {"bogus": 3}},
                "retry.bogus",
                "`retry:` takes: `max_retries`, `delay_seconds`, `when`",
                None,
            ),
            (
                {"test": T, "limits": {"vout": {"hihg": 5}}},
                "limits.vout.hihg",
                "`limits.vout:` takes: `when`, `bands`, `low`, `high`,",
                "high",
            ),
            (
                {"test": T, "limits": {"vout": {"bands": [{"hihg": 5}]}}},
                "limits.vout.bands.0.hihg",
                "`limits.vout.bands.0:` takes: `when`, `bands`, `low`, `high`,",
                "high",
            ),
            (
                {"test": T, "prompts": {"ask": {"message": "Ok?", "choises": ["a"]}}},
                "prompts.ask.choises",
                "`prompts.ask:` takes: `message`, `prompt_type`, `choices`,",
                "choices",
            ),
            (
                {"prompt": {"message": "Ok?", "choises": ["a"]}},
                "prompt.choises",
                "`prompt:` takes: `message`, `prompt_type`, `choices`,",
                "choices",
            ),
        ],
    )
    def test_an_unknown_key_in_a_nested_entry_lists_what_that_entry_takes(
        self, step: dict[str, Any], field: str, takes: str, nearest: str | None
    ) -> None:
        error = _refused(steps=[{"name": "go"} | step])
        assert error.field == f"steps.go.{field}"
        fix = error.fix or ""
        assert takes in fix
        assert "step takes" not in fix
        if nearest is None:
            assert "did you mean" not in fix
        else:
            assert f"did you mean {nearest!r}?" in fix

    def test_an_unknown_step_key_suggests_the_nearest_step_key(self) -> None:
        error = _refused(steps=[{"name": "go", "test": T, "limit": {}}])
        assert "did you mean 'limits'?" in (error.fix or "")
        assert "a test step takes:" in (error.fix or "")


def test_a_step_named_like_a_yaml_boolean_says_to_quote_it(tmp_path: Path) -> None:
    path = tmp_path / "buck.yaml"
    path.write_text(f"cleanup:\n  - {{name: off, test: {T}}}\n")
    with pytest.raises(ConfigError) as caught:
        load_sequence(path)
    assert "YAML boolean" in caught.value.problem and "quotes" in (caught.value.fix or "")


class TestProfileOverrides:
    SEQ = _seq(
        setup=[{"name": "on", "test": T}],
        steps=[{"name": "go", "action": T}],
        cleanup=[{"name": "off", "test": T}],
    )

    def _check(self, **steps: Any) -> None:
        profile = ProfileConfig.model_validate({"sequence": "buck", "steps": steps})
        check_profile_steps("p", profile, self.SEQ, Path("buck.yaml"), load_called)

    def test_a_profile_overrides_a_setup_and_a_cleanup_step_by_name(self) -> None:
        self._check(on={"params": {"v": 1}}, off={"skip": True}, go={"params": {"v": 2}})

    def test_action_on_a_profile_entry_is_refused_like_test(self) -> None:
        with pytest.raises(ValidationError, match="cannot change a step's `action:`"):
            self._check(go={"action": T})

    def test_on_fail_stop_on_a_cleanup_entry_is_refused(self) -> None:
        with pytest.raises(ConfigError, match="cannot say `on_fail: stop`"):
            self._check(off={"on_fail": "stop"})

    def test_requires_on_a_cleanup_entry_is_refused(self) -> None:
        with pytest.raises(ConfigError, match="cannot `requires:`"):
            self._check(off={"requires": ["go"]})

    def test_limits_on_an_action_entry_are_refused(self) -> None:
        with pytest.raises(ConfigError, match="an action step, which has no `limits:`"):
            self._check(go={"limits": {"v": {"low": 1}}})


class TestInlineBodies:
    def test_marks_in_setup_or_cleanup_are_refused(self) -> None:
        for section in ("setup", "cleanup"):
            seq = _seq(**{section: [{"name": "x", "test": T, "marks": [{"slow": True}]}]})
            with pytest.raises(ConfigError) as caught:
                check_inline_marks(seq)
            assert caught.value.field == f"inline_sequence.{section}.0.marks"

    def test_code_in_a_callable_limit_in_setup_or_cleanup_is_refused(self) -> None:
        for section in ("setup", "cleanup"):
            seq = _seq(
                **{section: [{"name": "x", "test": T, "limits": {"v": {"callable": "1 + 1"}}}]}
            )
            with pytest.raises(ConfigError) as caught:
                check_inline_limits(seq)
            assert caught.value.field == f"inline_sequence.{section}.0.limits.v.callable"

    def test_a_call_in_setup_or_cleanup_is_refused(self) -> None:
        for section in ("setup", "cleanup"):
            seq = _seq(**{section: [{"name": "kid", "sequence": "child"}]})
            with pytest.raises(ConfigError) as caught:
                check_inline_sequence(seq)
            assert caught.value.field == f"inline_sequence.{section}.0.sequence"


class TestSurfaces:
    @pytest.fixture
    def project(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        monkeypatch.chdir(tmp_path)
        (tmp_path / "sequences").mkdir()
        (tmp_path / "sequences" / "buck.yaml").write_text(
            "setup:\n  - {name: power_on, action: tests/test_rail.py::test_rail}\n"
            "steps:\n  - {name: rail, test: tests/test_rail.py::test_rail}\n"
            "cleanup:\n  - {name: power_off, action: tests/test_rail.py::test_rail}\n"
        )
        return tmp_path

    def test_the_listing_counts_every_list(self, project: Path) -> None:
        (summary,) = list_sequences_response().sequences
        assert summary.step_count == 3

    def test_show_prints_the_lists_as_written(self, project: Path) -> None:
        out = CliRunner().invoke(main, ["sequence", "show", "buck"]).output
        assert "setup:" in out and "cleanup:" in out
        assert "action:" in out and "limits" not in out

    def test_validate_names_a_cleanup_step_that_says_stop(self, project: Path) -> None:
        (project / "sequences" / "bad.yaml").write_text(
            "cleanup:\n  - {name: power_off, test: tests/test_rail.py::test_rail, on_fail: stop}\n"
        )
        report = validate_project(project, [Path("sequences/bad.yaml")])
        assert report.failed == 1
        (result,) = report.files
        assert "every cleanup step runs" in result.errors[0]
        assert "cleanup.power_off.on_fail" in result.errors[0]

    def test_validate_names_limits_on_an_action(self, project: Path) -> None:
        (project / "sequences" / "bad.yaml").write_text(
            "steps:\n  - {name: a, action: tests/test_rail.py::test_rail, limits: {v: {low: 1}}}\n"
        )
        (result,) = validate_project(project, [Path("sequences/bad.yaml")]).files
        assert result.status == "failed"
        assert "takes no `limits:`" in result.errors[0]

    def test_validate_warns_when_an_action_takes_verify(self, project: Path) -> None:
        (project / "tests").mkdir()
        (project / "tests" / "test_rail.py").write_text(
            "def test_rail(context, verify):\n    verify('v', 1.0)\n"
            "def test_plain(context):\n    pass\n"
        )
        (project / "sequences" / "warns.yaml").write_text(
            "steps:\n"
            "  - {name: judges, action: tests/test_rail.py::test_rail}\n"
            "  - {name: quiet, action: tests/test_rail.py::test_plain}\n"
        )
        (result,) = validate_project(project, [Path("sequences/warns.yaml")]).files
        assert result.status == "passed", result.errors
        warnings = [line for line in result.previews if line.startswith("warning:")]
        assert len(warnings) == 1
        assert "'judges' takes `verify`" in warnings[0] and "`test:`" in warnings[0]
