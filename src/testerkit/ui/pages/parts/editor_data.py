"""What the part editor shows and what each of its actions changes. No UI code here.

A part being edited may not load (a spec still without its pin), so this works on what the
files state. Whether the result is a part is for the loader and ``validate`` to say.
"""

from __future__ import annotations

import copy
import re
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.editing import Edit, RemoveValue, RenameKey, SetValue, Workspace
from testerkit.execution.limits import tolerance_window
from testerkit.models.capability import AccuracySpec, SpecBand, check_band_list, select_band
from testerkit.ui.pages.parts.readings import Reading
from testerkit.utils.ranges import expand_range

MAPS = ("pins", "signal_groups", "characteristics")

_UNITS = {"degC": "°C", "ohm": "Ω", "uA": "µA", "uV": "µV", "us": "µs", "kohm": "kΩ"}
_UNITS |= {"Mohm": "MΩ", "uF": "µF"}
# the unit a new condition of a well-known name starts with
_CONDITION_UNITS = {"temperature": "degC", "load": "A", "vin": "V", "i_limit": "A", "v_bus": "V"}


class Refused(Exception):
    """An edit that was not made; the message says why."""


class SpecRow(BaseModel):
    """One row of the spec table: one condition row of one spec."""

    model_config = ConfigDict(frozen=True)

    name: str
    index: int
    pin: str
    when: str
    conditional: bool
    low: float | None
    middle: float | str | None
    high: float | None
    tolerance: str
    unit: str
    inherited: bool
    first_low: float | None
    first_high: float | None


class PinRow(BaseModel):
    """One row of the pin table."""

    model_config = ConfigDict(frozen=True)

    name: str
    designator: str
    net: str
    type: str
    specs: tuple[str, ...]
    bus: str
    wired: tuple[str, ...]
    inherited: bool


# -- reading -----------------------------------------------------------------


def as_map(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def bands(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """The spec's condition rows; a spec without any shows one empty row."""
    return [as_map(band) for band in as_list(spec.get("bands"))] or [{}]


def _round(number: float) -> float:
    return float(f"{number:.12g}")


def number_of(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and value is not True else None


def window(band: dict[str, Any]) -> tuple[float | None, float | None]:
    """Low and high as a run judges them, in the spec's unit; none without a tolerance."""
    value = number_of(band.get("value"))
    accuracy = band.get("accuracy")
    if value is None or not accuracy:
        return None, None
    try:
        spec = AccuracySpec.model_validate(accuracy)
    except (ValidationError, ConfigError):
        return None, None
    low, high = tolerance_window(value, spec)
    return _round(low), _round(high)


def readings_by_row(spec: dict[str, Any], readings: list[Reading]) -> dict[int, list[float]]:
    """Each reading on the condition row a run at its conditions would take it from.

    A reading is on no row when it does not say every condition the rows name, when no row
    holds its conditions, or when the rows cannot tell which one does.
    """
    rows = bands(spec)
    names = condition_names(spec)
    try:
        listed = [SpecBand(when=row.get("when") or {}) for row in rows]
        check_band_list(listed, label="bands")
    except (ValidationError, ConfigError, ValueError, TypeError):
        return {}
    found: dict[int, list[float]] = {}
    for reading in readings:
        if not names <= reading.conditions.keys():
            continue
        try:
            band = select_band(listed, reading.conditions)
        except ConfigError:
            continue
        if band is not None:
            index = next(i for i, row in enumerate(listed) if row is band)
            found.setdefault(index, []).append(reading.value)
    return found


def condition_names(spec: dict[str, Any]) -> set[str]:
    """Every name the spec's condition rows use."""
    return {str(name) for row in bands(spec) for name in as_map(row.get("when"))}


def tolerance_text(accuracy: Any) -> str:
    found = as_map(accuracy)
    words = []
    for key, suffix in (("pct_reading", "%"), ("pct_range", "% of range"), ("absolute", "")):
        if found.get(key) is not None:
            words.append(f"{plain(found[key])}{suffix}")
    return " + ".join(words)


def plain(value: Any) -> str:
    """A value of the file as text, numbers with every digit they have."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value).removesuffix(".0")
    return str(value)


def unit_text(unit: Any) -> str:
    return _UNITS.get(str(unit or ""), str(unit or ""))


def when_text(when: Any) -> str:
    """A condition row in words: "temperature -40 to below 0 °C"."""
    words = []
    for name, spec in as_map(when).items():
        unit = ""
        if isinstance(spec, dict):
            unit = unit_text(spec.get("unit"))
            if "values" in spec:
                text = ", ".join(plain(v) for v in as_list(spec["values"]))
            elif "value" in spec:
                text = plain(spec["value"])
            else:
                low, high = spec.get("low"), spec.get("high")
                below = "below " if spec.get("comparator") in ("GELT", "GTLT") else ""
                if low is not None and high is not None:
                    text = f"{plain(low)} to {below}{plain(high)}"
                elif low is not None:
                    text = f"from {plain(low)}"
                elif high is not None:
                    text = f"up to {plain(high)}"
                else:
                    text = ""
        elif isinstance(spec, list):
            text = ", ".join(plain(v) for v in spec)
        else:
            text = plain(spec)
        words.append(" ".join(word for word in (str(name), text, unit) if word))
    return ", ".join(words)


class Part:
    """One part file of a workspace: what it states, and what it has with its base."""

    def __init__(self, workspace: Workspace, part_id: str) -> None:
        self.ws = workspace
        self.id = part_id
        self.own = workspace.content("part", part_id)
        self.problem = ""
        self.all = self.own
        self.base_has: dict[str, Any] = {}
        base = self.own.get("base")
        if base:
            try:
                self.all = workspace.effective("part", part_id)
                self.base_has = workspace.effective("part", str(base))
            except ConfigError as exc:
                self.problem = exc.problem

    def entries(self, mapping: str) -> dict[str, Any]:
        return {k: as_map(v) for k, v in as_map(self.all.get(mapping)).items() if v is not None}

    def inherited(self, mapping: str, name: str) -> bool:
        return bool(self.own.get("base")) and name not in as_map(self.own.get(mapping))

    def left_out(self) -> list[tuple[str, str]]:
        """Entries of the base this part removes with ``name: null``."""
        return [
            (mapping, name)
            for mapping in MAPS
            for name, entry in as_map(self.own.get(mapping)).items()
            if entry is None
        ]

    def spec_rows(self) -> list[SpecRow]:
        rows = []
        for name, spec in self.entries("characteristics").items():
            found = bands(spec)
            unit = str(spec.get("unit") or "")
            first_low, first_high = window(found[0])
            pin = spec.get("pin") or spec.get("net") or spec.get("signal_group") or ""
            if not pin and spec.get("pins"):
                pin = plain(spec["pins"]) if isinstance(spec["pins"], str) else "pins"
            for index, band in enumerate(found):
                low, high = window(band)
                value = band.get("value")
                rows.append(
                    SpecRow(
                        name=name,
                        index=index,
                        pin=str(pin),
                        when=when_text(band.get("when")),
                        conditional=bool(found[0].get("when")),
                        low=low,
                        middle=value if isinstance(value, str) else number_of(value),
                        high=high,
                        tolerance=tolerance_text(band.get("accuracy")),
                        unit=unit,
                        inherited=self.inherited("characteristics", name),
                        first_low=first_low,
                        first_high=first_high,
                    )
                )
        return rows

    def specs_at(self, pin: str) -> list[str]:
        net = self.entries("pins").get(pin, {}).get("net")
        found = []
        for name, spec in self.entries("characteristics").items():
            if pin in _pins_of(spec) or (net and spec.get("net") == net):
                found.append(name)
        return found

    def buses_of(self, pin: str) -> list[str]:
        return [
            name
            for name, group in self.entries("signal_groups").items()
            if any(as_map(s).get("pin") == pin for s in as_list(group.get("signals")))
        ]

    def pin_rows(self, project: Project) -> list[PinRow]:
        rows = []
        for name, pin in self.entries("pins").items():
            buses = self.buses_of(name)
            wired = [w.name for w in project.wires(self.id, name, pin.get("net"))]
            rows.append(
                PinRow(
                    name=name,
                    designator=plain(pin.get("designator")),
                    net=plain(pin.get("net")),
                    type=str(pin.get("type") or "signal"),
                    specs=tuple(self.specs_at(name)),
                    bus=buses[0] if buses else "",
                    wired=tuple(dict.fromkeys(wired)),
                    inherited=self.inherited("pins", name),
                )
            )
        return rows


# -- what uses a pin or a spec -----------------------------------------------


class Use(BaseModel):
    """One place in another file: ``file › name``."""

    model_config = ConfigDict(frozen=True)

    file: str
    name: str

    def __str__(self) -> str:
        return f"{self.file} › {self.name}" if self.name else self.file


class Project:
    """The other files that name pins and specs, read once; unsaved changes included."""

    def __init__(self, workspace: Workspace) -> None:
        root = workspace.root
        unsaved = {f.path: f for f in workspace.changed()}

        def read(folder: str) -> Iterator[tuple[str, dict[str, Any]]]:
            paths = set(store.definition_files(root / folder, project_root=root))
            paths |= {p for p in unsaved if p.is_relative_to(root / folder)}
            for path in sorted(paths):
                content = _content(workspace, unsaved, path)
                if content is not None:
                    yield path.stem, content

        self.fixtures = dict(read("fixtures"))
        self.parts = dict(read("parts"))
        self.steps = [
            (file, content)
            for folder in ("sequences", "profiles", "tests")
            for file, content in read(folder)
        ]
        project = _content(workspace, unsaved, root / "testerkit.yaml")
        if project is not None:
            self.steps.append(("testerkit.yaml", project))

    def wires(self, part_id: str, pin: str, net: Any) -> list[Use]:
        """The fixture connections on ``pin`` of this part."""
        found = []
        for fixture, content in self.fixtures.items():
            listed = content.get("parts")
            if isinstance(listed, list) and part_id not in listed:
                continue
            maps = [content.get("connections")]
            maps += [as_map(site).get("connections") for site in as_list(content.get("sites"))]
            for connections in maps:
                for name, wire in as_map(connections).items():
                    wire = as_map(wire)
                    if wire.get("uut_pin") == pin or (net and wire.get("net") == net):
                        found.append(Use(file=fixture, name=name))
        return found

    def spec_steps(self, spec: str) -> list[Use]:
        """Where a step, profile or sidecar file names the spec."""
        found: list[Use] = []

        def walk(file: str, node: Any, where: str) -> None:
            if isinstance(node, dict):
                where = str(node.get("name") or where)
                if node.get("characteristic") == spec or spec in as_list(
                    node.get("characteristics")
                ):
                    found.append(Use(file=file, name=where))
                for key, value in node.items():
                    step = str(key) if isinstance(value, dict) and "limits" in value else where
                    walk(file, value, step)
            elif isinstance(node, list):
                for item in node:
                    walk(file, item, where)

        for file, content in self.steps:
            walk(file, content, "")
        return list(dict.fromkeys(found))

    def spec_elsewhere(self, part_id: str, name: str) -> bool:
        """Whether a part has a spec of this name that does not come from ``part_id``."""
        for other in self.parts:
            current, seen = other, set()
            while current and current != part_id and current not in seen:
                seen.add(current)
                content = self.parts.get(current, {})
                specs = as_map(content.get("characteristics"))
                if name in specs:
                    if specs[name] is not None:
                        return True
                    break
                current = str(content.get("base") or "")
        return False

    def names_part(self, part_id: str) -> list[str]:
        """The files that name the part file: parts built on it and fixtures listing it."""
        found = [f"part {p}" for p, c in self.parts.items() if c.get("base") == part_id]
        return found + [
            f"fixture {name}"
            for name, content in self.fixtures.items()
            if part_id in as_list(content.get("parts"))
        ]

    def builders(self, part_id: str, mapping: str, name: str) -> list[str]:
        """Parts built on this one that state the entry themselves."""
        found = []
        for other, content in self.parts.items():
            base, seen = content.get("base"), {other}
            while isinstance(base, str) and base not in seen:
                if base == part_id:
                    stated = name in as_map(content.get(mapping))
                    specs = as_map(content.get("characteristics")).values()
                    if mapping == "pins":
                        groups = as_map(content.get("signal_groups")).values()
                        signals = [s for g in groups for s in as_list(as_map(g).get("signals"))]
                        stated = stated or any(name in _pins_of(as_map(s)) for s in specs)
                        stated = stated or any(as_map(s).get("pin") == name for s in signals)
                    elif mapping == "signal_groups":
                        stated = stated or any(as_map(s).get("signal_group") == name for s in specs)
                    if stated:
                        found.append(other)
                    break
                seen.add(base)
                base = self.parts.get(base, {}).get("base")
        return found


def _pins_of(spec: dict[str, Any]) -> set[str]:
    """The pins a spec names, a range such as ``G[0:1]`` written out."""
    listed = spec.get("pins")
    items = listed if isinstance(listed, list) else [listed]
    found = {str(spec["pin"])} if spec.get("pin") else set()
    for item in items:
        if not isinstance(item, str) or not item:
            continue
        try:
            found.update(expand_range(item))
        except ValueError:
            found.add(item)
    return found


def _content(workspace: Workspace, unsaved: dict[Path, Any], path: Path) -> dict[str, Any] | None:
    if path in unsaved:
        changed = unsaved[path]
        if changed.change == "deleted":
            return None
        return workspace.content(changed.kind, changed.id)
    try:
        data = store.read_definition_bytes(path)
        if data is None:
            return None
        return store.parse_definition_text(store.definition_text(data, path), path)
    except (ConfigError, OSError):
        return None  # a broken file is reported by the problem list


def entry_lines(text: str, mapping: str, name: str) -> range:
    """The lines (from 0) a file's text spends on one entry of one of its maps."""
    lines = text.splitlines()
    inside = False
    entries = 0  # how far the map's own entries are indented
    for number_, line in enumerate(lines):
        if re.match(rf"{mapping}\s*:", line):
            inside, entries = True, 0
            continue
        if inside and line.strip() and not line.lstrip().startswith("#") and not entries:
            entries = len(line) - len(line.lstrip())
        found = re.match(rf"(\s+)[\"']?{re.escape(name)}[\"']?\s*:", line) if inside else None
        if found and len(found[1]) == entries:
            depth = len(found[1])
            end = number_ + 1
            while end < len(lines):
                stripped = lines[end].lstrip()
                if stripped and len(lines[end]) - len(stripped) <= depth:
                    break
                end += 1
            return range(number_, end)
        if inside and line and not line[0].isspace() and not line.startswith("#"):
            inside = False
    return range(0)


# -- changing ----------------------------------------------------------------


def clean_name(text: str) -> str:
    """The text as a name a file and a test can use."""
    name = re.sub(r"[^A-Za-z0-9_]+", "_", text.strip()).strip("_")
    return f"_{name}" if name[:1].isdigit() else name


def fresh(taken: Any, stem: str) -> str:
    name, number = stem, 2
    while name in taken:
        name, number = f"{stem}_{number}", number + 1
    return name


def parse_tolerance(text: str) -> dict[str, float] | None:
    """ "0.06", "2%", "1% + 0.01" as an accuracy; empty is none."""
    if not text.strip():
        return None
    if "," in text:
        number(text)  # says why a comma is not read
    found: dict[str, float] = {}
    for term in text.replace("±", "").split("+"):
        match = re.fullmatch(r"\s*([\d.eE-]+)\s*(% of range|%)?\s*", term)
        try:
            size = float(match[1]) if match else 0.0
        except ValueError:
            size = 0.0
        if not match or not size > 0:
            raise Refused(
                "A tolerance is a number above 0 like 0.06, a percentage like 2%, "
                "or both: 1% + 0.01."
            )
        key = {"%": "pct_reading", "% of range": "pct_range", None: "absolute"}[match[2]]
        found[key] = size
    return found


def number(text: str) -> float | None:
    """A typed number; empty is ``None``."""
    if not text.strip():
        return None
    if "," in text:
        raise Refused(
            f"“{text.strip()}” has a comma. Write a decimal point as a point, and a large "
            "number without a separator."
        )
    try:
        value = float(text.strip())
    except ValueError:
        value = float("nan")
    if value - value != 0:
        raise Refused(f"“{text}” is not a number.")
    return int(value) if re.fullmatch(r"\s*-?\d+\s*", text) else value


_NUMBER_LIKE = re.compile(r"[+\-−]?\.?\d[\d.,]*([eE][+\-]?\d+)?")
_HEADER_WORDS = re.compile(
    r"\b(min|typ|max|nom|low|mid|middle|high|unit|parameter|symbol|value)", re.IGNORECASE
)
_EMPTY_CELLS = ("", "-", "–", "—")


def _take(band: dict[str, Any], cells: list[str]) -> None:
    """Put one pasted line into a condition row; refuse what a row cannot hold whole."""
    if len(cells) < 2:
        raise Refused("needs low, middle, high in columns")
    values: list[float | None] = []
    for cell in cells:
        try:
            values.append(None if cell in _EMPTY_CELLS else number(cell))
        except Refused:
            why = "has a comma" if "," in cell else "is not a number"
            raise Refused(f"“{cell}” {why}") from None
    low, middle, high = values[:3] if len(values) > 2 else (values[0], None, values[1])
    if low is not None and high is not None:
        if low >= high:
            raise Refused("low is not below high")
        mid = (low + high) / 2
        if middle is not None and abs(middle - mid) > 1e-6 * abs(high - low):
            raise Refused(
                f"not even around its middle ({plain(low)}, {plain(middle)}, {plain(high)}), "
                "and a part stores one tolerance"
            )
        band["value"] = _round(mid if middle is None else middle)
        band["accuracy"] = {"absolute": _round((high - low) / 2)}
    elif low is not None or high is not None:
        end = "minimum" if low is not None else "maximum"
        raise Refused(f"only a {end}; a part stores a middle and one tolerance")
    elif middle is not None:
        band["value"] = middle
        band.pop("accuracy", None)
    else:
        raise Refused("no numbers")


class Editor:
    """The changes to one part, each as one undo step through the workspace."""

    def __init__(self, part: Part) -> None:
        self.part = part
        self.said = ""  # what the last change did

    def _set(self, path: tuple[str | int, ...], value: Any) -> SetValue:
        return SetValue(kind="part", id=self.part.id, path=path, value=value)

    def _remove(self, path: tuple[str | int, ...]) -> RemoveValue:
        return RemoveValue(kind="part", id=self.part.id, path=path)

    def commit(self, label: str, edits: list[Edit]) -> None:
        """Make one change; what it did is said only when it changed something."""
        ws, part = self.part.ws, self.part.id
        before = ws.text("part", part)
        if ws.change(label, edits):
            lost = Counter(store.definition_comments(before))
            lost -= Counter(store.definition_comments(ws.text("part", part)))
            self.said = label + _lost(list(lost.elements()))

    def entry(self, mapping: str, name: str) -> dict[str, Any]:
        """A copy of the entry, to change: an inherited one is copied up whole."""
        own = as_map(self.part.own.get(mapping)).get(name)
        return copy.deepcopy(own or self.part.entries(mapping).get(name, {}))

    def put(self, mapping: str, entries: dict[str, Any]) -> list[Edit]:
        """The edits that give these entries: of one the file states, only what differs, so
        the comments beside everything else stay."""
        own = self.part.own.get(mapping)
        if not isinstance(own, dict):
            return [self._set((mapping,), entries)]
        edits: list[Edit] = []
        for name, entry in entries.items():
            was = own.get(name)
            if isinstance(was, dict) and isinstance(entry, dict):
                edits += self._differences((mapping, name), was, entry)
            else:
                edits.append(self._set((mapping, name), entry))
        return edits

    def _differences(
        self, path: tuple[str | int, ...], was: dict[str, Any], now: dict[str, Any]
    ) -> list[Edit]:
        """One edit for each thing that differs; condition rows are changed one by one."""
        edits: list[Edit] = [self._remove((*path, key)) for key in was if key not in now]
        for key, value in now.items():
            old = was.get(key)
            if key in was and old == value:
                continue
            if key == "accuracy" and isinstance(old, dict) and isinstance(value, dict):
                # the new terms first: a tolerance that is never empty keeps its comments
                edits += [
                    self._set((*path, key, term), size)
                    for term, size in value.items()
                    if old.get(term) != size
                ]
                edits += [self._remove((*path, key, term)) for term in old if term not in value]
                continue
            if key != "bands" or not isinstance(old, list) or len(value) < len(old):
                edits.append(self._set((*path, key), value))
                continue
            for index, row in enumerate(value):
                before = old[index] if index < len(old) else None
                if before == row:
                    continue
                if isinstance(before, dict) and row:
                    edits += self._differences((*path, key, index), before, row)
                else:
                    edits.append(self._set((*path, key, index), row))
        return edits

    def change_entry(
        self, label: str, mapping: str, name: str, change: Callable[[dict[str, Any]], None]
    ) -> None:
        entry = self.entry(mapping, name)
        change(entry)
        self.commit(label, self.put(mapping, {name: entry}))

    # -- fields of an entry or of the part

    def field(self, mapping: str, name: str, key: str, value: Any) -> None:
        def change(entry: dict[str, Any]) -> None:
            if value is None or value == "":
                entry.pop(key, None)
            else:
                entry[key] = value

        self.change_entry(f"{name}: {key.replace('_', ' ')} changed", mapping, name, change)

    def setting(self, key: str, value: str) -> None:
        label = f"{key.replace('_', ' ').capitalize()} changed"
        if value.strip():
            self.commit(label, [self._set((key,), value.strip())])
        elif key in self.part.own:
            self.commit(label, [self._remove((key,))])

    def build_on(self, base: str) -> None:
        was = str(self.part.own.get("base") or "")
        had = {m: set(self.part.entries(m)) for m in ("characteristics", "pins")}
        if base:
            self.commit(f"Builds on {base} now", [self._set(("base",), base)])
        elif was:
            self.commit("Stands alone now", [self._remove(("base",))])
        now = Part(self.part.ws, self.part.id)
        gone = [
            _count(len(had[m] - set(now.entries(m))), word)
            for m, word in (("characteristics", "spec"), ("pins", "pin"))
            if had[m] - set(now.entries(m))
        ]
        if gone and self.said:
            verb = "is" if len(gone) == 1 and gone[0].startswith("1 ") else "are"
            self.said += f". {' and '.join(gone)} from {was} {verb} gone"

    # -- specs

    def _band(self, spec: dict[str, Any], index: int) -> dict[str, Any]:
        rows = spec.get("bands")
        if not isinstance(rows, list) or not rows:
            rows = spec["bands"] = [{}]
        return rows[index]

    def value(self, name: str, index: int, column: str, text: str) -> str:
        """A cell of the spec table: ``low``, ``middle``, ``high`` or ``tolerance``.
        Returns what to say about it."""
        spec = self.entry("characteristics", name)
        band = self._band(spec, index)
        said = f"{name} changed"
        if column == "middle":
            if not text.strip():
                raise Refused(
                    "A spec needs a middle value. To remove the row, use its delete button."
                )
            band["value"] = number(text)
        elif column == "tolerance":
            accuracy = parse_tolerance(text)
            if accuracy is None:
                band.pop("accuracy", None)
                said = f"{name} has no tolerance now. The step that checks it says how it is judged"
            else:
                unit = as_map(band.get("accuracy")).get("unit")
                band["accuracy"] = accuracy | ({"unit": unit} if unit else {})
        else:
            said = self._end(name, band, spec, column, number(text), said)
        self.commit(said, self.put("characteristics", {name: spec}))
        return said

    def _end(
        self,
        name: str,
        band: dict[str, Any],
        spec: dict[str, Any],
        column: str,
        end: float | None,
        said: str,
    ) -> str:
        if end is None:
            band.pop("accuracy", None)
            return said
        middle = number_of(band.get("value"))
        if middle is None:
            raise Refused("Give the middle value first.")
        distance = middle - end if column == "low" else end - middle
        if distance <= 0:
            side = "Low must be below" if column == "low" else "High must be above"
            raise Refused(f"{side} the middle ({plain(middle)}).")
        band["accuracy"] = {"absolute": _round(distance)}
        low, high = window(band)
        return (
            f"{name} is {plain(low)} to {plain(high)}. "
            "A part stores a middle and one tolerance, so both ends moved"
        )

    def paste(self, name: str, index: int, text: str) -> str:
        """Rows of a datasheet (low, middle, high in columns), from the given row down.

        A blank line and a header line take no row. Every line that is not used is named.
        """
        shown = [(r.name, r.index) for r in self.part.spec_rows()]
        at = shown.index((name, index))
        changed: dict[str, Any] = {}
        done, left, bare, numbered = 0, [], [], False
        for line_number, line in enumerate(text.replace("\r", "").split("\n"), 1):
            if not line.strip():
                continue
            cells = [cell.strip() for cell in line.split("\t")]
            numbered_line = any(_NUMBER_LIKE.fullmatch(cell) for cell in cells)
            if not numbered and not numbered_line and _HEADER_WORDS.search(line):
                left.append(f"line {line_number}: a header")
                continue
            numbered = numbered or numbered_line
            if at >= len(shown):
                left.append(f"line {line_number}: no row is left for it")
                continue
            spec_name, band_index = shown[at]
            at += 1
            where = f"{spec_name} row {band_index + 1}" if band_index else spec_name
            spec = changed.get(spec_name) or self.entry("characteristics", spec_name)
            band = self._band(spec, band_index)
            had_tolerance = bool(band.get("accuracy"))
            try:
                _take(band, cells)
            except Refused as refused:
                left.append(f"{where} (line {line_number}): {refused}")
                continue
            if had_tolerance and not band.get("accuracy"):
                bare.append(where)
            changed[spec_name] = spec
            done += 1
        skipped = f"Left out {'; '.join(left)}" if left else ""
        if not done:
            raise Refused(f"Nothing pasted. {skipped or 'Copy columns low, middle, high'}.")
        said = f"Pasted {_count(done, 'row')}"
        if bare:
            said += f". No tolerance now: {', '.join(bare)}"
        said += f". {skipped}" if skipped else ""
        self.commit(said, self.put("characteristics", changed))
        if not self.said:
            self.said = f"{said}. Nothing differs from what was there"
        return self.said

    def add_spec(self) -> str:
        name = fresh(self.part.entries("characteristics"), "new_spec")
        spec = {"function": "dc_voltage", "direction": "output", "unit": "V", "bands": [{}]}
        self.commit("Added a spec", self.put("characteristics", {name: spec}))
        return name

    def add_row(self, name: str) -> int:
        """One more condition row; the first one's values, at a temperature of its own."""
        spec = self.entry("characteristics", name)
        rows = as_list(spec.get("bands"))
        before = _touching(rows)
        row = copy.deepcopy(as_map(rows[0])) if rows else {}
        row.pop("when", None)
        highs = [as_map(as_map(as_map(b).get("when")).get("temperature")).get("high") for b in rows]
        highs = [h for h in highs if isinstance(h, (int, float))]
        low, high = (max(highs), max(highs) + 20) if highs else (-40, 0)
        when = {"temperature": {"low": low, "high": high, "unit": "degC"}}
        spec["bands"] = [*rows, {"when": when, **row}]
        _keep_apart(spec["bands"], before)
        self.commit(
            f"Added a row to {name}. Say when it applies",
            self.put("characteristics", {name: spec}),
        )
        return len(spec["bands"]) - 1

    def delete_row(self, name: str, index: int) -> None:
        spec = self.entry("characteristics", name)
        rows = as_list(spec.get("bands"))
        before = _touching(rows)
        del rows[index]
        kept = copy.deepcopy(rows)  # as the file has them, the row gone
        _keep_apart(rows, before)
        label = f"Deleted a row of {name}"
        if name not in as_map(self.part.own.get("characteristics")):
            self.commit(label, self.put("characteristics", {name: spec}))
            return
        path = ("characteristics", name)
        edits: list[Edit] = [self._remove((*path, "bands", index))]
        edits += self._differences(path, {**spec, "bands": kept}, spec)
        self.commit(label, edits)

    def condition(self, name: str, index: int, key: str, column: str, value: str) -> None:
        """A field of one condition: its ``name`` (empty removes it), ``low`` or ``high``;
        with ``key`` empty, ``value`` is a condition to add."""

        def change(spec: dict[str, Any]) -> None:
            band = self._band(spec, index)
            rows = spec["bands"]
            before = _touching(rows)
            when = band.get("when")
            when = dict(when) if isinstance(when, dict) else {}
            if not key:
                unit = _CONDITION_UNITS.get(value)
                when[value] = {"unit": unit} if unit else {}
            elif column == "name":
                if value and value in when:
                    raise Refused(f"{name} already has {value} on this row.")
                when = {(value if k == key else k): v for k, v in when.items() if value or k != key}
            else:
                when[key] = _bounded(when[key], column, number(value))
            if when:
                band["when"] = when
            else:
                band.pop("when", None)
            _keep_apart(rows, before)

        self.change_entry(f"Conditions of {name} changed", "characteristics", name, change)

    # -- pins and buses

    def add_pin(self) -> str:
        name = fresh(self.part.entries("pins"), "NEW_PIN")
        self.commit("Added a pin", self.put("pins", {name: {"type": "signal"}}))
        return name

    def add_bus(self) -> str:
        name = fresh(self.part.entries("signal_groups"), "new_bus")
        self.commit("Added a bus", self.put("signal_groups", {name: {"protocol": "i2c"}}))
        return name

    def frequency(self, name: str, value: float | None) -> None:
        def change(group: dict[str, Any]) -> None:
            parameters = dict(as_map(group.get("parameters")))
            if value is None:
                parameters.pop("frequency", None)
            else:
                parameters["frequency"] = int(value) if value == int(value) else value
            if parameters:
                group["parameters"] = parameters
            else:
                group.pop("parameters", None)

        self.change_entry(f"{name}: frequency changed", "signal_groups", name, change)

    def signal(self, name: str, index: int, key: str, value: str) -> None:
        def change(group: dict[str, Any]) -> None:
            group["signals"][index][key] = value

        self.change_entry(f"{name} changed", "signal_groups", name, change)

    def add_signal(self, name: str) -> None:
        def change(group: dict[str, Any]) -> None:
            signals = list(as_list(group.get("signals")))
            used = {as_map(s).get("pin") for s in signals}
            pins = list(self.part.entries("pins"))
            if not pins:
                raise Refused("Add a pin first.")
            pin = next((p for p in pins if p not in used), pins[0])
            group["signals"] = [*signals, {"pin": pin, "role": "data"}]

        self.change_entry(f"Added a pin to {name}", "signal_groups", name, change)

    def remove_signal(self, name: str, index: int) -> None:
        def change(group: dict[str, Any]) -> None:
            del group["signals"][index]
            if not group["signals"]:
                del group["signals"]

        self.change_entry(f"Removed a pin from {name}", "signal_groups", name, change)

    # -- names, deleting, restoring

    def users(self, project: Project, mapping: str, name: str) -> list[str]:
        """What would be cut loose if the entry went or changed its name."""
        part = self.part
        found: list[str] = []
        if mapping == "pins":
            net = part.entries("pins").get(name, {}).get("net")
            found += [f"spec {spec}" for spec in part.specs_at(name)]
            found += [f"bus {bus}" for bus in part.buses_of(name)]
            found += [str(use) for use in project.wires(part.id, name, net)]
        elif mapping == "characteristics":
            # A step finds a spec by name in the part it runs on, so another part's will do.
            if not project.spec_elsewhere(part.id, name):
                found += [str(use) for use in project.spec_steps(name)]
        else:
            specs = part.entries("characteristics").items()
            found += [f"spec {n}" for n, s in specs if s.get("signal_group") == name]
        found += [f"part {other}" for other in project.builders(part.id, mapping, name)]
        return found

    def rename(self, project: Project, mapping: str, old: str, text: str) -> str:
        """Returns the new name."""
        new = clean_name(text)
        if not new:
            raise Refused("It needs a name.")
        if new == old:
            return old
        if new in self.part.entries(mapping):
            raise Refused(f"{new} is taken.")
        used = self.users(project, mapping, old)
        if used:
            them = "them" if len(used) > 1 else "that"
            raise Refused(
                f"{old} is used by {_some(used)}. Renaming it here would cut {them} loose."
            )
        base = self.part.own.get("base")
        if self.part.inherited(mapping, old):
            raise Refused(f"{old} comes from {base}. Rename it there.")
        if base and old in as_map(self.part.base_has.get(mapping)):
            raise Refused(f"{old} also exists in {base}. Rename it there.")
        if new in as_map(self.part.own.get(mapping)):
            raise Refused(f"{new} is taken.")
        edit = RenameKey(kind="part", id=self.part.id, path=(mapping, old), name=new)
        self.commit(f"Renamed to {new}", [edit])
        self._say_steps(project, mapping, old)
        return new

    def _say_steps(self, project: Project, mapping: str, name: str) -> None:
        steps = project.spec_steps(name) if mapping == "characteristics" else []
        if steps:
            self.said += f". Steps that name it: {', '.join(str(use) for use in steps)}"

    def rename_file(self, project: Project, text: str) -> str:
        """Give the part file another name; returns it. Other files are not changed."""
        old = self.part.id
        new = re.sub(r"[^A-Za-z0-9_-]+", "_", text.strip()).strip("_-")
        if not new:
            raise Refused("A file needs a name.")
        if new == old:
            return old
        used = project.names_part(old)
        if used:
            them = "them" if len(used) > 1 else "that"
            raise Refused(f"{old} is named by {_some(used)}. Renaming it here would break {them}.")
        try:
            self.part.ws.rename("part", old, new)
        except ConfigError as exc:
            raise Refused(f"{new} is taken.") from exc
        self.said = f"Renamed to {new}"
        return new

    def delete(self, project: Project, mapping: str, name: str) -> None:
        leaving = bool(self.part.own.get("base")) and name in as_map(
            self.part.base_has.get(mapping)
        )
        # An inherited spec left out here is still in the part it comes from.
        used = (
            [] if leaving and mapping == "characteristics" else self.users(project, mapping, name)
        )
        if used:
            raise Refused(f"{name} is used by {_some(used)}. Take it out there first.")
        if leaving:
            edits: list[Edit] = self.put(mapping, {name: None})
        elif list(as_map(self.part.own.get(mapping))) == [name]:
            edits = [self._remove((mapping,))]
        else:
            edits = [self._remove((mapping, name))]
        self.commit(f"Deleted {name}", edits)
        self._say_steps(project, mapping, name)

    def restore(self, mapping: str, name: str) -> None:
        """Take back a ``name: null``: the base's entry is inherited again."""
        only = list(as_map(self.part.own.get(mapping))) == [name]
        path = (mapping,) if only else (mapping, name)
        self.commit(f"{name} is no longer left out", [self._remove(path)])


def _lost(comments: list[str]) -> str:
    """What the note adds when a change takes comments with it."""
    if not comments:
        return ""
    shown = ", ".join(f"“{c}”" for c in comments[:2])
    more = f" and {len(comments) - 2} more" if len(comments) > 2 else ""
    if len(comments) == 1:
        return f". The comment {shown} is lost with it"
    return f". The comments {shown}{more} are lost with it"


def _count(number_: int, word: str) -> str:
    return f"{number_} {word}{'' if number_ == 1 else 's'}"


def _some(used: list[str]) -> str:
    more = f" and {len(used) - 2} more" if len(used) > 2 else ""
    return " and ".join(used[:2]) + more


def _bounded(spec: Any, column: str, end: float | None) -> dict[str, Any]:
    """A condition with one end of its range set."""
    found = dict(spec) if isinstance(spec, dict) else {}
    if "value" in found:
        point = found.pop("value")
        found = {"low": point, "high": point, **found}
    if end is None:
        found.pop(column, None)
    else:
        found[column] = end
    low, high = found.get("low"), found.get("high")
    if low is not None and high is not None and low > high:
        raise Refused(f"From ({plain(low)}) must not be above To ({plain(high)}).")
    return found


def _range(band: Any) -> tuple[str, dict[str, Any]] | None:
    """The one ranged condition of a row, when it has just one."""
    when = as_map(as_map(band).get("when"))
    if len(when) != 1:
        return None
    ((name, spec),) = when.items()
    return (name, spec) if isinstance(spec, dict) and "value" not in spec else None


_WITHOUT_TOP = {"GELE": "GELT", "GTLE": "GTLT"}
_WITH_TOP = {"GELT": "GELE", "GTLT": "GTLE"}


def _has_top(condition: dict[str, Any]) -> bool:
    return str(condition.get("comparator") or "GELE") in ("GELE", "GTLE", "LE")


def _has_bottom(condition: dict[str, Any]) -> bool:
    return str(condition.get("comparator") or "GELE") in ("GELE", "GELT", "GE")


def _touching(rows: list[Any]) -> dict[tuple[int, str], bool | None]:
    """The rows whose upper end is another row's lower end, and what happens there: true when
    both rows include that value, false when only the upper one does, else none."""
    found: dict[tuple[int, str], bool | None] = {}
    for row in rows:
        one = _range(row)
        if one is None or one[1].get("high") is None or one[1].get("low") is None:
            continue
        name, spec = one
        for other in rows:
            two = _range(other)
            if other is row or two is None or two[0] != name:
                continue
            if two[1].get("low") != spec["high"] or not spec["low"] < spec["high"]:
                continue
            if _has_bottom(two[1]):
                found[id(row), name] = _has_top(spec)
            else:
                found.setdefault((id(row), name), None)
    return found


def _keep_apart(rows: list[Any], before: dict[tuple[int, str], bool | None]) -> None:
    """Two rows that came to share a value: the lower one gives up its upper end. Where they
    stop touching, a lower row that had given it up takes it back. Nothing else changes."""
    after = _touching(rows)
    for row in rows:
        for key, spec in as_map(as_map(row).get("when")).items():
            was, now = before.get((id(row), key)), after.get((id(row), key))
            if now is True:
                comparator = str(spec.get("comparator") or "GELE")
                spec["comparator"] = _WITHOUT_TOP.get(comparator, comparator)
            elif was is False and (id(row), key) not in after:
                comparator = _WITH_TOP.get(str(spec.get("comparator")), "")
                if comparator == "GELE":
                    del spec["comparator"]
                elif comparator:
                    spec["comparator"] = comparator
