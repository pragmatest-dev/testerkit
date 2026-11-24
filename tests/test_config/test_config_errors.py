"""ConfigError rendering, did_you_mean, and validate_yaml integration."""

from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError, ConfigWarning, did_you_mean
from testerkit.store import FILE_LOADERS
from testerkit.validation import validate_yaml


def test_render_all_parts():
    err = ConfigError(file=Path("a/b.yaml"), line=3, field="low", problem="bad", fix="do this")
    assert str(err) == "a/b.yaml:3: low: bad\n  Fix: do this"


def test_render_no_fix():
    err = ConfigError(file=Path("a.yaml"), line=3, field="low", problem="bad")
    assert str(err) == "a.yaml:3: low: bad"


def test_render_no_file():
    err = ConfigError(field="low", problem="bad", fix="x")
    assert str(err) == "low: bad\n  Fix: x"


def test_render_file_without_line_or_field():
    assert str(ConfigError(file=Path("a.yaml"), problem="bad")) == "a.yaml: bad"


def test_is_value_error():
    with pytest.raises(ValueError):
        raise ConfigError(problem="x")


def test_config_warning_is_user_warning():
    assert issubclass(ConfigWarning, UserWarning)


def test_did_you_mean():
    assert did_you_mean("hgih", ["low", "high"]) == "high"
    assert did_you_mean("zzzzzz", ["low", "high"]) is None


def test_validate_yaml_returns_rendered_text(tmp_path, monkeypatch):
    path = tmp_path / "p.yaml"
    path.write_text("id: p\n")

    def boom(_path):
        raise ConfigError(file=path, line=1, field="id", problem="bad", fix="fix it")

    monkeypatch.setitem(FILE_LOADERS, "part", boom)
    errors = validate_yaml(path, file_type="part")
    assert errors == [f"{path}:1: id: bad\n  Fix: fix it"]
