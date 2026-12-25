"""Incremental Arrow IPC event reader for the UI.

Reads events from disk efficiently by tracking batch position,
so each poll only reads newly appended batches.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pyarrow as pa
import pyarrow.ipc as ipc

from testerkit.data._event_json import read_event_json

logger = logging.getLogger(__name__)


class EventReader:
    """Incremental Arrow IPC event reader for a session."""

    def __init__(self, arrow_path: Path) -> None:
        self._path = arrow_path
        self._batch_offset: int = 0

    def read_new(self) -> list[dict]:
        """Read events added since last call."""
        if not self._path.exists() or self._path.stat().st_size == 0:
            return []
        try:
            reader = ipc.open_stream(pa.OSFile(str(self._path), "rb"))
        except (pa.ArrowInvalid, OSError):
            return []

        events: list[dict] = []
        batch_idx = 0
        while True:
            try:
                batch = reader.read_next_batch()
            except StopIteration:
                break
            except pa.ArrowInvalid:
                break  # Truncated stream — stop at last complete batch
            if batch_idx < self._batch_offset:
                batch_idx += 1
                continue
            batch_idx += 1
            json_col = batch.column("json")
            for j in range(batch.num_rows):
                try:
                    events.append(read_event_json(json_col[j].as_py()))
                except (json.JSONDecodeError, TypeError) as exc:
                    logger.warning(
                        "Skipping malformed event in batch %d row %d: %s",
                        batch_idx - 1,
                        j,
                        exc,
                    )
                    continue
        self._batch_offset = batch_idx
        return events

    def read_all(self) -> list[dict]:
        """Read all events from the beginning."""
        self._batch_offset = 0
        return self.read_new()
