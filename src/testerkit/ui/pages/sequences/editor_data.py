"""What the sequence editor shows and what each of its actions changes. No UI code here.

A sequence being edited may not load, so this works on what the file states. Whether the
result is a sequence is for the loader and ``validate`` to say.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from collections.abc import Sequence as Listed
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from testerkit import store
from testerkit.analysis.measured_names import names_in_code
from testerkit.config_errors import ConfigError
from testerkit.editing import Workspace
from testerkit.execution.sequence import CodeLayers, StepVectors, StepWarning
from testerkit.execution.sidecar import resolve_limit_config
from testerkit.execution.test_source import source_loader
from testerkit.models.part import PartDefinition
from testerkit.models.sequence import SequenceLimit, SequenceStep
from testerkit.models.test_config import Limit, MeasurementLimitConfig, ParamRef
from testerkit.parts.context import PartContext
from testerkit.ui.editor.changes import FileEditor
from testerkit.ui.editor.project import folder_contents
from testerkit.ui.editor.values import as_list, as_map, count_text, plain, unit_text

_SECTIONS = {"setup": "Setup", "main": "Main", "cleanup": "Cleanup"}
_DEFAULTS = {"on_fail": "continue", "on_error": "stop"}
_SHOWN_KINDS: dict[str, Literal["test", "action", "call", "prompt"]] = {
    "test": "test",
    "action": "action",
    "sequence": "call",
    "prompt": "prompt",
}
# what a key is called on the page, where it is not the key itself
_SAID = {
    "requires": "needs",
    "reserve": "reserved",
    "timeout_seconds": "timeout",
    "skip": "skip reason",
}
NO_LIMIT = "No limit. Recorded, not judged; a phase that requires limits stops here."
_UNJUDGED = "recorded, not judged"  # a limit written ``null``
# the fields of a step with no control of their own
_ALSO = ("mocks", "marks", "prompts", "characteristics", "auto_answers", "roles")
_ALSO_LIMIT = ("bands", "callable", "guardband_pct", "comparator", "spec_ref", "tolerance_abs")
_ALSO_SEQUENCE = ("limits", "mocks", "marks", "prompts", "auto_answers")


class Measure(BaseModel):
    """One measurement of a step and the limit it is judged by."""

    model_config = ConfigDict(frozen=True)

    name: str
    low: str = ""
    high: str = ""
    unit: str = ""
    text: str = ""
    """What is shown in place of the numbers, such as ``from the part``."""
    source: Literal["", "part", "test", "sequence"] = ""
    line: str = ""
    """The whole of it in words, for the panel."""
    by_part: list[str] = []
    """One line per part, when the parts give different numbers."""

    def side(self, value: str) -> str:
        """What the cell of one side of the limit shows: ``none`` where only the other is
        set."""
        return value or ("none" if self.low or self.high else "")


class Row(BaseModel):
    """One step, as a line of the list."""

    model_config = ConfigDict(frozen=True)

    name: str
    section: str
    kind: Literal["test", "action", "call", "prompt"]
    runs: str
    """The test, or the sequence, the step runs."""
    measures: list[Measure] = []
    no_limits: str = ""
    """What stands in place of measurements and limits, for a step that has none."""
    chips: list[str] = []
    skipped: bool = False
    loops: bool = False
    """Whether a sweep runs the step more than once."""


class Section(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    title: str
    names: list[str]


class Project:
    """What the sequence editor needs of the project's other files, unsaved changes
    included."""

    def __init__(self, workspace: Workspace) -> None:
        self.workspace = workspace
        self.root = workspace.root
        with workspace.reading():
            self.parts: list[PartDefinition] = sorted(
                store.scan_parts(project_root=self.root).items, key=lambda p: p.id or ""
            )
            fixtures = store.scan_fixtures(project_root=self.root).items
            stations = store.scan_stations(project_root=self.root).items
        self.connections = sorted(
            {
                name
                for fixture in fixtures
                for site in range(len(fixture.sites) or 1)
                for name in _wires(fixture, site)
            }
        )
        self.roles = sorted({role for station in stations for role in station.instruments})

    def named_by(self, id: str) -> list[str]:
        """The places that name the sequence, which a rename would break."""
        ws = self.workspace
        found = [
            f"sequences/{name}"
            for name, content in folder_contents(ws, "sequences").items()
            if name != id and id in _called(content)
        ]
        found += [
            f"profiles/{name}"
            for name, content in folder_contents(ws, "profiles").items()
            if content.get("sequence") == id
        ]
        with ws.reading():
            try:
                project = store.load_project_config(self.root)
            except ConfigError:
                return found
        if project.default_sequence == id:
            found.append("testerkit.yaml")
        return found


def _wires(fixture: Any, site: int) -> list[str]:
    try:
        return list(fixture.site_connections(site))
    except ConfigError:
        return []


def _called(content: dict[str, Any]) -> set[str]:
    steps = [s for k in ("setup", "steps", "main", "cleanup") for s in as_list(content.get(k))]
    return {str(as_map(s).get("sequence")) for s in steps if "sequence" in as_map(s)}


class Sequence:
    """One sequence file as it stands, with its unsaved changes."""

    def __init__(self, workspace: Workspace, id: str, project: Project) -> None:
        self.ws, self.id, self.project = workspace, id, project
        self.all: dict[str, Any] = workspace.content("sequence", id)
        self.word = "main" if "main" in self.all else "steps"
        self._load = source_loader(workspace.root)
        self._code: dict[str, CodeLayers] = {}
        self.steps: dict[str, dict[str, Any]] = {}
        self.paths: dict[str, tuple[str, int]] = {}
        self.rows: dict[str, Row] = {}
        sections = []
        for key in _SECTIONS:
            word = self.word if key == "main" else key
            names = []
            for index, step in enumerate(as_list(self.all.get(word))):
                step = as_map(step)
                name = str(step.get("name") or f"{word} {index + 1}")
                self.steps[name] = step
                self.paths[name] = (word, index)
                names.append(name)
                self.rows[name] = self._row(name, key, step)
            if names:
                sections.append((key, names))
        beside = any(key != "main" for key, _ in sections)
        self.sections = [
            Section(key=k, title="Steps" if k == "main" and not beside else _SECTIONS[k], names=n)
            for k, n in sections
        ]

    def earlier(self, name: str) -> list[str]:
        """The steps one can need: those before it, but none for a cleanup step."""
        if self.rows[name].section == "cleanup":
            return []
        names = list(self.rows)
        return names[: names.index(name)]

    def at(self, field: str) -> str:
        """The step a problem is in, from its field; empty for the file."""
        parts = field.split(".")
        for i, part in enumerate(parts):
            if part not in ("setup", "steps", "main", "cleanup") or i + 1 == len(parts):
                continue
            following = parts[i + 1]
            if following in self.steps:
                return following
            if following.isdigit():
                word = self.word if part in ("steps", "main") else part
                for name, path in self.paths.items():
                    if path == (word, int(following)) and i + 3 >= len(parts):
                        return name
        return ""

    # -- one step

    def _row(self, name: str, section: str, step: dict[str, Any]) -> Row:
        kind = next((k for k in _SHOWN_KINDS if k in step), "test")
        runs = "" if kind == "prompt" else str(step.get(kind) or "")
        code = self._layers(name, step) if kind in ("test", "action") else CodeLayers()
        prompt = as_map(step.get("prompt"))
        measures: list[Measure] = []
        nothing = {
            "action": "does something, judges nothing",
            "call": f"runs {runs}, which has its own limits",
            "prompt": "judged by its answer" if prompt.get("limit") else "asks the operator",
        }.get(_SHOWN_KINDS[kind], "")
        if kind == "test":
            measures = self._measures(step, runs, code)
        loops = bool(
            step.get("sweeps") or self.all.get("sweeps") or code.sweeps or code.parametrize
        )
        return Row(
            name=name,
            section=section,
            kind=_SHOWN_KINDS[kind],
            runs=runs,
            measures=measures,
            no_limits=nothing,
            chips=self._chips(step),
            skipped=bool(step.get("skip")),
            loops=loops,
        )

    def _layers(self, name: str, step: dict[str, Any]) -> CodeLayers:
        target = str(step.get("test") or step.get("action") or "")
        try:
            loaded = SequenceStep.model_validate({"name": "step", "test": target})
            _, code = self._load(loaded)
        except (ConfigError, LookupError, ValueError):
            return CodeLayers()  # the check says what is wrong
        return code

    def _chips(self, step: dict[str, Any]) -> list[str]:
        chips = []
        skip = step.get("skip")
        if skip and str(skip).strip():
            chips.append("skipped" if skip is True else f"skipped: {skip}")
        if "prompt" in step:
            chips.append(str(as_map(step.get("prompt")).get("prompt_type") or "question"))
        swept = {n for layer in as_list(step.get("sweeps")) for n in as_map(layer)}
        for name, value in as_map(step.get("params")).items():
            if name in swept:
                continue
            ref = as_map(value)
            if "param" in ref:
                chips.append(f"{name} = {ref['param']}")
            elif "output" in ref:
                chips.append(f"{name} from {ref['output']}")
            else:
                chips.append(f"{name} {_flow(value)}")
        retries = as_map(step.get("retry")).get("max_retries")
        if retries:
            chips.append(f"retry {retries}×")
        if step.get("on_fail") == "stop":
            chips.append("on fail stop")
        if step.get("on_error") == "continue":
            chips.append("on error continue")
        return chips

    # -- limits

    def _measures(self, step: dict[str, Any], runs: str, code: CodeLayers) -> list[Measure]:
        written: dict[str, tuple[Any, str]] = {n: (cfg, "test") for n, cfg in code.limits.items()}
        written |= {n: (c, "sequence") for n, c in as_map(self.all.get("limits")).items()}
        written |= {n: (c, "") for n, c in as_map(step.get("limits")).items()}
        names = [n.name for n in names_in_code(self.ws.root, runs).names]
        for name, (_, source) in written.items():
            if (source != "sequence" or name in code.limits) and name not in names:
                names.append(name)
        test_char = self._test_char(step, code, written)
        return [self._measure(name, written.get(name), test_char) for name in names]

    def _test_char(
        self, step: dict[str, Any], code: CodeLayers, written: dict[str, tuple[Any, str]]
    ) -> str | None:
        """The one characteristic of the step, which a limit that states no values takes: of
        those the step, the sequence or the test names, else of those its limits name."""
        stated = next((s for s in (step, self.all) if "characteristics" in s), None)
        named = as_list(stated["characteristics"]) if stated else code.characteristics
        if not named:
            limits = (cfg for cfg, _ in written.values() if cfg is not None)
            found = (
                c.characteristic
                if isinstance(c, MeasurementLimitConfig)
                else as_map(c).get("characteristic")
                for c in limits
            )
            named = list(dict.fromkeys(c for c in found if isinstance(c, str)))
        return str(named[0]) if len(named) == 1 else None

    def _measure(
        self, name: str, written: tuple[Any, str] | None, test_char: str | None
    ) -> Measure:
        """One measurement as the run judges it. ``written`` is its limit entry and the layer
        that states it, ``None`` when no layer does; the entry itself is ``None`` for one
        written ``null``."""
        raw, source = written or (None, "")

        def made(text: str = "", **values: Any) -> Measure:
            origin = values.setdefault("source", source)
            said = {"test": "in the test", "sequence": "whole sequence"}.get(origin, "")
            if origin == "part" and text != "from the part":
                said = "from the part"
            numbers = text or _range(values.get("low", ""), values.get("high", ""))
            numbers = " ".join(x for x in (numbers, "" if text else values.get("unit", "")) if x)
            line = f"{name}: " + ", ".join(x for x in (numbers or NO_LIMIT, said) if x)
            return Measure(name=name, text=text, line=line, **values)

        if written is None:
            if not any(name in p.characteristics for p in self.project.parts):
                return made()
            entry = MeasurementLimitConfig(characteristic=name)
        elif raw is None:
            return made(_UNJUDGED)
        else:
            try:
                entry = (
                    raw
                    if isinstance(raw, MeasurementLimitConfig)
                    else SequenceLimit.model_validate(raw)
                )
            except (ConfigError, ValidationError, ValueError):
                return made("to correct")
        unit = unit_text(entry.unit)
        if entry.bands:
            return made(count_text(len(entry.bands), "band"))
        if entry.callable:
            return made("calculated")
        for value in (entry.low, entry.high, entry.nominal):
            if isinstance(value, ParamRef):
                return made(f"from {value.param}")
        if any(v is not None for v in (entry.low, entry.high, entry.nominal)):
            limit = _resolved(entry, None, None)
            if limit is None:
                return made()
            return made(**_numbers(limit, unit))
        if isinstance(entry.characteristic, ParamRef):
            return made("from the part", source="part")
        char = str(entry.characteristic or test_char or name)
        return self._from_part(entry, char, made)

    def _from_part(
        self, entry: MeasurementLimitConfig, char: str, made: Callable[..., Measure]
    ) -> Measure:
        """The numbers when every part with this spec gives the same; else each part's."""
        found: dict[str, set[tuple[tuple[str, str], ...]]] = {}
        for part in self.project.parts:
            spec = part.characteristics.get(char)
            if spec is None:
                continue
            answers = set()
            for band in spec.bands:
                one = spec.model_copy(update={"bands": [band.model_copy(update={"when": {}})]})
                alone = part.model_copy(update={"characteristics": {char: one}})
                asked = entry.model_copy(update={"characteristic": char})
                limit = _resolved(asked, PartContext(alone), char)
                answers.add(tuple(_numbers(limit, "").items()) if limit else ())
            found[part.id or ""] = answers
        different = {answer for answers in found.values() for answer in answers}
        if len(different) == 1 and () not in different:
            values = dict(different.pop())
            return made(**values, source="part")
        lines = []
        for part_id, answers in found.items():
            if len(answers) == 1 and () not in answers:
                values = dict(next(iter(answers)))
                numbers = values.get("text") or _range(
                    values.get("low", ""), values.get("high", "")
                )
                unit = "" if values.get("text") else values.get("unit", "")
                lines.append(f"{part_id}: {numbers} {unit}".rstrip())
            else:
                lines.append(f"{part_id}: {count_text(len(answers), 'band')}")
        return made("from the part", source="part", by_part=lines)

    # -- what has no control

    def also(self, name: str | None) -> list[str]:
        """What the file states that the panel has no control for."""
        if name is None:
            return [f"{k}: {_flow(self.all[k])}" for k in _ALSO_SEQUENCE if k in self.all]
        step, row = self.steps[name], self.rows[name]
        lines = [f"{k}: {_flow(step[k])}" for k in _ALSO if k in step]
        retry = as_map(step.get("retry"))
        lines += [f"retry {k}: {_flow(retry[k])}" for k in ("delay", "when") if k in retry]
        if row.kind == "prompt":
            prompt = as_map(step.get("prompt"))
            lines += [
                f"{k}: {_flow(prompt[k])}" for k in ("timeout_seconds", "limit") if k in prompt
            ]
            lines += [f"{k}: {_flow(step[k])}" for k in ("level", "auto_answer") if k in step]
        if row.section == "cleanup":
            hidden = ("on_fail", "on_error", "requires")
            lines += [f"{k}: {_flow(step[k])}" for k in hidden if k in step]
        if isinstance(step.get("connections"), dict):
            lines.append(f"connections: {_flow(step['connections'])}")
        for measure, limit in as_map(step.get("limits")).items():
            entry = as_map(limit)
            lines += [f"limits {measure} {k}: {_flow(entry[k])}" for k in _ALSO_LIMIT if k in entry]
        return lines


def _resolved(
    entry: MeasurementLimitConfig, spec_ctx: PartContext | None, char: str | None
) -> Limit | None:
    try:
        return resolve_limit_config(entry, spec_ctx=spec_ctx, params={}, test_char=char)
    except (ConfigError, ValueError, TypeError):
        return None


def _numbers(limit: Limit, unit: str) -> dict[str, str]:
    """A resolved limit as the cells show it."""

    def text(value: float | None) -> str:
        return "" if value is None else plain(float(f"{value:.10g}"))

    unit = unit or unit_text(limit.unit)
    if limit.low is None and limit.high is None:
        if limit.nominal is None:
            return {}
        said = " ".join(x for x in (f"= {limit.nominal}", unit) if x)
        return {"text": said, "unit": unit}
    return {"low": text(limit.low), "high": text(limit.high), "unit": unit}


def _range(low: str, high: str) -> str:
    if low and high:
        return f"{low} to {high}"
    return f"at most {high}" if high else f"at least {low}" if low else ""


def summary(row: Row) -> str:
    """A step's limits in a few words, for a narrow screen."""
    if row.no_limits or not row.measures:
        return ""
    if len(row.measures) > 1:
        said = count_text(len(row.measures), "measurement")
        bare = sum(m.text == _UNJUDGED or not (m.low or m.high or m.text) for m in row.measures)
        return f"{said}, {bare} without limit" if bare else said
    [m] = row.measures
    if m.text:
        return m.text
    if m.low and m.high:
        return f"{m.low} to {m.high} {m.unit}".strip()
    if m.low or m.high:
        return f"{'≤' if m.high else '≥'} {m.high or m.low} {m.unit}".strip()
    return "no limit"


def short_warnings(step: str, found: Listed[StepWarning]) -> list[str]:
    """What the panel and the row of ``step`` say of its warnings. The step is known there, so
    it is named only for a step inside a call."""
    unfilled: dict[str, list[str]] = {}
    lines = []
    for warning in found:
        inner = warning.step.removeprefix(step).removeprefix("/")
        lead = f"{inner}: " if inner else ""
        if warning.argument:
            unfilled.setdefault(lead, []).append(f"`{warning.argument}`")
        else:
            said = f"takes `verify`, so it judges; the verdict counts. {warning.fix}."
            lines.append(lead + (said if inner else said[:1].upper() + said[1:]))
    for lead, names in unfilled.items():
        if len(names) == 1:
            said = f"{names[0]} gets no value. No fixture with that name was found. Give it one"
        else:
            listed = f"{', '.join(names[:-1])} and {names[-1]}"
            said = f"{listed} get no value. No fixtures with those names were found. Give each one"
        lines.append(f"{lead}{said} under Params in the file, or a default in the test.")
    return lines


def count_chip(
    count: StepVectors | None, *, loops: bool, pending: bool, broken: bool
) -> tuple[str, str] | None:
    """The vector count of a step and its tone, from what ``Workspace.check`` counted."""
    if count is not None and count.total is not None and not (loops or count.levels):
        return None
    if count is None and not loops:
        return None
    if broken and not (pending and count is not None):
        return "counted once the problem is corrected", ""
    if count is None and pending:
        return "counting vectors", "stale"
    if count is None or count.total is None:
        return "vector count not known", "stale" if pending else ""
    return count_text(count.total, "vector"), "stale" if pending else "act"


def _flow(value: Any) -> str:
    """A value on one line, as a file could write it."""
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {_flow(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(_flow(v) for v in value) + "]"
    if value is None:
        return "null"
    return plain(value)


def step_lines(text: str, name: str) -> range:
    """The lines (from 0) a file's text spends on one step."""
    lines = text.splitlines()
    wanted = rf"(?:^\s*(?:-\s*)?|[{{,]\s*)name:\s*[\"']?{re.escape(name)}[\"']?\s*(?:[,}}#]|$)"
    found = next((i for i, line in enumerate(lines) if re.search(wanted, line)), None)
    if found is None:
        return range(0)
    start = found
    while start and not lines[start].lstrip().startswith("- "):
        start -= 1
    depth = len(lines[start]) - len(lines[start].lstrip())
    end = start + 1
    while end < len(lines):
        stripped = lines[end].lstrip()
        if stripped and len(lines[end]) - len(stripped) <= depth:
            break
        end += 1
    return range(start, end)


def options(sequence: Sequence, name: str | None, key: str) -> tuple[str, dict[str, str]]:
    """What a dropdown of the panel holds and offers; ``""`` leaves the key out and names
    the value then in force. ``name`` is ``None`` for the whole sequence."""
    own = sequence.all if name is None else sequence.steps[name]
    above: dict[str, Any] = {} if name is None else sequence.all
    if key == "retry":
        default = str(as_map(above.get("retry")).get("max_retries") or 0)
        written = as_map(own.get("retry"))
        value = str(written.get("max_retries", 0)) if "retry" in own and written else ""
        offered = {"0": "no", "1": "1", "2": "2", "3": "3"}
        if value and value not in offered:
            offered[value] = value
        return value, {"": f"{offered.get(default, default)} (default)", **offered}
    in_force = above.get(key) or _DEFAULTS[key]
    offered = {"": f"{in_force} (default)", "continue": "continue", "stop": "stop"}
    if key not in own:
        return "", offered
    if own[key] is None:
        return "null", {**offered, "null": "none"}
    return str(own[key]), offered


class Editor(FileEditor):
    """The changes to one sequence, each as one undo step through the workspace."""

    def __init__(self, sequence: Sequence) -> None:
        super().__init__(sequence.ws, "sequence", sequence.id)
        self.sequence = sequence

    def _at(self, step: str | None) -> tuple[tuple[str | int, ...], dict[str, Any]]:
        if step is None:
            return (), self.own
        word, index = self.sequence.paths[step]
        return (word, index), as_map(self.own[word][index])

    def set(self, step: str | None, key: str, value: Any) -> None:
        """Set a key of a step, or of the sequence when ``step`` is ``None``. Nothing, or
        an empty text, takes the key out. A skip reason of ``true`` is written as the value
        ``true``, and a blank one takes the key out."""
        if key == "skip" and isinstance(value, str):
            value = True if value.strip() == "true" else value if value.strip() else None
        path, own = self._at(step)
        said = _SAID.get(key, key.replace("_", " "))
        label = f"{step}: {said} changed" if step else f"{said.capitalize()} changed"
        if value is None or value == "" or value == []:
            if key in own:
                self.commit(label, [self._remove((*path, key))])
        elif value != "null" and (key not in own or own[key] != value):
            self.commit(label, [self._set((*path, key), value)])

    def retry(self, step: str | None, value: str) -> None:
        path, own = self._at(step)
        written = own.get("retry")
        if not value:
            self.set(step, "retry", None)
        elif not isinstance(written, dict):
            self.set(step, "retry", {"max_retries": int(value)})
        elif written.get("max_retries", 0) != int(value):
            label = f"{step}: retry changed" if step else "Retry changed"
            self.commit(label, [self._set((*path, "retry", "max_retries"), int(value))])

    def listed(self, step: str | None, key: str, names: list[str]) -> None:
        """Set a list of names; none takes the key out."""
        self.set(step, key, names)
