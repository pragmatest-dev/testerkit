"""FileStore — durable artifact storage for non-numeric blobs.

Session-scoped, MIME-typed (later), format-portable. Reached by test authors
indirectly via ``observe()``/``verify()`` routing (when the value is
non-channel-shaped); reachable directly via ``files.write()`` /
``filestore.stream()`` for power-user cases.

URI scheme: ``file://{date}/{session_id}/{filename}`` — a logical reference. The
FileStore resolves to the active backend (today: local FS) so the URI is
backend-opaque and stays valid across future backend swaps.

On-disk layout (local backend): ``{data_dir}/files/{date}/{session_id}/{filename}``.

See ``docs/_internal/explorations/data-stores.md`` for the design.

Module-level factory ``get_filestore()`` returns a process-wide singleton
bound to the canonical ``resolve_data_dir()``. Callers from the verb layer
(``Context.observe``, future ``observer.read``) reach FileStore through
this factory rather than constructing per-call.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from itertools import count
from pathlib import Path
from typing import Any
from uuid import UUID

from testerkit.data.files.models import FILE_METADATA_SCHEMA_VERSION, FileArtifactMetadata
from testerkit.data.files.serializers import (
    Serializer,
    find_serializer,
    register_serializer,
)
from testerkit.data.files.store import FileStore

__all__ = [
    "FILE_METADATA_SCHEMA_VERSION",
    "FileArtifactMetadata",
    "FileStore",
    "Serializer",
    "find_serializer",
    "get_filestore",
    "register_serializer",
    "run_file_store",
    "write_run_file",
]


_filestore: FileStore | None = None


def get_filestore() -> FileStore:
    """Return the process-wide ``FileStore`` singleton.

    Lazily constructs on first call, bound to the canonical
    ``resolve_data_dir()``. All verb-layer callers (observe / verify
    blob paths; future observer.read blob paths) reach FileStore via
    this factory.

    For test isolation, use ``_reset_for_tests()`` between tests that
    want a fresh data-dir resolution.
    """
    global _filestore
    if _filestore is None:
        _filestore = FileStore()
    return _filestore


def run_file_store(data_dir: Path | str | None) -> FileStore:
    """The store that holds a run's files: that of the run's own data folder.

    The process-wide store when *data_dir* is its folder, so a configured files backend
    keeps applying; else a local store in *data_dir*.
    """
    store = get_filestore()
    if data_dir is None or Path(data_dir).resolve() == store._data_dir.resolve():
        return store
    return FileStore(_data_dir=data_dir)


def read_run_file(
    data_dir: Path | str | None,
    name: str,
    *,
    session_id: str,
    run_id: str | None,
    started_at: datetime,
    extension: str = ".json",
) -> bytes | None:
    """One of a run's files (``run_config.yaml``), or ``None`` when it is not saved.

    Read by address from the run's file store, which may be a configured files backend:
    ``file://{date}/{session_id}/{name}{extension}``, numbered ``{name}_2`` and on when
    several runs of one session saved theirs.
    """
    store = run_file_store(data_dir)
    started = started_at.astimezone(UTC).date()
    # The file is written just after the run starts, so it can carry the next day's date.
    for date in (started, started + timedelta(days=1)):
        for number in count(1):
            suffix = f"_{number}" if number > 1 else ""
            uri = f"file://{date.isoformat()}/{session_id}/{name}{suffix}{extension}"
            meta = store.read_attributes(uri)
            if meta is None:
                break
            if meta.run_id == run_id and (raw := store.read(uri)) is not None:
                return raw
    return None


def write_run_file(
    name: str,
    value: Any,
    *,
    run_id: UUID,
    session_id: UUID,
    data_dir: Path | str | None,
    attributes: dict[str, Any],
) -> str:
    """Write one of a run's files (``run_config.yaml``) into the run's data folder."""
    return run_file_store(data_dir).write(
        name, value, session_id=str(session_id), run_id=run_id, attributes=attributes
    )


def _reset_for_tests() -> None:
    """Discard the cached FileStore singleton.

    Tests that mutate ``TESTERKIT_HOME`` or other data-dir resolution
    inputs between cases call this to force re-resolution on the next
    ``get_filestore()``. Production code never calls this.
    """
    global _filestore
    _filestore = None
