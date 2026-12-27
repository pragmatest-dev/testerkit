"""The names a test measures: read from its code, joined with the ones in past results."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from textwrap import dedent
from uuid import uuid4

import pytest

from testerkit.analysis import measured_names as module
from testerkit.analysis.measured_names import (
    MeasuredName,
    measured_names,
    names_in_code,
    recorded_names,
)
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from tests.test_read_models import _Meas, _synthetic_run


def _write(root: Path, source: str, path: str = "test_a.py") -> None:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(dedent(source), encoding="utf-8")


def _found(root: Path, source: str, test: str = "test_a.py::test_a") -> list[tuple[str, int]]:
    _write(root, source)
    return [(n.name, n.line) for n in names_in_code(root, test).names]


def test_plain_context_and_module_calls_in_order_each_once(tmp_path: Path) -> None:
    source = """\
        def test_a(context, verify, measure):
            verify("a", 1)
            measure("b", 2); context.verify("c", 3)
            context.measure(name="d", value=4)
            testerkit.verify(name="e", value=5)
            testerkit.measure("a", 6)
    """
    assert _found(tmp_path, source) == [("a", 2), ("b", 3), ("c", 3), ("d", 4), ("e", 5)]
    assert names_in_code(tmp_path, "test_a.py::test_a").has_built_names is False


def test_method_of_another_object_does_not_count(tmp_path: Path) -> None:
    source = """\
        def test_a(dmm, psu, self_like):
            dmm.measure("DCV")
            psu.verify("x")
            self_like.context.measure("y")
    """
    assert _found(tmp_path, source) == []


def test_namespace_prefixes_the_name(tmp_path: Path) -> None:
    source = """\
        def test_a(verify, where):
            verify("v", 1, namespace="psu")
            verify("w", 1, namespace=None)
    """
    assert _found(tmp_path, source) == [("psu.v", 2), ("w", 3)]
    assert names_in_code(tmp_path, "test_a.py::test_a").has_built_names is False


@pytest.mark.parametrize(
    "call",
    [
        "verify(rail, 1)",
        'verify(f"v_{rail}", 1)',
        'verify("v", 1, namespace=rail)',
        "verify(*rail)",
        "measure(**rail)",
    ],
)
def test_a_name_built_while_running_is_reported(tmp_path: Path, call: str) -> None:
    _write(tmp_path, f"def test_a(rail):\n    verify('known', 1)\n    {call}\n")
    result = names_in_code(tmp_path, "test_a.py::test_a")
    assert [n.name for n in result.names] == ["known"]
    assert result.has_built_names is True


def test_follows_functions_of_the_same_file_without_looping(tmp_path: Path) -> None:
    source = """\
        from helpers import elsewhere

        def deep(x):
            verify("deep", x)
            shallow(x)

        def shallow(x):
            measure("shallow", x)
            deep(x)

        def unused():
            verify("unused", 1)

        def test_a(obj):
            verify("first", 1)
            shallow(1)
            elsewhere()
            obj.unused()
    """
    assert _found(tmp_path, source) == [("deep", 4), ("shallow", 8), ("first", 15)]


def test_class_method(tmp_path: Path) -> None:
    source = """\
        def helper():
            verify("from_helper", 1)

        class TestRail:
            def test_a(self, verify):
                verify("in_method", 1)
                helper()

            def test_b(self, verify):
                verify("other", 1)
    """
    assert _found(tmp_path, source, "test_a.py::TestRail::test_a") == [
        ("from_helper", 2),
        ("in_method", 6),
    ]


def test_dotted_reference_and_nothing_is_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = f"pkg_{uuid4().hex}"
    _write(tmp_path, "", f"{package}/__init__.py")
    _write(
        tmp_path,
        "raise RuntimeError('imported')\n\ndef test_a():\n    verify('v', 1)\n",
        f"{package}/mod.py",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    for ref in (f"{package}.mod::test_a", f"{package}/mod.py::test_a"):
        result = names_in_code(tmp_path, ref)
        assert [n.name for n in result.names] == ["v"], result.problem


@pytest.mark.parametrize(
    ("ref", "says"),
    [
        ("missing.py::test_a", "no file missing.py"),
        ("no_such_module::test_a", "no module no_such_module"),
        ("no_such_package.mod::test_a", "no_such_package"),
        ("test_a.py::test_missing", "no function 'test_missing'"),
        ("test_a.py::TestMissing::test_a", "no class 'TestMissing'"),
        ("test_a.py", "no test named"),
        ("broken.py::test_a", "syntax error on line 1"),
    ],
)
def test_what_cannot_be_read_says_why(tmp_path: Path, ref: str, says: str) -> None:
    _write(tmp_path, "def test_a():\n    pass\n")
    _write(tmp_path, "def test_a(:\n", "broken.py")
    result = names_in_code(tmp_path, ref)
    assert result.names == []
    assert result.problem is not None and says in result.problem


def _record(step_path: str, names: list[str], sequence_id: str | None = None) -> None:
    path, _ = _synthetic_run(
        Path("."),
        [_Meas(name=name, step_path=step_path) for name in names],
        started=datetime(2026, 9, 26, 10, 0, tzinfo=UTC),
        part=f"PN-MN-{uuid4().hex[:8]}",
        output_dir=resolve_data_dir() / "runs" / "test-measured-names",
        sequence_id=sequence_id,
    )
    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
    finally:
        notifier.close()


def test_past_results_by_step_and_sequence() -> None:
    step = f"step-{uuid4().hex}"
    _record(step, ["b", "a"], sequence_id="seq-1")
    _record(step, ["c"], sequence_id="seq-2")
    _record(step, ["bare"])
    _record(f"other-{step}", ["elsewhere"], sequence_id="seq-1")
    assert recorded_names(step) == ["a", "b", "bare", "c"]
    assert recorded_names(step, "seq-1") == ["a", "b"]
    assert recorded_names(step, "seq-none") == []


def test_joins_code_and_results(tmp_path: Path) -> None:
    step = f"step-{uuid4().hex}"
    _record(step, ["both", "old"])
    source = "def test_a(n):\n    verify('new', 1)\n    verify('both', 1)\n    verify(n, 1)\n"
    _write(tmp_path, source)
    result = measured_names(tmp_path, "test_a.py::test_a", step)
    assert result.names == [
        MeasuredName(name="new", found="code", line=2),
        MeasuredName(name="both", found="both", line=3),
        MeasuredName(name="old", found="results", line=None),
    ]
    assert result.has_built_names is True
    assert result.problem is None


def test_code_names_come_back_when_the_store_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken() -> None:
        raise OSError("no store")

    monkeypatch.setattr(module, "MeasurementsQuery", broken)
    _write(tmp_path, "def test_a():\n    verify('v', 1)\n")
    result = measured_names(tmp_path, "test_a.py::test_a", "test_a")
    assert result.names == [MeasuredName(name="v", found="code", line=2)]


def test_the_limit_a_call_hands_in(tmp_path: Path) -> None:
    source = """\
        def test_a(verify, measure):
            verify("a", 1, limit=Limit(low=1, high=2), unit="V")
            verify("b", 1, {"low": -1})
            verify("c", 1, limit=spec_limit)
            verify("d", 1, limit=Limit(low=1, comparator="GT"))
            measure("e", 1)
            measure("f", 1); verify("f", 1)
    """
    _write(tmp_path, source)
    found = {n.name: n for n in names_in_code(tmp_path, "test_a.py::test_a").names}
    assert {n: (c.judged, c.own_limit, c.limit) for n, c in found.items()} == {
        "a": (True, True, {"unit": "V", "low": 1, "high": 2}),
        "b": (True, True, {"low": -1}),
        "c": (True, True, None),
        "d": (True, True, None),
        "e": (False, False, None),
        "f": (True, False, None),
    }
