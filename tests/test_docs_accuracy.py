"""Docs drift test: the user-facing docs cannot say something the product rejects.

Extends ``tests/test_ai_surfaces_accuracy.py`` (Y218 (135)-(138)). Sybil extracts the
fenced code blocks of every page under ``docs/`` (not ``docs/_internal``); the checks:

* every fence info string is ONE token (the in-app viewer renders anything else as text);
* every YAML example names its file in a visible first-line comment and is validated through
  the product's own loaders, by kind (the folder decides the kind): a page's whole files form
  one scratch project, an excerpt (``(under key:)``) is validated in place under its key, a
  deliberately wrong one (``(invalid)``) must be rejected, with the error text printed below
  it matching the real error;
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
import importlib
import re
import shutil
import tempfile
import tomllib
import warnings
from dataclasses import dataclass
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
from testerkit.cli.docs_cmd import KNOWN_SECTIONS, _docs_dir
from testerkit.config_errors import ConfigWarning
from testerkit.models.names_and_units import project_root_for
from testerkit.store import FILE_LOADERS, detect_file_type, read_yaml
from testerkit.ui.pages.docs.heading_ids import HeadingSlugger
from testerkit.validation import validate_yaml
from tests.dead_names import DEAD_NAMES

_REPO = Path(__file__).resolve().parent.parent
_DOCS = _REPO / "docs"
_SKILLS = Path(testerkit.__file__).parent / "skills"
_AGENTS = _REPO / ".claude" / "agents"
_TEMPLATES = Path(testerkit.__file__).parent / "instruments"
_DRIFT_FILE = Path(__file__).with_name("docs_known_drift.toml")

# The known-drift list may only shrink: lower this when an entry is deleted.
_MAX_KNOWN_DRIFT = 3

_INFO_TOKEN = re.compile(r"[\w+-]*")
_FIRST_LINE = re.compile(
    r"^# (?P<file>[\w./-]+\.ya?ml)(?: \((?P<notes>[^)]*)\))?(?:[ \t]+[\u2014-][ \t]+.*)?[ \t]*$"
)
_MISSING_MARKERS = ("type=missing", "Field required", " needs `", "must specify")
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
_DOCS_SHOW = re.compile(r"testerkit docs show\s+([a-zA-Z0-9_/-]+)")
_PATH_PLACEHOLDERS = ("<", "*", "{", "…", "...", "NN")


@dataclass(frozen=True)
class Problem:
    """One thing a page says that the product does not: where, which check, what."""

    where: str  # "<page>:<line>", the page relative to docs/ (or to the repo outside docs/)
    check: str
    message: str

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


def _fence_regions(document: Document):
    """Sybil parser: one region per fenced block (any info string, list-indented too)."""
    for region in _LEXER(document):
        lexemes = region.lexemes
        yield Region(
            region.start,
            region.end,
            parsed=(str(lexemes["info"]).strip(), str(lexemes["source"])),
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
        if isinstance(example.parsed, tuple):
            info, source = example.parsed
            active = example.line in example.namespace.get("active", set())
            fences.append(Fence(name, example.line, info, source, active))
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
    return [
        Problem(
            fence.where,
            "fence",
            f"the fence info string {fence.info!r} is not a single token; the in-app viewer "
            "shows such a block as plain text (write one language word, nothing after it)",
        )
        for fence in page.fences
        if not _INFO_TOKEN.fullmatch(fence.info)
    ]


# ── Check: YAML examples ────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Example:
    fence: Fence
    file: str  # the file the first-line comment names
    under: tuple[str, ...] | None  # the key path of an excerpt, None for a whole file
    invalid: bool
    data: Any = None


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


def _nest(data: Any, under: tuple[str, ...]) -> Any:
    """Put an excerpt where its first-line comment says it sits (a block that already starts
    with the last key is taken as that key's whole entry)."""
    if isinstance(data, dict) and list(data) == [under[-1]]:
        under = under[:-1]
    for key in reversed(under):
        data = {key: data}
    return data


class _Scratch:
    """One scratch project per page: the page's whole files, ready for the loaders."""

    def __init__(self, root: Path) -> None:
        self.root = root
        (root / "instruments").mkdir(exist_ok=True)
        for template in sorted(_TEMPLATES.glob("generic_*.yaml")):
            shutil.copy(template, root / "instruments" / template.name)
        self._written: dict[str, str] = {}

    def stub_definition(self, name: str, station: Path) -> None:
        """Write ``instruments/<name>.yaml`` as the generic template of the role's type."""
        template = "generic_dmm"
        roles = (yaml.safe_load(station.read_text()) or {}).get("instruments") or {}
        for role, config in roles.items():
            if isinstance(config, dict) and config.get("definition") == name:
                role_type = str(config.get("type") or role)
                if (_TEMPLATES / f"generic_{role_type}.yaml").exists():
                    template = f"generic_{role_type}"
        shutil.copy(_TEMPLATES / f"{template}.yaml", self.root / "instruments" / f"{name}.yaml")

    def place(self, rel: str, text: str) -> Path:
        path = self.root / rel
        if self._written.get(rel) != text or not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            self._written[rel] = text
        return path


def _errors(path: Path, kind: str | None, scratch: _Scratch | None = None) -> list[str]:
    """What the product's own loader says about *path* (syntax only when it has no kind).

    A file the page names but does not show is stubbed, so the check is about the file shown: a
    vendor definition a station names becomes the generic template of the role's type, and a
    station or part another file lists or builds on becomes an empty definition.
    """
    errors: list[str] = []
    for _ in range(8):
        errors = _loader_errors(path, kind)
        if scratch is None:
            return errors
        joined = " ".join(errors)
        definition = _MISSING_DEFINITION.search(joined)
        companion = _MISSING_COMPANION.search(joined)
        if definition is not None:
            scratch.stub_definition(definition[1], path)
        elif companion is not None:
            folder = "stations" if (companion["k1"] or companion["k2"]) == "station" else "parts"
            scratch.place(
                f"{folder}/{companion['n1'] or companion['n2']}.yaml", "description: stub\n"
            )
        else:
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


def _check_yaml(page: Page, scratch_root: Path) -> list[Problem]:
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

    scratch = _Scratch(scratch_root)
    wholes = [e for e in examples if e.under is None]
    if not any(e.file == "testerkit.yaml" for e in wholes):
        scratch.place("testerkit.yaml", "name: docs_scratch\n")

    for index, example in enumerate(examples):
        fence = example.fence
        # Each file as the page shows it at this point; a file shown only later is already there.
        shown: dict[str, str] = {}
        for other in examples[: index + 1]:
            if other.under is None and not other.invalid:
                shown[other.file] = other.fence.source
        for other in examples[index + 1 :]:
            if other.under is None and not other.invalid:
                shown.setdefault(other.file, other.fence.source)
        for rel, text in shown.items():
            scratch.place(rel, text)

        problem = _validate_example(page, scratch, example)
        if problem is not None:
            problems.append(problem)
        # text block that follows an (invalid) example shows the loader's error
    return problems


def _validate_example(page: Page, scratch: _Scratch, example: _Example) -> Problem | None:
    fence = example.fence
    try:
        data = yaml.safe_load(fence.source)
    except yaml.YAMLError as exc:
        if example.invalid:
            return None
        return Problem(fence.where, "yaml", f"not valid YAML: {str(exc).splitlines()[0]}")

    syntax_only = example.under is not None and any("[" in key for key in example.under)
    if syntax_only:
        # Sits inside a list entry (``capabilities[]``) or another place the loader cannot
        # be pointed at: the example must still be valid YAML.
        path = scratch.place("_excerpts/syntax_only.yaml", fence.source)
        kind = None
    else:
        text = fence.source
        if example.under is not None:
            text = yaml.safe_dump(_nest(data, example.under), sort_keys=False)
        path = scratch.place(example.file, text)
        kind = detect_file_type(path, project_root=scratch.root)
    errors = _errors(path, kind, scratch)
    if example.under is not None:
        errors = [e for e in errors if not any(m in e for m in _MISSING_MARKERS)]
    if example.invalid:
        if not errors:
            return Problem(fence.where, "yaml", "marked (invalid) but the loader accepts it")
        return _check_shown_error(page, fence, errors, scratch.root)
    if errors:
        return Problem(fence.where, "yaml", " | ".join(" ".join(e.split()) for e in errors)[:600])
    return None


def _check_shown_error(
    page: Page, fence: Fence, errors: list[str], scratch_root: Path
) -> Problem | None:
    """When the block after an (invalid) example is ``text``, its lines must be in the error."""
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
    problems = []
    for what, pattern in DEAD_NAMES.items():
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            problems.append(Problem(f"{label}:{line}", "dead-name", f"{what}: {match.group(0)!r}"))
    return problems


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
            if not (_REPO / cited).exists():
                problems.append(
                    Problem(f"{label}:{number}", "path", f"cites {cited}, which does not exist")
                )
        for match in _DOCS_SHOW.finditer(line):
            cited = match.group(1)
            rel = cited if cited.endswith(".md") else f"{cited}.md"
            if rel.split("/", 1)[0] not in KNOWN_SECTIONS or not (_docs_dir() / rel).exists():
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
    failing = [p for p in _all_problems() if p.check == check and p.where not in known]
    assert not failing, f"{len(failing)} {check} problem(s):\n" + "\n".join(
        f"  {p}" for p in failing
    )


def test_known_drift_entries_still_fail() -> None:
    """A known-drift entry that no longer fails is deleted, so the list cannot rot."""
    known = _known_drift()
    failing = {p.where for p in _all_problems()}
    stale = [where for where in known if where not in failing]
    assert not stale, (
        "known-drift entries that no longer fail (delete them from "
        f"tests/docs_known_drift.toml and lower _MAX_KNOWN_DRIFT): {stale}"
    )
    assert len(known) <= _MAX_KNOWN_DRIFT, (
        f"{len(known)} known-drift entries; the list may only shrink (max {_MAX_KNOWN_DRIFT})"
    )


# ── The checks themselves ───────────────────────────────────────────────────────


def _yaml_problems(tmp_path: Path, *sources: str) -> list[Problem]:
    fences = tuple(
        Fence("probe.md", 1 + 10 * index, "yaml", source, True)
        for index, source in enumerate(sources)
    )
    page = Page(_DOCS / "probe.md", "probe.md", "", fences)
    return _check_yaml(page, tmp_path)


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
