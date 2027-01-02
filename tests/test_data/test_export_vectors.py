"""HDF5 and MDF4 keep every vector and the last of repeated readings (Y349); JSON keeps all.

Real pytest runs, exported by ``testerkit export`` and read back with h5py and asammdf.
"""

from __future__ import annotations

import json
import textwrap
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from click.testing import CliRunner

from testerkit.analysis.runs_query import RunsQuery
from testerkit.cli import main
from testerkit.data import (
    subscribers as _exporters,  # noqa: F401  (before pytester snapshots modules)
)
from testerkit.data.data_dir import resolve_data_dir
from tests.test_execution.inner_run import run_file
from tests.test_execution.run_file_support import wait_for_run_file

pytest.importorskip("h5py")
pytest.importorskip("asammdf")

import h5py  # pyright: ignore[reportMissingImports]  # noqa: E402
from asammdf import MDF  # pyright: ignore[reportMissingImports]  # noqa: E402

pytest_plugins = ["pytester"]


def _run(pytester: pytest.Pytester, body: str) -> str:
    """Run *body* as a test file and give the session's ID once its run has ended."""
    session_id = str(uuid4())
    test_file = pytester.path / f"test_{session_id[:8]}.py"
    test_file.write_text(textwrap.dedent(body))
    result = run_file(pytester, test_file, session_id=session_id)
    assert result.ret == 0, result.stdout.str() + result.stderr.str()
    wait_for_run_file(session_id=session_id)
    with RunsQuery() as runs:
        assert runs.list_for_session(session_id)
    return session_id


def _export(session_id: str, fmt: str, out: Path) -> tuple[Path, list[str]]:
    """The file that ``testerkit export`` writes, and the lines it says after it."""
    args = ["export", session_id, "-f", fmt, "-o", str(out / fmt)]
    result = CliRunner().invoke(main, [*args, "--data-dir", str(resolve_data_dir())])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    at = next(i for i, line in enumerate(lines) if line.startswith("Exported: "))
    return Path(lines[at].removeprefix("Exported: ")), lines[at + 1 :]


def _hdf5(path: Path, step: str) -> dict[str, dict[str, Any]]:
    """Each vector of *step*: its attributes, and by name each reading's value."""
    vectors: dict[str, dict[str, Any]] = {}
    with h5py.File(path, "r") as f:
        for number, vector in f[f"steps/{step}/vectors"].items():  # pyright: ignore
            found = dict(vector.attrs)
            for name, dataset in vector["measurements"].items():
                found[name] = dataset[()]
            vectors[number] = found
    return vectors


def _json(session_id: str, out: Path, step: str) -> list[tuple[int, int, dict, dict]]:
    """Each vector of *step*: its index, the step's attempt, conditions and readings."""
    data = json.loads(_export(session_id, "json", out)[0].read_text())
    [found] = [s for s in data["steps"] if s.get("step_path") == step]
    return [
        (
            v["index"],
            v["step_retry"],
            v.get("params", {}),
            {m["name"]: m["value"] for m in v["measurements"]},
        )
        for v in found["vectors"]
    ]


def _mdf4(path: Path) -> dict[str, list[float]]:
    """The samples of each signal. A name has one step in these runs."""
    with MDF(path) as mdf:
        return {
            channel.name: list(mdf.get(channel.name, group=i).samples)
            for i, group in enumerate(mdf.groups)
            for channel in group.channels
            if channel.name != "time"
        }


def test_swept_class(pytester: pytest.Pytester, tmp_path: Path) -> None:
    session_id = _run(
        pytester,
        """\
        import pytest

        @pytest.mark.testerkit_sweeps([{"temp": [25, 85]}])
        class TestC:
            def test_plain(self, temp, measure):
                measure("plain", temp)

            @pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])
            def test_own(self, temp, vin, measure):
                measure("own", temp + vin)

            @pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])
            def test_loop(self, temp, vectors, measure):
                for v in vectors:
                    measure("loop", temp + v["vin"])
        """,
    )

    path, said = _export(session_id, "hdf5", tmp_path)
    plain = _hdf5(path, "TestC/test_plain")
    assert {n: (v["input_temp"], v["plain"]) for n, v in plain.items()} == {
        "0": (25, 25),
        "1": (85, 85),
    }
    for step, name in (("TestC/test_own", "own"), ("TestC/test_loop", "loop")):
        swept = _hdf5(path, step)
        assert {n: (v["input_temp"], v["input_vin"], v[name]) for n, v in swept.items()} == {
            "0": (25, 1, 26),
            "1": (25, 2, 27),
            "2": (85, 1, 86),
            "3": (85, 2, 87),
        }
    assert said == []

    path, said = _export(session_id, "mdf4", tmp_path)
    assert _mdf4(path) == {
        "plain": [25, 85],
        "own": [26, 27, 86, 87],
        "loop": [26, 27, 86, 87],
    }
    assert said == []

    # JSON has the same vectors (#338).
    assert _json(session_id, tmp_path, "TestC/test_plain") == [
        (0, 0, {"temp": 25}, {"plain": 25}),
        (1, 0, {"temp": 85}, {"plain": 85}),
    ]
    assert _json(session_id, tmp_path, "TestC/test_loop") == [
        (n, 0, {"temp": temp, "vin": vin}, {"loop": temp + vin})
        for n, (temp, vin) in enumerate([(25, 1), (25, 2), (85, 1), (85, 2)])
    ]


def test_class_parametrized_by_pytest(pytester: pytest.Pytester, tmp_path: Path) -> None:
    session_id = _run(
        pytester,
        """\
        import pytest

        @pytest.mark.parametrize("temp", [25, 85], scope="class")
        class TestC:
            def test_plain(self, temp, measure):
                measure("plain", temp)
        """,
    )

    path, said = _export(session_id, "hdf5", tmp_path)
    plain = _hdf5(path, "TestC/test_plain")
    assert {n: (v["input_temp"], v["plain"]) for n, v in plain.items()} == {
        "0": (25, 25),
        "1": (85, 85),
    }
    assert said == []
    assert _mdf4(_export(session_id, "mdf4", tmp_path)[0]) == {"plain": [25, 85]}


def test_retry(pytester: pytest.Pytester, tmp_path: Path) -> None:
    session_id = _run(
        pytester,
        """\
        import pytest

        attempts = []

        @pytest.mark.testerkit_sweeps([{"vin": [5]}])
        @pytest.mark.testerkit_retry(max_retries=1, when="failed")
        def test_rail(vin, context, verify, measure):
            attempts.append(None)
            n = len(attempts)
            context.observe("attempt", n)
            if n == 1:
                context.observe("early", "yes")
                measure("first_only", 7)
            verify("v_out", n, limit={"low": 2, "high": 10 * n})
        """,
    )

    path, said = _export(session_id, "hdf5", tmp_path)
    [vector] = _hdf5(path, "test_rail").values()
    assert (vector["v_out"], vector["first_only"]) == (2, 7)
    assert (vector["output_attempt"], vector["output_early"]) == (2, "yes")
    with h5py.File(path, "r") as f:
        reading = f["steps/test_rail/vectors/0/measurements/v_out"]
        attrs = dict(reading.attrs)  # pyright: ignore
    assert (attrs["outcome"], attrs["limit_low"], attrs["limit_high"]) == ("passed", 2, 20)
    line = "v_out: only the last of 2 readings is in this file. CSV has them all."
    assert said == [line]

    path, said = _export(session_id, "mdf4", tmp_path)
    assert _mdf4(path) == {"first_only": [7], "v_out": [2]}
    with MDF(path) as mdf:
        assert "<limit_high>20.0</limit_high>" in mdf.get("v_out").comment
    assert said == [line]

    assert [(v[0], v[1], v[3]) for v in _json(session_id, tmp_path, "test_rail")] == [
        (0, 0, {"first_only": 7, "v_out": 1}),
        (0, 1, {"v_out": 2}),
    ]


def test_retry_in_a_swept_class(pytester: pytest.Pytester, tmp_path: Path) -> None:
    session_id = _run(
        pytester,
        """\
        import pytest

        attempts = {}

        @pytest.mark.testerkit_sweeps([{"temp": [25, 85]}])
        class TestC:
            @pytest.mark.testerkit_retry(max_retries=1, when="failed")
            def test_rail(self, temp, verify):
                n = attempts[temp] = attempts.get(temp, 0) + 1
                verify("v_out", temp + n, limit={"low": temp + 2, "high": 100})
        """,
    )

    path, said = _export(session_id, "hdf5", tmp_path)
    rail = _hdf5(path, "TestC/test_rail")
    assert {n: (v["input_temp"], v["v_out"]) for n, v in rail.items()} == {
        "0": (25, 27),
        "1": (85, 87),
    }
    line = (
        "v_out: only the last reading of each vector is in this file, 2 of 4 readings. "
        "CSV has them all."
    )
    assert said == [line]

    path, said = _export(session_id, "mdf4", tmp_path)
    assert _mdf4(path) == {"v_out": [27, 87]}
    assert said == [line]


def test_plain_run(pytester: pytest.Pytester, tmp_path: Path) -> None:
    session_id = _run(
        pytester,
        """\
        import pytest

        @pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])
        def test_rail(vin, context, measure):
            context.observe("seen", vin)
            measure("v_out", vin)
            context.observe("later", vin * 2)
            measure("i_out", vin)
        """,
    )

    path, said = _export(session_id, "hdf5", tmp_path)
    assert _hdf5(path, "test_rail") == {
        str(n): {
            "input_vin": vin,
            "output_seen": vin,
            "output_later": vin * 2,
            "v_out": vin,
            "i_out": vin,
        }
        for n, vin in enumerate((1, 2))
    }
    assert said == []

    path, said = _export(session_id, "mdf4", tmp_path)
    assert _mdf4(path) == {"v_out": [1, 2], "i_out": [1, 2]}
    assert said == []
