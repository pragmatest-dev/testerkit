"""A stop inside a ``unittest.TestCase`` still runs its cleanup.

The stop is a ``KeyboardInterrupt`` raised by the method itself: what the stop handlers raise.
"""

from __future__ import annotations

import pytest

from tests.test_execution.inner_run import run_inner

pytest_plugins = ["pytester"]

_CASE = """
import unittest

def log(word):
    with open("log", "a") as handle:
        handle.write(word + " ")

def stop_in(method):
    log(method)
    if method == STOP_IN:
        raise KeyboardInterrupt

class TestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(log, "class_cleanup")
        stop_in("setUpClass")

    @classmethod
    def tearDownClass(cls):
        log("tearDownClass")

    def setUp(self):
        self.addCleanup(log, "cleanup")
        stop_in("setUp")

    def tearDown(self):
        stop_in("tearDown")
        if STOP_IN == "test":
            raise OSError("a switch that sticks")

    def test_case(self):
        self.addCleanup(stop_in, "in_cleanup")
        stop_in("test")
"""


@pytest.mark.parametrize(
    ("stop_in", "ran"),
    [
        ("setUpClass", "setUpClass class_cleanup"),
        ("setUp", "setUpClass setUp cleanup tearDownClass class_cleanup"),
        ("test", "setUpClass setUp test tearDown in_cleanup cleanup tearDownClass class_cleanup"),
        (
            "tearDown",
            "setUpClass setUp test tearDown in_cleanup cleanup tearDownClass class_cleanup",
        ),
        (
            "in_cleanup",
            "setUpClass setUp test tearDown in_cleanup cleanup tearDownClass class_cleanup",
        ),
    ],
)
def test_a_stop_runs_the_cleanup_once(pytester: pytest.Pytester, stop_in: str, ran: str) -> None:
    with pytest.raises(KeyboardInterrupt):
        run_inner(pytester, f"STOP_IN = {stop_in!r}\n" + _CASE)
    assert (pytester.path / "log").read_text().split() == ran.split()


_NO_PROMPT = """
import pdb

class NoPrompt(pdb.Pdb):
    def interaction(self, *args):
        pass
"""


def test_under_pdb_a_stop_runs_tear_down_once(pytester: pytest.Pytester) -> None:
    """pytest holds ``tearDown`` back for the prompt there, and reports the stop as the failure."""
    result, _ = run_inner(
        pytester,
        "STOP_IN = 'test'\n" + _NO_PROMPT + _CASE,
        "--pdb",
        "--pdbcls=test_inner:NoPrompt",
    )
    words = (pytester.path / "log").read_text().split()
    assert words.count("tearDown") == 1
    assert words.index("tearDown") < words.index("cleanup")
    result.stdout.fnmatch_lines(["FAILED *KeyboardInterrupt*"])
