"""The words that are no longer used do not come back where users see them (Y279).

docs/_internal/naming.md has the word list, and these tests read it. What a user names, such as a
phase, a step or a part, is never checked: only what TesterKit itself names and says.
"""

from __future__ import annotations

import ast
import asyncio
import importlib
import json
import pkgutil
import re
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import get_args

import click
from fastapi import FastAPI
from fastmcp import Client
from pydantic import BaseModel

import testerkit
from testerkit.api.app import create_api_router, create_app
from testerkit.cli import main
from testerkit.data import events
from testerkit.mcp.server import create_mcp_server
from testerkit.models.project import PolicyName
from tests.dead_names import RENAMED_NAMES, without_guide_lines

_REPO = Path(__file__).resolve().parent.parent
_SRC = _REPO / "src" / "testerkit"


def _word_list() -> list[tuple[str, str, str]]:
    """(old word, word to use, where it is checked) from the table in naming.md."""
    page = (_REPO / "docs" / "_internal" / "naming.md").read_text(encoding="utf-8")
    table = page.split("| Word | Meaning | No longer used |", 1)[1].split("\n\n", 1)[0]
    rows = [[cell.strip() for cell in row.strip("|").split("|")] for row in table.split("\n")[2:]]
    return [
        (old.strip(), new, checked)
        for new, _meaning, olds, checked, _decision in rows
        if checked
        for old in olds.split(",")
    ]


_WORDS = _word_list()


def _spelled(old: str) -> str:
    """The pattern of an old word, however its parts are joined."""
    return r"[-_ ]?".join(map(re.escape, re.split(r"[-_ ]", old)))


# In a text, also inside a name (testerkit_dialogs).
_IN_A_TEXT = {
    old: (new, re.compile(rf"(?<![a-z]){_spelled(old)}(s|ed|ing)?(?![a-z])", re.IGNORECASE))
    for old, new, checked in _WORDS
    if "text" in checked
}

# Public names and texts that use an old word. Renaming them is an open point of #238.
_KEPT_FOR_NOW = {
    # "--dry-run" previews what a command would delete or move. It is not a rehearsal (#238).
    ("dry run", "testerkit data prune"),
    ("dry run", "testerkit data promote"),
    ("dry run", "testerkit data index clean"),
    ("dry run", "cli/data_cmd.py"),
    # The answer of discovery has a list of resource names under this field (#238).
    ("resource", "HTTP schema DiscoverResponse.resources"),
}


def _wrong(where: str, text: str) -> list[str]:
    return [
        f"{where}: {found.group(0)!r} (say {new!r})"
        for old, (new, pattern) in _IN_A_TEXT.items()
        if (old, where) not in _KEPT_FOR_NOW and (found := pattern.search(text))
    ]


def _commands(command: click.Command, path: str) -> Iterator[tuple[str, str]]:
    context = click.Context(command, info_name=path)
    said = [p for p in command.params if not getattr(p, "hidden", False)]
    yield path, " ".join([command.get_help(context), *(o for p in said for o in p.opts)])
    if isinstance(command, click.Group):
        for name, sub in command.commands.items():
            if not sub.hidden:
                yield from _commands(sub, f"{path} {name}")


@cache
def _mcp_tools() -> list:
    async def tools():
        async with Client(create_mcp_server()) as client:
            return await client.list_tools()

    return asyncio.run(tools())


@cache
def _openapi() -> dict:
    """Of an app of its own: a page test takes the API off NiceGUI's one app."""
    app = FastAPI()
    app.include_router(create_api_router())
    return app.openapi()


@cache
def _surfaces() -> tuple[tuple[str, str], ...]:
    """The commands, the MCP tools, the HTTP API and the events, as users read them."""
    return tuple(_read_surfaces())


def _read_surfaces() -> Iterator[tuple[str, str]]:
    yield from _commands(main, "testerkit")
    for tool in _mcp_tools():
        yield f"MCP {tool.name}", json.dumps(tool.model_dump(mode="json"))
    openapi = _openapi()
    for path, operations in openapi["paths"].items():
        yield f"HTTP {path}", path + json.dumps(operations)
    for name, schema in openapi["components"]["schemas"].items():
        yield f"HTTP schema {name}", name + json.dumps(schema)
    for cls in events.ALL_EVENTS:
        yield cls.__name__, cls.__name__ + json.dumps(cls.model_json_schema(mode="serialization"))


def test_no_command_tool_route_or_event_uses_an_old_word() -> None:
    wrong = [problem for where, text in _surfaces() for problem in _wrong(where, text)]
    assert not wrong, "Words that are no longer used (docs/_internal/naming.md):\n" + "\n".join(
        sorted(set(wrong))
    )


def _fields(schema: object) -> Iterator[str]:
    """Every field name in a JSON schema."""
    if isinstance(schema, dict):
        yield from schema.get("properties", {})
        schema = list(schema.values())
    if isinstance(schema, list):
        for item in schema:
            yield from _fields(item)


def _command_names(command: click.Command, path: str) -> Iterator[tuple[str, str]]:
    for param in command.params:
        if not getattr(param, "hidden", False):
            options = param.opts if isinstance(param, click.Option) else [param.name or ""]
            yield from ((path, option) for option in options)
    if isinstance(command, click.Group):
        for name, sub in command.commands.items():
            if not sub.hidden:
                yield path, name
                yield from _command_names(sub, f"{path} {name}")


def _model_fields() -> Iterator[tuple[str, str]]:
    """The fields of settings files, saved records and events."""
    modules = {"testerkit.data.models", "testerkit.data.events", "testerkit.data.channels.models"}
    modules |= {
        m.name
        for m in pkgutil.walk_packages(testerkit.__path__, "testerkit.")
        if ".models." in m.name
    }
    for module in sorted(modules):
        for cls in vars(importlib.import_module(module)).values():
            if isinstance(cls, type) and issubclass(cls, BaseModel) and cls.__module__ == module:
                for name, field in cls.model_fields.items():
                    yield f"{module}.{cls.__name__}", field.alias or name


def _names() -> Iterator[tuple[str, str]]:
    """(where, name) of everything TesterKit names that a user reads or types."""
    yield from _command_names(main, "testerkit")
    for tool in _mcp_tools():
        yield "MCP", tool.name
        yield from ((f"MCP {tool.name}", field) for field in _fields(tool.inputSchema))
    openapi = _openapi()
    for path, operations in openapi["paths"].items():
        # The addresses under /_nicegui are the window toolkit's.
        if path.startswith("/_nicegui"):
            continue
        yield "HTTP", path
        for operation in operations.values():
            for parameter in operation.get("parameters", []):
                yield f"HTTP {path}", parameter["name"]
    for name, schema in openapi["components"]["schemas"].items():
        yield from ((f"HTTP schema {name}", field) for field in schema.get("properties", {}))
    yield from _model_fields()


def _parts(name: str) -> str:
    """``--maxBytes`` → ``_max_bytes_``."""
    split = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower()
    return "_" + "_".join(re.findall(r"[a-z0-9]+", split)) + "_"


def test_no_name_has_an_old_word() -> None:
    wrong = set()
    for where, name in _names():
        parts = _parts(name)
        for old, new, checked in _WORDS:
            if "names" not in checked or (old, f"{where}.{name}") in _KEPT_FOR_NOW:
                continue
            if (old, where) in _KEPT_FOR_NOW:
                continue
            # "resource_name" is the word to use, so it does not count as "resource".
            rest = parts.replace(_parts(new).rstrip("_"), "")
            word = _parts(old)
            forms = (word, word[:-1] + "s_")
            if rest in forms if checked == "whole names" else any(f in rest for f in forms):
                wrong.add(f"{where}: {name!r} (say {new!r})")
    assert not wrong, "Names with a word that is no longer used:\n" + "\n".join(sorted(wrong))


# Pages that write an old word to say what it does not mean.
_PAGES_WITH_AN_OLD_WORD = {("dry run", "docs/profiles/rehearsals.md")}


def _prose_of(path: Path) -> str:
    """The text of a page; of the upgrade guide without the lines that give an old name."""
    text = path.read_text(encoding="utf-8")
    guide = path == _REPO / "docs/deployment/upgrades.md"
    return without_guide_lines(text) if guide else text


def test_no_page_skill_or_example_uses_an_old_word() -> None:
    # A word in code, such as ui.dialog or --dry-run, or in a longer name, is not prose.
    prose = {
        old: (new, re.compile(rf"(?<![\w.\-/:]){_spelled(old)}(s|ed|ing)?(?![\w\-]|\()", re.I))
        for old, (new, _) in _IN_A_TEXT.items()
    }
    wrong = [
        f"{relative}: {found.group(0)!r} (say {new!r})"
        for path in _scanned_files()
        if (top := path.relative_to(_REPO).parts[0]) != "scripts"
        and (path.suffix == ".md" or top == "examples")
        for relative in [path.relative_to(_REPO).as_posix()]
        for old, (new, pattern) in prose.items()
        if (old, relative) not in _PAGES_WITH_AN_OLD_WORD
        and (found := pattern.search(_prose_of(path)))
    ]
    assert not wrong, "Words that are no longer used (docs/_internal/naming.md):\n" + "\n".join(
        wrong
    )


# A word of an option's name that says it takes a duration, and the units written short.
_A_DURATION = {"timeout", "interval", "age", "after", "linger", "grace", "gate", "delay", "refresh"}
_A_SHORT_UNIT = {"ms", "s", "sec", "secs", "msec", "min", "h"}


def _options(command: click.Command, path: str) -> Iterator[tuple[str, str]]:
    for param in command.params:
        if isinstance(param, click.Option) and not param.hidden:
            yield from ((path, o) for o in param.opts if o.startswith("--"))
    if isinstance(command, click.Group):
        for name, sub in command.commands.items():
            yield from _options(sub, f"{path} {name}")


def test_a_command_option_for_a_duration_ends_in_seconds() -> None:
    wrong = [
        f"{path} {option}"
        for path, option in _options(main, "testerkit")
        if (words := option.lstrip("-").split("-"))[-1] != "seconds"
        and (_A_DURATION.intersection(words) or words[-1] in _A_SHORT_UNIT)
    ]
    assert not wrong, f"A duration ends in -seconds and is in seconds (Y370): {wrong}"


def test_creating_the_app_again_adds_no_route_twice() -> None:
    before = len(create_app().routes)
    assert len(create_app().routes) == before


def test_nothing_about_a_prompt_says_cancel() -> None:
    """Ending a run is "stop" (Y276). "Cancel" still closes a form without saving."""
    wrong = [
        where
        for where, text in _surfaces()
        if "prompt" in where.lower() and re.search("cancel", text, re.IGNORECASE)
    ]
    assert not wrong, f"Say 'stop' (docs/_internal/naming.md): {wrong}"


# A sentence shown to a person: it has a space, and the word stands on its own (the CSS classes
# and element names of the window toolkit, such as q-dialog and ui.dialog, don't count).
_IN_A_SENTENCE = {
    old: re.compile(
        rf"(?<![\w.\-/:])(?<!not ){_spelled(old)}(s|ed|ing)?(?![\w\-]|\()", re.IGNORECASE
    )
    for old in _IN_A_TEXT
}


# Text that names an old name on purpose.
_NAMES_OLD_NAMES = {
    "data/old_names.py",
    "api/models.py",  # the error for the old launch field
    "models/project.py",  # the error for the old profile key
    "pytest_plugin/hooks.py",  # the error for the old option
}


def _shown_texts(source: str) -> Iterator[tuple[int, str]]:
    """The strings of a module that are not docstrings."""
    tree = ast.parse(source)
    docstrings = {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in docstrings and " " in node.value:
                yield node.lineno, node.value


def test_no_text_in_the_code_uses_an_old_word() -> None:
    wrong = [
        f"{path.relative_to(_SRC)}:{line}: {text!r}"
        for path in sorted(_SRC.rglob("*.py"))
        if str(path.relative_to(_SRC)) not in _NAMES_OLD_NAMES
        for line, text in _shown_texts(path.read_text(encoding="utf-8"))
        for old, pattern in _IN_A_SENTENCE.items()
        if (old, path.relative_to(_SRC).as_posix()) not in _KEPT_FOR_NOW and pattern.search(text)
    ]
    assert not wrong, "Words that are no longer used (docs/_internal/naming.md):\n" + "\n".join(
        wrong
    )


# The code, pages, skills and examples where a renamed name must not come back.
_SCANNED = ("src", "docs", "examples", "editors", "scripts", "README.md", "CONTRIBUTING.md")
_SCANNED_SUFFIXES = {".py", ".md", ".yaml", ".yml", ".ini", ".toml", ".js", ".json"}
# Where a renamed name is written on purpose.
_NAMES_RENAMED_NAMES = {
    "src/testerkit/models/project.py",  # the error for the old key
    "src/testerkit/models/capability.py",  # the error for the old instrument key
    "src/testerkit/renamed.py",  # the errors for the old serial options and variables
    "src/testerkit/models/test_config.py",  # the errors for the old duration keys
    "src/testerkit/models/data_options.py",  # the same, of the project file
    "src/testerkit/execution/harness.py",  # the errors for the old reads of context
    "docs/deployment/upgrades.md",  # what to change
}
# A line that declares a command's old option, to refuse it.
_REFUSES_AN_OLD_OPTION = re.compile(r"^.*_renamed\(.*$", re.MULTILINE)


def _scanned_files() -> Iterator[Path]:
    skipped = {"_internal", "node_modules", "data", "__pycache__", ".venv"}
    for top in _SCANNED:
        root = _REPO / top
        for path in [root] if root.is_file() else sorted(root.rglob("*")):
            relative = path.relative_to(_REPO)
            if path.suffix not in _SCANNED_SUFFIXES or not path.is_file():
                continue
            # src/testerkit/data is code; the other folders named data hold results.
            if skipped & set(relative.parts[:-1]) and relative.parts[0] != "src":
                continue
            yield path


def _code(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    if path == _REPO / "docs/deployment/upgrades.md":
        text = without_guide_lines(text)
    return _REFUSES_AN_OLD_OPTION.sub("", text)


def test_every_policy_name_starts_with_require() -> None:
    assert [name for name in get_args(PolicyName) if not name.startswith("require_")] == []


def test_no_renamed_name_comes_back() -> None:
    wrong = [
        f"{relative}: {what}: {found.group(0).strip()!r}"
        for path in _scanned_files()
        if (relative := path.relative_to(_REPO).as_posix()) not in _NAMES_RENAMED_NAMES
        for what, pattern in RENAMED_NAMES.items()
        if (found := pattern.search(_code(path)))
    ]
    assert not wrong, "Renamed names (docs/_internal/naming.md):\n" + "\n".join(wrong)
