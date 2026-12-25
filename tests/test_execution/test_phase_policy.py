"""Phase policy: defaults, written settings, unknown entries and the start banner."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution.phase_policy import (
    banner_lines,
    requirement_in_force,
    requirements_for,
    turned_off,
    unlisted_phase_line,
)
from testerkit.models.project import PhasePolicy, ProjectConfig
from testerkit.store import load_project
from tests.test_execution.inner_run import run_pytest

pytest_plugins = ["pytester"]


def _project(tmp_path: Path, text: str) -> tuple[ProjectConfig, Path]:
    path = tmp_path / "testerkit.yaml"
    path.write_text(text)
    return load_project(path), path


def _names(phase: str, project: ProjectConfig, path: Path | None = None) -> list[str]:
    return [r.name for r in requirements_for(phase, project, path)]


_DEFAULTS = [
    "verify_limit_configured",
    "unit_serial_recorded",
    "required_inputs_recorded",
    "files_committed",
    "all_steps_selected",
]


class TestDefaults:
    def test_development_requires_nothing(self) -> None:
        assert _names("development", ProjectConfig(name="p")) == []

    @pytest.mark.parametrize("phase", ["validation", "production", "burn_in", "characterization"])
    def test_any_other_name(self, phase: str) -> None:
        assert _names(phase, ProjectConfig(name="p")) == _DEFAULTS

    def test_a_default_says_built_in(self) -> None:
        (first, *_) = requirements_for("production", ProjectConfig(name="p"))
        assert first.line is None
        assert first.source == "built in"


class TestWrittenSettings:
    def test_a_line_left_out_keeps_its_default(self, tmp_path: Path) -> None:
        project, path = _project(
            tmp_path,
            "name: p\nphases:\n  production:\n    instruments_in_calibration: true\n"
            "    files_committed: false\n  development:\n    files_committed: true\n  golden:\n",
        )
        assert _names("production", project, path) == [
            "verify_limit_configured",
            "unit_serial_recorded",
            "required_inputs_recorded",
            "all_steps_selected",
            "instruments_in_calibration",
        ]
        assert _names("development", project, path) == ["files_committed"]
        assert _names("golden", project, path) == _DEFAULTS
        assert turned_off("production", project) == ["files_committed"]

    def test_a_written_setting_names_its_line(self, tmp_path: Path) -> None:
        project, path = _project(
            tmp_path, "name: p\nphases:\n  production:\n    verify_limit_configured: true\n"
        )
        hit = requirement_in_force("verify_limit_configured", "production", project, path)
        assert hit is not None and hit.line == 4
        assert hit.source == "testerkit.yaml:4"
        assert requirement_in_force("bands_covered", "production", project, path) is None

    def test_complete_fills_every_default(self) -> None:
        project = ProjectConfig(name="p", phases={"production": PhasePolicy(bands_covered=True)})
        written = project.phases["production"].complete("production").model_dump()
        assert None not in written.values()
        assert written["bands_covered"] and written["files_committed"]
        assert not written["fixture_serial_recorded"]


class TestPhaseNames:
    def test_listed_and_development_say_nothing(self) -> None:
        project = ProjectConfig(name="p", phases={"golden": PhasePolicy()})
        assert unlisted_phase_line("golden", project) is None
        assert unlisted_phase_line("development", project) is None

    def test_an_unlisted_name_gets_the_default_rules(self) -> None:
        project = ProjectConfig(name="p", phases={"production": PhasePolicy()})
        assert unlisted_phase_line("prodcution", project) == (
            "phase 'prodcution' is not in testerkit.yaml: default rules apply "
            "(did you mean 'production'?)"
        )
        assert unlisted_phase_line("fct", project) == (
            "phase 'fct' is not in testerkit.yaml: default rules apply"
        )
        assert [r.name for r in requirements_for("fct", project)] == _DEFAULTS


class TestLoadErrors:
    def test_unknown_setting_names_it_and_the_choices(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError) as caught:
            _project(
                tmp_path,
                "name: p\nphases:\n  production:\n    unit_serial_recorde: true\n",
            )
        text = str(caught.value)
        assert "did you mean 'unit_serial_recorded'" in text
        assert "measurements_linked_to_spec" in text

    def test_a_require_list_says_what_to_write(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError) as caught:
            _project(
                tmp_path,
                "name: p\nphases:\n  production:\n    require: [instruments_in_calibration]\n",
            )
        text = str(caught.value)
        assert "instruments_in_calibration: true" in text
        for left in ("verify_limit_configured", "unit_serial_recorded", "required_inputs_recorded"):
            assert f"{left}: false" in text
        assert "files_committed" not in text

    def test_a_require_list_suggests_only_what_loads(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError) as caught:
            _project(tmp_path, "name: p\nphases:\n  production:\n    require: [bogus]\n")
        assert "bogus: true" not in str(caught.value)
        assert "leave out 'bogus'" in str(caught.value)
        with pytest.raises(ConfigError) as caught:
            _project(
                tmp_path,
                "name: p\nphases:\n  production:\n    require: unit_serial_recorded\n",
            )
        assert "unit_serial_recorded: true" in str(caught.value)

    def test_an_empty_phase_name_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError, match="a phase has an empty name"):
            _project(tmp_path, "name: p\nphases:\n  '': {}\n")

    @pytest.mark.parametrize(
        "key", ["calibration", "limits", "traceability", "guardband_pct", "tur_min"]
    )
    def test_old_phase_keys(self, tmp_path: Path, key: str) -> None:
        with pytest.raises(ConfigError) as caught:
            _project(tmp_path, f"name: p\nphases:\n  production:\n    {key}: required\n")
        assert f"`{key}:` is no longer a phase key" in str(caught.value)


class TestBanner:
    def test_lines_in_force_and_turned_off(self, tmp_path: Path) -> None:
        project, path = _project(
            tmp_path,
            "name: p\nphases:\n  production:\n    unit_serial_recorded: false\n"
            "    bands_covered: true\n",
        )
        lines = banner_lines("production", project, path)
        assert "testerkit: requires bands_covered (testerkit.yaml:5)" in lines
        assert "testerkit: requires files_committed (built in)" in lines
        assert lines[-1] == (
            "testerkit: unit_serial_recorded is off for 'production' "
            "(phases.production.unit_serial_recorded)"
        )

    def test_development_has_none(self) -> None:
        assert banner_lines("development", ProjectConfig(name="p")) == []


class TestHeader:
    def test_header_names_the_stamped_phase_requirements(
        self, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("TESTERKIT_TEST_PHASE", raising=False)
        pytester.makefile(
            ".yaml",
            testerkit="name: p\nphases:\n  development:\n    unit_serial_recorded: true\n",
        )
        pytester.makepyfile("def test_x():\n    pass\n")
        result = run_pytest(pytester, "--collect-only")
        result.stdout.fnmatch_lines(
            [
                "*testerkit: requires unit_serial_recorded (testerkit.yaml:4)*",
            ]
        )
