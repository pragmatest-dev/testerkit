"""All profiles of a sequence side by side. No UI code here.

Every value is read from the rows and the list of changes that a profile's own tab draws.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from testerkit.execution.sequence import StepVectors
from testerkit.models.test_config import Limit
from testerkit.ui.editor.sweeps import value_text
from testerkit.ui.editor.values import as_map, count_text
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import params, sweeps
from testerkit.ui.pages.sequences.limits import LayerSaid, layers_said
from testerkit.ui.pages.sequences.limits import said as limit_said
from testerkit.ui.pages.sequences.limits_ui import limit_words

NOT_LOADED = "does not load"
# the tab of a profile's panel where a setting is, else Properties
_TAB_OF = {"params": "in", "prompts": "in"}


class Cell(BaseModel):
    """What one profile has for one row."""

    model_config = ConfigDict(frozen=True)

    words: str = ""
    title: str = ""
    changed: bool = False
    warn: bool = False


class Column(BaseModel):
    """One profile, laid over the sequence."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    name: str
    sequence: data.Sequence
    counts: dict[str, StepVectors] = {}
    broken: bool = False
    """Whether the check found a problem in the profile's file."""


class Line(BaseModel):
    """One row: the whole run, with an empty ``step``, or one step."""

    model_config = ConfigDict(frozen=True)

    step: str
    sequence: str
    cells: list[Cell]

    @property
    def same(self) -> bool:
        """Whether no profile changes it."""
        return not any(cell.changed for cell in self.cells)


class Layer(BaseModel):
    """One line of the panel: what one place gives."""

    model_config = ConfigDict(frozen=True)

    who: str
    profile: str = ""
    """The profile it is of; empty for the sequence and what is below it."""
    words: str = ""
    struck: bool = False
    note: str = ""
    bound: Limit | None = None
    """What judges a past reading against it, where one limit does."""
    values: list[float] = []
    """The numbers of a sweep, or of a param."""
    said: str = ""
    """What stands at the end of a line of a sweep."""
    to: str = "prop"
    """The tab of the panel, on the profile's tab or the sequence's, where it is set."""


class Block(BaseModel):
    """The layers of one measurement, loop or setting."""

    model_config = ConfigDict(frozen=True)

    heading: str
    unit: str = ""
    lines: list[Layer]
    follow: str = ""
    """Which profiles a change of the sequence's value reaches."""


class Group(BaseModel):
    """One tab of the panel."""

    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    changes: int
    blocks: list[Block]


class State(BaseModel):
    """What the check has said of the sequence."""

    model_config = ConfigDict(frozen=True)

    counts: dict[str, StepVectors] = {}
    pending: bool = False
    broken: bool = False


def lines(base: data.Sequence, columns: list[Column], state: State, whole: str) -> list[Line]:
    """The rows: the whole run, of which the sequence has ``whole``, then each step."""
    first = Line(step="", sequence=whole, cells=[_run_cell(c) for c in columns])
    return [first] + [
        Line(
            step=name,
            sequence=_sequence_words(base, name, state),
            cells=[_step_cell(base, c, name, state) for c in columns],
        )
        for name in base.rows
    ]


def panel(base: data.Sequence, columns: list[Column], state: State, step: str) -> list[Group]:
    """The layers of one step, or with an empty ``step`` of the whole run. A profile that does
    not load has no line."""
    loaded = [c for c in columns if not c.sequence.error]
    limits = _limit_blocks(base, loaded, step)
    sweeps_of, swept = _sweep_blocks(base, loaded, state, step)
    others, counts = [], {"lim": 0, "swp": 0, "prop": 0}
    for column in loaded:
        for change in column.sequence.changes:
            if change.step != step:
                continue
            if change.field == "limits":
                counts["lim"] += 1
            elif change.field == "sweeps" or change.field == "params" and change.name in swept:
                counts["swp"] += 1
            else:
                counts["prop"] += 1
                others.append((column.name, change))
    groups = [
        Group(key="lim", label="Limits", changes=counts["lim"], blocks=limits),
        Group(key="swp", label="Sweep", changes=counts["swp"], blocks=sweeps_of),
        Group(
            key="prop",
            label="Properties" if step else "Profile",
            changes=counts["prop"],
            blocks=_other_blocks(others) + ([] if step else [_phase_block(loaded)]),
        ),
    ]
    return [g for g in groups if g.blocks]


def _follow(columns: list[Column], own: set[str]) -> str:
    reached = [c.name for c in columns if c.name not in own]
    if not reached:
        return "Every profile has its own, so the sequence's value reaches none of them."
    named = " and ".join([", ".join(reached[:-1]), reached[-1]] if reached[:-1] else reached)
    return f"Changing the sequence's value also changes {named}."


def _stated(column: Column, step: str, field: str) -> dict[str, object]:
    entry = as_map(as_map(column.sequence.laid.written.get("steps")).get(step))
    return as_map(entry.get(field))


def _limit_blocks(base: data.Sequence, columns: list[Column], step: str) -> list[Block]:
    """What gives each measurement its limit, the lowest layer first, as the Limits tab of a
    profile says it."""
    row = base.rows.get(step)
    if row is None or row.kind != "test":
        return []
    names = [m.name for m in row.measures]
    names += [n for c in columns for n in _stated(c, step, "limits") if n not in names]
    blocks = []
    for name in dict.fromkeys(names):
        measure = next((m for m in row.measures if m.name == name), None)
        found = [] if measure is None else layers_said(base, step, name)
        if measure is not None and not found:  # no place states a limit
            found = [LayerSaid(who="this step", words=limit_words(measure))]
        lines = [
            Layer(
                who=said.who,
                words=said.words,
                struck=at > 0,
                bound=measure.bound if measure is not None and not at else None,
                to="lim",
            )
            for at, said in reversed(list(enumerate(found)))
        ]
        own = set()
        unit = measure.unit if measure else ""
        for column in columns:
            if name not in _stated(column, step, "limits"):
                continue
            own.add(column.name)
            laid = next((m for m in column.sequence.rows[step].measures if m.name == name), None)
            if laid is None:
                continue
            said = next(s for s in layers_said(column.sequence, step, name) if s.who == column.name)
            lines.append(
                Layer(
                    who=column.name,
                    profile=column.name,
                    words=said.words,
                    struck=bool(said.dead),
                    note=f"no effect: {said.dead}" if said.dead else "",
                    bound=None if said.dead else laid.bound,
                    to="lim",
                )
            )
            unit = unit or laid.unit
        blocks.append(Block(heading=name, unit=unit, lines=lines, follow=_follow(columns, own)))
    return blocks


def _values(sequence: data.Sequence, step: str, name: str) -> list[object]:
    """What a name of a step runs over: the values of its loop, else its one value."""
    for loop in sweeps.loops(sequence, step or None):
        for swept in loop:
            if swept.name == name:
                return swept.values or [swept.text]
    if step:
        lines = params.step_params(sequence, step).lines
        line = next((p for p in lines if p.name == name), None)
        text = "" if line is None else line.said or line.text or line.default
    else:
        text = str(as_map(sequence.all.get("params")).get(name, ""))
    return [text] if text else []


def _vectors(who: str, profile: str, count: StepVectors | None) -> Layer:
    total = None if count is None else count.total
    levels = [] if count is None or count.terms else [level.count for level in count.levels]
    return Layer(
        who=who,
        profile=profile,
        words=" × ".join(str(n) for n in levels if n is not None),
        said="not counted" if total is None else count_text(total, "vector"),
        to="swp",
    )


def _values_line(who: str, profile: str, values: list[object]) -> Layer:
    numbers = [float(v) for v in values if isinstance(v, int | float) and not isinstance(v, bool)]
    if len(values) > 1:
        said = count_text(len(values), "value")
    else:
        said = str(value_text(values[0])) if values else "not set"
    return Layer(who=who, profile=profile, values=numbers, said=said, to="swp")


def _sweep_blocks(
    base: data.Sequence, columns: list[Column], state: State, step: str
) -> tuple[list[Block], set[str]]:
    """The vectors and the values of each swept name, and the swept names."""
    at = step or None
    if step and base.rows[step].kind == "prompt":
        return [], set()
    every = [base, *(c.sequence for c in columns)]
    swept = list(
        dict.fromkeys(s.name for seq in every for loop in sweeps.loops(seq, at) for s in loop)
    )
    if not swept:
        return [], set()
    blocks = []
    if step:
        was = state.counts.get(step)
        lines, own = [_vectors("sequence", "", was)], set()
        for column in columns:
            now = column.counts.get(step)
            changed = any(
                c.step == step and c.field == "sweeps" and not c.note
                for c in column.sequence.changes
            )
            if changed or (now and was and now.total != was.total):
                own.add(column.name)
                lines.append(_vectors(column.name, column.name, now))
        blocks.append(Block(heading="Vectors", lines=lines, follow=_follow(columns, own)))
    for name in swept:
        was = _values(base, step, name)
        lines, own = [_values_line("sequence", "", was)], set()
        for column in columns:
            now = _values(column.sequence, step, name)
            if now != was:
                own.add(column.name)
                lines.append(_values_line(column.name, column.name, now))
        if own:
            blocks.append(Block(heading=name, lines=lines, follow=_follow(columns, own)))
    return blocks, set(swept)


def _other_blocks(found: list[tuple[str, data.Change]]) -> list[Block]:
    """One block for each setting that a profile states, with what the sequence has."""
    of: dict[tuple[str, str], list[tuple[str, data.Change]]] = {}
    for profile, change in found:
        if change.field != "test_phase":  # said with the fixture
            of.setdefault((change.key, change.label), []).append((profile, change))
    blocks = []
    for (key, label), stated in of.items():
        first = stated[0][1]
        to = _TAB_OF.get(first.field, "prop")
        lines = (
            [] if key != first.step else [Layer(who="sequence", words=first.was or "none", to=to)]
        )
        lines += [
            Layer(who=p, profile=p, words=c.now or "none", note=c.note, struck=bool(c.note), to=to)
            for p, c in stated
        ]
        blocks.append(Block(heading=label, lines=lines))
    return blocks


def _phase_block(columns: list[Column]) -> Block:
    lines = []
    for column in columns:
        written = column.sequence.laid.written
        said = ", ".join(str(written[k]) for k in ("test_phase", "fixture") if written.get(k))
        lines.append(Layer(who=column.name, profile=column.name, words=said or "chosen at the run"))
    return Block(heading="Phase and fixture", lines=lines)


def _sequence_words(base: data.Sequence, name: str, state: State) -> str:
    """What the sequence has for a step: why it is skipped, else its first two limits and its
    number of vectors."""
    row = base.rows[name]
    if row.skipped:
        return _skip_words(row)
    words = [limit_said(m) for m in row.measures if m.low or m.high or m.text][:2]
    count = data.count_chip(
        state.counts.get(name), loops=row.loops, pending=state.pending, broken=state.broken
    )
    return ", ".join([*words, count[0]] if count else words)


def _skip_words(row: data.Row) -> str:
    return next((chip.text for chip in row.chips if chip.key == "skip"), "")


def _run_cell(column: Column) -> Cell:
    """The profile's phase, and what else it sets for the whole run."""
    if column.sequence.error:
        return Cell(words=NOT_LOADED, title=column.sequence.error, warn=True)
    phase = str(column.sequence.laid.written.get("test_phase") or "")
    found = [c for c in column.sequence.changes if not c.step]
    words = [phase] if phase else []
    words += [f"{c.label} {c.now}" for c in found if c.field != "test_phase" and not c.note]
    return _cell(words, found, changed=any(not c.note for c in found))


def _step_cell(base: data.Sequence, column: Column, name: str, state: State) -> Cell:
    """What the profile changes of a step, in the words of its own tab."""
    if column.sequence.error:
        return Cell(title=column.sequence.error)
    row, before = column.sequence.rows[name], base.rows[name]
    count = data.layer_count(
        row,
        before,
        column.counts.get(name),
        state.counts.get(name),
        pending=state.pending,
        broken=column.broken,
        base_broken=state.broken,
    )
    counted = count.text if count is not None and count.was else ""
    found = [c for c in column.sequence.changes if c.step == name]
    words = []
    if (skip := _skip_words(row)) != _skip_words(before):
        words.append(skip or "runs")
    for change in found:
        if change.note or change.field == "skip":
            continue
        if change.key != change.step:  # a step inside a call, which has no row
            words.append(f"{change.label} {change.now}")
        elif change.field == "limits":
            words.append(change.now)
        elif change.field == "sweeps":
            now = "no sweep" if change.now == "none" else change.now
            words.append("" if counted else now)
        elif change.field == "retry":
            words.append("no retry" if change.now == "no" else f"retry {change.now}")
        else:
            words.append(f"{change.label} {change.now}")
    words = [w for w in [*words, counted] if w]
    return _cell(words, found, changed=bool(words))


def _cell(words: list[str], found: list[data.Change], *, changed: bool) -> Cell:
    said = ", ".join(words)
    noted = [f"{c.label}: {c.note}" for c in found if c.note]
    title = ", ".join(x for x in (said, *noted) if x) or "follows the sequence"
    return Cell(words=said if changed else "·", title=title, changed=changed)
