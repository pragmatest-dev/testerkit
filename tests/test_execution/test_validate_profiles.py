"""``testerkit validate`` lays each profile over its sequence, as a run of it does."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli import main, validate_profiles
from testerkit.cli.validate import FileResult, validate_project
from testerkit.editing import SetValue, Workspace
from testerkit.execution.test_source import source_loader
from testerkit.mcp import tools

TESTS = textwrap.dedent(
    """
    def test_vin(vin=12, load=1, verify=None):
        pass
    """
)
BUCK = """
steps:
  - name: rail
    test: tests/test_rail.py::test_vin
    params: {vin: 9}
    sweeps: [{load: [1, 2, 3]}]
"""


def _project(root: Path, files: dict[str, str]) -> Path:
    files = {
        "testerkit.yaml": "name: demo\n",
        "tests/test_rail.py": TESTS,
        "sequences/buck.yaml": BUCK,
        **files,
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text))
    return root


def _results(root: Path, *paths: str) -> dict[str, FileResult]:
    return {r.file: r for r in validate_project(root, [Path(p) for p in paths]).files}


def _totals(result: FileResult) -> dict[str, int | None]:
    return {v.step: v.total for v in result.vectors}


def test_a_profile_counts_its_own_vectors(tmp_path: Path) -> None:
    profile = "sequence: buck\nsteps:\n  rail: {sweeps: [{load: [1, 2, 3, 4, 5]}]}\n"
    results = _results(_project(tmp_path, {"profiles/p.yaml": profile}))
    assert _totals(results["sequences/buck.yaml"]) == {"rail": 3}
    assert _totals(results["profiles/p.yaml"]) == {"rail": 5}
    assert "6 vectors" not in str(results["profiles/p.yaml"].previews)


SOUND = "sequence: buck\n"
BROKEN = """
steps:
  - name: rail
    test: tests/test_rail.py::test_vin
    sweeps: [{zz: [1, 2]}]
"""
NOT_COUNTED = "not counted: the sequence has a problem"


def test_a_fault_of_the_sequence_is_not_repeated_for_its_profiles(tmp_path: Path) -> None:
    profiles = {
        "profiles/one.yaml": SOUND,
        "profiles/two.yaml": "sequence: buck\nsteps:\n  rail: {params: {vin: 5}}\n",
        "profiles/three.yaml": "sequence: buck\non_fail: stop\n",
    }
    results = _results(_project(tmp_path, {"sequences/buck.yaml": BROKEN, **profiles}))
    assert results.pop("sequences/buck.yaml").status == "failed"
    for name in profiles:
        assert (results[name].errors, results[name].previews) == ([], [NOT_COUNTED]), name
        assert results[name].vectors == []


def test_a_profile_checked_alone_still_says_what_stops_its_run(tmp_path: Path) -> None:
    project = _project(tmp_path, {"sequences/buck.yaml": BROKEN, "profiles/p.yaml": SOUND})
    (error, *_) = _results(project, "profiles/p.yaml")["profiles/p.yaml"].errors
    assert "sequences/buck.yaml" in error


TABLE_TESTS = TESTS + textwrap.dedent(
    """
    def test_temp(temp=25, verify=None):
        pass
    """
)
TABLE_BUCK = """
steps:
  - name: rail
    test: tests/test_rail.py::test_vin
    params: {vin: 9}
    sweeps: [{load: [1, 2]}]
  - name: gap
    test: tests/test_rail.py::test_temp
    params: {temp: 25}
    limits:
      t: {bands: [{when: {temp: 25}, high: 3}]}
  - {name: plain, test: "tests/test_rail.py::test_vin"}
  - {name: warmup, sequence: warm}
"""
TABLE_WARM = 'steps:\n  - {name: soak, test: "tests/test_rail.py::test_vin"}\n'
TABLE = {
    "tests/test_rail.py": TABLE_TESTS,
    "sequences/buck.yaml": TABLE_BUCK,
    "sequences/warm.yaml": TABLE_WARM,
    "stations/bench.yaml": "name: bench\n",
    "fixtures/nest.yaml": "connections: {}\n",
}

# Each is (the profile, the field of the profile that is at fault).
FAULTS = {
    "sweep of an unknown name": ("steps: {rail: {sweeps: [{zz: [1]}]}}", "steps.rail.sweeps"),
    "the same in a call": (
        "steps: {warmup/soak: {sweeps: [{zz: [1]}]}}",
        "steps.warmup/soak.sweeps",
    ),
    "unknown param": ("steps: {rail: {params: {zz: 1}}}", "steps.rail.params"),
    "param of the wrong type": ("steps: {rail: {params: {vin: text}}}", "steps.rail.params"),
    "param nobody declares": (
        "steps: {rail: {params: {vin: {param: zz}}}}",
        "steps.rail.params",
    ),
    "null for what nothing sets": ("steps: {plain: {params: {vin: null}}}", "steps.plain.params"),
    "requires a later step": ("steps: {rail: {requires: [plain]}}", "steps.rail.requires"),
    "requires an unknown step": ("steps: {rail: {requires: [zz]}}", "steps.rail.requires"),
    "gap after the sweep": ("steps: {gap: {sweeps: [{temp: [25, 55]}]}}", "steps.gap.sweeps"),
    "unknown fixture": ("fixture: ghost", "fixture"),
    "unknown station": ("stations: [bench, ghost]", "stations"),
}
PLAIN_FAULTS = {
    "key that matches no test": ("steps: {test_zz: {skip: true}}", "steps.test_zz"),
    "sweep of an unknown name": (
        "steps: {test_vin: {sweeps: [{zz: [1]}]}}",
        "steps.test_vin.sweeps",
    ),
}


@pytest.mark.parametrize(
    "body, field",
    [(f"sequence: buck\n{body}\n", field) for body, field in FAULTS.values()]
    + [(f"{body}\n", field) for body, field in PLAIN_FAULTS.values()],
    ids=[*FAULTS, *(f"no sequence, {name}" for name in PLAIN_FAULTS)],
)
def test_a_fault_of_a_profile_is_its_own(tmp_path: Path, body: str, field: str) -> None:
    results = _results(_project(tmp_path, {**TABLE, "profiles/p.yaml": body}))
    result = results.pop("profiles/p.yaml")
    assert {r.status for r in results.values()} == {"passed"}, results
    assert result.status == "failed", result
    (problem,) = result.problems
    assert problem.file == str(tmp_path / "profiles" / "p.yaml"), result.errors
    assert (problem.field or "").startswith(field), result.errors
    (in_editor,) = Workspace(tmp_path).check().problems
    assert (in_editor.file, in_editor.field) == ("profiles/p.yaml", problem.field)


@pytest.mark.parametrize(
    "body, said",
    [
        ("fixture: ghost", "profile fixture 'ghost' matches no fixture definition (found: nest)"),
        (
            "stations: [ghost]",
            "the profile's `stations:` 'ghost' matches no station definition (found: bench)",
        ),
    ],
)
def test_a_name_no_file_has_is_said_as_the_run_says_it(
    tmp_path: Path, body: str, said: str
) -> None:
    results = _results(_project(tmp_path, {**TABLE, "profiles/p.yaml": f"{body}\n"}))
    assert [p.problem for p in results["profiles/p.yaml"].problems] == [said]


def test_a_phase_that_is_not_listed_is_warned_of_and_not_refused(tmp_path: Path) -> None:
    files = {**TABLE, "profiles/p.yaml": "test_phase: ghost\n"}
    result = _results(_project(tmp_path, files))["profiles/p.yaml"]
    assert result.problems == []
    (warning,) = result.warnings
    assert warning.field == "test_phase"
    assert warning.problem == "phase 'ghost' is not in testerkit.yaml: default policies apply"


# Reading is enough: running this file would raise.
MANY = textwrap.dedent(
    """
    import pytest

    raise RuntimeError("a check ran the tests")

    @pytest.mark.parametrize("vin", [1, 2])
    def test_vin(vin, load=1, verify=None):
        pass

    class TestRail:
        def test_ripple(self, load=1, verify=None):
            pass
    """
)


def test_a_profile_without_a_sequence_counts_the_tests_it_names(tmp_path: Path) -> None:
    profile = """
        steps:
          test_vin: {sweeps: [{load: [1, 2, 3]}]}
          TestRail/test_ripple: {sweeps: [{load: [1, 2, 3, 4, 5]}]}
        """
    project = _project(tmp_path, {"tests/test_rail.py": MANY, "profiles/p.yaml": profile})
    result = _results(project, "profiles/p.yaml")["profiles/p.yaml"]
    assert result.errors == []
    assert _totals(result) == {"test_vin": 6, "TestRail/test_ripple": 5}


@pytest.mark.parametrize(
    "unread",
    [
        "def test_broken(:\n",
        "class TestMore(Base):\n    pass\n",
        "from shared import test_shared\n",
    ],
    ids=["does not parse", "a base class", "an imported test"],
)
def test_a_key_is_only_a_note_where_a_test_file_is_read_in_part(
    tmp_path: Path, unread: str
) -> None:
    profile = "steps:\n  test_elsewhere: {skip: true}\n"
    project = _project(tmp_path, {"tests/test_more.py": unread, "profiles/p.yaml": profile})
    result = _results(project, "profiles/p.yaml")["profiles/p.yaml"]
    assert result.status == "passed", result.errors
    assert result.previews == [
        "note: profile 'p': `steps.test_elsewhere` matches no test that can be read; "
        "read only in part: tests/test_more.py"
    ]


def test_a_key_that_names_two_tests_is_said_as_the_run_says_it(tmp_path: Path) -> None:
    profile = "steps:\n  test_vin: {skip: true}\n"
    project = _project(tmp_path, {"tests/test_two.py": TESTS, "profiles/p.yaml": profile})
    (problem,) = _results(project, "profiles/p.yaml")["profiles/p.yaml"].problems
    assert problem.problem == "profile 'p': `steps.test_vin` matches 2 tests"


@pytest.mark.parametrize(
    "broken",
    ["sequence: buck\nsteps: {rail: {parms: {vin: 5}}}\n", "sequence: [\n"],
    ids=["a wrong key", "not YAML"],
)
def test_a_profile_that_does_not_load_gives_one_line(tmp_path: Path, broken: str) -> None:
    project = _project(tmp_path, {"profiles/p.yaml": broken, "profiles/good.yaml": SOUND})
    found = [(r.file, p.problem) for r in validate_project(project).files for p in r.problems]
    assert [file for file, _ in found] == ["profiles/p.yaml"], found
    assert [p.file for p in Workspace(project).check().problems] == ["profiles/p.yaml"]


@pytest.fixture
def checked(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The profiles whose sequence was checked, as they happen."""
    names: list[str] = []
    real = validate_profiles.check_sequence

    def check(*args, **kwargs):
        if "layer" in kwargs:
            names.append(kwargs["layer"].name)
        return real(*args, **kwargs)

    monkeypatch.setattr(validate_profiles, "check_sequence", check)
    return names


TWO = {
    "profiles/one.yaml": "sequence: buck\nsteps:\n  rail: {params: {vin: 5}}\n",
    "profiles/two.yaml": "sequence: buck\nsteps:\n  rail: {sweeps: [{load: [1, 2]}]}\n",
}


def test_a_profile_is_checked_again_only_when_what_it_reads_changes(
    tmp_path: Path, checked: list[str]
) -> None:
    project = _project(tmp_path, {**TWO, "stations/bench.yaml": "name: bench\n"})
    workspace = Workspace(project)

    def check() -> list[str]:
        checked.clear()
        result = workspace.check()
        assert result.problems == []
        return sorted(set(checked))

    assert check() == ["one", "two"]
    assert check() == []
    workspace.change(
        "vin",
        [SetValue(kind="profile", id="one", path=("steps", "rail", "params", "vin"), value=6)],
    )
    assert check() == ["one"]
    assert workspace.check().vectors["profiles/two.yaml"][0].total == 2
    workspace.change(
        "load",
        [SetValue(kind="sequence", id="buck", path=("steps", 0, "sweeps", 0, "load"), value=[1])],
    )
    assert check() == ["one", "two"]
    for path, text in (
        ("tests/test_rail.py", TESTS + "\n# another line\n"),
        ("stations/other.yaml", "name: other\n"),
        ("fixtures/nest.yaml", "connections: {}\n"),
    ):
        _project(tmp_path, {path: text})
        assert check() == ["one", "two"], path


def test_a_kept_answer_reads_the_called_sequences_and_new_test_files(
    tmp_path: Path, checked: list[str]
) -> None:
    calls = "steps: [{name: warmup, sequence: warm}]\n"
    files = {
        "sequences/buck.yaml": calls,
        "sequences/warm.yaml": TABLE_WARM,
        "profiles/one.yaml": "sequence: buck\n",
        "profiles/plain.yaml": "steps: {test_later: {skip: true}}\n",
    }
    workspace = Workspace(_project(tmp_path, files))
    assert [p.field for p in workspace.check().problems] == ["steps.test_later"]
    checked.clear()
    _project(tmp_path, {"sequences/warm.yaml": TABLE_WARM + "# again\n"})
    _project(tmp_path, {"tests/test_new.py": "def test_later():\n    pass\n"})
    assert workspace.check().problems == []
    assert checked == ["one"]


def test_the_profiles_of_the_examples_give_no_problem() -> None:
    root = Path(__file__).parents[2] / "examples"
    profiles = sorted(root.glob("*/profiles/*.yaml"))
    assert profiles
    for project in {p.parents[1] for p in profiles}:
        report = validate_project(project, load_test=source_loader(project))
        assert [p.problem for r in report.files for p in r.problems] == []


def test_the_command_line_and_mcp_say_a_fault_of_a_profile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = {"profiles/p.yaml": "sequence: buck\nfixture: ghost\n"}
    monkeypatch.chdir(_project(tmp_path, profile))
    printed = CliRunner().invoke(main, ["validate"])
    assert printed.exit_code == 1
    assert "profiles/p.yaml failed\n" in printed.output
    assert "p.yaml: fixture: profile fixture 'ghost'" in printed.output
    answer = tools.testerkit_tool(action="validate", path="profiles/p.yaml", project=str(tmp_path))
    assert "profile fixture 'ghost'" in str(answer)


def test_the_tests_of_a_project_inside_the_project_are_not_its_tests(tmp_path: Path) -> None:
    files = {
        "profiles/p.yaml": "steps:\n  test_vin: {skip: true}\n",
        "examples/one/testerkit.yaml": "name: one\n",
        "examples/one/tests/test_rail.py": TESTS,
    }
    result = _results(_project(tmp_path, files), "profiles/p.yaml")["profiles/p.yaml"]
    assert result.errors == []


DISCOVERED = "steps:\n  check_vin: {skip: true}\n"
NO_TEST = "matches no test"


def _ini(lines: str) -> str:
    return f"[pytest]\n{lines}\n"


@pytest.mark.parametrize(
    ("config", "text"),
    [
        ("pyproject.toml", '[tool.pytest.ini_options]\npython_functions = ["check_*"]\n'),
        ("pytest.ini", _ini("python_files = check_*.py")),
        ("tox.ini", _ini("python_classes = Check*")),
        ("setup.cfg", "[tool:pytest]\ntestpaths = ../shared\n"),
        ("pytest.ini", _ini("testpaths = tests/unit")),
        ("pytest.ini", _ini("testpaths = tests build")),
        ("pytest.ini", _ini("testpaths = test*")),
        ("pytest.ini", _ini("python_files =\n    test_*.py\n    check_*.py")),
        ("pytest.ini", _ini("addopts = -o python_files=check_*.py")),
        ("pytest.ini", _ini("addopts = other/test_x.py")),
        ("pytest.ini", _ini("addopts = tests")),
        ("pytest.ini", _ini("addopts = -c other.ini")),
        ("pytest.ini", _ini("addopts = --rootdir=..")),
        ("pytest.ini", _ini("addopts = --ignore=tests/slow")),
        ("pytest.ini", _ini("addopts = --deselect tests/test_rail.py::test_vin")),
        ("pytest.ini", _ini("addopts = -p myplugin")),
        ("pytest.ini", _ini("addopts = --import-mode=importlib")),
        ("pytest.ini", "[pytest\ntestpaths = tests\n"),
    ],
)
def test_a_key_is_only_a_note_where_pytest_is_set_to_find_other_tests(
    tmp_path: Path, config: str, text: str
) -> None:
    project = _project(tmp_path, {"profiles/p.yaml": DISCOVERED, config: text})
    result = _results(project, "profiles/p.yaml")["profiles/p.yaml"]
    assert result.errors == []
    (note,) = result.previews
    assert note.startswith("note: ") and NO_TEST in note and config in note


@pytest.mark.parametrize(
    ("config", "text"),
    [
        ("pytest.ini", _ini("testpaths = tests")),
        ("pytest.ini", _ini("testpaths = ./tests")),
        ("pytest.ini", _ini("testpaths =\n    tests/")),
        ("setup.cfg", "[tool:pytest]\ntestpaths = tests\n"),
        ("pytest.ini", _ini("python_files = *_test.py test_*.py\npython_functions = test")),
        ("tox.ini", _ini("python_classes = Test")),
        ("pytest.ini", _ini("# python_files = check_*.py\naddopts = -v -m slow\nmarkers = slow")),
        ("pyproject.toml", '[tool.pytest.ini_options]\naddopts = ["-q", "--tb=short"]\n'),
        ("pyproject.toml", '[project]\nname = "python_files: none"\n'),
    ],
)
def test_settings_that_say_what_is_read_leave_a_missing_test_a_problem(
    tmp_path: Path, config: str, text: str
) -> None:
    project = _project(tmp_path, {"profiles/p.yaml": DISCOVERED, config: text})
    (error,) = _results(project, "profiles/p.yaml")["profiles/p.yaml"].errors
    assert NO_TEST in error


@pytest.mark.parametrize("starter", ["--no-starter", "--starter"])
def test_a_missing_test_is_a_problem_in_a_new_project(tmp_path: Path, starter: str) -> None:
    args = ["init", str(tmp_path / "demo"), starter, "--no-input", "--no-git", "--no-ai"]
    made = CliRunner().invoke(main, args)
    assert made.exit_code == 0, made.output
    profile = tmp_path / "demo" / "profiles" / "p.yaml"
    profile.parent.mkdir(exist_ok=True)
    profile.write_text("steps:\n  test_nothing_of_the_kind: {skip: true}\n")
    (error,) = _results(tmp_path / "demo", "profiles/p.yaml")["profiles/p.yaml"].errors
    assert NO_TEST in error


@pytest.mark.parametrize(
    "other",
    ["tests/rail_test.py", "other/test_rail.py", "tests/test_odd.py"],
)
def test_a_test_the_settings_leave_out_makes_the_answer_a_note(tmp_path: Path, other: str) -> None:
    """Each is read, and is not one that the settings of a new project select."""
    name = "testodd" if other.endswith("odd.py") else "test_odd"
    files = {
        "profiles/p.yaml": DISCOVERED,
        other: f"def {name}():\n    pass\n",
        "pytest.ini": _ini(
            "testpaths = tests\npython_files = test_*.py\npython_functions = test_*"
        ),
    }
    result = _results(_project(tmp_path, files), "profiles/p.yaml")["profiles/p.yaml"]
    assert result.errors == []
    assert [line for line in result.previews if NO_TEST in line]


def test_two_tests_of_a_name_are_a_problem_where_the_settings_say_what_is_read(
    tmp_path: Path,
) -> None:
    files = {
        "profiles/p.yaml": "steps:\n  test_vin: {skip: true}\n",
        "tests/test_other.py": TESTS,
        "pytest.ini": _ini("testpaths = tests"),
    }
    (error,) = _results(_project(tmp_path, files), "profiles/p.yaml")["profiles/p.yaml"].errors
    assert "matches 2 tests" in error


def test_two_tests_of_a_name_are_only_a_note_where_pytest_is_set_up(tmp_path: Path) -> None:
    files = {
        "profiles/p.yaml": "steps:\n  test_vin: {skip: true}\n",
        "other/test_other.py": TESTS,
        "pyproject.toml": '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n',
    }
    result = _results(_project(tmp_path, files), "profiles/p.yaml")["profiles/p.yaml"]
    assert result.errors == []
    (note,) = result.previews
    assert note.startswith("note: ") and "matches 2 tests" in note


def test_a_kept_answer_is_given_up_when_the_pytest_settings_change(tmp_path: Path) -> None:
    project = _project(tmp_path, {"profiles/p.yaml": DISCOVERED})
    workspace = Workspace(project)
    assert NO_TEST in str(workspace.check().problems)
    (project / "pytest.ini").write_text("[pytest]\npython_functions = check_*\n")
    assert workspace.check().problems == []


PARAMETRIZED = textwrap.dedent(
    """
    import pytest

    @pytest.mark.parametrize("load", [1, 2], ids=["light", "full"])
    def test_load(load, temp=25, verify=None):
        pass
    """
)


@pytest.mark.parametrize("name", ["load", "temp", "zz"])
def test_a_sweep_of_a_test_with_parametrize_ids_is_not_judged(tmp_path: Path, name: str) -> None:
    files = {
        "tests/test_load.py": PARAMETRIZED,
        "profiles/p.yaml": f"steps:\n  test_load: {{sweeps: [{{{name}: [1, 2, 3]}}]}}\n",
    }
    result = _results(_project(tmp_path, files), "profiles/p.yaml")["profiles/p.yaml"]
    assert (result.status, result.errors) == ("passed", [])
    assert [v.total for v in result.vectors] == [None]


def _notes(root: Path, profile: str, project: str = "name: demo\n") -> list[str]:
    phases = "phases:\n  production: {}\n"
    files = {"profiles/p.yaml": profile, "testerkit.yaml": project + phases}
    result = _results(_project(root, files), "profiles/p.yaml")["profiles/p.yaml"]
    assert result.errors == []
    return [line for line in result.previews if "does not run with" in line]


@pytest.mark.parametrize(
    ("body", "named"),
    [
        ("mock_instruments: true\n", "mock instruments"),
        ("use_auto_answers: true\n", "auto answers"),
        ("steps:\n  rail: {mocks: [{target: a.b, return_value: 1}]}\n", "steps.rail.mocks"),
    ],
)
def test_a_stand_in_the_phase_refuses_is_a_note(tmp_path: Path, body: str, named: str) -> None:
    (note,) = _notes(tmp_path, f"sequence: buck\ntest_phase: production\n{body}")
    assert note.startswith("note: ") and "'production'" in note and named in note


@pytest.mark.parametrize(
    "profile",
    [
        "sequence: buck\nmock_instruments: true\nuse_auto_answers: true\n",
        "sequence: buck\ntest_phase: development\nmock_instruments: true\n",
        "sequence: buck\ntest_phase: production\nmock_instruments: false\n",
    ],
)
def test_no_note_where_the_run_accepts_the_stand_ins(tmp_path: Path, profile: str) -> None:
    assert _notes(tmp_path, profile) == []


def test_mocks_the_project_turns_on_are_noted_for_a_production_profile(tmp_path: Path) -> None:
    project = "name: demo\nmock_instruments: true\n"
    (note,) = _notes(tmp_path, "sequence: buck\ntest_phase: production\n", project)
    assert "mock instruments" in note


@pytest.mark.parametrize(
    ("project", "profile", "warned"),
    [
        ("name: demo\n", "on_fail: stop\n", True),
        ("name: demo\ndefault_sequence: buck\n", "on_fail: stop\n", False),
        ("name: demo\ndefault_sequence: buck\n", "on_fail: stop\nsteps:\n  test_vin: {}\n", True),
        ("name: demo\n", "sequence: buck\non_fail: stop\n", False),
    ],
)
def test_a_setting_for_a_sequence_without_one_is_a_warning(
    tmp_path: Path, project: str, profile: str, warned: bool
) -> None:
    root = _project(tmp_path, {"testerkit.yaml": project, "profiles/p.yaml": profile})
    result = _results(root, "profiles/p.yaml")["profiles/p.yaml"]
    said = "warning: `on_fail` needs a sequence: a run of this profile without one is refused"
    assert (result.errors, any(line.startswith(said) for line in result.previews)) == ([], warned)
