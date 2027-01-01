"""Canonical catalog-family grain keys — PRIVATE, internal dedup identity.

**Not public library surface**, same status as ``_schema_keys.py`` (the
fact-table family's grain module, which this one is the catalog-family
sibling of — see that module's docstring for the shared rationale). A bench
client has no reason to import an ingest surface's dedup identity; this
module exists so the LOGICAL grain for each **catalog-family** store
(events / files / channels — Arrow/Flight + Postgres-catalog stores served
by windowed/keyed reads, docs/25, as opposed to `_schema_keys.py`'s flat
BigQuery MERGE tables) is defined exactly once and consumed by every
internal renderer of it: the local stores that already enforce it (the WAL's
own event ``id``, `data/files/catalog.py`'s `file_catalog.uri PRIMARY KEY`,
`data/channels/index.py`'s query-time sample dedup) and the cloud's Postgres
catalog backends (`testerkit_server`'s `events_backend.py` / `files_backend.py`
/ `channels_backend.py`).

**Share the grain, not the storage engine.** Each `*_KEY` tuple is the
LOGICAL identity — plain field names, engine-agnostic. The cloud's tables key
on ``(org_id, *KEY)`` (org is the added tenancy dimension; see docs/42 §1.4).

- ``EVENTS_KEY`` — an event's own ``id`` (globally unique, minted once by its
  producer). Enforced today by the cloud's `events_index` `PRIMARY KEY
  (org_id, id)`; locally the WAL never duplicates an id by construction (no
  local uniqueness constraint enforces it — it doesn't need to, one writer,
  one id, once).
- ``FILES_KEY`` — a FileStore artifact's ``uri`` (``file://{date}/{session_id}/
  {name}``, minted once by `FileStore.write`/`open_stream` and never reused —
  see `data/files/store.py`). This is the field `data/files/catalog.py`
  primary-keys `file_catalog` on and upserts (`ON CONFLICT (uri) DO UPDATE`) —
  a re-landed uri REFRESHES its row, a new uri is a distinct artifact even
  with byte-identical content. ``content_hash`` is deliberately NOT part of
  this grain — it is a bandwidth/change-detection optimization, never
  identity (docs/42 §0: this is precisely the bug the cloud had).
- ``CHANNEL_SAMPLE_KEY`` — the full logical identity of one channel sample:
  ``(channel_id, wiring, session_id, writer_key, sample_offset)`` (Y218 (79)).
  ``writer_key`` is the id of the writer, one producing process (``""`` for data written by
  TesterKit 0.7). ``wiring`` is the
  stream's wiring tag (``wiring_tag``: a function of ``instrument_role``,
  ``instrument_channel`` and ``uut_pin``; ``""`` for an unwired stream), so the key
  names the stream, and each writer counts its ``sample_offset`` on it from 0, contiguous.
  Both consumers that dedup on it (`data/channels/index.py`'s `ChannelIndex.query`,
  the cloud's `channels_backend.windowed_series`) apply it INSIDE a call already
  scoped to one `channel_id` (a `WHERE channel_id = ?` / a `list_window(channel_id=
  ...)`-pruned segment set respectively), so `channel_id` is constant there, not
  absent from the grain. A table without a `wiring` or `writer_key` column compares the
  columns it has. A sample with an unstamped
  `sample_offset` (`NULL` or negative — legacy, pre-cursor data) is never
  collapsed by either consumer; see `data.channels.window.dedup_on_sample_offset`,
  the single shared implementation both `ChannelIndex.query` and
  `windowed_series` call.
"""

from __future__ import annotations

import re
from pathlib import PureWindowsPath

EVENTS_KEY: tuple[str, ...] = ("id",)

FILES_KEY: tuple[str, ...] = ("uri",)

# The column names of one channel sample's identity — named so no reader unpacks
# ``CHANNEL_SAMPLE_KEY`` by position or spells a column as a bare literal.
SAMPLE_CHANNEL_COL = "channel_id"
SAMPLE_WIRING_COL = "wiring"
SAMPLE_SESSION_COL = "session_id"
SAMPLE_WRITER_COL = "writer_key"
SAMPLE_OFFSET_COL = "sample_offset"

CHANNEL_SAMPLE_KEY: tuple[str, ...] = (
    SAMPLE_CHANNEL_COL,
    SAMPLE_WIRING_COL,
    SAMPLE_SESSION_COL,
    SAMPLE_WRITER_COL,
    SAMPLE_OFFSET_COL,
)

# The URI scheme every FileStore artifact reference carries (`data/files/store.py`).
# Exported so a consumer that needs the backend-relative key encoded in a uri
# (the cloud's object-storage key derivation) can strip it via
# :func:`file_storage_key` instead of hand-rolling the same string slice
# `FileStore._resolve_key` already performs locally.
FILE_URI_SCHEME = "file://"

# The folder of the files store that holds each file once, named by its bytes
# (``_content/<sha256>.<ext>``). It is no date folder, so ``data prune`` never touches it.
CONTENT_FOLDER = "_content"


def file_storage_key(uri: str) -> str:
    """The backend-relative key encoded in a ``file://`` URI — pure parsing,
    mirroring `data.files.store.FileStore._resolve_key`'s own slice so a
    `file://` URI maps to the same key shape everywhere a consumer (local or
    cloud) needs to turn the identity back into a storage location. Raises
    ``ValueError`` for a non-``file://`` uri — callers here always hold a uri
    that already passed through `FileStore.write`, so an unrecognized scheme
    is a caller bug, not tolerable input.
    """
    if not uri.startswith(FILE_URI_SCHEME):
        raise ValueError(f"not a file:// uri: {uri!r}")
    return uri[len(FILE_URI_SCHEME) :]


def is_plain_file_name(name: str) -> bool:
    """Whether *name* is a file name with no path in it, so joining it to a folder stays there.

    Windows' rules cover both slashes and a drive letter, on every system.
    """
    return name not in ("", ".", "..") and PureWindowsPath(name).name == name


# What Linux or Windows does not take in a file name.
_NOT_IN_A_FILE_NAME = re.compile(r'[/\\:*?"<>|\x00-\x1f\x7f-\x9f]')
_WINDOWS_DEVICES = frozenset(
    ["CON", "PRN", "AUX", "NUL"]
    + [f"{device}{n}" for device in ("COM", "LPT") for n in "0123456789¹²³"]
)
_NAME_BYTES = 255  # the longest file name, in UTF-8 bytes


def file_name_part(text: str, *, prefix: str = "", suffix: str = "", reserve: int = 0) -> str:
    """*text* made usable as the part of the file name ``prefix + part + suffix``.

    Characters that cannot be in a file name become ``_``, as do the dots and spaces that
    Windows drops from the end of a name and a name it keeps for a device. A long text is cut,
    between characters, so that the name and ``reserve`` more bytes (for the longer temporary
    names used while it is written) fit. A text with none of this comes back as it is. For file
    names only: the value in the data is never changed.
    """
    # Text that UTF-8 cannot hold encodes as "?", which is replaced like any other.
    part = _NOT_IN_A_FILE_NAME.sub("_", text.encode(errors="replace").decode())
    if not prefix and (not suffix or suffix.startswith(".")):
        if part.split(".")[0].rstrip(" ").upper() in _WINDOWS_DEVICES:
            part = f"_{part}"
    room = _NAME_BYTES - reserve - len(prefix.encode()) - len(suffix.encode())
    part = part.encode()[: max(room, 0)].decode(errors="ignore")
    if not suffix:
        kept = part.rstrip(". ")
        part = kept + "_" * (len(part) - len(kept))
    return part
