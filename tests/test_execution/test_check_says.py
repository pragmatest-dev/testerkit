"""What the shared check of a sequence says to ``validate``, a run and the editors.

Project folders under ``tmp_path``; no daemon is started.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest

from testerkit import editing
from testerkit.cli.validate import FileResult, validate_project
from testerkit.editing import SetValue, Workspace
from testerkit.execution.sequence import StepVectors, SweepLevel, VectorTerm
from testerkit.execution.test_source import source_loader

_TESTS = """def test_need(measure, load, vin=12):
    pass


def test_vectors(vectors):
    pass


def test_dmm(dmm, rail=1):
    pass
"""


def _project(root: Path, sequences: Mapping[str, str], files: Mapping[str, str] = {}) -> Path:
    texts = {
        "testerkit.yaml": "name: says\n",
        "stations/st.yaml": "instruments:\n  dmm:\n    type: dmm\n    mock: true\n",
        "tests/test_a.py": _TESTS,
        **{f"sequences/{name}.yaml": text for name, text in sequences.items()},
        **files,
    }
    for name, text in texts.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _step(more: str = "", test: str = "test_need", name: str = "b", word: str = "steps") -> str:
    return f"{word}:\n  - name: {name}\n    test: tests/test_a.py::{test}\n{more}"


def _results(root: Path, *, read: bool) -> dict[str, FileResult]:
    report = validate_project(root, load_test=source_loader(root) if read else None)
    return {Path(f.file).stem: f for f in report.files if f.file.startswith("sequences")}


@pytest.mark.parametrize("read", [False, True])
def test_an_argument_with_no_value_is_a_warning(tmp_path: Path, read: bool) -> None:
    root = _project(tmp_path, {"s": _step(), "ok": _step(test="test_dmm")})
    found = _results(root, read=read)
    assert found["s"].status == found["ok"].status == "passed"
    assert found["s"].previews == [
        "warning: step 'b': argument `load` of `tests/test_a.py::test_need` gets no value, and "
        "no fixture with that name was found; give it one under the step's `params:` (arguments: "
        "measure, load, vin), or give it a default in the test"
    ]
    assert found["ok"].previews == []


def test_a_fixture_of_a_conftest_is_not_warned_about(tmp_path: Path) -> None:
    conftest = "import pytest\n\n@pytest.fixture\ndef load():\n    return 1\n"
    root = _project(tmp_path, {"s": _step()}, {"tests/conftest.py": conftest})
    assert _results(root, read=False)["s"].previews == []


@pytest.mark.parametrize("given", ["params: {load: 1}", "sweeps: [{load: [1, 2]}]"])
def test_a_value_the_default_profile_gives_is_not_warned_about(tmp_path: Path, given: str) -> None:
    call = "steps:\n  - {name: c, sequence: s}\n"
    profile = f"sequence: caller\nsteps:\n  c/b: {{{given}}}\n"
    root = _project(
        tmp_path,
        {"s": _step(), "caller": call},
        {"testerkit.yaml": "name: x\ndefault_profile: dev\n", "profiles/dev.yaml": profile},
    )
    found = _results(root, read=False)
    assert found["caller"].previews == []
    assert found["s"].previews  # run by itself it still has no value


@pytest.mark.parametrize("word", ["main", "steps"])
def test_a_sweep_the_test_does_not_take_is_a_fault(tmp_path: Path, word: str) -> None:
    more = "    params: {load: 1}\n    sweeps:\n      - zz: [1, 2]\n"
    takes = _step("    sweeps:\n      - zz: [1, 2]\n", test="test_vectors")
    root = _project(tmp_path, {"s": _step(more, word=word), "walks": takes})
    found = _results(root, read=True)
    (problem,) = found["s"].problems
    assert problem.field == f"{word}.b.sweeps.zz"
    assert problem.problem == "step 'b': `tests/test_a.py::test_need` has no argument `zz`"
    assert found["walks"].status == "passed"


@pytest.mark.parametrize(
    ("sequence", "field"),
    [
        (_step("    params: {load: 1}\n    sweeps:\n      - load: []\n"), "steps.b.sweeps.load"),
        (
            "params: {r: []}\n" + _step("    sweeps:\n      - load: {param: r}\n", word="main"),
            "main.b.sweeps.load",
        ),
        (
            "setup:\n  - name: q\n    prompt: {message: 'at {t}', prompt_type: confirm}\n"
            "    sweeps:\n      - t: []\nsteps: []\n",
            "setup.q.sweeps.t",
        ),
    ],
)
def test_an_empty_sweep_is_refused(tmp_path: Path, sequence: str, field: str) -> None:
    (problem,) = _results(_project(tmp_path, {"s": sequence}), read=True)["s"].problems
    name = field.rsplit(".", 1)[1]
    assert problem.field == field
    assert problem.problem == f"step {field.split('.')[1]!r}: the sweep of `{name}` has no values"
    assert problem.fix == f"give `{name}` a value, or remove the sweep"


@pytest.mark.parametrize(
    ("sequence", "field"),
    [
        (
            _step("    params: {load: 1}\n    sweeps:\n      - {load: [1, 2], vin: [1]}\n"),
            "steps.b.sweeps.0",
        ),
        (
            _step("    sweeps:\n      - load: {linear: {start: 0, stop: 1}}\n"),
            "steps.b.sweeps.load",
        ),
        (
            "params: {r: 5}\n" + _step("    sweeps:\n      - load: {param: r}\n"),
            "steps.b.sweeps.load",
        ),
        (
            "steps:\n  - name: q\n    prompt: {message: 'at {t}', prompt_type: confirm}\n",
            "steps.q.prompt.message",
        ),
        (
            "main:\n  - {name: a, test: 'tests/test_a.py::test_dmm', nope: 1}\n",
            "main.a.nope",
        ),
    ],
)
def test_a_fault_of_a_step_names_it_one_way(tmp_path: Path, sequence: str, field: str) -> None:
    (problem,) = _results(_project(tmp_path, {"s": sequence}), read=True)["s"].problems
    assert problem.field is not None
    assert problem.field.startswith(field), problem.field


def test_code_read_in_part_gives_no_fault_from_the_part_not_read(tmp_path: Path) -> None:
    source = (
        'import pytest\nV = [1]\n\n@pytest.mark.testerkit_sweeps([{"load": V}])\n'
        "def test_a(load):\n    pass\n\n"
        "@pytest.mark.testerkit_params(load=V)\ndef test_b(load):\n    pass\n"
    )
    sequence = (
        "steps:\n  - {name: a, test: 'tests/test_p.py::test_a'}\n"
        "  - {name: b, test: 'tests/test_p.py::test_b'}\n"
    )
    root = _project(tmp_path, {"s": sequence}, {"tests/test_p.py": source})
    result = _results(root, read=True)["s"]
    assert (result.status, result.previews) == ("passed", [])
    assert [(v.step, v.total) for v in result.vectors] == [("a", None), ("b", None)]


_PASSES = "params: {top: 2, a: 1}\nsweeps:\n  - top: [2, 4]\n" + _step(
    "    sweeps:\n      - load: {linear: {start: 0, stop: {param: top}, step: 1}}\n",
    name="a",
)
_PRODUCT = _step("    sweeps:\n      - load: [1, 2]\n      - vin: [3, 4, 5]\n", name="a")


def test_the_counts_are_models_and_the_printed_lines_are_the_same(tmp_path: Path) -> None:
    root = _project(tmp_path, {"passes": _PASSES, "product": _PRODUCT})
    found = _results(root, read=True)
    ramp = "{linear: {start: 0, stop: {param: 'top'}, step: 1}}"
    assert found["passes"].previews == [
        "a: top(2) = [2, 4]",
        f"a: load(3) = {ramp} = [0, 1, 2] (top=2)",
        f"a: load(5) = {ramp} = [0, 1, 2, 3, 4] (top=4)",
        "a: 8 vectors = 3 (top=2) + 5 (top=4)",
        "warning: param `a` is declared but no step uses it; remove it from `params:`, or use "
        "it in a step",
    ]
    (passes,) = found["passes"].vectors
    assert (passes.step, passes.total) == ("a", 8)
    assert [(lv.names, lv.count) for lv in passes.levels] == [(["top"], 2), (["load"], None)]
    assert passes.terms == [
        VectorTerm(count=3, outer={"top": 2}),
        VectorTerm(count=5, outer={"top": 4}),
    ]
    assert found["product"].previews == [
        "a: load(2) = [1, 2]",
        "a: vin(3) = [3, 4, 5]",
        "a: 6 vectors = load(2) × vin(3)",
    ]
    (product,) = found["product"].vectors
    assert (product.total, product.terms) == (6, [])
    assert [(lv.names, lv.count) for lv in product.levels] == [(["load"], 2), (["vin"], 3)]
    assert isinstance(product, StepVectors) and isinstance(product.levels[0], SweepLevel)


def test_check_gives_problems_warnings_and_counts_from_one_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _project(tmp_path, {"s": _step(), "p": _PRODUCT})
    runs = []
    validate = editing.validate_project
    monkeypatch.setattr(
        editing, "validate_project", lambda *a, **k: runs.append(1) or validate(*a, **k)
    )
    work = Workspace(root)
    work.change("e", [SetValue(kind="sequence", id="s", path=("steps", 0, "name"), value="c")])
    result = work.check()
    assert result.problems == []
    (warning,) = result.warnings["sequences/s.yaml"]
    assert (warning.step, warning.argument) == ("c", "load")
    assert warning.line().startswith("warning: step 'c': argument `load`")
    assert [v.total for v in result.vectors["sequences/p.yaml"]] == [6]
    assert len(runs) == 2  # with the change, and the files as they were
    for name in ("d", "e"):
        runs.clear()
        work.change("e", [SetValue(kind="sequence", id="s", path=("steps", 0, "name"), value=name)])
        work.check()
        assert len(runs) == 1


def test_a_check_without_changes_answers_the_first_edit_with_one_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = Workspace(_project(tmp_path, {"s": _PRODUCT}))
    work.open("sequence", "s")
    work.check()
    runs = []
    validate = editing.validate_project
    monkeypatch.setattr(
        editing, "validate_project", lambda *a, **k: runs.append(1) or validate(*a, **k)
    )
    work.change("e", [SetValue(kind="sequence", id="s", path=("steps", 0, "name"), value="c")])
    work.check()
    assert len(runs) == 1


def _existed(work: Workspace) -> dict[str, bool]:
    return {p.file: p.existed_before for p in work.check().problems}


_OUTSIDE = {
    "a config file": ("sequences/other.yaml", "steps:\n  - {name: a, nope: 1}\n"),
    "a test file": ("tests/test_o.py", "def test_o(:\n"),
    "a new conftest": ("tests/conftest.py", "import pytest\n"),
    "a test file outside the project": ("../out.py", "def test_o(:\n"),
}


@pytest.mark.parametrize("case", _OUTSIDE)
def test_an_edit_by_another_program_is_noticed(tmp_path: Path, case: str) -> None:
    name, broken = _OUTSIDE[case]
    target = "../out.py" if name == "../out.py" else "tests/test_o.py"
    root = _project(
        tmp_path / "p",
        {"s": _PRODUCT, "other": f"steps:\n  - {{name: a, test: '{target}::test_o'}}\n"},
        {"tests/test_o.py": "def test_o():\n    pass\n"},
    )
    (tmp_path / "out.py").write_text("def test_o():\n    pass\n")
    work = Workspace(root)
    work.change("e", [SetValue(kind="sequence", id="s", path=("steps", 0, "name"), value="c")])
    assert _existed(work) == {}
    (root / name).write_text(broken)
    if case == "a new conftest":
        assert work.check().problems == []
        return
    # The problem is of a file the changes did not make: it was there before them.
    (existed,) = _existed(work).values()
    assert existed


@pytest.mark.parametrize("act", ["save", "discard"])
def test_save_and_discard_forget_the_kept_answer(tmp_path: Path, act: str) -> None:
    work = Workspace(_project(tmp_path, {"s": _PRODUCT}))
    work.change("e", [SetValue(kind="sequence", id="s", path=("steps", 0, "name"), value="c")])
    work.check()
    assert work._before is not None
    getattr(work, act)()
    assert work._before is None


_DRIVER = """open({marker!r}, "w").close()


class Dmm:
    pass
"""


@pytest.mark.parametrize(
    ("driver", "problem"),
    [
        ("drivers.dmm.Dmm", None),
        ("json.decoder.JSONDecoder", None),
        ("json.decoder.Nope", None),
        ("drivers.star.Anything", None),
        ("drivers.dmm.Nope", "module 'drivers.dmm' has no attribute 'Nope'"),
        ("drivers.gone.Dmm", "No module named 'drivers.gone'"),
        ("no_such_package.Dmm", "No module named 'no_such_package'"),
    ],
)
def test_a_station_driver_is_read_not_run(tmp_path: Path, driver: str, problem: str | None) -> None:
    marker = tmp_path / "ran"
    station = f"instruments:\n  dmm:\n    type: dmm\n    driver: {driver}\n    resource_name: X\n"
    root = _project(
        tmp_path,
        {},
        {
            "stations/st.yaml": station,
            "drivers/__init__.py": "",
            "drivers/dmm.py": _DRIVER.format(marker=str(marker)),
            "drivers/star.py": "from json import *\n",
        },
    )
    found = Workspace(root).check().problems
    assert not marker.exists()
    if problem is None:
        assert found == []
        return
    (said,) = found
    assert said.problem == f"driver {driver!r} could not be loaded: {problem}"
    # The command line imports, and says the same.
    (imported,) = [p for f in validate_project(root).files for p in f.problems]
    assert imported.problem == said.problem
