"""Resolve ``testerkit_characteristics`` / ``testerkit_connections`` markers to fixture connections.

The two markers compose into a single ordered list of
:class:`FixtureConnection` instances that the test body iterates via
``ctx.connections``. ``testerkit_characteristics`` supplies the
characteristic list (each char's ``resolved_pins``);
``testerkit_connections`` supplies an explicit named-connection list or
an instrument-channel selector. When both are present the connection
list narrows the union of chars' pin sets; when only one is present
the resolver derives the iteration set from it directly.

Pulled out of ``plugin.py`` so that file stays focused on pytest hook
registration. The pytest fixture wrapping this resolver
(``_testerkit_resolve_connections``) lives in ``plugin.py``.
"""

from __future__ import annotations

from collections.abc import Callable, KeysView, Sequence, ValuesView
from contextvars import Token
from typing import TYPE_CHECKING, Any

from testerkit.config_errors import ConfigError
from testerkit.execution._state import (
    get_active_characteristic,
    get_active_connection,
    get_named_characteristic,
    mark_connection_used,
    push_active_characteristic,
    push_active_connection,
    reset_active_characteristic,
    reset_active_connection,
)
from testerkit.models.test_config import FixtureConnection, FixtureDefinition

if TYPE_CHECKING:
    import pytest


class ConnectionResolutionError(Exception):
    """Raised when ``testerkit_characteristics`` / ``testerkit_connections`` cannot resolve.

    Runner-neutral: the pytest adapter catches this and re-raises as
    ``ConnectionResolutionError`` at the fixture boundary; other runners adapt
    to their own user-error type.
    """


class Connection:
    """A fixture connection as a test holds it: its wiring and its live ``instrument``.

    ``pins[...]``, ``connections[...]`` and a loop over the connections all give one. It is
    built over the fixture file's model and adds the instrument; it has none of the
    instrument's methods.
    """

    __slots__ = ("_definition", "_resolve", "_failed")

    _definition: FixtureConnection
    _resolve: Callable[[FixtureConnection], Any] | None
    _failed: AttributeError | None

    def __init__(
        self,
        definition: FixtureConnection,
        resolve: Callable[[FixtureConnection], Any] | None = None,
    ) -> None:
        object.__setattr__(self, "_definition", definition)
        object.__setattr__(self, "_resolve", resolve)
        object.__setattr__(self, "_failed", None)

    @property
    def definition(self) -> FixtureConnection:
        """The connection as the fixture file states it."""
        return self._definition

    @property
    def instrument(self) -> Any:
        """The instrument wired here. The test passes ``instrument_channel`` to it."""
        mark_connection_used(self._definition.name)
        if self._resolve is None:
            raise RuntimeError(f"connection {self._definition.name!r} has no instruments")
        try:
            return self._resolve(self._definition)
        except AttributeError as exc:
            object.__setattr__(self, "_failed", exc)  # ``__getattr__`` raises it again
            raise

    @property
    def name(self) -> str:
        return self._definition.name

    @property
    def instrument_role(self) -> str:
        return self._definition.instrument_role

    @property
    def instrument_channel(self) -> str | None:
        return self._definition.instrument_channel

    @property
    def instrument_terminal(self) -> str | None:
        return self._definition.instrument_terminal

    @property
    def uut_pin(self) -> str | None:
        return self._definition.uut_pin

    @property
    def net(self) -> str | None:
        return self._definition.net

    @property
    def function(self) -> Any:
        return self._definition.function

    @property
    def route(self) -> Any:
        return self._definition.route

    @property
    def description(self) -> str | None:
        return self._definition.description

    def _not_the_instrument(self, attr: str) -> AttributeError:
        channel = (
            ", and pass `connection.instrument_channel` where the method takes the channel"
            if self.instrument_channel
            else ""
        )
        return AttributeError(
            f"connection {self.name!r} is not the instrument, so it has no {attr!r}. "
            f"Use `connection.instrument`{channel}."
        )

    def __copy__(self) -> Connection:
        return Connection(self._definition, self._resolve)

    def __deepcopy__(self, memo: dict[int, Any]) -> Connection:
        return Connection(self._definition.model_copy(deep=True), self._resolve)

    def __reduce__(self) -> Any:
        raise TypeError(
            f"connection {self.name!r} leads to a live instrument and cannot be pickled. "
            "Keep its fields instead, such as its name."
        )

    def __getattr__(self, attr: str) -> Any:
        if attr.startswith("_"):
            raise AttributeError(attr)
        if attr == "instrument" and self._failed is not None:
            raise self._failed  # the driver's own, which sent Python here
        raise self._not_the_instrument(attr)

    def __setattr__(self, attr: str, value: Any) -> None:
        raise self._not_the_instrument(attr)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Connection):
            return NotImplemented
        return self._definition == other._definition

    def __hash__(self) -> int:
        return hash(self._definition.name)

    def __repr__(self) -> str:
        return (
            f"<Connection {self.name!r}: {self.uut_pin or self.net or '-'} -> "
            f"{self.instrument_role} channel {self.instrument_channel or '-'}>"
        )


class ConnectionIterator:
    """The test's connections: a loop visits the step's, a name finds any of the fixture's.

    Built by ``_testerkit_resolve_connections`` for each test. A loop visits
    the step's connections (from its spec/connections markers), pushes the
    active-connection ContextVar for each, follows insertion order and is
    single-use. ``[name]`` finds any connection of the site's fixture, listed
    in the step or not, and never pushes the ContextVar.
    """

    def __init__(
        self,
        connections: list[FixtureConnection],
        conn_to_chars: dict[str, list[str]] | None = None,
        *,
        no_fixture_for: Sequence[str] | None = None,
        characteristics: Sequence[str] = (),
        resolve: Callable[[FixtureConnection], Any] | None = None,
        fixture: Callable[[], FixtureDefinition | None] | None = None,
    ) -> None:
        self._connections = connections
        # Characteristics in scope while no fixture is selected: iterating would loop
        # zero times and look like a pass, so iteration is an error instead.
        self._no_fixture_for = list(no_fixture_for or ())
        # What the loop is for, named when it has no connection to visit.
        self._characteristics = list(characteristics)
        self._by_name: dict[str, FixtureConnection] = {c.name: c for c in connections}
        # Per-connection char lookup, keyed by connection name. Built
        # by ``resolve_test_connections`` from the spec; empty when no
        # chars are in scope (pure ``testerkit_connections`` bringup).
        # Chars that share a connection are all listed; the plain loop
        # pushes the first.
        self._conn_to_chars: dict[str, list[str]] = conn_to_chars or {}
        self._resolve = resolve
        self._fixture = fixture
        # What was active before the test: ``cleanup`` puts it back, however
        # loops were nested and left.
        self._before = (
            get_active_connection(),
            get_active_characteristic(),
            get_named_characteristic(),
        )
        self._idx = 0
        self._conn_token: Token[FixtureConnection | None] | None = None
        self._char_token: Token[tuple[str | None, bool]] | None = None

    def fresh(self) -> ConnectionIterator:
        """The same connections with a loop that has not started."""
        return ConnectionIterator(
            self._connections,
            self._conn_to_chars,
            no_fixture_for=self._no_fixture_for,
            characteristics=self._characteristics,
            resolve=self._resolve,
            fixture=self._fixture,
        )

    def _wrap(self, definition: FixtureConnection) -> Connection:
        return Connection(definition, self._resolve)

    def __iter__(self) -> ConnectionIterator:
        if self._no_fixture_for:
            raise ConfigError(
                field="fixture",
                problem=(
                    "this test iterates `context.connections` for "
                    f"{', '.join(self._no_fixture_for)} but no fixture is selected"
                ),
                fix="pass --fixture <id> or set default_fixture in testerkit.yaml, or have "
                "the test take the `pins` or `connections` fixture so the fixture that fits "
                "is chosen",
            )
        if not self._connections:
            if self._fixture is not None and self._fixture() is None:
                raise ConfigError(
                    field="fixture",
                    problem="this test iterates `context.connections` but no fixture is selected",
                    fix="pass --fixture <id> or set default_fixture in testerkit.yaml",
                )
            raise ConfigError(
                field="connections",
                problem="this loop has no connection to visit, so its checks would be skipped: "
                + (
                    f"none is in this step for {', '.join(self._characteristics)}"
                    if self._characteristics
                    else "the step lists no `characteristics:` or `connections:` that select one"
                ),
                fix="check the name; list it in the step's `characteristics:`, or give it a limit; "
                "state its `pin:` or `pins:` in the part; and connect that pin in the fixture, "
                "with a matching `function:`",
            )
        return self

    def __next__(self) -> Connection:
        self._reset_tokens()
        if self._idx >= len(self._connections):
            raise StopIteration
        connection = self._connections[self._idx]
        self._idx += 1
        mark_connection_used(connection.name)
        self._conn_token = push_active_connection(connection)
        chars = self._conn_to_chars.get(connection.name)
        if chars:
            self._char_token = push_active_characteristic(chars[0])
        return self._wrap(connection)

    def __len__(self) -> int:
        return len(self._connections)

    def __getitem__(self, key: str | int) -> Connection:
        if isinstance(key, int):
            definition = self._connections[key]
        else:
            definition = self._by_name.get(key) or self._from_fixture(key)
        mark_connection_used(definition.name)
        return self._wrap(definition)

    def _from_fixture(self, name: str) -> FixtureConnection:
        """A connection the step does not list, from the site's fixture."""
        fixture = self._fixture() if self._fixture is not None else None
        if fixture is None:
            raise ConfigError(
                field="fixture",
                problem=f"`connections[{name!r}]` needs a fixture and none is selected",
                fix="pass --fixture <id>, set default_fixture in testerkit.yaml, or have "
                "the test take the `connections` fixture so the fixture that fits is chosen",
            )
        if name not in fixture.connections:
            have = ", ".join(sorted(fixture.connections)) or "none"
            raise KeyError(f"No fixture connection named {name!r} (the fixture has: {have})")
        return fixture.connections[name]

    def __contains__(self, key: object) -> bool:
        return key in self._by_name

    def keys(self) -> KeysView[str]:
        return self._by_name.keys()

    def values(self) -> ValuesView[Connection]:
        return {name: self._wrap(c) for name, c in self._by_name.items()}.values()

    def for_characteristic(self, char_id: str) -> ConnectionIterator:
        """Return a fresh iterator over the connections ``char_id`` is measured at.

        A connection shared with other characteristics is included. With
        none, starting the loop is a ``ConfigError``. Each ``__next__``
        pushes the active-char ContextVar to ``char_id``, so ``verify``
        stamps the right ``characteristic``.
        """
        subset = [
            conn for conn in self._connections if char_id in self._conn_to_chars.get(conn.name, ())
        ]
        return ConnectionIterator(
            subset,
            {c.name: [char_id] for c in subset},
            no_fixture_for=self._no_fixture_for,
            characteristics=[char_id],
            resolve=self._resolve,
            fixture=self._fixture,
        )

    def _reset_tokens(self) -> None:
        if self._char_token is not None:
            reset_active_characteristic(self._char_token)
            self._char_token = None
        if self._conn_token is not None:
            reset_active_connection(self._conn_token)
            self._conn_token = None

    def cleanup(self) -> None:
        """On teardown, end what a loop left by ``break`` or an exception still holds active.

        Not by its tokens: nested loops left in another order than they were entered would
        restore a value from inside the test, and the next test would run at that pin.
        """
        connection, characteristic, named = self._before
        push_active_connection(connection)
        push_active_characteristic(characteristic, of_a_limit=named != characteristic)


def _per_char_pins(characteristics: Sequence[str], spec_ctx: Any) -> dict[str, list[str]]:
    """Return per-char ``resolved_pins`` lists, validating each char.

    Keys preserve user-listed order; values are each char's pin list.
    Raises if the spec context is missing or a char is unknown.
    """
    if spec_ctx is None:
        raise ConnectionResolutionError(
            f"testerkit_characteristics({list(characteristics)!r}) "
            "requires a part (add a file to parts/, or pass --uut-part-number <number>)."
        )
    out: dict[str, list[str]] = {}
    for char_id in characteristics:
        char = spec_ctx.part.characteristics.get(char_id)
        if char is None:
            raise ConnectionResolutionError(
                f"Characteristic {char_id!r} not found in part {spec_ctx.part.id!r}."
            )
        out[char_id] = list(char.resolved_pins)
    return out


def _resolve_chars_to_connections(
    characteristics: Sequence[str],
    spec_ctx: Any,
    fixture_cfg: FixtureDefinition,
) -> tuple[list[FixtureConnection], dict[str, list[str]]]:
    """Match each char's ``(pin, function)`` against the fixture.

    Returns a deduplicated connection list (preserving char order, then
    char-pin order) plus a ``conn_name → [char_id, ...]`` lookup. Chars
    that share a connection are all listed, in marker order.
    """
    matched: list[FixtureConnection] = []
    conn_to_chars: dict[str, list[str]] = {}
    for char_id in characteristics:
        char = spec_ctx.part.characteristics.get(char_id)
        if char is None:
            continue
        for pin_id in char.resolved_pins:
            pin = spec_ctx.part.pins.get(pin_id)
            net = pin.net if pin else None
            conn = fixture_cfg.connection_for_pin(pin_id, char.function, net)
            if conn is None:
                continue
            if conn.name not in conn_to_chars:
                matched.append(conn)
            chars = conn_to_chars.setdefault(conn.name, [])
            if char_id not in chars:
                chars.append(char_id)
    return matched, conn_to_chars


def _resolve_connections_payload(
    mark: Any,
) -> tuple[list[str] | None, dict[str, Any] | None]:
    """Return ``(names, instrument_channels)`` from a ``testerkit_connections`` mark.

    The marker is a shape-discriminated one-of:

    * Positional list of strings → bind by fixture-connection name
      (``@pytest.mark.testerkit_connections(["vout_measure"])``).
    * Kwargs by instrument name → bind by instrument → channel selectors
      (``@pytest.mark.testerkit_connections(dmm=["ch1"])``).

    Exactly one shape may appear per marker invocation. Pydantic already
    enforces the one-of at the YAML layer (``TestEntry.connections`` is a
    ``list[str] | dict[str, Any]`` discriminated union); this function
    is the parallel guard for the inline-marker call site.
    """
    args = list(getattr(mark, "args", ()) or ())
    kwargs = dict(getattr(mark, "kwargs", {}) or {})
    if args and kwargs:
        raise ConnectionResolutionError(
            "testerkit_connections takes EITHER a positional list of "
            "connection names OR instrument kwargs, not both. Got "
            f"args={args!r} kwargs={kwargs!r}."
        )
    if args:
        positional: Any = args[0] if len(args) == 1 else None
        if not isinstance(positional, list):
            raise ConnectionResolutionError(
                "testerkit_connections positional form takes one list of "
                f"connection names. Got {args!r}."
            )
        names: list[Any] = positional
        if not all(isinstance(n, str) for n in names):
            raise ConnectionResolutionError(
                f"testerkit_connections names must be strings; got {names!r}."
            )
        return [str(n) for n in names], None
    if kwargs:
        return None, kwargs
    raise ConnectionResolutionError(
        "testerkit_connections requires either a positional list of "
        "connection names or instrument kwargs."
    )


def _named_connections(
    names: list[str],
    fixture_cfg: FixtureDefinition | None,
    char_pins: set[str] | None,
) -> list[FixtureConnection]:
    """Resolve ``connections=[name, ...]`` against the fixture, in user-listed order."""
    if fixture_cfg is None:
        raise ConnectionResolutionError(
            "testerkit_connections(connections=...) requires a fixture config; "
            "connection names are only meaningful relative to a fixture YAML."
        )
    resolved: list[FixtureConnection] = []
    for name in names:
        conn = fixture_cfg.connections.get(name)
        if conn is None:
            raise ConnectionResolutionError(
                f"Fixture connection {name!r} not found in fixture config."
            )
        resolved.append(conn)
    if char_pins is not None:
        invalid = [conn.name for conn in resolved if conn.uut_pin not in char_pins]
        if invalid:
            raise ConnectionResolutionError(
                f"testerkit_connections names {invalid} resolve to pins outside "
                f"the union of declared characteristics' pin sets {sorted(char_pins)}."
            )
    return resolved


def _channel_selectors(
    instrument_channels: dict[str, Any],
    fixture_cfg: FixtureDefinition | None,
    char_pins: set[str] | None,
) -> list[FixtureConnection]:
    """Resolve ``instrument_channels={inst: [chs]}`` in user-listed order.

    With a fixture, matches each (instrument, channel) selector against
    fixture connections; with ``char_pins`` set, every match must be in
    that pin set. Without a fixture, synthesizes minimal
    :class:`FixtureConnection` stubs from the (instrument, channel)
    tuples — usable for early bringup where the UUT-pin mapping isn't
    yet captured.
    """
    if fixture_cfg is None:
        stubs: list[FixtureConnection] = []
        for inst_name, channels in instrument_channels.items():
            if channels == "all":
                raise ConnectionResolutionError(
                    f"testerkit_connections instrument_channels[{inst_name!r}]='all' "
                    "requires a fixture config."
                )
            for ch in channels:
                ch_str = str(ch)
                stubs.append(
                    FixtureConnection(
                        name=f"{inst_name}_ch{ch_str}",
                        instrument_role=inst_name,
                        instrument_channel=ch_str,
                    )
                )
        return stubs

    matched: list[FixtureConnection] = []
    for inst_name, channels in instrument_channels.items():
        if channels == "all":
            inst_matches = [
                conn
                for conn in fixture_cfg.connections.values()
                if conn.instrument_role == inst_name
            ]
        else:
            inst_matches = []
            for ch in channels:
                ch_str = str(ch)
                hit = next(
                    (
                        conn
                        for conn in fixture_cfg.connections.values()
                        if conn.instrument_role == inst_name and conn.instrument_channel == ch_str
                    ),
                    None,
                )
                if hit is None:
                    raise ConnectionResolutionError(
                        f"testerkit_connections instrument_channels[{inst_name!r}]={ch_str!r} "
                        "matched no fixture connection."
                    )
                inst_matches.append(hit)
        matched.extend(inst_matches)

    if char_pins is not None:
        invalid = [
            f"{conn.instrument_role}/{conn.instrument_channel}"
            for conn in matched
            if conn.uut_pin not in char_pins
        ]
        if invalid:
            raise ConnectionResolutionError(
                f"testerkit_connections selected channels {invalid} resolve to pins outside "
                f"the union of declared characteristics' pin sets {sorted(char_pins)}."
            )
    return matched


def resolve_test_connections(
    characteristics: Sequence[str],
    conn_marker: pytest.Mark | None,
    spec_ctx: Any,
    fixture_cfg: FixtureDefinition | None,
) -> tuple[list[FixtureConnection], dict[str, list[str]]]:
    """Resolve the iterable connection set + per-connection char lookup.

    The two markers compose:

    * **chars only** — derive connections from each char's
      ``(pin, function)``, matched against the fixture. Empty list
      when ``characteristics`` is empty AND no ``conn_marker``.
    * **connections only** — explicit lookup against the fixture, or
      synthesized stubs when ``instrument_channels`` is given without
      a fixture.
    * **chars + connections** — connections narrows the union of the
      chars' pin sets. Iteration order follows the user-listed
      connections; every selected connection must lie within the
      union pin set. Fixtureless ``instrument_channels`` with
      characteristics in scope is rejected — there is no ``uut_pin``
      to validate against (drop the characteristics for pure bringup,
      or load a fixture).

    Returns a tuple of ``(connections, conn_to_chars)`` where
    ``conn_to_chars`` maps each connection's ``name`` to the chars
    measured at it (used by ``ConnectionIterator`` to push the active-char
    ContextVar per connection). The lookup is empty for the
    pure-``testerkit_connections`` bringup case.
    """
    if not characteristics and conn_marker is None:
        return [], {}

    per_char_pins: dict[str, list[str]] = {}
    if characteristics:
        per_char_pins = _per_char_pins(characteristics, spec_ctx)

    if conn_marker is None:
        if fixture_cfg is None:
            # Chars in scope but no fixture loaded → ctx.connections is
            # an empty iterator. Tests that only resolve limits (and
            # never iterate connections) work fine in this mode; tests
            # that DO iterate trip the post-run "declared but didn't
            # consume" guard in _testerkit_resolve_connections.
            return [], {}
        return _resolve_chars_to_connections(characteristics, spec_ctx, fixture_cfg)

    union_pins: set[str] | None = None
    if per_char_pins:
        union_pins = {pin for pins in per_char_pins.values() for pin in pins}

    names, instrument_channels = _resolve_connections_payload(conn_marker)
    if names is not None:
        connections = _named_connections(names, fixture_cfg, union_pins)
    else:
        assert instrument_channels is not None
        # Tighten bug #15: chars in scope + fixtureless instrument_channels
        # would silently bypass the per-char pin-set cross-check (no
        # uut_pin to validate against). That makes testerkit_characteristics
        # dead weight in this branch — flag it loud.
        if characteristics and fixture_cfg is None:
            raise ConnectionResolutionError(
                f"testerkit_characteristics({list(characteristics)!r}) cannot "
                "validate fixtureless instrument_channels selectors — there "
                "is no uut_pin to cross-check against. Drop "
                "testerkit_characteristics for pure bringup, or load a "
                "fixture."
            )
        connections = _channel_selectors(instrument_channels, fixture_cfg, union_pins)

    return connections, _connections_to_chars_map(connections, per_char_pins, spec_ctx)


def marked_connections(
    conn_marker: pytest.Mark, fixture_cfg: FixtureDefinition | None
) -> list[FixtureConnection]:
    """The fixture connections a ``testerkit_connections`` marker names, in listed order.

    The names, or the instrument channels, resolved against the fixture alone: no
    characteristic narrows them. Raises :class:`ConnectionResolutionError` for a name the
    fixture does not have.
    """
    names, instrument_channels = _resolve_connections_payload(conn_marker)
    if names is not None:
        return _named_connections(names, fixture_cfg, None)
    assert instrument_channels is not None
    return _channel_selectors(instrument_channels, fixture_cfg, None)


def _connections_to_chars_map(
    connections: list[FixtureConnection],
    per_char_pins: dict[str, list[str]],
    spec_ctx: Any,
) -> dict[str, list[str]]:
    """Build the ``conn.name → [char_id, ...]`` lookup for explicit ``testerkit_connections`` paths.

    For each connection, the chars (in user-declared order) whose pin set
    covers the connection's ``uut_pin``, without those of another
    ``function`` unless no other is left. Connections
    outside any char's pin set (only possible for fixtureless
    ``instrument_channels`` stubs without a spec) get no entry.
    """
    if not per_char_pins:
        return {}
    out: dict[str, list[str]] = {}
    for conn in connections:
        pin_id = conn.uut_pin
        if pin_id is None and spec_ctx is not None and conn.net is not None:
            net_pins = spec_ctx.part.get_pins_by_net(conn.net)
            pin_id = net_pins[0] if net_pins else None
        if pin_id is None:
            continue
        here = [char_id for char_id, pins in per_char_pins.items() if pin_id in pins]
        functions = {i: spec_ctx.part.characteristics[i].function for i in here}
        same = [
            i
            for i in here
            if None in (conn.function, functions[i]) or functions[i] == conn.function
        ]
        if here:
            out[conn.name] = same or here
    return out
