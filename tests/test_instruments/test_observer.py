"""Tests for InstrumentEventBuilder and DriverObserver base contract."""

from __future__ import annotations

import warnings
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest

from testerkit.data.channels.store import ChannelStore
from testerkit.data.events import ChannelStarted, InstrumentConfigured, InstrumentSet
from testerkit.data.models import Waveform
from testerkit.instruments.observer import DriverObserver, InstrumentEventBuilder


class CollectingLog:
    def __init__(self) -> None:
        self.events: list = []

    def emit(self, event) -> None:  # noqa: ANN001
        self.events.append(event)


def _make_emitter() -> tuple[InstrumentEventBuilder, CollectingLog]:
    log = CollectingLog()
    emitter = InstrumentEventBuilder(
        event_log=log,  # type: ignore[arg-type]
        session_id=uuid4(),
        role="dmm",
        run_id=uuid4(),
        resource_name="GPIB::16",
    )
    return emitter, log


class TestInstrumentEventBuilderRead:
    def test_first_read_emits_channel_started(self):
        """Position 2 / v0.2.0: per-sample InstrumentRead is retired.

        First write per (channel, session) emits ChannelStarted —
        carries the instrument identity. Subsequent reads for the
        same channel don't re-emit (sample data lives in ChannelStore).
        """
        emitter, log = _make_emitter()
        emitter.read("dmm.voltage", 3.3, method="measure_voltage")

        assert len(log.events) == 1
        event = log.events[0]
        assert isinstance(event, ChannelStarted)
        assert event.channel_id == "dmm.voltage"
        assert event.instrument_role == "dmm"
        assert event.driver_method == "measure_voltage"
        assert event.instrument_resource_name == "GPIB::16"

    def test_subsequent_reads_do_not_emit_per_sample(self):
        """Only the first write per (channel, session) emits ChannelStarted."""
        emitter, log = _make_emitter()
        emitter.read("dmm.voltage", 3.3, method="measure_voltage")
        emitter.read("dmm.voltage", 3.4, method="measure_voltage")
        emitter.read("dmm.voltage", 3.5, method="measure_voltage")

        # Only one ChannelStarted, despite three reads
        assert len(log.events) == 1
        assert isinstance(log.events[0], ChannelStarted)

    def test_different_channels_each_get_their_own_channel_started(self):
        emitter, log = _make_emitter()
        emitter.read("dmm.voltage", 3.3, method="measure_voltage")
        emitter.read("dmm.current", 0.1, method="measure_current")

        assert len(log.events) == 2
        assert all(isinstance(e, ChannelStarted) for e in log.events)
        assert {e.channel_id for e in log.events} == {"dmm.voltage", "dmm.current"}


class TestInstrumentEventBuilderSet:
    def test_emits_instrument_set(self):
        emitter, log = _make_emitter()
        emitter.set("dmm.voltage", 5.0, attr="voltage")

        assert len(log.events) == 1
        event = log.events[0]
        assert isinstance(event, InstrumentSet)
        assert event.channel_id == "dmm.voltage"
        assert event.value == 5.0
        assert event.attribute == "voltage"


class TestInstrumentEventBuilderConfigure:
    def test_emits_instrument_configure(self):
        emitter, log = _make_emitter()
        emitter.configure("configure_range", {"auto": True})

        assert len(log.events) == 1
        event = log.events[0]
        assert isinstance(event, InstrumentConfigured)
        assert event.method == "configure_range"
        assert event.parameters == {"auto": True}


class TestInstrumentEventBuilderChannelStore:
    def test_writes_to_channel_store(self):
        """Channel store still receives every sample; only the EVENT is lifecycle-only."""
        from testerkit.data.events import ChannelStarted

        log = CollectingLog()
        written: list = []
        session_id = uuid4()

        class FakeStore:
            # Mirrors the real ChannelStore item-4b contract: emits
            # ChannelStarted exactly once on first write per channel.
            _started: set = set()

            def write(  # noqa: ANN001, ARG002, PLR0913
                self,
                channel_id: str,
                value,
                driver_method: str = "",
                instrument_role: str = "",
                resource: str = "",
                run_id=None,  # noqa: ANN001
                **_kwargs,
            ) -> str:
                written.append((channel_id, value))
                if channel_id not in self._started:
                    self._started.add(channel_id)
                    log.emit(
                        ChannelStarted(
                            session_id=session_id,
                            run_id=run_id,
                            channel_id=channel_id,
                            instrument_role=instrument_role or None,
                            driver_method=driver_method or None,
                            instrument_resource_name=resource or None,
                        )
                    )
                return f"channel://{channel_id}"

        emitter = InstrumentEventBuilder(
            event_log=log,  # type: ignore[arg-type]
            session_id=session_id,
            role="dmm",
            channel_store=FakeStore(),
        )
        # Three reads — three channel writes; one event (ChannelStarted on first)
        emitter.read("dmm.voltage", 3.3, method="v")
        emitter.read("dmm.voltage", 3.4, method="v")
        emitter.read("dmm.voltage", 3.5, method="v")

        assert len(written) == 3
        assert [w[1] for w in written] == [3.3, 3.4, 3.5]
        # One ChannelStarted event (not three per-sample InstrumentRead)
        assert len(log.events) == 1
        assert isinstance(log.events[0], ChannelStarted)


@pytest.mark.parametrize("filter_", ["always", "error"])
def test_a_value_that_cannot_be_stored_warns_once_and_never_raises(tmp_path: Path, filter_, caplog):
    store = ChannelStore(tmp_path, uuid4())
    emitter = InstrumentEventBuilder(
        event_log=CollectingLog(),  # type: ignore[arg-type]
        session_id=uuid4(),
        role="dmm",
        channel_store=store,
    )
    # channel -> (the value stored first, values it then refuses, part of the reason)
    cases = {
        "kind": (12, ["OVLD", "OPEN"], "fixed for this session"),
        "size": (1, [2**63, 2**64], "64-bit"),
        "field": ({"a": 1.0}, [{"a": "x"}, {"a": "y"}], "field 'a'"),
        "numpy": (np.float64(1.0), [], ""),
    }
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter(filter_)  # "error": the warning goes to the log instead
        for channel, (first, refused, _) in cases.items():
            assert emitter._store_value(channel, first, "read").startswith("channel://")
            for value in refused:
                assert emitter._store_value(channel, value, "read") is value
    store.close()

    said = [str(w.message) for w in caught] + [r.getMessage() for r in caplog.records]
    assert len(said) == 3
    for channel, (_, refused, reason) in cases.items():
        if refused:
            [message] = [m for m in said if f"'{channel}'" in m]
            assert reason in message and repr(refused[0]) in message


def test_a_waveform_from_a_driver_is_stored_as_a_channel(tmp_path: Path):
    emitter, log = _make_emitter()
    store = ChannelStore(tmp_path, session_id=emitter._session_id, serve=False)
    store.open()
    emitter._channel_store = store
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            emitter.read(
                "scope.trace", Waveform(t0=t0, dt=1e-6, Y=[1.0, 2.0], attributes={"unit": "V"})
            )
            emitter.read("scope.trace", Waveform(dt=2e-6, Y=[]))
        rows = store.query("scope.trace").to_pylist()
        [(descriptor, _)] = store.list_channel_info()
    finally:
        store.close()
    assert [(r["value"], r["sample_interval_seconds"], r["sampled_at"]) for r in rows] == [
        ([1.0, 2.0], 1e-6, t0),
        ([], 2e-6, None),
    ]
    assert (descriptor.value_type, descriptor.unit) == ("list[float]", "V")


class TestDriverObserverBase:
    def test_on_getattr_passthrough(self):
        emitter, _ = _make_emitter()
        obs = DriverObserver(object, "dmm", emitter)
        assert obs.on_getattr("voltage", 3.3) == 3.3

    def test_on_setattr_noop(self):
        emitter, log = _make_emitter()
        obs = DriverObserver(object, "dmm", emitter)
        obs.on_setattr("voltage", 5.0)
        assert len(log.events) == 0

    def test_on_call_noop(self):
        emitter, log = _make_emitter()
        obs = DriverObserver(object, "dmm", emitter)
        obs.on_call("measure", (), {}, 3.3)
        assert len(log.events) == 0
