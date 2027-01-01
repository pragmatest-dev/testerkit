"""FileStore — durable file artifact storage, session-scoped.

Holds non-numeric blobs: images, video, vendor files (.tdms), NPZ
waveforms, JSON exports, anything that fits the file-shaped pattern
(one artifact, one URI). Companion to ChannelStore for typed numeric
streaming; not for ChannelStore-shaped data (rejected by ChannelStore
via ``classify_value``).

URI format:    ``file://{date}/{session_id}/{filename}``
On disk:       ``{data_dir}/files/{date}/{session_id}/{filename}``

A file kept once per project (a prompt's picture) is named by its bytes instead:
``file://_content/{sha256}.{ext}``. It belongs to no session.
Sidecar:       ``{filename}.meta.json`` (item 1c — MIME + size +
               user attributes)

Filename convention:
- with ``vector_id``:  ``{vector_id_short}_{name}.{ext}``
- without:             ``{name}.{ext}``
- on collision:        ``_2``, ``_3``, … suffix (preserves claim-check
  immutability — repeated puts create distinct files; for the vector's output
  of that name the last write wins, separately, at materialization)

Type dispatch + MIME convention live in
:mod:`testerkit.data.files.serializers` (build items 12 + 13). Custom
types either expose ``testerkit_serialize(dest)`` (the protocol) or
register via :func:`register_serializer`.

Streaming sink lands in 1b. Migration of the two legacy ``_ref``
dirs lands in 1d.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID

from testerkit.data._catalog_keys import CONTENT_FOLDER, FILE_URI_SCHEME, file_name_part
from testerkit.data.data_dir import files_folder, resolve_data_dir
from testerkit.data.files._backend import BlobBackend, resolve_files_backend
from testerkit.data.files.catalog import catalog_row
from testerkit.data.files.catalog_manager import (
    push_artifact as _catalog_push,
)
from testerkit.data.files.models import FileArtifactMetadata
from testerkit.data.files.serializers import find_serializer
from testerkit.data.files.streaming import StreamingSink, _BaseSink, get_format
from testerkit.data.pictures import PICTURE_TYPES
from testerkit.execution.step_timeout import held_step_timeout
from testerkit.utils.renamed_keywords import renamed_keywords

if TYPE_CHECKING:
    from testerkit.data.event_log import EventLog

logger = logging.getLogger(__name__)

_SIDECAR_SUFFIX = ".meta.json"


def _is_json_object(data: bytes | None) -> bool:
    try:
        return data is not None and isinstance(json.loads(data), dict)
    except ValueError:
        return False


# Truncate vector_id to N chars for filename prefix (audit trail
# without bloating). Matches existing ``VECTOR_ID_LENGTH`` convention
# in ``data/backends/_row_helpers.py``.
_VECTOR_ID_LENGTH = 8


class FileStore:
    """Durable file artifact storage, session-scoped.

    Typical use is indirect — ``observe()`` / ``verify()`` route
    non-channel-shaped values here automatically. Direct use is for
    power-user cases (the streaming sink lands in build item 1b; for
    one-shot puts, callers can go through this class today).

    Holds non-numeric blobs only — not channel-shaped numerics (those
    go to ChannelStore). The dispatch decision is the caller's; this
    store does not type-check the incoming value beyond what its
    serializer can handle.

    Per build item 1c, every put writes a sidecar
    ``{filename}.meta.json`` next to the artifact carrying
    :class:`FileArtifactMetadata` (mime / extension / size_bytes /
    user attributes). Read it back with :meth:`read_attributes`.
    """

    def __init__(
        self, *, _data_dir: Path | str | None = None, backend_uri: str | None = None
    ) -> None:
        self._data_dir = resolve_data_dir(_data_dir)
        self._files_dir = files_folder(self._data_dir)
        # Blob bytes flow through this backend (local disk by default; an
        # object store by config — the only thing that changes for a swap).
        # Default root is self._files_dir so it tracks whatever resolved the
        # data dir (incl. test monkeypatches); env/config override only when
        # no explicit _data_dir was given.
        # Resolved as files_place() does, so that a linked data folder is one place.
        self._place = resolve_files_backend(
            self._files_dir.resolve(),
            allow_override=_data_dir is None,
            backend_uri=backend_uri,
        )
        self._backend = BlobBackend.from_uri(self._place)

    @renamed_keywords({"resource": "instrument_resource_name"})
    def write(
        self,
        name: str,
        value: Any,
        *,
        session_id: str,
        vector_id: str | None = None,
        attributes: dict[str, Any] | None = None,
        instrument_role: str = "",
        instrument_resource_name: str = "",
        run_id: UUID | None = None,
    ) -> str:
        """Write ``value`` to FileStore; return its ``file://`` URI.

        Args:
            name: Logical name for the artifact (e.g.
                ``"scope.ch1.capture"``). Forms the bulk of the
                filename. Should not include extension; extension is
                chosen by the registry (build item 12).
            value: The value to write. Routed through
                :func:`testerkit.data.files.serializers.find_serializer`
                — see that module for the built-in convention table
                and the ``testerkit_serialize`` protocol /
                :func:`register_serializer` extension points.
                Last-resort fallback is pickle with a
                ``RuntimeWarning`` naming the type.
            session_id: Session this artifact belongs to. Required.
                Callers (verb layer) pull from the active-session
                ContextVar.
            vector_id: Optional vector context. When provided, the
                first 8 chars prefix the filename for audit
                (matches existing convention).
            attributes: User-supplied metadata bag persisted into the
                sidecar (item 1c). ``None`` writes an empty
                attributes dict. The bag is round-trippable via
                :meth:`read_attributes`.
            instrument_role: Optional provenance — the station-config
                instrument role (e.g. ``"scope"``, ``"psu"``) that
                produced this artifact. Populated when a Waveform /
                channel-shaped value falls through to FileStore from
                ``Context.observe`` because no ChannelStore was wired
                (bare-Context bringup tests). Without this the FileStore
                fallback path would silently lose the provenance the
                ChannelStore descriptor would have captured.
            instrument_resource_name: Optional provenance — VISA / network resource
                string for the instrument (paired with
                ``instrument_role``). Same population path as above.

        Returns:
            URI of the form ``file://{date}/{session_id}/{filename}``.
            The filename reflects the actual on-disk name (including
            any collision-avoidance ``_2`` / ``_3`` suffix).

        Raises:
            TypeError: ``resource`` was passed (use ``instrument_resource_name``).
        """
        serializer = find_serializer(value)
        # Path values: the source file's suffix wins over the
        # serializer's default ``.bin`` so e.g. ``capture.tdms`` stays
        # ``.tdms`` on disk.
        if isinstance(value, Path):
            ext = value.suffix or serializer.extension
        else:
            ext = serializer.extension
        prefix = f"{vector_id[:_VECTOR_ID_LENGTH]}_" if vector_id else ""

        filename, key = self._claim_key(session_id, f"{prefix}{name}", ext)

        # Serialize to a local staging path (suffix preserved — writers like
        # np.savez rename themselves otherwise), then publish atomically to
        # the blob backend: a same-fs rename locally, an upload remotely. A
        # crash mid-serialize leaves the staging temp, never a published
        # artifact the catalog could point at.
        try:
            staged = self._backend.stage_path(key)
            try:
                serializer.write(value, staged)
            except BaseException:  # a step's time limit or a Ctrl-C too: no half file stays
                staged.unlink(missing_ok=True)
                raise
            # The artifact and its sidecar are one record, and the catalog push takes locks:
            # the time limit waits until all three are done.
            with held_step_timeout():
                self._backend.publish_atomic(staged, key)

                # Item 1c: write the sidecar metadata. size_bytes is read back from
                # the backend after publish so it reflects the actual stored size.
                # The sidecar pairs the artifact one-to-one (mime, size, attributes);
                # backend.write_bytes is atomic (temp+rename local, single PUT remote)
                # so it either lands fully or not at all.
                metadata = FileArtifactMetadata(
                    mime=serializer.mime,
                    extension=ext,
                    size_bytes=self._backend.size(key) or 0,
                    attributes=dict(attributes or {}),
                    instrument_role=instrument_role,
                    instrument_resource_name=instrument_resource_name or None,
                    run_id=str(run_id) if run_id else None,
                )
                self._backend.write_bytes(
                    f"{key}{_SIDECAR_SUFFIX}", metadata.model_dump_json().encode()
                )

                uri = f"{FILE_URI_SCHEME}{key}"
                # Keep the daemon's warm catalog current (req 2). Best-effort and
                # non-spawning: skips silently if no daemon is running, and the
                # sidecar is the durable truth a restart rebuilds from. The catalog
                # stores the backend ``key`` (not an absolute path) so resolution
                # stays backend-agnostic.
                _catalog_push(
                    self._files_dir,
                    catalog_row(
                        uri=uri,
                        session_id=session_id,
                        name=filename,
                        key=key,
                        meta=metadata,
                        created_at=datetime.now(UTC),
                    ),
                    self._place,
                )
                return uri
        finally:
            self._release_key(key)

    def _keep_content(self, data: bytes, ending: str) -> str:
        """Keep the picture *data* once; return its ``file://_content/...`` URI.

        The name is the SHA-256 of the bytes and *ending* says their type, so the same bytes
        again only give the address of the file that is there. Processes that save the same
        bytes at once each write a file of their own name and move it into place: the address
        never holds a part of a file.
        """
        filename = f"{hashlib.sha256(data).hexdigest()}{ending}"
        key = f"{CONTENT_FOLDER}/{filename}"
        uri = f"{FILE_URI_SCHEME}{key}"
        metadata = FileArtifactMetadata(
            mime=PICTURE_TYPES[ending], extension=ending, size_bytes=len(data)
        )
        with held_step_timeout():
            self._publish_once(key, data)
            sidecar = f"{key}{_SIDECAR_SUFFIX}"
            # A sidecar that reads is left as it is: a newer version may have written it.
            if not _is_json_object(self._backend.read_bytes(sidecar)):
                self._backend.write_bytes(sidecar, metadata.model_dump_json().encode())
            _catalog_push(
                self._files_dir,
                catalog_row(
                    uri=uri,
                    session_id=None,
                    name=filename,
                    key=key,
                    meta=metadata,
                    # When it was first saved, however often it is saved again.
                    created_at=self._backend.modified_at(key) or datetime.now(UTC),
                ),
                self._place,
            )
        return uri

    def _publish_once(self, key: str, data: bytes) -> None:
        """Put *data* at *key* unless it is there already; a damaged copy is written again."""
        if self._backend.size(key) == len(data) and self._backend.read_bytes(key) == data:
            return
        try:
            self._backend.write_bytes(key, data)
        except OSError:
            # Windows refuses to replace a file that another process is reading: the other
            # process put the same bytes there.
            if self._backend.read_bytes(key) != data:
                raise

    def open_stream(
        self,
        name: str,
        *,
        format: str,
        session_id: str,
        vector_id: str | None = None,
        attributes: dict[str, Any] | None = None,
        event_log: EventLog | None = None,
        run_id: UUID | None = None,
        checkpoint_interval_seconds: float | None = None,
    ) -> StreamingSink:
        """Open a streaming sink — one file, written incrementally.

        Build item 2 (C5). Companion to :meth:`write` for cases where
        bytes arrive over time rather than all-at-once (continuous DAQ,
        video capture, line-delimited logs). The sink:

        - allocates the artifact's backend key (collision-safe via the
          same ``_claim_key`` scheme as :meth:`write`)
        - emits :class:`FileStarted` on open
        - pushes the new bytes as an ephemeral frame after every
          :meth:`write` (via the files service, not the event log) so
          live consumers receive them push-style, no poll
        - emits :class:`FileEnded` on :meth:`close` (carries final
          ``file://`` URI + total size)
        - writes the item-1c sidecar metadata + catalog row on close

        Live consumers subscribe to the stream's frames and receive each
        new chunk push-style; the final URI arrives in
        :class:`FileEnded`. See the
        :mod:`testerkit.data.files.streaming` module docstring for format
        coverage + caveats per format on partial-decode-during-write.

        Args:
            name: Artifact name (becomes part of the filename).
            format: One of the registered streaming formats —
                ``"raw"``, ``"jsonl"``, ``"tdms"``, ``"h5"`` in
                v0.2.0. See :func:`testerkit.data.files.streaming.registered_formats`.
            session_id: Session this artifact belongs to. Required.
            vector_id: Optional vector context; first 8 chars prefix
                the filename for audit.
            attributes: User-supplied metadata bag — persisted into
                the item-1c sidecar at close.
            event_log: Event log to emit Stream* events into. ``None``
                is allowed (silent writes — useful for tests of the
                file path in isolation); production paths always plumb
                this from the active session.
            run_id: Optional run UUID stamped on Stream* events.

        Returns:
            A :class:`StreamingSink` — context-manageable; call
            :meth:`StreamingSink.close` (or use a ``with`` block) to
            finalize and receive the ``file://`` URI.
        """
        fmt = get_format(format)
        prefix = f"{vector_id[:_VECTOR_ID_LENGTH]}_" if vector_id else ""
        filename, key = self._claim_key(session_id, f"{prefix}{name}", fmt.extension)
        uri = f"{FILE_URI_SCHEME}{key}"

        # Capture for sidecar write at close
        attrs_for_sidecar = dict(attributes or {})

        def _finalize(staged: Path | None) -> None:
            # Format sinks (tdms/h5) staged to a local path → publish it now;
            # raw/jsonl already published by closing the backend output stream.
            # Then the sidecar + catalog row — the same durable tail write() runs.
            if staged is not None:
                self._backend.publish_atomic(staged, key)
            self._release_key(key)
            metadata = FileArtifactMetadata(
                mime=fmt.mime,
                extension=fmt.extension,
                size_bytes=self._backend.size(key) or 0,
                attributes=attrs_for_sidecar,
                run_id=str(run_id) if run_id else None,
            )
            self._backend.write_bytes(
                f"{key}{_SIDECAR_SUFFIX}", metadata.model_dump_json().encode()
            )
            self._mark_date_written(key)
            _catalog_push(
                self._files_dir,
                catalog_row(
                    uri=uri,
                    session_id=session_id,
                    name=filename,
                    key=key,
                    meta=metadata,
                    created_at=datetime.now(UTC),
                ),
                self._place,
                str(sink.file_id),
            )

        common: dict[str, Any] = {
            "uri": uri,
            "files_dir": self._files_dir,
            "name": name,
            "format_name": format,
            "session_id": session_id,
            "event_log": event_log,
            "run_id": run_id,
        }
        if fmt.needs_local_path:
            # nptdms / h5py need a seekable local file; stage there, publish on close.
            staged = self._backend.stage_path(key)
            sink = fmt.open(path=staged, finalizer=lambda: _finalize(staged), **common)
        else:
            # raw/jsonl write straight to the backend output stream (local file /
            # S3 multipart) — completes on close, so no separate publish step.
            stream = self._backend.open_output_stream(key)
            sink = fmt.open(stream=stream, finalizer=lambda: _finalize(None), **common)
        # Stream liveness cadence is set post-construction so custom formats
        # (any StreamingSink) need not accept it; only _BaseSink subclasses
        # carry the checkpoint machinery.
        if checkpoint_interval_seconds is not None and isinstance(sink, _BaseSink):
            sink._checkpoint_interval_seconds = checkpoint_interval_seconds
        return sink

    def read(self, uri: str) -> bytes | None:
        """Return the full bytes of the artifact at ``uri``, or ``None``.

        The store serves the file — callers never touch the filesystem
        or know where the bytes live. Goes through the blob backend, so
        a remote (S3/GCS) backend serves the same way as local disk.
        """
        key = self._resolve_key(uri)
        return None if key is None else self._backend.read_bytes(key)

    def read_range(self, uri: str, *, offset: int = 0, length: int | None = None) -> bytes | None:
        """Range-read ``[offset, offset+length)`` of ``uri`` (HTTP Range)."""
        key = self._resolve_key(uri)
        return None if key is None else self._backend.read_range(key, offset=offset, length=length)

    def size(self, uri: str) -> int | None:
        """Stored byte size of the artifact at ``uri``, or ``None``."""
        key = self._resolve_key(uri)
        return None if key is None else self._backend.size(key)

    def modified_at(self, uri: str) -> datetime | None:
        """Last-modified time of the artifact at ``uri``, or ``None``.

        Backend-portable (local mtime / object-store LastModified). For an
        immutable write-once artifact this is effectively its creation time.
        """
        key = self._resolve_key(uri)
        return None if key is None else self._backend.modified_at(key)

    def open_input(self, uri: str) -> Any:
        """Open a streaming read handle for ``uri`` (caller closes it), or ``None``.

        Returns a random-access ``pyarrow.NativeFile`` so a consumer can stream
        a large artifact in chunks rather than buffering it whole — sequential
        reads become ranged GETs on a remote backend.
        """
        key = self._resolve_key(uri)
        return None if key is None else self._backend.open_input(key)

    def read_attributes(self, uri: str) -> FileArtifactMetadata | None:
        """Return the :class:`FileArtifactMetadata` for ``uri``, or None.

        ``None`` when the URI doesn't resolve to a FileStore artifact, or
        when its sidecar is missing (e.g. an artifact put before item 1c
        landed). The sidecar is read through the backend like any blob.

        Args:
            uri: A ``file://{date}/{session_id}/{filename}`` URI returned
                by :meth:`put`.
        """
        key = self._resolve_key(uri)
        if key is None:
            return None
        raw = self._backend.read_bytes(f"{key}{_SIDECAR_SUFFIX}")
        if raw is None:
            return None
        return FileArtifactMetadata.model_validate_json(raw)

    def delete(self, uri: str) -> None:
        """Delete the artifact at ``uri`` and its sidecar (best-effort).

        A no-op when the URI doesn't resolve. Removes the blob bytes through
        the backend; the catalog row, if any, clears when the service next
        rescans (the sidecar — its durable source — is gone).
        """
        key = self._resolve_key(uri)
        if key is None:
            return
        self._backend.delete(key)
        self._backend.delete(f"{key}{_SIDECAR_SUFFIX}")

    def close(self) -> None:
        """No-op — FileStore holds no service ref or background thread.

        Present so FileStore satisfies the optional-close store contract
        (usable as ``with FileStore(...) as fs:``) like the other stores.
        """

    def __enter__(self) -> FileStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _resolve_key(self, uri: str) -> str | None:
        """Map a ``file://`` URI to its backend-relative key — pure parsing.

        The URI carries the full key (``{date}/{session_id}/{filename}``), so
        resolution is a string strip: no catalog lookup, no disk scan, no
        daemon. The key is identical across backends; the backend root is
        config, so a local→remote swap is transparent and a point read needs
        no index (the catalog daemon serves queries/discovery, not point
        resolution). ``None`` for a non-``file://`` URI, an empty key, one that
        names a sidecar, or one with a ``..`` part: an address can come from an
        HTTP caller and must not lead out of the store's root.
        """
        if not uri.startswith(FILE_URI_SCHEME):
            return None
        key = uri[len(FILE_URI_SCHEME) :]
        # Refuse empty keys + sidecars (so a caller can't read one as an artifact).
        if not key or key.endswith(_SIDECAR_SUFFIX):
            return None
        if ".." in key.replace("\\", "/").split("/"):
            return None
        return key

    # ----- internals -------------------------------------------------

    def _mark_date_written(self, key: str) -> None:
        """Note that the date folder of *key* has a file that was finished on a later day.

        A recording that runs for days is filed under the day it started, which the upload
        has stopped reading. It also reads the date folders of this data folder that were
        written since: setting the folder's time here says so, wherever the files are kept.
        """
        day = key.split("/", 1)[0]
        if day != datetime.now(UTC).date().isoformat():
            folder = self._files_dir / day
            try:
                folder.mkdir(parents=True, exist_ok=True)
                os.utime(folder)
            except OSError as exc:  # a share that refuses it: the recording is saved
                logger.warning(
                    "The folder time of %s was not set, so `testerkit forward` may miss %s: %s. "
                    "`testerkit forward --full-check` sends it.",
                    folder,
                    key,
                    exc,
                )

    def _claim_key(self, session_id: str, stem: str, ext: str) -> tuple[str, str]:
        """``(filename, backend key)`` that no artifact has and no open write holds.

        The key is ``{date}/{session_id}/{filename}``, where ``date`` is the UTC
        date of *now*, matching the date-partitioning of ``events/`` and
        ``channels/``. The first filename is ``{stem}{ext}``, then ``_2``, ``_3``,
        …, so a repeated put never overwrites an existing artifact's bytes.

        The backend answers what exists. The claim covers the time until it does:
        an object store shows nothing before the upload completes. It is a file that
        only one can create, because the sites of a session are processes of their own.
        Release it with :meth:`_release_key` once the artifact is published. The claim of
        a process that was killed stays, and only its name is skipped.
        """
        folder = f"{datetime.now(UTC).date().isoformat()}/{session_id}"
        tail = ext
        n = 1
        with held_step_timeout():
            while True:
                # The reserve is what the sidecar's temporary name adds.
                filename = f"{file_name_part(stem, suffix=tail, reserve=26)}{tail}"
                key = f"{folder}/{filename}"
                if self._claim(key):
                    # Asked after the claim: another process publishes before it releases.
                    if not self._backend.exists(key):
                        return filename, key
                    self._release_key(key)
                n += 1
                tail = f"_{n}{ext}"

    def _claim_file(self, key: str) -> Path:
        # A folder of its own: with an object store, no folder of the session is on this disk.
        return self._files_dir / "_claims" / hashlib.sha256(key.encode()).hexdigest()[:32]

    def _claim(self, key: str) -> bool:
        """Whether *key* was free to claim, for every process that uses this data folder."""
        path = self._claim_file(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.touch(exist_ok=False)
        except FileExistsError:
            return False
        return True

    def _release_key(self, key: str) -> None:
        with held_step_timeout():
            self._claim_file(key).unlink(missing_ok=True)
