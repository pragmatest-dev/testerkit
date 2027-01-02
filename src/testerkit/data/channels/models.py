"""Data models for the channel store.

Channel metadata (ChannelDescriptor) is written once per channel.
Raw data uses typed Arrow schemas based on value_type.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Any, ClassVar, Literal, NamedTuple

import numpy as np
import pyarrow as pa
from pydantic import (
    BaseModel,
    Field,
    SerializerFunctionWrapHandler,
    computed_field,
    model_serializer,
)

from testerkit.data._json_numbers import SPELLED
from testerkit.data.models import RefusesOldNames, Waveform, _utcnow
from testerkit.data.schema_versions import CURRENT_SCHEMA_VERSION, SchemaStore


class StreamKey(NamedTuple):
    """A stream's identity: its signal (the channel name plus its wiring) and its
    producer's site (Y218 (22), (56), (104)).

    ``site_index`` is the number of the producing site of a multi-site launch and ``None``
    everywhere else. ``site`` is set only for a stream that 0.7 saved for a site with a
    name: that file has the name and not the number. An absent wiring field is ``""``. Build
    one with :func:`stream_key` (the single normalisation) or ``ChannelDescriptor.stream_key``.
    """

    channel_id: str
    instrument_role: str = ""
    instrument_channel: str = ""
    uut_pin: str = ""
    site_index: int | None = None
    site: str = ""

    @property
    def site_label(self) -> str:
        """The site as the wiring tag and a 0.7 link spell it; ``""`` outside a site."""
        return site_label_of(self.site_index, self.site)

    @property
    def tag(self) -> str:
        """The wiring tag (``""`` when unwired) — what the index stores per sample."""
        return (
            wiring_tag(self.instrument_role, self.instrument_channel, self.uut_pin, self.site_label)
            or ""
        )


def site_label_of(site_index: int | None, site: str = "") -> str:
    """A stream's site as one text: the name that 0.7 saved, else the number, else ``""``."""
    if site:
        return site
    return "" if site_index is None else str(site_index)


def stream_key(
    channel_id: str,
    instrument_role: str | None,
    instrument_channel: str | None,
    uut_pin: str | None,
    site_index: int | None = None,
    site: str | None = None,
) -> StreamKey:
    """The stream key: the channel name plus its wiring and site, absent wiring as ``""``."""
    return StreamKey(
        channel_id,
        instrument_role or "",
        instrument_channel or "",
        uut_pin or "",
        site_index,
        site or "",
    )


@lru_cache(maxsize=4096)
def wiring_tag(
    instrument_role: str | None,
    instrument_channel: str | None,
    uut_pin: str | None,
    site: str | None = None,
) -> str | None:
    """Eight hex characters identifying a wiring; ``None`` when unwired.

    ``site`` is one more input, empty outside a multi-site launch: with no site the tag is
    exactly what the three wiring fields alone give, so streams outside a multi-site launch
    keep their tags, file names and links (Y218 (104)).

    Cached: the tag is a pure function of the wiring and is read on the write path.
    """
    if not (instrument_role or instrument_channel or uut_pin or site):
        return None
    parts = (instrument_role or "", instrument_channel or "", uut_pin or "")
    joined = "\x1f".join((*parts, site) if site else parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:8]


class WiringFilter(BaseModel, frozen=True):
    """Which of a name's streams a read selects, by wiring.

    Each field: ``None`` is any value, a value is an exact match, ``""`` selects
    the streams with none of that field. ``site`` is read from links that 0.7 made, which
    name a site; everything else filters by ``site_index``. The one definition of the filter
    semantics — every surface (``channels.query``, the Flight client and hook,
    the store, the index, the channel URI, HTTP, MCP and the UI) builds and
    applies this model.
    """

    instrument_role: str | None = None
    instrument_channel: str | None = None
    uut_pin: str | None = None
    site_index: int | Literal[""] | None = None
    site: str | None = None

    @classmethod
    def from_descriptor(cls, desc: ChannelDescriptor) -> WiringFilter:
        """The filter selecting exactly the stream ``desc`` describes."""
        return cls.from_key(desc.stream_key)

    @classmethod
    def from_key(cls, key: StreamKey) -> WiringFilter:
        """The filter selecting exactly the stream ``key`` names."""
        outside = key.site_index is None and not key.site
        return cls(
            instrument_role=key.instrument_role,
            instrument_channel=key.instrument_channel,
            uut_pin=key.uut_pin,
            site_index="" if outside else key.site_index,
            site=key.site or None,
        )

    @property
    def is_any(self) -> bool:
        """True when no field narrows (every stream of the name matches)."""
        return all(value is None for _, value in self)

    def matches(self, target: StreamKey | ChannelDescriptor) -> bool:
        """Whether the stream (a key or a descriptor) passes the filter."""
        key = target if isinstance(target, StreamKey) else target.stream_key
        wiring = (
            (self.instrument_role, key.instrument_role),
            (self.instrument_channel, key.instrument_channel),
            (self.uut_pin, key.uut_pin),
            (self.site, key.site_label),
        )
        if any(want is not None and want != have for want, have in wiring):
            return False
        if self.site_index is None:
            return True
        if self.site_index == "":
            return not key.site_label
        return key.site_index == self.site_index

    def to_query_params(self) -> dict[str, str]:
        """The set fields as query parameters (``""`` is kept: it means "none")."""
        return {name: str(value) for name, value in self if value is not None}

    @classmethod
    def from_query_params(cls, params: Mapping[str, Sequence[str] | str]) -> WiringFilter:
        """Build from parsed query parameters (``parse_qs`` lists or plain strings)."""
        found: dict[str, str] = {}
        for name in cls.model_fields:
            if name in params:
                raw = params[name]
                found[name] = raw if isinstance(raw, str) else raw[0]
        return cls.model_validate(found)


class ChannelKind(StrEnum):
    """What a channel's values are, as readers list and choose channels.

    Kind is not part of a stream's identity: it follows from the value type a
    session wrote, so one stream can hold different kinds in different sessions.
    """

    NUMBER = "number"
    BOOL = "bool"
    TEXT = "text"
    LIST = "list"
    DICT = "dict"


_SCALAR_KINDS = {
    "int": ChannelKind.NUMBER,
    "float": ChannelKind.NUMBER,
    "bool": ChannelKind.BOOL,
    "str": ChannelKind.TEXT,
}


def channel_kind(value_type: str | None) -> ChannelKind | None:
    """The kind of a ``value_type``; ``None`` when it is absent or has no kind."""
    if value_type is None:
        return None
    if value_type.startswith("list"):
        return ChannelKind.LIST
    if value_type == "dict":
        return ChannelKind.DICT
    return _SCALAR_KINDS.get(value_type)


def parse_channel_kind(kind: str | None) -> ChannelKind | None:
    """A reader's ``kind`` argument (``None`` = every kind).

    Raises:
        ValueError: ``kind`` is not one of the five.
    """
    if kind is None:
        return None
    try:
        return ChannelKind(kind)
    except ValueError:
        raise ValueError(
            f"unknown channel kind {kind!r}; one of: {', '.join(ChannelKind)}"
        ) from None


SEGMENT_STEM_RE = re.compile(
    r"^(?P<name>[^~]+)(?:~(?P<wiring>[0-9a-f]{8}))?_(?P<session>[0-9a-f]{8})"
    r"(?:-(?P<writer>[0-9a-f]{8}))?(?:_(?P<seq>\d+))?$"
)
"""A channel segment file stem: ``{name}[~{wiring}]_{session8}[-{writer8}][_{seq}]``.

``writer8`` is the start of the writer's id; TesterKit 0.7 files have none. ``seq`` is not
padded, so files of one writer are ordered by the number, never by the name."""

WRITER_KEY_METADATA = b"testerkit.writer_key"
"""Arrow schema metadata key of a channel file: the full id of the writer that wrote it."""


def segment_stream_stem(m: re.Match[str]) -> str:
    """One writer's files of a stream, as the stem without its number:
    ``{name}[~{wiring}]_{session8}[-{writer8}]``."""
    wiring = f"~{m['wiring']}" if m["wiring"] else ""
    writer = f"-{m['writer']}" if m["writer"] else ""
    return f"{m['name']}{wiring}_{m['session']}{writer}"


class SubscribePolicy(StrEnum):
    """How a live subscriber's ring handles samples it hasn't drained yet.

    - ``ALL``: keep every batch (lossless while the consumer keeps up); on
      overflow drop oldest and count a gap.
    - ``LATEST``: conflate to the newest batch only (a gauge that always shows
      the current value, never a backlog).
    """

    ALL = "all"
    LATEST = "latest"


# Channel Arrow IPC stamp. Channel ``.arrow`` files are a published,
# directly-readable consumer surface (DuckDB / pandas / Polars can open them
# without TesterKit), so this is a real consumer-facing version contract. Sourced
# from the central registry (one home); see ``testerkit.data.schema_versions``.
CHANNEL_SCHEMA_VERSION = CURRENT_SCHEMA_VERSION[SchemaStore.CHANNELS]

# Channels rides the shared DuckDBFlightServer under this db name. The do_put
# descriptor is ``CHANNELS_FLIGHT_DB\0<table>`` — the put-hook reads the
# ``channel_id`` column off the wire batch, so the table slot is a constant.
CHANNELS_FLIGHT_DB = "channels"
CHANNELS_PUT_COMMAND = b"channels\0live"
# The writer's segment-closed notify rides the same do_put: a one-column batch of
# closed-segment paths under this stream key, told apart from sample batches by
# the column.
SEGMENT_NOTIFY_KEY = StreamKey("\0segments")
SEGMENT_PATH_COLUMN = "segment_path"


class ChannelDescriptor(RefusesOldNames):
    """Metadata for a single channel, written once when first seen.

    ``value_type`` is the type as Python writes it: ``float``, ``int``, ``bool``, ``str``,
    ``list[float]``, ``list[list[float]]`` and the like, ``list``, or ``dict``.
    """

    renamed_fields: ClassVar[Mapping[str, str]] = {"first_seen": "first_seen_at"}

    channel_id: str
    value_type: str = "float"  # see class docstring
    instrument_role: str = ""
    instrument_resource_name: str | None = None
    # A stream from a wired port carries the same signal-path fields a measurement
    # does (Y169): the instrument channel it reads and the UUT pin it is wired to.
    instrument_channel: str | None = None
    uut_pin: str | None = None
    # The number of the producing site of a multi-site launch; None elsewhere (Y218 (104)):
    # the site is part of the stream's identity, like the wiring.
    site_index: int | None = None
    # Only in a file that 0.7 saved for a site with a name, which has no number for it.
    site: str = ""
    unit: str | None = None
    # Producing session's host + id, stamped at registration. The registry keys
    # identity on the channel name plus its wiring (instrument_role,
    # instrument_channel, uut_pin) and site_index, per session.
    hostname: str = ""
    session_id: str = ""
    # Channel-level metadata bag. Renamed from ``properties`` to
    # ``attributes`` in build item 17 for cross-schema vocabulary
    # consistency (matches FileArtifactMetadata.attributes and
    # Waveform.attributes).
    attributes: Annotated[dict[str, Any], SPELLED] = Field(default_factory=dict)
    first_seen_at: datetime = Field(default_factory=_utcnow)

    @model_serializer(mode="wrap")
    def _leave_out_old_site(self, handler: SerializerFunctionWrapHandler):  # noqa: ANN202
        data = handler(self)
        if not data.get("site"):
            data.pop("site", None)
        return data

    @computed_field
    @property
    def kind(self) -> ChannelKind | None:
        """The kind of ``value_type`` (derived, never stored)."""
        return channel_kind(self.value_type)

    def metadata_bytes(self) -> bytes:
        """The descriptor as segment files and ``do_put`` carry it: stored fields only."""
        return self.model_dump_json(exclude={"kind"}).encode()

    @property
    def stream_key(self) -> StreamKey:
        """This descriptor's stream identity: the name plus its wiring."""
        return stream_key(
            self.channel_id,
            self.instrument_role,
            self.instrument_channel,
            self.uut_pin,
            self.site_index,
            self.site,
        )


class SessionStream(NamedTuple):
    """What one session wrote on one stream (a registry row): its kind, and when last."""

    session_id: str
    stream: StreamKey
    kind: ChannelKind | None
    last_updated_at: datetime


class ChannelRecent(BaseModel):
    """The recent-samples block of a stream's listing row: the sparkline series and
    the latest value (see ``channels_recent_query``)."""

    latest: Annotated[Any, SPELLED] = None
    samples: Annotated[list[Any], SPELLED] = Field(default_factory=list)
    last_updated_at: str | None = None


class ChannelWithRecent(ChannelDescriptor):
    """A stream's descriptor plus its ``recent`` block — one row of ``/channels``."""

    recent: ChannelRecent = Field(default_factory=ChannelRecent)


class ChannelStreamData(BaseModel):
    """One stream's rows in a multi-stream query result."""

    instrument_role: str = ""
    instrument_channel: str = ""
    uut_pin: str = ""
    site_index: int | None = None
    site: str = ""
    data: Annotated[list[dict[str, Any]], SPELLED] = Field(default_factory=list)


class ChannelQueryResult(BaseModel):
    """The result of a channel query: one stream's rows (``data``) or, when the
    name matched several streams, one entry per stream (``streams``).

    Exactly one of the two is set. :meth:`to_json` is the HTTP/MCP wire shape.
    """

    channel_id: str
    data: Annotated[list[dict[str, Any]] | None, SPELLED] = None
    streams: list[ChannelStreamData] | None = None

    def to_json(self) -> dict[str, Any]:
        """``{"channel_id", "data"}`` or ``{"channel_id", "streams": [...]}``; rows
        are passed through as the query returned them."""
        if self.streams is None:
            return {"channel_id": self.channel_id, "data": self.data or []}
        return {
            "channel_id": self.channel_id,
            "streams": [
                {
                    "instrument_role": st.instrument_role,
                    "instrument_channel": st.instrument_channel,
                    "uut_pin": st.uut_pin,
                    # Only a stream of a multi-site launch has a site.
                    **({} if st.site_index is None else {"site_index": st.site_index}),
                    **({"site": st.site} if st.site else {}),
                    "data": st.data,
                }
                for st in self.streams
            ],
        }


class ChannelSample(RefusesOldNames):
    """A single channel data point delivered to subscribers.

    Two timestamps (build item 11):

    - ``received_at`` (was ``timestamp``): when the system received
      the sample (today's ``datetime.now(UTC)`` at write time).
    - ``sampled_at``: when the instrument sampled the value at the source.
      Hardware-timestamped values (scope acquisitions, DAQ blocks)
      should set this. Nullable — drivers that don't know leave it
      ``None`` and analytics falls back to ``received_at``.
    """

    renamed_fields: ClassVar[Mapping[str, str]] = {
        "source_method": "driver_method",
        "sample_interval": "sample_interval_seconds",
    }

    channel_id: str
    received_at: datetime
    sampled_at: datetime | None = None
    value: Any
    unit: str | None = None
    sample_interval_seconds: float | None = None
    driver_method: str = ""
    session_id: str | None = None
    sample_offset: int = -1
    """Monotonic write position of the sample's stream (a channel name plus its
    wiring) within its session, stamped by the producer; each writer counts each
    stream from 0. Carried identically into the live batch and the durable segment so a
    history-to-live stitch can dedup on (session_id, wiring, writer_key, sample_offset)
    without timestamp ties. ``-1`` means unstamped. Internal ordering
    cursor — never a verb parameter."""
    writer_key: str = ""
    """The full id of the writer that produced the sample, read from the live batch's
    ``writer_key`` column (``""`` = data written by TesterKit 0.7)."""
    wiring: str = ""
    """The wiring tag (:attr:`StreamKey.tag`, ``""`` = unwired) of the sample's stream,
    read from the live batch's ``wiring`` column. A consumer of several streams of one
    name routes each live sample to its stream by this."""
    site_index: int | None = None
    """The number of the producing site of a multi-site launch (``None`` = none), read from the
    live batch's ``site_index`` column."""


def waveform_channel_fields(
    waveform: Waveform, *, observe_key: str | None = None, unit: str | None = None
) -> dict[str, Any]:
    """A waveform as ``ChannelStore.write`` keywords: its samples, with their timing,
    unit and attributes. Every writer of a waveform uses this.

    ``unit`` is the one given to ``observe`` (of ``observe_key``); a waveform that names
    another in its attributes is refused."""
    fields: dict[str, Any] = {
        # A float array, so an empty capture still has a type.
        "value": np.asarray(waveform.Y, dtype=float),
        "sample_interval_seconds": waveform.dt,
        "sampled_at": waveform.t0,
        "attributes": waveform.attributes or None,
    }
    # The waveform's two places differ only if one was changed after it was made.
    own = [u for u in (waveform.unit, waveform.attributes.get("unit")) if u is not None]
    given = own if unit is None else [*own, unit]
    if len(set(given)) > 1:
        raise ValueError(
            f"observe({observe_key!r}, unit={unit!r}): conflicts with the "
            f"Waveform's unit {own[0]!r} — pass only one."
        )
    fields["unit"] = given[0] if given else None
    return fields


class ChannelTypeError(ValueError):
    """A read covers samples whose types cannot be combined."""


# Prefix of the Flight ``extra_info`` that carries a ChannelTypeError to the client.
CHANNEL_TYPE_ERROR = b"channel-type:"


_PRIMITIVES = {bool, int, float, str, type(None)}


def _plain(value: Any) -> Any:
    """``value`` with numpy scalars, also inside lists and dicts, as Python values. A
    zero-dimensional array is one scalar."""
    if isinstance(value, np.ndarray) and value.ndim == 0:
        value = value[()]
    if isinstance(value, np.generic):
        return value.item() if value.dtype.kind in "biufU" else value
    if isinstance(value, (list, tuple)):
        if set(map(type, value)) <= _PRIMITIVES:
            return value
        items = [_plain(v) for v in value]
        return items if isinstance(value, list) else tuple(items)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def _type_name(cls: type) -> str:
    if issubclass(cls, (list, tuple)):
        return "list"
    # bool before int: ``True`` is also an ``int``.
    for base in (bool, int, float, str):
        if issubclass(cls, base):
            return base.__name__
    return cls.__name__


def _leaf_kind(values: Iterable[Any]) -> str | None:
    """The one leaf type all ``values`` share: ``None`` when there is nothing to go on,
    ``"float"`` for ints with floats, ``"list"`` for nested lists, ``"any"`` otherwise.

    Raises:
        ValueError: the values cannot be stored together.
    """
    names = {_type_name(cls) for cls in set(map(type, values)) - {type(None)}}
    if names == {"int", "float"}:
        return "float"
    if len(names) > 1:
        raise ValueError(f"cannot store {' and '.join(sorted(names))} values together")
    if not names:
        return None
    name = names.pop()
    return name if name in ("bool", "int", "float", "str", "list") else "any"


def _int_to_float(old: str, new: str) -> bool:
    """Whether the value type goes from integers to floats of the same shape: the one
    change a stream makes within a session."""
    return old in ("int", "list[int]") and new == old.replace("int", "float")


def _flatten(values: Iterable[Any]) -> list[Any]:
    return [x for v in values if v is not None for x in v]


# Element types a column stores unchanged, so a list of them needs no per-element check.
_AS_IS = {pa.float64(): {float}, pa.utf8(): {str}, pa.bool_(): {bool}}


def _as_type(value: Any, arrow_type: pa.DataType) -> Any:
    """``value`` as a column of ``arrow_type`` stores it, exactly.

    An int becomes a float in a float column; pyarrow alone would instead cut a float
    down to an int without a word.

    Raises:
        ValueError: the column cannot hold the value exactly.
    """
    if value is None:
        return None
    cls = type(value).__name__
    if pa.types.is_list(arrow_type):
        if hasattr(value, "tolist"):
            value = value.tolist()
        if isinstance(value, (list, tuple)):
            leaf = arrow_type.value_type
            types = set(map(type, value))
            if types <= _AS_IS.get(leaf, set()):
                return value
            # The common int waveform, without a check per element.
            if leaf == pa.int64() and types == {int}:
                if -(2**63) <= min(value) and max(value) < 2**63:
                    return value
            return [_as_type(v, leaf) for v in value]
    elif pa.types.is_floating(arrow_type):
        if isinstance(value, float):
            return value
        if isinstance(value, int) and not isinstance(value, bool):
            try:
                number = float(value)
            except OverflowError:
                number = None
            if number != value:
                raise ValueError("an int is too large to store exactly as a float")
            return number
    elif pa.types.is_integer(arrow_type):
        if isinstance(value, int) and not isinstance(value, bool):
            if arrow_type == pa.int64() and not -(2**63) <= value < 2**63:
                raise ValueError("an int is outside the 64-bit range")
            return value
    elif pa.types.is_boolean(arrow_type):
        if isinstance(value, bool):
            return value
    elif pa.types.is_string(arrow_type):
        if isinstance(value, str):
            return value
    else:
        return value
    raise ValueError(f"a {cls} value cannot be stored as {arrow_type}")


def _prototype(values: list[Any]) -> Any:
    """One value that has the type of a whole column, for :func:`_infer_schema`."""
    present = [v for v in values if v is not None]
    if not present:
        return None
    if all(isinstance(v, (list, tuple)) for v in present):
        return present[0] if len(present) == 1 else _flatten(present)
    return 0.0 if _leaf_kind(present) == "float" else present[0]


# Arrow schemas — minimal columns, no per-row metadata duplication.

#: TesterKit's own columns in a channel file. A record's fields are inside ``value``.
OWN_COLUMNS = frozenset(
    {
        "received_at",
        "sampled_at",
        "driver_method",
        "session_id",
        "sample_interval_seconds",
        "sample_offset",
    }
)


def _infer_field_type(value: object) -> pa.DataType:
    """Infer an Arrow data type from a Python value.

    Build item 14: typed leaf-type support. Pre-0.2 ``int`` was cast
    to ``float64`` (truncation hazard for large ints); arrays always
    became ``list<float64>``. Now leaf types preserve:

    - scalar ``bool`` → ``pa.bool_()``
    - scalar ``int`` → ``pa.int64()`` (was ``float64``)
    - scalar ``float`` → ``pa.float64()``
    - scalar ``str`` → ``pa.utf8()``
    - list/tuple → ``pa.list_(<inferred leaf>)`` from all elements
      (ints with floats are floats; ``float64`` for empty)
    - numpy array → ``pa.list_(<dtype from numpy>)`` (was hardcoded
      float64)
    - else → ``pa.utf8()`` (repr fallback)
    """
    # bool must come BEFORE int since `True` is also an int in Python.
    if isinstance(value, bool):
        return pa.bool_()
    if isinstance(value, int):
        return pa.int64()
    if isinstance(value, float):
        return pa.float64()
    if isinstance(value, str):
        return pa.utf8()
    if isinstance(value, (list, tuple)):
        kind = _leaf_kind(value)
        if kind is None:
            return pa.list_(pa.float64())
        if kind == "list":
            return pa.list_(_infer_field_type(_flatten(value)))
        first = next(v for v in value if v is not None)
        return pa.list_(_infer_field_type(0.0 if kind == "float" else first))
    if hasattr(value, "tolist") and hasattr(value, "dtype"):
        # numpy array — preserve dtype (item 14: no more float64 erasure).
        try:
            leaf = pa.from_numpy_dtype(value.dtype)  # type: ignore[attr-defined]
        except (pa.ArrowNotImplementedError, TypeError):
            leaf = pa.float64()
        return pa.list_(leaf)
    if hasattr(value, "tolist"):
        # Generic array-like without dtype — fall back to float64.
        return pa.list_(pa.float64())
    return pa.utf8()  # fallback: store repr


def _value_type_for(value: object) -> str:
    """Return the ``ChannelDescriptor.value_type`` string for a value.

    The type as Python writes it. A list of one type says which; other lists are
    ``list``. Used by the registry to record the channel's value type at first write.
    """
    if isinstance(value, dict):
        return "dict"
    if isinstance(value, (list, tuple)) or (
        hasattr(value, "tolist") and not isinstance(value, str)
    ):
        # leaf type from all elements / dtype
        if isinstance(value, (list, tuple)) and value:
            kind = _leaf_kind(value) or "float"
            if kind == "list":
                inner = _value_type_for(_flatten(value))
                return f"list[{inner}]" if inner in _LISTS_OF_ONE_TYPE else "list"
            return "list" if kind == "any" else f"list[{kind}]"
        if hasattr(value, "tolist") and hasattr(value, "dtype"):
            leaf = _leaf_name(value.dtype)  # type: ignore[attr-defined]
            return "list" if leaf == "any" else f"list[{leaf}]"
        return "list[float]"  # empty or unknown
    return _leaf_name_from_pytype(value)


_LISTS_OF_ONE_TYPE = frozenset(f"list[{leaf}]" for leaf in ("bool", "int", "float", "str"))


def _leaf_name_from_pytype(value: object) -> str:
    """Map a Python value to a leaf-type name for ``value_type``."""
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    return "any"


def _leaf_name(dtype: Any) -> str:
    """Map a numpy dtype to a leaf-type name for ``value_type``."""
    kind = getattr(dtype, "kind", None)
    if kind == "b":
        return "bool"
    if kind in ("i", "u"):
        return "int"
    if kind == "f":
        return "float"
    if kind in ("U", "S", "O"):
        return "str"
    return "any"


def _infer_schema(value: object) -> pa.Schema:
    """Build an Arrow schema from the first value written to a channel.

    Build item 14: leaf types preserve through to the column dtype.
    Build item 11b (C3a-pre): the payload column is named ``value``
    uniformly across shapes. For arrays its type is ``list<leaf>``;
    for scalars it's ``leaf``. One row = one channel write (one
    "sample"); the column carries that write's payload regardless of
    inner shape.

    - scalar (int/float/bool/str) → ``received_at`` + ``sampled_at``
      + ``value`` (typed scalar)
    - list/tuple → ``received_at`` + ``sampled_at`` + ``value``
      (typed ``list<leaf>``) + ``sample_interval_seconds`` (inner spacing)
    - numpy array → same as list (typed via numpy dtype)
    - dict → ``received_at`` + ``sampled_at`` + per-key columns. This is
      how a list and its spacing get their columns; a record a user writes
      is saved whole in ``value`` (:func:`_with_record_fields`)
    - tuple ``([items], dt)`` is a legacy waveform, converted before
      calling this

    ``sampled_at`` (build item 11) is nullable for hardware-side
    sampling time; ``sample_interval_seconds`` (array shape only) is the
    inter-value time within a single write's payload.
    """
    fields: list[pa.Field] = [
        pa.field("received_at", pa.timestamp("us", tz="UTC"), nullable=False),
        pa.field("sampled_at", pa.timestamp("us", tz="UTC"), nullable=True),
    ]

    if isinstance(value, dict):
        for k, v in value.items():
            # An empty value says nothing about the field's type: a later one gives it.
            fields.append(pa.field(k, pa.null() if v is None else _infer_field_type(v)))
    elif isinstance(value, (list, tuple)) or hasattr(value, "tolist"):
        # Array channel — leaf type is inferred from first element /
        # numpy dtype (item 14: no more hardcoded float64 erasure).
        array_type = _infer_field_type(value)
        # ``_infer_field_type`` returns the FULL list type for arrays
        # (e.g., list<bool>). Use it directly as the ``value`` column.
        if pa.types.is_list(array_type):
            fields.append(pa.field("value", array_type))
        else:
            # Defensive: if the array inference returned non-list,
            # fall back to wrapping with float64.
            fields.append(pa.field("value", pa.list_(pa.float64())))
        fields.append(pa.field("sample_interval_seconds", pa.float64()))
    else:
        # scalar (int/float/bool/str) — delegate to the single-value
        # inference so leaf-type rules live in exactly one place
        fields.append(pa.field("value", _infer_field_type(value)))

    fields.append(pa.field("driver_method", pa.utf8()))
    fields.append(pa.field("session_id", pa.utf8()))
    fields.append(pa.field("sample_offset", pa.int64()))
    return pa.schema(fields)


def _with_record_fields(schema: pa.Schema | None, record: dict) -> pa.Schema:
    """The schema of a record channel, whose ``value`` is a struct, with the fields of ``record``
    too: a new field is added, and one that has only been empty takes its type. The other fields
    keep theirs. ``None`` gives the schema of a new channel."""
    current: pa.Schema = _infer_schema(0.0) if schema is None else schema
    old = None if schema is None else current.field("value").type
    fields = {f.name: f for f in old or []}
    for name, value in record.items():
        have = fields.get(name)
        if have is None or pa.types.is_null(have.type):
            # An empty value says nothing about the field's type: a later one gives it.
            field_type = pa.null() if value is None else _infer_field_type(value)
            fields[name] = pa.field(name, field_type)
    struct = pa.struct(list(fields.values()))
    if struct == old:
        return current
    return current.set(current.get_field_index("value"), pa.field("value", struct))


def is_struct_segment(schema: pa.Schema) -> bool:
    """Whether a segment holds each record whole, as a struct in ``value``. Record files saved
    before that have a column for each field."""
    return "value" in schema.names and pa.types.is_struct(schema.field("value").type)


def struct_rows(column: pa.ChunkedArray) -> list[dict[str, Any]]:
    """The records of a struct column. Built from the columns of its fields, which is much
    faster than ``to_pylist`` on the struct when records have many fields."""
    names = [f.name for f in column.type]
    if not names:
        return [{} for _ in range(len(column))]
    columns = [c.to_pylist() for c in column.flatten()]
    return [dict(zip(names, row, strict=True)) for row in zip(*columns, strict=True)]


def is_record_segment(schema: pa.Schema) -> bool:
    """Whether a segment holds records. In a file with a column for each field, one of them can
    be called ``value``."""
    descriptor = (schema.metadata or {}).get(b"testerkit.channel_descriptor")
    if descriptor:
        return json.loads(descriptor).get("value_type") == "dict"
    return "value" not in schema.names


# Legacy schemas — kept for reading old files and as empty-result
# fallbacks. ``SCALAR_SCHEMA`` is used by ``ChannelStore.query`` when
# no writer schema is available; ``ARRAY_SCHEMA`` is the parallel
# fallback intended for array-type channels — see ROADMAP "Array
# channel empty-result schema" for the wiring plan.

SCALAR_SCHEMA = pa.schema(
    [
        pa.field("received_at", pa.timestamp("us", tz="UTC"), nullable=False),
        pa.field("sampled_at", pa.timestamp("us", tz="UTC"), nullable=True),
        pa.field("value", pa.float64()),
        pa.field("driver_method", pa.utf8()),
        pa.field("session_id", pa.utf8()),
        pa.field("sample_offset", pa.int64()),
    ]
)

ARRAY_SCHEMA = pa.schema(
    [
        pa.field("received_at", pa.timestamp("us", tz="UTC"), nullable=False),
        pa.field("sampled_at", pa.timestamp("us", tz="UTC"), nullable=True),
        pa.field("value", pa.list_(pa.float64())),
        pa.field("sample_interval_seconds", pa.float64()),
        pa.field("driver_method", pa.utf8()),
        pa.field("session_id", pa.utf8()),
        pa.field("sample_offset", pa.int64()),
    ]
)


def encode_value(value: object) -> str:
    """Encode a Python value to the wire string used in the ``value`` column.

    Everything is JSON, strings included, so the text ``"12"`` does not read back
    as the number 12. The Flight transport stores all values as ``pa.utf8``;
    readers JSON-decode and fall back to the raw string when decode fails
    (older producers sent strings unencoded).
    """
    return json.dumps(value)


def sample_schema() -> pa.Schema:
    """Default schema for ``ChannelSample`` batches over Arrow Flight.

    Used by both the server (which sends batches to subscribers) and
    the client (which writes batches via ``do_put``). Lives here rather
    than in ``server.py`` because both store.py and client.py need it,
    and importing through server creates a circular dependency.
    """
    return pa.schema(
        [
            pa.field("channel_id", pa.utf8()),
            pa.field("received_at", pa.timestamp("us", tz="UTC"), nullable=False),
            pa.field("sampled_at", pa.timestamp("us", tz="UTC"), nullable=True),
            pa.field("value", pa.utf8()),  # JSON-encoded for flexibility
            pa.field("driver_method", pa.utf8()),
            pa.field("unit", pa.utf8()),
            pa.field("sample_interval_seconds", pa.float64()),
            pa.field("session_id", pa.utf8()),
            pa.field("sample_offset", pa.int64()),
            # The stream's wiring tag (``wiring_tag``; "" = unwired) — which of the
            # name's streams the row belongs to. Each writer counts its own ``sample_offset``
            # on each stream, so (session_id, wiring, writer_key, sample_offset)
            # identifies a row.
            pa.field("wiring", pa.utf8()),
            # The producing site of a multi-site launch ("" = none), so a reader can select
            # by site without resolving the tag (Y218 (106)). Null outside a site.
            pa.field("site_index", pa.int64()),
            # The full id of the writer (one producing process) of the row.
            pa.field("writer_key", pa.utf8()),
        ]
    )


def samples_to_batch(
    samples: list[ChannelSample], wiring: str = "", site_index: int | None = None
) -> pa.RecordBatch:
    """Convert N samples to ONE RecordBatch (the coalesced wire message).

    The columnar counterpart to :func:`sample_to_batch`: builds each column
    once for the whole list so N samples ride a single gRPC do_put instead of
    N one-row messages. All samples carry the same schema (``sample_schema``);
    ``wiring`` is the stream's wiring tag (``StreamKey.tag``) stamped on every row.
    """
    return pa.record_batch(
        {
            "channel_id": [s.channel_id for s in samples],
            "received_at": [s.received_at for s in samples],
            "sampled_at": [s.sampled_at for s in samples],
            "value": [encode_value(s.value) for s in samples],
            "driver_method": [s.driver_method for s in samples],
            "unit": [s.unit or "" for s in samples],
            "sample_interval_seconds": [s.sample_interval_seconds for s in samples],
            "session_id": [s.session_id for s in samples],
            "sample_offset": [s.sample_offset for s in samples],
            "wiring": [wiring] * len(samples),
            "site_index": [site_index] * len(samples),
            "writer_key": [s.writer_key for s in samples],
        },
        schema=sample_schema(),
    )


def sample_to_batch(
    sample: ChannelSample, wiring: str = "", site_index: int | None = None
) -> pa.RecordBatch:
    """Convert a :class:`ChannelSample` to a single-row RecordBatch (``wiring`` is the
    stream's wiring tag, ``StreamKey.tag``)."""
    value_str = encode_value(sample.value)
    return pa.record_batch(
        {
            "channel_id": [sample.channel_id],
            "received_at": [sample.received_at],
            "sampled_at": [sample.sampled_at],
            "value": [value_str],
            "driver_method": [sample.driver_method],
            "unit": [sample.unit or ""],
            "sample_interval_seconds": [sample.sample_interval_seconds],
            "session_id": [sample.session_id],
            "sample_offset": [sample.sample_offset],
            "wiring": [wiring],
            "site_index": [site_index],
            "writer_key": [sample.writer_key],
        },
        schema=sample_schema(),
    )


def stamp_wiring(
    batch: pa.RecordBatch, wiring: str, site_index: int | None = None
) -> pa.RecordBatch:
    """``batch`` with its ``wiring`` and ``site_index`` columns set on every row (added when
    the batch has none) — the daemon stamps the stream's tag and site from the put descriptor,
    so a producer that sent no column still fans out a batch that names its stream."""
    for name, value, kind in (
        ("wiring", wiring, pa.utf8()),
        ("site_index", site_index, pa.int64()),
    ):
        column = pa.array([value] * batch.num_rows, type=kind)
        names = batch.schema.names
        if name in names:
            batch = batch.set_column(names.index(name), name, column)
        else:
            batch = batch.append_column(pa.field(name, kind), column)
    return batch


def batch_row_to_sample(batch: pa.RecordBatch, i: int) -> ChannelSample:
    """Reconstruct a :class:`ChannelSample` from row ``i`` of a Flight batch.

    Inverse of :func:`sample_to_batch`. Used by both the in-process
    server (writing remote do_put batches into the local store) and
    the client (delivering subscription updates back to user
    callbacks). The ``value`` column is JSON-decoded; non-JSON
    strings pass through. Optional columns (``unit``,
    ``sample_interval_seconds``, ``driver_method``, ``sampled_at``) read
    defensively for trimmed schemas.
    """
    columns = set(batch.schema.names)
    value_raw = batch.column("value")[i].as_py()
    try:
        value: Any = json.loads(value_raw)
    except (json.JSONDecodeError, TypeError):
        value = value_raw

    unit: str | None = None
    if "unit" in columns:
        unit = batch.column("unit")[i].as_py() or None

    sample_interval_seconds: float | None = None
    if "sample_interval_seconds" in columns:
        sample_interval_seconds = batch.column("sample_interval_seconds")[i].as_py()

    driver_method = ""
    if "driver_method" in columns:
        driver_method = batch.column("driver_method")[i].as_py() or ""

    sampled_at: datetime | None = None
    if "sampled_at" in columns:
        sampled_at = batch.column("sampled_at")[i].as_py()

    session_id: str | None = None
    if "session_id" in columns:
        session_id = batch.column("session_id")[i].as_py() or None

    sample_offset = -1
    if "sample_offset" in columns:
        seq_val = batch.column("sample_offset")[i].as_py()
        if seq_val is not None:
            sample_offset = seq_val

    wiring = ""
    if "wiring" in columns:
        wiring = batch.column("wiring")[i].as_py() or ""

    site_index = batch.column("site_index")[i].as_py() if "site_index" in columns else None

    writer_key = ""
    if "writer_key" in columns:
        writer_key = batch.column("writer_key")[i].as_py() or ""

    return ChannelSample(
        channel_id=batch.column("channel_id")[i].as_py(),
        received_at=batch.column("received_at")[i].as_py(),
        sampled_at=sampled_at,
        value=value,
        unit=unit,
        sample_interval_seconds=sample_interval_seconds,
        driver_method=driver_method,
        session_id=session_id,
        sample_offset=sample_offset,
        wiring=wiring,
        site_index=site_index,
        writer_key=writer_key,
    )
