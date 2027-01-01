"""The channels service is killed during a session that has run for days (#454).

The test needs a service of its own, which it kills: the shared one serves other tests.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psutil
import pytest

from testerkit.data.channels import flight_manager
from testerkit.data.channels import store as channel_store
from testerkit.data.channels.client import channel_query_client


class _FiveDaysAgo(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime.now(tz) - timedelta(days=5)


def _wait_for(value: Callable[[], object], wanted: object) -> None:
    deadline = time.monotonic() + 30
    while (got := value()) != wanted:
        assert time.monotonic() < deadline, f"{got!r} is not {wanted!r}"
        time.sleep(0.2)


def test_samples_written_after_the_service_died_are_answered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(channel_store, "_FLIGHT_LOOKUP_INTERVAL_S", 0.0)
    own_data = tmp_path / "own"
    channels = own_data / "channels"
    store = channel_store.ChannelStore(own_data, uuid4(), flush_threshold=10, serve=True)

    def write(count: int) -> None:
        for value in range(count):
            store.write("v", float(value))

    def answered() -> int:
        with channel_query_client(channels) as client:
            return client.query("v").num_rows

    try:
        store.open()
        with channel_query_client(channels) as client:
            client.channels()  # the service has read what is there: its watermark is today
        with monkeypatch.context() as started:  # the session's folder is five days old
            started.setattr(channel_store, "datetime", _FiveDaysAgo)
            write(10)
        _wait_for(answered, 10)
        first = store.flight_location

        service = psutil.Process(int((channels / "_flight_pid").read_text()))
        service.kill()
        service.wait(timeout=10)
        write(50)

        _wait_for(answered, 60)  # this query starts a new service

        def pushes_to_the_new_one() -> bool:
            write(10)  # a failed push makes the store look the service up
            return store.flight_location != first

        _wait_for(pushes_to_the_new_one, True)
    finally:
        store.close()
        flight_manager.FlightDaemonManager(channels).force_restart()
