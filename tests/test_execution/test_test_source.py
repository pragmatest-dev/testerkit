"""The editors check a project by reading its test code, never by running it.

Project folders under ``tmp_path``; no daemon is started.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from textwrap import dedent

import pytest

from testerkit.cli.validate import ValidationReport, validate_project
from testerkit.editing import Workspace
from testerkit.execution.test_source import (
    Argument,
    arguments_of,
    functions_in,
    module_file,
    source_loader,
)

_STATION = "instruments:\n  dmm:\n    type: dmm\n    mock: true\n"

_TESTS = '''
import pytest

pytestmark = [pytest.mark.filterwarnings("ignore")]


def test_plain():
    """Nothing to give.

    Second line.
    """


def test_args(measure, load, vin=12):
    pass


def test_vectors(vectors, vin=1.0):
    pass


@pytest.mark.testerkit_sweeps([{"vin": [1, 2, 3]}])
def test_swept(vin, load=1):
    pass


@pytest.mark.parametrize("temp", [25, pytest.param(85)])
def test_parametrized(temp):
    pass


@pytest.mark.parametrize("temp", [pytest.param(25, id="cold")])
def test_named_row(temp):
    pass


@pytest.mark.testerkit_params(load=5)
def test_marked_param(load):
    pass


@pytest.mark.testerkit_limits(v={"low": 1, "high": 2, "unit": "V"})
@pytest.mark.testerkit_sweeps([{"vin": [5]}])
@pytest.mark.testerkit_sweeps([{"load": [-1, 1]}])
def test_stacked(verify, vin, load):
    pass


@pytest.mark.testerkit_prompts(ask={"message": "ok?", "prompt_type": "confirm"})
def test_asks(prompt):
    pass


class TestGroup:
    pytestmark = [pytest.mark.testerkit_params(load=3)]

    @pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])
    def test_method(self, load, vin=2):
        pass

    @staticmethod
    def test_static(vin=2):
        pass


def wake(dmm):
    pass


def judge(verify):
    pass
'''


def _step(test: str, more: str = "", name: str = "a", kind: str = "test") -> str:
    return f"  - name: {name}\n    {kind}: tests/test_a.py::{test}\n{more}"


def _steps(*steps: str, head: str = "") -> str:
    return f"{head}steps:\n{''.join(steps)}"


_SEQUENCES = {
    "params": _steps(_step("test_args", "    params: {load: 1, vin: 5}\n")),
    "unknown_param": _steps(_step("test_args", "    params: {nope: 1}\n")),
    "wrong_type": _steps(_step("test_args", "    params: {load: 1, vin: high}\n")),
    "sweeps": _steps(
        _step("test_args", "    sweeps:\n      - load: [1, 2]\n      - vin: [3, 4, 5]\n")
    ),
    "code_sweeps": _steps(_step("test_swept")),
    "replaced": _steps(_step("test_swept", "    params: {vin: 2}\n")),
    "parametrize": _steps(_step("test_parametrized")),
    "parametrize_id": _steps(_step("test_named_row")),
    "stacked": _steps(_step("test_stacked")),
    "code_params": _steps(_step("test_marked_param")),
    "method": _steps(_step("TestGroup::test_method")),
    "static_method": _steps(_step("TestGroup::test_static", "    params: {vin: 4}\n")),
    "method_unknown": _steps(_step("TestGroup::test_method", "    params: {nope: 1}\n")),
    "no_function": _steps(_step("test_gone")),
    "no_class": _steps(_step("TestGone::test_method")),
    "no_method": _steps(_step("TestGroup::test_gone")),
    "no_file": _steps("  - name: a\n    test: tests/test_gone.py::test_a\n"),
    "no_module": _steps("  - name: a\n    test: no_such_package.tests::test_a\n"),
    "loop": _steps(
        _step("test_args", "    params: {load: {param: rail}}\n"),
        head="params: {rail: 1}\nsweeps:\n  - rail: [1, 2]\n",
    ),
    "inner": _steps(_step("test_swept")),
    "call": _steps("  - name: c\n    sequence: inner\n    sweeps: []\n"),
    "roles": _steps(_step("wake", "    roles: {dmm: dmm}\n", kind="action")),
    "no_role": _steps(_step("wake", "    roles: {dmm: scope}\n", kind="action")),
    "judging_action": _steps(_step("judge", kind="action")),
    "requires_later": _steps(
        _step("test_plain", "    requires: [b]\n"), _step("test_plain", name="b")
    ),
    "limits": _steps(
        _step(
            "test_swept",
            "    limits:\n      v:\n        unit: V\n        bands:\n"
            "          - {when: {vin: 1}, low: 0, high: 1}\n        low: 0\n        high: 5\n",
        )
    ),
    "limit_no_source": _steps(
        _step(
            "test_plain",
            "    limits:\n      v:\n        unit: V\n        bands:\n"
            "          - {when: {vin: 1}, low: 0, high: 1}\n",
        )
    ),
    "prompt_answer": _steps(_step("test_asks", "    auto_answers: {ask: true}\n")),
    "no_prompt": _steps(_step("test_plain", "    auto_answers: {ask: true}\n")),
}


def _project(root: Path, sequences: Mapping[str, str], files: Mapping[str, str]) -> Path:
    texts = {
        "testerkit.yaml": "name: reading\n",
        "stations/st.yaml": _STATION,
        **{f"sequences/{name}.yaml": text for name, text in sequences.items()},
        **files,
    }
    for name, text in texts.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _said(report: ValidationReport) -> dict[str, tuple[str, list[str], list[str]]]:
    return {Path(f.file).name: (f.status, f.errors, f.previews) for f in report.files}


def test_a_check_does_not_run_the_test_file(tmp_path: Path) -> None:
    ran = tmp_path / "ran"
    source = f"open({str(ran)!r}, 'w').close()\n\ndef test_a():\n    pass\n"
    root = _project(tmp_path, {"s": _steps(_step("test_a"))}, {"tests/test_a.py": source})
    assert Workspace(root).problems() == []
    assert not ran.exists()


def test_reading_and_importing_say_the_same(tmp_path: Path) -> None:
    root = _project(tmp_path, _SEQUENCES, {"tests/test_a.py": dedent(_TESTS)})
    imported = _said(validate_project(root))
    read = _said(validate_project(root, load_test=source_loader(root)))
    for file, said in imported.items():
        assert read[file] == said, file
    # The table holds both kinds, so equal answers are not two empty ones.
    assert imported["params.yaml"][0] == "passed" and imported["sweeps.yaml"][2]
    assert imported["unknown_param.yaml"][0] == imported["no_method.yaml"][0] == "failed"


def test_a_syntax_error_is_a_problem_of_the_step_that_names_it(tmp_path: Path) -> None:
    sequences = {
        "bad": _steps("  - name: broken\n    test: tests/test_b.py::test_b\n"),
        "good": _steps(_step("test_a")),
        "faulty": _steps(_step("test_a", "    params: {nope: 1}\n")),
    }
    files = {"tests/test_a.py": "def test_a():\n    pass\n", "tests/test_b.py": "def test_b(:\n"}
    found = {
        Path(p.file).name: p for p in Workspace(_project(tmp_path, sequences, files)).problems()
    }
    assert set(found) == {"bad.yaml", "faulty.yaml"}
    assert found["bad.yaml"].field == "steps.broken.test"
    assert "tests/test_b.py does not import" in found["bad.yaml"].problem
    assert "test_b.py, line 1" in found["bad.yaml"].problem


_BANDS = (
    "    limits:\n      v:\n        unit: V\n        bands:\n"
    "          - {when: {vin: 1}, low: 0, high: 1}\n"
)

# What reading cannot see: each is fine when run, so none may be reported.
_UNSEEN = {
    "default": ('def test_a(vin=float("5")):\n    pass\n', "    params: {vin: high}\n"),
    "sweep": (
        'import pytest\nV = [1]\n\n@pytest.mark.testerkit_sweeps([{"vin": V}])\n'
        "def test_a(vin):\n    pass\n",
        _BANDS,
    ),
    "params": (
        "import pytest\nV = 1\n\n@pytest.mark.testerkit_params(vin=V)\n"
        "def test_a(vin):\n    pass\n",
        _BANDS,
    ),
    "prompts": (
        'import pytest\nASK = {"message": "ok?"}\n\n@pytest.mark.testerkit_prompts(ask=ASK)\n'
        "def test_a():\n    pass\n",
        "    auto_answers: {ask: true}\n",
    ),
    "alias": (
        'import pytest\nloop = pytest.mark.testerkit_sweeps([{"vin": [1]}])\n\n@loop\n'
        "def test_a(vin):\n    pass\n",
        _BANDS,
    ),
    "wrapper": (
        "def given(f):\n    def wrapped(vin=1):\n        f()\n    return wrapped\n\n"
        "@given\ndef test_a():\n    pass\n",
        "    params: {vin: 2}\n",
    ),
    "module_mark": (
        'import pytest\nV = [1]\npytestmark = pytest.mark.testerkit_sweeps([{"vin": V}])\n\n'
        "def test_a(vin):\n    pass\n",
        _BANDS,
    ),
    "made": (
        "def make():\n    def test(vin=1):\n        pass\n    return test\n\ntest_a = make()\n",
        "    params: {vin: 2}\n",
    ),
    "vectors": (
        'import pytest\nV = [1]\n\n@pytest.mark.testerkit_sweeps([{"vin": V}])\n'
        "def test_a(vectors):\n    pass\n",
        "    params: {vin: 2}\n",
    ),
    "conditional": (
        "try:\n    def test_a(vin=1):\n        pass\nexcept ImportError:\n    test_a = None\n",
        "    params: {vin: 2}\n",
    ),
}


@pytest.mark.parametrize("case", _UNSEEN)
def test_what_cannot_be_read_is_never_a_fault(tmp_path: Path, case: str) -> None:
    source, more = _UNSEEN[case]
    sequence = _steps(_step("test_a", more))
    root = _project(tmp_path, {"s": sequence}, {"tests/test_a.py": source})
    report = validate_project(root, load_test=source_loader(root))
    assert report.failed == 0, _said(report)


def test_an_inherited_or_imported_test_is_not_a_fault(tmp_path: Path) -> None:
    files = {
        "tests/helpers.py": "def test_shared(vin=1):\n    pass\n\nclass Base:\n"
        "    def test_m(self):\n        pass\n",
        "tests/test_a.py": "from helpers import Base, test_shared\n\n"
        "class TestIt(Base):\n    pass\n",
    }
    sequence = _steps(
        _step("test_shared", "    params: {vin: 2}\n"), _step("TestIt::test_m", name="b")
    )
    root = _project(tmp_path, {"s": sequence}, files)
    report = validate_project(root, load_test=source_loader(root))
    assert report.failed == 0, _said(report)


def test_how_each_argument_is_given(tmp_path: Path) -> None:
    files = {
        "conftest.py": "import pytest\n\n@pytest.fixture\ndef rail():\n    return 1\n",
        "tests/test_a.py": "def test_a(vin, verify, tmp_path, request, rail, dmm, psu, load, "
        "on=True, gain=1 + 1, *args):\n    pass\n",
    }
    root = _project(tmp_path, {}, files)
    (function,) = functions_in(root / "tests/test_a.py")
    assert (function.name, function.class_name, function.line) == ("test_a", None, 1)
    found = arguments_of(function, root, given=["vin"], roles=["psu"], station_roles=["dmm"])
    assert {a.name: a.kind for a in found} == {
        "vin": "value",
        "verify": "fixture",
        "tmp_path": "fixture",
        "request": "fixture",
        "rail": "fixture",
        "dmm": "role",
        "psu": "role",
        "load": "unknown",
        "on": "value",
        "gain": "value",
    }
    assert found[-2:] == [
        Argument(name="on", default=True, default_text="True", kind="value"),
        Argument(name="gain", default=None, default_text="1 + 1", kind="value"),
    ]


def test_the_first_docstring_line(tmp_path: Path) -> None:
    root = _project(tmp_path, {}, {"tests/test_a.py": dedent(_TESTS)})
    docs = {f.name: f.doc for f in functions_in(root / "tests/test_a.py")}
    assert docs["test_plain"] == "Nothing to give." and docs["test_args"] == ""


def test_a_module_is_found_without_importing_its_packages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {
        "outer_ns/inner_ns/test_a.py": "def test_a():\n    pass\n",
        "raising_pkg/__init__.py": "raise RuntimeError('imported')\n",
        "raising_pkg/test_a.py": "",
    }
    root = _project(tmp_path, {}, files)
    monkeypatch.syspath_prepend(str(root))
    for module in ("outer_ns.inner_ns.test_a", "raising_pkg.test_a"):
        assert module_file(module, root) == root / f"{module.replace('.', '/')}.py"
    with pytest.raises(LookupError, match="No module named 'raising_pkg.gone'"):
        module_file("raising_pkg.gone", root)
