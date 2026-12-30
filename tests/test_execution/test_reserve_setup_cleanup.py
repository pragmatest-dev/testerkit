"""``reserve:`` holds from before a sequence's ``setup:`` until after its ``cleanup:``.

Pytester in-process runs; runs are found by a unique ``--uut-serial-number``.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from testerkit.pytest_plugin import hooks
from tests.test_execution.test_reservation_real_nodes import _project
from tests.test_execution.test_sequence_roles import ARGS
from tests.test_execution.test_sequence_run import run_sequence
from tests.test_execution.test_sequence_sweeps import DEFAULTS

pytest_plugins = ["pytester"]


CONFTEST = """
import os
import pytest
from testerkit.pytest_plugin import hooks
from testerkit.execution._state import get_current_run_scope

@pytest.fixture(autouse=True)
def _log_holds(request):
    item = request.node
    sequence = hooks._SEQUENCE_HOLD in item.session.stash
    scope = get_current_run_scope()
    group = bool(getattr(scope, hooks._OPEN_CLASS_ATTR, None)) or any(
        held.taken for held in item.stash.get(hooks._CLASS_HOLD, [])
    )
    with open(os.environ["HOLDS_LOG"], "a") as log:
        log.write(f"{hooks._step_key(item)}:{sequence}:{group}\\n")
    yield
"""


def test_reserve_is_held_through_setup_and_cleanup_of_the_launched_and_the_called_sequence(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    _project(
        pytester,
        monkeypatch,
        f"""
{DEFAULTS}
reserve: [dmm_b]
setup:
  - {{name: up, test: "tests/test_b.py::test_bare"}}
steps:
  - {{name: one, test: "tests/test_b.py::test_bare"}}
  - {{name: inner, sequence: inner, roles: {{meter: dmm}}}}
  - {{name: two, test: "tests/test_b.py::test_bare"}}
cleanup:
  - {{name: down, test: "tests/test_b.py::test_bare"}}
""",
    )
    (pytester.path / "sequences" / "inner.yaml").write_text(
        "reserve: [meter]\n"
        "setup:\n  - {name: pwr, test: 'tests/test_b.py::test_bare'}\n"
        "steps:\n  - {name: bare, test: 'tests/test_b.py::test_bare'}\n"
        "cleanup:\n  - {name: stop2, test: 'tests/test_b.py::test_bare'}\n"
    )
    pytester.makeconftest(CONFTEST)
    monkeypatch.setenv("HOLDS_LOG", str(pytester.path / "holds_now.log"))
    result, _, _ = run_sequence(pytester, *ARGS, want=7)
    result.assert_outcomes(passed=7)
    holds = {
        key: tuple(value.split(":"))
        for key, _, value in (
            line.partition(":") for line in (pytester.path / "holds_now.log").read_text().split()
        )
    }
    # The launched sequence's hold covers every step, setup and cleanup included; the call's
    # hold covers its own setup, steps and cleanup, and nothing around it.
    assert all(sequence == "True" for sequence, _ in holds.values()), holds
    for inside in ("inner/pwr", "inner/bare", "inner/stop2"):
        assert holds[inside][1] == "True", holds
    for outside in ("up", "one", "two", "down"):
        assert holds[outside][1] == "False", holds


def test_a_setup_role_the_sites_share_and_reserve_does_not_name_is_warned_about(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = SimpleNamespace(stash={})
    monkeypatch.setattr(
        hooks, "levels_of", lambda item: [SimpleNamespace(section="setup", name="up")]
    )
    monkeypatch.setattr(hooks, "_containers_for", lambda item: [])
    monkeypatch.setattr(
        hooks, "item_take", lambda item: hooks.Take(roles=frozenset({"psu", "dmm"}))
    )
    session = SimpleNamespace(
        items=[setup], config=SimpleNamespace(stash={hooks._SEQUENCE_RESERVE: ("dmm",)})
    )
    with pytest.warns(UserWarning, match="share `psu`.*Fix: add it to `reserve:`"):
        hooks.warn_unreserved_support_roles(session, {"psu", "dmm"})  # type: ignore[arg-type]
