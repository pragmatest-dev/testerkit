"""Tests for testerkit init project scaffolding."""

import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import yaml
from click.testing import CliRunner

from testerkit.cli.project import init
from testerkit.init import _resolve_project_name, _sanitize_name, init_project
from testerkit.store import load_profile, load_project


class TestSanitizeName:
    def test_hyphens(self):
        assert _sanitize_name("my-project") == "my_project"

    def test_spaces(self):
        assert _sanitize_name("my project") == "my_project"

    def test_clean(self):
        assert _sanitize_name("already_clean") == "already_clean"

    def test_mixed(self):
        assert _sanitize_name("my-cool project") == "my_cool_project"


class TestResolveProjectName:
    def test_git_remote_wins(self, tmp_path):
        with (
            patch(
                "testerkit.execution._git.get_git_remote",
                return_value="https://github.com/org/board_a.git",
            ),
            patch("testerkit.execution._git._git_repo_root", return_value=tmp_path),
        ):
            assert _resolve_project_name(tmp_path) == "board_a"

    def test_git_root_when_no_remote(self, tmp_path):
        root = tmp_path / "my_repo"
        root.mkdir()
        with (
            patch("testerkit.execution._git.get_git_remote", return_value=None),
            patch("testerkit.execution._git._git_repo_root", return_value=root),
        ):
            assert _resolve_project_name(tmp_path) == "my_repo"

    def test_folder_name_when_no_git(self, tmp_path):
        project_dir = tmp_path / "fallback_project"
        project_dir.mkdir()
        with (
            patch("testerkit.execution._git.get_git_remote", return_value=None),
            patch("testerkit.execution._git._git_repo_root", return_value=None),
        ):
            assert _resolve_project_name(project_dir) == "fallback_project"

    def test_sanitizes_hyphens(self, tmp_path):
        with (
            patch(
                "testerkit.execution._git.get_git_remote",
                return_value="git@github.com:org/my-board.git",
            ),
            patch("testerkit.execution._git._git_repo_root", return_value=None),
        ):
            assert _resolve_project_name(tmp_path) == "my_board"

    def test_ssh_remote(self, tmp_path):
        with (
            patch(
                "testerkit.execution._git.get_git_remote",
                return_value="git@github.com:org/widget.git",
            ),
            patch("testerkit.execution._git._git_repo_root", return_value=None),
        ):
            assert _resolve_project_name(tmp_path) == "widget"


class TestInitProject:
    """Test init_project with all name resolution permutations."""

    def _read_testerkit_yaml(self, path: Path) -> dict:
        return yaml.safe_load((path / "testerkit.yaml").read_text())

    def test_explicit_name_override(self, tmp_path):
        """testerkit init my_project --name custom_name"""
        project = tmp_path / "my_project"
        project.mkdir()
        init_project(project, git=False, name="custom_name")
        cfg = self._read_testerkit_yaml(project)
        assert cfg["name"] == "custom_name"

    def test_name_sanitized(self, tmp_path):
        """testerkit init --name 'my-cool board'"""
        project = tmp_path / "whatever"
        project.mkdir()
        init_project(project, git=False, name="my-cool board")
        cfg = self._read_testerkit_yaml(project)
        assert cfg["name"] == "my_cool_board"

    def test_no_name_resolves_from_git_remote(self, tmp_path):
        """testerkit init (CWD mode, inside a repo with remote)"""
        project = tmp_path / "local_folder"
        project.mkdir()
        with (
            patch(
                "testerkit.execution._git.get_git_remote",
                return_value="https://github.com/org/board_x.git",
            ),
            patch("testerkit.execution._git._git_repo_root", return_value=tmp_path),
        ):
            init_project(project, git=False)
        cfg = self._read_testerkit_yaml(project)
        assert cfg["name"] == "board_x"

    def test_no_name_resolves_from_git_root(self, tmp_path):
        """testerkit init (CWD mode, repo but no remote)"""
        project = tmp_path / "local_folder"
        project.mkdir()
        repo_root = tmp_path / "my_repo"
        repo_root.mkdir()
        with (
            patch("testerkit.execution._git.get_git_remote", return_value=None),
            patch("testerkit.execution._git._git_repo_root", return_value=repo_root),
        ):
            init_project(project, git=False)
        cfg = self._read_testerkit_yaml(project)
        assert cfg["name"] == "my_repo"

    def test_no_name_falls_back_to_folder(self, tmp_path):
        """testerkit init (no git at all)"""
        project = tmp_path / "my_project"
        project.mkdir()
        with (
            patch("testerkit.execution._git.get_git_remote", return_value=None),
            patch("testerkit.execution._git._git_repo_root", return_value=None),
        ):
            init_project(project, git=False)
        cfg = self._read_testerkit_yaml(project)
        assert cfg["name"] == "my_project"

    def test_creates_expected_dirs(self, tmp_path):
        project = tmp_path / "proj"
        project.mkdir()
        init_project(project, git=False)
        for d in ["parts", "stations", "fixtures", "tests"]:
            assert (project / d).is_dir(), f"Missing directory: {d}"
        for d in ["instruments", "assets"]:
            assert not (project / d).exists(), f"Unexpected directory: {d}"

    def test_creates_testerkit_yaml(self, tmp_path):
        project = tmp_path / "proj"
        project.mkdir()
        init_project(project, git=False, name="test_proj")
        assert (project / "testerkit.yaml").exists()
        cfg = self._read_testerkit_yaml(project)
        assert cfg["name"] == "test_proj"

    def test_starter_creates_example_files(self, tmp_path):
        project = tmp_path / "proj"
        project.mkdir()
        init_project(project, git=False, starter=True, name="proj")
        assert (project / "stations" / "starter.yaml").exists()
        assert (project / "tests" / "test_example.py").exists()

    def test_starter_copies_the_generic_definitions_it_uses(self, tmp_path):
        project = tmp_path / "proj"
        project.mkdir()
        init_project(project, git=False, starter=True, name="proj")
        copied = sorted(p.name for p in (project / "instruments").iterdir())
        assert copied == ["generic_dmm.yaml", "generic_psu.yaml"]

    def test_skip_if_exists(self, tmp_path):
        """Running init twice doesn't overwrite existing files."""
        project = tmp_path / "proj"
        project.mkdir()
        init_project(project, git=False, name="first")
        (project / "testerkit.yaml").write_text("name: custom\n")
        init_project(project, git=False, name="second")
        cfg = self._read_testerkit_yaml(project)
        assert cfg["name"] == "custom"

    def test_starter_sets_defaults(self, tmp_path):
        project = tmp_path / "proj"
        project.mkdir()
        init_project(project, git=False, starter=True, name="proj")
        cfg = self._read_testerkit_yaml(project)
        assert "default_station" not in cfg
        assert cfg["mock_instruments"] is True

    def test_tier_bringup_minimal_scaffold(self, tmp_path):
        """--tier bringup writes exactly one test, mock conftest and project config."""
        project = tmp_path / "proj"
        project.mkdir()
        init_project(project, git=False, tier="bringup", name="proj")
        tests = sorted(p.name for p in (project / "tests").iterdir())
        assert tests == ["conftest.py", "test_example.py"]
        assert "MagicMock" in (project / "tests" / "conftest.py").read_text()
        assert "testerkit_limits" in (project / "tests" / "test_example.py").read_text()
        cfg = self._read_testerkit_yaml(project)
        assert cfg == {"name": "proj", "data_dir": "data", "mock_instruments": True}
        # Bringup skips the Tier 2+ folders
        assert not (project / "stations").exists()
        assert not (project / "parts").exists()
        assert not (project / "fixtures").exists()
        # pyproject.toml has no --station-definition addopts
        pyproject = (project / "pyproject.toml").read_text()
        assert "--station-definition=" not in pyproject

    def test_tier_bench_equivalent_to_starter(self, tmp_path):
        """--tier bench produces the same scaffold as --starter."""
        project = tmp_path / "proj"
        project.mkdir()
        init_project(project, git=False, tier="bench", name="proj")
        assert (project / "stations" / "starter.yaml").exists()
        assert (project / "tests" / "test_example.py").exists()

    def test_bench_station_roles_and_addopts(self, tmp_path):
        """The starter station has no id, names each role's definition, and addopts are lean."""
        project = tmp_path / "proj"
        project.mkdir()
        init_project(project, git=False, tier="bench", name="proj")
        station = yaml.safe_load((project / "stations" / "starter.yaml").read_text())
        assert "id" not in station
        assert {
            r: (v["type"], v["definition"], v["mock"]) for r, v in station["instruments"].items()
        } == {
            "psu": ("psu", "generic_psu", True),
            "dmm": ("dmm", "generic_dmm", True),
        }
        assert station["instruments"]["dmm"]["mock_config"] == {"measure_dc_voltage": 3.3}
        assert "resource_name" not in station["instruments"]["psu"]
        pyproject = (project / "pyproject.toml").read_text()
        assert 'addopts = "-v --mock-instruments"' in pyproject
        # Lets TesterKit see that an assert passed without pytest's private settings cache.
        assert "enable_assertion_pass_hook = true" in pyproject
        assert "--station-definition" not in pyproject
        assert "--uut-serial-number" not in pyproject

    def test_bench_part_pins_use_designator_and_type(self, tmp_path):
        """The example part has no id and its pin carries designator, net and type."""
        project = tmp_path / "proj"
        project.mkdir()
        init_project(project, git=False, tier="bench", name="proj")
        part = yaml.safe_load((project / "parts" / "example_part.yaml").read_text())
        assert "id" not in part
        assert part["pins"] == {
            "TP_VOUT": {"designator": "TP1", "net": "VOUT_3V3", "type": "signal"}
        }

    def test_bench_writes_a_sequence_and_makes_it_the_default(self, tmp_path):
        """--tier bench writes sequences/example.yaml, one step, and default_sequence."""
        project = tmp_path / "proj"
        project.mkdir()
        init_project(project, git=False, tier="bench", name="proj")
        sequence = yaml.safe_load((project / "sequences" / "example.yaml").read_text())
        assert sequence == {
            "steps": [
                {"name": "output_voltage", "test": "tests/test_example.py::test_output_voltage"}
            ]
        }
        assert self._read_testerkit_yaml(project)["default_sequence"] == "example"

    def test_bringup_and_plain_write_no_sequence(self, tmp_path):
        for tier in ("bringup", None):
            project = tmp_path / str(tier)
            project.mkdir()
            init_project(project, git=False, tier=tier, name="proj")
            assert not (project / "sequences").exists()
            assert "default_sequence" not in self._read_testerkit_yaml(project)

    def test_tier_factory_writes_bench_plus_three_profiles(self, tmp_path):
        bench = tmp_path / "bench"
        factory = tmp_path / "factory"
        for root, tier in ((bench, "bench"), (factory, "factory")):
            root.mkdir()
            init_project(root, git=False, tier=tier, name="proj")

        def files(root):
            return sorted(
                str(p.relative_to(root))
                for p in root.rglob("*")
                if p.is_file() and ".vscode" not in p.parts
            )

        assert files(factory) == sorted(
            [
                *files(bench),
                "profiles/characterization.yaml",
                "profiles/production.yaml",
                "profiles/validation.yaml",
            ]
        )
        assert (factory / "stations" / "starter.yaml").exists()

    def test_factory_profiles_carry_only_their_phase(self, tmp_path):
        # Y85: factory profiles carry `test_phase`; Y118: a profile without `sequence:`
        # carries run settings only (the bench `default_sequence` still picks the sequence).
        init_project(tmp_path, git=False, tier="factory", name="proj")
        for phase in ("production", "validation", "characterization"):
            profile = load_profile(tmp_path / "profiles" / f"{phase}.yaml")
            assert profile.test_phase == phase
            assert profile.sequence is None
        # No profile is selected by default: bare ``pytest`` runs as in the bench tier.
        assert "default_profile" not in self._read_testerkit_yaml(tmp_path)

    def test_bench_writes_no_profiles(self, tmp_path):
        init_project(tmp_path, git=False, tier="bench", name="proj")
        assert not (tmp_path / "profiles").exists()

    def test_factory_writes_the_production_phase_policy_with_a_comment_per_line(self, tmp_path):
        init_project(tmp_path, git=False, tier="factory", name="proj")
        text = (tmp_path / "testerkit.yaml").read_text()
        project = load_project(tmp_path / "testerkit.yaml")
        written = project.phases["production"].model_dump(exclude_none=True)
        assert written == {
            "require_uut_serial_number": True,
            "require_fixture_serial_number": True,
            "require_calibration": True,
            "require_characteristics": True,
            "require_limits": True,
            "require_inputs": True,
        }
        assert set(project.phases) == {"production", "validation", "characterization"}
        rows = text.splitlines()
        above = [rows[i - 1] for i, row in enumerate(rows) if row.startswith("    ")]
        assert len(above) == 12 and sum(row.strip().startswith("#") for row in above) == 6

    def test_bench_and_bringup_write_no_phase_policy(self, tmp_path):
        for tier in ("bringup", "bench"):
            project = tmp_path / tier
            project.mkdir()
            init_project(project, git=False, tier=tier, name="proj")
            assert "phases" not in self._read_testerkit_yaml(project)


class TestInitAiPrompt:
    """``init`` asks the AI question only when a tool was there before it wrote files."""

    def _invoke(self, monkeypatch, args):
        monkeypatch.delenv("CI", raising=False)
        monkeypatch.delenv("CODESPACES", raising=False)
        monkeypatch.setattr(
            "testerkit.cli.project.sys", SimpleNamespace(stdin=SimpleNamespace(isatty=lambda: True))
        )
        # No AI tool installed: only git / uv "exist".
        monkeypatch.setattr("testerkit.init.check_command", lambda cmd: cmd in {"git", "uv"})
        return CliRunner().invoke(init, args, input="n\n")

    def test_own_vscode_dir_is_not_a_detected_tool(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        result = self._invoke(monkeypatch, ["proj", "--tier", "bringup", "--no-git"])
        assert result.exit_code == 0, result.output
        assert "Detected AI tools" not in result.output
        assert "Set up AI assistance" not in result.output

    def test_existing_vscode_dir_is_detected(self, tmp_path, monkeypatch):
        (tmp_path / ".vscode").mkdir()
        monkeypatch.chdir(tmp_path)
        result = self._invoke(monkeypatch, ["--tier", "bringup", "--no-git"])
        assert result.exit_code == 0, result.output
        assert "Detected AI tools: GitHub Copilot" in result.output


class TestScaffoldTextMatchesTier:
    """README and .gitignore mention only what the tier creates."""

    def _scaffold(self, tmp_path, tier):
        project = tmp_path / "proj"
        project.mkdir()
        init_project(project, git=False, tier=tier, name="proj")
        return project

    def test_bringup_text(self, tmp_path):
        project = self._scaffold(tmp_path, "bringup")
        readme = (project / "README.md").read_text()
        assert "| `data/` |" in readme
        assert "testerkit data promote" in readme
        for folder in ("parts/", "stations/", "fixtures/", "instruments/"):
            assert f"| `{folder}` |" not in readme
        assert "\ndata/\n" in (project / ".gitignore").read_text()

    def test_bench_text(self, tmp_path):
        project = self._scaffold(tmp_path, "bench")
        readme = (project / "README.md").read_text()
        assert "| `data/` |" in readme
        for folder in ("parts/", "stations/", "fixtures/"):
            assert f"| `{folder}` |" in readme
        assert "| `instruments/` |" not in readme
        assert "\ndata/\n" in (project / ".gitignore").read_text()

    def test_factory_text_matches_bench(self, tmp_path):
        project = self._scaffold(tmp_path, "factory")
        readme = (project / "README.md").read_text()
        assert "| `data/` |" in readme
        assert "\ndata/\n" in (project / ".gitignore").read_text()

    def test_plain_has_no_data_line(self, tmp_path):
        for tier in (None,):
            root = tmp_path / f"t_{tier}"
            root.mkdir()
            project = self._scaffold(root, tier)
            readme = (project / "README.md").read_text()
            assert "data/" not in readme
            assert "data promote" not in readme
            assert "\ndata/\n" not in (project / ".gitignore").read_text()
            assert "\nreports/\n" in (project / ".gitignore").read_text()
            assert "| `stations/` |" in readme


@pytest.mark.usefixtures("stop_scratch_project_daemons")
def test_init_git_ignores_inherited_git_env(tmp_path: Path, monkeypatch) -> None:
    """`git init` must not honour an inherited GIT_DIR (set under commit hooks)."""
    import configparser
    import subprocess

    clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    victim = tmp_path / "victim"
    victim.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=victim, env=clean, check=True)

    def bare() -> str:
        config = configparser.ConfigParser(interpolation=None)
        config.read(victim / ".git" / "config")
        return config["core"]["bare"]

    assert bare() == "false"
    monkeypatch.setenv("GIT_DIR", str(victim / ".git"))

    target = tmp_path / "target"
    target.mkdir()
    init_project(target, git=True)

    assert bare() != "true"
    assert (target / ".git").exists()


class TestInitNamedProject:
    def test_the_typed_name_names_the_project(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        with patch("testerkit.execution._git.get_git_remote", return_value="o/firmware.git"):
            result = CliRunner().invoke(init, ["bench_a", "--no-input", "--no-git"])
        assert load_project(tmp_path / "bench_a" / "testerkit.yaml").name == "bench_a"
        # No --tier: no test was written, so the next steps write one first.
        assert "testerkit test new" in result.output

    @pytest.mark.parametrize("tier", [None, "bringup", "bench"])
    def test_tests_can_import_from_the_project_root(self, tmp_path, tier):
        init_project(tmp_path, git=False, tier=tier)
        assert 'pythonpath = ["."]' in (tmp_path / "pyproject.toml").read_text()


def test_init_names_the_setup_command_of_every_assistant_it_finds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("testerkit.init.check_command", lambda command: command != "uv")
    result = CliRunner().invoke(init, ["bench-a", "--no-input", "--no-git"])
    assert result.exit_code == 0, result.output
    assert "testerkit setup claude-code" in result.output
    assert "testerkit setup copilot" in result.output
