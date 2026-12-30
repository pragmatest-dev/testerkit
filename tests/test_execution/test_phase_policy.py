"""Phase policy: defaults, written settings, unknown entries and the start banner."""

from __future__ import annotations

import os
import subprocess
import uuid
from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution.phase_policy import (
    banner_lines,
    policies_for,
    policy_in_force,
    turned_off,
    unlisted_phase_line,
)
from testerkit.models.project import PhasePolicy, ProjectConfig
from testerkit.renamed import POLICIES
from testerkit.store import load_project
from tests.test_execution.inner_run import run_pytest

pytest_plugins = ["pytester"]


def _project(tmp_path: Path, text: str) -> tuple[ProjectConfig, Path]:
    path = tmp_path / "testerkit.yaml"
    path.write_text(text)
    return load_project(path), path


def _names(phase: str, project: ProjectConfig, path: Path | None = None) -> list[str]:
    return [r.name for r in policies_for(phase, project, path)]


_DEFAULTS = [
    "require_limits",
    "require_uut_serial_number",
    "require_inputs",
    "require_committed_files",
    "require_all_steps",
    "require_real_hardware",
    "require_operator_answers",
]


class TestDefaults:
    def test_development_requires_nothing(self) -> None:
        assert _names("development", ProjectConfig(name="p")) == []

    @pytest.mark.parametrize("phase", ["validation", "production", "burn_in", "characterization"])
    def test_any_other_name(self, phase: str) -> None:
        assert _names(phase, ProjectConfig(name="p")) == _DEFAULTS

    def test_a_default_says_built_in(self) -> None:
        (first, *_) = policies_for("production", ProjectConfig(name="p"))
        assert first.line is None
        assert first.source == "built in"


class TestWrittenSettings:
    def test_a_line_left_out_keeps_its_default(self, tmp_path: Path) -> None:
        project, path = _project(
            tmp_path,
            "name: p\nphases:\n  production:\n    require_calibration: true\n"
            "    require_committed_files: false\n  development:\n"
            "    require_committed_files: true\n  golden:\n",
        )
        assert _names("production", project, path) == [
            "require_limits",
            "require_uut_serial_number",
            "require_inputs",
            "require_all_steps",
            "require_real_hardware",
            "require_operator_answers",
            "require_calibration",
        ]
        assert _names("development", project, path) == ["require_committed_files"]
        assert _names("golden", project, path) == _DEFAULTS
        assert turned_off("production", project) == ["require_committed_files"]

    def test_a_written_setting_names_its_line(self, tmp_path: Path) -> None:
        project, path = _project(
            tmp_path, "name: p\nphases:\n  production:\n    require_limits: true\n"
        )
        hit = policy_in_force("require_limits", "production", project, path)
        assert hit is not None and hit.line == 4
        assert hit.source == "testerkit.yaml:4"
        assert policy_in_force("require_band_coverage", "production", project, path) is None

    def test_complete_fills_every_default(self) -> None:
        project = ProjectConfig(
            name="p", phases={"production": PhasePolicy(require_band_coverage=True)}
        )
        written = project.phases["production"].complete("production").model_dump()
        assert None not in written.values()
        assert written["require_band_coverage"] and written["require_committed_files"]
        assert not written["require_fixture_serial_number"]


class TestPhaseNames:
    def test_listed_and_development_say_nothing(self) -> None:
        project = ProjectConfig(name="p", phases={"golden": PhasePolicy()})
        assert unlisted_phase_line("golden", project) is None
        assert unlisted_phase_line("development", project) is None

    def test_an_unlisted_name_gets_the_default_policies(self) -> None:
        project = ProjectConfig(name="p", phases={"production": PhasePolicy()})
        assert unlisted_phase_line("prodcution", project) == (
            "phase 'prodcution' is not in testerkit.yaml: default policies apply "
            "(did you mean 'production'?)"
        )
        assert unlisted_phase_line("fct", project) == (
            "phase 'fct' is not in testerkit.yaml: default policies apply"
        )
        assert _names("fct", project) == _DEFAULTS


class TestLoadErrors:
    def test_unknown_setting_names_it_and_the_choices(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError) as caught:
            _project(
                tmp_path,
                "name: p\nphases:\n  production:\n    require_uut_serial_numbr: true\n",
            )
        text = str(caught.value)
        assert "did you mean 'require_uut_serial_number'" in text
        assert "require_characteristics" in text

    @pytest.mark.parametrize(("old", "new"), list(POLICIES.items()))
    def test_an_old_policy_name_gives_the_new_one(self, tmp_path: Path, old: str, new: str) -> None:
        with pytest.raises(ConfigError) as caught:
            _project(tmp_path, f"name: p\nphases:\n  production:\n    {old}: true\n")
        text = str(caught.value)
        assert f"`{old}` is now `{new}`" in text
        assert f"write `{new}: true`" in text

    def test_a_require_list_says_what_to_write(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError) as caught:
            _project(
                tmp_path,
                "name: p\nphases:\n  production:\n    require: [require_calibration]\n",
            )
        text = str(caught.value)
        assert "require_calibration: true" in text
        for left in ("require_limits", "require_uut_serial_number", "require_inputs"):
            assert f"{left}: false" in text
        assert "require_committed_files" not in text

    def test_a_require_list_suggests_only_what_loads(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError) as caught:
            _project(tmp_path, "name: p\nphases:\n  production:\n    require: [bogus]\n")
        assert "bogus: true" not in str(caught.value)
        assert "leave out 'bogus'" in str(caught.value)
        with pytest.raises(ConfigError) as caught:
            _project(
                tmp_path,
                "name: p\nphases:\n  production:\n    require: require_uut_serial_number\n",
            )
        assert "require_uut_serial_number: true" in str(caught.value)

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
            "name: p\nphases:\n  production:\n    require_uut_serial_number: false\n"
            "    require_band_coverage: true\n",
        )
        lines = banner_lines("production", project, path)
        assert "testerkit: requires require_band_coverage (testerkit.yaml:5)" in lines
        assert "testerkit: requires require_committed_files (built in)" in lines
        assert lines[-1] == (
            "testerkit: require_uut_serial_number is off for 'production' "
            "(phases.production.require_uut_serial_number)"
        )

    def test_a_policy_turned_off_says_what_it_allows(self, tmp_path: Path) -> None:
        project, path = _project(
            tmp_path,
            "name: p\nphases:\n  bringup:\n    require_real_hardware: false\n"
            "    require_operator_answers: false\n",
        )
        assert banner_lines("bringup", project, path)[-2:] == [
            "testerkit: require_real_hardware is off for 'bringup' "
            "(phases.bringup.require_real_hardware): mocks are allowed",
            "testerkit: require_operator_answers is off for 'bringup' "
            "(phases.bringup.require_operator_answers): auto answers are allowed",
        ]

    def test_development_has_none(self) -> None:
        assert banner_lines("development", ProjectConfig(name="p")) == []


class TestHeader:
    def test_header_names_the_stamped_phase_requirements(
        self, pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("TESTERKIT_TEST_PHASE", raising=False)
        pytester.makefile(
            ".yaml",
            testerkit="name: p\nphases:\n  development:\n    require_uut_serial_number: true\n",
        )
        pytester.makepyfile("def test_x():\n    pass\n")
        result = run_pytest(pytester, "--collect-only")
        result.stdout.fnmatch_lines(
            [
                "*testerkit: requires require_uut_serial_number (testerkit.yaml:4)*",
            ]
        )


class TestOneReading:
    """A setting is read one way, or the file does not load."""

    def test_a_quoted_value_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError, match="require_limits"):
            _project(tmp_path, 'name: p\nphases:\n  production:\n    require_limits: "false"\n')

    def test_a_key_with_no_value_asks_for_one(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError) as caught:
            _project(tmp_path, "name: p\nphases:\n  production:\n    require_calibration:\n")
        assert "require_calibration: true" in str(caught.value)
        assert "require_calibration: false" in str(caught.value)

    def test_the_old_link_policy_says_a_pin_is_no_longer_enough(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError) as caught:
            _project(
                tmp_path,
                "name: p\nphases:\n  production:\n    require: [measurements_linked_to_spec]\n",
            )
        assert "A pin alone no longer meets require_characteristics" in str(caught.value)


@pytest.mark.parametrize("args", [("-q",), ("--no-header",), ("-n", "2")])
def test_an_unlisted_phase_is_said_without_the_header(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, args: tuple[str, ...]
) -> None:
    monkeypatch.delenv("TESTERKIT_TEST_PHASE", raising=False)
    pytester.makefile(".yaml", testerkit="name: p\n")
    pytester.makepyfile("def test_x():\n    pass\n")
    # The default policies ask for committed files.
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    (pytester.path / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n")
    git = ["git", "-c", "user.email=t@example.com", "-c", "user.name=t"]
    for command in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "x"]):
        subprocess.run([*git, *command], cwd=pytester.path, env=env, check=True)
    serial = f"--uut-serial-number={uuid.uuid4().hex}"
    result = pytester.runpytest_subprocess(*args, "--test-phase=fct", serial)
    result.assert_outcomes(passed=1)
    assert "phase 'fct' is not in testerkit.yaml" in result.stdout.str()
