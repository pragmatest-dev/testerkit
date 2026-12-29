"""The limits of the sequence editor: what each measurement of a step is judged by, and what
typing in it writes. No UI code here.
"""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from testerkit.analysis.measured_names import (
    CodeName,
    CodeNames,
    measured_names,
    names_in_code,
)
from testerkit.config_errors import ConfigError
from testerkit.editing import Edit, RenameKey
from testerkit.execution.limits import part_unit
from testerkit.execution.sequence import CodeLayers
from testerkit.execution.sidecar import resolve_limit_config
from testerkit.models.enums import Comparator
from testerkit.models.names_and_units import project_names_and_units, resolve_unit
from testerkit.models.sequence import SequenceLimit
from testerkit.models.test_config import Limit, MeasurementLimitConfig, ParamRef
from testerkit.parts.context import PartContext
from testerkit.ui.editor.changes import FileEditor, in_view
from testerkit.ui.editor.values import (
    Refused,
    as_list,
    as_map,
    count_text,
    number,
    plain,
    unit_text,
)

if TYPE_CHECKING:
    from testerkit.ui.pages.sequences.editor_data import Sequence

NO_LIMIT = "No limit. Recorded, not judged; a phase that requires limits stops here."
UNJUDGED = "recorded, not judged"  # written ``null``, or only what ``measure`` records
IN_TEST = "in the test"
UNREAD = "The test sets limits which cannot be read without running it."
FORMS = {"part": "From the part", "range": "Low, high", "nom": "Nominal ±", "none": "Only record"}
# who states a limit, weakest first
# "call": a limit the test hands to ``verify``, which stands for the marker of the same name
_LAYERS = {"test": "test code", "call": "test code", "sequence": "whole sequence", "": "this step"}
_SOURCE_SAID = {"test": "in the test", "sequence": "whole sequence"}
_DIRECT = {"low", "high", "unit", "spec_ref", "characteristic", "comparator"}
# what a part spec's limit is tightened or widened by, shown beside it as text
_OVERRIDES = ("tolerance_pct", "tolerance_abs", "guardband_pct", "guardband_abs")

Source = Literal["", "part", "test", "sequence", "profile"]


class Unwritten(BaseModel):
    """What the Limits tab holds that the file cannot yet: a measurement added without a
    limit, a form picked before its numbers, and half of a nominal with a tolerance."""

    names: dict[str, list[str]] = {}
    forms: dict[tuple[str, str], str] = {}
    nominals: dict[tuple[str, str], dict[str, float]] = {}
    unitless: dict[tuple[str, str], tuple[str, dict[str, Any]]] = {}
    """A rewritten entry that waits for its unit, with the characteristic it came from."""
    units: dict[tuple[str, str], str] = {}
    """A unit chosen before the numbers it is for."""

    def drop(self, step: str, name: str) -> None:
        self.unitless.pop((step, name), None)
        self.units.pop((step, name), None)
        self.forms.pop((step, name), None)
        self.nominals.pop((step, name), None)
        if name in self.names.get(step, []):
            self.names[step].remove(name)


class Measure(BaseModel):
    """One measurement of a step and the limit it is judged by."""

    model_config = ConfigDict(frozen=True)

    name: str
    low: str = ""
    high: str = ""
    unit: str = ""
    """The unit as it is read, such as ``°C``."""
    raw_unit: str = ""
    text: str = ""
    """What is shown in place of the numbers, such as ``from the part``."""
    source: Source = ""
    line: str = ""
    """The whole of it in words."""
    by_part: list[str] = []
    """One line per part, when the parts give different numbers."""
    typed: bool = False
    """Whether low, high and unit are typed into."""
    form: str = ""
    """How the limit is written: ``part``, ``range``, ``nom``, ``none`` (only record),
    ``text`` (only the file can say it), or nothing when no limit is set."""
    shown_form: str = ""
    """The form the panel shows: ``form``, or one picked that has no numbers yet."""
    own: bool = False
    """Whether the step itself states it."""
    pending: bool = False
    """Whether it was added on the page and is not yet in the file."""
    waiting: bool = False
    """Whether the page holds a name or a form for it that has no number yet."""
    judged: bool = True
    bad: bool = False
    """Whether low is above high."""
    unit_missing: str = ""
    """Why the numbers have no unit yet, when the parts cannot give one."""
    dead: str = ""
    """Why the profile's limit has no effect, when it states one that does."""
    unread: bool = False
    """Whether nothing shown states a limit and the test may, in markers that cannot be read."""
    bound: Limit | None = None
    """What judges a reading, where one limit does it: not with bands, a calculated limit, one
    in the call that the file does not write out, different numbers per part, or a value only
    recorded."""
    spec: str = ""
    nominal: str = ""
    tolerance: str = ""
    tolerance_abs: str = ""
    beside: str = ""
    """What the file states beside a part spec, such as a guardband."""
    written: list[str] = []
    """The entry as the file could write it, for one only the file can change."""
    below: list[str] = []
    """The layers the step's own limit replaces, each as a line; none when the one below it
    gives the same limit."""
    below_part: list[bool] = []
    """Which lines of ``below`` give a limit of the part."""
    restores: bool = False
    """Whether something else judges it once the step's own entry is gone."""
    notes: list[str] = []
    unknown: str = ""
    """The note that neither the test nor past results have this name."""

    @property
    def shade(self) -> str:
        """Where the numbers or words shown come from: ``part``, ``test`` or ``sequence``,
        or empty where the step, or the profile, states them itself."""
        if "part" in (self.form, self.source):
            return "part"
        return "" if self.source == "profile" else self.source

    @property
    def worded(self) -> bool:
        """Whether the list shows words in place of the cells Low, High and Unit."""
        return bool(self.text)

    def side(self, value: str) -> str:
        """What the cell of one side of the limit shows: ``none`` where only the other is
        set."""
        return value or ("none" if self.low or self.high else "")


# -- reading


def past_names(root: Path, test: str, step: str, sequence_id: str) -> set[str]:
    """The names past results hold for a step; none when they cannot be read. It can take
    long, so a page calls it in a worker thread."""
    found = measured_names(root, test, step, sequence_id).names
    return {n.name for n in found if n.found != "code"}


def measures(
    sequence: Sequence, step_name: str, step: dict[str, Any], runs: str, code: CodeLayers
) -> tuple[list[Measure], dict[str, list[tuple[str, Any]]]]:
    """A step's measurements, and for each the entries that state its limit, weakest first.
    Under a profile, ``step`` is what the profile makes of it, and its own entries are the
    strongest."""
    found = names_in_code(sequence.ws.root, runs, read=sequence.project.source)
    in_code = {n.name: n for n in found.names}
    # a limit in the ``verify`` call applies over the test's marker, under every file
    test_code = {**code.limits, **{n.name: n for n in found.names if n.own_limit}}
    layers: dict[str, list[tuple[str, Any]]] = {}
    below, given = step, {}
    if sequence.base is not None:
        below = sequence.base.steps.get(step_name, {})
        entry = as_map(as_map(sequence.laid.written.get("steps")).get(step_name))
        given = as_map(entry.get("limits"))
    for source, entries in (
        ("test", test_code),
        ("sequence", as_map(sequence.all.get("limits"))),
        ("", as_map(below.get("limits"))),
        ("profile", given),
    ):
        for name, entry in entries.items():
            said = "call" if isinstance(entry, CodeName) else source
            layers.setdefault(name, []).append((said, entry))
    names = list(in_code)
    for name, stated in layers.items():
        # a marker of the whole module also names what other tests of the file measure
        elsewhere = stated[-1][0] == "test" and name in found.module_only
        if name not in names and (stated[-1][0] != "sequence" or name in code.limits):
            if found.has_built_names or not elsewhere:
                names.append(name)
    pending = [n for n in sequence.unwritten.names.get(step_name, []) if n not in names]
    names += pending
    test_char = _test_char(sequence, step, code, layers)
    rows = [
        _measure(
            sequence,
            step_name,
            name,
            layers.get(name, []),
            test_char,
            in_code.get(name),
            runs,
            unread=code.unread.get("limits"),
        )
        for name in names
    ]
    held = sequence.unwritten
    rows = [
        _noted(m, sequence, step_name, found, in_code, name in pending).model_copy(
            update={
                "waiting": name in pending
                or (step_name, name) in held.forms
                or (step_name, name) in held.nominals
                or (step_name, name) in held.unitless
            }
        )
        for name, m in zip(names, rows)
    ]
    return rows, layers


def _noted(
    m: Measure,
    sequence: Sequence,
    step_name: str,
    found: CodeNames,
    in_code: dict[str, CodeName],
    pending: bool,
) -> Measure:
    """``m`` with the note of a name nothing records, when the step states it."""
    recorded = sequence.recorded.get(step_name, set())
    if not (m.own or pending) or m.name in in_code or m.name in recorded or found.problem:
        return m.model_copy(update={"pending": pending})
    near = difflib.get_close_matches(m.name, sorted({*in_code, *recorded}), n=1)
    note = f"No `{m.name}` in the test or in past results."
    if near:
        note += f" Did you mean `{near[0]}`?"
    if found.has_built_names:
        note += " The test builds some names while it runs, so this cannot be sure."
    return m.model_copy(update={"pending": pending, "unknown": note, "notes": [*m.notes, note]})


def _test_char(
    sequence: Sequence,
    step: dict[str, Any],
    code: CodeLayers,
    layers: dict[str, list[tuple[str, Any]]],
) -> str | None:
    """The one characteristic of the step, which a limit that states no values takes: of
    those the step, the sequence or the test names, else of those its limits name."""
    stated = next((s for s in (step, sequence.all) if "characteristics" in s), None)
    named = as_list(stated["characteristics"]) if stated else code.characteristics
    if not named:
        limits = (stated[-1][1] for stated in layers.values() if stated[-1][1] is not None)
        found = (
            c.characteristic
            if isinstance(c, MeasurementLimitConfig)
            else as_map(c).get("characteristic")
            for c in limits
        )
        named = list(dict.fromkeys(c for c in found if isinstance(c, str)))
    return str(named[0]) if len(named) == 1 else None


def _measure(
    sequence: Sequence,
    step: str,
    name: str,
    layers: list[tuple[str, Any]],
    test_char: str | None,
    code: CodeName | None,
    runs: str,
    *,
    unread: str | None = None,
) -> Measure:
    """One measurement as the run judges it. A limit the test's own call gives is a default
    that every file replaces, and what only ``measure`` records is never judged."""
    source, raw = layers[-1] if layers else ("", None)
    judged = code is None or code.judged
    in_part = any(name in p.characteristics for p in sequence.project.parts)
    notes: list[str] = []
    found: dict[str, Any]
    if isinstance(raw, CodeName):
        found = _call_values(raw)
        notes.append(
            f'The limit is set in the call, `verify("{name}", ..., limit=...)` at line '
            f"{raw.line} of `{runs.partition('::')[0]}`. A limit set here replaces it."
        )
    elif not layers and unread is not None and judged:
        found = {"text": IN_TEST, "source": "test"}
        notes.append(f"{UNREAD[:-1]}, at {unread}." if unread else UNREAD)
    elif not layers and in_part:
        found = _describe(sequence, MeasurementLimitConfig(characteristic=name), test_char, name)
    elif not layers:
        found = {"typed": True}
        if judged:
            notes.append(NO_LIMIT)
    elif raw is None:
        found = {"text": UNJUDGED, "form": "none"}
        if judged:
            notes.append(f"The file says `{name}: null`, so it is recorded and not judged.")
    else:
        found = _describe(sequence, raw, test_char, name)
    found.setdefault("source", "" if not layers else source)
    if not judged:
        notes.append(
            f"`{name}` is recorded with `measure()` and never judged, so a limit here has "
            "no effect."
        )
    own = bool(layers) and source == ("profile" if sequence.layer else "")
    dead = "recorded with measure()" if own and sequence.layer and not judged else ""
    lower: list[tuple[str, Any]] = []
    if own:
        lower = [(_LAYERS[s], entry) for s, entry in reversed(layers[:-1])]
        if not lower and in_part:
            lower = [("part", MeasurementLimitConfig(characteristic=name))]
    shown = [_layer(sequence, entry, test_char, name) for _, entry in lower]
    if shown and _limit_of(shown[0]) == _limit_of(found):
        lower, shown = [], []  # the line below would repeat the step's own
    below = [f"{layer}: {_words(said)}" for (layer, _), said in zip(lower, shown)]
    line = _line(name, found, judged)
    if not judged:  # the row says so in place of any numbers
        found = {**found, "text": UNJUDGED, "typed": False, "bound": None}
    pending = sequence.unwritten.forms.get((step, name), "")
    held = sequence.unwritten.nominals.get((step, name), {})
    if held:
        found = {**found, "nominal": _num(held.get("nominal")) or found.get("nominal", "")}
        found["tolerance"] = _num(held.get("tolerance_pct")) or found.get("tolerance", "")
    if _numbers_from_part(found.get("form", ""), found.get("low"), found.get("high")):
        # The unit that numbers typed here get; that of a tolerance in the file is not it.
        chosen = sequence.unwritten.units.get((step, name))
        units = _units_of(sequence, found["spec"])
        if chosen or units:
            unit = chosen or (units[0] if len(units) == 1 else "")
            found = {**found, "raw_unit": unit, "unit": unit_text(unit)}
    if unitless := sequence.unwritten.unitless.get((step, name)):
        found |= _without_unit(sequence, *unitless)
        notes.append(found["unit_missing"])
    return Measure(
        name=name,
        line=line,
        judged=judged,
        own=own,
        dead=dead,
        unread=found.get("text") == IN_TEST and (not layers or source == "call"),
        notes=notes,
        below=below,
        below_part=[said.get("form") == "part" or said.get("source") == "part" for said in shown],
        restores=own and (len(layers) > 1 or in_part),
        shown_form=pending or found.get("form", ""),
        **found,
    )


def _numbers_from_part(form: str, low: str | None, high: str | None) -> bool:
    """Whether the limit is the part's and no one pair of numbers stands for it."""
    return form == "part" and not (low or high)


def _without_unit(sequence: Sequence, char: str, entry: dict[str, Any]) -> dict[str, Any]:
    """The fields of a rewritten entry that waits for its unit."""
    units = " and in ".join(unit_text(unit) for unit in _units_of(sequence, char))
    shown = {
        key: _num(entry.get(source))
        for key, source in (
            ("low", "low"),
            ("high", "high"),
            ("nominal", "nominal"),
            ("tolerance", "tolerance_pct"),
        )
    }
    return shown | {
        "form": "nom" if "nominal" in entry else "range",
        "typed": True,
        "text": "",
        "unit": "",
        "raw_unit": "",
        "bound": None,
        "unit_missing": f"The parts give {char} in {units}: choose the unit these numbers are in.",
    }


def _line(name: str, found: dict[str, Any], judged: bool) -> str:
    said = _SOURCE_SAID.get(found["source"], "")
    text = found.get("text", "")
    if text == said:
        said = ""
    if found["source"] == "part" and text != "from the part":
        said = "from the part"
    numbers = text or _range(found.get("low", ""), found.get("high", ""))
    numbers = " ".join(x for x in (numbers, "" if text else found.get("unit", "")) if x)
    unjudged = "" if judged or text == UNJUDGED else UNJUDGED
    if not numbers and not said:
        numbers = NO_LIMIT if judged else ""
    return f"{name}: " + ", ".join(x for x in (numbers, said, unjudged) if x)


def _layer(sequence: Sequence, raw: Any, test_char: str | None, name: str) -> dict[str, Any]:
    """What one layer's entry gives."""
    if raw is None:
        return {"text": UNJUDGED}
    if isinstance(raw, CodeName):
        return _call_values(raw)
    return _describe(sequence, raw, test_char, name)


def entry_measure(sequence: Sequence, name: str, raw: Any) -> Measure:
    """One limit entry as a measurement, for where no step judges it."""
    return Measure(name=name, **_layer(sequence, raw, None, name))


def _limit_of(found: dict[str, Any]) -> tuple[Any, ...]:
    """What two entries share when they judge alike."""
    return tuple(found.get(key) or "" for key in ("low", "high", "unit", "text", "by_part"))


def _words(found: dict[str, Any]) -> str:
    """One layer's limit in a few words."""
    if found.get("text"):
        return found["text"]
    numbers = _range(found.get("low", ""), found.get("high", ""))
    return f"{numbers} {found.get('unit', '')}".strip() or "no limit"


def _call_values(code: CodeName) -> dict[str, Any]:
    try:
        limit = None if code.limit is None else Limit.model_validate(code.limit)
    except ValidationError:
        limit = None  # the run refuses it, and says why
    values = _numbers(limit, "") if limit else {}
    if limit is None or not values:
        return {"text": IN_TEST, "source": "test"}
    raw_unit = limit.unit or ""
    found = {**values, "source": "test", "raw_unit": raw_unit, "bound": _judging(limit)}
    found["written"] = _written(code.limit)
    compared = limit.comparator not in (None, Comparator.GELE)
    if compared or "text" in values:
        said = values.get("text") or _range(values["low"], values["high"])
        if not values.get("text"):
            said = f"{said} {values['unit']}".strip() + f", {limit.comparator.value}"
        return found | {"text": said, "form": "text"}
    return found | {"form": "range", "typed": True}


def _describe(sequence: Sequence, raw: Any, test_char: str | None, name: str) -> dict[str, Any]:
    """The fields of a :class:`Measure` that one limit entry gives."""
    try:
        entry = (
            raw if isinstance(raw, MeasurementLimitConfig) else SequenceLimit.model_validate(raw)
        )
    except (ConfigError, ValidationError, ValueError):
        return _crossed(raw)
    stated = (entry.low, entry.high, entry.nominal)
    written = _written(raw)
    # Numbers beside `characteristic` are in the part's unit (Y306): a rewrite that drops
    # `characteristic` has to write it.
    named = entry.characteristic if isinstance(entry.characteristic, str) else None
    if not entry.unit and named and any(value is not None for value in stated):
        entry = entry.model_copy(update={"unit": _raw_unit(sequence, named) or None})
    unit = entry.unit or ""
    said = unit_text(unit)
    if entry.bands:
        return {"text": count_text(len(entry.bands), "band"), "form": "text", "written": written}
    if entry.callable:
        return {"text": "calculated", "form": "text", "written": written}
    for value in (*stated, entry.characteristic):
        if isinstance(value, ParamRef):
            text = "from the part" if value is entry.characteristic else f"from {value.param}"
            source = {"source": "part"} if value is entry.characteristic else {}
            return {"text": text, "form": "text", "written": written, **source}
    from_part = all(v is None for v in stated)
    compared = entry.comparator not in (None, Comparator.GELE)
    tightened = entry.guardband_pct is not None or entry.guardband_abs is not None
    if from_part:
        spec = str(entry.characteristic or test_char or name)
        return _from_part(sequence, entry, spec) | {"written": written}
    limit = _resolved(entry, None, None)
    if limit is None:
        return {"typed": True, "raw_unit": unit, "unit": said}
    values = _numbers(limit, unit)
    number_of = {
        "nominal": _num(entry.nominal) if not isinstance(entry.nominal, str) else entry.nominal,
        "tolerance": _num(entry.tolerance_pct),
        "tolerance_abs": _num(entry.tolerance_abs),
    }
    nominal = entry.nominal is not None and (
        entry.tolerance_pct is not None or entry.tolerance_abs is not None
    )
    if compared or tightened or values.get("text"):
        text = values.get("text") or _entry_words(entry, said)
        found = {**values, "text": text, "form": "text", "written": written}
        return found | {"raw_unit": unit, "unit": said, "bound": _judging(limit)}
    found = {**values, "written": written, "form": "nom" if nominal else "range", **number_of}
    found |= {"typed": True, "raw_unit": unit, "spec": str(entry.characteristic or "")}
    found["bound"] = _judging(limit)
    if entry.tolerance_abs is not None:  # only the file changes it
        found |= {"text": _entry_words(entry, said), "typed": False}
    return found


def _entry_words(entry: MeasurementLimitConfig, unit: str) -> str:
    if entry.nominal is not None and entry.tolerance_abs is not None:
        said = f"{_num(entry.nominal)} ± {_num(entry.tolerance_abs)} {unit}".strip()
    elif entry.nominal is not None and entry.tolerance_pct is not None:
        said = f"{_num(entry.nominal)} {unit} ± {_num(entry.tolerance_pct)} %".replace("  ", " ")
    else:
        said = f"{_range(_num(entry.low), _num(entry.high))} {unit}".strip()
    if entry.comparator not in (None, Comparator.GELE):
        said += f", {entry.comparator.value}"
    if entry.guardband_pct is not None:
        said += f", guardband {_num(entry.guardband_pct)} %"
    if entry.guardband_abs is not None:
        said += f", guardband {_num(entry.guardband_abs)} {unit}".rstrip()
    return said


def _crossed(raw: Any) -> dict[str, Any]:
    """An entry that does not load. Low above high is shown as typed, so it can be put
    right; anything else is for the file."""
    entry = as_map(raw)
    low, high = entry.get("low"), entry.get("high")
    crossed = isinstance(low, int | float) and isinstance(high, int | float) and low > high
    if not (set(entry) <= _DIRECT and crossed):
        return {"text": "to correct", "form": "text", "written": _written(raw)}
    unit = str(entry.get("unit") or "")
    return {
        "low": _num(low),
        "high": _num(high),
        "raw_unit": unit,
        "unit": unit_text(unit),
        "typed": True,
        "form": "range",
        "bad": True,
        "written": _written(raw),
    }


def _written(raw: Any) -> list[str]:
    if isinstance(raw, MeasurementLimitConfig):
        raw = raw.model_dump(mode="json", exclude_unset=True)
    return [f"{key}: {flow(value)}" for key, value in as_map(raw).items()]


def _from_part(sequence: Sequence, entry: MeasurementLimitConfig, char: str) -> dict[str, Any]:
    """The numbers when every part with this spec gives the same; else each part's."""
    found: dict[str, set[tuple[tuple[str, str], ...]]] = {}
    bounds: dict[tuple[tuple[str, str], ...], Limit] = {}
    for part in sequence.project.parts:
        spec = part.characteristics.get(char)
        if spec is None:
            continue
        answers = set()
        for band in spec.bands:
            one = spec.model_copy(update={"bands": [band.model_copy(update={"when": {}})]})
            alone = part.model_copy(update={"characteristics": {char: one}})
            asked = entry.model_copy(update={"characteristic": char})
            limit = _resolved(asked, PartContext(alone), char)
            answer = tuple(_numbers(limit, "").items()) if limit else ()
            answers.add(answer)
            if limit:
                bounds[answer] = limit
        found[part.id or ""] = answers
    beside = ", ".join(
        f"{key}: {_num(value)}" for key in _OVERRIDES if (value := getattr(entry, key)) is not None
    )
    if entry.comparator not in (None, Comparator.GELE):
        beside = ", ".join(x for x in (beside, f"comparator: {entry.comparator.value}") if x)
    unit = entry.unit or _raw_unit(sequence, char)
    base: dict[str, Any] = {
        "form": "part", "source": "part", "spec": char, "beside": beside, "raw_unit": unit
    }  # fmt: skip
    # a guardband or another comparator is changed in the file, not over its numbers
    locked = (
        entry.guardband_pct is not None
        or entry.guardband_abs is not None
        or entry.comparator not in (None, Comparator.GELE)
    )
    different = {answer for answers in found.values() for answer in answers}
    if len(different) == 1 and () not in different:
        answer = different.pop()
        base["bound"] = _judging(bounds[answer])
        base["raw_unit"] = bounds[answer].unit or ""  # the numbers are in it
        values = dict(answer)
        unit = values.get("unit", "")
        base |= {**values, "typed": not locked}
        if "text" in values:
            return base | {"typed": False}
        if locked:
            numbers = _range(values.get("low", ""), values.get("high", ""))
            base["text"] = f"{numbers} {unit}, {beside}".strip()
        return base
    lines = []
    for part_id, answers in found.items():
        if len(answers) == 1 and () not in answers:
            values = dict(next(iter(answers)))
            numbers = values.get("text") or _range(values.get("low", ""), values.get("high", ""))
            unit = "" if values.get("text") else values.get("unit", "")
            lines.append(f"{part_id}: {numbers} {unit}".rstrip())
        else:
            said = "no limit" if answers == {()} else count_text(len(answers), "band")
            lines.append(f"{part_id}: {said}")
    return base | {"text": "from the part", "by_part": lines}


def _units_of(sequence: Sequence, char: str) -> list[str]:
    """Every unit that a part gives the characteristic `char` in."""
    parts = sequence.project.parts
    chars = [p.characteristics[char] for p in parts if char in p.characteristics]
    return sorted({unit for c in chars for band in c.bands if (unit := part_unit(c, band))})


def _raw_unit(sequence: Sequence, char: str) -> str:
    units = _units_of(sequence, char)
    return units[0] if len(units) == 1 else ""


def _resolved(
    entry: MeasurementLimitConfig, spec_ctx: PartContext | None, char: str | None
) -> Limit | None:
    try:
        return resolve_limit_config(entry, spec_ctx=spec_ctx, params={}, test_char=char)
    except (ConfigError, ValueError, TypeError):
        return None


def _judging(limit: Limit) -> Limit | None:
    """``limit`` where it can judge a reading: a text answer judges no number."""
    return None if isinstance(limit.nominal, str) else limit


def said(m: Measure) -> str:
    """The limit of a measurement in a few words."""
    if m.text:
        return m.text
    if m.low and m.high:
        return f"{m.low} to {m.high} {m.unit}".strip()
    if m.low or m.high:
        return f"{'≤' if m.high else '≥'} {m.high or m.low} {m.unit}".strip()
    return "no limit"


def _num(value: Any) -> str:
    if not isinstance(value, int | float):
        return ""
    return plain(float(f"{value:.10g}"))


def _numbers(limit: Limit, unit: str) -> dict[str, str]:
    """A resolved limit as the cells show it."""
    unit = unit_text(unit) or unit_text(limit.unit)
    if limit.low is None and limit.high is None:
        if limit.nominal is None:
            return {}
        sign = "≠" if limit.comparator == Comparator.NE else "="
        said = " ".join(x for x in (f"{sign} {limit.nominal}", unit) if x)
        return {"text": said, "unit": unit}
    return {"low": _num(limit.low), "high": _num(limit.high), "unit": unit}


def _range(low: str, high: str) -> str:
    if low and high:
        return f"{low} to {high}"
    return f"at most {high}" if high else f"at least {low}" if low else ""


def flow(value: Any) -> str:
    """A value on one line, as a file could write it."""
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {flow(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(flow(v) for v in value) + "]"
    if value is None:
        return "null"
    return plain(value)


# -- writing

_SIDES = ("low", "high", "unit")
_REMOVE = object()  # take the step's entry out
_KEEP = object()  # nothing differs
_FROM = {
    "test": "the one in the test",
    "call": "the one in the test",
    "sequence": "the whole sequence's",
    "": "the sequence's",
}
# who states a limit, as the layers of a profile's tab name them
_WHO = {"test": "test code", "call": "the call", "sequence": "whole sequence", "": "this step"}


class LayerSaid(BaseModel):
    """What one place gives a measurement, for the list of a profile's tab."""

    model_config = ConfigDict(frozen=True)

    who: str
    words: str
    from_part: bool = False
    dead: str = ""
    """Why it has no effect."""


def layers_said(sequence: Sequence, step: str, name: str) -> list[LayerSaid]:
    """What states a measurement's limit under a profile, the one in force first."""
    m = next(m for m in sequence.rows[step].measures if m.name == name)
    stated = sequence.layers_of[step].get(name, [])
    code = sequence.layers(sequence.steps[step])
    test_char = _test_char(sequence, sequence.steps[step], code, sequence.layers_of[step])
    found = []
    for source, raw in reversed(stated):
        said = _layer(sequence, raw, test_char, name)
        found.append(
            LayerSaid(
                who=_WHO.get(source, sequence.layer),
                words=_words(said),
                from_part=said.get("form") == "part" or said.get("source") == "part",
                dead=m.dead if source == "profile" else "",
            )
        )
    in_part = any(name in p.characteristics for p in sequence.project.parts)
    if in_part and all(source == "profile" for source, _ in stated):
        said = _layer(sequence, MeasurementLimitConfig(characteristic=name), test_char, name)
        found.append(LayerSaid(who="part", words=_words(said), from_part=True))
    return found


class LimitEdits(FileEditor):
    """The changes to the limits of a sequence's steps.

    A step states a limit whole, so a change to an inherited one writes all of it into the
    step.
    """

    sequence: Sequence

    def _at(self, step: str | None) -> tuple[tuple[str | int, ...], dict[str, Any]]:
        raise NotImplementedError

    def _limits_at(self, step: str) -> tuple[tuple[str | int, ...], dict[str, Any]]:
        """Where the file holds the step's limits, and what it states of the step."""
        return self._at(step)

    def _measure_of(self, step: str, name: str) -> Measure:
        return next(m for m in self.sequence.rows[step].measures if m.name == name)

    def _layers(self, step: str, name: str) -> list[tuple[str, Any]]:
        return self.sequence.layers_of[step].get(name, [])

    def _entry(self, step: str, name: str) -> dict[str, Any]:
        """A copy of the entry in force, whichever layer states it."""
        layers = self._layers(step, name)
        raw = layers[-1][1] if layers else None
        if isinstance(raw, CodeName):
            return dict(raw.limit or {})
        if isinstance(raw, MeasurementLimitConfig):
            return raw.model_dump(mode="json", exclude_unset=True)
        return dict(as_map(raw))

    def _below(self, step: str, m: Measure) -> bool:
        """Whether something else would judge it without the step's own entry."""
        layers = self._layers(step, m.name)
        in_part = any(m.name in p.characteristics for p in self.sequence.project.parts)
        return bool(layers[:-1] if m.own else layers) or in_part

    def _as_below(self, step: str, name: str, entry: Any) -> bool:
        """Whether the run has ``entry`` without the file stating it."""
        return False

    def _value(self, side: str, text: str) -> Any:
        text = text.strip()
        if not text:
            return None
        if side != "unit":
            return number(text)
        try:
            with self.ws.reading():
                return resolve_unit(text, project_names_and_units()).symbol
        except ConfigError as exc:
            raise Refused(in_view(exc)) from exc

    def _changed_entry(self, step: str, m: Measure, changes: dict[str, Any]) -> Any:
        """The step's own entry after ``changes`` to low, high and unit."""
        if waiting := self.sequence.unwritten.unitless.get((step, m.name)):
            new = {k: v for k, v in (waiting[1] | changes).items() if v is not None}
            if {"low", "high", "nominal"} & set(new):
                return new
            self.sequence.unwritten.drop(step, m.name)
            return _KEEP
        if _numbers_from_part(m.form, m.low, m.high):
            # A unit alone changes nothing in the file: it waits for the numbers.
            given = {side: value for side, value in changes.items() if value is not None}
            if set(given) <= {"unit"}:
                if given:
                    self.sequence.unwritten.units[(step, m.name)] = given["unit"]
                elif set(changes) == {"unit"}:
                    self.sequence.unwritten.units.pop((step, m.name), None)
                return _KEEP
            changes = given
        current: dict[str, Any] = {
            "low": number(m.low),
            "high": number(m.high),
            "unit": m.raw_unit or None,
        }
        if all(current[side] == value for side, value in changes.items()):
            return _KEEP
        base = self._entry(step, m.name)
        derived = m.form in ("part", "nom") and bool(m.low or m.high)
        if m.form == "range" or (m.form == "nom" and set(changes) == {"unit"}):
            new = {**base, **changes}
        elif derived:
            for side in ("low", "high"):
                if side in changes and changes[side] is None and current[side] is not None:
                    comes = "the part" if m.form == "part" else "its nominal value"
                    raise _OneSide(
                        side,
                        f"This limit comes from {comes}. Change its form on the right to "
                        "clear one side.",
                    )
            new = {"spec_ref": base.get("spec_ref"), **current, **changes}
        else:
            new = {"unit": current["unit"], **changes}
        new = {key: value for key, value in new.items() if value is not None}
        if m.form == "nom" and "nominal" in new:
            return new
        if "low" in new or "high" in new:
            return new
        if not self._layers(step, m.name) and not self._below(step, m):
            if changes.get("unit"):
                raise Refused(f"{m.name} has no limit. Type a low or high first, then the unit.")
            return _KEEP
        if self._below(step, m):
            raise Refused(
                f"{m.name} would get the other limit back. Choose Only record to judge "
                "nothing, or ↺ to take it back."
            )
        return _REMOVE

    def _note(self, step: str, m: Measure) -> str:
        """What the note says of a change to ``m``'s limit."""
        said = f"{step}: {m.name}"
        if m.form == "part" and (m.low or m.high):
            return f"{said} now has its own numbers and no longer follows the part"
        layers = self._layers(step, m.name)
        if not m.own and layers and layers[-1][0] == m.source and m.source in _FROM:
            return (
                f"{said} has its own limit now, not {_FROM[m.source]}. The other side and "
                "the unit came with it"
            )
        return f"{step}: limit of {m.name} changed"

    def _hold_without_unit(self, step: str, name: str, entry: Any) -> bool:
        """Keep a rewrite that would leave the part's characteristic behind, with numbers and
        no unit, until one is typed: the parts give the characteristic different units."""
        unwritten = self.sequence.unwritten
        if not isinstance(entry, dict) or "characteristic" in entry or entry.get("unit"):
            return False
        if not {"low", "high", "nominal"} & set(entry):
            return False
        held = self._entry(step, name)
        m = self._measure_of(step, name)
        waiting = unwritten.unitless.get((step, name))
        if waiting:
            char = waiting[0]
        elif "characteristic" in held or m.form == "part":
            char = str(held.get("characteristic") or m.spec or name)
        else:
            return False
        if len(_units_of(self.sequence, char)) < 2:
            return False
        unwritten.forms.pop((step, name), None)
        unwritten.nominals.pop((step, name), None)
        unwritten.unitless[(step, name)] = (char, entry)
        return True

    def _write(self, updates: dict[str, dict[str, Any]], label: str) -> None:
        edits: list[Edit] = []
        updates = {
            step: {n: e for n, e in found.items() if not self._hold_without_unit(step, n, e)}
            for step, found in updates.items()
        }
        for step, found in updates.items():
            found = {n: _REMOVE if self._as_below(step, n, e) else e for n, e in found.items()}
            path, own = self._limits_at(step)
            held = own.get("limits")
            if not isinstance(held, dict):
                given = {name: e for name, e in found.items() if e is not _REMOVE}
                if given:
                    edits.append(self._set((*path, "limits"), given))
                continue
            gone = [name for name, e in found.items() if e is _REMOVE and name in held]
            if gone and set(gone) == set(held) and len(gone) == len(found):
                edits.append(self._remove((*path, "limits")))
                continue
            for name, entry in found.items():
                at = (*path, "limits", name)
                if entry is _REMOVE:
                    edits += [self._remove(at)] if name in held else []
                elif isinstance(entry, dict) and isinstance(held.get(name), dict):
                    edits += self.merge(at, held[name], entry)
                elif name not in held or held[name] != entry:
                    edits.append(self._set(at, entry))
        if edits:
            self.commit(label, edits)
        for step, found in updates.items():
            for name in found:
                self.sequence.unwritten.drop(step, name)

    def limit_value(self, step: str, name: str, side: str, text: str) -> None:
        """Set what was typed for the low, high or unit of a step's limit."""
        m = self._measure_of(step, name)
        entry = self._changed_entry(step, m, {side: self._value(side, text)})
        if entry is not _KEEP:
            self._write({step: {name: entry}}, self._note(step, m))

    def limit_form(self, step: str, name: str, form: str) -> None:
        """Write the limit another way. A form with no numbers to start from is only
        remembered until they are typed."""
        m = self._measure_of(step, name)
        forms = self.sequence.unwritten.forms
        if form == m.form:
            forms.pop((step, name), None)
            return
        if not form:
            self.limit_reset(step, name)
            return
        label = f"{step}: limit of {name} written another way"
        entry: Any = None
        if form == "none":
            label = f"{step}: {name} is {UNJUDGED}"
        elif form == "part":
            entry = {"characteristic": self._spec_for(m)}
        elif form == "range" and (m.low or m.high):
            entry = {
                "spec_ref": self._entry(step, name).get("spec_ref"),
                "low": number(m.low),
                "high": number(m.high),
                "unit": m.raw_unit or None,
            }
            entry = {key: value for key, value in entry.items() if value is not None}
        elif form == "nom" and m.low and m.high and (middle := (float(m.low) + float(m.high)) / 2):
            half = (float(m.high) - float(m.low)) / 2
            entry = {
                "nominal": number(_num(middle)),
                "tolerance_pct": number(_num(half / abs(middle) * 100)),
            }
            entry |= {"unit": m.raw_unit} if m.raw_unit else {}
        else:
            # Numbers that waited for a unit are of the form left behind.
            self.sequence.unwritten.unitless.pop((step, name), None)
            forms[(step, name)] = form
            return
        self._write({step: {name: entry}}, label)

    def _spec_for(self, m: Measure) -> str:
        """The spec a limit from the part starts with: its own, the one of its name, one in
        its unit, else the first."""
        units = self.sequence.project.specs
        if not units:
            raise Refused("No part has a spec to take the limit from.")
        named = next((s for s in (m.spec, m.name) if s in units), None)
        same = (s for s, unit in units.items() if unit == m.raw_unit)
        return named or next(same, next(iter(units)))

    def limit_spec(self, step: str, name: str, spec: str) -> None:
        """Take the limit from another spec; what the file states beside it stays."""
        m = self._measure_of(step, name)
        entry = self._entry(step, name) if m.form == "part" else {}
        entry["characteristic"] = spec
        self._write({step: {name: entry}}, f"{step}: {name} follows {spec}")

    def limit_nominal(self, step: str, name: str, key: str, text: str) -> None:
        """Set the ``nominal`` or the ``tolerance_pct``; both are written together."""
        m = self._measure_of(step, name)
        value = self._value(key, text)
        unwritten = self.sequence.unwritten
        if waiting := unwritten.unitless.get((step, name)):
            entry = {k: v for k, v in (waiting[1] | {key: value}).items() if v is not None}
            self._write({step: {name: entry}}, self._note(step, m))
            return
        if m.form == "nom" and m.shown_form == "nom":
            if value is None:
                raise Refused(
                    "A nominal with a tolerance needs both. Choose another form, or ↺ to take "
                    "the limit back."
                )
            entry = self._entry(step, name) | {key: value}
            if key == "tolerance_pct":
                entry.pop("tolerance_abs", None)
            if entry != self._entry(step, name):
                self._write({step: {name: entry}}, self._note(step, m))
            return
        held = unwritten.nominals.setdefault((step, name), {})
        if value is None:
            held.pop(key, None)
        else:
            held[key] = value
        if len(held) < 2:
            unwritten.forms[(step, name)] = "nom"
            return
        entry = dict(held) | ({"unit": m.raw_unit} if m.raw_unit else {})
        self._write({step: {name: entry}}, self._note(step, m))

    def limit_reset(self, step: str, name: str) -> None:
        """Take the step's own limit out."""
        m = self._measure_of(step, name)
        if not m.own:
            self.sequence.unwritten.drop(step, name)
            return
        layers = self._layers(step, name)[:-1]
        label = f"{step}: limit of {name} removed"
        if layers:
            label = f"{step}: {name} follows {_FROM[layers[-1][0]]} again"
        elif self._below(step, m):
            label = f"{step}: {name} follows the part again"
        self._write({step: {name: _REMOVE}}, label)

    def add_measure(self, step: str, text: str) -> None:
        """List a measurement to give a limit; the file gets it with its limit."""
        name = self._new_name(step, text)
        self.sequence.unwritten.names.setdefault(step, []).append(name)

    def rename_measure(self, step: str, old: str, text: str) -> None:
        """Give the step's limit the name of another measurement."""
        if text.strip() == old:
            return
        new = self._new_name(step, text)
        m = self._measure_of(step, old)
        unwritten = self.sequence.unwritten
        if m.own:
            path = (*self._limits_at(step)[0], "limits", old)
            edit = RenameKey(kind=self.kind, id=self.id, path=path, name=new)
            self.commit(f"{step}: limit of {old} is now of {new}", [edit])
        elif m.pending:
            unwritten.names[step][unwritten.names[step].index(old)] = new
        unwritten.drop(step, old)

    def _new_name(self, step: str, text: str) -> str:
        name = text.strip()
        if not name:
            raise Refused("A measurement needs a name.")
        if any(m.name == name for m in self.sequence.rows[step].measures):
            raise Refused(f"{name} is already listed for {step}.")
        return name

    def limit_paste(
        self, step: str, name: str, side: str, text: str, folded: tuple[str, ...] = ()
    ) -> str:
        """Rows of low, high and unit from a spreadsheet, from this cell down the list. A
        value that cannot be one refuses the whole block; a row with no cells is left."""
        rows = [
            (row.name, m)
            for row in self.sequence.rows.values()
            if row.section not in folded
            for m in row.measures
        ]
        start = next(i for i, (s, m) in enumerate(rows) if (s, m.name) == (step, name))
        columns = _SIDES[_SIDES.index(side) :]
        lines = text.replace("\r", "").rstrip("\n").split("\n")
        updates: dict[str, dict[str, Any]] = {}
        left = []
        for at, line in enumerate(lines):
            cells = line.split("\t")
            found = rows[start + at] if start + at < len(rows) else None
            where = f"{found[0]} {found[1].name}" if found else f"line {at + 1}"
            if len(cells) > len(columns):
                raise Refused(
                    f"Nothing pasted. {where}: {len(cells)} columns, and from here there is "
                    f"only {', '.join(columns)}."
                )
            values = {}
            for column, cell in zip(columns, cells):
                try:
                    values[column] = self._value(column, cell)
                except Refused as exc:
                    raise Refused(f"Nothing pasted. {where} {column}: {exc}") from exc
            if found is None:
                left.append(f"{where}: no row is left for it")
                continue
            owner, m = found
            if all(value is None for value in values.values()):
                continue
            if not m.typed:
                left.append(f"{where}: {_why_not(m)}")
                continue
            try:
                entry = self._changed_entry(owner, m, values)
            except _OneSide as exc:
                raise Refused(f"Nothing pasted. {where} {exc.side}: {exc}") from exc
            except Refused as exc:
                left.append(f"{where}: {exc}")
                continue
            if entry is not _KEEP:
                updates.setdefault(owner, {})[m.name] = entry
        skipped = f"Left out {'; '.join(left)}" if left else ""
        if not updates:
            raise Refused(f"Nothing pasted. {skipped or 'Nothing differs from what is there'}.")
        said = f"Pasted {count_text(sum(len(u) for u in updates.values()), 'limit')}"
        said += f". {skipped}" if skipped else ""
        self._write(updates, said)
        held = self.sequence.unwritten.unitless
        waiting = [n for s, u in updates.items() for n in u if (s, n) in held]
        if waiting:
            said += f". Not saved until a unit is chosen: {', '.join(waiting)}"
        return said


class _OneSide(Refused):
    """One side emptied of a limit whose two sides come from one thing."""

    def __init__(self, side: str, said: str) -> None:
        super().__init__(said)
        self.side = side


def _why_not(m: Measure) -> str:
    """Why a row has no cells to type in."""
    return m.text
