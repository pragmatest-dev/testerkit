"""What the part editor shows and what each of its actions changes. No UI code here.

A part being edited may not load (a spec still without its pin), so this works on what the
files state. Whether the result is a part is for the loader and ``validate`` to say.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from testerkit.config_errors import ConfigError
from testerkit.editing import Edit, RenameKey, Workspace
from testerkit.execution.limits import tolerance_window
from testerkit.models.capability import AccuracySpec, SpecBand, check_band_list, select_band
from testerkit.models.names_and_units import converted, project_names_and_units, resolve_unit
from testerkit.ui.editor.changes import FileEditor
from testerkit.ui.editor.project import file_content, folder_contents
from testerkit.ui.editor.values import (
    Refused,
    as_list,
    as_map,
    count_text,
    fitted_name,
    number,
    plain,
    some,
    unit_text,
)
from testerkit.ui.pages.parts.readings import Reading

MAPS = ("pins", "signal_groups", "characteristics")

# the unit a new condition of a well-known name starts with
_CONDITION_UNITS = {"temperature": "degC", "load": "A", "vin": "V", "i_limit": "A", "v_bus": "V"}


class SpecRow(BaseModel):
    """One row of the spec table: one condition row of one spec."""

    model_config = ConfigDict(frozen=True)

    name: str
    index: int
    pin: str
    when: str
    conditional: bool
    low: float | None
    nominal: float | str | None
    typical: float | str | None
    """The row's note from the datasheet; the editor keeps it and has no field for it."""
    high: float | None
    tolerance: str
    unit: str
    inherited: bool
    first_low: float | None
    first_high: float | None
    foreign: str = ""
    """Why the row's numbers are in another unit than the spec's and cannot be changed."""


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


def bands(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """The spec's condition rows; a spec without any shows one empty row."""
    return [as_map(band) for band in as_list(spec.get("bands"))] or [{}]


def _round(number: float) -> float:
    return float(f"{number:.12g}")


def number_of(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and value is not True else None


def row_unit(band: dict[str, Any], unit: str) -> str:
    """The unit that the page shows the row's numbers in, the one a run states its limit in:
    the spec's ``unit``, else the row's own, else its tolerance's."""
    return str(unit or band.get("unit") or as_map(band.get("accuracy")).get("unit") or "")


def _file_units(band: dict[str, Any], unit: str) -> tuple[str, str]:
    """The units the file states the row's values and its fixed tolerance in."""
    values = str(band.get("unit") or row_unit(band, unit))
    return values, str(as_map(band.get("accuracy")).get("unit") or values)


def foreign(band: dict[str, Any], unit: str) -> str:
    """Why the row's numbers cannot be shown in its unit; empty when they can."""
    shown = row_unit(band, unit)
    values, fixed = _file_units(band, unit)
    stated = [("The row", values)]
    if as_map(band.get("accuracy")).get("absolute") is not None:
        stated.append(("The row's tolerance", fixed))
    for what, other in stated:
        try:
            _in_unit(1, other, shown)
        except ConfigError:
            return (
                f"{what} is in {unit_text(other)}, which does not convert to "
                f"{unit_text(shown)}. Correct the unit."
            )
    return ""


def _in_unit(value: Any, unit: str, other: str) -> Any:
    """A number of ``unit`` as one of ``other``, converted as a run does it; anything else, and
    a number where a side has no unit, as it is."""
    if unit == other or not unit or not other or number_of(value) is None:
        return value
    found = converted(value, unit, other, project_names_and_units())
    return int(found) if found.is_integer() else found


def as_shown(band: dict[str, Any], unit: str) -> dict[str, Any]:
    """The row with every number in the unit the page shows, and no unit of its own. For a
    row without a :func:`foreign` unit."""
    shown = row_unit(band, unit)
    values, fixed = _file_units(band, unit)
    found = {key: value for key, value in band.items() if key != "unit"}
    for key in _ROW_VALUES:
        if key in found:
            found[key] = _in_unit(found[key], values, shown)
    if isinstance(accuracy := found.get("accuracy"), dict):
        accuracy = {key: value for key, value in accuracy.items() if key != "unit"}
        if "absolute" in accuracy:
            accuracy["absolute"] = _in_unit(accuracy["absolute"], fixed, shown)
        found["accuracy"] = accuracy
    return found


def _write_back(band: dict[str, Any], was: dict[str, Any], now: dict[str, Any], unit: str) -> None:
    """Put what changed between two :func:`as_shown` rows into the file's row, in its units;
    what did not change stays as the file has it."""
    shown = row_unit(band, unit)
    values, fixed = _file_units(band, unit)
    for key in _ROW_VALUES:
        if key not in now:
            band.pop(key, None)
        elif key not in was or now[key] != was[key]:
            band[key] = _in_unit(now[key], shown, values)
    accuracy = now.get("accuracy")
    if "accuracy" not in now:
        band.pop("accuracy", None)
    elif accuracy != was.get("accuracy"):
        own = as_map(band.get("accuracy")).get("unit")
        if isinstance(accuracy, dict):
            accuracy = dict(accuracy)
            if "absolute" in accuracy:
                accuracy["absolute"] = _in_unit(accuracy["absolute"], shown, fixed)
            if own:
                accuracy["unit"] = own
        band["accuracy"] = accuracy
    if shown and not row_unit(band, unit):  # only the tolerance that went stated it
        band["unit"] = shown


def window(band: dict[str, Any], unit: str = "") -> tuple[float | None, float | None]:
    """Low and high as a run judges them, in the spec's ``unit``: the row's own, else the
    nominal value with its tolerance; none without either, or with a unit that does not
    convert."""
    if foreign(band, unit):
        return None, None
    found = as_shown(band, unit)
    if found.get("low") is not None or found.get("high") is not None:
        return number_of(found.get("low")), number_of(found.get("high"))
    value = number_of(found.get("nominal"))
    accuracy = found.get("accuracy")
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
            pin = spec.get("pin") or spec.get("net") or spec.get("signal_group") or ""
            if not pin and spec.get("pins"):
                pin = plain(spec["pins"]) if isinstance(spec["pins"], str) else "pins"
            for index, band in enumerate(found):
                why = foreign(band, unit)
                if why:  # the file's numbers, in the row's own unit
                    said, shown = _file_units(band, unit)[0], band
                    low, high = number_of(band.get("low")), number_of(band.get("high"))
                    accuracy = as_map(band.get("accuracy"))
                    tolerance = tolerance_text(accuracy)
                    if accuracy.get("absolute") is not None:
                        tolerance += f" {unit_text(accuracy.get('unit') or said)}"
                else:
                    said, shown = row_unit(band, unit), as_shown(band, unit)
                    low, high = window(band, unit)
                    tolerance = tolerance_text(shown.get("accuracy"))
                first_low, first_high = window(found[0], said)
                value = shown.get("nominal")
                rows.append(
                    SpecRow(
                        name=name,
                        index=index,
                        pin=str(pin),
                        when=when_text(band.get("when")),
                        conditional=bool(found[0].get("when")),
                        low=low,
                        nominal=value if isinstance(value, str) else number_of(value),
                        typical=shown.get("typical"),
                        high=high,
                        tolerance=tolerance,
                        unit=said,
                        foreign=why,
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
        self.fixtures = folder_contents(workspace, "fixtures")
        self.parts = folder_contents(workspace, "parts")
        self.steps = [
            (file, content)
            for folder in ("sequences", "profiles", "tests")
            for file, content in folder_contents(workspace, folder).items()
        ]
        project = file_content(workspace, workspace.root / "testerkit.yaml")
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
    """The pins a spec names."""
    listed = spec.get("pins")
    items = listed if isinstance(listed, list) else [listed]
    found = {str(spec["pin"])} if spec.get("pin") else set()
    return found | {item for item in items if isinstance(item, str) and item}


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
        found[key] = int(size) if match[1].isdigit() else size
    return found


_NUMBER_LIKE = re.compile(r"[+\-−]?\.?\d[\d.,]*([eE][+\-]?\d+)?")
_HEADER_WORDS = re.compile(
    r"\b(min|typ|max|nom|low|mid|middle|high|unit|parameter|symbol|value|tol|accuracy)",
    re.IGNORECASE,
)
# A heading of a column that changes the limits and that paste cannot take.
_UNTAKEN_WORDS = re.compile(r"\b(tol|accuracy|acc\b)|±|\+/-", re.IGNORECASE)
_EMPTY_CELLS = ("", "-", "–", "—")
# What a heading may say beside its column word and its unit: a number (of a condition or a
# note, as in "(25 °C)") and these words.
_HEADING_NUMBER = re.compile(r"[-+−]?\d[\d.]*(\s*(°\s*[CF]|deg[CF])\b)?")
_HEADING_APART = re.compile(r"[\s,;:()\[\]/|=@*†‡¹²³]+")
_HEADING_APART_UNIT = re.compile(r"[\s,;:()\[\]|=@*†‡¹²³]+")  # the same, without the slash
_HEADING_FILLER = re.compile(
    r"(min(imum)?|max(imum)?|typ(ical)?|nom(inal)?|mid(dle)?|low(er)?|high(er)?|"
    r"value|limit|note|at|ta|tj)?\.?",
    re.IGNORECASE,
)
_IN_BRACKETS = re.compile(r"[(\[]([^()\[\]]*)[)\]]")


_TWO_LIMITS = (
    "A row is judged by its low and high, or by its nominal value with a tolerance, not both."
)


_ROW_VALUES = ("low", "nominal", "high", "typical")
_NEEDS_VALUE = "A row needs a low, nominal or high value. To remove it, use its delete button."
_NEEDS_NOMINAL = "A tolerance needs a nominal value. Clear the tolerance first."
# A datasheet's column heading, by the value it goes to.
_COLUMN_WORDS = (
    ("low", re.compile(r"\b(min|low)", re.IGNORECASE)),
    ("typical", re.compile(r"\btyp", re.IGNORECASE)),
    ("nominal", re.compile(r"\b(nom|mid)", re.IGNORECASE)),
    ("high", re.compile(r"\b(max|high)", re.IGNORECASE)),
    ("unit", re.compile(r"\bunit", re.IGNORECASE)),
)


def _columns(cells: list[str]) -> dict[str, int]:
    """Where each value stands, by the headings of a pasted header line."""
    found: dict[str, int] = {}
    for index, cell in enumerate(cells):
        for key, words in _COLUMN_WORDS:
            if words.search(cell):
                if key in found:
                    raise Refused(
                        f"Nothing pasted. There are two columns for {key}, "
                        f"“{cells[found[key]]}” and “{cell}”. Copy only one of them."
                    )
                found[key] = index
                break
    return found


def _words(text: str) -> list[str]:
    """What a heading says that is no number, column word or note."""
    parts: list[str] = []
    for token in _HEADING_APART_UNIT.split(_HEADING_NUMBER.sub(" ", text)):
        # A unit with a slash, such as ``%/V``, is one word.
        whole = "/" in token and _is_unit(token)
        parts += [token] if whole else _HEADING_APART.split(token)
    return [part for part in parts if not _HEADING_FILLER.fullmatch(part)]


def _heading_units(cells: list[str], columns: dict[str, int], unit: str) -> list[str]:
    """What the headings say that could be another unit than the spec's. Beside the column
    word of a value, anything; in another heading, a unit in brackets."""
    own = {unit, unit_text(unit)}
    values = {at for key, at in columns.items() if key != "unit"}
    found: list[str] = []
    for at, cell in enumerate(cells):
        if at in values:
            found += _words(cell)
        else:
            for inside in _IN_BRACKETS.findall(cell):
                found += [word for word in _words(inside) if _is_unit(word)]
    return [word for word in found if word not in own]


def _is_unit(word: str) -> bool:
    try:
        resolve_unit(word, project_names_and_units())
    except ConfigError:
        return False
    return True


def _outside(band: dict[str, Any]) -> str | None:
    """Why the row's nominal value cannot stand beside its ends, if it cannot."""
    nominal, low, high = (number_of(band.get(k)) for k in ("nominal", "low", "high"))
    if nominal is None:
        return None
    if low is not None and nominal < low:
        return f"The nominal value ({plain(nominal)}) is below low ({plain(low)})."
    if high is not None and nominal > high:
        return f"The nominal value ({plain(nominal)}) is above high ({plain(high)})."
    return None


def _check_unit(cell: str, unit: str) -> None:
    """Refuse a pasted unit other than the spec's own; nothing is converted."""
    if cell not in _EMPTY_CELLS and cell not in (unit, unit_text(unit)):
        own = f"the spec's unit is {unit_text(unit)}" if unit else "the spec has no unit"
        raise Refused(f"its unit is “{cell}” and {own}")


def _check_extra(extra: list[str], unit: str, columns: str) -> None:
    """Cells past the last column are taken only as the spec's own unit, so none is dropped."""
    extra = [cell for cell in extra if cell]
    if not extra:
        return
    if len(extra) > 1 or _NUMBER_LIKE.fullmatch(extra[0]):
        raise Refused(f"has more cells than {columns}")
    _check_unit(extra[0], unit)


def _take(
    band: dict[str, Any], cells: list[str], columns: dict[str, int], unit: str, headings: int
) -> None:
    """Put one pasted line into a condition row; refuse what a row cannot hold whole.

    ``columns`` is what the header said, ``headings`` how many cells it had; without one the
    columns are low, nominal, high. ``unit`` is the spec's.
    """
    if len(cells) < 2:
        raise Refused("needs low, nominal, high in columns")
    if columns:
        _check_extra(cells[headings:], unit, "the header")
        if "unit" in columns:
            at = columns["unit"]
            _check_unit(cells[at] if at < len(cells) else "", unit)
    else:
        _check_extra(cells[3:], unit, "low, nominal, high")
    if columns:
        wanted = {
            key: cells[at] if at < len(cells) else ""
            for key, at in columns.items()
            if key != "unit"
        }
    elif len(cells) > 2:
        wanted = dict(zip(("low", "nominal", "high"), cells, strict=False))
    else:
        wanted = {"low": cells[0], "nominal": "", "high": cells[1]}
    values: dict[str, float | None] = {}
    for key, cell in wanted.items():
        try:
            values[key] = None if cell in _EMPTY_CELLS else number(cell)
        except Refused:
            why = "has a comma" if "," in cell else "is not a number"
            raise Refused(f"“{cell}” {why}") from None
    if all(value is None for value in values.values()):
        raise Refused("no numbers")
    new = {key: value for key, value in {**band, **values}.items() if value is not None}
    low, high = number_of(new.get("low")), number_of(new.get("high"))
    if low is not None and high is not None and low > high:
        raise Refused("low is above high")
    if values.get("low") is not None or values.get("high") is not None:
        new.pop("accuracy", None)  # the pasted ends are the limit; a row holds one of the two
    elif new.get("accuracy") and (low is not None or high is not None):
        raise Refused(_TWO_LIMITS)
    if new.get("accuracy") and number_of(new.get("nominal")) is None:
        raise Refused(_NEEDS_NOMINAL)
    if why := _outside(new):
        raise Refused(why)
    for key in (*values, "accuracy"):
        if key in new:
            band[key] = new[key]
        else:
            band.pop(key, None)


class Editor(FileEditor):
    """The changes to one part, each as one undo step through the workspace."""

    by_term = ("accuracy",)
    by_row = ("bands",)

    def __init__(self, part: Part) -> None:
        super().__init__(part.ws, "part", part.id)
        self.part = part

    def entries(self, mapping: str) -> dict[str, Any]:
        return self.part.entries(mapping)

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
            count_text(len(had[m] - set(now.entries(m))), word)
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
        """A cell of the spec table: ``low``, ``nominal``, ``high`` or ``tolerance``.
        Returns what to say about it."""
        spec = self.entry("characteristics", name)
        row = self._band(spec, index)
        unit = str(spec.get("unit") or "")
        if why := foreign(row, unit):
            raise Refused(why)
        was = as_shown(row, unit)
        band = copy.deepcopy(was)
        said = f"{name} changed"
        if column == "nominal":
            if text.strip():
                value = number(text)
                if why := _outside({**band, "nominal": value}):
                    raise Refused(why)
                band["nominal"] = value
            elif band.get("accuracy"):
                raise Refused(_NEEDS_NOMINAL)
            elif not any(band.get(k) is not None for k in _ROW_VALUES if k != "nominal"):
                raise Refused(_NEEDS_VALUE)
            else:
                band.pop("nominal", None)
        elif column == "tolerance":
            accuracy = parse_tolerance(text)
            if accuracy is None:
                band.pop("accuracy", None)
                said = f"{name} has no tolerance now"
            else:
                if band.get("low") is not None or band.get("high") is not None:
                    raise Refused(_TWO_LIMITS)
                band["accuracy"] = accuracy
        else:
            self._end(band, column, text)
        _write_back(row, was, band, unit)
        self.commit(said, self.put("characteristics", {name: spec}))
        return said

    def _end(self, band: dict[str, Any], column: str, text: str) -> None:
        """A typed ``low`` or ``high``, as the row's own end of the limit."""
        if not text.strip():
            if not any(band.get(k) is not None for k in _ROW_VALUES if k != column):
                raise Refused(_NEEDS_VALUE)
            band.pop(column, None)
            return
        if band.get("accuracy"):
            raise Refused(f"{_TWO_LIMITS} Clear the tolerance first.")
        end = number(text)
        low = end if column == "low" else number_of(band.get("low"))
        high = end if column == "high" else number_of(band.get("high"))
        if low is not None and high is not None and low > high:
            raise Refused(f"Low ({plain(low)}) is above high ({plain(high)}).")
        if why := _outside({**band, column: end}):
            raise Refused(why)
        band[column] = end

    def paste(self, name: str, index: int, text: str) -> str:
        """Rows of a datasheet, from the given row down. A header line says which column is
        which; without one the columns are low, nominal, high.

        A blank line and a header line take no row. Every line that is not used is named, and
        so is every row that loses an end or its tolerance, or no longer judges.
        """
        shown = [(r.name, r.index) for r in self.part.spec_rows()]
        at = shown.index((name, index))
        changed: dict[str, Any] = {}
        done, left, numbered, middle = 0, [], False, False
        columns: dict[str, int] = {}
        headings = 0
        header: list[str] = []
        endless, bare, idle = [], [], []
        for line_number, line in enumerate(text.replace("\r", "").split("\n"), 1):
            if not line.strip():
                continue
            cells = [cell.strip() for cell in line.split("\t")]
            numbered_line = any(_NUMBER_LIKE.fullmatch(cell) for cell in cells)
            if not numbered and not numbered_line and _HEADER_WORDS.search(line):
                if len(cells) > 1:
                    if untaken := next((c for c in cells if _UNTAKEN_WORDS.search(c)), None):
                        raise Refused(
                            f"Nothing pasted. The column “{untaken}” changes the limits and "
                            "paste cannot take it. Copy the columns without it."
                        )
                    if found := _columns(cells):
                        columns, headings = found, len(cells)
                        header = cells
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
            row = self._band(spec, band_index)
            before = dict(row)
            spec_unit = str(spec.get("unit") or "")
            unit = row_unit(row, spec_unit)
            try:
                if why := foreign(row, spec_unit):
                    raise Refused(why)
                for named in _heading_units(header, columns, unit):
                    _check_unit(named, unit)
                was = as_shown(row, spec_unit)
                band = copy.deepcopy(was)
                _take(band, cells, columns, unit, headings)
                _write_back(row, was, band, spec_unit)
            except Refused as refused:
                left.append(f"{where} (line {line_number}): {refused}")
                continue
            if any(k in before and k not in row for k in ("low", "high")):
                endless.append(where)
            if before.get("accuracy") and not row.get("accuracy"):
                bare.append(where)
            if window(before, spec_unit) != (None, None) and window(row, spec_unit) == (None, None):
                idle.append(where)
            middle |= not columns and len(cells) > 2 and cells[1] not in _EMPTY_CELLS
            changed[spec_name] = spec
            done += 1
        skipped = f"Left out {'; '.join(left)}" if left else ""
        if not done:
            raise Refused(f"Nothing pasted. {skipped or 'Copy columns low, nominal, high'}.")
        said = f"Pasted {count_text(done, 'row')}"
        if middle:
            said += ". No header, so the middle column was taken as nominal"
        for note, rows in (
            ("Low or high removed", endless),
            ("No tolerance now", bare),
            ("Now judges nothing", idle),
        ):
            if rows:
                said += f". {note}: {', '.join(rows)}"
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
        new = fitted_name(text)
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
                f"{old} is used by {some(used)}. Renaming it here would cut {them} loose."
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

    def delete(self, project: Project, mapping: str, name: str) -> None:
        leaving = bool(self.part.own.get("base")) and name in as_map(
            self.part.base_has.get(mapping)
        )
        # An inherited spec left out here is still in the part it comes from.
        used = (
            [] if leaving and mapping == "characteristics" else self.users(project, mapping, name)
        )
        if used:
            raise Refused(f"{name} is used by {some(used)}. Take it out there first.")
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
