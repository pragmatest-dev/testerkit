"""Phase policy: built-in defaults, written lists, unknown entries and the start banner."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution.phase_policy import (
    banner_lines,
    built_in_requirements,
    left_out,
    requirement_in_force,
    requirements_for,
)
from testerkit.models.project import ProjectConfig
from testerkit.store import load_project
from tests.test_execution.inner_run import run_pytest

pytest_plugins = ["pytester"]


def _project(tmp_path: Path, text: str) -> tuple[ProjectConfig, Path]:
    path = tmp_path / "testerkit.yaml"
    path.write_text(text)
    return load_project(path), path


def _names(phase: str, project: ProjectConfig, path: Path | None = None) -> list[str]:
    return [r.name for r in requirements_for(phase, project, path)]


class TestBuiltInDefaults:
    def test_development(self) -> None:
        assert _names("development", ProjectConfig(name="p")) == ["verify_limit_configured"]

    def test_characterization_is_like_any_other_name(self) -> None:
        assert _names("characterization", ProjectConfig(name="p")) == _names(
            "eol", ProjectConfig(name="p")
        )

    @pytest.mark.parametrize("phase", ["validation", "production", "burn_in", "characterization"])
    def test_any_other_name(self, phase: str) -> None:
        assert _names(phase, ProjectConfig(name="p")) == [
            "unit_serial_recorded",
            "verify_limit_configured",
            "required_inputs_recorded",
        ]

    def test_bands_covered_is_in_no_built_in_list(self) -> None:
        for phase in ("development", "production", "characterization", "eol"):
            assert "bands_covered" not in built_in_requirements(phase)

    def test_built_in_requirement_says_built_in(self) -> None:
        (first, *_) = requirements_for("production", ProjectConfig(name="p"))
        assert first.line is None
        assert first.source == "built in"


class TestWrittenList:
    def test_replaces_the_built_in_list_for_that_phase_only(self, tmp_path: Path) -> None:
        project, path = _project(
            tmp_path, "name: p\nphases:\n  production:\n    require: [instruments_in_calibration]\n"
        )
        assert _names("production", project, path) == ["instruments_in_calibration"]
        assert _names("development", project, path) == ["verify_limit_configured"]
        assert _names("validation", project, path) == built_in_requirements("validation")

    def test_empty_list_requires_nothing(self, tmp_path: Path) -> None:
        project, path = _project(tmp_path, "name: p\nphases:\n  production:\n    require: []\n")
        assert _names("production", project, path) == []

    def test_each_entry_names_its_own_line(self, tmp_path: Path) -> None:
        project, path = _project(
            tmp_path,
            "name: p\nphases:\n  production:\n    require:\n"
            "      - unit_serial_recorded\n"
            "      - verify_limit_configured\n"
            "      - instruments_in_calibration\n",
        )
        found = requirements_for("production", project, path)
        assert [(r.name, r.line) for r in found] == [
            ("unit_serial_recorded", 5),
            ("verify_limit_configured", 6),
            ("instruments_in_calibration", 7),
        ]
        assert found[2].source == "testerkit.yaml:7"

    def test_repeated_name_counts_once_at_its_first_line(self, tmp_path: Path) -> None:
        project, path = _project(
            tmp_path,
            "name: p\nphases:\n  production:\n    require:\n"
            "      - unit_serial_recorded\n      - unit_serial_recorded\n",
        )
        found = requirements_for("production", project, path)
        assert [(r.name, r.line) for r in found] == [("unit_serial_recorded", 5)]

    def test_lookup_by_name(self, tmp_path: Path) -> None:
        project, path = _project(
            tmp_path, "name: p\nphases:\n  production:\n    require: [verify_limit_configured]\n"
        )
        hit = requirement_in_force("verify_limit_configured", "production", project, path)
        assert hit is not None and hit.line == 4
        assert requirement_in_force("unit_serial_recorded", "production", project, path) is None


class TestLoadErrors:
    def test_unknown_entry_names_it_and_the_choices(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError) as caught:
            _project(
                tmp_path,
                "name: p\nphases:\n  production:\n    require: [unit_serial_recorde]\n",
            )
        text = str(caught.value)
        assert "unit_serial_recorde" in text
        assert "did you mean 'unit_serial_recorded'" in text
        assert "measurements_linked_to_spec" in text
        assert "phases.production.require" in text

    @pytest.mark.parametrize(
        "key", ["calibration", "limits", "traceability", "guardband_pct", "tur_min"]
    )
    def test_old_phase_keys_point_at_require(self, tmp_path: Path, key: str) -> None:
        with pytest.raises(ConfigError) as caught:
            _project(tmp_path, f"name: p\nphases:\n  production:\n    {key}: required\n")
        assert f"`{key}:` is no longer a phase key" in str(caught.value)
        assert "require:" in str(caught.value)


class TestBanner:
    def test_one_line_per_requirement_with_its_source(self, tmp_path: Path) -> None:
        project, path = _project(
            tmp_path,
            "name: p\nphases:\n  production:\n    require:\n"
            "      - unit_serial_recorded\n      - instruments_in_calibration\n",
        )
        assert banner_lines("production", project, path) == [
            "testerkit: requires unit_serial_recorded (testerkit.yaml:5)",
            "testerkit: requires instruments_in_calibration (testerkit.yaml:6)",
            "testerkit: verify_limit_configured is built in for 'production' "
            "but not in phases.production.require",
            "testerkit: required_inputs_recorded is built in for 'production' "
            "but not in phases.production.require",
        ]

    def test_built_in_lines_say_built_in(self) -> None:
        assert banner_lines("development", ProjectConfig(name="p")) == [
            "testerkit: requires verify_limit_configured (built in)"
        ]

    def test_left_out_lists_only_missing_built_ins(self, tmp_path: Path) -> None:
        project, _ = _project(
            tmp_path,
            "name: p\nphases:\n  production:\n"
            "    require: [unit_serial_recorded, verify_limit_configured,"
            " required_inputs_recorded]\n",
        )
        assert left_out("production", project) == []


class TestHeader:
    def test_header_names_the_stamped_phase_requirements(
        self, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("TESTERKIT_TEST_PHASE", raising=False)
        pytester.makefile(
            ".yaml",
            testerkit="name: p\nphases:\n  development:\n    require: [unit_serial_recorded]\n",
        )
        pytester.makepyfile("def test_x():\n    pass\n")
        result = run_pytest(pytester, "--collect-only")
        result.stdout.fnmatch_lines(
            [
                "*testerkit: requires unit_serial_recorded (testerkit.yaml:4)*",
                "*testerkit: verify_limit_configured is built in for 'development'*",
            ]
        )
