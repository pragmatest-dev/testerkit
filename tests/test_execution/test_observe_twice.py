"""A second ``observe`` of a name in the same place keeps the last value and warns (Y338)."""

from __future__ import annotations

import contextvars
import warnings

import pytest

from testerkit.execution.harness import Context


def _twice(first: object, second: object) -> list[str]:
    ctx = Context()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        ctx.observe("t", first)
        ctx.observe("t", second)
    assert repr(ctx._observations["t"]) == repr(second)
    return [str(w.message) for w in caught]


def test_another_value_warns_with_both() -> None:
    (message,) = _twice(1, 2)
    assert "1 was replaced by 2" in message
    assert 'stream("t", value)' in message


@pytest.mark.parametrize("value", [1, "a", None, float("nan"), "channel://c"])
def test_the_same_value_twice_does_not_warn(value: object) -> None:
    assert _twice(value, value) == []


def test_two_links_say_both_are_stored() -> None:
    (message,) = _twice("file://a", "file://b")
    assert "links only to the second" in message
    assert "stream(" not in message


def test_each_vector_is_a_place_and_so_is_the_test_around_them() -> None:
    test = Context()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        test.observe("t", 0)
        for value in (1, 2):
            test._child().observe("t", value)
    with pytest.warns(UserWarning, match="0 was replaced by 3"):
        test.observe("t", 3)


def test_what_testerkit_recorded_itself_is_not_a_first_value() -> None:
    """A driver call recorded from an instrument fills the link without ``observe`` (Y338)."""
    ctx = Context()
    ctx._observations["dmm.voltage"] = "channel://dmm.voltage"
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        ctx.observe("dmm.voltage", 3.3)


def test_run_and_step_places_and_waveforms(pytester: pytest.Pytester) -> None:
    """In a real run: the run is a place of its own, and two traces warn."""
    pytester.makefile(".yaml", testerkit="name: t\n")
    pytester.makeconftest(
        """
        import pytest

        @pytest.fixture(autouse=True, scope="session")
        def room(context):
            context.observe("room", 20)
            context.observe("room", 21)
        """
    )
    pytester.makepyfile(
        """
        from testerkit.data.models import Waveform

        def test_a(observe, context):
            observe("room", 22)  # the test's own: another place
            context.observe("lab", 1, level="run")
            context.observe("lab", 2, level="run")
            observe("w", Waveform(dt=0.1, Y=[1.0]))
            observe("w", Waveform(dt=0.1, Y=[1.0]))
        """
    )
    # A clean context: this test's own is not the inner run's.
    result = contextvars.Context().run(pytester.runpytest_inprocess, "-W", "always::UserWarning")
    result.assert_outcomes(passed=1, warnings=3)
    result.stdout.fnmatch_lines(
        [
            "*'room' was observed twice in the run: 20 was replaced by 21.*",
            "*'lab' was observed twice in the run: 1 was replaced by 2.*",
            "*'w' was observed twice in test_a: both are stored, and the test links only*",
        ]
    )
