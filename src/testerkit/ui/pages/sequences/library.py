"""What can be added to a sequence. No UI code here.

The tests and actions are read from the project's test files; nothing is run.
"""

from __future__ import annotations

from collections.abc import Sequence as Listed
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict

from testerkit import store
from testerkit.execution.test_source import (
    TestFunction,
    TestSource,
    fixture_names,
    visible_fixtures,
)
from testerkit.ui.editor.project import folder_contents
from testerkit.ui.editor.values import as_list, as_map

if TYPE_CHECKING:
    from testerkit.ui.pages.sequences.editor_data import Sequence

_LISTS = ("setup", "steps", "main", "cleanup")

OfferKind = Literal["test", "action", "call", "prompt"]


class Offer(BaseModel):
    """One thing a step can run, or ask."""

    model_config = ConfigDict(frozen=True)

    kind: OfferKind
    name: str
    ref: str = ""
    """What the step's key says: ``file::function``, or a sequence's name."""
    doc: str = ""
    used: int = 0
    """How many steps of this sequence run it."""
    listed: bool = True
    """Whether the list shows it unsearched."""


QUESTION = Offer(kind="prompt", name="question", doc="confirm, choose, type")


def offers(sequence: Sequence) -> list[Offer]:
    """Everything that can be added to the sequence, tests first, then actions, sequences
    and the question."""
    ws = sequence.ws
    used: dict[str, int] = {}
    for step in sequence.steps.values():
        for key in ("test", "action", "sequence"):
            if key in step:
                used[str(step[key])] = used.get(str(step[key]), 0) + 1
    with ws.reading():
        sequences = folder_contents(ws, "sequences")
        loaded = {s.id for s in store.scan_sequences(project_root=ws.root).items}
    actions = {
        str(as_map(s).get("action"))
        for content in sequences.values()
        for word in _LISTS
        for s in as_list(content.get(word))
        if "action" in as_map(s)
    }
    roles = {*sequence.project.roles, *as_list(sequence.all.get("roles"))}
    tests, plain = _code(sequence, roles, actions, used)
    return [*tests, *plain, *_calls(sequence, sequences, loaded, used), QUESTION]


def _code(
    sequence: Sequence, roles: set[str], actions: set[str], used: dict[str, int]
) -> tuple[list[Offer], list[Offer]]:
    """The tests and the plain functions of ``tests/**/test_*.py``."""
    root = sequence.ws.root
    tests: list[Offer] = []
    plain: list[Offer] = []
    for path in sorted((root / "tests").rglob("test_*.py")):
        try:
            source = TestSource(path)
        except (OSError, SyntaxError, ValueError):
            continue  # the check of a step that runs it says so
        file = path.relative_to(root).as_posix()
        seen: dict[str | None, frozenset[str]] = {}
        own = fixture_names(source.tree.body)
        for found in source.functions:
            if found.conditional or _is_fixture(source, found, own):
                continue
            name = found.name
            ref = f"{file}::{found.class_name + '::' if found.class_name else ''}{name}"
            common = {"ref": ref, "doc": found.doc, "used": used.get(ref, 0)}
            if name.startswith("test_"):
                if found.class_name is None or found.class_name.startswith("Test"):
                    tests.append(Offer(kind="test", name=name.removeprefix("test_"), **common))
                continue
            if found.class_name or name.startswith(("_", "pytest_")):
                continue
            if found.class_name not in seen:
                seen[found.class_name] = visible_fixtures(source, found.class_name, root)
            takes = {a.name for a in found.arguments if a.default_text is None}
            listed = ref in actions or bool(takes & (seen[found.class_name] | roles))
            plain.append(Offer(kind="action", name=name, listed=listed, **common))
    return tests, plain


def _is_fixture(source: TestSource, found: TestFunction, names: set[str]) -> bool:
    if found.class_name is not None:
        owner = next(c for c in source.classes if c.name == found.class_name)
        names = fixture_names(owner.body)
    return found.name in names


def _calls(
    sequence: Sequence,
    sequences: dict[str, dict],
    loaded: set[str],
    used: dict[str, int],
) -> list[Offer]:
    """The sequences of the same folder that load and do not lead back to this one."""
    here = store.definition_path("sequence", sequence.id, sequence.ws.root)[0].parent
    found = []
    for name, content in sequences.items():
        if name == sequence.id or (name not in loaded):
            continue
        if store.definition_path("sequence", name, sequence.ws.root)[0].parent != here:
            continue
        if _reaches(name, sequence.id, sequences):
            continue
        doc = str(content.get("description") or "").partition("\n")[0]
        found.append(Offer(kind="call", name=name, ref=name, doc=doc, used=used.get(name, 0)))
    return found


def _reaches(start: str, goal: str, sequences: dict[str, dict]) -> bool:
    seen, todo = set(), [start]
    while todo:
        content = sequences.get(todo.pop(), {})
        for word in _LISTS:
            for step in as_list(content.get(word)):
                called = str(as_map(step).get("sequence") or "")
                if called == goal:
                    return True
                if called and called not in seen:
                    seen.add(called)
                    todo.append(called)
    return False


def matching(found: Listed[Offer], query: str) -> list[Offer]:
    """What the list shows: everything listed, or for a search everything whose name or grey
    text holds it."""
    query = query.strip().lower()
    if not query:
        return [o for o in found if o.listed]
    return [o for o in found if query in f"{o.name} {o.doc}".lower()]
