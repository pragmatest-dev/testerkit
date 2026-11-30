"""``linear``, ``logarithmic`` and ``repeat``: the YAML generators with named arguments."""

from __future__ import annotations

import pytest

from testerkit.config_errors import ConfigError
from testerkit.utils.generators import generate


def test_linear_step_includes_both_ends_without_float_drift() -> None:
    assert generate("linear", {"start": 0.0, "stop": 1.0, "step": 0.1}) == [
        0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0,
    ]  # fmt: skip


def test_linear_count_is_the_total_including_both_ends() -> None:
    assert generate("linear", {"start": 0, "stop": 1, "count": 5}) == [0.0, 0.25, 0.5, 0.75, 1.0]


def test_linear_integers_return_ints() -> None:
    values = generate("linear", {"start": 0, "stop": 10, "step": 5})
    assert values == [0, 5, 10]
    assert all(type(v) is int for v in values)


def test_linear_floats_return_floats_even_when_integral() -> None:
    values = generate("linear", {"start": 0.0, "stop": 10.0, "step": 5.0})
    assert values == [0.0, 5.0, 10.0]
    assert all(type(v) is float for v in values)


def test_linear_direction_comes_from_start_and_stop() -> None:
    assert generate("linear", {"start": 10, "stop": 0, "step": 5}) == [10, 5, 0]
    assert generate("linear", {"start": 1, "stop": 0, "count": 3}) == [1.0, 0.5, 0.0]


def test_linear_step_that_misses_stop_names_the_fixes() -> None:
    with pytest.raises(ValueError) as caught:
        generate("linear", {"start": 0, "stop": 1, "step": 0.3})
    assert str(caught.value) == (
        "linear step 0.3 does not land on stop 1 (last value 0.9)\n"
        "  Fix: use step 0.25, or count, or stop 0.9"
    )


def test_linear_needs_exactly_one_of_step_or_count() -> None:
    with pytest.raises(ValueError, match="exactly one of step or count"):
        generate("linear", {"start": 0, "stop": 1})
    with pytest.raises(ValueError, match="exactly one of step or count"):
        generate("linear", {"start": 0, "stop": 1, "step": 0.5, "count": 3})


def test_linear_step_must_be_a_positive_size() -> None:
    with pytest.raises(ValueError, match="positive size"):
        generate("linear", {"start": 0, "stop": 1, "step": -0.5})
    with pytest.raises(ValueError, match="positive size"):
        generate("linear", {"start": 0, "stop": 1, "step": 0})


def test_linear_count_is_at_least_two() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        generate("linear", {"start": 0, "stop": 1, "count": 1})


def test_logarithmic_uses_real_values_and_includes_both_ends() -> None:
    assert generate("logarithmic", {"start": 1, "stop": 1000, "count": 4}) == pytest.approx(
        [1.0, 10.0, 100.0, 1000.0]
    )
    values = generate("logarithmic", {"start": 10, "stop": 1e6, "count": 6})
    assert values[0] == 10.0
    assert values[-1] == 1e6
    assert values == pytest.approx([10.0, 100.0, 1e3, 1e4, 1e5, 1e6])


def test_logarithmic_needs_positive_ends() -> None:
    with pytest.raises(ValueError, match="greater than 0"):
        generate("logarithmic", {"start": 0, "stop": 10, "count": 3})
    with pytest.raises(ValueError, match="greater than 0"):
        generate("logarithmic", {"start": 1, "stop": -10, "count": 3})


def test_repeat_repeats_the_value() -> None:
    assert generate("repeat", {"value": 5.0, "count": 3}) == [5.0, 5.0, 5.0]
    assert generate("repeat", {"value": "DC", "count": 2}) == ["DC", "DC"]


def test_unknown_and_missing_arguments_are_named() -> None:
    with pytest.raises(ValueError, match="linear has no argument 'num'"):
        generate("linear", {"start": 0, "stop": 1, "num": 3})
    with pytest.raises(ValueError, match="repeat needs count"):
        generate("repeat", {"value": 1})


def test_a_non_number_argument_is_rejected() -> None:
    with pytest.raises(ValueError, match="start must be a number"):
        generate("linear", {"start": "0", "stop": 1, "count": 3})


def test_a_bad_generator_call_raises_a_config_error_with_problem_and_fix() -> None:
    with pytest.raises(ConfigError) as caught:
        generate("linear", {"start": 0, "stop": 1, "step": 0.3})
    assert caught.value.problem == "linear step 0.3 does not land on stop 1 (last value 0.9)"
    assert caught.value.fix == "use step 0.25, or count, or stop 0.9"
    with pytest.raises(ConfigError) as caught:
        generate("linear", {"start": 0, "stop": 1})
    assert caught.value.fix is None
