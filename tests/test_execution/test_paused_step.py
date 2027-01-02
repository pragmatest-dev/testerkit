"""What a debugger shows of the step a run is paused in."""

from __future__ import annotations

import textwrap
from contextvars import Context

import pytest

from testerkit.execution.paused_step import paused_step
from tests.test_execution.inner_run import INI

pytest_plugins = ["pytester"]


def test_outside_a_step_there_is_nothing_to_show() -> None:
    assert Context().run(paused_step) is None


def test_a_test_that_does_not_take_context_still_has_its_step_shown(
    pytester: pytest.Pytester,
) -> None:
    """Inputs, outputs and limits, without running the project's own limit code."""
    pytester.makeini(INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest
            from testerkit import observe
            from testerkit.execution.paused_step import paused_step

            def never(*args, **kwargs):
                raise AssertionError("looking ran the project's limit code")

            @pytest.mark.parametrize("vin", [5.0])
            @pytest.mark.testerkit_limits(
                v_rail={"low": 3.2, "high": 3.4, "unit": "V"},
                ripple={"callable": "test_seq.never"},
                gain={"bands": [{"when": {"vin": 12.0}, "low": 1.0}]},
            )
            def test_rail(vin):
                observe("ambient", 23.5, unit="degC")
                now = paused_step()
                assert now.step == "test_rail"
                assert now.step_retry == 0 and not now.vector_retry
                assert [(i.name, i.value) for i in now.inputs] == [("vin", 5.0)]
                seen = {o.name: (o.value, o.unit) for o in now.outputs}
                assert seen["ambient"] == (23.5, "degC")
                rail, ripple, gain = now.limits
                assert (rail.limit.low, rail.limit.high, rail.limit.unit) == (3.2, 3.4, "V")
                assert ripple.limit is None and "by code" in ripple.note
                assert gain.limit is None and "no limit band" in gain.note
                assert type(now).model_validate_json(now.model_dump_json()) == now
            """
        )
    )
    pytester.runpytest("-v", "--uut-serial-number=SN1").assert_outcomes(passed=1)
