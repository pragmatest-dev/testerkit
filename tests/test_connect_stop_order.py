"""``StationConnection.stop`` closes the channels before it ends the session (#63).

No daemon: the channel store does not serve, and the event log is read from its file.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from testerkit.connect import StationConnection
from testerkit.data._duckdb_daemon import _fence_post_seal
from testerkit.data.channels.store import ChannelStore
from testerkit.data.event_log import EventLog, read_event_file
from testerkit.data.events import SessionEnded
from testerkit.models.station import StationDefinition


def test_stop_keeps_the_channel_ended_of_the_session(tmp_path: Path) -> None:
    connection = StationConnection(StationDefinition(id="s", name="S"))
    session_id = connection._session_id
    log = EventLog(tmp_path / "events", session_id)
    connection._channel_store = ChannelStore(tmp_path, session_id, event_log=log)
    connection._scope = SimpleNamespace(  # type: ignore[assignment]
        emit_ended=lambda: log.emit(SessionEnded(session_id=session_id)),
        close_stores=log.close,
    )
    connection._started = True
    connection._channel_store.write("vout", 1.0)

    connection.stop()

    table, _ = read_event_file(log.path)
    assert table is not None
    kept, _ = _fence_post_seal(table, set())
    types = kept.column("event_type").to_pylist()
    assert types[-2:] == ["channel.ended", "session.ended"]
