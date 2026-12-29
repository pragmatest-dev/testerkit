"""The params of a step and of the whole sequence, as lines of the Params tab. No UI code
here.

A param is one value sent as it is. A sweep repeats a step: a swept name has no value here.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, ValidationError

from testerkit.cli.validate import given_by_profile
from testerkit.execution.sequence import (
    CodeLayers,
    NameLevel,
    is_output_ref,
    resolve_names,
    swept_names,
)
from testerkit.execution.test_source import TestFunction, arguments_of
from testerkit.models.test_config import SweepEntry
from testerkit.ui.editor.project import folder_contents
from testerkit.ui.editor.values import as_list, as_map, as_typed
from testerkit.ui.pages.sequences.limits import IN_TEST

if TYPE_CHECKING:
    from testerkit.ui.pages.sequences.editor_data import Sequence


class ParamLine(BaseModel):
    """One argument of a step's test or called sequence, or one param of the sequence."""

    model_config = ConfigDict(frozen=True)

    name: str
    text: str = ""
    """What the field holds: empty when the file gives no value."""
    default: str = ""
    """What holds without a value."""
    needs: bool = False
    swept: bool = False
    said: str = ""
    """What stands in place of the field."""
    linked: bool = False
    """The value is that of a sequence param."""
    answered: bool = False
    """The value is what a question was answered."""
    reset: bool = False
    """The file's value can be taken out, so the default holds again."""
    note: str = ""
    offers: list[tuple[str, str]] = []
    """What the field offers: the text to type, and what it is."""
    used_by: list[str] = []
    """For a sequence param: what reads it."""


_ANSWER = "answer of "


def answer_text(question: str) -> str:
    """How the answer of a question is shown, and typed."""
    return f"{_ANSWER}{question}"


def offering(lines: list[ParamLine]) -> str:
    """What the fields of these lines offer, in one line; empty when they offer nothing."""
    offered = [text for line in lines for text, _ in line.offers]
    kinds = []
    if any(not text.startswith(_ANSWER) for text in offered):
        kinds.append("the sequence’s params")
    if any(text.startswith(_ANSWER) for text in offered):
        kinds.append("earlier answers")
    return f"A field offers {' and '.join(kinds)}." if kinds else ""


class Params(BaseModel):
    lines: list[ParamLine] = []
    note: str = ""
    """Why the lines may not be all of them."""


def _link(value: Any) -> str:
    """The sequence param a value links to; empty for any other value."""
    return str(value["param"]) if isinstance(value, dict) and set(value) == {"param"} else ""


def _refs(value: Any) -> Iterator[str]:
    """Every ``{param: name}`` anywhere in a value of the file."""
    if name := _link(value):
        yield name
    elif isinstance(value, dict):
        for item in value.values():
            yield from _refs(item)
    elif isinstance(value, list):
        for item in value:
            yield from _refs(item)


def swept_keys(layers: Any) -> set[str]:
    return {str(name) for layer in as_list(layers) for name in as_map(layer)}


def users(sequence: Sequence, param: str) -> list[str]:
    """What in the sequence reads the param: steps by name, then the whole sequence's parts."""
    found = [name for name, step in sequence.steps.items() if param in _refs(step)]
    whole = {key: sequence.all[key] for key in ("limits", "mocks", "prompts", "sweeps")
             if key in sequence.all}  # fmt: skip
    used = [key for key, value in whole.items() if param in _refs(value)]
    if param in swept_keys(whole.get("sweeps")) and "sweeps" not in used:
        used.append("sweeps")
    return found + [f"the whole sequence's {key}" for key in used]


def suggested(sequence: Sequence) -> list[str]:
    """The arguments of what the steps run that the sequence declares no param for."""
    found: set[str] = set()
    for held in {_runs(step): step for step in sequence.steps.values()}.values():
        if "sequence" in held:
            found |= set(as_map((_called(sequence, held) or {}).get("params")))
        elif function := sequence.function(_runs(held)):
            roles = {*sequence.project.roles, *as_list(sequence.all.get("roles"))}
            found |= {
                a.name
                for a in arguments_of(function, sequence.ws.root, station_roles=roles)
                if a.kind in ("value", "unknown")
            }
    return sorted(found - set(as_map(sequence.all.get("params"))))


def _runs(held: dict[str, Any]) -> str:
    """The test, action or sequence a step runs."""
    return str(held.get("test") or held.get("action") or held.get("sequence") or "")


def _called(sequence: Sequence, held: dict[str, Any]) -> dict[str, Any] | None:
    with sequence.ws.reading():
        return folder_contents(sequence.ws, "sequences").get(str(held["sequence"]))


def called_limit(sequence: Sequence, step: str) -> str | None:
    """The time limit a call step gets from the file it calls, and which file, when the step
    states none. A call under `cleanup:` gets none."""
    held = sequence.steps[step]
    if "timeout_seconds" in held or sequence.rows[step].section == "cleanup":
        return None
    limit = (_called(sequence, held) or {}).get("timeout_seconds")
    if not isinstance(limit, int | float):
        return None
    return f"{limit:g} (from {held['sequence']})"


def shown_value(value: Any) -> str:
    """A value of a step's ``params:`` as the Params tab shows it."""
    if link := _link(value):
        return link
    if is_output_ref(value):
        return answer_text(value["output"])
    return as_typed(value)


def default_of(sequence: Sequence, step: str, name: str) -> Any:
    """The value the argument of a step has without one in the file; ``None`` when none."""
    held = sequence.steps[step]
    if "sequence" in held:
        return as_map((_called(sequence, held) or {}).get("params")).get(name)
    function = sequence.function(_runs(held))
    if function is None:
        return None
    value = sequence.layers(held).params.get(name)
    if value is None:
        value = next((a.default for a in function.arguments if a.name == name), None)
    return value


def known_default(sequence: Sequence, name: str) -> Any:
    """The value the first step that states a default for the argument gives it; ``None``
    when none does."""
    for step, held in sequence.steps.items():
        if "prompt" in held:
            continue
        if (value := default_of(sequence, step, name)) is not None:
            return value
    return None


def sequence_params(sequence: Sequence) -> list[ParamLine]:
    swept = swept_keys(sequence.all.get("sweeps"))
    return [
        ParamLine(
            name=name,
            text="" if value is None else as_typed(value),
            swept=name in swept,
            needs=value is None and name not in swept,
            used_by=users(sequence, name),
        )
        for name, value in as_map(sequence.all.get("params")).items()
    ]


def step_params(sequence: Sequence, step: str) -> Params:
    """The lines of one step, in the order of the code or of the called file. Fixtures and
    station roles are not params and have no line."""
    held = sequence.steps[step]
    if "sequence" in held:
        return _call(sequence, held)
    if "prompt" in held:
        return Params()
    return _code(sequence, step, held)


def _line(
    sequence: Sequence,
    name: str,
    written: dict[str, Any],
    questions: list[str] | None = None,
    **more: Any,
) -> ParamLine:
    """A line with what the step's ``params:`` hold for the name. ``questions`` are those
    whose answer the argument can take."""
    words = as_map(sequence.all.get("params"))
    answers = [answer_text(question) for question in questions or []]
    if not more.get("swept"):
        more["offers"] = [(word, "whole sequence") for word in words]
        more["offers"] += [(answer, "") for answer in answers]
    if name not in written:
        return ParamLine(name=name, **more)
    value = written[name]
    if more.get("swept"):
        return ParamLine(name=name, **more)
    linked = _link(value) in words
    answered = not linked and is_output_ref(value)
    if linked:
        text = _link(value)
    elif answered:
        text = answer_text(value["output"])
    else:
        text = as_typed(value, [*words, *answers])
    return ParamLine(name=name, text=text, linked=linked, answered=answered, reset=True, **more)


def questions(sequence: Sequence, step: str) -> list[str]:
    """The earlier questions that are asked once. Only a test or an action takes an
    answer."""
    held = sequence.steps[step]
    if "test" not in held and "action" not in held:
        return []
    return [
        name
        for name in sequence.earlier(step)
        if "prompt" in sequence.steps[name] and not sequence.steps[name].get("sweeps")
    ]


def resolved_sweeps(code: CodeLayers, held: dict[str, Any]) -> set[str]:
    """The names a run sweeps: the step's sweeps and the test's own, less those a value takes
    out."""
    written = as_map(held.get("params"))
    try:
        own = (
            [SweepEntry.model_validate(layer) for layer in as_list(held.get("sweeps"))]
            if "sweeps" in held
            else None
        )
    except ValidationError:
        return swept_keys(held.get("sweeps"))  # the check says what is wrong
    names = resolve_names(
        [NameLevel(code.params, code.sweeps or None), NameLevel(written, own)], code.parametrize
    )
    return swept_names(names.sweeps) | swept_names(names.parametrize)


def _code(sequence: Sequence, step: str, held: dict[str, Any]) -> Params:
    written = as_map(held.get("params"))
    function: TestFunction | None = sequence.function(_runs(held))
    if function is None or not function.signature_read:
        lines = [_line(sequence, name, written) for name in written]
        note = "The test's code cannot be read, so only the values in the file are listed."
        return Params(lines=lines, note=note)
    code = sequence.layers(held)
    swept = resolved_sweeps(code, held)
    roles = as_map(held.get("roles"))
    arguments = arguments_of(
        function,
        sequence.ws.root,
        given={*written, *swept, *code.params},
        roles=roles,
        station_roles={*sequence.project.roles, *as_list(sequence.all.get("roles"))},
    )
    profile, held_by = sequence.given_by
    given = given_by_profile(held_by, sequence.id).get(step, set())
    asked = questions(sequence, step)
    lines = []
    for argument in arguments:
        name = argument.name
        if name in roles:
            lines.append(ParamLine(name=name, said=f"set by `roles:` to {roles[name]}"))
            continue
        if argument.kind in ("fixture", "role") and name not in swept:
            continue
        default = argument.default_text or ""
        # a marker that cannot be read may give the value, or sweep the argument
        unread = [code.unread.get("params"), code.unread.get("parametrize")]
        if "sweeps" not in held:
            unread.append(code.unread.get("sweeps"))
        if name not in written and any(where is not None for where in unread):
            default = IN_TEST
        elif name in code.params:
            default = as_typed(code.params[name])
        elif argument.default is not None:
            default = as_typed(argument.default, as_map(sequence.all.get("params")))
        elif name in given:
            default = f"set by profile {profile}"
        needs = (
            argument.kind == "unknown"
            and not code.partial
            and name not in {*written, *swept, *code.params, *given}
        )
        lines.append(
            _line(
                sequence,
                name,
                written,
                default=default,
                needs=needs,
                swept=name in swept,
                questions=asked,
            )
        )
    listed = {a.name for a in arguments}
    lines += [
        _line(sequence, name, written, asked, note=f"The test has no argument `{name}`.")
        for name in written
        if name not in listed
    ]
    note = "The test's code can only be read in part." if code.partial else ""
    return Params(lines=lines, note=note)


def _call(sequence: Sequence, held: dict[str, Any]) -> Params:
    """The declared params of the called file, with their values as defaults."""
    written = as_map(held.get("params"))
    called = _called(sequence, held)
    if called is None:
        lines = [_line(sequence, name, written) for name in written]
        note = "The called sequence cannot be read, so only the values in the file are listed."
        return Params(lines=lines, note=note)
    own = swept_keys(held.get("sweeps"))
    swept = own | (swept_keys(called.get("sweeps")) - set(written))
    declared = as_map(called.get("params"))
    lines = [
        _line(
            sequence,
            name,
            written,
            default="" if value is None else as_typed(value),
            needs=value is None and name not in {*written, *swept},
            swept=name in swept,
        )
        for name, value in declared.items()
    ]
    lines += [
        _line(sequence, name, written, note=f"The called sequence declares no param `{name}`.")
        for name in written
        if name not in declared
    ]
    return Params(lines=lines)
