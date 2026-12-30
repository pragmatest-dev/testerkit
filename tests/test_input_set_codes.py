"""An input set keeps the code that 0.7.4 gave it, though its fields have new names."""

from __future__ import annotations

import duckdb
import pytest

from testerkit.data.read_models import input_set_code_expr, input_set_text_expr

_EMPTY = {
    "uut_pin": None,
    "value_int": None,
    "value_float": None,
    "value_bool": None,
    "value_str": None,
    "value_datetime": None,
    "value_json": None,
    "unit": None,
}

_TYPES = {
    "value_int": "BIGINT",
    "value_float": "DOUBLE",
    "value_bool": "BOOLEAN",
    "value_datetime": "TIMESTAMPTZ",
}


def _entry(name: str, value_type: str, **values: object) -> tuple[str, list[object]]:
    fields = {"name": name, "value_type": value_type, **_EMPTY, **values}
    pairs = ", ".join(f"'{k}': ?::{_TYPES.get(k, 'VARCHAR')}" for k in fields)
    return f"{{{pairs}}}", list(fields.values())


# The codes are what the code of 0.7.4 returned for these readings under its own names.
@pytest.mark.parametrize(
    ("entries", "code"),
    [
        ([_entry("vin", "float", value_float=-0.0, unit="V", uut_pin="J1.1")], "b8c2cab21bdda01c"),
        (
            [
                _entry("cycles", "int", value_int=3),
                _entry("on", "bool", value_bool=True),
                _entry("mode", "str", value_str='a "value_float": "value_type":"float" name'),
                _entry("at", "datetime", value_datetime="2026-01-02 03:04:05.000006+00"),
            ],
            "06b8394398f8c9b0",
        ),
        (
            [
                _entry("steps", "list[float]", value_json="[1.0, 2.0]"),
                _entry("cfg", "dict", value_json='{"value_double": 1}'),
                _entry("wave", "uri", value_str="channel://scope"),
            ],
            "f2dfc6d817e3f4a5",
        ),
    ],
)
def test_the_code_is_the_one_of_0_7_4(entries: list[tuple[str, list[object]]], code: str) -> None:
    inputs = "[" + ", ".join(sql for sql, _ in entries) + "]"
    parameters = [value for _, values in entries for value in values]
    sql = (
        f"SELECT {input_set_code_expr('text')} FROM (SELECT {input_set_text_expr(inputs)} AS text)"
    )

    assert duckdb.execute(sql, parameters).fetchone() == (code,)
