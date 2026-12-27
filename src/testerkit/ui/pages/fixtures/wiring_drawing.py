"""Where the pins, the instruments' terminals, the switches and the wires between them go.

No UI code here and no file access: the wires come in as the fixture states them.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict

from testerkit.ui.editor.values import as_list


class Terminal(BaseModel):
    """One line of the instrument side: a role's channel and terminal."""

    model_config = ConfigDict(frozen=True)

    role: str
    channel: str = ""
    terminal: str = ""

    @property
    def words(self) -> str:
        return " ".join(w for w in (self.role, self.channel, self.terminal) if w)


class Role(BaseModel):
    """One instrument or switch of the drawn station, or of the fixture itself."""

    model_config = ConfigDict(frozen=True)

    name: str
    what: str
    switch: bool
    channels: tuple[tuple[str, tuple[str, ...]], ...]
    driver: bool = False
    """The fixture's own controller: a role that may be wired to, or switched through."""
    routed: bool = False
    """A connection goes through it (Y316). It may still be wired to, as a meter with relays is."""


class Pinned(BaseModel):
    """One line of the part side."""

    model_config = ConfigDict(frozen=True)

    name: str
    designator: str = ""
    net: str = ""
    type: str = "signal"
    known: bool = True
    """Whether a part of the fixture has this pin; a wire may name one that none has."""


def wire_pin(wire: dict[str, Any], pins: list[Pinned]) -> str:
    """The pin line a wire starts at: its pin, else the pin with its net, else what it names."""
    if wire.get("uut_pin"):
        return str(wire["uut_pin"])
    net = str(wire.get("net") or "")
    return next((p.name for p in pins if net and p.net == net), net)


def wire_terminal(wire: dict[str, Any]) -> Terminal:
    return Terminal(
        role=str(wire.get("instrument_role") or ""),
        channel=str(wire.get("instrument_channel") or ""),
        terminal=str(wire.get("instrument_terminal") or ""),
    )


def route_of(wire: dict[str, Any]) -> tuple[str, tuple[str, ...]] | None:
    route = wire.get("route")
    if not isinstance(route, dict):
        return None
    channels = tuple(str(c) for c in as_list(route.get("channels")))
    return str(route.get("switch_role") or ""), channels


def words(wire: dict[str, Any], pins: list[Pinned]) -> str:
    """A wire as one line, from the pin to the terminal."""
    route = route_of(wire)
    switch = f"{route[0]} {'+'.join(route[1])}".strip() if route else ""
    return "  →  ".join(w for w in (wire_pin(wire, pins), switch, wire_terminal(wire).words) if w)


def shorts(wires: dict[str, dict[str, Any]], pins: list[Pinned]) -> list[tuple[str, str]]:
    """Wires that put two pins on one terminal with no switch to choose between them. Pins
    of one net are joined on the board already."""
    nets = {p.name: p.net for p in pins if p.net}
    found: list[tuple[str, str]] = []
    for name, wire in wires.items():
        for other, second in wires.items():
            if name >= other or wire_terminal(wire) != wire_terminal(second):
                continue
            a, b = wire_pin(wire, pins), wire_pin(second, pins)
            if a == b or nets.get(a, a) == nets.get(b, b):
                continue
            first, then = route_of(wire), route_of(second)
            if first is None or then is None or first == then:
                found.append((name, other))
    return found


def short_warnings(wires: dict[str, dict[str, Any]], pins: list[Pinned]) -> list[str]:
    """One sentence for each terminal that joins pins, naming every wire on it."""
    joined: dict[Terminal, dict[str, str]] = {}
    for pair in shorts(wires, pins):
        for name in pair:
            found = joined.setdefault(wire_terminal(wires[name]), {})
            found[name] = wire_pin(wires[name], pins)
    said = []
    for found in joined.values():
        names = sorted(found)
        count = len(set(found.values()))
        many = {2: "two", 3: "three", 4: "four"}.get(count, str(count))
        said.append(
            f"{', '.join(names[:-1])} and {names[-1]} join {many} pins at one terminal, "
            "with nothing to switch between them."
        )
    return said


# -- the drawing ----------------------------------------------------------------

HEAD = 0.7  # a switch box's name, in rows
LINE = 0.75  # one of its wires, in rows
ROOM = 0.5  # left free above, between and below switch boxes, for the wires that pass them
_SPREAD = 3.0  # how many rows the wires that pass the outer boxes may spread over
_CLEAR = 0.1


class Line(BaseModel):
    """One line of the instrument side: a role's name, or one of its terminals."""

    model_config = ConfigDict(frozen=True)

    head: str = ""
    what: str = ""
    terminal: Terminal | None = None
    known: bool = True
    """Whether the instrument states this channel and terminal."""


class Box(BaseModel):
    """A switch and the wires through it; ``top`` and ``height`` in rows."""

    model_config = ConfigDict(frozen=True)

    role: str
    top: float
    height: float
    wires: tuple[tuple[str, str], ...]  # the wire, and the channels it closes


class Path(BaseModel):
    model_config = ConfigDict(frozen=True)

    wire: str
    d: str


class Drawing(BaseModel):
    """Where everything goes, in rows of one height; a path's ``x`` runs from 0 to 100 and its
    ``y`` in hundredths of a row."""

    model_config = ConfigDict(frozen=True)

    lines: tuple[Line, ...]
    pin_offset: float
    height: float
    line: float
    """The height of one wire's line in a switch box, in rows."""
    boxes: tuple[Box, ...]
    paths: tuple[Path, ...]


def closes(channels: str) -> str:
    """The channels of a switch line, short enough for its box."""
    first, _, rest = channels.partition("+")
    if len(channels) <= 9 or not rest:
        return channels or "?"
    return f"{first} +{rest.count('+') + 1}"


def lines(
    roles: list[Role],
    wires: dict[str, dict[str, Any]],
    *,
    only_used: bool = False,
    lost: str = "not an instrument of this station",
) -> list[Line]:
    """The instrument side. An unused sense terminal is left out, and with ``only_used`` every
    unused one. ``lost`` heads a role the wires name and ``roles`` lacks."""
    ends = [wire_terminal(w) for w in wires.values() if w.get("instrument_role")]
    used = set(ends)
    found: list[Line] = []
    switches = {r.name for r in roles if r.switch}
    names = [r.name for r in roles if not r.switch]
    for role in roles:
        if role.switch:
            continue
        stated = [e for e in dict.fromkeys(ends) if e.role == role.name]
        if role.driver and not stated:
            continue
        found.append(Line(head=role.name, what=role.what))
        offered = [
            Terminal(role=role.name, channel=channel, terminal=terminal)
            for channel, terminals in role.channels
            for terminal in (terminals or ("",))
        ]
        stated = [e for e in stated if e not in offered]
        if not offered and not stated:
            offered = [Terminal(role=role.name)]
        for end in offered:
            if end not in used and ("sense" in end.terminal or only_used):
                continue
            found.append(Line(terminal=end))
        found += [Line(terminal=end, known=not role.channels) for end in stated]
    for role_name in dict.fromkeys(e.role for e in ends):
        if role_name in names:
            continue
        found.append(Line(head=role_name, what="a switch" if role_name in switches else lost))
        found += [
            Line(terminal=end, known=False) for end in dict.fromkeys(ends) if end.role == role_name
        ]
    return found


def _curve(x0: float, y0: float, x1: float, y1: float) -> str:
    middle = (x0 + x1) / 2
    return f"C{middle:g} {y0:.0f} {middle:g} {y1:.0f} {x1:g} {y1:.0f}"


def _height_at(x: float, y0: float, y1: float) -> float:
    """Where the one curve from ``(0, y0)`` to ``(100, y1)`` is at ``x``."""
    low, high = 0.0, 1.0
    for _ in range(30):
        t = (low + high) / 2
        if 150 * t * (1 - t) + 100 * t**3 < x:
            low = t
        else:
            high = t
    return y0 + (y1 - y0) * low * low * (3 - 2 * low)


def _passing(
    y0: float,
    y1: float,
    boxes: list[Box],
    routed: list[tuple[int, float, float]],
    height: float,
    edges: tuple[float, float],
) -> float | None:
    """The row a direct wire runs along between the edges of the boxes, when its curve would
    go behind one; ``None`` when it would not. Of the free places it takes the one that
    crosses the fewest switched wires, then the nearest. ``routed`` holds each switched wire's
    box and the rows of its two ends."""
    spans = sorted(_height_at(x, y0, y1) for x in edges)
    if not any(spans[1] >= b.top - _CLEAR and spans[0] <= b.top + b.height + _CLEAR for b in boxes):
        return None
    free = list(
        zip(
            [0.0, *(b.top + b.height for b in boxes)],
            [*(b.top for b in boxes), height],
            strict=True,
        )
    )
    middle = (y0 + y1) / 2

    def cost(place: int) -> tuple[int, float]:
        crossed = sum(
            (y0 < r0) + (y1 < r1) if box < place else (y0 > r0) + (y1 > r1)
            for box, r0, r1 in routed
        )
        low, high = free[place]
        return crossed, abs((low + high) / 2 - middle)

    place = min(range(len(free)), key=cost)
    low, high = free[place]
    # from the wire's own ends alone, so that no other wire moves it, and in their order.
    # Above the first box and below the last there is room to keep the wires apart.
    share = middle / height
    room = high - low - 2 * _CLEAR
    if not place:
        return high - _CLEAR - min(room, _SPREAD) * (1 - share)
    return low + _CLEAR + (min(room, _SPREAD) if place == len(free) - 1 else room) * share


def drawing(
    pins: list[Pinned],
    listed: list[Line],
    wires: dict[str, dict[str, Any]],
    switches: tuple[float, float],
    *,
    line: float = LINE,
) -> Drawing:
    """Lay out the wires. ``switches`` are the left and right edge of a switch box."""
    offset = min(2.0, max(0.0, (len(listed) - len(pins)) / 2))
    pin_y = {p.name: offset + i + 0.5 for i, p in enumerate(pins)}
    end_y = {entry.terminal: i + 0.5 for i, entry in enumerate(listed) if entry.terminal}
    routed: dict[str, list[str]] = {}
    for name, wire in wires.items():
        route = route_of(wire)
        if route and wire_pin(wire, pins) in pin_y:
            routed.setdefault(route[0], []).append(name)
    height = max(float(len(listed)), offset + len(pins))
    wanted = []
    for role, names in routed.items():
        names.sort(key=lambda n: pin_y[wire_pin(wires[n], pins)])
        size = HEAD + line * len(names)
        middle = sum(pin_y[wire_pin(wires[n], pins)] for n in names) / len(names)
        wanted.append((max(ROOM, min(middle - size / 2, height - size - ROOM)), size, role, names))
    boxes: list[Box] = []
    below = ROOM
    for top, size, role, names in sorted(wanted):
        top = max(top, below)
        below = top + size + ROOM
        said = tuple((n, "+".join(route_of(wires[n])[1])) for n in names)  # type: ignore[index]
        boxes.append(Box(role=role, top=top, height=size, wires=said))
    if boxes:
        height = max(height, below)
    inside = {
        name: (index, box.top + HEAD + line * i + line / 2)
        for index, box in enumerate(boxes)
        for i, (name, _) in enumerate(box.wires)
    }
    left, right = switches
    ends = {
        name: (y0, y1)
        for name, wire in wires.items()
        if (y0 := pin_y.get(wire_pin(wire, pins))) is not None
        and (y1 := end_y.get(wire_terminal(wire))) is not None
    }
    switched = [(inside[n][0], *found) for n, found in ends.items() if n in inside]
    paths = []
    for name, (y0, y1) in ends.items():
        a, b = y0 * 100, y1 * 100
        if name in inside:
            through: float | None = inside[name][1]
        else:
            through = _passing(y0, y1, boxes, switched, height, switches)
        if through is None:
            d = f"M0 {a:.0f}{_curve(0, a, 100, b)}"
        else:
            m = through * 100
            d = f"M0 {a:.0f}{_curve(0, a, left, m)}L{right:g} {m:.0f}{_curve(right, m, 100, b)}"
        paths.append(Path(wire=name, d=d))
    return Drawing(
        lines=tuple(listed),
        pin_offset=offset,
        height=height,
        line=line,
        boxes=tuple(boxes),
        paths=tuple(paths),
    )
