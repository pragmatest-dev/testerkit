"""Profile shape: the flat keys, the retired keys and their homes, and ``profiles/`` discovery."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution.profiles import ProfileError, resolve_active_profile
from testerkit.models.project import ProfileConfig, ProjectConfig
from testerkit.store import load_profile, load_project

pytest_plugins = ["pytester"]


def _write(tmp_path: Path, name: str, text: str) -> Path:
    (tmp_path / "profiles").mkdir(exist_ok=True)
    path = tmp_path / "profiles" / f"{name}.yaml"
    path.write_text(text)
    return path


class TestProfileShape:
    def test_every_flat_key_validates(self) -> None:
        profile = ProfileConfig.model_validate(
            {
                "description": "d",
                "test_phase": "production",
                "sequence": "buck",
                "params": {"vin": 12},
                "roles": {"supply": "psu1"},
                "steps": {"lid": {"skip": True}, "rail": {"limits": {"v": None}}},
                "fixture": "f",
                "stations": ["bench"],
                "mock_instruments": True,
                "use_auto_answers": False,
                "on_fail": "stop",
            }
        )
        assert profile.steps["lid"].skip is True
        assert profile.steps["rail"].limits == {"v": None}

    @pytest.mark.parametrize(
        ("key", "home"),
        [
            ("facets: {test_phase: x}", "test_phase"),
            ("extends: base", "put the shared part in the sequence"),
            ("phase: production", "test_phase"),
            ("tests: {a: {}}", "steps:"),
            ("sequences: [a]", "sequence:"),
            ("station_type: x", "stations:"),
            ("verify_requires_limit: false", "phases.<phase>.verify_limit_configured"),
            ("runner: {markers: []}", "pytest.ini"),
            ("markexpr: slow", "-m"),
            ("keyword: slow", "-k"),
            ("addopts: -x", "pytest.ini"),
            ("timeout: 5", "timeout_seconds"),
        ],
    )
    def test_retired_key_errors_with_its_home(self, tmp_path: Path, key: str, home: str) -> None:
        path = _write(tmp_path, "p", key + "\n")
        with pytest.raises(ConfigError, match="no longer a profile key") as exc:
            load_profile(path)
        assert home in str(exc.value)

    def test_params_without_sequence_is_a_load_error(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "p", "params: {vin: 5}\n")
        with pytest.raises(ConfigError, match="names none"):
            load_profile(path)

    def test_roles_without_sequence_is_a_load_error(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "p", "roles: {a: b}\n")
        with pytest.raises(ConfigError, match="names none"):
            load_profile(path)

    def test_steps_without_sequence_is_allowed(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "p", "steps:\n  test_rail:\n    retry: {max_retries: 1}\n")
        assert "test_rail" in load_profile(path).steps

    def test_a_step_entry_cannot_retarget_a_step(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "p", "sequence: s\nsteps:\n  a:\n    test: x.py::t\n")
        with pytest.raises(ConfigError, match="cannot change a step's `test:`"):
            load_profile(path)

    def test_unknown_key_is_rejected(self, tmp_path: Path) -> None:
        path = _write(tmp_path, "p", "limits: {a: {low: 1}}\n")
        with pytest.raises(ConfigError):
            load_profile(path)


class TestProfilesDirLoader:
    def test_discovers_yaml_files_keyed_by_stem(self, tmp_path: Path) -> None:
        (tmp_path / "testerkit.yaml").write_text("name: p\n")
        _write(tmp_path, "production", "test_phase: production\n")
        _write(tmp_path, "characterization", "test_phase: characterization\n")
        project = load_project(tmp_path / "testerkit.yaml")
        assert set(project.profiles) == {"production", "characterization"}
        assert project.profiles["production"].test_phase == "production"

    def test_inline_profiles_in_testerkit_yaml_is_a_load_error(self, tmp_path: Path) -> None:
        (tmp_path / "testerkit.yaml").write_text(
            "name: p\nprofiles:\n  inline:\n    test_phase: validation\n"
        )
        with pytest.raises(ConfigError, match=r"profiles/<name>\.yaml"):
            load_project(tmp_path / "testerkit.yaml")

    def test_top_level_runner_in_testerkit_yaml_is_a_load_error(self, tmp_path: Path) -> None:
        (tmp_path / "testerkit.yaml").write_text("name: p\nrunner: {markers: []}\n")
        with pytest.raises(ConfigError, match="pytest.ini"):
            load_project(tmp_path / "testerkit.yaml")

    def test_no_profiles_dir_is_fine(self, tmp_path: Path) -> None:
        (tmp_path / "testerkit.yaml").write_text("name: p\n")
        assert load_project(tmp_path / "testerkit.yaml").profiles == {}

    def test_empty_profiles_dir_is_fine(self, tmp_path: Path) -> None:
        (tmp_path / "testerkit.yaml").write_text("name: p\n")
        (tmp_path / "profiles").mkdir()
        assert load_project(tmp_path / "testerkit.yaml").profiles == {}

    def test_a_broken_profile_file_fails_the_project_load(self, tmp_path: Path) -> None:
        (tmp_path / "testerkit.yaml").write_text("name: p\n")
        _write(tmp_path, "bad", "extends: base\n")
        with pytest.raises(ConfigError, match="extends"):
            load_project(tmp_path / "testerkit.yaml")


class TestResolveActiveProfile:
    def _project(self) -> ProjectConfig:
        return ProjectConfig(name="p", profiles={"prod": ProfileConfig(test_phase="production")})

    def test_name_selects(self) -> None:
        name, profile = resolve_active_profile("prod", self._project())
        assert name == "prod"
        assert profile is not None
        assert profile.test_phase == "production"

    def test_no_name_selects_nothing(self) -> None:
        assert resolve_active_profile(None, self._project()) == (None, None)

    def test_unknown_name_lists_the_known_profiles(self) -> None:
        with pytest.raises(ProfileError, match="known profiles: prod"):
            resolve_active_profile("nope", self._project())
