"""A test reserves what it takes after pytest's own skip decision and before its first fixture.

The reservation hook has no private pytest name behind its order: pytest's skip evaluation is a
``tryfirst`` setup hook that raises, and pytest sets fixtures up in a setup hook registered
before every plugin's. These pin that order on the installed pytest, under reruns and xdist.
A test that is skipped reserves nothing; a ``skipif`` whose answer changes between two
evaluations is read once, so a test never runs unreserved.

Pytester subprocess runs write to the project data dir.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import INI

pytest_plugins = ["pytester"]

CONFTEST = textwrap.dedent(
    """
    import os
    import pytest
    from testerkit.pytest_plugin import hooks

    def log(line):
        with open(os.environ["ORDER_LOG"], "a") as out:
            out.write(line + "\\n")

    _reserve = hooks._reserve_before_setup

    def _logged(item):
        log("reserve:" + item.name)
        return _reserve(item)

    hooks._reserve_before_setup = _logged

    @pytest.fixture
    def probe(request):
        log("fixture:" + request.node.name)
    """
)

TESTS = textwrap.dedent(
    """
    import pytest

    class Flip:
        \"\"\"A condition whose answer changes every time it is asked.\"\"\"
        asked = 0

        def __bool__(self):
            Flip.asked += 1
            return Flip.asked % 2 == 1

    def test_plain(probe):
        pass

    @pytest.mark.skip(reason="never")
    def test_skipped(probe):
        pass

    @pytest.mark.skipif(True, reason="now")
    def test_skipif_true(probe):
        pass

    @pytest.mark.skipif(Flip(), reason="flips")
    def test_skipif_flips(probe):
        pass

    @pytest.mark.xfail(run=False, reason="no run")
    def test_not_run(probe):
        pass

    _tries = []

    @pytest.mark.flaky(reruns=1)
    def test_rerun(probe):
        _tries.append(1)
        assert len(_tries) > 1
    """
)


def _lines(log: Path) -> list[str]:
    return log.read_text().splitlines() if log.exists() else []


@pytest.mark.parametrize("extra", [[], ["-n", "2"]], ids=["serial", "xdist"])
def test_reservation_follows_the_skip_decision_and_precedes_the_fixtures(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, extra: list[str]
) -> None:
    pytester.makeini(INI)
    pytester.makeconftest(CONFTEST)
    pytester.makepyfile(test_order=TESTS)
    log = pytester.path / "order.log"
    monkeypatch.setenv("ORDER_LOG", str(log))
    result = run_pytest(pytester, *extra, "-p", "no:cacheprovider")
    assert result.ret == 0, result.stdout.str()
    lines = _lines(log)

    def seen(name: str) -> list[str]:
        return [line for line in lines if line.endswith(":" + name)]

    # Never skipped: reserved, then its fixture, in that order.
    assert seen("test_plain") == ["reserve:test_plain", "fixture:test_plain"]
    # Skipped by pytest's own hook: nothing reserved, no fixture.
    for name in ("test_skipped", "test_skipif_true", "test_not_run"):
        assert seen(name) == [], name
    # A rerun reserves again before its fixture each time.
    assert seen("test_rerun") == [
        "reserve:test_rerun",
        "fixture:test_rerun",
        "reserve:test_rerun",
        "fixture:test_rerun",
    ]
    # The condition that flips is asked once: reserved exactly when its fixture ran.
    flips = seen("test_skipif_flips")
    assert flips in ([], ["reserve:test_skipif_flips", "fixture:test_skipif_flips"])
