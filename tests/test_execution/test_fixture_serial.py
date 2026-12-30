"""Fixture copies (L6-6): `--fixture-serial-number`, the asset over the definition, run columns."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution.metadata import build_run_metadata
from testerkit.execution.run_scope import RunScope
from testerkit.pytest_plugin.helpers import load_chosen_fixture, select_fixture_copy

_FIXTURE = (
    "name: Jig\n"
    "manufacturer: Acme\n"
    "model: Jig-3\n"
    "uut_resource_name: COM1\n"
    "sites:\n"
    "  - name: left\n"
    "  - name: right\n"
    "    uut_resource_name: COM2\n"
)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("TESTERKIT_FIXTURE_SERIAL_NUMBER", raising=False)
    return tmp_path


def _config(root: Path, **options: str) -> SimpleNamespace:
    return SimpleNamespace(
        stash=pytest.Stash(),
        getoption=lambda name, default=None: options.get(
            name.lstrip("-").replace("-", "_"), default
        ),
        rootpath=root,
        invocation_params=SimpleNamespace(dir=root),
    )


def _write(root: Path, folder: str, name: str, text: str) -> Path:
    path = root / folder / f"{name}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _asset(root: Path, name: str, serial: str, *, fixture: str = "jig", extra: str = "") -> Path:
    return _write(root, "assets", name, f"fixture: {fixture}\nserial_number: {serial!r}\n{extra}")


def test_the_asset_overrides_the_uut_resource_and_per_site_values(project):
    _write(project, "fixtures", "jig", _FIXTURE)
    _asset(
        project,
        "jig_07",
        "07",
        extra="uut_resource_name: COM7\nsites:\n  right:\n    uut_resource_name: COM8\n",
    )

    fixture = load_chosen_fixture(
        _config(project, fixture_definition="jig", fixture_serial_number="07")
    )

    assert fixture is not None
    assert fixture.uut_resource_name == "COM7"
    assert fixture.site_uut_resource_name(0) == "COM7"
    assert fixture.site_uut_resource_name(1) == "COM8"


def test_an_asset_naming_an_unknown_site_is_an_error(project):
    _write(project, "fixtures", "jig", _FIXTURE)
    _asset(project, "jig_07", "07", extra="sites:\n  middle:\n    uut_resource_name: X\n")

    with pytest.raises(ConfigError, match="middle"):
        load_chosen_fixture(_config(project, fixture_definition="jig", fixture_serial_number="07"))


def test_a_serial_from_the_environment_is_used_when_no_flag(project, monkeypatch):
    _write(project, "fixtures", "jig", _FIXTURE)
    _asset(project, "jig_07", "07")
    monkeypatch.setenv("TESTERKIT_FIXTURE_SERIAL_NUMBER", "07")

    config = _config(project, fixture_definition="jig")

    assert select_fixture_copy(config).asset is not None
    assert select_fixture_copy(config).serial_number == "07"


def test_a_serial_of_a_fixture_it_builds_on_is_accepted(project):
    _write(project, "fixtures", "family", "name: Family\n")
    _write(project, "fixtures", "jig", "name: Jig\nbase: family\n")
    _asset(project, "family_01", "01", fixture="family")

    copy = select_fixture_copy(
        _config(project, fixture_definition="jig", fixture_serial_number="01")
    )

    assert copy.asset is not None and copy.asset.fixture == "family"


def test_a_serial_of_another_definition_is_an_error_naming_both(project):
    _write(project, "fixtures", "jig", _FIXTURE)
    _write(project, "fixtures", "other", "name: Other\n")
    _asset(project, "other_09", "09", fixture="other")

    with pytest.raises(ConfigError, match=r"other_09.*fixture other.*not to fixture 'jig'"):
        select_fixture_copy(_config(project, fixture_definition="jig", fixture_serial_number="09"))


def test_an_unknown_serial_is_a_new_copy_and_is_recorded(project):
    _write(project, "fixtures", "jig", _FIXTURE)

    copy = select_fixture_copy(
        _config(project, fixture_definition="jig", fixture_serial_number="NEW")
    )

    assert copy.asset is None
    assert copy.serial_number == "NEW"


def test_no_serial_means_no_copy(project):
    _write(project, "fixtures", "jig", _FIXTURE)

    copy = select_fixture_copy(_config(project, fixture_definition="jig"))

    assert (copy.asset, copy.serial_number) == (None, None)


def test_a_serial_is_ignored_when_no_fixture_is_chosen(project):
    copy = select_fixture_copy(_config(project, fixture_serial_number="NEW"))

    assert (copy.asset, copy.serial_number) == (None, None)


def test_run_metadata_carries_the_fixture_serial_make_and_model(project):
    _write(project, "fixtures", "jig", _FIXTURE)
    config = _config(project, fixture_definition="jig", fixture_serial_number="NEW")
    fixture = load_chosen_fixture(config)

    meta = build_run_metadata(
        uut_serial="U1",
        fixture_config=fixture,
        fixture_serial=select_fixture_copy(config).serial_number,
        project_dir=project,
    )

    assert meta["fixture_serial_number"] == "NEW"
    assert meta["fixture_manufacturer"] == "Acme"
    assert meta["fixture_model"] == "Jig-3"
    keys = ("fixture_serial_number", "fixture_manufacturer", "fixture_model")
    scope = RunScope(uut_serial="U1", station_definition=None, **{k: meta[k] for k in keys})
    assert scope.test_run.fixture_serial_number == "NEW"
