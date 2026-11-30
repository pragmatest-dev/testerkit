"""YAML sweep-value generators with named arguments: ``linear``, ``logarithmic``, ``repeat``.

Arithmetic runs in :class:`~decimal.Decimal` from the typed values (``Decimal(str(value))``),
so there is no float drift. Results come back as ``float``, or ``int`` when every input is
an ``int`` and every value is integral. Not exported from ``testerkit``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from decimal import Decimal
from fractions import Fraction
from math import ceil, floor
from typing import Any

from testerkit.config_errors import ConfigError

__all__ = [
    "GENERATORS",
    "GENERATOR_ARGUMENTS",
    "OLD_GENERATOR_FIXES",
    "RANGE_STRING_FIX",
    "RANGE_STRING_PROBLEM",
    "check_call",
    "generate",
    "is_range_string",
]

RANGE_STRING_PROBLEM = "range strings were removed"
RANGE_STRING_FIX = "use {linear: {start, stop, step}} or a list"

# An old expander name and the replacement its error points to.
OLD_GENERATOR_FIXES: dict[str, str] = {
    "linspace": "{linear: {start, stop, count}}",
    "arange": "{linear: {start, stop, step}}",
    "range": "{linear: {start, stop, step}}",
    "logspace": "{logarithmic: {start, stop, count}}",
    "geomspace": "{logarithmic: {start, stop, count}}",
}

_MAX_STEP_SUGGESTION_COUNT = 1000


def is_range_string(value: Any) -> bool:
    """True for the removed ``"start:stop"`` / ``"start:stop:step"`` text form of a range."""
    if not isinstance(value, str):
        return False
    parts = value.split(":")
    if len(parts) not in (2, 3):
        return False
    try:
        for part in parts:
            float(part)
    except ValueError:
        return False
    return True


def _number(name: str, key: str, value: Any) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(problem=f"{name} {key} must be a number; got {value!r}")
    return Decimal(str(value))


def _count(name: str, value: Any, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(problem=f"{name} count must be a whole number; got {value!r}")
    if value < minimum:
        raise ConfigError(problem=f"{name} count must be at least {minimum}; got {value}")
    return value


def _show(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _check_keys(name: str, args: Mapping[str, Any], allowed: tuple[str, ...]) -> None:
    unknown = sorted(set(args) - set(allowed))
    if unknown:
        raise ConfigError(
            problem=(
                f"{name} has no argument {unknown[0]!r}; its arguments are {', '.join(allowed)}"
            )
        )


def _require(name: str, args: Mapping[str, Any], *keys: str) -> None:
    for key in keys:
        if key not in args:
            raise ConfigError(problem=f"{name} needs {key}")


def _as_numbers(values: list[Decimal], all_int: bool) -> list[float] | list[int]:
    if all_int and all(v == v.to_integral_value() for v in values):
        return [int(v) for v in values]
    return [float(v) for v in values]


def _terminating(value: Fraction) -> bool:
    """True when *value* has a finite decimal expansion (denominator is 2^a * 5^b)."""
    denominator = value.denominator
    for prime in (2, 5):
        while denominator % prime == 0:
            denominator //= prime
    return denominator == 1


def _suggest_step(span: Decimal, step: Decimal) -> str | None:
    """The nearest smaller step that divides *span* into whole intervals, if one is short."""
    ratio = Fraction(span) / Fraction(step)
    for intervals in range(ceil(ratio), ceil(ratio) + _MAX_STEP_SUGGESTION_COUNT):
        candidate = Fraction(span) / intervals
        if _terminating(candidate):
            return _show(Decimal(candidate.numerator) / Decimal(candidate.denominator))
    return None


GENERATOR_ARGUMENTS: dict[str, tuple[str, ...]] = {
    "linear": ("start", "stop", "step", "count"),
    "logarithmic": ("start", "stop", "count"),
    "repeat": ("value", "count"),
}


def linear(args: Mapping[str, Any]) -> list[float] | list[int]:
    """``{start, stop, step | count}``: both ends included, direction from start to stop."""
    _check_keys("linear", args, GENERATOR_ARGUMENTS["linear"])
    _require("linear", args, "start", "stop")
    if ("step" in args) == ("count" in args):
        raise ConfigError(problem="linear needs exactly one of step or count")
    start = _number("linear", "start", args["start"])
    stop = _number("linear", "stop", args["stop"])
    all_int = isinstance(args["start"], int) and isinstance(args["stop"], int)
    values: list[Decimal]
    if "count" in args:
        count = _count("linear", args["count"], 2)
        values = [start + (stop - start) * i / (count - 1) for i in range(count)]
        values[-1] = stop
        return _as_numbers(values, all_int)
    step = _number("linear", "step", args["step"])
    all_int = all_int and isinstance(args["step"], int)
    if step <= 0:
        raise ConfigError(problem=f"linear step must be a positive size; got {_show(step)}")
    span = abs(stop - start)
    whole = floor(span / step)
    if whole * step != span:
        last = start + (step * whole if stop >= start else -step * whole)
        fixes = []
        suggested = _suggest_step(span, step)
        if suggested is not None:
            fixes.append(f"step {suggested}")
        fixes.extend(["count", f"stop {_show(last)}"])
        raise ConfigError(
            problem=(
                f"linear step {_show(step)} does not land on stop {_show(stop)} "
                f"(last value {_show(last)})"
            ),
            fix=f"use {', or '.join(fixes)}",
        )
    sign = 1 if stop >= start else -1
    values = [start + sign * step * i for i in range(whole + 1)]
    return _as_numbers(values, all_int)


def logarithmic(args: Mapping[str, Any]) -> list[float]:
    """``{start, stop, count}``: real values (never exponents), both > 0, both ends included."""
    _check_keys("logarithmic", args, GENERATOR_ARGUMENTS["logarithmic"])
    _require("logarithmic", args, "start", "stop", "count")
    start = _number("logarithmic", "start", args["start"])
    stop = _number("logarithmic", "stop", args["stop"])
    count = _count("logarithmic", args["count"], 2)
    if start <= 0 or stop <= 0:
        raise ConfigError(problem="logarithmic start and stop must both be greater than 0")
    low, high = start.ln(), stop.ln()
    values = [(low + (high - low) * i / (count - 1)).exp() for i in range(count)]
    values[0], values[-1] = start, stop
    return [float(v) for v in values]


def repeat(args: Mapping[str, Any]) -> list[Any]:
    """``{value, count}``: *value* *count* times."""
    _check_keys("repeat", args, GENERATOR_ARGUMENTS["repeat"])
    _require("repeat", args, "value", "count")
    return [args["value"]] * _count("repeat", args["count"], 1)


GENERATORS: dict[str, Callable[[Mapping[str, Any]], list[Any]]] = {
    "linear": linear,
    "logarithmic": logarithmic,
    "repeat": repeat,
}


def _unknown_generator(name: str) -> None:
    if name not in GENERATORS:
        raise ConfigError(
            problem=f"unknown generator {name!r}; the generators are {', '.join(GENERATORS)}"
        )


def check_call(name: str, args: Mapping[str, Any]) -> None:
    """Check a generator's name and argument names (values may still be ``{param: name}``)."""
    if name in OLD_GENERATOR_FIXES:
        raise ConfigError(problem=f"'{name}' was removed", fix=f"use {OLD_GENERATOR_FIXES[name]}")
    _unknown_generator(name)
    _check_keys(name, args, GENERATOR_ARGUMENTS[name])


def generate(name: str, args: Mapping[str, Any]) -> list[Any]:
    """Expand generator *name* with named *args*; raises ``ConfigError`` on a bad call."""
    _unknown_generator(name)
    return GENERATORS[name](args)
