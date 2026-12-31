"""The words that are no longer used do not come back where users see them (Y279).

docs/_internal/naming.md has the word list. What a user names, such as a phase, a step or a
part, is never checked: only what TesterKit itself names and says.
"""

from __future__ import annotations

import ast
import asyncio
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import get_args

import click
from fastmcp import Client

from testerkit.api.app import create_app
from testerkit.cli import main
from testerkit.data import events
from testerkit.mcp.server import create_mcp_server
from testerkit.models.project import PolicyName
from tests.dead_names import RENAMED_NAMES

_REPO = Path(__file__).resolve().parent.parent
_SRC = _REPO / "src" / "testerkit"

# Word no longer used, and the word to use. Matched inside names too (testerkit_dialogs).
_NO_LONGER_USED = {
    "prompt": re.compile(r"dialog", re.IGNORECASE),
    "answer": re.compile(r"(?<![a-z])respond(s|ed|ing)?(?![a-z])", re.IGNORECASE),
    # Not a mock that stands in for an instrument, which is #233.
    "auto answer": re.compile(r"auto[-_ ]?confirm|stand[-_ ]?in answer", re.IGNORECASE),
}


def _wrong(where: str, text: str) -> list[str]:
    return [
        f"{where}: {found.group(0)!r} (say {new!r})"
        for new, pattern in _NO_LONGER_USED.items()
        if (found := pattern.search(text))
    ]


def _commands(command: click.Command, path: str) -> Iterator[tuple[str, str]]:
    context = click.Context(command, info_name=path)
    said = [p for p in command.params if not getattr(p, "hidden", False)]
    yield path, " ".join([command.get_help(context), *(o for p in said for o in p.opts)])
    if isinstance(command, click.Group):
        for name, sub in command.commands.items():
            if not sub.hidden:
                yield from _commands(sub, f"{path} {name}")


def _surfaces() -> Iterator[tuple[str, str]]:
    """The commands, the MCP tools, the HTTP API and the events, as users read them."""
    yield from _commands(main, "testerkit")

    async def tools():
        async with Client(create_mcp_server()) as client:
            return await client.list_tools()

    for tool in asyncio.run(tools()):
        yield f"MCP {tool.name}", json.dumps(tool.model_dump(mode="json"))
    openapi = create_app().openapi()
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
_IN_A_SENTENCE = re.compile(
    r"(?<![\w.\-/:])(?<!not )(dialogs?|respond(s|ed|ing)?|auto-confirm)(?![\w\-]|\()"
    r"|stand-in answer",
    re.IGNORECASE,
)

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
        if _IN_A_SENTENCE.search(text)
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
    return _REFUSES_AN_OLD_OPTION.sub("", path.read_text(encoding="utf-8"))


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
