"""Sequence file models: every validator has a passing and a failing case."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.execution.sequence import (
    CodeLayers,
    StepWarning,
    check_sequence,
    effective_step,
)
from testerkit.execution.sidecar import resolve_limit_config
from testerkit.models.config_problem import config_error_from_validation
from testerkit.models.enums import Comparator
from testerkit.models.part import PartDefinition
from testerkit.models.project import ProfileStep
from testerkit.models.sequence import PromptStep, SequenceConfig, SequenceStepConfig, TestStepConfig
from testerkit.models.test_config import (
    GeneratorCall,
    Limit,
    MeasurementLimitConfig,
    ParamRef,
    PromptConfig,
    SequenceSweepEntry,
    SweepEntry,
)
from testerkit.store import load_sequence

STEP = {"name": "rail", "test": "tests/test_rail.py::test_rail"}


def _step(**extra: Any) -> TestStepConfig:
    return TestStepConfig.model_validate(STEP | extra)


def _fail(model: type, data: dict[str, Any]) -> str:
    with pytest.raises(ValueError) as exc:
        model.model_validate(data)
    return str(exc.value)


class TestDesignExample:
    def test_design_example_validates(self):
        data = {
            "params": {"vin": 5.0},
            "steps": [
                {
                    "name": "rail",
                    "test": "tests/test_rail.py::test_rail",
                    "params": {"vin": {"param": "vin"}},
                    "sweeps": [{"load": {"linear": {"start": 0, "stop": 1, "count": 3}}}],
                    "limits": {"v_rail": {"characteristic": "rail_3v3"}},
                }
            ],
        }
        seq = SequenceConfig.model_validate({"id": "buck"} | data)
        sweep = seq.main[0].sweeps[0].root["load"]
        assert isinstance(sweep, GeneratorCall)
        assert sweep.name == "linear"
        assert sweep.args == {"start": 0, "stop": 1, "count": 3}
        assert sweep.model_dump() == {"linear": {"start": 0, "stop": 1, "count": 3}}


class TestSweepValues:
    def test_list_with_param_items(self):
        entry = SequenceSweepEntry.model_validate({"vin": [3.3, {"param": "x"}]})
        assert entry.root["vin"] == [3.3, {"param": "x"}]

    def test_whole_list_from_param(self):
        entry = SequenceSweepEntry.model_validate({"vin": {"param": "volts"}})
        assert entry.root["vin"] == ParamRef(param="volts")

    def test_generator_name_is_checked(self):
        assert "unknown generator 'anything'" in _fail(
            SequenceSweepEntry, {"vin": {"anything": {"x": 1}}}
        )

    def test_old_generator_name_errors_with_the_replacement(self):
        message = _fail(
            SequenceSweepEntry, {"vin": {"linspace": {"start": 0, "stop": 1, "count": 3}}}
        )
        assert "'linspace' was removed" in message
        assert "{linear: {start, stop, count}}" in message

    def test_generator_argument_names_are_checked(self):
        assert "linear has no argument 'num'" in _fail(
            SequenceSweepEntry, {"vin": {"linear": {"start": {"param": "a"}, "num": 3}}}
        )

    def test_generator_needs_named_arguments(self):
        assert "named arguments" in _fail(SequenceSweepEntry, {"vin": {"linear": [0, 1, 3]}})

    def test_two_key_mapping_is_not_a_generator(self):
        assert "single-key" in _fail(SequenceSweepEntry, {"vin": {"linear": {}, "count": {}}})

    def test_equal_length_check_still_applies_to_lists(self):
        said = _fail(SequenceSweepEntry, {"vin": [1, 2], "vout": [1]})
        assert "`vout` has 1, `vin` has 2" in said

    def test_unresolved_values_skip_the_length_check(self):
        SequenceSweepEntry.model_validate({"vin": [1, 2], "vout": {"param": "p"}})


class TestSweepEntryTypes:
    """Markers and profiles keep list-only sweeps; a sequence's ``sweeps:`` takes more (D9)."""

    def test_a_marker_or_profile_sweep_takes_lists_only(self):
        message = _fail(SweepEntry, {"vin": {"linear": {"start": 0, "stop": 1, "count": 3}}})
        assert "must be a list here" in message
        assert "belong in a sequence's `sweeps:`" in message

    def test_a_param_reference_is_not_a_marker_or_profile_sweep(self):
        assert "must be a list here" in _fail(SweepEntry, {"vin": {"param": "x"}})

    @pytest.mark.parametrize("entry", [SweepEntry, SequenceSweepEntry])
    def test_range_strings_give_the_removal_text(self, entry):
        message = _fail(entry, {"vin": "0:1:0.5"})
        assert "range strings were removed" in message
        assert "{linear: {start, stop, step}}" in message

    @pytest.mark.parametrize("entry", [SweepEntry, SequenceSweepEntry])
    def test_other_strings_do_not_claim_a_range(self, entry):
        assert "range strings" not in _fail(entry, {"mode": "fast"})

    def test_json_schema_shows_generators_as_the_file_form(self):
        schema = SequenceConfig.model_json_schema()["$defs"]["GeneratorCall"]
        forms = {name for option in schema["oneOf"] for name in option["properties"]}
        assert forms == {"linear", "logarithmic", "repeat"}


class TestStepName:
    @pytest.mark.parametrize("name", ["rail", "_rail_2", "A1"])
    def test_identifier_names_pass(self, name):
        assert _step(name=name).name == name

    @pytest.mark.parametrize("name", ["1rail", "rail/a", "rail a", "rail-a", ""])
    def test_other_names_fail(self, name):
        assert "step name" in _fail(TestStepConfig, STEP | {"name": name})

    def test_duplicate_names_fail(self):
        msg = _fail(SequenceConfig, {"id": "s", "steps": [STEP, STEP]})
        assert "used twice" in msg

    def test_distinct_names_pass(self):
        SequenceConfig.model_validate({"id": "s", "steps": [STEP, STEP | {"name": "rail_b"}]})

    def test_step_id_key_says_use_name(self):
        msg = _fail(TestStepConfig, {"id": "rail", "test": "t.py::t"})
        assert "`id` is no longer a key here" in msg
        assert "use `name:`" in msg


class TestMarks:
    def test_plugin_marks_pass(self):
        assert _step(marks=[{"flaky": 2}]).marks == [{"flaky": 2}]

    def test_testerkit_mark_points_to_the_key(self):
        msg = _fail(TestStepConfig, STEP | {"marks": [{"testerkit_limits": {}}]})
        assert "use the `limits:` key" in msg

    def test_parametrize_points_to_sweeps(self):
        msg = _fail(TestStepConfig, STEP | {"marks": [{"parametrize": ["a", [1]]}]})
        assert "use `sweeps:`" in msg

    def test_entry_must_be_single_key(self):
        assert "single-key" in _fail(TestStepConfig, STEP | {"marks": [{"a": 1, "b": 2}]})

    def test_sequence_level_marks_are_checked_too(self):
        msg = _fail(SequenceConfig, {"id": "s", "marks": [{"testerkit_retry": {}}]})
        assert "use the `retry:` key" in msg

    def test_skip_mark_points_to_the_key(self):
        msg = _fail(TestStepConfig, STEP | {"marks": [{"skip": {"reason": "x"}}]})
        assert "use the `skip:` key" in msg
        assert "use the `skip:` key" in _fail(
            SequenceConfig, {"id": "s", "marks": [{"skip": None}]}
        )
        assert "use the `skip:` key" in _fail(ProfileStep, {"marks": [{"skip": None}]})

    def test_skipif_still_passes(self):
        assert _step(marks=[{"skipif": "True"}]).marks == [{"skipif": "True"}]


class TestSkip:
    def test_true_and_a_reason_load(self):
        assert _step(skip=True).skip is True
        assert _step(skip="no load fitted").skip == "no load fitted"

    def test_an_empty_reason_fails(self):
        assert "empty reason" in _fail(TestStepConfig, STEP | {"skip": " "})

    def test_sequence_level_skip_is_not_a_key(self):
        with pytest.raises(ValidationError):
            SequenceConfig.model_validate({"id": "s", "skip": True})

    def test_call_and_prompt_steps_take_skip(self):
        assert SequenceStepConfig.model_validate(
            {"name": "c", "sequence": "other", "skip": True}
        ).skip
        step = PromptStep.model_validate(
            {"name": "p", "prompt": {"message": "go"}, "skip": "later"}
        )
        assert step.skip == "later"

    def test_a_profile_step_takes_false(self):
        assert ProfileStep.model_validate({"skip": False}).skip is False


class TestReserve:
    def test_a_sequence_names_the_roles_it_keeps(self):
        sequence = SequenceConfig.model_validate(
            {"id": "s", "roles": ["dmm", "psu"], "reserve": ["psu"]}
        )
        assert sequence.reserve == ["psu"]

    def test_a_role_outside_the_listed_roles_is_refused(self):
        assert "not one of the sequence's `roles:`" in _fail(
            SequenceConfig, {"id": "s", "roles": ["dmm"], "reserve": ["psu"]}
        )

    def test_a_role_listed_twice_is_refused(self):
        assert "listed twice" in _fail(SequenceConfig, {"id": "s", "reserve": ["psu", "psu"]})

    def test_without_roles_any_name_loads(self):
        assert SequenceConfig.model_validate({"id": "s", "reserve": ["psu"]}).reserve == ["psu"]


class TestParamsAndSweeps:
    def test_same_name_in_both_on_a_step_loads(self):
        step = _step(params={"vin": 5}, sweeps=[{"vin": [1, 2]}])
        assert step.params == {"vin": 5}

    def test_same_name_in_both_on_the_sequence_loads(self):
        sequence = SequenceConfig.model_validate(
            {"id": "s", "params": {"vin": 5.0}, "sweeps": [{"vin": [1, 2]}]}
        )
        assert sequence.params == {"vin": 5.0}

    def test_different_names_pass(self):
        _step(params={"vin": 5}, sweeps=[{"load": [1, 2]}])

    def test_same_key_in_two_sweep_layers_fails_naming_step_and_key(self):
        msg = _fail(TestStepConfig, STEP | {"sweeps": [{"vin": [1, 2]}, {"vin": [3, 4]}]})
        assert "step 'rail'" in msg
        assert "vin" in msg
        assert "more than one item under `sweeps:`" in msg

    def test_same_key_in_two_sequence_sweep_layers_fails(self):
        msg = _fail(
            SequenceConfig,
            {"id": "s", "params": {"vin": 5.0}, "sweeps": [{"vin": [1, 2]}, {"vin": [3, 4]}]},
        )
        assert "the sequence" in msg
        assert "vin" in msg
        assert "more than one item under `sweeps:`" in msg

    def test_distinct_keys_across_sweep_layers_pass(self):
        _step(sweeps=[{"vin": [1, 2]}, {"load": [3, 4]}])

    def test_sequence_level_sweep_of_a_declared_param_passes(self):
        SequenceConfig.model_validate(
            {"id": "s", "params": {"vin": 5.0}, "sweeps": [{"vin": [4.5, 5.0]}]}
        )


class TestParamInLimits:
    @pytest.mark.parametrize("field", ["low", "high", "nominal"])
    def test_param_in_a_step_limit_bound_passes(self, field):
        step = _step(limits={"v": {field: {"param": "p"}}})
        assert getattr(step.limits["v"], field) == ParamRef(param="p")

    def test_param_in_a_sequence_limit_bound_passes(self):
        seq = SequenceConfig.model_validate(
            {"id": "s", "limits": {"v": {"low": {"param": "p"}, "high": 2}}}
        )
        assert seq.limits["v"].low == ParamRef(param="p")  # type: ignore[union-attr]

    def test_param_in_a_band_bound_passes(self):
        step = _step(limits={"v": {"bands": [{"when": {"t": 1}, "high": {"param": "p"}}]}})
        assert step.limits["v"].bands[0].high == ParamRef(param="p")  # type: ignore[union-attr]

    def test_param_as_the_characteristic_passes(self):
        step = _step(limits={"v": {"characteristic": {"param": "ch"}, "tolerance_pct": 2}})
        assert step.limits["v"].characteristic == ParamRef(param="ch")  # type: ignore[union-attr]

    @pytest.mark.parametrize(
        "limit",
        [
            {"low": 1, "unit": {"param": "u"}},
            {"low": 1, "tolerance_pct": {"param": "t"}},
            {"low": 1, "when": {"t": {"param": "p"}}},
            {"bands": [{"when": {"t": 1}, "guardband_pct": {"param": "g"}}]},
        ],
    )
    def test_param_elsewhere_in_a_limit_fails(self, limit):
        msg = _fail(TestStepConfig, STEP | {"limits": {"v": limit}})
        assert "allowed only in a limit's `low`, `high`, `nominal` and `characteristic`" in msg

    def test_param_elsewhere_in_sequence_limits_fails(self):
        msg = _fail(SequenceConfig, {"id": "s", "limits": {"v": {"unit": {"param": "p"}}}})
        assert "allowed only in a limit's" in msg

    def test_plain_limits_pass(self):
        _step(limits={"v": {"low": 1, "high": 2}})


class TestOldKeys:
    @pytest.mark.parametrize(
        ("old", "fix"),
        [
            ("gate", "a `prompt:` step"),
            ("expect", "`limit:`"),
            ("confirm", "a `prompt:` step"),
            ("aliases", "`roles:`"),
            ("runner", "`marks:`"),
        ],
    )
    def test_old_key_errors_with_replacement(self, old, fix):
        for model, data in (
            (TestStepConfig, STEP | {old: {}}),
            (SequenceConfig, {"id": "s", old: {}}),
        ):
            msg = _fail(model, data)
            assert f"`{old}` is no longer a key here" in msg
            assert f"use {fix}" in msg

    def test_unknown_key_is_forbidden(self):
        assert "extra" in _fail(TestStepConfig, STEP | {"loop": 3}).lower()

    def test_a_sequence_level_description_loads(self):
        assert SequenceConfig.model_validate({"id": "s", "description": "x"}).description == "x"


class TestFields:
    def test_every_step_field_accepts_its_shape(self):
        step = _step(
            limits={"v": {"low": 1, "high": 2}},
            params={"vin": 5},
            sweeps=[{"load": [1, 2]}],
            mocks=[{"target": "dmm.read", "return_value": 1}],
            retry={"max_retries": 2},
            prompts={"p": {"message": "go"}},
            characteristics=["vout"],
            connections=["vout_pin"],
            requires=["other"],
            on_fail="stop",
            roles={"dmm": "dmm2"},
            description="text",
            auto_answers={"p": True},
            marks=[{"flaky": 5}],
        )
        assert step.on_fail == "stop"

    def test_on_fail_values(self):
        assert "on_fail" in _fail(TestStepConfig, STEP | {"on_fail": "abort"})


def _seq(*steps: dict[str, Any]) -> SequenceConfig:
    return SequenceConfig.model_validate({"id": "s", "steps": list(steps)})


def _records_rail(verify):
    verify("v_rail", 3.3)


def _records_names(verify, name):
    verify(name, 3.3)


def _binds_its_own(verify):
    verify("v_rail", 3.3, characteristic="rail")


_RAIL = {
    "function": "dc_voltage",
    "direction": "output",
    "unit": "V",
    "net": "VOUT",
    "bands": [{"nominal": 3.3}],
}


def _bare_check(
    func: Any = _records_rail,
    *,
    step: dict[str, Any] | None = None,
    parts: int = 1,
    code: CodeLayers | None = None,
    profiled: dict[str, set[str]] | None = None,
    limit: dict[str, Any] | None = None,
    has: dict[str, Any] | None = None,
) -> list[StepWarning]:
    stated = {"limits": {"v_rail": limit or {"tolerance_pct": 3}}}
    warned: list[StepWarning] = []
    check_sequence(
        _seq(STEP | stated | (step or {})),
        Path("sequences/s.yaml"),
        lambda _: (func, code or CodeLayers()),
        parts=[PartDefinition(id="p", name="P", characteristics=has or {})] * parts,
        profiled_limits=profiled,
        warned=warned,
    )
    return [w for w in warned if "tolerance" in w.problem]


class TestBareTolerance:
    """A limit that states only a tolerance is warned about where the run would refuse it."""

    def test_warned_with_no_part_too(self):
        assert _bare_check(parts=0)

    def test_warned_with_the_message_of_the_run(self):
        [at_check] = _bare_check()
        part = SimpleNamespace(part=PartDefinition(id="p", name="P"))
        cfg = MeasurementLimitConfig(tolerance_pct=3)
        with pytest.raises(ConfigError) as in_a_run:
            resolve_limit_config(cfg, spec_ctx=part, params={}, name="v_rail")
        assert at_check.step == "rail"
        assert "`v_rail` states a tolerance but no `nominal`" in at_check.problem
        assert at_check.fix == in_a_run.value.fix

    @pytest.mark.parametrize(
        "case",
        [
            {"step": {"characteristics": ["rail"]}},
            {"code": CodeLayers(characteristics=["rail"])},
            {"code": CodeLayers(partial=True)},
            {"step": {"skip": True}},
            {"limit": {"nominal": 3.3, "tolerance_pct": 3}},
            {"limit": {"characteristic": "rail", "tolerance_pct": 3}, "has": {"rail": _RAIL}},
            {"profiled": {"rail": {"v_rail"}}},  # the profile's limit judges it
            {"func": _records_names},  # the test may never record v_rail
            {"func": _binds_its_own},
        ],
    )
    def test_quiet_where_the_run_may_not_refuse(self, case):
        assert not _bare_check(**case)


class TestStepKinds:
    def test_design_example_validates(self):
        seq = _seq(
            {"name": "lid", "prompt": "Close the lid"},
            {
                "name": "lux",
                "prompt": {
                    "message": "Read lux",
                    "prompt_type": "number",
                    "unit": "V",
                    "limit": {"low": 90, "high": 110},
                },
                "auto_answer": 100,
            },
        )
        lid, lux = seq.main
        assert isinstance(lid, PromptStep)
        assert lid.prompt.prompt_type == "confirm"
        assert lid.prompt.message == "Close the lid"
        assert isinstance(lux, PromptStep)
        assert lux.prompt.limit is not None
        assert lux.prompt.limit.unit == "V"
        assert lux.auto_answer == 100

    def test_each_key_picks_its_type(self):
        seq = _seq(
            STEP,
            {"name": "sub", "sequence": "other", "params": {"vin": 5}},
            {"name": "ask", "prompt": "go"},
        )
        assert [type(s) for s in seq.main] == [TestStepConfig, SequenceStepConfig, PromptStep]

    def test_call_step_keeps_only_what_the_callee_declares(self):
        seq = _seq(
            {
                "name": "sub",
                "sequence": "other",
                "params": {"vin": 5},
                "sweeps": [{"load": [1, 2]}],
                "requires": ["a"],
                "roles": {"dmm": "dmm_b"},
                "description": "d",
                "on_fail": "stop",
            }
        )
        assert isinstance(seq.main[0], SequenceStepConfig)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("limits", {"v": {"low": 1, "high": 2}}),
            ("retry", {"count": 2}),
            ("prompts", {}),
            ("mocks", []),
            ("characteristics", ["rail"]),
            ("connections", ["pin"]),
            ("marks", [{"slow": True}]),
            ("auto_answers", {"p": 1}),
        ],
    )
    def test_call_step_fields_that_reach_inside_the_callee_are_errors(self, field, value):
        msg = _fail(SequenceStepConfig, {"name": "sub", "sequence": "other", field: value})
        assert f"a call step cannot set `{field}:`" in msg
        assert "called sequence" in msg

    @pytest.mark.parametrize(
        "step",
        [{"name": "x"}, {"name": "x", "test": "t.py::t", "prompt": "go"}],
    )
    def test_none_or_two_keys_error_naming_the_step(self, step):
        msg = _fail(SequenceConfig, {"id": "s", "steps": [step]})
        assert "step 'x'" in msg
        assert "`test:`" in msg and "`sequence:`" in msg and "`prompt:`" in msg

    def test_prompt_step_accepts_exactly_its_keys(self):
        _seq(
            {
                "name": "p",
                "prompt": "go",
                "params": {"a": 1},
                "sweeps": [{"b": [1, 2]}],
                "requires": ["q"],
                "on_fail": "stop",
                "description": "d",
                "auto_answer": True,
            }
        )
        assert (
            "extra"
            in _fail(
                SequenceConfig, {"id": "s", "steps": [{"name": "p", "prompt": "go", "limits": {}}]}
            ).lower()
        )

    def test_a_dumped_sequence_loads_back(self):
        seq = _seq(STEP, {"name": "sub", "sequence": "o"}, {"name": "ask", "prompt": "go"})
        again = SequenceConfig.model_validate({"id": "s"} | seq.model_dump(exclude_defaults=True))
        assert [type(s) for s in again.main] == [TestStepConfig, SequenceStepConfig, PromptStep]
        assert list(seq.main[0].model_dump(exclude_defaults=True)) == ["name", "test"]


class TestPromptShape:
    @pytest.mark.parametrize("word", ["off", "on", "yes", "no"])
    def test_an_unquoted_word_in_choices_says_to_quote_it(self, tmp_path, word):
        path = tmp_path / "s.yaml"
        path.write_text(
            "steps:\n  - name: led\n    test: t.py::t\n    prompts:\n      led:\n"
            f"        message: Colour?\n        prompt_type: choice\n"
            f"        choices: [green, amber, {word}]\n"
        )
        with pytest.raises(ConfigError) as exc:
            load_sequence(path)
        read_as = "true" if word in ("on", "yes") else "false"
        assert exc.value.field == "steps.led.prompts.led.choices.2"
        assert exc.value.problem == f"YAML reads this word as {read_as}, not as text"
        assert "in quotes" in str(exc.value.fix)

    def test_input_errors_with_text(self):
        msg = _fail(PromptConfig, {"message": "m", "prompt_type": "input"})
        assert "`input` is no longer a prompt type" in msg
        assert "use `text`" in msg

    @pytest.mark.parametrize("kind", ["confirm", "choice", "text", "number"])
    def test_prompt_types(self, kind):
        prompt = PromptConfig.model_validate(
            {"message": "m", "prompt_type": kind, "choices": ["a", "b"]}
        )
        assert prompt.prompt_type == kind

    def test_a_choice_prompt_needs_choices(self):
        assert "nothing to choose from" in _fail(
            PromptConfig, {"message": "m", "prompt_type": "choice"}
        )

    def test_one_line_string_is_a_confirm_prompt(self):
        prompt = PromptConfig.model_validate("Close the lid")
        assert (prompt.message, prompt.prompt_type) == ("Close the lid", "confirm")

    def test_limit_unit_defaults_to_the_prompts(self):
        prompt = PromptConfig.model_validate(
            {"message": "m", "prompt_type": "number", "unit": "V", "limit": {"low": 1, "high": 2}}
        )
        assert prompt.limit is not None
        assert prompt.limit.unit == "V"
        own = PromptConfig.model_validate(
            {
                "message": "m",
                "prompt_type": "number",
                "unit": "V",
                "limit": {"low": 1, "high": 2, "unit": "mV"},
            }
        )
        assert own.limit is not None
        assert own.limit.unit == "mV"

    def test_limit_is_one_limits_entry(self):
        prompt = PromptConfig.model_validate(
            {
                "message": "m",
                "prompt_type": "number",
                "unit": "V",
                "limit": {
                    "nominal": 100,
                    "tolerance_pct": 10,
                    "bands": [
                        {"when": {"temperature": {"high": 30}}, "nominal": 100, "tolerance_pct": 5}
                    ],
                },
            }
        )
        assert isinstance(prompt.limit, MeasurementLimitConfig)
        assert prompt.limit.tolerance_pct == 10
        assert prompt.limit.unit == "V"
        assert len(prompt.limit.bands) == 1

    def test_limit_resolves_through_the_one_resolver(self):
        prompt = PromptConfig.model_validate(
            {
                "message": "m",
                "prompt_type": "number",
                "unit": "V",
                "limit": {"nominal": 100, "tolerance_pct": 10},
            }
        )
        assert prompt.limit is not None
        resolved = resolve_limit_config(prompt.limit, spec_ctx=None, params={})
        assert resolved is not None
        assert (resolved.low, resolved.high, resolved.unit) == (90.0, 110.0, "V")
        text = PromptConfig.model_validate(
            {
                "message": "m",
                "prompt_type": "choice",
                "choices": ["red", "green"],
                "limit": {"nominal": "green"},
            }
        )
        assert text.limit is not None
        judged = resolve_limit_config(text.limit, spec_ctx=None, params={})
        assert judged is not None
        assert (judged.nominal, judged.comparator) == ("green", Comparator.EQ)

    def test_text_nominal_with_a_window_errors(self):
        msg = _fail(
            PromptConfig,
            {
                "message": "m",
                "prompt_type": "text",
                "limit": {"nominal": "ok", "tolerance_pct": 5},
            },
        )
        assert "text nominal" in msg

    def test_text_limit_uses_eq_with_a_choice(self):
        prompt = PromptConfig.model_validate(
            {
                "message": "m",
                "prompt_type": "choice",
                "choices": ["red", "green"],
                "limit": {"nominal": "green", "comparator": "EQ"},
            }
        )
        assert prompt.limit is not None
        assert prompt.limit.nominal == "green"

    def test_text_nominal_needs_eq_or_ne(self):
        msg = _fail(Limit, {"nominal": "green", "unit": "", "comparator": "GELE"})
        assert "cannot be compared with GELE" in msg
        assert Limit(nominal="green", unit="", comparator=Comparator.NE).nominal == "green"

    def test_numeric_nominal_still_a_float(self):
        assert Limit(nominal=5, unit="V").nominal == 5.0

    def test_text_nominal_must_be_a_choice(self):
        msg = _fail(
            PromptConfig,
            {
                "message": "m",
                "prompt_type": "choice",
                "choices": ["red", "green"],
                "limit": {"nominal": "blue", "comparator": "EQ"},
            },
        )
        assert "`blue` is not one of the prompt's choices" in msg

    def test_text_nominal_on_a_number_prompt_errors(self):
        msg = _fail(
            PromptConfig,
            {
                "message": "m",
                "prompt_type": "number",
                "limit": {"nominal": "x", "comparator": "EQ"},
            },
        )
        assert "only judges a choice or text prompt" in msg


class TestPromptLoadErrors:
    def test_limit_in_prompts_and_limits_errors(self):
        data = {
            "prompts": {"lux": {"message": "m", "prompt_type": "number", "limit": {"low": 1}}},
            "limits": {"lux": {"low": 1, "high": 2}},
        }
        msg = _fail(TestStepConfig, STEP | data)
        assert "`lux` has a `limit:` in `prompts:` and an entry in `limits:`" in msg
        assert "`lux` has a `limit:`" in _fail(SequenceConfig, {"id": "s"} | data)

    def test_prompt_limit_without_a_limits_entry_passes(self):
        _step(prompts={"lux": {"message": "m", "prompt_type": "number", "limit": {"low": 1}}})

    def test_unknown_placeholder_errors(self):
        msg = _fail(
            SequenceConfig,
            {
                "id": "s",
                "steps": [{"name": "p", "prompt": "Set {temp}C", "params": {"vin": 1}}],
            },
        )
        assert "`{temp}` in the message is not a param of this step" in msg

    def test_placeholders_from_params_and_sweeps_pass(self):
        _seq(
            {
                "name": "p",
                "prompt": "Set {temp}C at {vin}V {{literal}}",
                "params": {"vin": 1},
                "sweeps": [{"temp": [25, 85]}],
            }
        )

    def test_stand_in_must_be_a_choice(self):
        step = {
            "name": "p",
            "prompt": {"message": "m", "prompt_type": "choice", "choices": ["a", "b"]},
        }
        msg = _fail(SequenceConfig, {"id": "s", "steps": [step | {"auto_answer": "c"}]})
        assert "auto answer 'c' is not one of the prompt's choices" in msg
        _seq(step | {"auto_answer": "b"})
        _seq(step | {"auto_answer": {"param": "pick"}})


class TestAutoAnswerLoadErrors:
    def _effective(self, step_extra: dict[str, Any], sequence_extra: dict[str, Any] | None = None):
        seq = SequenceConfig.model_validate(
            {"id": "s", **(sequence_extra or {}), "steps": [STEP | step_extra]}
        )
        step = seq.main[0]
        assert isinstance(step, TestStepConfig)
        return effective_step(seq, step)

    def test_key_naming_no_prompt_errors(self):
        with pytest.raises(ValueError) as exc:
            self._effective({"prompts": {"a": "go"}, "auto_answers": {"b": True}})
        assert "names `b`, which is no prompt of it" in str(exc.value)
        assert "name one of the step's prompts: a" in str(exc.value)

    def test_key_naming_a_sequence_prompt_passes(self):
        self._effective({"auto_answers": {"a": True}}, {"prompts": {"a": "go"}})

    def test_choice_stand_in_must_be_a_choice(self):
        prompt = {"message": "m", "prompt_type": "choice", "choices": ["a", "b"]}
        with pytest.raises(ValueError) as exc:
            self._effective({"prompts": {"p": prompt}, "auto_answers": {"p": "z"}})
        assert "'z' is not one of the prompt's choices" in str(exc.value)
        self._effective({"prompts": {"p": prompt}, "auto_answers": {"p": "a"}})


class TestStepErrorsAreNeutralAndHaveAFix:
    """P1: every load error names file, field, problem and fix; the field has no step-kind tag."""

    @staticmethod
    def _error(*steps: dict[str, Any]) -> ConfigError:
        with pytest.raises(ValidationError) as exc:
            SequenceConfig.model_validate({"id": "s", "steps": list(steps)})
        return config_error_from_validation(exc.value, Path("sequences/s.yaml"))

    def test_an_extra_key_on_a_prompt_step(self):
        error = self._error({"name": "p", "prompt": "ok", "limits": {"v": {"low": 1}}})
        assert error.field == "steps.p.limits"
        assert error.fix
        assert "Fix:" in str(error)

    def test_a_step_name_with_a_slash(self):
        error = self._error({"name": "a/b", "test": "t.py::t"})
        assert error.field == "steps.a/b.name"
        assert error.fix
        assert "Fix:" in str(error)
