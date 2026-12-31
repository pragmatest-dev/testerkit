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

from collections.abc import Callable, Iterator, KeysView, Sequence, ValuesView
from typing import TYPE_CHECKING, Any

from testerkit.config_errors import ConfigError
from testerkit.execution._state import (
    get_active_characteristic,
    get_active_connection,
    get_active_limits,
    get_active_part_context,
    mark_connection_used,
    push_active_characteristic,
    push_active_connection,
)
from testerkit.execution.sidecar import limit_characteristics, unknown_characteristic_error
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

    Built by ``_testerkit_resolve_connections`` for each test. Every loop visits
    all the step's connections (from its spec/connections markers) in insertion
    order and pushes the active-connection ContextVar for each. After a loop,
    also one left by ``break``, what was active before it is active again.
    ``[name]`` finds any connection of the site's fixture, listed in the step
    or not, and never pushes the ContextVar.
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
        listed_connections: bool = False,
    ) -> None:
        # What the step or test takes; a loop visits these, or those of them that measure
        # one of its characteristics (Y404).
        self._listed = connections
        self._connections = connections
        if listed_connections and characteristics:
            fit = conn_to_chars or {}
            self._connections = [c for c in connections if c.name in fit]
        # The step or test lists `connections:`, which narrow what a characteristic leads to.
        self._listed_connections = listed_connections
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
        # What was active before the test: ``cleanup`` puts it back.
        self._before = _active()

    def _wrap(self, definition: FixtureConnection) -> Connection:
        return Connection(definition, self._resolve)

    def __iter__(self) -> Iterator[Connection]:
        self._check_something_to_visit()
        return self._loop()

    def _check_something_to_visit(self) -> None:
        """Raise where there is no connection to visit: a test that took them all, in a loop
        or otherwise, would check nothing and pass."""
        if self._no_fixture_for:
            raise ConfigError(
                field="fixture",
                problem=(
                    "this test loops over `connections` for "
                    f"{', '.join(self._no_fixture_for)} but no fixture is selected"
                ),
                fix="pass --fixture-definition <id> or set default_fixture in testerkit.yaml, "
                "or take `pins` or `connections` as an argument of the test, so the "
                "fixture that fits is chosen",
            )
        if not self._connections:
            if misfit := self._misfit():
                raise misfit
            if self._fixture is not None and self._fixture() is None:
                raise ConfigError(
                    field="fixture",
                    problem="this test loops over `connections` but no fixture is selected",
                    fix="pass --fixture-definition <id> or set default_fixture in testerkit.yaml",
                )
            raise ConfigError(
                field="connections",
                problem="this loop has no connection to visit, so its checks would be skipped: "
                + self._why_none(),
                fix=self._how_to_get_one(),
            )

    def _misfit(self) -> ConfigError | None:
        """Why none of the listed connections is in the loop, where their functions are."""
        spec = get_active_part_context()
        if not (self._listed_connections and self._listed and self._characteristics and spec):
            return None
        return function_misfit(self._listed, self._characteristics, spec)

    def _why_none(self) -> str:
        if not self._characteristics:
            return "the step lists no `characteristics:` or `connections:` that select one"
        where = "of the step's `connections:`" if self._listed_connections else "of the fixture"
        return f"no connection {where} is at {', '.join(self._characteristics)}"

    def _how_to_get_one(self) -> str:
        if not self._characteristics:
            name, choices = _characteristic_to_suggest()
            return (
                f"add `characteristics: [{name}]` to the step (on a test, "
                f'`@pytest.mark.testerkit_characteristics("{name}")`), or loop over '
                f'`connections.for_characteristic("{name}")`{choices}'
            )
        listed = (
            "; and list that connection in the step's `connections:`"
            if self._listed_connections
            else ""
        )
        return (
            "state its `pin:` or `pins:` in the part, and connect that pin in the fixture, "
            f"with a matching `function:`{listed}"
        )

    def _loop(self) -> Iterator[Connection]:
        """One loop. Each ``for`` has its own, so it starts at the first connection."""
        for connection in self._connections:
            before = _active()
            mark_connection_used(connection.name)
            push_active_connection(connection)
            chars = self._conn_to_chars.get(connection.name)
            if chars:
                push_active_characteristic(chars[0])
            try:
                yield self._wrap(connection)
            finally:
                # A loop that was kept and is closed later must not change what is active then.
                if get_active_connection() is connection:
                    _activate(before)

    def __len__(self) -> int:
        self._check_something_to_visit()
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
        fixture = self._fixture_to_search(name)
        if name not in fixture.connections:
            have = ", ".join(sorted(fixture.connections)) or "none"
            raise KeyError(f"No fixture connection named {name!r} (the fixture has: {have})")
        return fixture.connections[name]

    def _fixture_to_search(self, name: str) -> FixtureDefinition:
        """The site's fixture, to find *name* in; with none selected, an error."""
        fixture = self._fixture() if self._fixture is not None else None
        if fixture is None:
            raise ConfigError(
                field="fixture",
                problem=f"`connections[{name!r}]` needs a fixture and none is selected",
                fix="pass --fixture-definition <id>, set default_fixture in testerkit.yaml, "
                "or have "
                "the test take the `connections` fixture so the fixture that fits is chosen",
            )
        return fixture

    def __contains__(self, name: object) -> bool:
        """Whether ``[name]`` finds a connection: a False for one that it finds would skip
        the checks under ``if name in connections``."""
        if not isinstance(name, str):
            return False
        return name in self._by_name or name in self._fixture_to_search(name).connections

    def keys(self) -> KeysView[str]:
        self._check_something_to_visit()
        return {c.name: c for c in self._connections}.keys()

    def values(self) -> ValuesView[Connection]:
        self._check_something_to_visit()
        return {c.name: self._wrap(c) for c in self._connections}.values()

    def for_characteristic(self, char_id: str) -> ConnectionIterator:
        """Return the connections ``char_id`` is measured at.

        The step need not list it: the part and the fixture say where it is, and
        ``connections:``, where listed, narrow that. A connection shared with
        other characteristics is included. With none, starting a loop is a
        ``ConfigError``, and a name the part lacks is one at once. Each pass of a
        loop pushes the active-char ContextVar to ``char_id``, so ``verify``
        stamps the right ``characteristic``.
        """
        subset = [
            conn for conn in self._connections if char_id in self._conn_to_chars.get(conn.name, ())
        ]
        no_fixture_for = self._no_fixture_for
        # Of a listed one too, where `connections:` is listed: it says when none measures it.
        if not subset and (self._listed_connections or char_id not in self._characteristics):
            subset, no_fixture_for = self._connections_at(char_id)
        return ConnectionIterator(
            subset,
            {c.name: [char_id] for c in subset},
            no_fixture_for=no_fixture_for,
            characteristics=[char_id],
            resolve=self._resolve,
            fixture=self._fixture,
            listed_connections=self._listed_connections,
        )

    def _connections_at(self, char_id: str) -> tuple[list[FixtureConnection], list[str]]:
        """The connections of a characteristic the step does not list, and it again where no
        fixture is selected to find them in."""
        spec = get_active_part_context()
        if spec is None:
            raise ConfigError(
                field="part",
                problem=f"`for_characteristic({char_id!r})` needs a part and none is selected",
                fix="add a file to parts/, or pass --uut-part-number <number>",
            )
        if char_id not in spec.part.characteristics:
            raise unknown_characteristic_error(spec.part, char_id)
        if self._listed_connections:
            pins = {char_id: list(spec.part.characteristics[char_id].resolved_pins)}
            at = _connections_to_chars_map(self._listed, pins, spec)
            if not at and (misfit := function_misfit(self._listed, [char_id], spec)):
                raise misfit
            return [c for c in self._listed if c.name in at], []
        fixture = self._fixture() if self._fixture is not None else None
        if fixture is None:
            return [], [char_id]
        return _resolve_chars_to_connections([char_id], spec, fixture)[0], []

    def cleanup(self) -> None:
        """On teardown, end what a loop that was kept and not finished still holds active."""
        _activate(self._before)


def _characteristic_to_suggest() -> tuple[str, str]:
    """The name to write in a fix: the one characteristic the test's limits are about, else
    ``<name>`` and the ones to choose from."""
    spec = get_active_part_context()
    if spec is None:
        return "<name>", ""
    found: set[str] = set()
    for name, cfg in get_active_limits().items():
        found |= limit_characteristics(name, cfg)
        found |= {row.characteristic for row in (cfg, *cfg.bands) if row.characteristic}
    found &= set(spec.part.characteristics)
    if len(found) == 1:
        return found.pop(), ""
    whose, names = ("the limits name", found) if found else ("the part has", None)
    listed = ", ".join(sorted(names if names is not None else spec.part.characteristics))
    return "<name>", f"; {whose}: {listed}"


def _active() -> tuple[FixtureConnection | None, str | None]:
    """The active connection and characteristic."""
    return get_active_connection(), get_active_characteristic()


def _activate(state: tuple[FixtureConnection | None, str | None]) -> None:
    connection, characteristic = state
    push_active_connection(connection)
    push_active_characteristic(characteristic)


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
    listed = names if names is not None else instrument_channels
    assert listed is not None
    return declared_connections(listed, fixture_cfg)


def declared_connections(
    listed: list[str] | dict[str, Any], fixture_cfg: FixtureDefinition | None
) -> list[FixtureConnection]:
    """:func:`marked_connections` for a ``connections:`` value as a file writes it."""
    if isinstance(listed, list):
        return _named_connections(listed, fixture_cfg, None)
    return _channel_selectors(listed, fixture_cfg, None)


def _pin_of(conn: FixtureConnection, spec_ctx: Any) -> str | None:
    if conn.uut_pin is None and spec_ctx is not None and conn.net is not None:
        net_pins = spec_ctx.part.get_pins_by_net(conn.net)
        return net_pins[0] if net_pins else None
    return conn.uut_pin


def _measures(conn: FixtureConnection, char: Any) -> bool:
    """Whether *conn* can measure *char*: a connection or characteristic without ``function``
    says nothing against it."""
    return None in (conn.function, char.function) or conn.function == char.function


def _connections_to_chars_map(
    connections: list[FixtureConnection],
    per_char_pins: dict[str, list[str]],
    spec_ctx: Any,
) -> dict[str, list[str]]:
    """Build the ``conn.name → [char_id, ...]`` lookup for explicit ``testerkit_connections`` paths.

    For each connection, the chars (in user-declared order) whose pin set
    covers the connection's ``uut_pin`` and whose ``function`` fits its own
    (Y404). A connection with none gets no entry.
    """
    if not per_char_pins:
        return {}
    out: dict[str, list[str]] = {}
    for conn in connections:
        pin_id = _pin_of(conn, spec_ctx)
        if pin_id is None:
            continue
        fit = [
            char_id
            for char_id, pins in per_char_pins.items()
            if pin_id in pins and _measures(conn, spec_ctx.part.characteristics[char_id])
        ]
        if fit:
            out[conn.name] = fit
    return out


def function_misfit(
    connections: Sequence[FixtureConnection], characteristics: Sequence[str], spec_ctx: Any
) -> ConfigError | None:
    """The characteristics of the part that none of the listed *connections* at their pins
    measures, with what each of those measures instead (Y404)."""
    said: list[str] = []
    missed: list[str] = []
    others: list[str] = []
    pins = [(conn, _pin_of(conn, spec_ctx)) for conn in connections]
    for char_id in characteristics:
        char = spec_ctx.part.characteristics[char_id]
        here = [conn for conn, pin_id in pins if pin_id in char.resolved_pins]
        # Without a ``function`` on either side a connection fits, so below both have one.
        if not here or any(_measures(conn, char) for conn in here):
            continue
        said += [
            f"{conn.name} measures {conn.function.value}, {char_id} is {char.function.value}"
            for conn in here
            if conn.function is not None and char.function is not None
        ]
        missed.append(char_id)
        others += [conn.name for conn in here]
    if not said:
        return None
    what = ", ".join(missed)
    names = ", ".join(f"`{name}`" for name in dict.fromkeys(others))
    return ConfigError(
        field="connections",
        problem="; ".join(said),
        fix=f"list the connection that measures {what}, leave `function` off {names} if it "
        f"measures {what} another way, or, for a value you calculate, take the connections "
        f'by name, such as `connections["{others[0]}"]`',
    )
