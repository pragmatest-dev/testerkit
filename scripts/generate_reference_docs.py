"""Generate enumerative sections of the TesterKit reference docs from source.

The five reference pages listed below contain large field / endpoint /
command tables that drift the moment source moves. Each table is wrapped
in HTML-comment markers:

    <!-- GENERATED:<section-id>:start -->
    ... auto-generated content ...
    <!-- GENERATED:<section-id>:end -->

This script overwrites only the content between matching markers; the
hand-written prose, examples, and intros outside the markers stay put.

Targets, each a page in docs/reference/: cli, project-file,
sequence-file, profile-file, part-file, station-file, fixture-file, instrument-file,
asset-file, limit-fields, units, value-lists, pytest-options, data-models, events
(event-types.md), python-queries, mcp-tools and http-api.

Usage:
    uv run python scripts/generate_reference_docs.py cli
    uv run python scripts/generate_reference_docs.py --all
    uv run python scripts/generate_reference_docs.py --all --check

``--check`` exits nonzero if any file would change. The pre-commit hook
runs that form so source / docs drift fails the commit.
"""

from __future__ import annotations

import argparse
import ast
import functools
import importlib
import inspect
import re
import sys
import types
import typing
from collections.abc import Iterable
from enum import Enum
from inspect import cleandoc
from pathlib import Path
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel, WithJsonSchema
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined

from testerkit.store import load_names_and_units

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = REPO_ROOT / "docs" / "reference"


# =============================================================================
# Type rendering
# =============================================================================


def _first_paragraph(docstring: str | None) -> str:
    """Return the first paragraph of a docstring, cleaned and one-line-collapsed."""
    if not docstring:
        return ""
    cleaned = cleandoc(docstring)
    para = cleaned.split("\n\n", 1)[0]
    return " ".join(line.strip() for line in para.splitlines() if line.strip())


# =============================================================================
# Marker substitution
# =============================================================================


def _replace_section(content: str, section_id: str, new_body: str) -> str:
    """Replace the body inside one GENERATED marker pair. Errors if missing.

    ``new_body`` is the content that goes between the markers (no markers
    in it; the function wraps with them). A trailing newline is enforced
    so the closing marker stays on its own line.
    """
    body = new_body.rstrip() + "\n"
    block = f"<!-- GENERATED:{section_id}:start -->\n{body}<!-- GENERATED:{section_id}:end -->"

    pattern = re.compile(
        rf"<!-- GENERATED:{re.escape(section_id)}:start -->.*?"
        rf"<!-- GENERATED:{re.escape(section_id)}:end -->",
        re.DOTALL,
    )
    new_content, count = pattern.subn(block, content, count=1)
    if count == 0:
        raise SystemExit(
            f"error: section marker '{section_id}' not found in target file. "
            "Add the marker pair to the docs page before running this generator."
        )
    return new_content


def _write_or_check(path: Path, new_content: str, *, check: bool) -> bool:
    """Write ``new_content`` to ``path`` (or report drift in --check mode).

    Returns True when the file matches the desired content, False on drift.
    """
    existing = path.read_text() if path.exists() else ""
    if existing == new_content:
        return True
    if check:
        print(f"DRIFT: {path.relative_to(REPO_ROOT)}", file=sys.stderr)
        return False
    path.write_text(new_content)
    print(f"wrote {path.relative_to(REPO_ROOT)}")
    return True


# =============================================================================
# Shared by several pages
# =============================================================================


# (category-label, set-name-in-events-module, ordered-class-list-source)
# The ordered list keeps the doc deterministic; sets don't preserve order.
_EVENT_CATEGORIES: list[tuple[str, list[str]]] = [
    ("Session", ["SessionStarted", "SessionEnded"]),
    ("Run", ["RunStarted", "RunEnded", "RunMaterialized", "WarningRaised"]),
    ("Site (multi-UUT)", ["SiteStarted", "SiteEnded", "SyncArrived", "SyncReleased"]),
    (
        "Fixture",
        [
            "InstrumentConnected",
            "InstrumentIdentityVerified",
            "InstrumentDisconnected",
        ],
    ),
    (
        "Test",
        [
            "StepStarted",
            "StepEnded",
            "VectorStarted",
            "VectorEnded",
            "MeasurementRecorded",
            "OutputRecorded",
            "StepsDiscovered",
        ],
    ),
    ("Route (switching)", ["RouteClosed", "RouteOpened"]),
    (
        "Instrument (proxy traffic)",
        ["InstrumentSet", "InstrumentConfigured"],
    ),
    (
        "Instrument (reservation)",
        ["InstrumentReserved", "InstrumentReleased"],
    ),
    ("Channel (lifecycle)", ["ChannelStarted", "ChannelEnded", "ChannelCheckpointed"]),
    ("File", ["FileStarted", "FileEnded", "FileCheckpointed"]),
    ("Prompt", ["PromptOpened", "PromptAnswerOffered", "PromptAnswered"]),
]


def _event_type_value(cls: type[BaseModel]) -> str:
    """Return the literal value of the class's ``event_type`` field."""
    field = cls.model_fields.get("event_type")
    if field is None:
        return ""
    if field.default is not PydanticUndefined and isinstance(field.default, str):
        return field.default
    # Fall back to the Literal type if no default set
    ann = field.annotation
    if get_origin(ann) is Literal:
        args = get_args(ann)
        if args and isinstance(args[0], str):
            return args[0]
    return ""


def _served_routes(routes: Any) -> list[tuple[str, Any]]:
    """``(served path, route)`` for *routes*, an included router's own routes among them.

    Newer FastAPI keeps an included router as one entry, and ``iter_route_contexts``
    reads through it; before that, the routes were copied in with their full path.
    """
    import fastapi.routing

    iterate = getattr(fastapi.routing, "iter_route_contexts", None)
    if iterate is None:
        return [(getattr(route, "path", ""), route) for route in routes]
    return [(context.path or "", context.original_route) for context in iterate(routes)]


async def _mcp_by_name(mcp: Any, kind: str) -> dict[str, Any]:
    """The server's ``tools`` or ``prompts`` by name: ``list_*`` (fastmcp 3+), else ``get_*``."""
    lister = getattr(mcp, f"list_{kind}", None)
    if lister is None:
        return await getattr(mcp, f"get_{kind}")()
    return {item.name: item for item in await lister()}


# =============================================================================
# cli.md
# =============================================================================


def _render_click_param(param: Any) -> tuple[str, str, str]:
    """Return (name-cell, type-cell, help-cell) for one click Param.

    Distinguishes arguments (positional) from options (--flag) by the
    Param subclass; renders sensible type strings for click types
    (Choice as ``{a, b, c}``, INT/FLOAT/STRING as bare names).
    """
    import click

    name = param.name or ""
    if isinstance(param, click.Argument):
        cell = f"`{name.upper()}`"
        if param.nargs == -1:
            cell += "..."
    else:
        opts = "/".join(f"`{o}`" for o in param.opts)
        if param.secondary_opts:
            opts += "/" + "/".join(f"`{o}`" for o in param.secondary_opts)
        cell = opts

    pt = param.type
    if isinstance(pt, click.Choice):
        type_str = "{" + ", ".join(pt.choices) + "}"
    elif pt is None or getattr(pt, "name", "") == "boolean":
        type_str = "flag" if getattr(param, "is_flag", False) else "bool"
    else:
        type_str = getattr(pt, "name", "")

    help_text = _sentence((getattr(param, "help", None) or "").replace("\b", ""))
    if isinstance(param, click.Option):
        if (
            param.default is not None
            and not param.is_flag
            and not param.required
            and type(param.default).__name__ != "Sentinel"  # click._utils.Sentinel.UNSET
        ):
            help_text = (
                f"{help_text}  *(default: `{param.default}`)*"
                if help_text
                else f"*(default: `{param.default}`)*"
            )

    return cell, type_str, help_text


def _render_click_params(cmd: Any) -> list[str]:
    """The options / arguments table of one click command, or ``[]`` when it has none.

    Skips the implicit ``--help`` (readers know it) and hidden options (renamed flags kept
    only to name their replacement).
    """
    import click

    visible_params = [
        p
        for p in cmd.params
        if not (isinstance(p, click.Option) and (p.opts == ["--help"] or p.hidden))
    ]
    if not visible_params:
        return []
    out = ["| Argument / option | Type | Description |", "|---|---|---|"]
    for p in visible_params:
        name_cell, type_cell, help_cell = _render_click_param(p)
        type_disp = f"`{type_cell}`" if type_cell else ""
        help_cell = help_cell.replace("|", "\\|")  # a bare pipe ends the table cell
        out.append(f"| {name_cell} | {type_disp} | {help_cell} |")
    out.append("")
    return out


def _render_click_command(cmd: Any, dotted: str, *, level: int = 4) -> list[str]:
    """Render one click Command as heading + summary + params table."""
    hashes = "#" * level
    out = [f"{hashes} `testerkit {dotted}`"]
    summary = (cmd.help or cmd.short_help or "").strip()
    summary_first = _sentence(summary)
    if summary_first:
        out.append("")
        out.append(summary_first)
    out.append("")
    out.extend(_render_click_params(cmd) or ["*(no options or arguments.)*", ""])
    return out


def _walk_commands(group: Any, prefix: str = "") -> list[tuple[str, Any]]:
    """Yield ``(dotted-path, command)`` for every leaf command, depth-first.

    Group nodes are returned so the renderer can emit a section heading,
    but only leaf commands carry param tables — groups exist purely to
    namespace.
    """
    import click

    out: list[tuple[str, Any]] = []
    for name in sorted(group.commands):
        cmd = group.commands[name]
        if cmd.hidden:  # an old name, kept only to say the new one
            continue
        dotted = f"{prefix} {name}".strip()
        out.append((dotted, cmd))
        if isinstance(cmd, click.Group):
            out.extend(_walk_commands(cmd, dotted))
    return out


# One line per top-level command or group: (section, concept page). An empty concept page: none is
# written yet, and the command gets no link.
_CLI_HOMES: dict[str, tuple[str, str]] = {
    "asset": ("Definitions", "stations/assets"),
    "benchmark": ("Project", "deployment/benchmark"),
    "channels": ("Data", "data/read-channel-data"),
    "connect": ("Servers", ""),
    "data": ("Data", "data/manage-data"),
    "prompts": ("Runs", "runs/answer-a-prompt"),
    "discover": ("Definitions", "stations/find-instruments"),
    "docs": ("AI setup", "ai-agents/docs-for-agents"),
    "events": ("Data", "data/read-events"),
    "export": ("Data", "analysis/exports"),
    "files": ("Data", "data/files"),
    "fixture": ("Definitions", "fixtures/fixtures"),
    "forward": ("Servers", ""),
    "grafana": ("Servers", "integrations/grafana"),
    "history": ("Runs", "analysis/diagnosis"),
    "init": ("Project", "configuration/projects"),
    "input-set-cells": ("Metrics", "analysis/comparable-results"),
    "input-set-days": ("Metrics", "analysis/comparable-results"),
    "input-set-values": ("Metrics", "analysis/comparable-results"),
    "input-sets": ("Metrics", "analysis/comparable-results"),
    "instrument": ("Definitions", "stations/instrument-definitions"),
    "match": ("Definitions", "stations/check-a-match"),
    "mcp": ("AI setup", "ai-agents/mcp-server"),
    "measurement-identities": ("Metrics", "analysis/comparable-results"),
    "metrics": ("Metrics", "analysis/metrics"),
    "open": ("Servers", "operator-ui/tour"),
    "part": ("Definitions", "parts/parts"),
    "profile": ("Definitions", "profiles/profiles"),
    "run-status": ("Runs", "runs/run-lifecycle"),
    "runs": ("Runs", "runs/runs"),
    "sbom": ("Project", "deployment/go-live"),
    "schema": ("Project", "configuration/editor-support"),
    "sequence": ("Definitions", "sequences/sequences"),
    "serve": ("Servers", "operator-ui/tour"),
    "service": ("Servers", "data/background-services"),
    "sessions": ("Data", "data/sessions"),
    "setup": ("AI setup", "ai-agents/connect-an-agent"),
    "show": ("Runs", "analysis/reports"),
    "station": ("Definitions", "stations/stations"),
    "station-day-label": ("Metrics", "analysis/comparable-results"),
    "steps": ("Runs", "data/step-records"),
    "test": ("Project", "tests/write-a-test"),
    "validate": ("Project", "configuration/validation"),
}
_CLI_SECTIONS = ["Project", "Definitions", "Runs", "Data", "Metrics", "Servers", "AI setup"]


def _cli_body(main: Any) -> str:
    import click

    unplaced = {name for name, cmd in main.commands.items() if not cmd.hidden} - set(_CLI_HOMES)
    if unplaced:
        raise SystemExit(
            f"error: command(s) {sorted(unplaced)} have no concept page: add them to _CLI_HOMES"
        )
    by_top: dict[str, list[str]] = {}
    for dotted, cmd in _walk_commands(main):
        top = dotted.split(" ")[0]
        parts = by_top.setdefault(top, [])
        depth = dotted.count(" ")  # 0 = top-level, 1 = one level nested, …
        if isinstance(cmd, click.Group):
            parts.append(f"{'#' * (depth + 3)} `testerkit {dotted}` (group)")
            help_first = _sentence(cmd.help or cmd.short_help)
            if help_first:
                parts += ["", help_first]
            parts.append("")
            if not depth and _CLI_HOMES[top][1]:
                parts += [_see(_CLI_HOMES[top][1]), ""]
            # A group can take options of its own (``testerkit runs --refused``).
            parts.extend(_render_click_params(cmd))
            continue
        parts.extend(_render_click_command(cmd, dotted, level=depth + 3))
        if not depth and _CLI_HOMES[top][1]:
            parts += [_see(_CLI_HOMES[top][1]), ""]

    out: list[str] = []
    for section in _CLI_SECTIONS:
        out += [f"## {section}", ""]
        for top in sorted(by_top):
            if _CLI_HOMES[top][0] == section:
                out += by_top[top]
    return "\n".join(out).rstrip() + "\n"


def _generate_cli(*, check: bool) -> bool:
    from testerkit.cli import main

    target = DOCS_DIR / "cli.md"
    new = _replace_section(target.read_text(), "cli-commands", _cli_body(main))
    return _write_or_check(target, new, check=check)


# =============================================================================
# pytest_addoption flags
# =============================================================================


def _ast_str(node: ast.AST) -> str | None:
    """Return the string value of a `Constant` / `Str` / simple concat, else None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        # f-strings — skip; we don't render them
        return None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _ast_str(node.left)
        right = _ast_str(node.right)
        if left is not None and right is not None:
            return left + right
    return None


def _extract_addoption_calls(func: ast.FunctionDef) -> list[dict[str, Any]]:
    """Walk a function body, collect every `group.addoption(...)` call.

    Returns one dict per call with keys: flag (the first positional arg),
    default (rendered string or None), action (string or None), help (string or None),
    dest (string or None). Calls that take a non-literal first arg are skipped.
    """
    out: list[dict[str, Any]] = []
    for node in ast.walk(func):
        if not isinstance(node, ast.Call):
            continue
        if not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr != "addoption":
            continue
        if not node.args:
            continue
        flag = _ast_str(node.args[0])
        if flag is None:
            continue

        entry: dict[str, Any] = {
            "flag": flag,
            "default": None,
            "action": None,
            "help": None,
            "dest": None,
        }
        hidden = False
        for kw in node.keywords:
            if kw.arg is None:
                continue
            if kw.arg == "help":
                hidden = isinstance(kw.value, ast.Attribute) and kw.value.attr == "SUPPRESS"
                entry["help"] = _ast_str(kw.value)
            elif kw.arg == "action":
                entry["action"] = _ast_str(kw.value)
            elif kw.arg == "dest":
                entry["dest"] = _ast_str(kw.value)
            elif kw.arg == "default":
                # Render the default as best we can; non-literal → "*dynamic*".
                v = kw.value
                if isinstance(v, ast.Constant):
                    entry["default"] = v.value
                else:
                    entry["default"] = "*dynamic*"
        if not hidden:
            out.append(entry)
    return out


# =============================================================================
# The reference pages of the docs: one page per thing looked up
# =============================================================================
#
# Each page is a title, one sentence and marker pairs; everything listed comes from the code.
# The maps below are data: which page, section and concept page a model, command or tool
# belongs to. A field, subcommand, tool or route that is new needs no change here.


def _sidebar_titles() -> dict[str, str]:
    """``address -> title`` of every page docs/sidebar.txt lists."""
    titles = {}
    for line in (REPO_ROOT / "docs" / "sidebar.txt").read_text().splitlines():
        match = re.match(r"\s+(?:\+ )?([a-z0-9_/-]+): (.+)$", line)
        if match:
            titles[match.group(1)] = match.group(2).strip()
    return titles


def _see(address: str) -> str:
    """The line that links a group of entries to the concept page that owns it."""
    title = _sidebar_titles().get(address)
    if title is None:
        raise SystemExit(f"error: '{address}' is not a page in docs/sidebar.txt")
    return f"See [{title}](../{address}.md)."


def _slug(heading: str) -> str:
    """The anchor of a heading (the rule GitHub and the docs viewer use)."""
    kept = "".join(c for c in heading.lower() if c.isalnum() or c in " -_")
    return kept.replace(" ", "-")


def _sentence(text: str | None) -> str:
    """The first sentence of a description or docstring, as one line for a reader."""
    para = _first_paragraph(text)
    para = re.sub(r":\w+:`~?([^`]+)`", r"`\1`", para).replace("``", "`")
    # Decision numbers and design-note pointers mean nothing to a reader.
    para = re.sub(r"\s*\((?:[^()]*\b(?:Y\d+|E\d+|issue \d+|docs/\d+)\b[^()]*)\)", "", para)
    para = re.sub(r"\s*\((?:DuckDB SQL|MCP-parity|mounted under)[^()]*\)", "", para)
    match = re.search(r"(?<!e\.g)(?<!i\.e)(?<!vs)\.(?=\s|$)", para)
    if match:
        para = para[: match.end()]
    # A sentence about how the code is built says nothing to a reader.
    if re.search(r"_projection\b|_day_summary\b", para):
        return ""
    return re.sub(r"\bDUT\b", "UUT", para).strip().rstrip(":")


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(_cell(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


class _Anchors:
    """The anchors of one page: the name as typed, prefixed by its group when it repeats."""

    def __init__(self) -> None:
        self.used: set[str] = set()

    def entry(self, name: str, group: str) -> str:
        anchor = name if name not in self.used else f"{_slug(group)}-{name}"
        self.used.add(anchor)
        return f'<a id="{anchor}"></a>`{name}`'


def _write_page(page: str, sections: dict[str, str], *, check: bool) -> bool:
    target = DOCS_DIR / f"{page}.md"
    new = target.read_text()
    for section_id, body in sections.items():
        new = _replace_section(new, section_id, body)
    return _write_or_check(target, new, check=check)


# ── Keys of the files a user writes ──────────────────────────────────────────

_MODELS = "testerkit.models."

# One line per model: where its keys are listed, as (page, section, group label, concept page).
# An empty concept page: none is written yet. The first entry is where other pages link to. A
# model that is reached from a file's keys and has no line here stops the generator.
_Home = tuple[str, str, str | None, str]
_MODEL_HOMES: dict[str, list[_Home]] = {
    "ProjectConfig": [("project-file", "", None, "configuration/projects")],
    "PhasePolicy": [("project-file", "Phases", "Phase keys", "profiles/phases")],
    "ConditionName": [
        ("project-file", "Names and units", "Condition name keys", "limits/condition-names")
    ],
    "Unit": [("project-file", "Names and units", "Unit keys", "limits/units")],
    "ChannelOptions": [("project-file", "Storage", "Channel keys", "data/storage-settings")],
    "FileOptions": [("project-file", "Storage", "File keys", "data/storage-settings")],
    "SessionOptions": [("project-file", "Storage", "Session keys", "data/sessions")],
    "StreamTuning": [("project-file", "Storage", "Stream keys", "data/storage-settings")],
    "ServerConfig": [("project-file", "Storage", "Server keys", "")],
    "MultiSiteConfig": [("project-file", "Sites", "Multi-site keys", "fixtures/sites")],
    "SequenceConfig": [("sequence-file", "Sequence keys", None, "sequences/sequences")],
    "PromptConfig": [("sequence-file", "Prompt keys", None, "tests/prompts")],
    "RetryConfig": [("sequence-file", "Retry keys", None, "tests/retries")],
    "MockEntry": [("sequence-file", "Mock keys", None, "stations/mocks")],
    "SequenceSweepEntry": [("sequence-file", "Sweep entries", None, "tests/sweeps")],
    "SweepEntry": [("sequence-file", "Sweep entries", None, "tests/sweeps")],
    "ProfileConfig": [("profile-file", "Profile keys", None, "profiles/profiles")],
    "ProfileStep": [("profile-file", "Step overrides", None, "profiles/profiles")],
    "PartDefinition": [("part-file", "Part keys", None, "parts/parts")],
    "Pin": [("part-file", "Pins", None, "parts/pins")],
    "SignalGroup": [("part-file", "Signal groups", "Group keys", "parts/signal-groups")],
    "BusSignal": [("part-file", "Signal groups", "Signal keys", "parts/signal-groups")],
    "PartCharacteristic": [("part-file", "Characteristics", None, "parts/characteristics")],
    "StationDefinition": [("station-file", "Station keys", None, "stations/stations")],
    "StationInstrumentConfig": [("station-file", "Instrument keys", None, "stations/instruments")],
    "FixtureDefinition": [("fixture-file", "Fixture keys", None, "fixtures/fixtures")],
    "FixtureConnection": [("fixture-file", "Connections", None, "fixtures/connections")],
    "SwitchRoute": [("fixture-file", "Routes", None, "fixtures/routes")],
    "FixtureSite": [("fixture-file", "Sites", "Site keys", "fixtures/sites")],
    "FixtureConnectionOverride": [
        ("fixture-file", "Sites", "Site connection keys", "fixtures/sites")
    ],
    "InstrumentDefinition": [
        ("instrument-file", "Definition keys", None, "stations/instrument-definitions")
    ],
    "ChannelTopology": [("instrument-file", "Channels", None, "stations/instrument-definitions")],
    "InstrumentCapability": [
        ("instrument-file", "Capabilities", "Capability keys", "stations/capabilities")
    ],
    "Signal": [("instrument-file", "Capabilities", "Signal keys", "stations/capabilities")],
    "Condition": [("instrument-file", "Capabilities", "Condition keys", "stations/capabilities")],
    "Control": [("instrument-file", "Capabilities", "Control keys", "stations/capabilities")],
    "Attribute": [("instrument-file", "Capabilities", "Attribute keys", "stations/capabilities")],
    "RangeSpec": [
        ("instrument-file", "Ranges and accuracy", "Range keys", "stations/capabilities")
    ],
    "AccuracySpec": [
        ("instrument-file", "Ranges and accuracy", "Accuracy keys", "limits/measurement-confidence")
    ],
    "ResolutionSpec": [
        ("instrument-file", "Ranges and accuracy", "Resolution keys", "stations/capabilities")
    ],
    "SpecBand": [("instrument-file", "Bands", "Band keys", "limits/bands")],
    "PartBand": [("part-file", "Bands", "Band keys", "limits/bands")],
    "PointSpec": [
        ("instrument-file", "Bands", "Single value keys", "limits/bands"),
        ("part-file", "Bands", "Single value keys", "limits/bands"),
    ],
    "ListSpec": [
        ("instrument-file", "Bands", "Value list keys", "limits/bands"),
        ("part-file", "Bands", "Value list keys", "limits/bands"),
    ],
    "InstrumentAsset": [("asset-file", "Instrument asset", None, "stations/assets")],
    "StationAsset": [("asset-file", "Station asset", "Station asset keys", "stations/assets")],
    "AssetRole": [("asset-file", "Station asset", "Role keys", "stations/assets")],
    "FixtureAsset": [("asset-file", "Fixture asset", "Fixture asset keys", "stations/assets")],
    "FixtureAssetSite": [("asset-file", "Fixture asset", "Fixture site keys", "stations/assets")],
    "MeasurementLimitConfig": [("limit-fields", "", None, "limits/limits")],
    "SequenceLimit": [("limit-fields", "", None, "limits/limits")],
    "ParamRef": [("sequence-file", "Sweep entries", None, "sequences/parameters")],
    "GeneratorCall": [("sequence-file", "Sweep entries", None, "tests/sweeps")],
}

# A model whose keys are split over several sections: section -> (concept page, keys). A key
# named in no section is listed under "Other keys".
_SPLIT_KEYS: dict[str, dict[str, tuple[str, tuple[str, ...]]]] = {
    "ProjectConfig": {
        "Identity": ("configuration/projects", ("name",)),
        "Defaults": (
            "configuration/setting-precedence",
            (
                "default_fixture",
                "default_profile",
                "default_sequence",
                "default_station",
                "mock_instruments",
            ),
        ),
        "Phases": ("profiles/phases", ("phases",)),
        "Required inputs": ("runs/required-inputs", ("required_inputs",)),
        "Names and units": ("limits/units", ("condition_names", "units")),
        "Storage": (
            "data/storage-settings",
            ("channels", "data_dir", "files", "server", "session", "stream"),
        ),
        "Sites": ("fixtures/sites", ("multi_site",)),
    },
    "MeasurementLimitConfig": {
        "Bounds": ("limits/comparators", ("comparator", "high", "low", "nominal", "unit")),
        "Tolerance": (
            "limits/tolerances",
            ("guardband_abs", "guardband_pct", "tolerance_abs", "tolerance_pct"),
        ),
        "Bands": ("limits/bands", ("bands", "when")),
        "Spec link": ("limits/spec-limits", ("characteristic", "spec_ref")),
        "Function": ("limits/limit-functions", ("callable",)),
    },
}

# Keys that are a field of the model and not a key of the file.
_NOT_WRITTEN = {("ProjectConfig", "profiles")}

# Defaults the loader fills in after the model's own (``None``).
_FILLED_DEFAULTS: dict[tuple[str, str], str] = {
    ("StationDefinition", "name"): "the file name",
    ("StationInstrumentConfig", "type"): "from `definition`",
    ("PartDefinition", "name"): "the file name",
    ("PartDefinition", "part_number"): "the file name",
    ("InstrumentDefinition", "name"): "`manufacturer` and `model`",
    ("MeasurementLimitConfig", "comparator"): "`GELE`; `EQ` for a text `nominal` alone",
    ("StreamTuning", "checkpoint_interval_seconds"): "a third of the session's idle lease",
}

# One sentence for a group whose keys need it: the other forms an entry takes.
_GROUP_NOTES: dict[str, str] = {
    "PhasePolicy": "A phase with nothing under it takes every default.",
    "ConditionName": "A condition name can be written with nothing under it.",
    "PromptConfig": "A prompt can also be written as one line of text, which is its `message`.",
    "MockEntry": "Every key besides `target` is passed to `unittest.mock.patch.object`.",
    "PartCharacteristic": "An entry names at least one of `pin`, `pins`, `net` and `signal_group`.",
    "FixtureConnectionOverride": "A site entry with a shared connection's name states only "
    "what differs.",
    "SpecBand": "A `when` entry is a value, a list of values, or a mapping of range, single "
    "value or value list keys.",
    "PartBand": "A `when` entry is a value, a list of values, or a mapping of range, single "
    "value or value list keys.",
    "MeasurementLimitConfig": "In a sequence or profile, `low`, `high`, `nominal` and "
    "`characteristic` also take `{param: name}`. Each band under `bands` is a complete limit: "
    "of the keys beside `bands`, only `unit` holds for a band too. The others are the limit "
    "for conditions that no band fits, and have to be able to judge by themselves.",
    "ProfileStep": "Which keys a step takes depends on its kind.",
}

_SCALARS = {str: "text", int: "whole number", float: "number", bool: "true or false"}


def _model_of(ann: Any) -> typing.TypeGuard[type[BaseModel]]:
    return isinstance(ann, type) and issubclass(ann, BaseModel)


class _Keys:
    """Renders the key tables of one file page, following the models the keys hold."""

    def __init__(self, page: str) -> None:
        self.page = page
        self.anchors = _Anchors()

    def home(self, model: str) -> _Home:
        homes = _MODEL_HOMES.get(model)
        if homes is None:
            raise SystemExit(
                f"error: model '{model}' has no concept page: add it to _MODEL_HOMES "
                "in scripts/generate_reference_docs.py"
            )
        return next((h for h in homes if h[0] == self.page), homes[0])

    def link(self, model: str) -> str:
        page, section, label, _ = self.home(model)
        if model in ("MeasurementLimitConfig", "SequenceLimit"):
            text, anchor = "limit", ""
        elif model in ("SweepEntry", "SequenceSweepEntry"):
            text, anchor = "sweep entry", "sweep-entries"
        else:
            text = (label or section or "keys").lower()
            anchor = _slug(label or section) if section else ""
        target = "" if page == self.page else f"{page}.md"
        if anchor:
            target += f"#{anchor}"
        return f"[{text}]({target or page + '.md'})"

    def type_of(self, ann: Any, metadata: Iterable[Any] = ()) -> tuple[str, str]:
        """(type, allowed values) as a YAML writer reads them."""
        metadata = list(metadata)
        origin = get_origin(ann)
        if origin is typing.Annotated:
            inner, *extra = get_args(ann)
            return self.type_of(inner, [*metadata, *extra])
        if any(
            getattr(getattr(m, "func", None), "__name__", "") == "_check_unit" for m in metadata
        ):
            return "[unit symbol](units.md)", ""
        if origin is Literal:
            values = get_args(ann)
            kind = _SCALARS.get(type(values[0]), "text")
            return kind, ", ".join(f"`{v}`" for v in values)
        if origin is Union or origin is types.UnionType:
            parts = [self.type_of(a, metadata) for a in get_args(ann) if a is not type(None)]
            kinds = list(dict.fromkeys(p[0] for p in parts))
            allowed = list(dict.fromkeys(p[1] for p in parts if p[1]))
            return " or ".join(kinds), ", ".join(allowed)
        if origin is list:
            inner, allowed = self.type_of(get_args(ann)[0])
            # A list that a file may also write as one value on its own says so in its schema.
            if any(isinstance(m, WithJsonSchema) for m in metadata):
                return f"{inner} or list of {inner}", allowed
            return f"list of {inner}", allowed
        if origin is dict:
            inner, allowed = self.type_of(get_args(ann)[1])
            return f"map of name to {inner}", allowed
        if ann in _SCALARS:
            return _SCALARS[ann], ""
        if isinstance(ann, typing.ForwardRef):
            ann = ann.__forward_arg__
        if isinstance(ann, str):
            return self.link(ann), ""
        if _model_of(ann):
            if ann in _step_classes().values():
                here = "" if self.page == "sequence-file" else "sequence-file.md"
                return f"[step]({here}#step-keys)", ""
            if ann.__name__ == "ParamRef":
                return "`{param: name}`", ""
            if ann.__name__ == "GeneratorCall":
                return "[generator](sequence-file.md#sweep-entries)", ""
            return self.link(ann.__name__), ""
        if isinstance(ann, type) and issubclass(ann, Enum):
            values = [f"`{m.value}`" for m in ann]
            if len(values) <= 10:
                return "text", ", ".join(values)
            heading = _VALUE_LISTS[ann.__name__][0]
            return "text", f"[{heading.lower()}](value-lists.md#{_slug(heading)})"
        if ann is Any:
            return "any value", ""
        return getattr(ann, "__name__", str(ann)).lower(), ""

    def default_of(self, model: str, name: str, field: FieldInfo) -> str:
        if (model, name) in _FILLED_DEFAULTS:
            return _FILLED_DEFAULTS[(model, name)]
        if model == "PhasePolicy":
            from testerkit.models.project import DEFAULT_ON

            return "on outside `development`" if name in DEFAULT_ON else "off"
        if field.is_required():
            return "required"
        if field.default_factory is not None:
            empty = {dict: "`{}`", list: "`[]`"}.get(field.default_factory)
            if empty:
                return empty
            made = field.default_factory
            return "" if _model_of(made) else "set by TesterKit"
        value = field.default
        if value is None or value == "":
            return ""
        if isinstance(value, BaseModel):
            return ""
        if isinstance(value, bool):
            return f"`{str(value).lower()}`"
        if isinstance(value, Enum):
            return f"`{value.value}`"
        return f"`{value}`"

    def rows(
        self, model: type[BaseModel], group: str, keys: Iterable[str] | None = None
    ) -> list[list[str]]:
        rows = []
        for name, field in _written_fields(model).items():
            if keys is not None and name not in keys:
                continue
            kind, allowed = self.type_of(field.annotation, field.metadata)
            rows.append(
                [
                    name,
                    self.anchors.entry(name, group),
                    kind,
                    self.default_of(model.__name__, name, field),
                    allowed,
                    _sentence(field.description),
                ]
            )
        return [row[1:] for row in sorted(rows, key=lambda r: r[0])]


_KEY_HEADER = ["Key", "Type", "Default", "Allowed", "Meaning"]


def _written_fields(model: type[BaseModel]) -> dict[str, FieldInfo]:
    return {
        field.alias or name: field
        for name, field in model.model_fields.items()
        if not field.exclude and (model.__name__, name) not in _NOT_WRITTEN
    }


def _nested_models(ann: Any) -> Iterable[type[BaseModel]]:
    if _model_of(ann):
        yield ann
    for arg in get_args(ann):
        yield from _nested_models(arg)


def _reachable_models(roots: Iterable[type[BaseModel]]) -> dict[str, type[BaseModel]]:
    """Every model a file's keys can hold, by name."""
    found: dict[str, type[BaseModel]] = {}
    queue = list(roots)
    while queue:
        model = queue.pop(0)
        if model.__name__ in found:
            continue
        found[model.__name__] = model
        for field in _written_fields(model).values():
            queue.extend(_nested_models(field.annotation))
    return found


def _split_body(keys: _Keys, model: type[BaseModel], extra: dict[str, list[str]]) -> list[str]:
    """The sections of a model whose keys are split; ``extra`` holds the groups per section."""
    split = _SPLIT_KEYS[model.__name__]
    placed = {key for _, names in split.values() for key in names}
    other = tuple(k for k in _written_fields(model) if k not in placed)
    sections = list(split.items())
    if other:
        sections.append(("Other keys", (_MODEL_HOMES[model.__name__][0][3], other)))
    parts = []
    for section, (concept, names) in sections:
        parts += [f"## {section}", "", _see(concept), ""]
        parts += [_table(_KEY_HEADER, keys.rows(model, section, names)), ""]
        parts += extra.pop(section, [])
    return parts


def _file_page_body(page: str, roots: list[type[BaseModel]], order: list[str]) -> str:
    keys = _Keys(page)
    models = _reachable_models(roots)
    listed: dict[str, list[tuple[_Home, type[BaseModel]]]] = {}
    for model in models.values():
        if model in _step_classes().values():
            continue  # listed by kind, under "Step kinds" and "Step keys"
        home = keys.home(model.__name__)
        if home[0] == page and home[1]:
            listed.setdefault(home[1], []).append((home, model))
    homes_order = list(_MODEL_HOMES)

    def groups(section: str) -> list[str]:
        entries = sorted(listed.pop(section, []), key=lambda e: homes_order.index(e[1].__name__))
        parts: list[str] = []
        for (_, _, label, concept), model in entries:
            name = model.__name__
            if name in ("SweepEntry", "SequenceSweepEntry", "ParamRef", "GeneratorCall"):
                continue
            if label:
                parts += [f"### {label}", ""]
            if concept:
                parts += [_see(concept), ""]
            if name in _GROUP_NOTES:
                parts += [_GROUP_NOTES[name], ""]
            parts += [_table(_KEY_HEADER, keys.rows(model, label or section)), ""]
        return parts

    split = [m for m in roots if m.__name__ in _SPLIT_KEYS]
    if split:
        extra = {s: groups(s) for s in list(listed)}
        return "\n".join(_split_body(keys, split[0], extra)).rstrip() + "\n"

    parts = []
    for section in order + sorted(set(listed) - set(order)):
        if section == "Step kinds":
            parts += ["## Step kinds", "", *_step_kinds(keys)]
        elif section == "Step keys":
            parts += ["## Step keys", "", *_step_keys(keys)]
        elif section == "Sweep entries":
            listed.pop(section, None)
            parts += ["## Sweep entries", "", *_sweep_entries(keys)]
        elif section in listed:
            parts += [f"## {section}", "", *groups(section)]
    return "\n".join(parts).rstrip() + "\n"


def _step_classes() -> dict[str, type[BaseModel]]:
    from testerkit.models import sequence

    return sequence._STEP_CLASSES


def _step_kinds(keys: _Keys) -> list[str]:
    rows = [
        [keys.anchors.entry(kind, "Step kinds"), _sentence(cls.__doc__)]
        for kind, cls in sorted(_step_classes().items())
    ]
    return [_see("sequences/steps"), "", _table(["Kind", "Meaning"], rows), ""]


def _step_keys(keys: _Keys) -> list[str]:
    kinds = _step_classes()
    fields: dict[str, list[tuple[str, type[BaseModel], FieldInfo]]] = {}
    for kind, model in kinds.items():
        for name, field in _written_fields(model).items():
            if name not in kinds or (name == "prompt" and kind == "prompt"):
                fields.setdefault(name, []).append((kind, model, field))
    rows = []
    for name in sorted(fields):
        kind_of_step, model, field = fields[name][0]
        kind, allowed = keys.type_of(field.annotation, field.metadata)
        takes = [k for k, _, _ in fields[name]]
        rows.append(
            [
                keys.anchors.entry(name, "Step keys"),
                kind,
                keys.default_of(model.__name__, name, field),
                allowed,
                "all" if len(takes) == len(kinds) else ", ".join(f"`{k}`" for k in takes),
                _sentence(field.description),
            ]
        )
    header = ["Key", "Type", "Default", "Allowed", "Step kinds", "Meaning"]
    return [_see("sequences/steps"), "", _table(header, rows), ""]


def _sweep_entries(keys: _Keys) -> list[str]:
    from testerkit.utils.generators import GENERATOR_ARGUMENTS

    rows = [["list", "`[1, 2, 3]`"], ["from a param", "`{param: name}`"]]
    rows += [
        [
            keys.anchors.entry(name, "Sweep entries"),
            f"`{{{name}: {{{', '.join(arguments)}}}}}`",
        ]
        for name, arguments in sorted(GENERATOR_ARGUMENTS.items())
    ]
    return [
        _see("tests/sweeps"),
        "",
        "A sweep entry maps each swept name to its values; the arguments listed for a "
        "generator are every argument it knows.",
        "",
        _table(["Values", "Written as"], rows),
        "",
    ]


def _first_entries(lines: list[str]) -> list[str]:
    """Each top-level key with only the first entry it holds."""
    kept: list[str] = []
    child: int | None = None  # the indent of the current key's entries
    entries = 0
    for line in lines:
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0 and not line.startswith("- "):
            child, entries = None, 0
        else:
            child = indent if child is None else child
            entries += indent == child and (indent > 0 or line.startswith("- "))
        if entries <= 1:
            kept.append(line)
    return kept


def _example(path: str, limit: int = 25) -> str:
    """An example file without its comment lines; one too long keeps each key's first entry."""
    lines = [
        line
        for line in (REPO_ROOT / path).read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    title = f"# {path}"
    if len(lines) > limit - 1:
        lines = _first_entries(lines)
        title += " - first entry of each key"
    if len(lines) > limit - 1:
        raise SystemExit(f"error: {path} is too long for an example, even shortened")
    return "\n".join(["```yaml", title, *lines, "```"])


_EXAMPLES = "examples/07-profiles/"

# page: (root models, section order, example file)
_FILE_PAGES: dict[str, tuple[list[str], list[str], str | None]] = {
    "project-file": (["project.ProjectConfig"], [], _EXAMPLES + "testerkit.yaml"),
    "sequence-file": (
        ["sequence.SequenceConfig"],
        ["Sequence keys", "Step kinds", "Step keys", "Prompt keys", "Sweep entries"],
        "examples/04-sequence/sequences/rail.yaml",
    ),
    "profile-file": (
        ["project.ProfileConfig"],
        ["Profile keys", "Step overrides"],
        _EXAMPLES + "profiles/production.yaml",
    ),
    "part-file": (
        ["part.PartDefinition"],
        ["Part keys", "Pins", "Signal groups", "Characteristics", "Bands"],
        _EXAMPLES + "parts/buck_3v3.yaml",
    ),
    "station-file": (
        ["station.StationDefinition"],
        ["Station keys", "Instrument keys"],
        _EXAMPLES + "stations/bench_01.yaml",
    ),
    "fixture-file": (
        ["test_config.FixtureDefinition"],
        ["Fixture keys", "Connections", "Routes", "Sites"],
        _EXAMPLES + "fixtures/buck_3v3_bench.yaml",
    ),
    "instrument-file": (
        ["catalog.InstrumentDefinition"],
        ["Definition keys", "Channels", "Capabilities", "Ranges and accuracy", "Bands"],
        _EXAMPLES + "instruments/generic_dmm.yaml",
    ),
    "asset-file": (
        ["asset.InstrumentAsset", "asset.StationAsset", "asset.FixtureAsset"],
        ["Instrument asset", "Station asset", "Fixture asset"],
        "examples/06-station-instruments/assets/generic_psu_SIM-PSU-001.yaml",
    ),
}


def _model(dotted: str) -> type[BaseModel]:
    module, name = dotted.rsplit(".", 1)
    return getattr(importlib.import_module(_MODELS + module), name)


def _generate_file_page(page: str, *, check: bool) -> bool:
    roots, order, example = _FILE_PAGES[page]
    sections = {page: _file_page_body(page, [_model(r) for r in roots], order)}
    if example:
        sections[f"{page}-example"] = _example(example)
    return _write_page(page, sections, check=check)


def _limit_fields_body(model: type[BaseModel], verify: type[BaseModel]) -> str:
    keys = _Keys("limit-fields")
    split = _SPLIT_KEYS["MeasurementLimitConfig"]
    placed = {key for _, names in split.values() for key in names}
    sections = list(split.items())
    other = tuple(k for k in _written_fields(model) if k not in placed)
    if other:
        sections.append(("Other keys", ("limits/limits", other)))
    header = ["Key", "Type", "Default", "Allowed", "In `verify`", "Meaning"]
    parts = [_see("limits/limits"), "", _GROUP_NOTES["MeasurementLimitConfig"], ""]
    for section, (concept, names) in sections:
        rows = []
        for row in keys.rows(model, section, names):
            name = row[0].split("`")[1]
            rows.append([*row[:4], "yes" if name in verify.model_fields else "no", row[4]])
        parts += [f"## {section}", "", _see(concept), "", _table(header, rows), ""]
    return "\n".join(parts).rstrip() + "\n"


def _generate_limit_fields(*, check: bool) -> bool:
    body = _limit_fields_body(
        _model("test_config.MeasurementLimitConfig"), _model("test_config.Limit")
    )
    return _write_page("limit-fields", {"limit-fields": body}, check=check)


# ── Units and value lists ────────────────────────────────────────────────────


def _generate_units(*, check: bool) -> bool:
    from testerkit.models.names_and_units import SI_PREFIX_EXPONENTS

    names = load_names_and_units()
    anchors = _Anchors()
    quantities = [
        [
            anchors.entry(quantity, "Quantities"),
            ", ".join(f"`{s}`" for s, u in names.units.items() if u.quantity == quantity),
        ]
        for quantity in sorted(names.quantities)
    ]
    units = [
        [
            anchors.entry(symbol, "Units"),
            unit.quantity,
            "yes" if unit.si_prefix else "no",
            ", ".join(f"`{t}`" for t, s in names.typographic.items() if s == symbol),
        ]
        for symbol, unit in sorted(names.units.items(), key=lambda u: u[0].lower())
    ]
    prefixes = [
        [anchors.entry(prefix, "Prefixes"), f"10^{power}"]
        for prefix, power in sorted(SI_PREFIX_EXPONENTS.items(), key=lambda p: p[1])
    ]
    see = _see("limits/units")
    body = "\n".join(
        [
            "## Quantities",
            "",
            see,
            "",
            _table(["Quantity", "Units"], quantities),
            "",
            "## Units",
            "",
            see,
            "",
            _table(["Unit", "Quantity", "Takes prefixes", "Also read as"], units),
            "",
            "## Prefixes",
            "",
            see,
            "",
            _table(["Prefix", "Factor"], prefixes),
        ]
    )
    return _write_page("units", {"units": body + "\n"}, check=check)


# One line per list: heading and concept page.
_VALUE_LISTS: dict[str, tuple[str, str]] = {
    "MeasurementFunction": ("Functions", "stations/capabilities"),
    "InstrumentType": ("Instrument types", "stations/instruments"),
    "Direction": ("Directions", "stations/capabilities"),
    "Comparator": ("Comparators", "limits/comparators"),
    "TerminalRole": ("Terminals", "stations/instrument-definitions"),
    "ConnectorType": ("Connectors", "stations/instrument-definitions"),
    "GroundTopology": ("Ground topologies", "stations/instrument-definitions"),
    "MatchDepth": ("Match depths", "stations/matching"),
}


def _enum_comments(enum_cls: type[Enum]) -> dict[str, str]:
    """The comment written after each member, by member name."""
    lines, _ = inspect.getsourcelines(enum_cls)
    found = {}
    for raw in lines:
        match = re.match(r"\s*([A-Z][A-Z0-9_]*)\s*=\s*['\"][^'\"]*['\"]\s*#\s*(.*)", raw)
        if match:
            found[match.group(1)] = match.group(2).strip()
    return found


def _generate_value_lists(*, check: bool) -> bool:
    import testerkit.models.enums as enums

    anchors = _Anchors()
    parts: list[str] = []
    for enum_name, (heading, concept) in _VALUE_LISTS.items():
        enum_cls = getattr(enums, enum_name)
        comments = _enum_comments(enum_cls)
        rows = [
            [anchors.entry(m.value, heading), _sentence(comments.get(m.name))]
            for m in sorted(enum_cls, key=lambda m: m.value.lower())
        ]
        parts += [f"## {heading}", "", _see(concept), "", _table(["Value", "Meaning"], rows), ""]
        if enum_name == "InstrumentType":
            synonyms = [
                [anchors.entry(word, heading), f"`{kind.value}`"]
                for word, kind in sorted(enums._INSTRUMENT_TYPE_SYNONYMS.items())
            ]
            parts += [
                "A synonym is read as the type beside it, with a warning.",
                "",
                _table(["Synonym", "Read as"], synonyms),
                "",
            ]
    body = "\n".join(parts).rstrip() + "\n"
    return _write_page("value-lists", {"value-lists": body}, check=check)


# ── pytest options ───────────────────────────────────────────────────────────

# section: (concept page, options). An option named in no section is listed under "Other".
_PYTEST_SECTIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "Unit": (
        "runs/unit-identity",
        (
            "--site",
            "--uut-lot-number",
            "--uut-part-number",
            "--uut-revision",
            "--uut-serial-number",
            "--uut-serial-numbers",
        ),
    ),
    "Station and fixture": (
        "runs/run-selection",
        (
            "--fixture-definition",
            "--fixture-serial-number",
            "--station-definition",
            "--station-serial-number",
        ),
    ),
    "Sequence and profile": (
        "runs/run-selection",
        ("--no-sequence", "--no-test-profile", "--sequence", "--test-profile"),
    ),
    "Phase": ("profiles/phases", ("--rehearse", "--test-phase")),
    "Mocks and prompts": (
        "stations/mocks",
        ("--use-auto-answers", "--mock-instruments", "--no-mock-instruments"),
    ),
    "Data": ("data/data-directory", ("--data-dir", "--operator")),
}

# The lines the plugin adds to pytest's header: (line, when it is printed).
_SESSION_HEADER = [
    ("testerkit: results → <folder>", "every run"),
    (
        "testerkit: no profile (available: <names> — use --test-profile <name>)",
        "the project has profiles and none is picked",
    ),
    (
        "testerkit: closing this terminal stops the run; its cleanup still runs",
        "the output is a terminal",
    ),
    ("station:  <name>   (<why>)", "TesterKit picked the station"),
    ("part:  <name>   (<why>)", "TesterKit picked the part"),
    ("sequence:  <name>   (<why>)", "TesterKit picked the sequence"),
    ("profile:  <name>   (<why>)", "TesterKit picked the profile"),
    (
        "testerkit: WARNING: on this Python an interruption (Ctrl-C, a step timeout) can skip a "
        "`finally` / `with` …",
        "Python 3.13",
    ),
    ("testerkit: phase '<phase>'", "every run that is not a rehearsal"),
    ("testerkit: Rehearsal of <phase>", "`--rehearse`"),
    (
        "testerkit: phase '<phase>' is not in testerkit.yaml: default policies apply …",
        "`testerkit.yaml` doesn't list the phase; with `-q` it comes at the end",
    ),
    ("testerkit: requires <policy> (<source>)", "once for each policy in force"),
    (
        "testerkit: <policy> is off for '<phase>' (phases.<phase>.<policy>) …",
        "once for each default the project turns off",
    ),
    (
        "Running without a sequence. Available: <ids> — use pytest --sequence <name>",
        "the run has no sequence",
    ),
]

_OPTION_ENV = {"--uut-lot-number": "TESTERKIT_UUT_LOT_NUMBER"}


def _option_env(flag: str, help_text: str) -> str:
    from testerkit.models.project import REFUSED_INPUT_KEYS

    env = _OPTION_ENV.get(flag)
    env = env or REFUSED_INPUT_KEYS.get(flag.lstrip("-").replace("-", "_"), (None, None))[1]
    if not env:
        named = re.search(r"TESTERKIT_[A-Z_]+", help_text)
        env = named.group(0) if named else None
    return f"`{env}`" if env else ""


def _pytest_options_body(options: list[dict[str, Any]]) -> str:
    by_flag = {o["flag"]: o for o in options}
    placed = {flag for _, flags in _PYTEST_SECTIONS.values() for flag in flags}
    sections = list(_PYTEST_SECTIONS.items())
    other = tuple(f for f in by_flag if f not in placed)
    if other:
        sections.append(("Other", ("runs/run-a-test", other)))
    anchors = _Anchors()
    parts: list[str] = []
    for section, (concept, flags) in sections:
        rows = []
        for flag in sorted(flags):
            option = by_flag[flag]
            switch = option["action"] in ("store_true", "store_false")
            default = option["default"]
            if flag == "--data-dir":
                shown = "`data_dir` of testerkit.yaml"
            elif default in (None, "*dynamic*") or switch:
                shown = ""
            else:
                shown = f"`{default}`"
            help_text = option["help"] or ""
            meaning = _sentence(re.sub(r"\s+", " ", help_text).replace("``", "`"))
            rows.append(
                [
                    anchors.entry(flag, section),
                    "switch" if switch else "text",
                    shown,
                    _option_env(flag, help_text),
                    meaning,
                ]
            )
        header = ["Option", "Type", "Default", "Environment variable", "Meaning"]
        parts += [f"## {section}", "", _see(concept), "", _table(header, rows), ""]
    parts += [
        "Each key under `required_inputs:` in testerkit.yaml adds an option of its name, "
        "with dashes: `--<key>`.",
        "",
        "## Session header",
        "",
        _see("runs/run-a-test"),
        "",
        _table(["Line", "Printed when"], [[f"`{line}`", when] for line, when in _SESSION_HEADER]),
    ]
    return "\n".join(parts).rstrip() + "\n"


def _plugin_options() -> list[dict[str, Any]]:
    source = (REPO_ROOT / "src/testerkit/pytest_plugin/hooks.py").read_text()
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef) and node.name == "pytest_addoption":
            return _extract_addoption_calls(node)
    raise SystemExit("error: pytest_addoption not found in pytest_plugin/hooks.py")


def _generate_pytest_options(*, check: bool) -> bool:
    body = _pytest_options_body(_plugin_options())
    return _write_page("pytest-options", {"pytest-options": body}, check=check)


# ── Data models and events ───────────────────────────────────────────────────

# section: (concept page, models). Models their fields hold are listed with them.
_DATA_MODEL_SECTIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "Run": ("runs/runs", ("testerkit.analysis.runs_query.RunRow", "testerkit.api.schemas.RunView")),
    "Step": (
        "data/step-records",
        (
            "testerkit.analysis.steps_query.StepRow",
            "testerkit.analysis.steps_query.StepNode",
            "testerkit.api.schemas.StepView",
        ),
    ),
    "Measurement": (
        "tests/measurements",
        ("testerkit.data.read_models.MeasurementRow", "testerkit.api.schemas.MeasurementView"),
    ),
    "Instrument record": (
        "stations/instruments",
        ("testerkit.models.instrument.InstrumentRecord", "testerkit.api.schemas.InstrumentView"),
    ),
}


def _import(dotted: str) -> Any:
    module, name = dotted.rsplit(".", 1)
    return getattr(importlib.import_module(module), name)


def _shown_fields(model: type[BaseModel]) -> dict[str, FieldInfo]:
    out = {}
    for name, field in model.model_fields.items():
        extra = field.json_schema_extra
        if not (isinstance(extra, dict) and extra.get("reference") == "hidden"):
            out[field.alias or name] = field
    return out


def _data_model_sections() -> dict[str, list[type[BaseModel]]]:
    seen: set[str] = set()
    sections: dict[str, list[type[BaseModel]]] = {}
    for section, (_, dotted) in _DATA_MODEL_SECTIONS.items():
        queue = [_import(d) for d in dotted]
        while queue:
            model = queue.pop(0)
            if model.__name__ in seen:
                continue
            seen.add(model.__name__)
            sections.setdefault(section, []).append(model)
            for field in _shown_fields(model).values():
                queue.extend(_nested_models(field.annotation))
    return sections


def _data_model_names() -> set[str]:
    return {m.__name__ for models in _data_model_sections().values() for m in models}


def _api_type(ann: Any, links: dict[str, str]) -> str:
    """A type as Python and JSON readers know it; a model not listed anywhere is an object."""
    origin = get_origin(ann)
    if origin is typing.Annotated:
        return _api_type(get_args(ann)[0], links)
    if origin is Literal:
        return " or ".join(f"`{v}`" for v in get_args(ann))
    if origin is Union or origin is types.UnionType:
        parts = [_api_type(a, links) for a in get_args(ann) if a is not type(None)]
        if type(None) in get_args(ann):
            parts.append("None")
        return " or ".join(dict.fromkeys(parts))
    if origin is not None:
        args = ", ".join(_api_type(a, links) for a in get_args(ann))
        name = getattr(origin, "__name__", str(origin))
        return f"{name}[{args}]" if args else name
    if _model_of(ann):
        return links.get(ann.__name__, "object")
    if isinstance(ann, type) and issubclass(ann, Enum):
        return " or ".join(f"`{m.value}`" for m in ann) if len(ann) <= 8 else "str"
    if isinstance(ann, typing.ForwardRef):
        ann = ann.__forward_arg__
    if isinstance(ann, str):
        return links.get(ann, "object")
    if ann is type(None):
        return "None"
    if ann is Any:
        return "Any"
    return getattr(ann, "__name__", str(ann))


def _data_model_links(prefix: str) -> dict[str, str]:
    return {n: f"[{n}]({prefix}#{_slug(n)})" for n in _data_model_names()}


def _field_rows(
    model: type[BaseModel], anchors: _Anchors, group: str, links: dict[str, str]
) -> list[list[str]]:
    keys = _Keys("data-models")
    return [
        [
            anchors.entry(name, group),
            _api_type(field.annotation, links),
            keys.default_of("", name, field),
            _sentence(field.description),
        ]
        for name, field in sorted(_shown_fields(model).items())
    ]


_FIELD_HEADER = ["Field", "Type", "Default", "Meaning"]


def _generate_data_models(*, check: bool) -> bool:
    links = _data_model_links("")
    anchors = _Anchors()
    parts: list[str] = []
    for section, models in _data_model_sections().items():
        parts += [f"## {section}", "", _see(_DATA_MODEL_SECTIONS[section][0]), ""]
        for model in models:
            parts += [f"### `{model.__name__}`", ""]
            blurb = _sentence(model.__dict__.get("__doc__"))
            if blurb:
                parts += [blurb, ""]
            rows = _field_rows(model, anchors, model.__name__, links)
            parts += [_table(_FIELD_HEADER, rows), ""]
    body = "\n".join(parts).rstrip() + "\n"
    return _write_page("data-models", {"data-models": body}, check=check)


# section: concept page
_EVENT_SECTIONS = {
    "Common fields": "data/events",
    "Session and run": "data/sessions",
    "Steps and measurements": "data/step-records",
    "Instruments": "stations/instruments",
    "Channels and files": "data/channels",
    "Prompts": "tests/prompts",
    "Event file": "data/events",
}
# The section of each category of _EVENT_CATEGORIES; a class listed by name overrides it.
_EVENT_SECTION_OF = {
    "Session": "Session and run",
    "Run": "Session and run",
    "Site (multi-UUT)": "Session and run",
    "Test": "Steps and measurements",
    "Fixture": "Instruments",
    "Route (switching)": "Instruments",
    "Instrument (proxy traffic)": "Instruments",
    "Instrument (reservation)": "Instruments",
    "Channel (lifecycle)": "Channels and files",
    "File": "Channels and files",
    "Prompt": "Prompts",
}


def _generate_events(*, check: bool) -> bool:
    from testerkit.data import event_log, events

    links = _data_model_links("data-models.md")
    anchors = _Anchors()
    by_section: dict[str, list[type[BaseModel]]] = {}
    for category, class_names in _EVENT_CATEGORIES:
        for class_name in class_names:
            section = _EVENT_SECTION_OF.get(class_name) or _EVENT_SECTION_OF.get(category)
            if section is None:
                raise SystemExit(f"error: event category '{category}' has no section")
            by_section.setdefault(section, []).append(getattr(events, class_name))
    missing = events.ALL_EVENTS - {c for classes in by_section.values() for c in classes}
    if missing:
        names = sorted(c.__name__ for c in missing)
        raise SystemExit(f"error: add event class(es) to _EVENT_CATEGORIES: {names}")

    parts: list[str] = []
    for section, concept in _EVENT_SECTIONS.items():
        parts += [f"## {section}", "", _see(concept), ""]
        if section == "Common fields":
            rows = _field_rows(events.EventBase, anchors, section, links)
            parts += [_table(_FIELD_HEADER, rows), ""]
        for cls in sorted(by_section.get(section, []), key=_event_type_value):
            name = _event_type_value(cls)
            parts += [f"### `{name}`", ""]
            blurb = _sentence(cls.__dict__.get("__doc__"))
            if blurb:
                parts += [blurb, ""]
            rows = [
                [
                    anchors.entry(field, name),
                    _api_type(info.annotation, links),
                    _Keys("data-models").default_of("", field, info),
                    _sentence(info.description),
                ]
                for field, info in sorted(cls.model_fields.items())
                if field not in events.EventBase.model_fields and field != "event_type"
            ]
            if rows:
                parts += [_table(_FIELD_HEADER, rows), ""]
            else:
                parts += ["Common fields only.", ""]
        if section == "Event file":
            rows = [
                [anchors.entry(column.name, section), str(column.type)]
                for column in sorted(event_log._IPC_SCHEMA, key=lambda c: c.name)
            ]
            parts += [
                "An event file is an Arrow IPC stream named `{session_id}-{writer8}_{n}.arrow`: "
                "`writer8` stands for the writer, and `n` counts its files from 0. `json` holds "
                "the whole event.",
                "",
                _table(["Column", "Type"], rows),
                "",
            ]
    body = "\n".join(parts).rstrip() + "\n"
    return _write_page("event-types", {"events": body}, check=check)


# ── Query API ────────────────────────────────────────────────────────────────

# One line per name of testerkit.queries: (section, concept page).
_QUERY_HOMES: dict[str, tuple[str, str]] = {
    "RunsQuery": ("Runs", "analysis/query-from-python"),
    "StepsQuery": ("Steps", "analysis/query-from-python"),
    "MeasurementsQuery": ("Measurements", "analysis/query-from-python"),
    "EventStore": ("Events", "data/read-events"),
    "Store": ("Events", "data/data-stores"),
    "FieldRef": ("Field references", "analysis/explore-measurements"),
    "FieldRole": ("Field references", "analysis/explore-measurements"),
    "ColumnSchema": ("Field references", "analysis/explore-measurements"),
}
_QUERY_SECTIONS = ["Runs", "Steps", "Measurements", "Events", "Field references"]


def _signature(label: str, function: Any, links: dict[str, str], *, skip_first: bool) -> str:
    parameters = list(inspect.signature(function).parameters.values())[1 if skip_first else 0 :]
    shown: list[str] = []
    for p in parameters:
        if p.name.startswith("_"):
            continue
        if p.kind is inspect.Parameter.KEYWORD_ONLY and not any(s.startswith("*") for s in shown):
            shown.append("*")
        star = {inspect.Parameter.VAR_POSITIONAL: "*", inspect.Parameter.VAR_KEYWORD: "**"}
        bit = star.get(p.kind, "") + p.name
        if p.annotation is not inspect.Parameter.empty:
            written = p.annotation
            text = written if isinstance(written, str) else _api_type(written, {})
            bit += f": {text}".replace("`", "")
        if p.default is not inspect.Parameter.empty:
            default = p.default.value if isinstance(p.default, Enum) else p.default
            bit += f" = {default!r}"
        shown.append(bit)
    if shown and shown[-1] == "*":
        shown.pop()
    returns = inspect.signature(function).return_annotation
    tail = ""
    if returns is not inspect.Signature.empty and returns not in (None, "None"):
        text = returns if isinstance(returns, str) else _api_type(returns, {})
        tail = f" → {text}".replace("`", "")
    return f"`{label}({', '.join(shown)}){tail}`"


def _query_entry(name: str, obj: Any, links: dict[str, str]) -> list[str]:
    parts = [f"### `{name}`", ""]
    blurb = _sentence(obj.__doc__)
    if blurb:
        parts += [blurb, ""]
    if _model_of(obj):
        keys = _Keys("data-models")
        rows = [
            [
                f"`{n}`",
                _api_type(f.annotation, {}),
                keys.default_of("", n, f),
                _sentence(f.description),
            ]
            for n, f in sorted(_shown_fields(obj).items())
        ]
        parts += [_table(_FIELD_HEADER, rows), ""]
    elif issubclass(obj, Enum):
        rows = [[f"`{m.value}`"] for m in obj]
        return [*parts, _table(["Value"], rows), ""]
    elif not getattr(obj, "_is_protocol", False):
        parts += [_signature(name, obj.__init__, links, skip_first=True), ""]
    for method, raw in sorted(vars(obj).items()):
        if method.startswith("_"):
            continue
        if isinstance(raw, property):
            parts += [f"#### `{name}.{method}`", "", "Read-only attribute.", ""]
            doc = _sentence(raw.__doc__)
        elif isinstance(raw, classmethod | staticmethod) or inspect.isfunction(raw):
            function = getattr(raw, "__func__", raw)
            parts += [f"#### `{name}.{method}`", ""]
            skip = not isinstance(raw, staticmethod)
            parts += [_signature(f"{name}.{method}", function, links, skip_first=skip), ""]
            doc = _sentence(function.__doc__)
        else:
            continue
        if doc:
            parts += [doc, ""]
    return parts


def _generate_python_queries(*, check: bool) -> bool:
    from testerkit import queries

    unplaced = set(queries.__all__) - set(_QUERY_HOMES)
    if unplaced:
        raise SystemExit(f"error: add to _QUERY_HOMES: {sorted(unplaced)}")
    links = _data_model_links("data-models.md")
    parts: list[str] = [
        "While the [index](../data/manage-data.md#index-rebuild) of a store is being built, a "
        "query waits, gives one warning, and raises `testerkit.IndexNotReadyError` if no further "
        "file is read for 60 seconds. `index_built()` says whether it is complete, without "
        "waiting.",
        "",
    ]
    for section in _QUERY_SECTIONS:
        parts += [f"## {section}", ""]
        names = [n for n, (s, _) in _QUERY_HOMES.items() if s == section and n in queries.__all__]
        for name in names:
            entry = _query_entry(name, getattr(queries, name), links)
            parts += [*entry[:2], _see(_QUERY_HOMES[name][1]), "", *entry[2:]]
    body = "\n".join(parts).rstrip() + "\n"
    return _write_page("python-queries", {"python-queries": body}, check=check)


# ── MCP tools ────────────────────────────────────────────────────────────────

# section: (concept page, tools). A tool named in no section is listed under "Other tools".
_MCP_SECTIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "Project": (
        "ai-agents/mcp-server",
        ("testerkit_open", "testerkit_project", "testerkit_schema"),
    ),
    "Discovery and matching": ("stations/matching", ("testerkit_discover", "testerkit_match")),
    "Runs and prompts": (
        "ai-agents/agent-runs",
        ("testerkit_prompts", "testerkit_run", "testerkit_run_status"),
    ),
    "Data": (
        "ai-agents/ask-about-results",
        (
            "testerkit_channels",
            "testerkit_events",
            "testerkit_files",
            "testerkit_history",
            "testerkit_runs",
            "testerkit_sessions",
            "testerkit_steps",
        ),
    ),
    "Metrics": ("analysis/metrics", ("testerkit_metrics",)),
    "Measurement history": (
        "analysis/comparable-results",
        (
            "testerkit_input_set_cells",
            "testerkit_input_set_days",
            "testerkit_input_set_values",
            "testerkit_input_sets",
            "testerkit_measurement_identities",
            "testerkit_station_day_label",
        ),
    ),
}


def _schema_type(schema: dict[str, Any]) -> tuple[str, str]:
    """(type, allowed values) of one JSON Schema property."""
    if "anyOf" in schema:
        parts = [_schema_type(s) for s in schema["anyOf"] if s.get("type") != "null"]
        return (
            " or ".join(dict.fromkeys(p[0] for p in parts)),
            ", ".join(dict.fromkeys(p[1] for p in parts if p[1])),
        )
    values = schema.get("enum", [schema["const"]] if "const" in schema else [])
    # "" (ask for none) is told in the description; empty backticks would say nothing
    allowed = ", ".join(f"`{v}`" for v in values if v != "")
    if "$ref" in schema:
        return "object", allowed
    if schema.get("type") == "array":
        inner, allowed = _schema_type(schema.get("items", {}))
        return f"list of {inner}", allowed
    return schema.get("type", "any"), allowed


def _schema_default(schema: dict[str, Any], required: bool) -> str:
    if required:
        return "required"
    value = schema.get("default")
    if value is None:
        return ""
    return f"`{str(value).lower() if isinstance(value, bool) else value}`"


def _mcp_body(tools: dict[str, Any], prompts: dict[str, Any]) -> str:
    placed = {tool for _, names in _MCP_SECTIONS.values() for tool in names}
    sections = list(_MCP_SECTIONS.items())
    other = tuple(sorted(set(tools) - placed))
    if other:
        sections.append(("Other tools", ("ai-agents/mcp-server", other)))
    anchors = _Anchors()
    parts: list[str] = []
    for section, (concept, names) in sections:
        parts += [f"## {section}", "", _see(concept), ""]
        for name in sorted(n for n in names if n in tools):
            tool = tools[name]
            parts += [f"### `{name}`", "", _sentence(tool.description), ""]
            schema = tool.parameters or {}
            rows = []
            for param, spec in sorted(schema.get("properties", {}).items()):
                kind, allowed = _schema_type(spec)
                required = param in schema.get("required", [])
                rows.append(
                    [
                        anchors.entry(param, name),
                        kind,
                        _schema_default(spec, required),
                        allowed,
                        _sentence(spec.get("description")),
                    ]
                )
            if rows:
                parts += [_table(["Parameter", "Type", "Default", "Allowed", "Meaning"], rows), ""]
            else:
                parts += ["No parameters.", ""]
        if section == "Project":
            for name, prompt in sorted(prompts.items()):
                parts += [f"### `{name}` (prompt)", "", _sentence(prompt.description), ""]
                arguments = [a.name for a in (prompt.arguments or [])]
                if arguments:
                    parts += ["Arguments: " + ", ".join(f"`{a}`" for a in arguments) + ".", ""]
    return "\n".join(parts).rstrip() + "\n"


def _generate_mcp_tools(*, check: bool) -> bool:
    import asyncio

    from testerkit.mcp.server import create_mcp_server

    mcp = create_mcp_server()
    body = _mcp_body(
        asyncio.run(_mcp_by_name(mcp, "tools")), asyncio.run(_mcp_by_name(mcp, "prompts"))
    )
    waits = (
        "While an [index is built](../data/manage-data.md#index-rebuild), a tool that reads it "
        "waits up to 10 seconds, then answers with an error that has `files_read` and "
        "`files_total`."
    )
    return _write_page("mcp-tools", {"mcp-tools": f"{waits}\n\n{body}"}, check=check)


# ── HTTP API ─────────────────────────────────────────────────────────────────

# section: (concept page, path prefixes). The longest prefix wins; a route under none of them
# is listed under "Other".
_HTTP_PAGE_SECTIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "Definitions": (
        "configuration/definitions-and-assets",
        (
            "/api/assets",
            "/api/discover",
            "/api/enum",
            "/api/enum-reference",
            "/api/fixtures",
            "/api/instruments",
            "/api/match",
            "/api/new",
            "/api/open",
            "/api/parts",
            "/api/profiles",
            "/api/read",
            "/api/save",
            "/api/schema",
            "/api/sequences",
            "/api/stations",
            "/api/validate",
        ),
    ),
    "API description": (
        "integrations/external-systems",
        ("/api/docs", "/api/openapi.json", "/api/redoc"),
    ),
    "Runs": ("runs/launch-requests", ("/api/active", "/api/runs")),
    "Prompts": ("runs/answer-a-prompt", ("/api/prompts",)),
    "Data": ("data/data-model", ("/api/channels", "/api/events", "/api/files", "/api/sessions")),
    "Metrics": ("analysis/metrics", ("/api/metrics",)),
}

_HTTP_CONVENTIONS = [
    "Every route is under `/api`. It reads and writes JSON, except a route that sends a saved file "
    "or a web page.",
    "A whole number outside the signed 64-bit range, such as a register value of "
    "`18446744073709551615`, is sent as text with its digits.",
    "A query parameter the route does not list is refused with `400`.",
    "A list that takes `limit` returns at most that many rows.",
    "A list that takes `cursor` gives the newest entries first. Its `total` says how many match "
    "the filters, and its `next_cursor`, sent back as `cursor` with the same filters, reads the "
    "older ones. The last page has no `next_cursor`.",
    "Every error is an `application/problem+json` body (RFC 9457).",
    "While an index is built, a route that reads it waits up to 10 seconds, then answers `503` "
    "with `Retry-After`, `files_read` and `files_total`.",
]

_HTTP_STATUSES = [
    ("400", "a query parameter or a type that the route does not take"),
    ("404", "what the request addresses does not exist"),
    (
        "409",
        "a definition file that changed since it was read, or a channel read that mixes kinds "
        "of sample",
    ),
    ("415", "a saved value of a kind that cannot be sent"),
    ("416", "a `Range` header outside the file"),
    (
        "422",
        "the request is understood and its content cannot be used, or a definition file "
        "did not load",
    ),
    ("500", "an unexpected failure"),
    ("502", "a saved value that could not be read"),
    ("503", "a launch that could not be started, or an index that is still being built"),
]

_ERROR_MODELS = (
    "DefinitionProblemResponse",
    "RequestNotValidResponse",
    "ConfigProblem",
    "RequestErrorDetail",
    "ParameterErrorDetail",
    "IndexNotReadyResponse",
)


def _body_models(model: type[BaseModel]) -> list[type[BaseModel]]:
    """A request body and the models it holds that no file page lists."""
    found = [model]
    for current in found:
        current.model_rebuild()  # a field may name a model that is defined after this one
        for field in current.model_fields.values():
            for nested in _nested_models(field.annotation):
                if nested.__name__ not in _MODEL_HOMES and nested not in found:
                    if nested.__name__ != "InlineSequence":
                        found.append(nested)
    return found


def _body_links(models: list[type[BaseModel]]) -> dict[str, str]:
    links = {m.__name__: f"[{m.__name__}](#{_slug(m.__name__)})" for m in models}
    keys = _Keys("http-api")
    links.update({name: keys.link(name) for name in _MODEL_HOMES})
    links["InlineSequence"] = keys.link("SequenceConfig")
    return links


def _http_body(router: Any) -> str:
    from fastapi.openapi.utils import get_openapi
    from fastapi.routing import APIRoute

    from testerkit.renamed import ROUTES

    paths = get_openapi(title="api", version="1", routes=router.routes)["paths"]
    by_section: dict[str, list[tuple[str, str, Any]]] = {}
    bodies: list[type[BaseModel]] = []
    for path, route in _served_routes(router.routes):
        # A renamed address is only an error that gives the new one.
        if not isinstance(route, APIRoute) or path.removeprefix("/api") in ROUTES:
            continue
        matches = [
            (len(prefix), section)
            for section, (_, prefixes) in _HTTP_PAGE_SECTIONS.items()
            for prefix in prefixes
            if path == prefix or path.startswith(prefix + "/")
        ]
        section = max(matches)[1] if matches else "Other"
        for method in sorted(route.methods - {"HEAD"}):
            by_section.setdefault(section, []).append((path, method, route))
        if route.body_field is not None:
            model = route.body_field.field_info.annotation
            if _model_of(model):
                bodies += [m for m in _body_models(model) if m not in bodies]

    links = _body_links(bodies)
    shown_models = _data_model_links("data-models.md")
    anchors = _Anchors()
    parts = ["## Conventions", "", _see("runs/launch-requests"), ""]
    parts += [f"- {line}" for line in _HTTP_CONVENTIONS] + [""]
    for section in [*_HTTP_PAGE_SECTIONS, "Other"]:
        routes = by_section.get(section)
        if not routes:
            continue
        parts += [f"## {section}", ""]
        if section in _HTTP_PAGE_SECTIONS:
            parts += [_see(_HTTP_PAGE_SECTIONS[section][0]), ""]
        for path, method, route in sorted(routes, key=lambda r: (r[0], r[1])):
            label = f"{method} {path}"
            parts += [f"### `{label}`", "", _sentence(route.endpoint.__doc__), ""]
            rows = []
            for param in paths.get(path, {}).get(method.lower(), {}).get("parameters", []):
                kind, allowed = _schema_type(param["schema"])
                rows.append(
                    [
                        anchors.entry(param["name"], label),
                        param["in"],
                        kind,
                        _schema_default(param["schema"], param.get("required", False)),
                        allowed,
                        _sentence(param.get("description") or param["schema"].get("description")),
                    ]
                )
            if rows:
                header = ["Parameter", "In", "Type", "Default", "Allowed", "Meaning"]
                parts += [_table(header, rows), ""]
            body = route.body_field.field_info.annotation if route.body_field else None
            if _model_of(body):
                parts += [f"Body: {links[body.__name__]}.", ""]
            returns = _returns(route.response_model, shown_models)
            if returns:
                parts += [f"Returns: {returns}.", ""]

    if bodies:
        parts += ["## Request bodies", ""]
        for model in sorted(bodies, key=lambda m: m.__name__):
            if model.__name__ in _MODEL_HOMES or model.__name__ == "InlineSequence":
                continue
            parts += [f"### `{model.__name__}`", "", _see("runs/launch-requests"), ""]
            rows = _field_rows(model, anchors, model.__name__, links)
            parts += [_table(_FIELD_HEADER, rows), ""]

    parts += ["## Errors", "", _see("runs/launch-requests"), ""]
    parts += [
        _table(["Status", "When"], [[anchors.entry(s, "Errors"), w] for s, w in _HTTP_STATUSES]),
        "",
    ]
    errors = importlib.import_module("testerkit.models.config_problem")
    error_links = {n: f"[{n}](#{_slug(n)})" for n in _ERROR_MODELS}
    for name in _ERROR_MODELS:
        parts += [f"### `{name}`", ""]
        rows = _field_rows(getattr(errors, name), anchors, name, error_links)
        parts += [_table(_FIELD_HEADER, rows), ""]
    return "\n".join(parts).rstrip() + "\n"


def _returns(response: Any, links: dict[str, str]) -> str:
    """What a route answers with: the object's fields, linked where the page of models has them."""
    if response is None:
        return ""
    if get_origin(response) in (Union, types.UnionType):
        return " or ".join(_returns(a, links) for a in get_args(response))
    if not _model_of(response):
        return ""
    if response.__name__ in links:
        return links[response.__name__]
    fields = []
    for name, field in _shown_fields(response).items():
        held = [links[m.__name__] for m in _nested_models(field.annotation) if m.__name__ in links]
        fields.append(f"`{name}` ({held[0]})" if held else f"`{name}`")
    return "an object with " + ", ".join(fields)


def _generate_http_api(*, check: bool) -> bool:
    from testerkit.api.app import create_api_router

    body = _http_body(create_api_router())
    return _write_page("http-api", {"http-api": body}, check=check)


# =============================================================================
# Dispatcher
# =============================================================================


GENERATORS: dict[str, Any] = {
    "cli": _generate_cli,
    **{page: functools.partial(_generate_file_page, page) for page in _FILE_PAGES},
    "limit-fields": _generate_limit_fields,
    "units": _generate_units,
    "value-lists": _generate_value_lists,
    "pytest-options": _generate_pytest_options,
    "data-models": _generate_data_models,
    "events": _generate_events,
    "python-queries": _generate_python_queries,
    "mcp-tools": _generate_mcp_tools,
    "http-api": _generate_http_api,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "targets",
        nargs="*",
        choices=list(GENERATORS) + ["all"],
        help="Page(s) to regenerate; omit to print the list.",
    )
    parser.add_argument("--all", action="store_true", help="Regenerate every page.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Do not write; exit nonzero if any file would change.",
    )
    args = parser.parse_args(argv)

    if not args.targets and not args.all:
        print("Available targets:")
        for name in GENERATORS:
            print(f"  {name}")
        print("\nUse --all to regenerate every page.")
        return 0

    if args.all or "all" in args.targets:
        targets: Iterable[str] = list(GENERATORS)
    else:
        targets = args.targets

    ok = True
    for target in targets:
        if not GENERATORS[target](check=args.check):
            ok = False

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
