"""The test number of a reading in an STDF file (Y304). Used for nothing else.

The formula has to give the same number in every later version: the first 32 bits,
big-endian and unsigned, of the SHA-256 of the canonical JSON (RFC 8785) of
`[step path, reading, pin or null, {sweep name: value}]`. It shares no code with
display names, saved keys or number formatting, so that a change there can't reach
it. If TesterKit later names or nests steps in another way, keep the old form here.
"""

from __future__ import annotations

import hashlib
import json
import math
from decimal import Decimal
from typing import Any


def stdf_test_number(step_path: str, reading: str, pin: str | None, sweeps: dict[str, Any]) -> int:
    """The number of *reading* of step *step_path* at *pin* under the values of *sweeps*.

    Raises ValueError for a value that canonical JSON has no form for, such as NaN.
    """
    text = _canonical_json([step_path, reading, pin, sweeps])
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:4], "big")


def _canonical_json(value: Any) -> str:
    """*value* as RFC 8785 writes it: no spaces, names sorted by their UTF-16 code units."""
    if value is None or isinstance(value, (bool, str)):
        # json escapes a string as ECMAScript's JSON.stringify does, which RFC 8785 asks for.
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (int, float)):
        return _number(value)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_canonical_json(item) for item in value) + "]"
    if isinstance(value, dict):
        names = sorted(value, key=lambda name: name.encode("utf-16-be"))
        return (
            "{" + ",".join(f"{_canonical_json(n)}:{_canonical_json(value[n])}" for n in names) + "}"
        )
    raise ValueError(f"a {type(value).__name__} has no form in canonical JSON")


def _number(value: int | float) -> str:
    """A number as ECMAScript writes it. RFC 8785 takes every number as a 64-bit float."""
    try:
        number = float(value)
    except OverflowError:
        raise ValueError("a number this large has no form in canonical JSON") from None
    if not math.isfinite(number):
        raise ValueError(f"{number} has no form in canonical JSON")
    if number == 0:
        return "0"  # also -0
    # repr gives the shortest digits that read back as the same float.
    sign, digit_tuple, exponent = Decimal(float.__repr__(abs(number))).as_tuple()
    assert isinstance(exponent, int)  # finite
    all_digits = "".join(map(str, digit_tuple))
    digits = all_digits.rstrip("0")
    point = len(all_digits) + exponent  # digits before the decimal point
    if len(digits) <= point <= 21:
        text = digits + "0" * (point - len(digits))
    elif 0 < point <= 21:
        text = f"{digits[:point]}.{digits[point:]}"
    elif -6 < point <= 0:
        text = "0." + "0" * -point + digits
    else:
        mantissa = digits if len(digits) == 1 else f"{digits[0]}.{digits[1:]}"
        text = f"{mantissa}e{point - 1:+d}"
    return f"-{text}" if number < 0 else text
