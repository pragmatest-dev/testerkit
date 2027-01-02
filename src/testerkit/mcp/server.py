"""MCP server for AI-assisted test generation workflows.

The platform does NOT call LLMs — it exposes these tools so that AI
agents (Claude Code, etc.) can orchestrate the full datasheet-to-test
workflow.

## Tool naming convention

All tools are prefixed ``testerkit_`` to namespace against other MCP
servers in a multi-server agent setup. Within the prefix:

- **Single-purpose actions** use ``testerkit_<verb>``:
  ``testerkit_discover`` (scan instruments), ``testerkit_match`` (check
  compatibility), ``testerkit_run`` (start a run), ``testerkit_run_status``
  (its progress), ``testerkit_open`` (browser URL), ``testerkit_schema``
  (JSON Schema lookup).
- **Domain-scoped read tools** use ``testerkit_<noun>`` where the noun
  is the table or store being queried. Sub-actions ride on an
  ``action=`` parameter so the tool count stays manageable:
  ``testerkit_runs(action="list"|"get")``, ``testerkit_steps(action=
  "list"|"tree")``, ``testerkit_metrics(action="yield"|"pareto"|
  "ppk"|"trend"|"retest"|"time_loss")``. Single-action queries
  drop the ``action`` parameter: ``testerkit_events``, ``testerkit_
  sessions``, ``testerkit_channels``, ``testerkit_files``.
- **Project-scoped CRUD** is ``testerkit_project`` — the unified
  entity multiplexer (init, list, get, save, read, lookup_enum,
  enum_reference) operating on a project root.

Tools shipped (22 + 1 prompt):
- ``testerkit_project`` — Unified project CRUD (init, list, get,
  save, read, lookup_enum, enum_reference)
- ``testerkit_discover`` — Scan for VISA instruments
- ``testerkit_match`` — Check compatibility between parts /
  stations / fixtures
- ``testerkit_run`` — Start a run and return ``{run_id, status}`` at once
- ``testerkit_run_status`` — Progress and status of any run in the project
- ``testerkit_prompts`` — The operator prompts waiting in the project:
  list, get, answer
- ``testerkit_open`` — Get URL to view in browser
- ``testerkit_schema`` — Get JSON Schema for YAML validation
- ``testerkit_events`` — Query events from the event store
- ``testerkit_sessions`` — List known sessions
- ``testerkit_channels`` — Query channel data
- ``testerkit_files`` — List FileStore artifacts (blobs, waveforms, streams)
- ``testerkit_metrics`` — Query manufacturing-test analytics
- ``testerkit_input_set_cells`` — Cells of one measurement: one row per input set, scope,
  outcome, attempt and limit set
- ``testerkit_input_set_days`` — The same cells one station day at a time (a cell's trend)
- ``testerkit_input_sets`` — The input sets of one measurement: code and full set
- ``testerkit_measurement_identities`` — Measurement identities seen on each part, hostname and
  station definition
- ``testerkit_station_day_label`` — The label for the station days of the runs in view
- ``testerkit_input_set_values`` — Raw rows of one cell
- ``testerkit_runs`` — Query the runs summary table
- ``testerkit_steps`` — Query the steps table for one run
- ``testerkit_history`` — The evidence for why a reading failed: its history
- Prompt ``datasheet-to-test`` — Full workflow guide

Tool names are part of agent prompts and therefore part of the
public contract. Renames after 0.1.0 require a deprecated-alias
window. Pick names deliberately the first time.
"""

import base64
import inspect
import json
from pathlib import Path
from typing import Annotated, Any, Literal, TypeVar, get_args

from fastmcp import FastMCP
from fastmcp.server.middleware import Middleware, MiddlewareContext
from mcp.types import CallToolResult, ImageContent, TextContent, ToolAnnotations
from pydantic import Field, ValidationError

try:
    from fastmcp.tools.tool import ToolResult
except ImportError:  # FastMCP 4 has it only here; FastMCP 2 has it only in the submodule
    from fastmcp.tools import ToolResult  # type: ignore[attr-defined, no-redef]

from testerkit.api.models import InlineSequence, InputValue, PromptAnswerRequest
from testerkit.api.params import (
    ROLE_IS_INSTRUMENT_ROLE,
    SITE_IS_SITE_INDEX,
    EntityTypeText,
    GitRemoteFilter,
    HostnameFilter,
    IncludeIncomplete,
    InstrumentRoleFilter,
    InstrumentSerialFilter,
    Limit,
    LotFilter,
    MetricsActionText,
    MetricsPeriod,
    MetricsPhase,
    MetricsSince,
    MetricsUntil,
    MinSamples,
    OutcomeFilter,
    PartFilter,
    PhaseFilter,
    ProfileFilter,
    ProjectActionText,
    ProjectFolder,
    ProjectNameFilter,
    PromptRun,
    PromptSession,
    Protocols,
    ReadingsOfUnit,
    RunsAction,
    RunsActionText,
    RunsCursor,
    SchemaTypeText,
    SequenceFilter,
    SerialFilter,
    StationFilter,
    TopN,
    UuidText,
)
from testerkit.config_errors import ConfigError
from testerkit.data._json_numbers import spell_non_finite
from testerkit.data.index_wait import SERVER, IndexNotReadyError, using
from testerkit.data.page_cursor import CursorError
from testerkit.data.pictures import PICTURE_TYPES, picture_ending
from testerkit.data.run_ids import AmbiguousRunIdError
from testerkit.mcp.reads import READ_TOOLS
from testerkit.mcp.tools import (
    definition_problem,
    discover_tool,
    metrics_tool,
    prompt_picture_bytes,
    prompts_tool,
    run_tool,
    runs_tool,
    schema_tool,
    testerkit_tool,
)
from testerkit.models.config_problem import (
    IndexNotReadyResponse,
    RequestNotValidResponse,
    is_problem,
    problem,
)
from testerkit.models.project import ProfileConfig
from testerkit.schema_export import SCHEMA_MAP


class _ToolError(ToolResult):  # type: ignore[misc]
    """A tool result the client sees as an error; the problem object is its structured content."""

    def to_mcp_result(self) -> CallToolResult:  # type: ignore[override]
        return CallToolResult(
            content=self.content, structuredContent=self.structured_content, isError=True
        )


# Tools whose HTTP route takes these arguments as a JSON body, so an error points into the body.
_BODY_TOOLS = frozenset(
    {
        "testerkit_run",
        "testerkit_input_set_cells",
        "testerkit_input_set_days",
        "testerkit_input_sets",
        "testerkit_input_set_values",
    }
)


def _argument_error(error: BaseException) -> ValidationError | None:
    """What pydantic said about a call's arguments, or None for a fault inside the tool.

    FastMCP titles the arguments' own errors ``call[<function>]``. Version 2 raises pydantic's
    error as it is; version 4 raises its own with pydantic's as the cause."""
    for candidate in (error, error.__cause__):
        if isinstance(candidate, ValidationError) and candidate.title.startswith("call["):
            return candidate
    return None


def _arguments_problem(tool: str, error: ValidationError) -> dict[str, Any]:
    """The HTTP routes' answer to the same mistake: 400 for a parameter that does not exist
    (Y144), 422 ``request-not-valid`` for a value it cannot use (Y213)."""
    body = tool in _BODY_TOOLS
    unknown = [
        str(entry["loc"][0])
        for entry in error.errors()
        if entry["type"] == "unexpected_keyword_argument"
    ]
    if "site" in unknown and tool == "testerkit_channels":
        return problem(400, SITE_IS_SITE_INDEX)
    if "role" in unknown and tool == "testerkit_events":
        return problem(400, ROLE_IS_INSTRUMENT_ROLE)
    if "outcome" in unknown and tool == "testerkit_input_set_values":
        return problem(400, "`outcome` is now `measurement_outcome`")
    if unknown and not body:
        return problem(400, f"Unknown argument {', '.join(sorted(unknown))} for {tool}")
    fields: list[tuple[tuple[str, ...], str]] = []
    arguments: list[tuple[str, str]] = []
    for entry in error.errors():
        path = tuple(str(part) for part in entry["loc"])
        if body or len(path) != 1:
            fields.append((path, entry["msg"]))
        else:
            arguments.append((path[0], entry["msg"]))
    return RequestNotValidResponse.from_errors(fields, parameter_errors=arguments).model_dump(
        mode="json"
    )


class _DefinitionProblems(Middleware):
    """Also: a tool waits a short time for an index that is being built, and then says so.

    A definition file a tool needs that does not load (a ``testerkit.yaml`` that names the
    data folder, say), or an argument it cannot take, is the HTTP routes' 422 problem object,
    whichever tool it is."""

    async def on_call_tool(self, context: MiddlewareContext, call_next: Any) -> Any:
        try:
            with using(SERVER):
                return await call_next(context)
        except Exception as error:
            if isinstance(error.__cause__, IndexNotReadyError):
                unready = IndexNotReadyResponse.from_error(error.__cause__)
                return _ToolError(structured_content=unready.body())
            # FastMCP wraps what a tool raised; the definition error is its cause.
            if isinstance(error.__cause__, ConfigError):
                return _ToolError(structured_content=definition_problem(error.__cause__))
            if isinstance(error.__cause__, CursorError):
                refused = RequestNotValidResponse.from_errors(
                    [], parameter_errors=[("cursor", str(error.__cause__))]
                )
                return _ToolError(structured_content=refused.model_dump(mode="json"))
            if isinstance(error.__cause__, AmbiguousRunIdError):
                refused = RequestNotValidResponse.from_errors(
                    [], parameter_errors=[("run_id", str(error.__cause__))]
                )
                return _ToolError(structured_content=refused.model_dump(mode="json"))
            arguments = _argument_error(error)
            if arguments is not None:
                return _ToolError(
                    structured_content=_arguments_problem(context.message.name, arguments)
                )
            raise


_R = TypeVar("_R")


def _marked(result: _R) -> _R | ToolResult:
    """Every tool's answer goes through here: a problem object (RFC 9457 shape, Y144) is
    marked as a tool error, and NaN and infinity, which JSON has not, become their words as
    in the HTTP answers."""
    if is_problem(result):
        return _ToolError(structured_content=result)
    return spell_non_finite(result)


# A chat model reads an image of a few MB at most, base64 adds a third, and every one stays in
# the assistant's context: 1 MB holds a screen-sized picture.
_MAX_CHAT_PICTURE_BYTES = 1_000_000


def _with_picture(
    result: dict[str, Any], uri: str, project: str | None
) -> dict[str, Any] | ToolResult:
    """*result* with the prompt's picture as image content, so an assistant can show it; a
    picture that can't be shown, or is too big for that, is named instead."""
    data = prompt_picture_bytes(uri, project)
    ending = picture_ending(data) if data else None
    shown = spell_non_finite(result)
    picture: TextContent | ImageContent
    if data is None or ending is None:
        picture = TextContent(type="text", text=f"The picture {uri} can't be shown.")
    elif len(data) > _MAX_CHAT_PICTURE_BYTES:
        picture = TextContent(
            type="text",
            text=(
                f"The picture {uri} is too big to include here ({len(data)} bytes, the limit "
                f"is {_MAX_CHAT_PICTURE_BYTES}). The operator screens show it."
            ),
        )
    else:
        picture = ImageContent(
            type="image", data=base64.b64encode(data).decode(), mimeType=PICTURE_TYPES[ending]
        )
    return ToolResult(
        content=[TextContent(type="text", text=json.dumps(shown)), picture],
        structured_content=shown,
    )


# Tells an assistant that the tool changes nothing. Whether it asks before a call is its own choice.
_READS = ToolAnnotations(readOnlyHint=True)


def _register(mcp: FastMCP, name: str) -> None:
    """Register a read tool: the function of :mod:`testerkit.mcp.reads`, its answer marked."""
    read = READ_TOOLS[name]
    signature = inspect.signature(read, eval_str=True)
    signature = signature.replace(return_annotation=dict[str, Any] | ToolResult)

    def tool(*args: Any, **kwargs: Any) -> Any:
        return _marked(read(*args, **kwargs))

    tool.__name__, tool.__doc__ = read.__name__, read.__doc__
    tool.__signature__ = signature  # type: ignore[attr-defined]
    tool.__annotations__ = {p.name: p.annotation for p in signature.parameters.values()}
    tool.__annotations__["return"] = signature.return_annotation
    mcp.tool(name=name, annotations=_READS)(tool)


def _load_example_snippet(relative_path: str, max_lines: int = 40) -> str:
    """Load an example file as a documentation snippet.

    The wheel ships the files under ``testerkit/_examples``; a source checkout reads them
    from the repository, so an example always matches the installed version.
    """
    package = Path(__file__).parent.parent
    path = package / "_examples" / relative_path
    if not path.exists():
        path = package.parent.parent / "examples" / relative_path
    lines = path.read_text().splitlines()
    content_lines = []
    for line in lines:
        if not content_lines and line.startswith("#"):
            continue
        content_lines.append(line)
        if len(content_lines) >= max_lines:
            content_lines.append("# ... (truncated, see examples/ for full file)")
            break
    return "\n".join(content_lines)


def _build_instructions() -> str:
    """Build MCP instructions dynamically.

    - Enum values come from the schema (single source of truth for structure)
    - Examples come from examples/ files (single source of truth for usage)
    - Behavioral rules are literal strings
    """
    # Get enum values from the schema so instructions stay current
    part_schema = SCHEMA_MAP["part"].model_json_schema()
    defs = part_schema.get("$defs", {})

    # Extract MeasurementFunction enum values
    mf = defs.get("MeasurementFunction", {})
    mf_values = mf.get("enum", [])

    # Extract Direction enum values
    direction = defs.get("Direction", {})
    dir_values = direction.get("enum", [])

    # Extract Pin role enum
    pin_role = defs.get("PinRole", {})
    role_values = pin_role.get("enum", [])

    # Load examples from examples/ files (single source of truth)
    part_example = _load_example_snippet("06-station-instruments/parts/buck_3v3.yaml", max_lines=50)
    station_example = _load_example_snippet(
        "06-station-instruments/stations/bench_01.yaml", max_lines=30
    )

    return f"""\
TesterKit: Hardware test platform. Creates tests from datasheets.

## MANDATORY: Stop and Ask at Each Step

Before proceeding to the next step, present what you found and ask for approval.
Use the most interactive/clear method available in your client:
- **Claude Desktop:** Use `ask_user_input_v0` tool for clickable widgets
- **Cursor/Cline/Others:** Present numbered choices clearly at end of message
- **Claude Code CLI:** Ask clear yes/no or multiple choice questions

**NEVER proceed without explicit user approval at each gate.**

## Workflow

To create tests from a datasheet, get the `datasheet-to-test` prompt and follow it exactly: it
is the one workflow (the `testerkit-datasheets` skill's test pipeline), with its approval gates.

**Pass `project=<path>` to ALL calls after init.**

## Schema-First Rule

**ALWAYS call `testerkit_schema(yaml_type=...)` before generating ANY YAML.**
The schema defines all valid field names, types, and structure.
Do NOT guess field names — if the schema doesn't have it, don't use it.

## Key Values (from schema)

- **MeasurementFunction** enum: `{", ".join(mf_values[:10])}`, ...
  (call `testerkit_schema(yaml_type="part")` for full list)
- **Direction** enum: `{", ".join(dir_values)}`
- **Pin types**:`{", ".join(role_values) if role_values else "power, ground, signal, reference"}`

## Examples (from examples/)

### Part Spec:
```yaml
{part_example}
```

### Station Config:
```yaml
{station_example}
```

## Tools

- `testerkit_project(action="init", path="~/project")` — Initialize, returns project_root
- `testerkit_project(action="save", type="part|station|test", id="...",
   content={{...}}, project=...)`
- `testerkit_project(action="read", path="template:test", project=...)` — Get templates
- `testerkit_schema(yaml_type="part|station|instrument|fixture")` — **Call FIRST**
- `testerkit_discover()` — Scan for connected instruments
- `testerkit_match(requirements=[...], project=...)` — Recommend catalog instruments
- `testerkit_run(station_definition="...", uut_serial_number="...", relayed=[...], project=...)`
  — Starts the run and returns `{{run_id, status}}`; poll `testerkit_run_status(run_id=...)`
- `testerkit_prompts(action="list"|"get"|"answer")` — The operator prompts a running run
  waits on: relay each to the user and answer with their answer. Every `answer` says
  `answered_by`: `"agent_relayed"` for an answer the user named or said yes to, `"agent"` for
  one you chose yourself (refused where the phase has `require_operator_answers`)
- A `testerkit_run` that sends `inputs`, a serial number or a part number also sends
  `relayed`: the names of those the user named or said yes to (`[]` if none)
- `testerkit_project(action="lookup_enum", id="FRES")` — Resolve datasheet abbreviation
- `testerkit_project(action="enum_reference")` — Full enum abbreviation table
- `testerkit_open(type="part|station|fixture|run", id="...", project=...)` — Get UI URL
- `testerkit_history(run_id=...)` — The evidence for why a reading failed

## Key Rules

1. **STOP at each step** — Show plan, ask approval, wait for response
2. **Pass project=** to all calls after init
3. **testerkit_schema() before ANY save** — match the schema exactly
4. **Instrument `type`** — use short names (psu, dmm, scope, eload, fgen, smu)
5. **mock_config** in station for default mock values
6. **A test is a .py file** — limits, sweeps and mocks live in the step of
   `sequences/<id>.yaml`
7. **definition** on instruments resolves capabilities from instruments/
8. **Choice format**: ALWAYS use numbered lists (1, 2, 3). NEVER use letter codes.
"""


WORKFLOW_FILE = (
    Path(__file__).resolve().parent.parent
    / "skills"
    / "testerkit-datasheets"
    / "references"
    / "test-pipeline.md"
)


def _build_workflow_prompt() -> str:
    """The datasheet-to-test workflow: the testerkit-datasheets skill's workflow file."""
    return WORKFLOW_FILE.read_text()


def create_mcp_server() -> FastMCP:
    """Create and configure the TesterKit MCP server."""
    mcp = FastMCP(
        "TesterKit",
        instructions=_build_instructions(),
    )
    mcp.add_middleware(_DefinitionProblems())

    # -------------------------------------------------------------------------
    # Tool 1: testerkit_project (unified CRUD over project entities)
    # -------------------------------------------------------------------------

    @mcp.tool(name="testerkit_project")
    def testerkit_project(
        action: Annotated[
            ProjectActionText, Field(description="What to do with the project or a file in it.")
        ],
        type: Annotated[
            EntityTypeText | None,
            Field(
                description=(
                    "Kind of file or entry; a `run` can't be saved, and a `test` can only be saved."
                )
            ),
        ] = None,
        id: Annotated[
            str | None,
            Field(
                description=(
                    "Name of the file without `.yaml`, id of the run, or the abbreviation for "
                    "`lookup_enum`."
                )
            ),
        ] = None,
        path: Annotated[
            str | None,
            Field(
                description=(
                    "Folder for `init`; file for `read`, or `template:<name>` or `docs:<page>`; "
                    "file or folder for `validate`, which checks the whole project when it is "
                    "left out."
                )
            ),
        ] = None,
        content: Annotated[
            dict[str, Any] | None,
            Field(description="For `save`: the keys to change with their new values."),
        ] = None,
        create: Annotated[
            bool, Field(description="For `init`: `true` creates the folder when it is missing.")
        ] = True,
        scaffold: Annotated[
            bool, Field(description="For `init`: `true` creates the subfolders of a project.")
        ] = True,
        project: Annotated[
            str | None,
            Field(
                description=(
                    "Folder of the project, as `init` returned it; required for all "
                    "actions but `init`, "
                    "`lookup_enum` and `enum_reference`."
                )
            ),
        ] = None,
        test_phase: Annotated[
            str | None, Field(description="For `list` of `profile`: only profiles of this phase.")
        ] = None,
        sequence: Annotated[
            str | None,
            Field(description="For `list` of `profile`: only profiles for this sequence."),
        ] = None,
        template: Annotated[
            str | None,
            Field(description="For `new`: the shipped definition to copy, such as `generic_dmm`."),
        ] = None,
        include_incomplete: Annotated[
            bool,
            Field(
                description=(
                    "For `get` of `run`: also gives the steps that are running or have not started."
                )
            ),
        ] = False,
        version: Annotated[
            str | None,
            Field(description="For `save` over an existing file: the version that `get` returned."),
        ] = None,
        preview: Annotated[
            bool, Field(description="For `save`: `true` returns the difference and writes nothing.")
        ] = False,
    ) -> list[dict[str, Any]] | dict[str, Any] | ToolResult:
        """Unified TesterKit operations: init, list, get, save, read, new, validate.

        Actions:
        - init: Initialize project directory (returns project_root to use in subsequent calls)
          testerkit_project(action="init", path="~/my-project")

        - list: List entities of a type
          testerkit_project(action="list", type="part", project="/path/to/project")

        - get: Get entity details
          testerkit_project(action="get", type="part", id="tps54302", project="/path/to/project")

        - save: Create/update entity
          testerkit_project(action="save", type="part", id="tps54302",
                 content={...}, project="/path/to/project")
          content changes only what it states: a field left out stays, null removes
          it (on_fail, on_error and timeout_seconds keep a null, which cancels what is
          inherited), a list replaces the whole list. Over an existing file pass the version
          that get returned. preview=True returns the diff and writes nothing.

        - read: Read project file or template
          testerkit_project(action="read", path="parts/x.yaml", project="/path/to/project")
          testerkit_project(action="read", path="template:test", project="/path/to/project")
          testerkit_project(action="read", path="docs:sequences/write-a-sequence")
          (a shipped docs page, as `testerkit docs show` prints it; needs no project)

        - new: Copy a shipped generic instrument definition into instruments/<id>.yaml
          testerkit_project(action="new", type="instrument", id="bench_dmm",
                 template="generic_dmm", project="/path/to/project")

        - validate: Validate a file or folder, as `testerkit validate --json` does; leave path
          out to check the whole project as `testerkit validate --json` with no path does.
          Each file has its status, errors and warnings; a warning does not fail it
          testerkit_project(action="validate", path="instruments/bench_dmm.yaml",
                 project="/path/to/project")
          testerkit_project(action="validate", project="/path/to/project")

        - lookup_enum: Resolve datasheet abbreviations to enum values
          testerkit_project(action="lookup_enum", id="FRES") → resistance_4w
          testerkit_project(action="lookup_enum", id="Q") → [quality_factor, charge]

        - enum_reference: Get full abbreviation table as markdown
          testerkit_project(action="enum_reference")

        Returns:
            Action-specific results.
        """
        return _marked(
            testerkit_tool(
                action,
                type,
                id,
                path,
                content,
                create,
                scaffold,
                project,
                test_phase,
                sequence,
                template,
                include_incomplete,
                version,
                preview,
            )
        )

    # -------------------------------------------------------------------------
    # Tool 2: testerkit_discover
    # -------------------------------------------------------------------------

    @mcp.tool(name="testerkit_discover")
    def discover(
        protocols: Protocols = None,
    ) -> dict[str, Any] | ToolResult:
        """Scan for connected instruments across all protocols.

        Discovers instruments using the pluggable discovery system
        (VISA, NI, serial, and any registered custom protocols).

        Returns:
            List of discovered resources with addresses, identity, and protocol. ``problems``
            names each protocol that could not search (a missing package) and how to install it:
            no result from such a protocol does not mean no instrument.
        """
        return _marked(discover_tool(protocols))

    # -------------------------------------------------------------------------
    # Tool 3: testerkit_match
    # -------------------------------------------------------------------------

    _register(mcp, "testerkit_match")

    # -------------------------------------------------------------------------
    # Tool 4: testerkit_run
    # -------------------------------------------------------------------------

    @mcp.tool(
        name="testerkit_run",
        meta={"anthropic/requiresUserInteraction": True},
        annotations=ToolAnnotations(destructiveHint=True, openWorldHint=False),
    )
    async def run(
        project: Annotated[
            str,
            Field(
                description=(
                    'Folder of the project, as `testerkit_project(action="init")` returned it.'
                )
            ),
        ],
        mock_instruments: Annotated[
            bool | None,
            Field(
                description=(
                    "`true` runs with mocks in place of the instruments, `false` with real ones; "
                    "left out, the profile or the project decides. With neither, the environment "
                    "variable is used first, and real instruments last."
                )
            ),
        ] = None,
        uut_part_number: Annotated[
            str | None, Field(description="Part number of the unit.")
        ] = None,
        uut_revision: Annotated[str | None, Field(description="Revision of the unit.")] = None,
        uut_serial_number: Annotated[
            str | None, Field(description="Serial number of the unit.")
        ] = None,
        uut_serial_numbers: Annotated[
            dict[str, str] | None,
            Field(
                description=(
                    "Serial numbers of the units in a run with several sites, by the name of the "
                    "site."
                )
            ),
        ] = None,
        uut_lot_number: Annotated[str | None, Field(description="Lot number of the unit.")] = None,
        station_definition: Annotated[
            str | None,
            Field(
                description=(
                    "Station that the run uses: its file name in `stations/` without `.yaml`."
                )
            ),
        ] = None,
        station_serial_number: Annotated[
            str | None,
            Field(description="Serial number of the station, in place of its file name."),
        ] = None,
        fixture_definition: Annotated[
            str | None,
            Field(
                description=(
                    "Fixture that the run uses: its file name in `fixtures/` without `.yaml`."
                )
            ),
        ] = None,
        fixture_serial_number: Annotated[
            str | None, Field(description="Serial number of the fixture.")
        ] = None,
        site: Annotated[
            str | None, Field(description="Only this site, by its number from 0 or its name.")
        ] = None,
        test_path: Annotated[
            str | list[str] | None,
            Field(
                description=(
                    "What runs: a folder, a file or a test such as "
                    "`tests/test_rail.py::test_rail`, or a list of them. With a sequence, only "
                    "its steps that run these tests, or one step as "
                    "`sequences/<id>.yaml::<step>`; `sequences/<id>.yaml` alone runs that whole "
                    "sequence."
                )
            ),
        ] = None,
        keyword: Annotated[
            str | None,
            Field(
                description=(
                    "Only tests whose name fits this `pytest` expression, as with the option `-k`."
                )
            ),
        ] = None,
        sequence: Annotated[
            str | None,
            Field(
                description=(
                    "Sequence that runs: its file name in `sequences/` without `.yaml`; left out, "
                    "the project's `default_sequence`."
                )
            ),
        ] = None,
        no_sequence: Annotated[
            bool,
            Field(
                description=(
                    "`true` runs without a sequence, for example to run a test that the project's "
                    "`default_sequence` doesn't list."
                )
            ),
        ] = False,
        test_profile: Annotated[
            str | None,
            Field(
                description=(
                    "Profile that the run uses: its file name in `profiles/` without `.yaml`."
                )
            ),
        ] = None,
        no_test_profile: Annotated[
            bool,
            Field(
                description=(
                    "`true` runs without a profile, also when the project has a `default_profile`."
                )
            ),
        ] = False,
        test_phase: Annotated[
            str | None,
            Field(
                description=(
                    "Phase of the run, such as `production`. `development` runs a profile of "
                    "another phase without what that phase asks for, for scripts and debugging."
                )
            ),
        ] = None,
        rehearse: Annotated[
            bool,
            Field(
                description=(
                    "`true` asks for all that the phase asks for, and saves the run as a "
                    "rehearsal, which does not count."
                )
            ),
        ] = False,
        operator_id: Annotated[
            str | None,
            Field(description="Who runs the test, such as a login name or badge number."),
        ] = None,
        use_auto_answers: Annotated[
            bool,
            Field(
                description=(
                    "`true` gives the auto answers, so nothing is asked; refused with real "
                    "instruments, so use it with `mock_instruments=true`."
                )
            ),
        ] = False,
        inputs: Annotated[
            dict[str, InputValue] | None,
            Field(
                description=(
                    "Answers to the project's `required_inputs`, by name, as text or a number; "
                    "these are not asked."
                )
            ),
        ] = None,
        relayed: Annotated[
            list[str] | None,
            Field(
                description=(
                    "Required when you send `inputs`, `uut_serial_number`, `uut_serial_numbers` "
                    "or `uut_part_number`: the names of those that the user named or said yes to. "
                    'A name is a key of `inputs` (such as "cable") or an argument (such as '
                    '"uut_serial_number"). They are saved as `agent_relayed`; every value you '
                    "chose or worked out yourself (also from a file, a photo or an earlier run) "
                    "is left off and saved as `agent`. Send `[]` if you chose them all."
                )
            ),
        ] = None,
        inline_sequence: Annotated[
            InlineSequence | None,
            Field(
                description=(
                    "Whole sequence given here in place of a file, with the keys of "
                    "`sequences/<id>.yaml` without an id. Nothing is saved to the project; the "
                    "run records it. It can't be combined with `sequence` or `no_sequence`, and "
                    "can't have a step that calls a sequence. The project needs no station, part "
                    "or fixture files."
                )
            ),
        ] = None,
        inline_profile: Annotated[
            ProfileConfig | None,
            Field(
                description=(
                    "Whole profile given here in place of a file, with the keys of "
                    "`profiles/<name>.yaml`. Nothing is saved to the project; the run records it. "
                    "It can't be combined with `test_profile` or `no_test_profile`. Its "
                    "`use_auto_answers` and `mock_instruments` count as those of a named profile."
                )
            ),
        ] = None,
    ) -> dict[str, Any] | ToolResult:
        """Start a run and return at once with `{run_id, status}`.

        The user approves every call of this tool before it runs. The approval shows the
        run's content, which is these arguments: `test_path` (what runs), `sequence` and
        `test_profile` (the names of the sequence and profile that apply), `inline_sequence` and
        `inline_profile` (a whole sequence or profile given in the call, shown to the user in full)
        and `mock_instruments` (mock or real instruments). Set them explicitly so the user sees
        what will run.

        Poll `testerkit_run_status` for progress; read results with `testerkit_runs`.
        Arguments are the launch fields the HTTP `POST /api/runs` takes.

        The run's operator prompts are visible to this server: poll `testerkit_prompts`
        while the run is running, relay each prompt to the user, and answer with their
        answer.

        Returns:
            `{run_id, status}`.
        """
        fields = {
            "uut_part_number": uut_part_number,
            "uut_revision": uut_revision,
            "uut_serial_number": uut_serial_number,
            "uut_serial_numbers": uut_serial_numbers,
            "uut_lot_number": uut_lot_number,
            "station_definition": station_definition,
            "station_serial_number": station_serial_number,
            "fixture_definition": fixture_definition,
            "fixture_serial_number": fixture_serial_number,
            "site": site,
            "test_path": test_path,
            "keyword": keyword,
            "sequence": sequence,
            "no_sequence": no_sequence,
            "test_profile": test_profile,
            "no_test_profile": no_test_profile,
            "test_phase": test_phase,
            "rehearse": rehearse,
            "operator_id": operator_id,
            "mock_instruments": mock_instruments,
            "use_auto_answers": use_auto_answers,
            "inputs": inputs,
            "relayed": relayed,
            "inline_sequence": inline_sequence,
            "inline_profile": inline_profile,
        }
        return _marked(await run_tool(project, fields))

    # -------------------------------------------------------------------------
    # Tool 4b: testerkit_run_status
    # -------------------------------------------------------------------------

    _register(mcp, "testerkit_run_status")

    # -------------------------------------------------------------------------
    # Tool 4c: testerkit_prompts
    # -------------------------------------------------------------------------

    @mcp.tool(name="testerkit_prompts")
    def prompts(
        action: Annotated[
            Literal["list", "get", "answer"],
            Field(description="What to do: `list` the open prompts, `get` one or `answer` one."),
        ],
        prompt_id: Annotated[
            UuidText | None,
            Field(description="Id of the prompt; required for `get` and `answer`."),
        ] = None,
        run_id: PromptRun = None,
        session_id: PromptSession = None,
        confirmed: Annotated[
            bool, Field(description="`true` to continue, for a confirm prompt.")
        ] = False,
        choice: Annotated[
            int | None,
            Field(description="Position of the chosen answer in `choices`, counted from 0."),
        ] = None,
        value: Annotated[str | None, Field(description="Text or number that was entered.")] = None,
        stopped: Annotated[bool, Field(description="`true` stops the run.")] = False,
        answered_by: Annotated[
            str | None,
            Field(
                description=(
                    "Required for `answer`: `agent_relayed` when you pass on an answer that the "
                    "user named or said yes to, `agent` when you chose it or worked it out "
                    "yourself. There is no default. A phase with `require_operator_answers` "
                    "refuses `agent`."
                ),
                json_schema_extra={"enum": ["agent", "agent_relayed"]},
            ),
        ] = None,
        project: ProjectFolder = None,
    ) -> dict[str, Any] | ToolResult:
        """The operator prompts waiting in the project: read them, answer them.

        Every run of the project asks here, whoever started it (this server, `testerkit
        serve`, a terminal). A run waits for each prompt (there is no timeout unless the
        prompt sets one); the operator UI, `testerkit prompts` and the run's terminal can
        answer too, and the run takes the first valid answer. This tool never waits.

        Actions:
            list: `{"prompts": [...]}`, the open prompts (`run_id` or `session_id` narrows).
                Each has `id`, `type` (confirm, choice, text, number), `title`, `message`,
                `step_name`, `choices` (choice), `input_type` (text and number: as `type`),
                `suggestions` (text and number: the recent values for this prompt, newest
                first, which you can offer the user), `agent_answers_allowed`, `image` (the
                address of its picture, when it has one).
            get: One open prompt (`prompt_id`). Its picture comes with it as image content:
                show it to the user with the question.
            answer: Offer an answer (`prompt_id`): `confirmed=true` for a confirm; `choice`
                (the index into `choices`) for a choice; `value` (a string) for a text or
                number prompt; `stopped=true` to stop the run. The reply `{"status":
                "offered"}` means the offer was made, not taken: list again to see whether
                the prompt closed.

        Who answers: every `answer` says it in `answered_by`. Ask the user, answer with what
        they said and send `answered_by="agent_relayed"`. Send `answered_by="agent"` when you
        chose the answer yourself or worked it out; the run takes it unless its phase has
        `require_operator_answers` (`agent_answers_allowed` says which), otherwise the offer is
        left unmatched and the prompt stays open for the user.
        """
        answer = PromptAnswerRequest(
            confirmed=confirmed,
            choice=choice,
            value=value,
            stopped=stopped,
            # Anything else is refused by the tool, with what the two words mean.
            answered_by=answered_by if answered_by in ("agent", "agent_relayed") else "operator",
        )
        result = prompts_tool(action, prompt_id, run_id, session_id, answer, project)
        if action == "get" and not is_problem(result) and result.get("image"):
            return _with_picture(result, result["image"], project)
        return _marked(result)

    # -------------------------------------------------------------------------
    # Tool 5: testerkit_open
    # -------------------------------------------------------------------------

    _register(mcp, "testerkit_open")

    # -------------------------------------------------------------------------
    # Tool 6: testerkit_schema
    # -------------------------------------------------------------------------

    @mcp.tool(name="testerkit_schema", annotations=_READS)
    def schema(
        yaml_type: Annotated[
            SchemaTypeText | None,
            Field(description="Kind of file; left out, the kinds are listed."),
        ] = None,
    ) -> dict[str, Any] | ToolResult:
        """Get JSON Schema for a TesterKit YAML file type.

        CALL THIS BEFORE generating any YAML. The schema is the single
        source of truth for field names, types, enums, and structure.

        Returns:
            JSON Schema for the requested YAML type.
        """
        return _marked(schema_tool(yaml_type))

    # -------------------------------------------------------------------------
    # Tool 7: testerkit_events
    # -------------------------------------------------------------------------

    _register(mcp, "testerkit_events")

    # -------------------------------------------------------------------------
    # Tool 8: testerkit_sessions
    # -------------------------------------------------------------------------

    _register(mcp, "testerkit_sessions")

    # -------------------------------------------------------------------------
    # Tool 9: testerkit_channels
    # -------------------------------------------------------------------------

    _register(mcp, "testerkit_channels")

    # -------------------------------------------------------------------------
    # Tool: testerkit_files
    # -------------------------------------------------------------------------

    _register(mcp, "testerkit_files")

    # -------------------------------------------------------------------------
    # Tool 10: testerkit_metrics
    # -------------------------------------------------------------------------

    @mcp.tool(name="testerkit_metrics", annotations=_READS)
    def query_metrics(
        action: Annotated[MetricsActionText, Field(description="What to compute.")],
        uut_part_number: PartFilter = None,
        station_hostname: HostnameFilter = None,
        station_definition: StationFilter = None,
        test_phase: MetricsPhase = None,
        since: MetricsSince = None,
        until: MetricsUntil = None,
        period: MetricsPeriod = "day",
        top_n: TopN = 10,
        min_samples: MinSamples = 10,
        project: ProjectFolder = None,
        uut_lot_number: LotFilter = None,
        profile_id: ProfileFilter = None,
        sequence_id: SequenceFilter = None,
        readings: ReadingsOfUnit = "first",
    ) -> dict[str, Any] | ToolResult:
        """Query manufacturing-test analytics (DuckDB SQL aggregated from parquet rows).

        Fast analytics without loading all data into Python. Supports:
        - yield: FPY, final yield, total yield, runs per unit, run counts, duration stats,
          one row per part, hostname, station definition, phase, sequence and period
        - pareto: Top failure modes by count
        - ppk: Process performance (Ppk/Pp) per step, set of conditions and measurement
        - trend: Yield trend over time
        - retest: Retested units and retest rate per part, hostname, station definition, phase and
          period; a unit is in the row of its first run, and a further run of the same sequence is a
          retest
        - time_loss: Time lost to failures and errors
        """
        return _marked(
            metrics_tool(
                action,
                uut_part_number=uut_part_number,
                station_hostname=station_hostname,
                station_definition=station_definition,
                test_phase=test_phase,
                since=since,
                until=until,
                period=period,
                top_n=top_n,
                min_samples=min_samples,
                project=project,
                uut_lot_number=uut_lot_number,
                profile_id=profile_id,
                sequence_id=sequence_id,
                readings=readings,
            )
        )

    _register(mcp, "testerkit_input_set_cells")

    _register(mcp, "testerkit_input_set_days")

    _register(mcp, "testerkit_input_sets")

    _register(mcp, "testerkit_measurement_identities")

    _register(mcp, "testerkit_station_day_label")

    _register(mcp, "testerkit_input_set_values")

    # -------------------------------------------------------------------------
    # Tool: testerkit_runs
    # -------------------------------------------------------------------------

    @mcp.tool(name="testerkit_runs", annotations=_READS)
    def query_runs(
        action: Annotated[
            RunsActionText,
            Field(description="What to do; `refused` lists the runs that could not be shown."),
        ] = "list",
        run_id: Annotated[
            str | None,
            Field(description="For `get`: the run's id, or a start of it that only one run has."),
        ] = None,
        limit: Limit = 50,
        project: ProjectFolder = None,
        uut_serial_number: SerialFilter = None,
        uut_part_number: PartFilter = None,
        uut_lot_number: LotFilter = None,
        station_definition: StationFilter = None,
        station_hostname: HostnameFilter = None,
        test_phase: PhaseFilter = None,
        outcome: OutcomeFilter = None,
        profile_id: ProfileFilter = None,
        sequence_id: SequenceFilter = None,
        instrument_role: InstrumentRoleFilter = None,
        instrument_serial_number: InstrumentSerialFilter = None,
        project_name: ProjectNameFilter = None,
        git_remote: GitRemoteFilter = None,
        since: MetricsSince = None,
        until: MetricsUntil = None,
        cursor: RunsCursor = None,
        include_incomplete: IncludeIncomplete = False,
    ) -> dict[str, Any] | ToolResult:
        """Query the runs table — denormalized run-level summaries, newest first.

        The filters, `since`, `until` and `cursor` are for `list`; an empty one counts as not
        given. `get` returns the run with its steps and readings; `include_incomplete` is for
        it.
        """
        if action not in get_args(RunsAction):
            valid = list(get_args(RunsAction))
            return _marked(problem(400, f"Unknown action '{action}'. Valid: {valid}"))
        return _marked(
            runs_tool(
                action=action,  # type: ignore[arg-type]
                run_id=run_id,
                limit=limit,
                project=project,
                uut_serial_number=uut_serial_number,
                uut_part_number=uut_part_number,
                uut_lot_number=uut_lot_number,
                station_definition=station_definition,
                station_hostname=station_hostname,
                test_phase=test_phase,
                outcome=outcome,
                profile_id=profile_id,
                sequence_id=sequence_id,
                instrument_role=instrument_role,
                instrument_serial_number=instrument_serial_number,
                project_name=project_name,
                git_remote=git_remote,
                since=since,
                until=until,
                cursor=cursor,
                include_incomplete=include_incomplete,
            )
        )

    # -------------------------------------------------------------------------
    # Tool: testerkit_steps
    # -------------------------------------------------------------------------

    _register(mcp, "testerkit_steps")

    # -------------------------------------------------------------------------
    # Tool: testerkit_history
    # -------------------------------------------------------------------------

    _register(mcp, "testerkit_history")

    # -------------------------------------------------------------------------
    # Prompt: datasheet-to-test workflow
    # -------------------------------------------------------------------------

    @mcp.prompt(name="datasheet-to-test")
    def datasheet_to_test_prompt() -> str:
        """Get the full datasheet-to-test workflow guide.

        Use this prompt when starting a new test creation workflow from a datasheet.
        It provides step-by-step instructions for the complete workflow.
        """
        return _build_workflow_prompt()

    return mcp


def run_mcp_server():
    """Run the MCP server (for CLI entry point)."""
    mcp = create_mcp_server()
    mcp.run()
