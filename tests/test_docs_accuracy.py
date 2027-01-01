"""Docs drift test: the user-facing docs cannot say something the product rejects.

Extends ``tests/test_ai_surfaces_accuracy.py`` (Y218 (135)-(138)). Sybil extracts the
fenced code blocks of every page under ``docs/`` (not ``docs/_internal``); the checks:

* every fence has an info string, and it is ONE token (the in-app viewer renders anything else
  as text; `text` marks output and diagrams);
* every YAML example names its file in a visible first-line comment and is validated through
  the product's own loaders, by kind (the folder decides the kind): a page's whole files form
  one scratch project per example; an excerpt (``(under key:)``, ``key[]`` for a list entry) is
  merged onto a valid file (the page's own whole file of that name, else a minimal valid file of
  the kind) and the merged file must load with zero errors, so a stale key in any example is
  caught (``test_a_stale_key_in_every_example_is_caught``); a repeated key is an error; a
  deliberately wrong example (``(invalid)``) must be rejected, and the error text printed in the
  ``text`` fence right after it must match the real error (only that next fence is read);
* every Python example parses and its ``testerkit`` imports resolve;
* no dead name (``tests/dead_names.py``) appears in docs, skills or agent briefs;
* every relative link and anchor resolves under GitHub's heading-id rule, and every repo path
  the docs, skills or agent briefs cite exists.

A failure names ``page:line`` and the real error. ``tests/docs_known_drift.toml`` lists the
examples whose content has drifted and still needs a rewrite; it may only shrink, and an
entry that no longer fails fails the suite.
"""

from __future__ import annotations

import ast
import copy
import importlib
import re
import shutil
import tempfile
import tomllib
import warnings
from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path
from typing import Any
from unittest import SkipTest

import pytest
import yaml
from sybil import Document, Region
from sybil.parsers.markdown.lexers import RawFencedCodeBlockLexer
from sybil.parsers.markdown.skip import SkipParser

import testerkit
from testerkit.cli.docs_cmd import KNOWN_SECTIONS
from testerkit.config_errors import ConfigWarning
from testerkit.docs_tree import moved_to
from testerkit.models.names_and_units import project_root_for
from testerkit.store import FILE_LOADERS, detect_file_type, read_yaml
from testerkit.ui.pages.docs.heading_ids import HeadingSlugger
from testerkit.validation import validate_yaml
from tests.dead_names import DEAD_NAMES, without_guide_lines

_REPO = Path(__file__).resolve().parent.parent
_DOCS = _REPO / "docs"
_SKILLS = Path(testerkit.__file__).parent / "skills"
_AGENTS = _REPO / ".claude" / "agents"
_TEMPLATES = Path(testerkit.__file__).parent / "instruments"
_DRIFT_FILE = Path(__file__).with_name("docs_known_drift.toml")

# The known-drift list may only shrink: lower this when an entry is deleted.
_MAX_KNOWN_DRIFT = 2
# The vendor instrument definitions the docs name without showing. Any other unknown name,
# a misspelling included, is an error.
_EXAMPLE_DEFINITIONS = frozenset(
    {"keysight_34461a", "keysight_34465a", "keysight_e36312a", "my_pkg.my_dmm"}
)
_DRIFT_LINE = re.compile(r":\d+ ")

_INFO_TOKEN = re.compile(r"[\w+-]*")
_FIRST_LINE = re.compile(
    r"^# (?P<file>[\w./-]+\.ya?ml)(?: \((?P<notes>[^)]*)\))?(?:[ \t]+[\u2014-][ \t]+.*)?[ \t]*$"
)
_MISSING_DEFINITION = re.compile(r"there is no instrument definition '([^']+)'")
_MISSING_COMPANION = re.compile(
    r"lists (?P<k1>station|part) `(?P<n1>[^`]+)`"
    r"|Base (?P<k2>station|part) '(?P<n2>[^']+)' not found"
)
_LINK = re.compile(r"(?<!\!)\[(?P<text>[^\]]*)\]\((?P<target>[^)\s]+)(?:\s+\"[^\"]*\")?\)")
_IMAGE = re.compile(r"!\[[^\]]*\]\((?P<target>[^)\s]+)")
_HEADING = re.compile(r"^(?P<hashes>#{1,6})[ \t]+(?P<text>.+?)[ \t]*$", re.MULTILINE)
_HTML_ANCHOR = re.compile(r"""<a\s[^>]*?(?:id|name)=["']([^"']+)["']""")
_CODE_SPAN = re.compile(r"`[^`\n]*`")
_CITED_PATH = re.compile(r"(?<![\w/.<{*-])((?:src|docs|tests|examples|scripts)/[\w./-]+)([<{*]?)")
# An example's `data/` folder is its run output (`.gitignore`: /examples/*/data/): a fresh
# checkout has none until the example runs, so a page citing it is not citing a missing file.
_EXAMPLE_RUN_OUTPUT = re.compile(r"examples/[^/]+/data(?:/|$)")
_DOCS_SHOW = re.compile(r"testerkit docs show\s+([a-zA-Z0-9_/-]+)")
_PATH_PLACEHOLDERS = ("<", "*", "{", "…", "...", "NN")


@dataclass(frozen=True)
class Problem:
    """One thing a page says that the product does not: where, which check, what."""

    where: str  # "<page>:<line>", the page relative to docs/ (or to the repo outside docs/)
    check: str
    message: str

    @property
    def drift_key(self) -> str:
        """How ``docs_known_drift.toml`` names this problem: where, which check, and its
        message, so two problems on one line are two entries."""
        return f"{self.where} {self.check} {' '.join(self.message.split())}"

    def __str__(self) -> str:
        return f"{self.where}: [{self.check}] {self.message}"


@dataclass(frozen=True)
class Fence:
    """One fenced code block."""

    page: str
    line: int  # the line of the opening fence
    info: str
    source: str
    active: bool  # False when a ``<!-- skip: ... -->`` directive covers it

    @property
    def where(self) -> str:
        return f"{self.page}:{self.line}"


# ── Reading the pages ───────────────────────────────────────────────────────────


def _user_pages() -> list[Path]:
    return sorted(
        md for md in _DOCS.rglob("*.md") if "_internal" not in md.relative_to(_DOCS).parts
    )


_LEXER = RawFencedCodeBlockLexer(info_pattern=re.compile(r"(?P<info>[^\n]*)\n"))


@dataclass(frozen=True)
class _RawFence:
    info: str
    source: str


def _fence_regions(document: Document):
    """Sybil parser: one region per fenced block (any info string, list-indented too)."""
    for region in _LEXER(document):
        lexemes = region.lexemes
        yield Region(
            region.start,
            region.end,
            parsed=_RawFence(str(lexemes["info"]).strip(), str(lexemes["source"])),
            evaluator=_mark_active,
        )


def _mark_active(example) -> None:
    """Evaluator of a fence: reached only when no skip directive covers it."""
    example.namespace.setdefault("active", set()).add(example.line)


@dataclass(frozen=True)
class Page:
    path: Path
    name: str  # relative to docs/
    text: str
    fences: tuple[Fence, ...]


@cache
def _page(path: Path) -> Page:
    name = path.relative_to(_DOCS).as_posix() if path.is_relative_to(_DOCS) else str(path)
    document = Document.parse(str(path), _fence_regions, SkipParser())
    fences: list[Fence] = []
    for example in document:
        try:
            example.evaluate()
        except SkipTest:
            pass
        if isinstance(example.parsed, _RawFence):
            active = example.line in example.namespace.get("active", set())
            fences.append(
                Fence(name, example.line, example.parsed.info, example.parsed.source, active)
            )
    return Page(path, name, document.text, tuple(fences))


def _blank_fences(page: Page) -> str:
    """The page text with every fenced block's lines blanked (line numbers kept)."""
    lines = page.text.split("\n")
    for fence in page.fences:
        for number in range(fence.line - 1, fence.line + fence.source.count("\n") + 1):
            if number < len(lines):
                lines[number] = ""
    return "\n".join(lines)


# ── Check: fence info strings ───────────────────────────────────────────────────


def _check_fences(page: Page) -> list[Problem]:
    problems: list[Problem] = []
    for fence in page.fences:
        if not fence.info:
            problems.append(
                Problem(
                    fence.where,
                    "fence",
                    "the fence has no language, so no check can tell what it shows; write one "
                    "word after the backticks (`yaml`, `python`, `bash`, or `text` for output "
                    "and diagrams)",
                )
            )
        elif not _INFO_TOKEN.fullmatch(fence.info):
            problems.append(
                Problem(
                    fence.where,
                    "fence",
                    f"the fence info string {fence.info!r} is not a single token; the in-app "
                    "viewer shows such a block as plain text (write one language word, "
                    "nothing after it)",
                )
            )
    return problems


# ── Check: YAML examples ────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Example:
    fence: Fence
    file: str  # the file the first-line comment names
    under: tuple[str, ...] | None  # the key path of an excerpt, None for a whole file
    invalid: bool


def _first_line_error(fence: Fence) -> str | None:
    first = fence.source.split("\n", 1)[0]
    if _FIRST_LINE.match(first):
        return None
    return (
        f"the example does not start with a first-line comment naming its file "
        f"(`# stations/bench.yaml`; an excerpt `# sequences/flow.yaml (under steps:)`; a "
        f"deliberately wrong one `# stations/bench.yaml (invalid)`), found {first[:60]!r}"
    )


def _parse_example(fence: Fence) -> _Example | Problem:
    match = _FIRST_LINE.match(fence.source.split("\n", 1)[0])
    assert match is not None
    under: tuple[str, ...] | None = None
    invalid = False
    for note in (n.strip() for n in (match["notes"] or "").split(",") if n.strip()):
        if note == "invalid":
            invalid = True
        elif note.startswith("under "):
            under = tuple(part for part in note[len("under ") :].strip().rstrip(":").split("."))
        else:
            return Problem(
                fence.where,
                "yaml",
                f"unknown note {note!r} in the first-line comment: use `under <key>:` and "
                "`invalid` only",
            )
    return _Example(fence, match["file"], under, invalid)


_MINIMAL_BASES: dict[str, dict[str, Any]] = {
    "project": {"name": "docs_scratch"},
    "station": {"description": "stub"},
    "part": {"description": "stub"},
    "sequence": {"steps": [{"name": "step", "test": "tests/test_rail.py::test_rail"}]},
    "profile": {},
    "fixture": {},
    "asset": {},
}


def _key_path(under: tuple[str, ...]) -> list[tuple[str, bool]]:
    """``capabilities[].shapes`` -> ``[("capabilities", True), ("shapes", False)]``."""
    return [(part[:-2], True) if part.endswith("[]") else (part, False) for part in under]


def _graft(base: Any, path: list[tuple[str, bool]], excerpt: Any) -> Any:
    """*base* with *excerpt* in place at *path*.

    A dict excerpt over a dict node overrides that node's keys (so a role excerpt that shows only
    ``definition:`` keeps the ``type:`` the base gives it); a ``key[]`` step is a list entry, and a
    dict excerpt there is an entry, or the part of one it shows, over the base's first entry.
    """
    node = copy.deepcopy(base) if isinstance(base, dict) else {}
    if not path:
        return {**node, **excerpt} if isinstance(excerpt, dict) else excerpt
    (key, is_list), rest = path[0], path[1:]
    current = node.get(key)
    if is_list:
        items = list(current) if isinstance(current, list) and current else [{}]
        if rest:
            items[0] = _graft(items[0], rest, excerpt)
        elif isinstance(excerpt, dict):
            items[0] = _graft(items[0], [], excerpt)
        else:
            items = excerpt
        node[key] = items
    else:
        node[key] = _graft(current, rest, excerpt) if rest or isinstance(current, dict) else excerpt
    return node


def _excerpt_document(base: Any, under: tuple[str, ...], excerpt: Any) -> Any:
    """The whole file an excerpt sits in: *base* with the excerpt at its place (a block that
    writes the last key shows that key where it sits, so its keys land on the parent)."""
    path = _key_path(under)
    if isinstance(excerpt, dict) and path[-1][0] in excerpt:
        path = path[:-1]
    return _graft(base, path, excerpt)


class _Scratch:
    """A scratch project for one example: the page's whole files as shown, ready for the loaders.

    Each example gets its own, so one example's stubs and excerpt cannot reach another.
    """

    def __init__(self, root: Path, shown: dict[str, str]) -> None:
        self.root = root
        (root / "instruments").mkdir(parents=True, exist_ok=True)
        for template in sorted(_TEMPLATES.glob("generic_*.yaml")):
            shutil.copy(template, root / "instruments" / template.name)
        for rel, text in shown.items():
            self.place(rel, text)
        if "testerkit.yaml" not in shown:
            self.place("testerkit.yaml", "name: docs_scratch\n")

    def place(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def stub_definition(self, name: str, station: Path) -> bool:
        """Write ``instruments/<name>.yaml`` as the generic template of the role's type.

        Only the example vendor definitions in ``_EXAMPLE_DEFINITIONS`` are stubbed, since a page
        cannot show every file a station names. Any other name, a ``generic_*`` one the product
        does not ship (renamed, misspelled) included, stays an error.
        """
        if name not in _EXAMPLE_DEFINITIONS:
            return False
        template = "generic_dmm"
        roles = (yaml.safe_load(station.read_text()) or {}).get("instruments") or {}
        for role, config in roles.items():
            if isinstance(config, dict) and config.get("definition") == name:
                role_type = str(config.get("type") or role)
                if (_TEMPLATES / f"generic_{role_type}.yaml").exists():
                    template = f"generic_{role_type}"
        shutil.copy(_TEMPLATES / f"{template}.yaml", self.root / "instruments" / f"{name}.yaml")
        return True


def _errors(path: Path, kind: str | None, scratch: _Scratch) -> list[str]:
    """What the product's own loader says about *path* (syntax only when it has no kind).

    A file the page names but does not show is stubbed, so the check is about the file shown: a
    vendor definition a station names becomes the generic template of the role's type, and a
    station or part another file lists or builds on becomes an empty definition.
    """
    errors: list[str] = []
    for _ in range(8):
        errors = _loader_errors(path, kind)
        joined = " ".join(errors)
        definition = _MISSING_DEFINITION.search(joined)
        companion = _MISSING_COMPANION.search(joined)
        if definition is not None and scratch.stub_definition(definition[1], path):
            continue
        if companion is not None:
            folder = "stations" if (companion["k1"] or companion["k2"]) == "station" else "parts"
            scratch.place(
                f"{folder}/{companion['n1'] or companion['n2']}.yaml", "description: stub\n"
            )
            continue
        return errors
    return errors


def _loader_errors(path: Path, kind: str | None) -> list[str]:
    # A warning is not a rejection: the docs show synonyms (`type: scope`) the loader accepts.
    with project_root_for(path), warnings.catch_warnings():
        warnings.simplefilter("ignore", ConfigWarning)
        if kind is None:
            try:
                read_yaml(path)
            except Exception as exc:
                return [str(exc)]
            return []
        if kind not in FILE_LOADERS:
            return [f"no loader for kind {kind!r}"]
        try:
            return validate_yaml(path, file_type=kind)  # type: ignore[arg-type]
        except Exception as exc:  # a loader that crashes on a shape is a finding too
            return [f"{type(exc).__name__}: {exc}"]


def _examples_with_context(
    page: Page,
) -> tuple[list[Problem], list[tuple[_Example, dict[str, str]]]]:
    """The page's active YAML examples, each with the whole files the page shows by then (a file
    shown only later is already there), and the problems with their first-line comments."""
    problems: list[Problem] = []
    examples: list[_Example] = []
    for fence in page.fences:
        if fence.info != "yaml" or not fence.active:
            continue
        error = _first_line_error(fence)
        if error:
            problems.append(Problem(fence.where, "yaml", error))
            continue
        example = _parse_example(fence)
        if isinstance(example, Problem):
            problems.append(example)
            continue
        examples.append(example)

    contexts = []
    for index, example in enumerate(examples):
        shown: dict[str, str] = {}
        for other in examples[: index + 1]:
            if other.under is None and not other.invalid:
                shown[other.file] = other.fence.source
        for other in examples[index + 1 :]:
            if other.under is None and not other.invalid:
                shown.setdefault(other.file, other.fence.source)
        contexts.append((example, shown))
    return problems, contexts


def _check_yaml(page: Page, scratch_root: Path) -> list[Problem]:
    problems, contexts = _examples_with_context(page)
    for index, (example, shown) in enumerate(contexts):
        scratch = _Scratch(scratch_root / str(index), shown)
        problem = _validate_example(page, scratch, example, shown)
        if problem is not None:
            problems.append(problem)
    return problems


def _validate_example(
    page: Page, scratch: _Scratch, example: _Example, shown: dict[str, str]
) -> Problem | None:
    fence = example.fence
    errors = _loader_errors(scratch.place("_raw.yaml", fence.source), None)  # syntax, duplicates
    if not errors:
        errors = _document_errors(scratch, example, shown)
    if example.invalid:
        if not errors:
            return Problem(fence.where, "yaml", "marked (invalid) but the loader accepts it")
        return _check_shown_error(page, fence, errors, scratch.root)
    if errors:
        return Problem(fence.where, "yaml", " | ".join(" ".join(e.split()) for e in errors)[:600])
    return None


def _excerpt_base(kind: str | None, under: tuple[str, ...], shown: str | None) -> dict[str, Any]:
    """A valid file for an excerpt to sit in: the page's own whole file of that name where it
    shows one, over a minimal valid file of the kind (the shipped generic DMM for an instrument)."""
    if kind == "instrument":
        minimal = yaml.safe_load((_TEMPLATES / "generic_dmm.yaml").read_text())
    else:
        minimal = copy.deepcopy(_MINIMAL_BASES.get(kind or "", {}))
    if kind == "station" and len(under) == 2 and under[0] == "instruments":
        # An excerpt under one role sits in a role that has a type and is mocked.
        role = under[1]
        role_type = role if (_TEMPLATES / f"generic_{role}.yaml").exists() else "dmm"
        minimal["instruments"] = {role: {"type": role_type, "mock": True}}
    return {**minimal, **(yaml.safe_load(shown) if shown else {})}


def _document_errors(scratch: _Scratch, example: _Example, shown: dict[str, str]) -> list[str]:
    """The loader's errors for the whole file the example is, or sits in."""
    text = example.fence.source
    if example.under is not None:
        probe = scratch.place(example.file, "")
        kind = detect_file_type(probe, project_root=scratch.root)
        base = _excerpt_base(kind, example.under, shown.get(example.file))
        merged = _excerpt_document(base, example.under, yaml.safe_load(text))
        text = yaml.safe_dump(merged, sort_keys=False)
    path = scratch.place(example.file, text)
    return _errors(path, detect_file_type(path, project_root=scratch.root), scratch)


def _check_shown_error(
    page: Page, fence: Fence, errors: list[str], scratch_root: Path
) -> Problem | None:
    """The error an (invalid) example shows must be the loader's. It is read from the fence right
    after the example, when that is a ``text`` block (its lines must all be in the error)."""
    following = [f for f in page.fences if f.line > fence.line]
    if not following or following[0].info != "text":
        return None
    real = " ".join(" ".join(errors).split()).replace(f"{scratch_root}/", "")
    for shown in following[0].source.splitlines():
        shown = " ".join(shown.split())
        if shown and shown not in real:
            return Problem(
                following[0].where,
                "yaml",
                f"the error shown here is not what the loader says; {shown!r} is not in: "
                f"{real[:300]}",
            )
    return None


# ── Check: Python examples ──────────────────────────────────────────────────────


def _check_python(page: Page) -> list[Problem]:
    problems: list[Problem] = []
    for fence in page.fences:
        if fence.info not in {"python", "py"} or not fence.active:
            continue
        try:
            tree = ast.parse(fence.source)
        except SyntaxError as exc:
            problems.append(
                Problem(
                    f"{page.name}:{fence.line + (exc.lineno or 1)}",
                    "python",
                    f"does not parse: {exc.msg} (mark deliberate pseudo-code with "
                    '`<!-- skip: next "pseudo-code" -->` above the fence)',
                )
            )
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            problem = _import_problem(node)
            if problem:
                problems.append(
                    Problem(f"{page.name}:{fence.line + node.lineno}", "python", problem)
                )
    return problems


def _import_problem(node: ast.Import | ast.ImportFrom) -> str | None:
    if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
        if node.module.split(".")[0] != "testerkit":
            return None
        try:
            module = importlib.import_module(node.module)
        except Exception as exc:
            return f"`import {node.module}` fails: {type(exc).__name__}: {exc}"
        for alias in node.names:
            if alias.name == "*" or hasattr(module, alias.name):
                continue
            try:
                importlib.import_module(f"{node.module}.{alias.name}")
            except ImportError:
                return f"`from {node.module} import {alias.name}`: no such name"
    elif isinstance(node, ast.Import):
        for alias in node.names:
            if alias.name.split(".")[0] != "testerkit":
                continue
            try:
                importlib.import_module(alias.name)
            except Exception as exc:
                return f"`import {alias.name}` fails: {type(exc).__name__}: {exc}"
    return None


# ── Check: dead names ───────────────────────────────────────────────────────────


def _prose_files() -> list[tuple[str, Path]]:
    """Every page, skill file and agent brief the dead-name and cited-path checks read."""
    files: list[tuple[str, Path]] = [
        (page.relative_to(_DOCS).as_posix(), page) for page in _user_pages()
    ]
    files += [(path.relative_to(_REPO).as_posix(), path) for path in sorted(_SKILLS.rglob("*.md"))]
    if _AGENTS.is_dir():
        files += [
            (path.relative_to(_REPO).as_posix(), path) for path in sorted(_AGENTS.glob("*.md"))
        ]
    return files


def _check_dead_names(label: str, path: Path) -> list[Problem]:
    text = path.read_text()
    if label == "deployment/upgrades.md":
        text = without_guide_lines(text)
    problems = []
    for what, pattern in DEAD_NAMES.items():
        # The agent briefs under .claude/ are the owner's to change.
        if label.startswith(".claude/") and what.startswith("renamed station"):
            continue
        # The upgrade notes name the old reads to say what to change.
        if label == "deployment/upgrades.md" and what.startswith("renamed read of context"):
            continue
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            problems.append(Problem(f"{label}:{line}", "dead-name", f"{what}: {match.group(0)!r}"))
    return problems


# The word is UUT. The comparison pages name the other tool's word, as the text of a link to it.
_OTHER_WORD_FOR_UUT = re.compile(r"\bDUTs?\b(?!\]\()")


def test_the_unit_under_test_is_called_uut() -> None:
    """Pages, skills and examples say "UUT", never "DUT" (#167)."""
    examples = _REPO / "examples"
    files = [*_user_pages(), *_SKILLS.rglob("*.md")]
    for path in examples.rglob("*"):
        if (
            path.suffix in {".md", ".py", ".yaml"}
            and "data" not in path.relative_to(examples).parts
        ):
            files.append(path)
    found = [
        f"{path.relative_to(_REPO)}:{number}: {line.strip()}"
        for path in files
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if _OTHER_WORD_FOR_UUT.search(line)
    ]
    assert not found, 'write "UUT":\n' + "\n".join(found)


# ── Check: links, anchors and cited paths ───────────────────────────────────────


@cache
def _anchors(path: Path) -> frozenset[str]:
    """The heading ids a page has under GitHub's rule, plus explicit ``<a id>`` anchors."""
    page = _page(path)
    text = _blank_fences(page)
    slugger = HeadingSlugger()
    ids = {slugger.id_for(m["text"]) for m in _HEADING.finditer(text)}
    ids.update(_HTML_ANCHOR.findall(text))
    return frozenset(ids)


def _check_links(page: Page) -> list[Problem]:
    problems: list[Problem] = []
    text = _blank_fences(page)
    for number, line in enumerate(text.split("\n"), start=1):
        scrubbed = _CODE_SPAN.sub("", line)
        for match in [*_LINK.finditer(scrubbed), *_IMAGE.finditer(scrubbed)]:
            target = match["target"]
            if re.match(r"[a-z][a-z0-9+.-]*:", target) or target.startswith("//"):
                continue
            path_part, _, fragment = target.partition("#")
            where = f"{page.name}:{number}"
            resolved = page.path if not path_part else (page.path.parent / path_part).resolve()
            if not resolved.exists():
                problems.append(Problem(where, "link", f"{target}: no such file"))
                continue
            if fragment and resolved.suffix == ".md" and resolved.is_relative_to(_DOCS):
                if fragment not in _anchors(resolved):
                    problems.append(
                        Problem(
                            where,
                            "link",
                            f"#{fragment} is not a heading id in {resolved.relative_to(_DOCS)} "
                            "(GitHub's rule: lowercase, punctuation dropped, spaces to hyphens)",
                        )
                    )
    return problems


def _check_cited_paths(label: str, path: Path) -> list[Problem]:
    """Repo paths a page cites exist. A docs page's code blocks show a user's own project (its
    ``tests/``, its datasheets), and so does a ``tests/`` path in prose or a skill: those are
    not cited as parts of this repo."""
    in_docs = path.is_relative_to(_DOCS)
    in_this_repo = in_docs or path.is_relative_to(_SKILLS)
    text = _blank_fences(_page(path)) if in_docs else path.read_text()
    problems: list[Problem] = []
    for number, line in enumerate(text.split("\n"), start=1):
        for match in _CITED_PATH.finditer(line):
            cited = match.group(1).rstrip(".,")
            if match.group(2) or any(mark in cited for mark in _PATH_PLACEHOLDERS):
                continue
            if in_this_repo and cited.startswith("tests/"):
                continue
            if _EXAMPLE_RUN_OUTPUT.match(cited):
                continue  # an example's run output (gitignored); exists only after it runs
            old_address = cited.removeprefix("docs/").rstrip("/").removesuffix(".md")
            if path.parent == _AGENTS and moved_to(old_address):
                continue  # delete this exception once the briefs name the new pages
            if not (_REPO / cited).exists():
                problems.append(
                    Problem(f"{label}:{number}", "path", f"cites {cited}, which does not exist")
                )
        for match in _DOCS_SHOW.finditer(line):
            cited = match.group(1)
            rel = cited if cited.endswith(".md") else f"{cited}.md"
            if rel.split("/", 1)[0] not in KNOWN_SECTIONS or not (_DOCS / rel).exists():
                problems.append(
                    Problem(
                        f"{label}:{number}",
                        "path",
                        f"`testerkit docs show {cited}` names no docs page",
                    )
                )
    return problems


# ── Running everything once ─────────────────────────────────────────────────────


@cache
def _all_problems() -> tuple[Problem, ...]:
    problems: list[Problem] = []
    with tempfile.TemporaryDirectory(prefix="docs-drift-") as tmp:
        for number, path in enumerate(_user_pages()):
            page = _page(path)
            scratch_root = Path(tmp) / str(number)
            scratch_root.mkdir()
            problems += _check_fences(page)
            problems += _check_yaml(page, scratch_root)
            problems += _check_python(page)
            problems += _check_links(page)
    for label, path in _prose_files():
        problems += _check_dead_names(label, path)
    for label, path in _prose_files():
        problems += _check_cited_paths(label, path)
    return tuple(problems)


def _known_drift() -> dict[str, str]:
    if not _DRIFT_FILE.exists():
        return {}
    return tomllib.loads(_DRIFT_FILE.read_text()).get("drift", {})


_CHECKS = ["fence", "yaml", "python", "dead-name", "link", "path"]


@pytest.mark.parametrize("check", _CHECKS)
def test_docs_have_no_drift(check: str) -> None:
    """Nothing the docs, skills or agent briefs say fails its check (known drift aside)."""
    known = _known_drift()
    failing = [p for p in _all_problems() if p.check == check and p.drift_key not in known]
    assert not failing, f"{len(failing)} {check} problem(s):\n" + "\n".join(
        f"  {p}" for p in failing
    )


def _moved_entries(known: Iterable[str], failing: set[str]) -> list[str]:
    """Known-drift entries that fail on another line of the same page: only the line changed."""
    by_place = {_DRIFT_LINE.sub(" ", key, count=1): key for key in failing}
    return [
        f"{key!r} now fails at {by_place[_DRIFT_LINE.sub(' ', key, count=1)]!r}: update the line"
        for key in known
        if key not in failing and _DRIFT_LINE.sub(" ", key, count=1) in by_place
    ]


def test_known_drift_entries_still_fail() -> None:
    """A known-drift entry that no longer fails is deleted, so the list cannot rot."""
    known = _known_drift()
    failing = {p.drift_key for p in _all_problems()}
    moved = _moved_entries(known, failing)
    assert not moved, "known-drift entries whose line moved:\n  " + "\n  ".join(moved)
    stale = [key for key in known if key not in failing]
    assert not stale, (
        "known-drift entries that no longer fail (delete them from "
        f"tests/docs_known_drift.toml and lower _MAX_KNOWN_DRIFT): {stale}"
    )
    assert len(known) == _MAX_KNOWN_DRIFT, (
        f"{len(known)} known-drift entries but _MAX_KNOWN_DRIFT is {_MAX_KNOWN_DRIFT}: the list "
        "may only shrink, and the constant is lowered with every deletion (never raised)"
    )


# ── The checks themselves ───────────────────────────────────────────────────────


def _yaml_problems(tmp_path: Path, *sources: str) -> list[Problem]:
    fences = tuple(
        Fence("probe.md", 1 + 10 * index, "yaml", source, True)
        for index, source in enumerate(sources)
    )
    page = Page(_DOCS / "probe.md", "probe.md", "", fences)
    return _check_yaml(page, Path(tempfile.mkdtemp(dir=tmp_path)))


def test_a_valid_example_passes_and_a_wrong_one_names_the_loader_error(tmp_path: Path) -> None:
    good = "# stations/bench.yaml\ninstruments:\n  dmm: {type: dmm, mock: true}\n"
    bad = "# stations/bench.yaml\ninstruments:\n  dmm: {type: dmm, bogus_key: 1}\n"
    assert _yaml_problems(tmp_path, good) == []
    (problem,) = _yaml_problems(tmp_path, bad)
    assert problem.where == "probe.md:1" and "bogus_key" in problem.message


def test_an_invalid_example_must_be_rejected(tmp_path: Path) -> None:
    wrong = "# stations/bench.yaml (invalid)\ninstruments:\n  dmm: {type: dmm, bogus_key: 1}\n"
    fine = "# stations/bench.yaml (invalid)\ninstruments:\n  dmm: {type: dmm, mock: true}\n"
    assert _yaml_problems(tmp_path, wrong) == []
    (problem,) = _yaml_problems(tmp_path, fine)
    assert "marked (invalid) but the loader accepts it" in problem.message


def test_an_example_without_a_first_line_comment_is_a_problem(tmp_path: Path) -> None:
    (problem,) = _yaml_problems(tmp_path, "instruments:\n  dmm: {type: dmm}\n")
    assert "first-line comment" in problem.message


def test_an_excerpt_is_checked_in_place_under_its_key(tmp_path: Path) -> None:
    good = "# sequences/flow.yaml (under steps:)\n- name: a\n  test: tests/test_a.py::test_a\n"
    bad = good + "  nope: 1\n"
    assert _yaml_problems(tmp_path, good) == []
    (problem,) = _yaml_problems(tmp_path, bad)
    assert "nope" in problem.message


def test_an_excerpt_is_merged_onto_a_valid_file_with_no_error_left_out(tmp_path: Path) -> None:
    """``key[]`` excerpts are checked as an entry of that list, and a missing sibling is not
    excused: the instrument excerpt below is valid on the shipped template, a stale key is not."""
    entry = "# instruments/keysight_34461a.yaml (under capabilities[]:)\nsignals:\n  voltage:\n"
    good = entry + "    range: {low: 0.1, high: 10, unit: V}\n"
    assert _yaml_problems(tmp_path, good) == []
    (problem,) = _yaml_problems(tmp_path, good + "    nope: 1\n")
    assert "nope" in problem.message
    (problem,) = _yaml_problems(
        tmp_path,
        "# stations/bench_01.yaml (under instruments.dmm:)\nmock_config: {a: 1}\nnope: 1\n",
    )
    assert "nope" in problem.message


def test_a_repeated_key_in_an_excerpt_is_caught(tmp_path: Path) -> None:
    source = (
        "# sequences/flow.yaml (under steps:)\n"
        "- name: a\n  test: tests/test_a.py::test_a\n  name: b\n"
    )
    (problem,) = _yaml_problems(tmp_path, source)
    assert "name" in problem.message


def test_a_generic_definition_the_product_does_not_ship_is_not_stubbed(tmp_path: Path) -> None:
    station = "# stations/bench.yaml\ninstruments:\n  dmm: {{type: dmm, definition: {name}}}\n"
    assert _yaml_problems(tmp_path, station.format(name="generic_dmm")) == []
    assert _yaml_problems(tmp_path, station.format(name="keysight_34461a")) == []
    (problem,) = _yaml_problems(tmp_path, station.format(name="generic_dmm_hv"))
    assert "generic_dmm_hv" in problem.message


def test_a_misspelled_vendor_definition_is_not_stubbed(tmp_path: Path) -> None:
    station = "# stations/bench.yaml\ninstruments:\n  dmm: {{type: dmm, definition: {name}}}\n"
    (problem,) = _yaml_problems(tmp_path, station.format(name="keysigth_34461a"))
    assert "keysigth_34461a" in problem.message
    assert problem.where == "probe.md:1"


def test_an_entry_whose_line_moved_is_reported_with_its_new_line() -> None:
    old = "page.md:3 path cites scripts/a.py, which does not exist"
    new = "page.md:9 path cites scripts/a.py, which does not exist"
    (message,) = _moved_entries([old], {new})
    assert repr(new) in message
    assert not _moved_entries([old], {"page.md:9 path cites scripts/b.py, which does not exist"})
    assert not _moved_entries([old], {old})


def test_two_problems_on_one_line_are_two_known_drift_keys() -> None:
    first = Problem("page.md:3", "path", "cites scripts/a.py, which does not exist")
    second = Problem("page.md:3", "path", "cites scripts/b.py, which does not exist")
    assert first.drift_key != second.drift_key


def test_an_example_is_checked_on_its_own_file_not_on_the_previous_example(tmp_path: Path) -> None:
    project = "# testerkit.yaml (under condition_names:)\ncondition_names:\n  fan_speed:\n"
    station = "# stations/bench.yaml\ninstruments:\n  dmm: {type: dmm, mock: true}\n"
    assert _yaml_problems(tmp_path, project, station) == []


def test_an_invalid_example_that_is_not_yaml_still_has_its_shown_error_checked(
    tmp_path: Path,
) -> None:
    broken = "# stations/bench.yaml (invalid)\ninstruments: [dmm\n"
    wrong = "text", "the loader says something else entirely"
    page = Page(
        _DOCS / "probe.md",
        "probe.md",
        "",
        (
            Fence("probe.md", 1, "yaml", broken, True),
            Fence("probe.md", 10, wrong[0], wrong[1], True),
        ),
    )
    (problem,) = _check_yaml(page, Path(tempfile.mkdtemp(dir=tmp_path)))
    assert problem.where == "probe.md:10" and "not what the loader says" in problem.message


def test_a_fence_without_a_language_is_a_problem() -> None:
    page = Page(_DOCS / "probe.md", "probe.md", "", (Fence("probe.md", 3, "", "a: 1\n", True),))
    (problem,) = _check_fences(page)
    assert problem.where == "probe.md:3" and "no language" in problem.message


_STALE_KEY = "zz_stale_key"
_KEY_LINE = re.compile(r"^(\s*)(- )?([A-Za-z_][\w-]*):")


def _with_stale_key(source: str) -> str | None:
    """*source* with a key no schema has, written next to its first key (in its first list item
    when the block is a list); None when the block shows no key."""
    lines = source.split("\n")
    for number, line in enumerate(lines):
        match = _KEY_LINE.match(line)
        if match is None:
            continue
        indent = match[1]
        if match[2]:
            lines[number : number + 1] = [
                f"{indent}- {_STALE_KEY}: 1",
                f"{indent}  {line[len(indent) + 2 :]}",
            ]
        else:
            lines.insert(number, f"{indent}{_STALE_KEY}: 1")
        return "\n".join(lines)
    return None


def test_a_stale_key_in_every_example_is_caught() -> None:
    """Every YAML example, whole or excerpt, fails when it gains a key the schema does not have:
    an excerpt is checked on a valid file it is merged into, so it cannot slip through as
    syntax-only. (A file with no schema, such as a CI workflow, cannot catch one.)"""
    misses: list[str] = []
    checked = 0
    with tempfile.TemporaryDirectory(prefix="docs-stale-") as tmp:
        for path in _user_pages():
            page = _page(path)
            for example, shown in _examples_with_context(page)[1]:
                mutated_source = _with_stale_key(example.fence.source)
                scratch_root = Path(tmp) / str(checked)
                if example.invalid or mutated_source is None:
                    continue
                if detect_file_type(scratch_root / example.file, project_root=scratch_root) is None:
                    continue
                checked += 1
                mutated = replace(example, fence=replace(example.fence, source=mutated_source))
                if example.under is None:
                    shown = {**shown, example.file: mutated_source}
                problem = _validate_example(page, _Scratch(scratch_root, shown), mutated, shown)
                if problem is None or _STALE_KEY not in problem.message:
                    misses.append(example.fence.where)
    assert checked > 200, f"only {checked} examples were probed"
    assert not misses, f"a stale key is not caught in {len(misses)} example(s): {misses}"
