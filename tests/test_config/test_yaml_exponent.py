"""A number written with an exponent is a number; in quotes it is text."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.execution.sidecar import resolve_limit_config
from testerkit.models.test_config import MeasurementLimitConfig
from testerkit.store import dump_yaml, format_file_inplace, read_yaml


@pytest.mark.parametrize(
    ("written", "number"),
    [("1e6", 1e6), ("2.5e1", 25.0), ("1.0e+6", 1e6), ("-3E-2", -0.03), (".5e3", 500.0)],
)
def test_exponent_is_a_number(tmp_path: Path, written: str, number: float) -> None:
    path = tmp_path / "a.yaml"
    path.write_text(f"plain: {written}\nquoted: '{written}'\nlisted: [{written}]\n")
    assert read_yaml(path) == {"plain": number, "quoted": written, "listed": [number]}


@pytest.mark.parametrize("text", ["1e", "e6", "1e6x", "1_e6", "R1e6"])
def test_other_text_stays_text(tmp_path: Path, text: str) -> None:
    path = tmp_path / "a.yaml"
    path.write_text(f"v: {text}\n")
    assert read_yaml(path) == {"v": text}


@pytest.mark.parametrize(
    "when", ["1e6", "[2e3, 1e6]", "{value: 1e6}", "{values: [1e6]}", "{low: 1e5, high: 1e7}"]
)
def test_exponent_condition_picks_its_band(tmp_path: Path, when: str) -> None:
    path = tmp_path / "a.yaml"
    path.write_text(f"low: 0\nhigh: 100\nbands:\n  - {{when: {{frequency: {when}}}, high: 11}}\n")
    cfg = MeasurementLimitConfig.model_validate(read_yaml(path))
    limit = resolve_limit_config(cfg, spec_ctx=None, params={"frequency": 1000000})
    assert limit is not None and limit.high == 11


def test_text_condition_still_matches_text(tmp_path: Path) -> None:
    path = tmp_path / "a.yaml"
    path.write_text("high: 100\nbands:\n  - {when: {code: '1e6'}, high: 11}\n")
    cfg = MeasurementLimitConfig.model_validate(read_yaml(path))
    limit = resolve_limit_config(cfg, spec_ctx=None, params={"code": "1e6"})
    assert limit is not None and limit.high == 11


def test_written_files_read_back(tmp_path: Path) -> None:
    """Text that looks like such a number is written in quotes, a number as a number."""
    data = {"text": "1e6", "number": 1e22, "small": 5e-06}
    path = tmp_path / "a.yaml"
    path.write_text(dump_yaml(data))
    assert read_yaml(path) == data
    format_file_inplace(path)
    assert read_yaml(path) == data
