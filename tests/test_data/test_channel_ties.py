"""Samples that share a ``received_at`` (Windows' clock does not tick between fast writes) are
read back in the order they were written."""

from datetime import UTC, datetime
from uuid import uuid4

from testerkit.data.channels import store as channel_store


class _StoppedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 1, 1, tzinfo=UTC)


def test_last_n_is_the_last_written_when_the_clock_stood_still(tmp_path, monkeypatch):
    monkeypatch.setattr(channel_store, "datetime", _StoppedClock)
    store = channel_store.ChannelStore(tmp_path, uuid4())
    for i in range(3000):
        store.write("dmm.dc_voltage", float(i))
    store.close()

    reopened = channel_store.ChannelStore(tmp_path, uuid4(), index=True)
    reopened.open()
    try:
        values = reopened.query("dmm.dc_voltage", last_n=3).column("value").to_pylist()
        everything = reopened.query("dmm.dc_voltage").column("value").to_pylist()
    finally:
        reopened.close()
    assert values == [2997.0, 2998.0, 2999.0]
    assert everything == [float(i) for i in range(3000)]
