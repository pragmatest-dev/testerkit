"""Sequence file models: every validator has a passing and a failing case."""

from __future__ import annotations

from typing import Any

import pytest

from testerkit.models.sequence import SequenceConfig, SequenceStep
from testerkit.models.test_config import (
    GeneratorCall,
    ParamRef,
    SequenceSweepEntry,
    SweepEntry,
)

STEP = {"name": "rail", "test": "tests/test_rail.py::test_rail"}


def _step(**extra: Any) -> SequenceStep:
    return SequenceStep.model_validate(STEP | extra)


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
        sweep = seq.steps[0].sweeps[0].root["load"]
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
        assert "equal lengths" in _fail(SequenceSweepEntry, {"vin": [1, 2], "vout": [1]})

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
        assert "step name" in _fail(SequenceStep, STEP | {"name": name})

    def test_duplicate_names_fail(self):
        msg = _fail(SequenceConfig, {"id": "s", "steps": [STEP, STEP]})
        assert "used twice" in msg

    def test_distinct_names_pass(self):
        SequenceConfig.model_validate({"id": "s", "steps": [STEP, STEP | {"name": "rail_b"}]})

    def test_step_id_key_says_use_name(self):
        msg = _fail(SequenceStep, {"id": "rail", "test": "t.py::t"})
        assert "`id` is no longer a key here" in msg
        assert "use `name:`" in msg


class TestMarks:
    def test_plugin_marks_pass(self):
        assert _step(marks=[{"timeout": 600}]).marks == [{"timeout": 600}]

    def test_testerkit_mark_points_to_the_key(self):
        msg = _fail(SequenceStep, STEP | {"marks": [{"testerkit_limits": {}}]})
        assert "use the `limits:` key" in msg

    def test_parametrize_points_to_sweeps(self):
        msg = _fail(SequenceStep, STEP | {"marks": [{"parametrize": ["a", [1]]}]})
        assert "use `sweeps:`" in msg

    def test_entry_must_be_single_key(self):
        assert "single-key" in _fail(SequenceStep, STEP | {"marks": [{"a": 1, "b": 2}]})

    def test_sequence_level_marks_are_checked_too(self):
        msg = _fail(SequenceConfig, {"id": "s", "marks": [{"testerkit_retry": {}}]})
        assert "use the `retry:` key" in msg


class TestParamsAndSweeps:
    def test_same_name_in_both_on_a_step_fails(self):
        msg = _fail(SequenceStep, STEP | {"params": {"vin": 5}, "sweeps": [{"vin": [1, 2]}]})
        assert "vin is in both `params:` and `sweeps:`" in msg

    def test_different_names_pass(self):
        _step(params={"vin": 5}, sweeps=[{"load": [1, 2]}])

    def test_same_key_in_two_sweep_layers_fails_naming_step_and_key(self):
        msg = _fail(SequenceStep, STEP | {"sweeps": [{"vin": [1, 2]}, {"vin": [3, 4]}]})
        assert "step 'rail'" in msg
        assert "vin" in msg
        assert "more than one sweep layer" in msg

    def test_same_key_in_two_sequence_sweep_layers_fails(self):
        msg = _fail(
            SequenceConfig,
            {"id": "s", "params": {"vin": 5.0}, "sweeps": [{"vin": [1, 2]}, {"vin": [3, 4]}]},
        )
        assert "the sequence" in msg
        assert "vin" in msg
        assert "more than one sweep layer" in msg

    def test_distinct_keys_across_sweep_layers_pass(self):
        _step(sweeps=[{"vin": [1, 2]}, {"load": [3, 4]}])

    def test_sequence_level_sweep_of_a_declared_param_passes(self):
        SequenceConfig.model_validate(
            {"id": "s", "params": {"vin": 5.0}, "sweeps": [{"vin": [4.5, 5.0]}]}
        )


class TestParamInLimits:
    def test_param_in_step_limits_fails(self):
        msg = _fail(SequenceStep, STEP | {"limits": {"v": {"high": {"param": "vmax"}}}})
        assert "not allowed in limits" in msg

    def test_param_in_sequence_limits_fails(self):
        msg = _fail(SequenceConfig, {"id": "s", "limits": {"v": {"low": {"param": "p"}}}})
        assert "not allowed in limits" in msg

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
            (SequenceStep, STEP | {old: {}}),
            (SequenceConfig, {"id": "s", old: {}}),
        ):
            msg = _fail(model, data)
            assert f"`{old}` is no longer a key here" in msg
            assert f"use {fix}" in msg

    def test_unknown_key_is_forbidden(self):
        assert "extra" in _fail(SequenceStep, STEP | {"loop": 3}).lower()

    def test_no_sequence_level_description(self):
        assert "extra" in _fail(SequenceConfig, {"id": "s", "description": "x"}).lower()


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
            marks=[{"timeout": 5}],
        )
        assert step.on_fail == "stop"

    def test_on_fail_values(self):
        assert "on_fail" in _fail(SequenceStep, STEP | {"on_fail": "abort"})
