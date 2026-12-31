"""A value from ``params:`` or ``sweeps:`` of a sequence or profile is saved as ``config`` (#349,
Y280). Read from the run's end events; no test here starts a process."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from testerkit.data.event_store import EventStore

from .inner_run import run_pytest
from .test_sequence_run import write_default_profile, write_project


def _ran(pytester: pytest.Pytester, *args: str) -> _Run:
    session_id = uuid4()
    with pytest.MonkeyPatch.context() as env:
        env.setenv("_TESTERKIT_SESSION_ID", str(session_id))
        result = run_pytest(pytester, *args, "-v")
    assert result.ret == 0, result.stdout.str()
    return _Run(EventStore(), session_id)


class _Run:
    """The sources a run's end events give: by input name, a name without one being ``code``."""

    def __init__(self, store: EventStore, session_id: Any) -> None:
        self._events = {
            kind: store.events(session_id=session_id, event_type=f"{kind}.ended")
            for kind in ("run", "step", "vector")
        }

    def run(self) -> dict[str, str]:
        (event,) = self._events["run"]
        return _sources(event)

    def of(self, kind: str, step: str) -> list[dict[str, str]]:
        found = [_sources(e) for e in self._events[kind] if e["step_path"].endswith(step)]
        assert found, f"no {kind}.ended for {step}"
        return found


def _sources(event: dict[str, Any]) -> dict[str, str]:
    """Each input of *event* with its saved source."""
    given = event.get("input_source_methods") or {}
    return {name: given.get(name, "code") for name in event.get("inputs") or {}}


_TESTS = """\
import pytest


@pytest.mark.testerkit_params(marked=1)
def test_step_params(context, level, marked, verify):
    verify("ok", 1, limit={"low": 0, "high": 2})


def test_step_sweep(vin, verify):
    verify("ok", 1, limit={"low": 0, "high": 2})


@pytest.mark.testerkit_sweeps([{"load": [1]}])
@pytest.mark.parametrize("temp", [25])
def test_code_sweeps(load, temp, verify):
    verify("ok", 1, limit={"low": 0, "high": 2})


def test_reconfigured(context, level, gain):
    context.configure("level", 9)


def test_walks(vectors, context, verify):
    for vector in vectors:
        verify("ok", 1, limit={"low": 0, "high": 2})


def test_answer(cable):
    pass
"""


def test_a_sequence_saves_what_its_file_gives_as_config(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        """\
        params:
          rail: 3.3
        steps:
          - name: params
            test: tests/test_rail.py::test_step_params
            params: {level: {param: rail}}
          - name: sweep
            test: tests/test_rail.py::test_step_sweep
            sweeps: [{vin: [5, 12]}]
          - name: code
            test: tests/test_rail.py::test_code_sweeps
          - name: reconfigured
            test: tests/test_rail.py::test_reconfigured
            params: {level: 2, gain: 3}
          - name: walks
            test: tests/test_rail.py::test_walks
            sweeps: [{vin: [5, 12]}]
          - name: ask
            prompt:
              prompt_type: text
              message: "Cable?"
            auto_answer: "14"
          - name: answer
            test: tests/test_rail.py::test_answer
            params: {cable: {output: ask}}
        """,
        test_src=_TESTS,
    )
    run = _ran(pytester, "--sequence", "buck", "--use-auto-answers")

    assert run.run() == {"rail": "config"}
    assert run.of("vector", "params") == [{"level": "config", "marked": "code"}]
    assert run.of("vector", "reconfigured") == [{"level": "code", "gain": "config"}]
    # The step's row holds what the test configured.
    assert run.of("step", "reconfigured")[0].get("level", "code") == "code"
    assert run.of("vector", "sweep") == [{"vin": "config"}] * 2
    assert run.of("vector", "walks") == [{"vin": "config"}] * 2
    assert run.of("vector", "code") == [{"load": "code", "temp": "code"}]
    assert run.of("vector", "answer") == [{"cable": "auto_answer"}]


def test_a_called_sequence_and_a_loop_save_config(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        """\
        sweeps: [{rail: [1, 2]}]
        params:
          rail: 1
        steps:
          - name: child
            sequence: inner
            params: {level: {param: rail}}
        """,
        test_src=_TESTS,
    )
    (pytester.path / "sequences" / "inner.yaml").write_text(
        """\
params:
  level: 0
steps:
  - name: params
    test: tests/test_rail.py::test_step_params
    params: {level: {param: level}}
"""
    )
    run = _ran(pytester, "--sequence", "buck")

    assert (
        run.of("vector", "child/params")
        == [{"rail": "config", "level": "config", "marked": "code"}] * 2
    )
    # The call's own row holds what its `params:` passed.
    assert {s["level"] for s in run.of("step", "child")} == {"config"}


def test_a_profiles_sweep_on_a_plain_run_is_config(pytester: pytest.Pytester) -> None:
    write_project(pytester, "steps: []\n", test_src=_TESTS)
    write_default_profile(
        pytester,
        """\
        steps:
          test_code_sweeps:
            sweeps: [{load: [7]}]
          test_walks:
            sweeps: [{vin: [5, 12]}]
        """,
    )
    run = _ran(pytester, "tests/test_rail.py", "-k", "test_code_sweeps or test_walks")

    assert run.of("vector", "test_code_sweeps") == [{"load": "config", "temp": "code"}]
    assert run.of("vector", "test_walks") == [{"vin": "config"}] * 2
