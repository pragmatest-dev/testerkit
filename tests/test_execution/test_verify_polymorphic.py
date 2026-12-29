"""verify is scalar-only — non-scalars route via ``observe``.

Per the verb-semantic split: ``verify`` is judgment-bearing — it judges a numeric scalar
against a limit. Non-scalar values belong to ``observe``, which already
handles every shape (Waveform / numeric_array → ChannelStore;
bytes / Path / blob → FileStore) and stamps the resulting URI on the
active vector's ``out_<name>`` for query-by-presence
(``WHERE out_<name> IS NOT NULL``).

These tests pin the contract: ``verify`` raises ``TypeError`` on
non-scalars with a clear message pointing at the right verb.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
import pytest

from testerkit.config_errors import ConfigWarning
from testerkit.data.channels.store import ChannelStore
from testerkit.data.models import Outcome, Waveform, XYData
from testerkit.execution._state import (
    get_current_run_scope,
    push_current_context,
    reset_current_context,
    set_channel_store,
    set_current_run_scope,
)
from testerkit.execution.harness import Context, TestHarness
from testerkit.execution.run_scope import RunScope
from testerkit.execution.verify import EmptyReading, _perform_measure, _perform_verify
from testerkit.models.enums import Comparator
from testerkit.models.test_config import Limit


@pytest.fixture
def session(tmp_path: Path):
    """Real session wiring: logger + ChannelStore + EventLog + Context."""
    from testerkit.data.event_log import EventLog
    from testerkit.data.files import _reset_for_tests as _reset_filestore
    from testerkit.data.files import store as fstore_module

    session_id = uuid4()
    run_id = uuid4()

    event_log = EventLog(log_dir=tmp_path / "events", session_id=session_id)

    cstore = ChannelStore(tmp_path, session_id, flush_threshold=1000, event_log=event_log)
    cstore.open()

    orig_resolve = fstore_module.resolve_data_dir
    fstore_module.resolve_data_dir = lambda _=None: tmp_path
    _reset_filestore()

    run_scope = RunScope(
        uut_serial="POC-UUT-001",
        station_definition="poc-station",
        run_id=run_id,
        session_id=session_id,
        data_dir=tmp_path,
    )
    run_scope.event_log = event_log

    harness = TestHarness(session_id=session_id, channel_store=cstore, logger=run_scope)
    ctx = Context(harness=harness, channel_store=cstore, session_id=session_id)

    prior_run_scope = get_current_run_scope()
    set_current_run_scope(run_scope)
    set_channel_store(cstore)
    token = push_current_context(ctx)
    run_scope.start_step("test_step")

    class _Session:
        pass

    sess = _Session()
    sess.run_scope = run_scope  # type: ignore[attr-defined]
    sess.channel_store = cstore  # type: ignore[attr-defined]
    sess.ctx = ctx  # type: ignore[attr-defined]

    try:
        yield sess
    finally:
        run_scope.end_step()
        reset_current_context(token)
        set_current_run_scope(prior_run_scope)
        set_channel_store(None)
        cstore.close()
        event_log.close()
        fstore_module.resolve_data_dir = orig_resolve
        _reset_filestore()


# --------------------------------------------------------------------- #
# Non-scalar values raise — pointing at observe                          #
# --------------------------------------------------------------------- #


class TestVerifyRejectsNonScalars:
    """``verify`` is judgment-bearing; non-scalars belong to ``observe``."""

    @pytest.mark.parametrize(
        "value",
        [
            [1.0, 2.0, 3.0],
            np.array([0.1, 0.2, 0.3]),
            Waveform(Y=[0.0, 1.0, 2.0], dt=0.001),
            b"\x89PNG\r\n\x1a\nfake-bytes",
        ],
        ids=["list", "ndarray", "waveform", "bytes"],
    )
    def test_non_scalar_raises_pointing_at_observe(self, session: Any, value: Any) -> None:
        with pytest.raises(TypeError, match="observe"):
            _perform_verify("artifact", value)  # type: ignore[arg-type]

    def test_path_raises_pointing_at_observe(self, session: Any, tmp_path: Path) -> None:
        src = tmp_path / "capture.tdms"
        src.write_bytes(b"x")
        with pytest.raises(TypeError, match="observe"):
            _perform_verify("artifact", src)  # type: ignore[arg-type]

    def test_error_message_names_observe(self, session: Any) -> None:
        """The error message must point the caller at the right verb."""
        with pytest.raises(TypeError) as exc_info:
            _perform_verify("artifact", [1, 2, 3])  # type: ignore[arg-type]
        msg = str(exc_info.value)
        assert "observe('artifact', value)" in msg
        # And tell them how to verify a metric extracted from the artifact
        assert "a number worked out from it" in msg

    @pytest.mark.parametrize("verb", [_perform_verify, _perform_measure], ids=["verify", "measure"])
    @pytest.mark.parametrize(
        "curve", [Waveform(Y=[1.0], dt=0.001), XYData(x=[1.0], y=[2.0])], ids=["waveform", "xy"]
    )
    def test_a_curve_is_sent_to_observe(self, session: Any, verb: Any, curve: Any) -> None:
        with pytest.raises(TypeError, match="a curve isn't a single number; save it with `observe"):
            verb("artifact", curve)

    def test_text_points_at_assert_and_observe(self, session: Any) -> None:
        with pytest.raises(TypeError, match="not text .*`assert`.*observe"):
            _perform_verify("firmware", "1.4.2")  # type: ignore[arg-type]

    def test_non_scalar_with_limit_still_raises_typeerror(self, session: Any) -> None:
        """Limit doesn't rescue non-scalars — it's still the wrong verb."""
        with pytest.raises(TypeError, match="observe"):
            _perform_verify(
                "artifact",
                [1.0, 2.0, 3.0],  # type: ignore[arg-type]
                limit=Limit(low=0, high=10, unit="V"),
            )


# --------------------------------------------------------------------- #
# Scalar path unchanged (regression guard)                               #
# --------------------------------------------------------------------- #


class TestScalarPathStillWorks:
    def test_scalar_with_limit_judges_pass(self, session: Any) -> None:
        m = _perform_verify("vout", 3.3, limit=Limit(low=3.0, high=3.6, unit="V"))
        assert m.outcome == Outcome.PASSED
        assert m.value == 3.3

    def test_scalar_with_limit_raises_on_fail(self, session: Any) -> None:
        from testerkit.execution.verify import LimitFailure

        with pytest.raises(LimitFailure):
            _perform_verify("vout", 12.0, limit=Limit(low=3.0, high=3.6, unit="V"))

    def test_limit_failure_words_the_limit(self, session: Any) -> None:
        from testerkit.execution.verify import LimitFailure

        with pytest.raises(LimitFailure) as err:
            _perform_verify("vout", 12.0, limit=Limit(low=3.0, high=3.6, unit="V"))

        assert "vout = 12.0 V fails limit 3 ≤ vout ≤ 3.6 V" in str(err.value)

    def test_limit_failure_words_an_exclusive_edge(self, session: Any) -> None:
        from testerkit.execution.verify import LimitFailure

        limit = Limit(low=3.0, high=3.6, unit="V", comparator=Comparator.GELT)
        with pytest.raises(LimitFailure) as err:
            _perform_verify("vout", 3.6, limit=limit)

        assert "fails limit 3 ≤ vout < 3.6 V" in str(err.value)

    def test_scalar_without_limit_raises_config_error(self, session: Any) -> None:
        from testerkit.config_errors import ConfigError

        session.run_scope.test_run.test_phase = "production"  # development requires nothing
        with pytest.raises(ConfigError, match="verify_limit_configured"):
            _perform_verify("vout", 3.3)

    def test_none_value_with_limit_raises_and_records_errored(self, session: Any) -> None:
        """value=None (couldn't measure) is recorded ERRORED and raises; it is no miss."""
        with pytest.raises(EmptyReading, match="'vout'.*no value") as err:
            _perform_verify("vout", None, limit=Limit(low=3.0, high=3.6, unit="V"))
        assert not isinstance(err.value, AssertionError)
        [m] = session.run_scope.test_run.steps[-1].measurements
        assert m.outcome == Outcome.ERRORED

    def test_none_value_without_a_limit_raises_too(self, session: Any) -> None:
        """No limit, and a limit removed with ``null``: no value is an error there as well."""
        from testerkit.execution._state import set_removed_limits

        set_removed_limits(frozenset({"removed"}))
        try:
            for name in ("unlimited", "removed"):
                with pytest.raises(EmptyReading, match=name):
                    _perform_verify(name, None)
        finally:
            set_removed_limits(frozenset())
        measured = session.run_scope.test_run.steps[-1].measurements
        assert [m.outcome for m in measured] == [Outcome.ERRORED, Outcome.ERRORED]


# --------------------------------------------------------------------- #
# The right pattern: observe + verify (in the same step)                 #
# --------------------------------------------------------------------- #


class TestObserveThenVerifyPattern:
    """The verb pair: ``observe`` stashes the artifact; ``verify`` judges
    the metric. The artifact's URI rides on the active vector's
    ``out_<name>`` so it's queryable from any row in the vector via
    ``WHERE out_<name> IS NOT NULL`` (design doc §7).
    """

    def test_observe_artifact_then_verify_metric_works(self, session: Any) -> None:
        wf = Waveform(Y=[0.0, 1.0, 2.0, 3.0, 2.0, 1.0, 0.0], dt=0.001)
        session.ctx.observe("scope.cap", wf)
        # peak metric extracted from the artifact, judged against a limit
        peak = max(wf.Y)
        m = _perform_verify("peak", peak, limit=Limit(low=0.0, high=5.0, unit="V"))
        assert m.outcome == Outcome.PASSED
        # The artifact URI is queryable from the vector via out_*
        assert session.ctx._observations.get("scope.cap", "").startswith("channel://scope.cap")


# --------------------------------------------------------------------- #
# unit= carries the engineering unit onto the measurement                #
# --------------------------------------------------------------------- #


class TestVerifyMeasureUnit:
    """``unit=`` stamps the measurement's engineering unit.

    Rule: unit from ``unit=`` OR from ``Limit(unit=)``. If both are
    provided and differ only in the prefix, the limit is converted to the unit of
    ``unit=``; if they do not convert, ``verify`` raises after saving the reading
    (Y306). If only one is provided, that one wins. If neither, unit stays None.
    """

    def test_verify_unit_kwarg_sets_measurement_unit(self, session: Any) -> None:
        m = session.ctx.verify("vout", 3.3, {"low": 3.0, "high": 3.6, "unit": ""}, unit="V")
        assert m.outcome == Outcome.PASSED
        assert m.unit == "V"

    def test_verify_unit_conflict_raises(self, session: Any) -> None:
        """unit= and Limit(unit=) that do not convert → ValueError."""
        with pytest.raises(ValueError, match="does not convert"):
            session.ctx.verify("vout", 3.3, {"low": 3.0, "high": 3.6, "unit": "A"}, unit="V")

    def test_a_limit_in_another_prefix_is_converted(self, session: Any) -> None:
        m = session.ctx.verify("vout", 3.3, {"low": 3000, "high": 3600, "unit": "mV"}, unit="V")
        assert (m.unit, m.limit_low, m.limit_high) == ("V", 3.0, 3.6)

    def test_verify_unit_agrees_no_raise(self, session: Any) -> None:
        """Both unit= and Limit(unit=) provided and they agree → no raise."""
        m = session.ctx.verify("vout2", 3.3, {"low": 3.0, "high": 3.6, "unit": "V"}, unit="V")
        assert m.unit == "V"

    def test_verify_limit_supplies_unit_when_kwarg_absent(self, session: Any) -> None:
        m = session.ctx.verify("iout", 1.2, {"low": 0.0, "high": 2.0, "unit": "A"})
        assert m.unit == "A"

    def test_measure_unit_sets_measurement_unit(self, session: Any) -> None:
        m = session.ctx.measure("temp", 24.8, unit="degC")
        assert m.unit == "degC"

    def test_top_level_verify_forwards_unit(self, session: Any) -> None:
        """Top-level testerkit.verify forwards unit= to the Context."""
        from testerkit.execution.verify import _perform_verify

        m = _perform_verify("rail", 5.0, Limit(low=4.75, high=5.25, unit="V"), unit="V")
        assert m.unit == "V"

    def test_top_level_verify_unit_conflict_raises(self, session: Any) -> None:
        """Top-level verify raises ValueError on units that do not convert."""
        from testerkit.execution.verify import _perform_verify

        with pytest.raises(ValueError, match="does not convert"):
            _perform_verify("rail", 5.0, Limit(low=4.75, high=5.25, unit="A"), unit="V")

    def test_top_level_measure_forwards_unit(self, session: Any) -> None:
        """Top-level testerkit.measure forwards unit= to the Context."""
        from testerkit.execution.verify import _perform_measure

        m = _perform_measure("ripple", 0.02, unit="Vpp")
        assert m.unit == "Vpp"


# --------------------------------------------------------------------- #
# observe unit= unifies with the channel (#45) — fail-loud like stream   #
# --------------------------------------------------------------------- #


class TestObserveChannelUnit:
    """A channel-routed ``observe`` unifies its unit with the channel: the
    unit lands on the channel descriptor (set-once, immutable per session)
    and the observation IO entry defaults FROM the channel when unit= is omitted.
    A contradicting unit fails loud, same as ``stream``.
    """

    def test_observe_unit_lands_on_channel_and_io_entry(self, session: Any) -> None:
        session.ctx.observe("scope.v", Waveform(Y=[1.0, 2.0, 3.0], dt=0.001), unit="V")
        assert session.channel_store.channel_unit("scope.v") == "V"
        assert session.ctx._observation_units["scope.v"] == "V"

    def test_observe_unit_from_waveform_attributes(self, session: Any) -> None:
        wf = Waveform(Y=[1.0, 2.0], dt=0.001, attributes={"unit": "A"})
        session.ctx.observe("scope.i", wf)  # no explicit unit → attributes win
        assert session.channel_store.channel_unit("scope.i") == "A"
        assert session.ctx._observation_units["scope.i"] == "A"

    def test_observe_io_entry_defaults_from_existing_channel_unit(self, session: Any) -> None:
        # Channel unit set via stream (sets the channel, not an IO entry); array
        # sample so the type matches the subsequent Waveform observe.
        session.ctx.stream("scope.temp", [24.0, 24.1], unit="degC")
        session.ctx.observe("scope.temp", Waveform(Y=[24.2, 24.3], dt=0.001))  # no unit
        assert session.ctx._observation_units["scope.temp"] == "degC"

    def test_observe_contradicting_unit_raises(self, session: Any) -> None:
        session.ctx.observe("scope.x", Waveform(Y=[1.0], dt=0.001), unit="V")
        with pytest.raises(ValueError, match="unit"):
            session.ctx.observe("scope.x", Waveform(Y=[2.0], dt=0.001), unit="A")

    def test_observe_waveform_attr_unit_conflicts_with_explicit(self, session: Any) -> None:
        wf = Waveform(Y=[1.0], dt=0.001, attributes={"unit": "A"})
        with pytest.raises(ValueError, match="conflicts"):
            session.ctx.observe("scope.z", wf, unit="V")


class TestLimitUnit:
    """A limit's unit is optional; an unknown unit in test code warns, and beside a limit
    ends the step as an error."""

    @pytest.mark.parametrize("limit", [{"low": 0, "high": 2}, Limit(low=0, high=2)])
    def test_a_limit_without_a_unit_judges(self, session: Any, limit: Any) -> None:
        m = _perform_verify("ratio", 1.0, limit=limit)
        assert (m.outcome, m.unit) == (Outcome.PASSED, "")

    def test_the_limit_takes_the_unit_of_the_call(self, session: Any) -> None:
        from testerkit.execution.verify import LimitFailure

        assert _perform_verify("vin", 1.0, limit={"low": 0, "high": 2}, unit="V").unit == "V"
        with pytest.raises(LimitFailure, match="3.0 V fails limit .* 2 V"):
            _perform_verify("vout", 3.0, limit={"low": 0, "high": 2}, unit="V")

    @pytest.mark.parametrize("verb", ["verify", "measure"])
    def test_an_unknown_unit_warns_at_the_call_and_is_recorded(
        self, session: Any, verb: str
    ) -> None:
        with pytest.warns(ConfigWarning, match=f"{verb}.*unknown unit 'banana'") as caught:
            with pytest.raises(ValueError, match="unknown unit"):
                getattr(session.ctx, verb)("v1", 1.0, {"low": 0, "high": 2, "unit": "banana"})
        assert caught[0].filename == __file__

    def test_an_unknown_unit_without_a_limit_is_only_recorded(self, session: Any) -> None:
        with pytest.warns(ConfigWarning, match="measure.*unknown unit 'banana'"):
            m = session.ctx.measure("v2", 1.0, unit="banana")
        assert (m.unit, m.outcome) == ("banana", Outcome.DONE)
