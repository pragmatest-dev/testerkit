"""Unified reference protocol for external data storage.

Every output value is either a raw scalar (inline) or a URI
pointing to external storage:

- ``channel://scope.ch1.waveform?session=abc`` — numeric time-series in ChannelStore
- ``file://2026-03-08/abc123_ref/waveform.npz`` — blob in local file

``classify_value()`` decides the storage route. ``is_ref()`` / ``ref_scheme()``
dispatch on retrieval.
"""

from __future__ import annotations

from typing import Any, Literal, Protocol, runtime_checkable
from urllib.parse import parse_qs, quote, unquote, urlencode

from pydantic import BaseModel, Field

from testerkit.data.channels.models import StreamKey, WiringFilter


class ChannelTicket(BaseModel):
    """A reference to channel data: a channel + session, optionally pinned to
    one sample by its ``sample_offset``.

    ``sample_offset`` is set when the reference points at exactly one channel row (a
    single ``write`` / ``observe``); ``None`` means the whole channel+session.
    The single-sample form is what lets each vector of a sweep reference its own
    sample instead of the whole channel.

    ``wiring`` selects the streams the reference reads. A whole-channel link keeps the
    URI's filter (a field left out matches any value). A sample link names its stream's
    full wiring and site, so a field it leaves out means the stream has none:
    :func:`parse_channel_uri` fills those fields with ``""``. A sample link with none of
    the fields at all was written before wiring existed (:attr:`predates_wiring`); its
    filter stays open and the reader resolves it to the name's only stream in the session.
    """

    channel_id: str
    session_id: str
    sample_offset: int | None = None
    # With ``sample_offset`` the first sample: how many the link covers. None is that one.
    sample_count: int | None = None
    # Optional wiring filter parsed from the URI query (see ``WiringFilter``).
    wiring: WiringFilter = Field(default_factory=WiringFilter)
    # The start (8 characters) of the id of the writer whose samples the link names.
    # None, as in every 0.7 link, reads every writer of the session.
    writer_key: str | None = None

    @property
    def predates_wiring(self) -> bool:
        """True for a sample link that carries no wiring field (Y218 (92), (103))."""
        return self.sample_offset is not None and self.wiring.is_any

    @property
    def one_sample(self) -> bool:
        """True for a link to exactly one sample, not a range or a whole channel."""
        return self.sample_offset is not None and self.sample_count in (None, 1)


class LinkNotice(BaseModel):
    """What a link resolves to when it cannot name one stream: a sample link written
    before wiring that matches several streams of its name (Y218 (92))."""

    message: str
    # The whole-channel link of the name in that session.
    link: str


@runtime_checkable
class Latchable(Protocol):
    """Structural type for handle objects observe() can latch on.

    Per design doc §4: ``observe(name, ref)`` should stamp the
    existing URI without re-writing when ``ref`` is a handle to data
    already in a store. Handles (channel sinks, file streaming sinks,
    anything else with a stable ``.uri`` for the data it represents)
    expose this property; observe checks for it via ``isinstance``
    against this Protocol.

    ``uri`` must be a ``channel://`` or ``file://`` reference string
    pointing at the data the handle wraps — the same string the store
    would have returned from a write() call.
    """

    @property
    def uri(self) -> str: ...


def classify_value(value: Any) -> Literal["scalar", "numeric_array", "channel", "blob"]:
    """Classify a value for storage routing.

    - **scalar**: int, float, str, bool, None — stored inline
    - **numeric_array**: list/tuple/array of bool/int/float/str leaves,
      waveform tuple, numpy array — ChannelStore. (The name says
      "numeric" but post-item-6 + C2 typed leaf-types it covers any
      primitive leaf — including str arrays for status streams. The
      literal stays for API stability.)
    - **channel**: dict with numeric/structured data — ChannelStore
      (flexible / struct schema)
    - **blob**: everything else (bytes, Path, pickle-only objects) —
      file ref
    """
    if isinstance(value, (int, float, str, bool, type(None))):
        return "scalar"
    if isinstance(value, dict):
        return "channel"
    if isinstance(value, (list, tuple)) and len(value) >= 1:
        first = value[0]
        # Item 6 + C2 typed leaf-types: bool / int / float / str arrays
        # all route to ChannelStore. Order: bool BEFORE int because
        # ``True`` is also an ``int`` in Python; if int came first,
        # bool arrays would still match (via subclass) but the
        # explicit bool check documents the intent. ``str`` reaches
        # the typed-str-leaf codepath C2 added.
        if isinstance(first, (bool, int, float, str)):
            return "numeric_array"
        if isinstance(first, (list, tuple)):  # waveform: ([samples], dt)
            return "numeric_array"
    if hasattr(value, "tolist"):  # numpy array
        return "numeric_array"
    return "blob"


def make_channel_uri(
    channel_id: str,
    session_id: str,
    sample_offset: int | None = None,
    *,
    instrument_role: str | None = None,
    instrument_channel: str | None = None,
    uut_pin: str | None = None,
    site_index: int | None = None,
    site: str | None = None,
    sample_count: int | None = None,
    writer_key: str | None = None,
) -> str:
    """Build a ``channel://`` URI for a channel data reference.

    ``sample_offset`` pins the reference to one channel row (omitted → whole
    channel+session). With ``sample_count`` it is the first of that many samples.
    ``session`` MUST stay first in the query string: the
    runs-index ref scanner regex-extracts session from the URI, so the
    sample_offset is appended after it. ``instrument_role``, ``instrument_channel`` and
    ``uut_pin`` name the stream's wiring (the same query parameters as
    :class:`~testerkit.data.channels.models.WiringFilter`); a field the stream has none of
    is left out. ``site_index`` is the number of the producing site of a multi-site launch; it is
    left out for every other stream. ``site`` is only for a stream that 0.7 saved for a site
    with a name. A sample link (with ``sample_offset``) always lists all three
    wiring fields, an absent one as an empty value, so an unwired link matches the unwired
    stream exactly and resolves to one sample; a whole-channel link without wiring opens
    every wiring of the name. A sample link with no wiring field is a link written before
    wiring existed. ``writer_key`` is the id of the writer (one producing process) whose
    samples the link names: its first 8 characters, as in the file name, come last in the
    link. A link without it reads every writer of the session.

    >>> make_channel_uri("scope.ch1.waveform", "abc123")
    'channel://scope.ch1.waveform?session=abc123'
    >>> make_channel_uri("scope.ch1.waveform", "abc123", sample_offset=7)
    'channel://scope.ch1.waveform?session=abc123&sample_offset=7&instrument_role=&instrument_channel=&uut_pin='
    >>> make_channel_uri("v_sense", "abc123", uut_pin="TP2")
    'channel://v_sense?session=abc123&uut_pin=TP2'
    >>> make_channel_uri("v_sense", "abc123", 3, instrument_role="dmm", uut_pin="TP2")
    'channel://v_sense?session=abc123&sample_offset=3&instrument_role=dmm&instrument_channel=&uut_pin=TP2'
    >>> make_channel_uri("v_sense", "abc123", 3)
    'channel://v_sense?session=abc123&sample_offset=3&instrument_role=&instrument_channel=&uut_pin='
    >>> make_channel_uri("v_sense", "abc123", writer_key="9c1b7e22-55aa-4f10-8a31-0d6f2b9e7c44")
    'channel://v_sense?session=abc123&writer_key=9c1b7e22'
    """
    query = urlencode({"session": session_id})
    if sample_offset is not None:
        query += f"&{urlencode({'sample_offset': sample_offset})}"
        if sample_count is not None:
            query += f"&{urlencode({'sample_count': sample_count})}"
        # A sample link names the stream's exact wiring: all three fields, a field the
        # stream has none of as an empty value (so a link with none is pre-wiring).
        query += "&" + urlencode(
            {
                "instrument_role": instrument_role or "",
                "instrument_channel": instrument_channel or "",
                "uut_pin": uut_pin or "",
            }
        )
        if site_index is not None:
            query += f"&{urlencode({'site_index': site_index})}"
        if site:
            query += f"&{urlencode({'site': site})}"
    else:
        wiring = WiringFilter(
            instrument_role=instrument_role or None,
            instrument_channel=instrument_channel or None,
            uut_pin=uut_pin or None,
            site_index=site_index,
            site=site or None,
        )
        if not wiring.is_any:
            query += f"&{urlencode(wiring.to_query_params())}"
    if writer_key:
        query += f"&{urlencode({'writer_key': writer_key[:8]})}"
    return f"channel://{quote(channel_id, safe='.')}?{query}"


def stream_uri(
    key: StreamKey,
    session_id: str,
    sample_offset: int | None = None,
    sample_count: int | None = None,
    *,
    writer_key: str | None = None,
) -> str:
    """The ``channel://`` URI for the stream ``key`` names — :func:`make_channel_uri`
    from a :class:`~testerkit.data.channels.models.StreamKey`."""
    return make_channel_uri(
        key.channel_id,
        session_id,
        sample_offset,
        instrument_role=key.instrument_role,
        instrument_channel=key.instrument_channel,
        uut_pin=key.uut_pin,
        site_index=key.site_index,
        site=key.site,
        sample_count=sample_count,
        writer_key=writer_key,
    )


def parse_channel_uri(uri: str) -> ChannelTicket:
    """Parse a ``channel://`` URI into a :class:`ChannelTicket`.

    A URI without ``sample_offset`` parses to ``sample_offset=None`` (whole channel+session);
    one without ``sample_count`` is the one sample at ``sample_offset``.

    >>> t = parse_channel_uri("channel://scope.ch1.waveform?session=abc123")
    >>> (t.channel_id, t.session_id, t.sample_offset, t.wiring.uut_pin)
    ('scope.ch1.waveform', 'abc123', None, None)
    >>> parse_channel_uri("channel://scope.ch1.waveform?session=abc123&sample_offset=7").sample_offset
    7
    >>> t = parse_channel_uri("channel://v_sense?uut_pin=TP2")
    >>> (t.session_id, t.wiring.uut_pin)
    ('', 'TP2')
    >>> parse_channel_uri("channel://v?session=abc&sample_offset=3").predates_wiring
    True
    """
    if not uri.startswith("channel://"):
        raise ValueError(f"Not a channel URI: {uri!r}")
    rest = uri[len("channel://") :]
    sample_offset: int | None = None
    sample_count: int | None = None
    writer_key: str | None = None
    if "?" in rest:
        channel_id, query = rest.split("?", 1)
        params = parse_qs(query, keep_blank_values=True)
        session_id = params.get("session", [""])[0]
        raw_sample_offset = params.get("sample_offset", [None])[0]
        if raw_sample_offset:
            sample_offset = int(raw_sample_offset)
        raw_sample_count = params.get("sample_count", [None])[0]
        if raw_sample_count:
            sample_count = int(raw_sample_count)
        writer_key = params.get("writer_key", [""])[0] or None
        wiring = WiringFilter.from_query_params(params)
    else:
        channel_id = rest
        session_id = ""
        wiring = WiringFilter()
    if sample_offset is not None and not wiring.is_any:
        # A sample link names its stream's full wiring and site: a field it leaves out is a
        # field the stream has none of. (A link with no field at all predates wiring and is
        # left open; see ``ChannelTicket.predates_wiring``.)
        site_index = wiring.site_index
        if site_index is None and not wiring.site:
            site_index = ""
        wiring = WiringFilter(
            instrument_role=wiring.instrument_role or "",
            instrument_channel=wiring.instrument_channel or "",
            uut_pin=wiring.uut_pin or "",
            site_index=site_index,
            site=wiring.site,
        )
    return ChannelTicket(
        channel_id=unquote(channel_id),
        session_id=session_id,
        sample_offset=sample_offset,
        sample_count=sample_count,
        wiring=wiring,
        writer_key=writer_key,
    )


def is_ref(value: object) -> bool:
    """Check if a value is a URI reference (has ``://`` scheme)."""
    return isinstance(value, str) and value.startswith(("channel://", "file://"))


def ref_scheme(value: str) -> str:
    """Extract the scheme from a URI reference.

    >>> ref_scheme("channel://scope.ch1?session=abc")
    'channel'
    >>> ref_scheme("file://2026-03-08/ref/wave.npz")
    'file'
    """
    return value.split("://", 1)[0]
