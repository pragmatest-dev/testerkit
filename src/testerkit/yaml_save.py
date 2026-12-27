"""Writing a definition file: patch what changes, check the version, replace in one step (Y256).

``store.py`` is the only caller. It hands in every way of reading and writing YAML
(:class:`YamlText`, the loaders), so this module works on text, positions and node trees.
"""

from __future__ import annotations

import copy
import difflib
import hashlib
import json
import os
import re
import shutil
import textwrap
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import uuid4

import yaml
from pydantic import BaseModel, RootModel

from testerkit.config_errors import ConfigError
from testerkit.data._catalog_keys import is_plain_file_name
from testerkit.models.definition_files import SaveResult

# PyYAML reads YAML 1.1, where a number with an exponent needs both a dot and a signed exponent,
# so `1e6` would be text. YAML 1.2 reads it as a number.
EXPONENT_NUMBER = re.compile(r"^[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)[eE][-+]?[0-9]+$")


class NumberLoader(yaml.SafeLoader):
    """``SafeLoader`` that reads a number with an exponent as a number."""


class NumberDumper(yaml.SafeDumper):
    """``SafeDumper`` that quotes text which :class:`NumberLoader` would read as a number."""


for _yaml_class in (NumberLoader, NumberDumper):
    _yaml_class.add_implicit_resolver(
        "tag:yaml.org,2002:float", EXPONENT_NUMBER, list("-+0123456789.")
    )


class StaleVersionError(ConfigError):
    """The file changed, or is gone, since the caller read it; nothing was written."""


class UnwritableChangeError(ConfigError):
    """The file loads, but this change is not written to it."""


@dataclass(frozen=True)
class YamlText:
    """How YAML text is read and written, supplied by the store."""

    load: Callable[[str, Path], Any]
    """The data the text of a file holds."""
    parses_as: Callable[[str, Any], bool]
    """Whether a snippet loads as the given data."""
    dump_scalar: Callable[[Any], str]
    """A number, boolean or date as a file writes it."""
    block_keys: frozenset[str]
    """The keys whose maps are written one line for each entry, unless the file does otherwise."""
    dump_document: Callable[[dict[str, Any]], str]
    """A whole new document."""


# =============================================================================
# What a model states
# =============================================================================


def dump_facts(model: BaseModel, **options: Any) -> dict[str, Any]:
    """``model_dump`` without the fields that are ``None``, keeping the ``None`` entries of maps.

    A field that is ``None`` is not stated. A map entry that is ``null`` (a profile's limit,
    ``mock_config``) is content.
    """
    return _drop_empty_fields(model.model_dump(**options), model)


def _drop_empty_fields(data: Any, value: Any) -> Any:
    if isinstance(value, RootModel):
        value = value.root
    if isinstance(data, dict):
        if isinstance(value, BaseModel):
            return {
                k: _drop_empty_fields(v, getattr(value, k, None))
                for k, v in data.items()
                if v is not None
            }
        held = value if isinstance(value, Mapping) else {}
        return {k: _drop_empty_fields(v, held.get(k)) for k, v in data.items()}
    if isinstance(data, list):
        items = value if isinstance(value, (list, tuple)) else [None] * len(data)
        return [_drop_empty_fields(d, v) for d, v in zip(data, items, strict=False)]
    return data


# =============================================================================
# Which keys of a file a model change touches
# =============================================================================


def write_differences(
    doc: dict[str, Any],
    current: Mapping[str, Any],
    new: Mapping[str, Any],
    *,
    key: str | None = None,
    keyed_maps: tuple[str, ...] = (),
    base: Mapping[str, Any] | None = None,
    keyed: bool = False,
    full: Mapping[str, Any] | None = None,
) -> None:
    """Set in *doc*, a file's data, only the keys where *new* differs from *current*.

    *full* is *new* with its defaults: a key the file states, now back at its default,
    is set to it rather than removed.

    The same rules as :func:`_sparse_definition_data`. A key the file does not hold (an
    inherited role, a new key) is written whole. A key that is gone is deleted from the file,
    unless the *base* holds it: then it is set to ``null`` so the removal survives a reload (a
    plain top-level key, or an entry of a keyed map: *keyed*, set for each of *keyed_maps*;
    a keyed map emptied altogether removes each of its entries). A key inside an entry the
    file holds is deleted: the entry replaces the base's whole.
    """
    if key is None:
        # A keyed map the model emptied removes its entries one by one, never as a whole.
        new = {**{m: {} for m in keyed_maps if m in current and m not in new}, **new}
    for name, value in new.items():
        if name not in doc:
            if key is None and name in keyed_maps and isinstance(value, dict):
                # An inherited keyed map: only the entries that changed, removed ones as null.
                was: Mapping[str, Any] = current.get(name) or {}
                changed = {k: v for k, v in value.items() if was.get(k) != v}
                changed |= {k: None for k in was if k not in value}
                if changed:
                    doc[name] = changed
            elif name not in current or current[name] != value:
                doc[name] = value
            continue
        old = current.get(name)
        if old == value:
            continue
        held = doc[name]
        now = (full or {}).get(name)
        if isinstance(value, dict) and isinstance(held, dict) and isinstance(old, dict):
            is_keyed = key is None and name in keyed_maps
            write_differences(
                held,
                old,
                value,
                key=name,
                base=(base or {}).get(name) if is_keyed else None,
                keyed=is_keyed,
                full=now if isinstance(now, dict) else None,
            )
        elif (
            isinstance(value, list)
            and isinstance(held, list)
            and isinstance(old, list)
            and len(held) == len(old)
        ):
            doc[name] = _list_differences(name, held, old, value, now)
        else:
            doc[name] = value
    for name in current:
        if name in new:
            continue
        inherited = (keyed or key is None) and (base or {}).get(name) is not None
        if name in doc:
            if (full or {}).get(name) is not None and not keyed:
                doc[name] = (full or {})[name]
            elif inherited:
                doc[name] = None
            else:
                del doc[name]
        elif inherited:
            doc[name] = None  # the file does not state it, but the base does: null removes it


def _list_differences(
    name: str, held: list[Any], old: list[Any], new: list[Any], full: Any
) -> list[Any]:
    """The list a file should hold: an item that did not change stays as the file has it,
    and a changed one keeps what of its own did not change."""
    result: list[Any] = []
    for index, (item, was) in enumerate(zip(new, _match_items(old, new)[0], strict=True)):
        if was is None:
            result.append(item)
        elif _same(old[was], item):
            result.append(held[was])
        elif all(isinstance(x, dict) for x in (item, old[was], held[was])):
            entry = copy.deepcopy(held[was])
            write_differences(entry, old[was], item, key=name, full=full[index] if full else None)
            result.append(entry)
        else:
            result.append(item)
    return result


# =============================================================================
# Plain data
# =============================================================================


def check_definition_id(entity_id: str) -> None:
    """Refuse an id that is not a plain file name: it could reach a file that was not checked."""
    plain = is_plain_file_name(entity_id) and not entity_id.startswith(("_", "."))
    if not plain or ".." in entity_id:
        raise UnwritableChangeError(
            problem=f"{entity_id!r} is not a usable id; nothing was written",
            fix=(
                "use a plain file name: no '/', '\\', '..' or drive letter, "
                "and no leading '_' or '.'"
            ),
        )


def _plain(value: Any) -> Any:
    """*value* as the plain types a YAML file loads as."""
    if isinstance(value, Mapping):
        return {_plain(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, Enum):
        return _plain(value.value)
    for kind in (bool, int, float, str):
        if isinstance(value, kind):
            return kind(value)
    return value


def _same(first: Any, second: Any) -> bool:
    """Equality where ``true`` is not ``1``."""
    if isinstance(first, bool) != isinstance(second, bool):
        return False
    if isinstance(first, Mapping) and isinstance(second, Mapping):
        return first.keys() == second.keys() and all(_same(v, second[k]) for k, v in first.items())
    if isinstance(first, (list, tuple)) and isinstance(second, (list, tuple)):
        return len(first) == len(second) and all(map(_same, first, second))
    return bool(first == second)


def _canonical(value: Any) -> str:
    """One text per value, whatever the order of its keys."""
    if isinstance(value, Mapping):
        return "{" + ",".join(sorted(f"{k!r}:{_canonical(v)}" for k, v in value.items())) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(map(_canonical, value)) + "]"
    return repr(value)


def _match_items(old: Sequence[Any], new: Sequence[Any]) -> tuple[list[int | None], list[int]]:
    """For each item of *new*, the index of the item of *old* it is, or ``None`` if added;
    and the items of *old* that could be any of several.

    Equal items match first, wherever they moved to, then items with the same ``name``.
    Between the same two matched neighbours (or the ends of the list), one item left of
    each list is the same item, changed. Several there, with at least one on each side,
    stay unmatched and are returned: nothing says which became which.
    """
    matched: list[int | None] = [None] * len(new)
    free = list(range(len(old)))

    def take(index: int, fits: Callable[[Any], bool]) -> None:
        for candidate in free:
            if fits(old[candidate]):
                matched[index] = candidate
                free.remove(candidate)
                return

    # What stayed in order first, so that of two equal items each keeps its own place.
    in_order = difflib.SequenceMatcher(
        a=[_canonical(x) for x in old], b=[_canonical(x) for x in new], autojunk=False
    )
    for block in in_order.get_matching_blocks():
        for offset in range(block.size):
            matched[block.b + offset] = block.a + offset
            free.remove(block.a + offset)
    for index, item in enumerate(new):
        if matched[index] is None:
            take(index, lambda was, item=item: _same(was, item))
    for index, item in enumerate(new):
        if matched[index] is None and isinstance(item, Mapping) and "name" in item:
            take(
                index,
                lambda was, item=item: (
                    isinstance(was, Mapping) and "name" in was and was["name"] == item["name"]
                ),
            )
    return matched, _pair_between_neighbours(matched, free, len(old))


def _pair_between_neighbours(
    matched: list[int | None], free: list[int], old_count: int
) -> list[int]:
    """Match the one unmatched old and the one unmatched new item between two neighbours,
    in place; return the unmatched old items where there are several to choose from."""
    used = [x for x in matched if x is not None]
    old_gaps: dict[tuple[int, int], list[int]] = {}
    for index in free:
        gap = (
            max((u for u in used if u < index), default=-1),
            min((u for u in used if u > index), default=old_count),
        )
        old_gaps.setdefault(gap, []).append(index)
    new_gaps: dict[tuple[int, int], list[int]] = {}
    for index, was in enumerate(matched):
        if was is None:
            gap = (
                next((x for x in reversed(matched[:index]) if x is not None), -1),
                next((x for x in matched[index + 1 :] if x is not None), old_count),
            )
            new_gaps.setdefault(gap, []).append(index)
    unsure: list[int] = []
    for gap, added in new_gaps.items():
        gone = old_gaps.get(gap, [])
        if len(gone) == 1 and len(added) == 1:
            matched[added[0]] = gone[0]
        else:
            unsure += gone
    return unsure


# =============================================================================
# Editing text in place: change only the lines a save changes
# =============================================================================
#
# ``patch_yaml`` takes the text of a file and the data it should hold, and returns the
# text with only the differing parts replaced. Comments, key order, quoting, indentation
# and every untouched line are the file's own.


_Edit = tuple[int, int, str]

# The dashes that open a list item's line.
_DASHES = re.compile(r"[ \t]*(?:-(?:[ \t]+|(?=\r?\n|\Z)))+")


def _apply_edits(text: str, edits: list[_Edit], offset: int = 0) -> str:
    """*text*, which starts at *offset* of the file, with the file-position *edits* applied."""
    done = len(text) + offset
    # Of two insertions at one place the first recorded (the more deeply nested) comes first.
    order = sorted(enumerate(edits), key=lambda e: (e[1][0], e[1][1], e[0]), reverse=True)
    for _, (start, end, replacement) in order:
        if end > done:
            raise ValueError("overlapping edits")
        text = text[: start - offset] + replacement + text[end - offset :]
        done = start
    return text


class _YamlPatch:
    """One patch of one file's text; see :func:`patch_yaml`."""

    def __init__(self, text: str, path: Path, codec: YamlText) -> None:
        self.text = text
        self.path = path
        self.codec = codec
        self.loader = NumberLoader(text)
        self.root = self.loader.get_single_node()
        # Reading a value rewrites the merge keys below it, so values come from one copy of
        # the tree; the loader keeps each value it has read.
        self.copies: dict[int, Any] = {}
        copy.deepcopy(self.root, self.copies)
        self.edits: list[_Edit] = []
        self.offset = 0  # how far the file indents a list below its key
        self.bracketed = 0  # how many one-line maps or lists enclose what is being written

    # --- positions -----------------------------------------------------------

    def value(self, node: yaml.Node) -> Any:
        """What *node* holds, for comparing only: the same object each time."""
        return self.loader.construct_object(self.copies[id(node)], deep=True)

    def line_start(self, index: int) -> int:
        return self.text.rfind("\n", 0, index) + 1

    def line_end(self, index: int) -> int:
        """Just past the newline ending the line of *index*, or the end of the text."""
        found = self.text.find("\n", index)
        return len(self.text) if found < 0 else found + 1

    def line(self, start: int) -> str:
        return self.text[start : self.line_end(start)]

    def column(self, index: int) -> int:
        return index - self.line_start(index)

    def end(self, node: yaml.Node) -> int | None:
        """Just past the last character of *node*; ``None`` for a value left empty."""
        start, stop = node.start_mark.index, node.end_mark.index
        if isinstance(node, yaml.ScalarNode):
            if start == stop:
                return None
            return len(self.text[:stop].rstrip()) if node.style in ("|", ">") else stop
        if isinstance(node, yaml.CollectionNode) and node.flow_style:
            return stop
        ends: list[int] = []
        if isinstance(node, yaml.MappingNode):
            for key, value in node.value:
                ends.append(self.end(value) or self.text.index(":", key.end_mark.index) + 1)
        else:
            for item in node.value:
                ends.append(self.end(item) or self.dash(item) + 1)
        return max(ends)

    def dash(self, item: yaml.Node) -> int:
        """The position of the ``-`` that opens *item*; a ``-`` in a comment is not one."""
        start = item.start_mark.index
        line = self.line_start(start)
        found = _DASHES.match(self.text[line:start])
        while found is None:
            if not line:
                raise ValueError("no list dash")
            line = self.line_start(line - 1)
            found = _DASHES.match(self.line(line))
        return line + found.group().rindex("-")

    # --- which lines belong to an entry -------------------------------------

    def is_comment_or_blank(self, start: int) -> bool:
        stripped = self.line(start).strip()
        return not stripped or stripped.startswith("#")

    def indent(self, start: int) -> int:
        line = self.line(start)
        return len(line) - len(line.lstrip())

    def lead(self, first: int, floor: int) -> int:
        """Where the entry starting at *first* begins: the comments above it are its own.

        Blank lines do not part a comment from the entry below it. Below a previous entry
        (which ends at *floor*) the deeper-indented comments are that entry's; at the top of
        the file the opening comment, set off by a blank line, is the file's.
        """
        column = self.column(first)
        start = position = self.line_start(first)
        while position > floor:
            above = self.line_start(position - 1)
            if not self.is_comment_or_blank(above):
                break
            position = above
        if floor:
            while position < start and (
                not self.line(position).strip() or self.indent(position) > column
            ):
                position = self.line_end(position)
        elif not position:
            while position < start and self.line(position).strip():
                position = self.line_end(position)
        while position < start and not self.line(position).strip():
            position = self.line_end(position)
        return position

    def tail(self, end: int, column: int, *, past_blanks: bool) -> int:
        """Just past the comments indented deeper than *column* below the line ending at *end*."""
        position = end
        while position < len(self.text):
            stripped = self.line(position).strip()
            if stripped.startswith("#") and self.indent(position) > column:
                end = self.line_end(position)
            elif stripped or not past_blanks:
                break
            position = self.line_end(position)
        return end

    def spans(self, entries: list[tuple[int, int]], *, mapping: bool) -> list[tuple[int, int]]:
        """The lines of each entry, given as (first, last) positions, with its comments.

        Every comment between two entries belongs to one of them. After the last entry of a
        list, a comment set off by a blank line stays at the end of the list.
        """
        ends = [self.line_end(last) for _, last in entries]
        leads = [
            self.lead(first, ends[index - 1] if index else 0)
            for index, (first, _) in enumerate(entries)
        ]
        spans = []
        for index, start in enumerate(leads[:-1]):
            end = leads[index + 1]
            while end > ends[index] and not self.line(self.line_start(end - 1)).strip():
                end = self.line_start(end - 1)
            spans.append((start, end))
        column = self.column(entries[-1][0])
        spans.append((leads[-1], self.tail(ends[-1], column, past_blanks=mapping)))
        return spans

    def comments_in(self, start: int, end: int, node: yaml.Node) -> bool:
        """Whether the text from *start* to *end*, which holds *node*, holds a comment."""
        left = start
        rest: list[str] = []
        for first, last in sorted(self._scalar_spans(node)):
            rest.append(self.text[left : max(left, first)])
            left = max(left, last)
        rest.append(self.text[left:end])
        return any("#" in part for part in rest)

    def _scalar_spans(self, node: yaml.Node) -> Iterator[tuple[int, int]]:
        """Where a ``#`` below *node* is text: inside its scalars. The line that opens a
        block scalar is not text, so a comment there counts."""
        if isinstance(node, yaml.ScalarNode):
            start, end = node.start_mark.index, node.end_mark.index
            if node.style in ("|", ">"):
                start = self.line_end(start)
            yield start, end
        elif isinstance(node, yaml.MappingNode):
            for key, value in node.value:
                yield from self._scalar_spans(key)
                yield from self._scalar_spans(value)
        else:
            for item in node.value:
                yield from self._scalar_spans(item)

    def refuse_unsure(self, item: yaml.Node) -> UnwritableChangeError:
        return UnwritableChangeError(
            file=self.path,
            line=item.start_mark.line + 1,
            problem=(
                "several list items changed at once and this one holds comments, so which "
                "new item gets them is unknown; nothing was written"
            ),
            fix="make the changes in separate saves",
        )

    # --- rendering -----------------------------------------------------------

    def scalar(self, value: Any, *, quote: str | None, flow: bool) -> str:
        if value is None:
            return "null"
        if not isinstance(value, str):
            return self.codec.dump_scalar(value)
        if quote is None and value == value.strip() and "\n" not in value:
            probe = f"[{value}]" if flow else f"k: {value}"
            if self.codec.parses_as(probe, [value] if flow else {"k": value}):
                return value
        if quote == "'" and "\n" not in value:
            return "'" + value.replace("'", "''") + "'"
        return json.dumps(value, ensure_ascii=False)

    # --- new content, in the style of what stands beside it -----------------
    #
    # ``like`` are the nodes that already hold the same thing (the same key of another
    # entry, or the other entries of this map or list); ``near`` are all its siblings.

    def name(self, key: Any) -> str:
        return self.scalar(key, quote=None, flow=True)

    def quote_for(self, value: Any, nodes: Sequence[yaml.Node]) -> str | None:
        """The quote the neighbours would put around ``value``: theirs when it needs one,
        else only when they quote what does not."""
        needed = isinstance(value, str) and not self.codec.parses_as(f"k: {value}", {"k": value})
        for node in nodes:
            if isinstance(node, yaml.ScalarNode) and node.style in ("'", '"'):
                if needed or self.codec.parses_as(f"k: {node.value}", {"k": node.value}):
                    return node.style
        return None

    def flowed(self, value: Any, like: Sequence[yaml.Node], key: Any = None) -> bool:
        """Whether ``value``, a map or list, is written on one line: as the last neighbour
        that holds something is, else a short one (a map of at most two settings)."""
        shown = [n for n in like if isinstance(n, yaml.CollectionNode) and n.value]
        if shown:
            return bool(shown[-1].flow_style)
        if isinstance(value, dict) and key in self.codec.block_keys:
            return False
        items = list(value.values()) if isinstance(value, dict) else value
        limit = 2 if isinstance(value, dict) else 8
        return len(items) <= limit and not any(isinstance(v, (dict, list)) for v in items)

    def inline(self, value: Any, like: Sequence[yaml.Node], near: Sequence[yaml.Node]) -> str:
        """``value`` as it stands on one line."""
        if isinstance(value, dict):
            maps = [n for n in like if isinstance(n, yaml.MappingNode)]
            beside = [v for m in maps for _, v in m.value]
            pairs = (
                f"{self.name(k)}: {self.inline(v, _under(maps, k), beside)}"
                for k, v in value.items()
            )
            return "{" + ", ".join(pairs) + "}"
        if isinstance(value, list):
            items = [i for n in like if isinstance(n, yaml.SequenceNode) for i in n.value]
            return "[" + ", ".join(self.inline(v, items, items) for v in value) + "]"
        return self.scalar(value, quote=self.quote_for(value, like or near), flow=True)

    def entry(
        self, key: Any, value: Any, like: Sequence[yaml.Node], near: Sequence[yaml.Node]
    ) -> str:
        """A new ``key: value``, at column 0."""
        name = self.name(key)
        if not isinstance(value, (dict, list)):
            quote = self.quote_for(value, like or near)
            return f"{name}: {self.scalar(value, quote=quote, flow=False)}"
        if not value or self.flowed(value, like, key):
            return f"{name}: {self.inline(value, like, near)}"
        indent = " " * (self.offset if isinstance(value, list) else 2)
        return f"{name}:\n" + textwrap.indent(self.block(value, like), indent)

    def block(self, value: Any, like: Sequence[yaml.Node]) -> str:
        """A map or list written one line for each entry, at column 0."""
        if isinstance(value, dict):
            maps = [n for n in like if isinstance(n, yaml.MappingNode)]
            beside = [v for m in maps for _, v in m.value]
            return "\n".join(self.entry(k, v, _under(maps, k), beside) for k, v in value.items())
        items = [i for n in like if isinstance(n, yaml.SequenceNode) for i in n.value]
        return "\n".join(self.item(v, items) for v in value)

    def item(self, value: Any, items: Sequence[yaml.Node]) -> str:
        """A new ``- value`` of a block list whose items are ``items``."""
        if isinstance(value, (dict, list)) and value and not self.flowed(value, items):
            return "- " + self.block(value, items).replace("\n", "\n  ")
        return "- " + self.inline(value, items, items)

    # --- patching ------------------------------------------------------------

    def refuse(self, node: yaml.Node) -> UnwritableChangeError:
        return UnwritableChangeError(
            file=self.path,
            line=node.start_mark.line + 1,
            problem=(
                "this change would move or drop a comment inside the brackets; nothing was written"
            ),
            fix="make the change in the file by hand",
        )

    def has_comments(self, node: yaml.CollectionNode) -> bool:
        """Whether a flow collection holds comments between its own entries."""
        children = (
            list(node.value) if isinstance(node, yaml.MappingNode) else [(x, x) for x in node.value]
        )
        position = node.start_mark.index + 1
        gaps = []
        for first, last in children:
            gaps.append(self.text[position : first.start_mark.index])
            if first is not last:
                gaps.append(self.text[first.end_mark.index : last.start_mark.index])
            position = self.end(last) or last.end_mark.index
        gaps.append(self.text[position : node.end_mark.index - 1])
        return any("#" in gap for gap in gaps)

    def replace(
        self,
        key: yaml.Node | None,
        node: yaml.Node,
        value: Any,
        beside: Sequence[yaml.Node] = (),
    ) -> None:
        """Write *value* where *node* is, the value of *key* or (without one) a list item.
        *beside* are the other entries of its map, whose style an empty one takes."""
        if isinstance(node, yaml.CollectionNode) and node.flow_style and self.has_comments(node):
            raise self.refuse(node)
        end = self.end(node)
        start = node.start_mark.index
        nested = isinstance(value, (dict, list))
        note = ""  # the comment on the line that opens a block text
        if isinstance(node, yaml.ScalarNode) and node.style in ("|", ">"):
            found = re.search(r"[ \t]+#.*", self.line(start).rstrip("\r\n"))
            note = found.group() if found else ""
        if isinstance(node, yaml.CollectionNode) and not node.flow_style and end:
            # A block map or list replaced whole takes its entries' comments with it; the
            # comment on the key's own line stays.
            column = self.column(key.start_mark.index if key is not None else start)
            end = self.tail(self.line_end(end), column, past_blanks=False)
            end -= self.text.startswith("\n", end - 1)
            if key is not None:
                colon = self.text.index(":", key.end_mark.index) + 1
                if self.line_start(start) > colon:
                    note = self.text[colon : self.line_end(colon)].rstrip()
            elif node is self.root:
                start = self.lead(start, 0)
        if isinstance(node, yaml.ScalarNode) and not nested and end:
            if node.style in ("|", ">") and isinstance(value, str) and "\n" in value:
                body = self.text[start:end].split("\n")[1:]
                indent = next((len(x) - len(x.lstrip()) for x in body if x.strip()), 2)
                header = "|" if value.endswith("\n") else "|-"
                lines = [" " * indent + x if x else "" for x in value.rstrip("\n").split("\n")]
                self.edits.append((start, end, "\n".join([header + note, *lines])))
                return
            quote = node.style if node.style in ("'", '"') else None
            if quote is None and not isinstance(self.value(node), str) and isinstance(value, str):
                quote = '"'
            self.edits.append((start, end, self.scalar(value, quote=quote, flow=False) + note))
            return
        like = [node] if isinstance(node, yaml.CollectionNode) and node.value else []
        if not like and isinstance(value, (dict, list)):
            like = _alike(beside, value)
        if key is None:
            column = self.column(start)
            block = isinstance(value, (dict, list)) and value and not self.bracketed
            if block and not self.flowed(value, like):
                text = self.block(value, like).replace("\n", "\n" + " " * column)
            else:
                text = self.inline(value, like, [node])
            self.edits.append((start, end or start, text + note))
            return
        after = self.text.index(":", key.end_mark.index) + 1
        column = self.column(key.start_mark.index)
        rendered = (
            self.entry(str(key.value), value, like, [node])
            if nested and value and not self.bracketed
            else ""
        )
        _, _, rest = rendered.partition("\n")
        if not rest:  # fits on the key's line, however long it is
            self.edits.append((after, end or after, " " + self.inline(value, like, [node]) + note))
            return
        # A comment after the key stays on the key's line, above the block written below it.
        rest_of_line = self.text[end or after : self.line_end(end or after)].rstrip()
        if not note and rest_of_line.lstrip().startswith("#"):
            note = rest_of_line
            end = (end or after) + len(rest_of_line)
        lines = "\n".join(" " * column + x for x in rest.split("\n"))
        if end and self.line_start(start) > self.line_start(after):
            # Already a block below the key: what follows the colon on its line stays.
            self.edits.append((self.line_start(start), end, lines))
        else:
            self.edits.append((after, end or after, note + "\n" + lines))

    def patch(
        self,
        node: yaml.Node,
        value: Any,
        key: yaml.Node | None = None,
        beside: Sequence[yaml.Node] = (),
    ) -> None:
        """Record the edits that make *node* hold *value*."""
        if _same(self.value(node), value):
            return
        if isinstance(node, yaml.MappingNode) and isinstance(value, dict) and value and node.value:
            if node.flow_style:
                self.bracketed += 1
                self.patch_flow_mapping(node, value, key)
                self.bracketed -= 1
            else:
                self.patch_mapping(node, value, key)
        elif isinstance(node, yaml.SequenceNode) and isinstance(value, list) and value:
            if node.value:
                if node.flow_style:
                    self.bracketed += 1
                    self.patch_flow_list(node, value)
                    self.bracketed -= 1
                else:
                    self.patch_list(node, value)
            else:
                self.replace(key, node, value, beside)
        else:
            self.replace(key, node, value, beside)

    def _pairs(self, node: yaml.MappingNode) -> list[tuple[Any, yaml.Node, yaml.Node]]:
        return [(self.value(k), k, v) for k, v in node.value if k.tag != "tag:yaml.org,2002:merge"]

    def patch_mapping(
        self, node: yaml.MappingNode, value: dict[Any, Any], key: yaml.Node | None
    ) -> None:
        pairs = self._pairs(node)
        kept = [i for i, (name, _, _) in enumerate(pairs) if name in value]
        if not kept:
            self.replace(key, node, value)
            return
        for index in kept:
            name, key_node, value_node = pairs[index]
            beside = [v for _, _, v in pairs if v is not value_node]
            self.patch(value_node, value[name], key_node, beside)
        spans = self.spans(
            [
                (k.start_mark.index, self.end(v) or self.text.index(":", k.end_mark.index) + 1)
                for _, k, v in pairs
            ],
            mapping=True,
        )
        first_key = pairs[0][1].start_mark.index
        # A list item's first key shares its line with the dash.
        dashed = self.text[self.line_start(first_key) : first_key].strip() != ""
        for index, (name, key_node, _) in enumerate(pairs):
            if name in value:
                continue
            if dashed and index < kept[0]:
                if index == 0:
                    self.drop_leading_keys(pairs, kept[0])
                continue
            self.edits.append((*spans[index], ""))
        held = self.value(node)
        added = {k: v for k, v in value.items() if k not in held}
        added |= {
            k: v
            for k, v in value.items()
            if k in held and k not in [p[0] for p in pairs] and not _same(held[k], v)
        }
        if added:
            column = self.column(first_key)
            beside = [v for _, _, v in pairs]
            lines = "".join(
                textwrap.indent(self.entry(k, v, _alike(beside, v), beside) + "\n", " " * column)
                for k, v in added.items()
            )
            at = spans[-1][1]
            if at and self.text[at - 1] != "\n":
                lines = "\n" + lines.rstrip("\n")
            self.edits.append((at, at, lines))

    def drop_leading_keys(
        self, pairs: list[tuple[Any, yaml.Node, yaml.Node]], first_kept: int
    ) -> None:
        """Remove the keys of a list item before *first_kept*, whose first shares the dash's
        line. The comments above the first kept key move up with it, above the dash."""
        first_key = pairs[0][1].start_mark.index
        next_key = pairs[first_kept][1].start_mark.index
        _, key_node, value_node = pairs[first_kept - 1]
        floor = self.end(value_node) or self.text.index(":", key_node.end_mark.index) + 1
        above = self.text[self.lead(next_key, self.line_end(floor)) : self.line_start(next_key)]
        dash_line = self.line_start(first_key)
        margin = " " * self.indent(dash_line)
        moved = "".join(
            margin + line.lstrip() for line in above.splitlines(keepends=True) if line.strip()
        )
        self.edits.append((dash_line, dash_line, moved))
        self.edits.append((first_key, next_key, ""))

    def patch_flow_mapping(
        self, node: yaml.MappingNode, value: dict[Any, Any], key: yaml.Node | None
    ) -> None:
        pairs = self._pairs(node)
        names = [name for name, _, _ in pairs]
        if set(names) == set(value):
            for name, key_node, value_node in pairs:
                self.patch(value_node, value[name], key_node)
            return
        spans = [
            (k.start_mark.index, self.end(v) or self.text.index(":", k.end_mark.index) + 1)
            for _, k, v in pairs
        ]

        def kept(index: int) -> str:
            name, key_node, value_node = pairs[index]
            start, end = spans[index]
            if self.end(value_node) is None:
                written = self.inline(value[name], [], [v for _, _, v in pairs])
                return f"{self.text[start : key_node.end_mark.index]}: {written}"
            return self.sub(start, end, value_node, value[name], key_node)

        entries: list[tuple[int | None, Callable[[], str]]] = [
            (index, lambda index=index: kept(index))
            for index, name in enumerate(names)
            if name in value
        ]
        beside = [v for _, _, v in pairs]
        entries += [
            (None, lambda k=k, v=v: f"{self.name(k)}: {self.inline(v, _alike(beside, v), beside)}")
            for k, v in value.items()
            if k not in names
        ]
        if not self.relay(node, spans, entries):
            body = ", ".join(render() for _, render in entries)
            self.edits.append((node.start_mark.index, node.end_mark.index, "{" + body + "}"))

    def sub(
        self, start: int, end: int, node: yaml.Node, value: Any, key: yaml.Node | None = None
    ) -> str:
        """The text from *start* to *end* with *node* patched to *value*."""
        edits, self.edits = self.edits, []
        self.patch(node, value, key)
        inner, self.edits = self.edits, edits
        return _apply_edits(self.text[start:end], inner, start)

    def relay(
        self,
        node: yaml.CollectionNode,
        spans: list[tuple[int, int]],
        entries: list[tuple[int | None, Callable[[], str]]],
    ) -> bool:
        """Rewrite a multi-line flow collection that has one entry per line, each entry
        keeping the comments above it and on its line.

        *spans* are the old entries and *entries* the new ones: the old index (``None`` for
        a new one) and its text. Returns ``False`` for a collection on one line, or one laid
        out otherwise without comments; with comments that raises.
        """
        opening = node.start_mark.index
        closing = node.end_mark.index - 1
        if "\n" not in self.text[opening:closing]:
            return False
        head = self.line_end(opening)
        last_line = self.line_start(closing)
        rest = self.text[opening + 1 : head].strip()
        after_entry = re.compile(r"(?:[ \t]*(,))?([ \t]*(?:#[^\n]*)?\n)")
        tails = [after_entry.fullmatch(self.text[end : self.line_end(end)]) for _, end in spans]
        one_per_line = (
            (not rest or rest.startswith("#"))
            and not self.text[last_line:closing].strip()
            and all(
                start >= head and not self.text[self.line_start(start) : start].strip()
                for start, _ in spans
            )
            and all(tails)
            and all(tail[1] for tail in tails[:-1] if tail)
        )
        if not one_per_line:
            if self.has_comments(node):
                raise self.refuse(node)
            return False
        leads = [head, *(self.line_end(end) for _, end in spans[:-1])]
        indent = self.text[self.line_start(spans[0][0]) : spans[0][0]]
        trailing = bool(tails[-1] and tails[-1][1])
        lines = []
        for position, (old, render) in enumerate(entries):
            comma = "," if position < len(entries) - 1 or trailing else ""
            tail = None if old is None else tails[old]
            if old is None or tail is None:
                lines.append(f"{indent}{render()}{comma}\n")
            else:
                lines.append(self.text[leads[old] : spans[old][0]] + render() + comma + tail[2])
        dangling = self.text[self.line_end(spans[-1][1]) : last_line]
        self.edits.append((head, last_line, "".join(lines) + dangling))
        return True

    def patch_flow_list(self, node: yaml.SequenceNode, value: list[Any]) -> None:
        items = node.value
        matched, unsure = _match_items([self.value(x) for x in items], value)
        if matched == list(range(len(items))):
            for item, new in zip(items, value, strict=True):
                self.patch(item, new)
            return
        spans = [(x.start_mark.index, self.end(x) or x.start_mark.index) for x in items]
        opening = node.start_mark.index
        if "\n" in self.text[opening : node.end_mark.index]:
            # An item's comments: those above it and on its line.
            for old in unsure:
                above = spans[old - 1][1] if old else opening
                if self.comments_in(self.line_end(above), self.line_end(spans[old][1]), items[old]):
                    raise self.refuse_unsure(items[old])
        entries: list[tuple[int | None, Callable[[], str]]] = [
            (old, lambda new=new: self.inline(new, items, items))
            if old is None
            else (old, lambda old=old, new=new: self.sub(*spans[old], items[old], new))
            for old, new in zip(matched, value, strict=True)
        ]
        if self.relay(node, spans, entries):
            return
        separator = self.text[spans[0][1] : spans[1][0]] if len(items) > 1 else ", "
        body = separator.join(render() for _, render in entries)
        self.edits.append((spans[0][0], spans[-1][1], body))

    def patch_list(self, node: yaml.SequenceNode, value: list[Any]) -> None:
        items = node.value
        matched, unsure = _match_items([self.value(x) for x in items], value)
        if matched == list(range(len(items))):
            for item, new in zip(items, value, strict=True):
                self.patch(item, new)
            return
        dashes = [self.dash(x) for x in items]
        spans = self.spans(
            [(dash, self.end(x) or dash + 1) for dash, x in zip(dashes, items, strict=True)],
            mapping=False,
        )
        for old in unsure:
            if self.comments_in(*spans[old], items[old]):
                raise self.refuse_unsure(items[old])
        gaps = [self.text[a[1] : b[0]] for a, b in zip(spans, spans[1:], strict=False)]
        column = self.column(dashes[0])
        chunks = []
        for old, new in zip(matched, value, strict=True):
            if old is not None:
                chunk = self.sub(*spans[old], items[old], new)
            else:
                chunk = textwrap.indent(self.item(new, items), " " * column)
            chunks.append(chunk if chunk.endswith("\n") else chunk + "\n")
        region = chunks[0]
        for index, chunk in enumerate(chunks[1:]):
            region += (gaps[min(index, len(gaps) - 1)] if gaps else "") + chunk
        if not self.text[: spans[-1][1]].endswith("\n"):
            region = region.rstrip("\n")
        self.edits.append((spans[0][0], spans[-1][1], region))


def _under(maps: Sequence[yaml.MappingNode], key: Any) -> list[yaml.Node]:
    """What each of *maps* holds at *key*."""
    return [v for m in maps for k, v in m.value if k.value == str(key)]


def _alike(nodes: Sequence[yaml.Node], value: Any) -> list[yaml.Node]:
    """The nodes that hold the same sort of thing as *value*: maps, lists or single values."""
    if isinstance(value, dict):
        return [n for n in nodes if isinstance(n, yaml.MappingNode)]
    if isinstance(value, list):
        return [n for n in nodes if isinstance(n, yaml.SequenceNode)]
    return [n for n in nodes if isinstance(n, yaml.ScalarNode)]


def comment_texts(text: str) -> list[str]:
    """The comments of a YAML *text*, in order; a `#` inside a value is not one."""
    chars = list(text)
    for token in yaml.scan(text, Loader=yaml.SafeLoader):
        if isinstance(token, yaml.ScalarToken):
            start, end = token.start_mark.index, token.end_mark.index
            if token.style in ("|", ">"):  # a comment on the line that opens the block stays
                start = max(start, text.find("\n", start))
            chars[start:end] = [" " if c != "\n" else c for c in chars[start:end]]
    return re.findall(r"(?<!\S)#[^\n]*", "".join(chars))


def patch_yaml(text: str, data: dict[str, Any], path: Path, codec: YamlText) -> str:
    """*text* changed, where it differs, to hold *data*; unchanged when it already does.

    Raises:
        UnwritableChangeError: the change cannot be written without rewriting other lines
            (an alias or merge key in the changed part) or without losing a comment.
    """
    wanted = _plain(data)
    refusal = UnwritableChangeError(
        file=path,
        problem="this change cannot be written into the file without rewriting other lines",
        fix="make the change in the file by hand",
    )
    try:
        patch = _YamlPatch(text, path, codec)
        if patch.root is None:  # an empty file, or comments only
            if not wanted:
                return text
            separator = "" if text.endswith("\n") or not text else "\n"
            return text + separator + codec.dump_document(wanted)
        for key, items in _list_values(patch.root):
            if not items.flow_style and items.value:
                patch.offset = max(
                    0, patch.column(patch.dash(items.value[0])) - patch.column(key.start_mark.index)
                )
                break
        if _same(patch.value(patch.root), wanted):
            return text
        patch.patch(patch.root, wanted)
        result = _apply_edits(text, patch.edits)
        written = codec.load(result, path) or {}
    except UnwritableChangeError:
        raise
    except (yaml.YAMLError, ValueError, ConfigError) as exc:
        raise refusal from exc
    if not _same(written, wanted):
        raise refusal
    return result


def rename_key(
    text: str, key_path: Sequence[str | int], name: str, path: Path, codec: YamlText
) -> str:
    """*text* with the key of the mapping entry at *key_path* written as *name*, and nothing
    else changed.

    Raises:
        UnwritableChangeError: there is no such entry, *name* is there already, or the key
            cannot be changed alone (an alias or merge key).
    """

    def refuse(problem: str) -> UnwritableChangeError:
        field = ".".join(str(step) for step in key_path)
        return UnwritableChangeError(file=path, field=field, problem=problem)

    wanted = copy.deepcopy(codec.load(text, path))
    holder: Any = wanted
    node: Any = yaml.compose(text, Loader=NumberLoader)
    loader = NumberLoader("")
    key_node: yaml.Node | None = None
    for index, step in enumerate(key_path):
        last = index == len(key_path) - 1
        if isinstance(node, yaml.SequenceNode) and isinstance(step, int) and not last:
            node, holder = node.value[step], holder[step]
            continue
        pairs = node.value if isinstance(node, yaml.MappingNode) else []
        found = next(
            (p for p in pairs if loader.construct_object(copy.deepcopy(p[0])) == step), None
        )
        if found is None:
            raise refuse(f"the file holds nothing at {step!r}")
        key_node, node = found
        if not last:
            holder = holder[step]
    old = key_path[-1]
    if key_node is None or name == old:
        return text
    if name in holder:
        raise refuse(f"{name!r} is there already")
    entries = [(name if key == old else key, value) for key, value in holder.items()]
    holder.clear()
    holder.update(entries)

    start, end = key_node.start_mark.index, key_node.end_mark.index
    quote = text[start] if text[start] in "'\"" else ""
    written = f"{quote}{name}{quote}" if quote or codec.parses_as(name, name) else repr(name)
    result = text[:start] + written + text[end:]
    try:
        loaded = codec.load(result, path)
    except (yaml.YAMLError, ValueError, ConfigError) as exc:
        raise refuse(f"the key cannot be written as {name!r}") from exc
    if _canonical_order(loaded) != _canonical_order(wanted):
        raise refuse("this name cannot be changed without changing other lines")
    return result


def _canonical_order(value: Any) -> str:
    """One text per value, the order of keys included."""
    return json.dumps(value, default=repr)


def _list_values(node: yaml.Node) -> Iterator[tuple[yaml.Node, yaml.SequenceNode]]:
    """Every ``key: [list]`` below *node*, in file order."""
    if isinstance(node, yaml.MappingNode):
        for key, value in node.value:
            if isinstance(value, yaml.SequenceNode):
                yield key, value
            yield from _list_values(value)
    elif isinstance(node, yaml.SequenceNode):
        for item in node.value:
            yield from _list_values(item)


# =============================================================================
# Version check, validate, atomic replace
# =============================================================================


def version_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_version(path: Path) -> str | None:
    """A file's version, a hash of its bytes; ``None`` when there is no file."""
    try:
        return version_of(path.read_bytes())
    except FileNotFoundError:
        return None


def check_version(path: Path, version: str | None) -> None:
    if version is not None and file_version(path) != version:
        raise _stale(path)


# The ``version`` of a save that found no file: one that is there now is not edited.
NEW_FILE = "new"


def _stale(path: Path) -> StaleVersionError:
    return StaleVersionError(
        file=path,
        problem="the file changed or was removed since it was read; nothing was written",
        fix="read the file again and repeat the change",
    )


def check_writable(path: Path) -> None:
    """Refuse a file, or a folder for one, that a save could not write.

    Raises:
        UnwritableChangeError: the file is read-only, or its folder is not writable.
    """
    target = path.resolve()
    if target.exists() and (not target.stat().st_mode & 0o222 or not os.access(target, os.W_OK)):
        problem = "the file is read-only"
    else:
        folder = next(parent for parent in target.parents if parent.exists())
        if folder.is_dir() and os.access(folder, os.W_OK | os.X_OK):
            return
        problem = "its folder is not writable"
    raise UnwritableChangeError(
        file=path,
        problem=f"{problem}; nothing was written",
        fix="make it writable and repeat the change",
    )


def write_atomic(
    path: Path,
    data: bytes,
    *,
    version: str | None = None,
    create: bool = False,
    like: Path | None = None,
) -> None:
    """Replace *path* with *data* in one step, so a failure leaves the original.

    A symlink is followed to its target, and an existing file keeps its permissions; a
    read-only one is not replaced. *version* is checked again directly before the replace.
    With *create* the file must not exist: one that appears meanwhile is left alone, and the new
    file gets the permissions of *like* when given.

    Raises:
        StaleVersionError: the file is not at *version*, or, with *create*, exists.
    """
    check_writable(path)
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.parent / f".{uuid4().hex}.tmp"
    try:
        with temporary.open("xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if not create and target.exists():
            shutil.copymode(target, temporary)
        elif create and like is not None and like.exists():
            shutil.copymode(like, temporary)
        check_version(path, version)
        if not create:
            os.replace(temporary, target)
            return
        try:
            _create(temporary, target)
        except FileExistsError as exc:
            raise _stale(path) from exc
    finally:
        temporary.unlink(missing_ok=True)


def move_link_and_write(path: Path, data: bytes, link: Path, source: bytes) -> None:
    """Give the link *link* the name *path*, which must not exist, and write *data* into the
    file it points to, which still holds *source*."""
    write_atomic(link, data, version=version_of(source))
    try:
        path.symlink_to(os.readlink(link))
    except FileExistsError as exc:
        raise _stale(path) from exc
    link.unlink()


def _create(temporary: Path, target: Path) -> None:
    """Give *temporary*'s content the name *target*, which must not exist."""
    try:
        os.link(temporary, target)
    except FileExistsError:
        raise
    except OSError:  # a file system without hard links
        data = temporary.read_bytes()
        handle = target.open("xb")  # a FileExistsError here means nothing was created
        try:
            with handle:
                handle.write(data)
        except BaseException:
            target.unlink(missing_ok=True)  # the partly written file this call created
            raise


def text_diff(path: Path, before: str, after: str) -> str:
    lines = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        fromfile=str(path),
        tofile=str(path),
    )
    return "".join(x if x.endswith("\n") else x + "\n" for x in lines)


def with_line_endings(original: str, after: str) -> str:
    """*after* with the line endings of *original*: a line it keeps keeps its own, and a new
    one takes the file's usual one."""
    old = original.split("\n")
    new = after.split("\n")
    usual = "\r" if 2 * original.count("\r\n") > original.count("\n") else ""
    result = [line + usual for line in new[:-1]] + [new[-1]]
    matcher = difflib.SequenceMatcher(
        a=[line.removesuffix("\r") for line in old], b=new, autojunk=False
    )
    for block in matcher.get_matching_blocks():
        for offset in range(block.size):
            was, now = block.a + offset, block.b + offset
            # The old last line had no ending of its own to keep.
            if now < len(new) - 1 and was < len(old) - 1:
                result[now] = old[was]
    return "\n".join(result)


def save_text(
    path: Path,
    change: Callable[[str], str],
    new_document: Callable[[], str],
    check: Callable[[str], None],
    *,
    version: str | None,
    preview: bool,
) -> SaveResult:
    """The one write of a definition file.

    *change* turns the text of an existing file into the wanted one (LF line ends);
    *new_document* is the text of a new one. *check* loads the result, and raises, before it
    reaches *path*.

    Raises:
        StaleVersionError: *version* is given and is not the file's, or is :data:`NEW_FILE`
            and there is a file.
    """
    data = path.read_bytes() if path.exists() else None
    # Checked against the very bytes the change is made to.
    if version == NEW_FILE:
        if data is not None:
            raise _stale(path)
    elif version is not None and (data is None or version_of(data) != version):
        raise _stale(path)
    try:
        original = "" if data is None else data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ConfigError(problem=str(exc), file=path) from exc
    before = original.replace("\r\n", "\n")
    after = new_document() if data is None else change(before)
    changed = data is None or after != before
    if changed:
        check(after)
    result = SaveResult(
        path=path,
        diff=text_diff(path, before, after),
        version=None if data is None else version_of(data),
    )
    if preview or not changed:
        return result
    written = (after if data is None else with_line_endings(original, after)).encode("utf-8")
    # A caller that gave no version is still checked against what was read just now.
    write_atomic(path, written, version=result.version, create=data is None)
    return result.model_copy(update={"version": version_of(written)})
