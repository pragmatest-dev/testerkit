"""What the instrument definition editor shows and what each of its actions changes. No UI
code here.

A definition being edited may not load (a new one without its maker), so this works on what
the files state. Whether the result is a definition is for the loader and ``validate`` to say.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from functools import cache
from typing import Any

from pydantic import ValidationError

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import Edit, RenameKey, SetValue, Workspace
from testerkit.matching.service import directions_compatible
from testerkit.models.capability import AccuracySpec, to_standard_unit
from testerkit.models.enums import Direction
from testerkit.models.names_and_units import project_names_and_units, resolve_unit
from testerkit.ui.editor.changes import FileEditor
from testerkit.ui.editor.project import file_content, folder_contents
from testerkit.ui.editor.references import (
    References,
    builds_on,
    channels_named,
    step_files,
)
from testerkit.ui.editor.values import Refused, as_list, as_map, number, plain, some, unit_text
from testerkit.utils.ranges import expand_range

DIRECTIONS = {"output": "supplies", "input": "measures", "bidir": "both", "transform": "changes"}
# the ends of the ruler of a base unit
_SCALES = {"V": (1e-4, 1e3), "A": (1e-6, 100.0), "ohm": (1e-2, 1e9), "Hz": (0.1, 1e10)}
_SCALES |= {"W": (1e-3, 1e4)}
_PREFIXES = {"G": 9, "M": 6, "k": 3, "m": -3, "µ": -6, "n": -9, "p": -12}


def spaced(function: Any) -> str:
    return str(function or "?").replace("_", " ")


def engineering(value: Any) -> str:
    """A number with an SI prefix when it is very large or small; every digit kept."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return plain(value)
    size = abs(value)
    if size == 0 or 1e-3 <= size < 1e5:
        return plain(value)
    for prefix, exponent in _PREFIXES.items():
        if size >= 10.0**exponent * 0.9999:
            text = f"{value / 10.0**exponent:.12g}{prefix}"
            return text if from_engineering(text) == value else plain(value)
    return plain(value)


def from_engineering(text: str) -> float | None:
    """A typed number, with or without a prefix (``100u``, ``1.5 M``); empty is ``None``."""
    found = re.fullmatch(r"\s*(.*?)\s*([GMkmuµμnp])\s*", text)
    if not found:
        if re.fullmatch(r"\s*[+-]?\d*\.?\d+\s*[^\d\s.,eE+-].*", text):
            raise Refused(
                f"“{text.strip()}” is not a number. Write the number, with p n u m k M G if "
                "needed; the unit is picked separately."
            )
        return number(text)
    value = number(found[1])
    if value is None:
        raise Refused(f"“{text.strip()}” is not a number.")
    exponent = _PREFIXES["µ" if found[2] in "uμ" else found[2]]
    scaled = float(f"{value * 10.0**exponent:.12g}")
    return int(scaled) if scaled.is_integer() else scaled


def with_unit(value: Any, unit: Any) -> str:
    """A value and its unit as read: ``100 µV``, ``1 kV``."""
    shown = unit_text(unit)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return f"{plain(value)} {shown}".strip() if value is not None else ""
    if unit in ("V", "A", "ohm", "W", "Hz", "s", "F", "H") and value != 0:
        prefixes = (*_PREFIXES.items(), ("", 0))
        ordered = sorted(prefixes, key=lambda p: p[1], reverse=True)
        prefix, exponent = next(
            (p for p in ordered if abs(value) >= 10.0 ** p[1] * 0.9999), ordered[-1]
        )
        return f"{value / 10.0**exponent:.12g} {prefix}{shown}"
    return f"{plain(value)} {shown}".strip()


def accuracy_words(accuracy: Any, unit: Any) -> str:
    found = as_map(accuracy)
    words = []
    if found.get("pct_reading") is not None:
        words.append(f"{plain(found['pct_reading'])}%")
    if found.get("pct_range") is not None:
        words.append(f"{plain(found['pct_range'])}% of range")
    if found.get("absolute") is not None:
        words.append(with_unit(found["absolute"], found.get("unit") or unit))
    return " + ".join(words)


def fixed_unit(signal: dict[str, Any]) -> str:
    """The unit the fixed part of the accuracy is in: its own, else the range's."""
    return str(
        as_map(signal.get("accuracy")).get("unit") or as_map(signal.get("range")).get("unit") or ""
    )


def accuracy_table(signal: dict[str, Any]) -> tuple[list[tuple[str, str]], str]:
    """What the accuracy comes to at the whole, half and a tenth of the range's high end; with
    no rows, why there are none (empty when no accuracy is stated)."""
    reach = as_map(signal.get("range"))
    high, unit = reach.get("high"), reach.get("unit")
    stated = dict(as_map(signal.get("accuracy")))
    if not stated:
        return [], ""
    if not isinstance(high, int | float):
        return [], "No table: the range has no upper end."
    own = stated.get("unit")
    if own not in (None, unit) and stated.get("absolute") is not None:
        fixed, one = to_base(stated["absolute"], own), to_base(1, unit)
        if not fixed or not one or fixed[1] != one[1]:
            return [], (
                f"No table: the fixed part is in {unit_text(own)}, which is not the range's "
                f"{unit_text(unit) or 'unit'}."
            )
        stated["absolute"] = float(f"{fixed[0] / one[0]:.12g}")
        stated["unit"] = unit
    try:
        accuracy = AccuracySpec.model_validate(stated)
    except (ValidationError, ConfigError):
        return [], "No table: a definition cannot state this accuracy."
    rows = []
    for part in (1.0, 0.5, 0.1):
        value = float(f"{high * part:.12g}")
        off = float(f"{accuracy.total_uncertainty(value, high):.4g}")
        rows.append((with_unit(value, unit), f"±{with_unit(off, unit)}"))
    return rows, ""


def to_base(value: Any, unit: Any) -> tuple[float, str] | None:
    """A value in its base unit; ``None`` when it is no number or the unit is unknown."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if not unit:
        return float(value), ""
    try:
        base = resolve_unit(str(unit), project_names_and_units()).base
        return float(f"{to_standard_unit(value, str(unit)):.12g}"), base
    except ConfigError:
        return None


def _same_base(first: str, second: str) -> bool:
    one, other = to_base(1, first), to_base(1, second)
    return bool(first and second and one and other and one[1] == other[1])


def scale(base: str, high: float) -> tuple[float, float]:
    reach = abs(high) or 1.0
    return _SCALES.get(base, (max(1e-6, reach * 1e-6), reach * 10))


@cache
def _template_signals() -> dict[str, tuple[str, str]]:
    found: dict[str, tuple[str, str]] = {}
    for path in store.instrument_templates().values():
        for capability in store.load_catalog_entry(path).capabilities:
            for name, signal in capability.signals.items():
                if signal.range is not None:
                    found.setdefault(str(capability.function), (name, signal.range.unit))
                    break
    return found


def primary(capability: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """The signal a row shows: the first one."""
    for name, signal in as_map(capability.get("signals")).items():
        return name, as_map(signal)
    return "", {}


class Instrument:
    """One definition file of a workspace: what it states, and what it has with its base."""

    def __init__(self, workspace: Workspace, id: str) -> None:
        self.ws = workspace
        self.id = id
        self.own = workspace.content("instrument", id)
        self.problem = ""
        self.all = self.own
        if self.own.get("base"):
            try:
                self.all = workspace.effective("instrument", id)
            except ConfigError as exc:
                self.problem = exc.problem

    @property
    def capabilities(self) -> list[dict[str, Any]]:
        return [as_map(c) for c in as_list(self.all.get("capabilities"))]

    @property
    def channels(self) -> dict[str, dict[str, Any]]:
        found = as_map(self.all.get("channels"))
        return {str(k): as_map(v) for k, v in found.items() if v is not None}

    def inherited(self, key: str, name: str = "") -> bool:
        """Whether the list ``key``, or its entry ``name``, comes from the base."""
        if not self.own.get("base"):
            return False
        return name not in as_map(self.own.get(key)) if name else key not in self.own

    def left_out(self) -> list[tuple[str, str]]:
        """Entries of the base this definition removes with ``name: null``."""
        return [
            (mapping, str(name))
            for mapping in ("channels", "attributes")
            for name, entry in as_map(self.own.get(mapping)).items()
            if entry is None
        ]


class Project(References):
    """The files a definition is used by."""

    def __init__(self, workspace: Workspace, id: str) -> None:
        super().__init__(workspace)
        self.ws = workspace
        self.id = id
        self.folder = f"instruments/{id}.yaml"
        self.unreadable = [f for f in self.unreadable if f != self.folder]
        self.signals = dict(_template_signals())
        for definition in self.instruments.values():
            for capability in definition.capabilities:
                for name, signal in capability.signals.items():
                    if signal.range is not None:
                        self.signals.setdefault(str(capability.function), (name, signal.range.unit))
        self.definitions = folder_contents(workspace, "instruments")

    def users_of_roles(self) -> set[str]:
        """The roles, of stations and fixtures, that take this definition or one built on it."""
        return {
            role
            for places in (self.stations, self.fixtures)
            for place in places.values()
            for role, config in place.instruments.items()
            if self.is_a(config.definition, self.id)
        }

    # -- what uses this definition -------------------------------------------

    def stations_using(self) -> list[str]:
        return [
            name
            for name, station in self.stations.items()
            if any(self.is_a(r.definition, self.id) for r in station.instruments.values())
        ]

    def named_by(self) -> list[str]:
        """The places that name this file."""
        found = [
            f"{name} › {role}"
            for places in (self.stations, self.fixtures)
            for name, place in places.items()
            for role, config in place.instruments.items()
            if config.definition == self.id
        ]
        found += [a.id for a in self.assets if getattr(a, "instrument", None) == self.id]
        found += [name for name, c in self.definitions.items() if c.get("base") == self.id]
        return found

    def builds_on(self) -> list[str]:
        """The definitions this one can build on without going in a circle."""
        return builds_on(self.id, self.definitions)

    def channel_wires(self, channel: str) -> list[str]:
        """The fixture wires on this channel, as ``station › role › pin``."""
        found: list[str] = []
        roles = [
            (name, role, True)
            for name, station in self.stations.items()
            for role, config in station.instruments.items()
            if self.is_a(config.definition, self.id)
        ]
        for name, role, _ in roles:
            for _fixture, key, wire in self.wires(name, role):
                direct = wire.instrument_role == role and wire.instrument_channel == channel
                route = wire.route
                switched = route and route.switch_role == role and channel in route.channels
                if direct or switched:
                    found.append(f"{name} › {role} › {wire.uut_pin or wire.net or key}")
        for name, fixture in self.fixtures.items():
            own = {r for r, c in fixture.instruments.items() if self.is_a(c.definition, self.id)}
            for site in range(len(fixture.sites) or 1):
                try:
                    connections = fixture.site_connections(site)
                except ConfigError:
                    continue
                for key, wire in connections.items():
                    direct = wire.instrument_role in own and wire.instrument_channel == channel
                    route = wire.route
                    switched = route and route.switch_role in own and channel in route.channels
                    if direct or switched:
                        found.append(f"{name} › {wire.uut_pin or wire.net or key}")
        return list(dict.fromkeys(found))

    def channel_users(self, channel: str) -> list[str]:
        """Everything a change of this channel's name would cut loose."""
        found = self.channel_wires(channel)
        roles = self.users_of_roles()
        for name, content in step_files(self.ws).items():
            if channel in channels_named(content, roles):
                found.append(name)
        for name in self.definitions:
            if name == self.id or not self.is_a(name, self.id):
                continue
            path, _ = store.definition_path("instrument", name, self.root)
            if _names_channel(file_content(self.ws, path) or {}, channel):
                found.append(f"instruments/{name}")
        return found

    def needs(self, capability: dict[str, Any]) -> list[tuple[str, float, str]]:
        """The part specs that ask for this: ``part › spec``, its value and base unit."""
        try:
            direction = Direction(str(capability.get("direction")))
        except ValueError:
            return []
        found = []
        for part_id, part in self.parts.items():
            for name, spec in part.characteristics.items():
                if str(spec.function) != capability.get("function"):
                    continue
                if not directions_compatible(spec.direction, direction):
                    continue
                # one mark for each different value of all condition rows
                values = dict.fromkeys(
                    to_base(value, band.unit or spec.unit)
                    for band in spec.bands
                    for value in (
                        [band.nominal] if band.nominal is not None else [band.low, band.high]
                    )
                )
                marked = [value for value in values if value] or [(float("nan"), "")]
                found += [(f"{part_id} › {name}", *value) for value in marked]
        return found


def _channel_names(capability: Any) -> list[str]:
    channels = as_map(capability).get("channels")
    if channels is None:
        return []
    return expand_range(channels)


def _names_channel(content: dict[str, Any], channel: str) -> bool:
    return channel in {str(k) for k in as_map(content.get("channels"))} or any(
        channel in _channel_names(c) for c in as_list(content.get("capabilities"))
    )


class Editor(FileEditor):
    """One definition file, to change."""

    def __init__(self, instrument: Instrument) -> None:
        super().__init__(instrument.ws, "instrument", instrument.id)
        self.instrument = instrument

    def entries(self, mapping: str) -> dict[str, Any]:
        found = as_map(self.instrument.all.get(mapping))
        return {str(k): v for k, v in found.items() if v is not None}

    # -- what it measures and supplies ----------------------------------------

    def _capabilities(self, label: str, now: list[dict[str, Any]]) -> None:
        """Give the file this list: entries it states change in place, so comments stay."""
        was = as_list(self.own.get("capabilities"))
        if "capabilities" not in self.own:
            base = str(self.own.get("base") or "")
            self.commit(label, [self._set(("capabilities",), now)], copied_from=base)
            return
        if len(now) != len(was):
            if "capabilities" in self.own and len(now) == len(was) - 1:
                gone = next((i for i, c in enumerate(was[:-1]) if c != now[i]), len(was) - 1)
                self.commit(label, [self._remove(("capabilities", gone))])
            elif "capabilities" in self.own and len(now) > len(was):
                self.commit(label, [self._set(("capabilities", len(was)), now[-1])])
            else:
                self.commit(label, [self._set(("capabilities",), now)])
            return
        edits: list[Edit] = []
        for index, (old, new) in enumerate(zip(was, now, strict=True)):
            if old != new:
                edits += self._deep(("capabilities", index), as_map(old), new)
        self.commit(label, edits)

    def _deep(
        self, path: tuple[str | int, ...], was: dict[str, Any], now: dict[str, Any]
    ) -> list[Edit]:
        """One edit for each value that differs, however deep."""
        edits: list[Edit] = []
        for key, value in now.items():
            old = was.get(key)
            if key in was and old == value:
                continue
            if isinstance(value, dict) and isinstance(old, dict):
                edits += self._deep((*path, key), old, value)
            else:
                edits.append(self._set((*path, key), value))
        return edits + [self._remove((*path, key)) for key in was if key not in now]

    def capability(
        self,
        index: int,
        label: str | Callable[[], str],
        change: Callable[[dict[str, Any]], None],
    ) -> None:
        now = copy.deepcopy(self.instrument.capabilities)
        change(now[index])
        self._capabilities(label if isinstance(label, str) else label(), now)

    def signal(self, index: int, label: str, change: Callable[[dict[str, Any]], None]) -> None:
        """Change the primary signal of one capability."""

        def to(capability: dict[str, Any]) -> None:
            name, signal = primary(capability)
            if not name:
                name = _template_signals().get(str(capability.get("function")), ("value", ""))[0]
            change(signal)
            capability["signals"] = {**as_map(capability.get("signals")), name: signal}

        self.capability(index, label, to)

    def range_value(self, index: int, key: str, value: float | str | None) -> None:
        def change(signal: dict[str, Any]) -> None:
            reach = as_map(signal.get("range"))
            if value is None or value == "":
                reach.pop(key, None)
            else:
                reach[key] = value
            signal["range"] = reach

        words = {"low": "from", "high": "to", "unit": "unit"}[key]
        self.signal(index, f"{self._name(index)}: {words} changed", change)

    def accuracy(self, index: int, key: str, value: float | None) -> None:
        def change(signal: dict[str, Any]) -> None:
            stated = as_map(signal.get("accuracy"))
            if value is None:
                stated.pop(key, None)
            else:
                stated[key] = value
            if stated:
                signal["accuracy"] = stated
            else:
                signal.pop("accuracy", None)

        self.signal(index, f"{self._name(index)}: accuracy changed", change)

    def direction(self, index: int, value: str) -> None:
        self.capability(index, f"{self._name(index)} changed", lambda c: c.update(direction=value))

    def function(self, index: int, value: str, signals: dict[str, tuple[str, str]]) -> None:
        """Say the range is of another function. Its numbers stay only when the new function's
        unit has the same base unit."""
        cleared = []

        def change(capability: dict[str, Any]) -> None:
            old, signal = primary(capability)
            name, unit = signals.get(value, (old or "value", ""))
            reach = dict(as_map(signal.get("range")))
            if not _same_base(str(reach.get("unit") or ""), unit):
                numbers = [reach.pop(key) for key in ("low", "high") if key in reach]
                reach.pop("unit", None)
                if unit:
                    reach["unit"] = unit
                stated = [signal.pop(k, None) for k in ("accuracy", "bands", "resolution")]
                cleared.extend([*numbers, *(s for s in stated if s)])
                if "range" in signal:
                    signal["range"] = reach
            capability["function"] = value
            if old:
                stated_signals = as_map(capability.get("signals"))
                capability["signals"] = {
                    (name if k == old else k): (signal if k == old else v)
                    for k, v in stated_signals.items()
                }

        def said() -> str:
            why = ". Its numbers and accuracy were cleared: the unit may be another"
            return f"It is {spaced(value)} now{why if cleared else ''}"

        self.capability(index, said, change)

    def _name(self, index: int) -> str:
        return spaced(self.instrument.capabilities[index].get("function"))

    def add_capability(self, signals: dict[str, tuple[str, str]]) -> None:
        name, unit = signals.get("dc_voltage", ("voltage", "V"))
        new = {
            "function": "dc_voltage",
            "direction": "input",
            "signals": {name: {"range": {"unit": unit}}},
        }
        self._capabilities("Added. Say what it is", [*self.instrument.capabilities, new])

    def delete_capability(self, index: int) -> None:
        now = self.instrument.capabilities
        label = f"Deleted {self._name(index)}"
        self._capabilities(label, now[:index] + now[index + 1 :])

    # -- channels -------------------------------------------------------------

    def channel(self, name: str, key: str, value: Any) -> None:
        def change(entry: dict[str, Any]) -> None:
            if value in (None, "", []):
                entry.pop(key, None)
            else:
                entry[key] = value

        self.change_entry(f"{name}: {key} changed", "channels", name, change)

    def add_channel(self) -> str:
        taken = {str(k) for k in as_map(self.own.get("channels"))} | set(self.instrument.channels)
        number_ = len(self.instrument.channels) + 1
        while str(number_) in taken:
            number_ += 1
        name = str(number_)
        entry = {"terminals": ["hi", "lo"]}
        edit = (
            self._set(("channels", name), entry)
            if isinstance(self.own.get("channels"), dict)
            else self._set(("channels",), {name: entry})
        )
        self.commit(f"Added channel {name}", [edit])
        return name

    def delete_channel(self, name: str, users: list[str]) -> None:
        if users:
            raise Refused(f"{name} is used by {some(users)}. Take it out there first.")
        edits: list[Edit] = []
        inherited = bool(self.own.get("base")) and name in self._base_channels()
        if inherited:
            if isinstance(self.own.get("channels"), dict):
                edits.append(self._set(("channels", name), None))
            else:
                edits.append(self._set(("channels",), {name: None}))
        else:
            edits.append(self._remove(("channels", name)))
        edits += self._renamed_in_capabilities(name, "")
        self.commit(f"Deleted channel {name}", edits, copied_from=self._copies(edits))

    def rename_channel(self, name: str, text: str, users: list[str]) -> str:
        new = text.strip()
        if not new:
            raise Refused("A channel needs a name.")
        if new == name:
            return name
        if new in self.instrument.channels or new in as_map(self.own.get("channels")):
            raise Refused(f"{new} is taken.")
        if self.own.get("base") and name in self._base_channels():
            raise Refused(f"{name} comes from {self.own['base']}. Rename it there.")
        if users:
            raise Refused(
                f"{name} is used by {some(users)}. Renaming it here would cut them loose."
            )
        edits: list[Edit] = [
            RenameKey(kind="instrument", id=self.id, path=("channels", name), name=new)
        ]
        edits += self._renamed_in_capabilities(name, new)
        self.commit(f"Renamed {name} to {new}", edits, copied_from=self._copies(edits))
        return new

    def _base_channels(self) -> set[str]:
        base = str(self.own.get("base") or "")
        try:
            return {str(k) for k in as_map(self.ws.effective("instrument", base).get("channels"))}
        except ConfigError:
            return set()

    def _copies(self, edits: list[Edit]) -> str:
        """The base whose ranges these edits copy into the file, if they do."""
        whole = any(isinstance(e, SetValue) and e.path == ("capabilities",) for e in edits)
        return str(self.own.get("base") or "") if whole else ""

    def _renamed_in_capabilities(self, old: str, new: str) -> list[Edit]:
        """The edits that rename, or with no ``new`` drop, a channel in the capabilities,
        those taken over from the base included. A range keeps at least one channel."""
        now_list = copy.deepcopy(self.instrument.capabilities)
        edits: list[Edit] = []
        for index, capability in enumerate(now_list):
            names = _channel_names(capability)
            if old not in names:
                continue
            now = [new if n == old else n for n in names if new or n != old]
            if not now:
                function = spaced(capability.get("function"))
                supplies = DIRECTIONS.get(str(capability.get("direction")), "")
                raise Refused(
                    f"{old} is the only channel of {function} ({supplies}), which would be left "
                    "without one. Delete that range first."
                )
            capability["channels"] = now
            edits.append(self._set(("capabilities", index, "channels"), now))
        if edits and "capabilities" not in self.own:
            return [self._set(("capabilities",), now_list)]
        return edits
