"""Many channel files from one store, for tests of what reads many files.

A store keeps one growing file per stream and day. This ends the file at every flush.
"""

from __future__ import annotations

import pyarrow as pa
import pytest

from testerkit.data.channels.store import _ChannelWriter


@pytest.fixture
def file_per_flush(monkeypatch: pytest.MonkeyPatch) -> None:
    grew = _ChannelWriter._on_flush

    def ending(self: _ChannelWriter, batch: pa.RecordBatch) -> None:
        grew(self, batch)
        self._end_segment()

    monkeypatch.setattr(_ChannelWriter, "_on_flush", ending)
