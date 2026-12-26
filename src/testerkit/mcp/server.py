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
  "list"|"tree")``, ``testerkit_metrics(action="summary"|"pareto"|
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
- ``testerkit_dialogs`` — The operator questions waiting in the project:
  list, get, respond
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
- ``testerkit_measurement_identities`` — Measurement identities seen on each part and station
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

import inspect
from pathlib import Path
from typing import Any, Literal, TypeVar

from fastmcp import FastMCP
from fastmcp.server.middleware import Middleware, MiddlewareContext
from mcp.types import CallToolResult, ToolAnnotations
from pydantic import ValidationError

try:
    from fastmcp.tools.tool import ToolResult
except ImportError:  # FastMCP 4 has it only here; FastMCP 2 has it only in the submodule
    from fastmcp.tools import ToolResult  # type: ignore[attr-defined, no-redef]

from testerkit.api.models import DialogRespondRequest, InlineSequence
from testerkit.api.params import IsoTime, Period, UuidText
from testerkit.config_errors import ConfigError
from testerkit.data._json_numbers import spell_non_finite
from testerkit.data.models import Outcome
from testerkit.data.run_ids import AmbiguousRunIdError
from testerkit.mcp.reads import READ_TOOLS
from testerkit.mcp.tools import (
    definition_problem,
    dialogs_tool,
    discover_tool,
    metrics_tool,
    run_tool,
    runs_tool,
    schema_tool,
    testerkit_tool,
)
from testerkit.models.config_problem import RequestNotValidResponse, is_problem, problem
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
    """A definition file a tool needs that does not load (a ``testerkit.yaml`` that names the
    data folder, say), or an argument it cannot take, is the HTTP routes' 422 problem object,
    whichever tool it is."""

    async def on_call_tool(self, context: MiddlewareContext, call_next: Any) -> Any:
        try:
            return await call_next(context)
        except Exception as error:
            # FastMCP wraps what a tool raised; the definition error is its cause.
            if isinstance(error.__cause__, ConfigError):
                return _ToolError(structured_content=definition_problem(error.__cause__))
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


def _register(mcp: FastMCP, name: str, *, read_only: bool = False) -> None:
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
    annotations = ToolAnnotations(readOnlyHint=True) if read_only else None
    mcp.tool(name=name, annotations=annotations)(tool)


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
- `testerkit_run(station_definition="...", uut_serial_number="...", project=...)` — Starts the
  run and returns `{{run_id, status}}`; poll `testerkit_run_status(run_id=...)`
- `testerkit_dialogs(action="list"|"get"|"respond")` — The operator questions a running run
  waits on: relay each to the user and respond with their answer (`answered_by="agent"` only
  for an answer you chose yourself, accepted only with mock instruments)
- `testerkit_project(action="lookup_enum", id="FRES")` — Resolve datasheet abbreviation
- `testerkit_project(action="enum_reference")` — Full enum abbreviation table
- `testerkit_open(type="part|station|run", id="...")` — Get UI URL
- `testerkit_history(run_id=...)` — The evidence for why a reading failed

## Key Rules

1. **STOP at each step** — Show plan, ask approval, wait for response
2. **Pass project=** to all calls after init
3. **testerkit_schema() before ANY save** — match the schema exactly
4. **Instrument `type`** — use short names (psu, dmm, scope, eload, fgen, smu)
5. **mock_config** in station for default mock values
6. **Create BOTH test files** — .py AND config.yaml
7. **_mock in config.yaml** — Per-test/per-vector mock values
8. **definition** on instruments resolves capabilities from instruments/
9. **Choice format**: ALWAYS use numbered lists (1, 2, 3). NEVER use letter codes.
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
        action: str,
        type: str | None = None,
        id: str | None = None,
        path: str | None = None,
        content: dict[str, Any] | None = None,
        create: bool = True,
        scaffold: bool = True,
        project: str | None = None,
        test_phase: str | None = None,
        sequence: str | None = None,
        template: str | None = None,
        include_incomplete: bool = False,
        version: str | None = None,
        preview: bool = False,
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
          testerkit_project(action="read", path="docs:how-to/execution/sequences")
          (a shipped docs page, as `testerkit docs show` prints it; needs no project)

        - new: Copy a shipped generic instrument definition into instruments/<id>.yaml
          testerkit_project(action="new", type="instrument", id="bench_dmm",
                 template="generic_dmm", project="/path/to/project")

        - validate: Validate a file or folder, as `testerkit validate --json` does; leave path
          out to check the whole project as `testerkit validate --json` with no path does
          testerkit_project(action="validate", path="instruments/bench_dmm.yaml",
                 project="/path/to/project")
          testerkit_project(action="validate", project="/path/to/project")

        - lookup_enum: Resolve datasheet abbreviations to enum values
          testerkit_project(action="lookup_enum", id="FRES") → resistance_4w
          testerkit_project(action="lookup_enum", id="Q") → [quality_factor, charge]

        - enum_reference: Get full abbreviation table as markdown
          testerkit_project(action="enum_reference")

        Args:
            action: One of: init, list, get, save, read, new, validate
            type: Entity type for list/get/save
                (part, station, sequence, fixture, instrument, asset, run, test)
            id: Entity ID for get/save
            path: Path for init/read/validate actions (read also takes docs:<page>); validate
                checks the whole project when path is left out
            content: Content dict for save action
            version: For save over an existing file - the version get returned
            preview: For save - return the diff and write nothing
            create: For init - create directory if missing (default True)
            scaffold: For init - create folder structure (default True)
            project: Project root path (required for list/get/save/read
                - use path from init response)
            test_phase: For list of profile: only profiles of this test phase
            sequence: For list of profile: only profiles of this sequence
            template: For new - the shipped generic definition to copy (e.g. generic_dmm)
            include_incomplete: For get of run - also the steps that are running, waiting or
                never ran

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
    def discover(protocols: list[str] | None = None) -> dict[str, Any] | ToolResult:
        """Scan for connected instruments across all protocols.

        Discovers instruments using the pluggable discovery system
        (VISA, NI, serial, and any registered custom protocols).

        Args:
            protocols: Protocol names to scan (e.g. ["visa", "ni", "serial"]).
                Omit to scan all registered protocols.

        Returns:
            List of discovered resources with addresses, identity, and protocol.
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
        project: str,
        mock_instruments: bool | None = None,
        uut_part_number: str | None = None,
        uut_revision: str | None = None,
        uut_serial_number: str | None = None,
        uut_serial_numbers: dict[str, str] | None = None,
        uut_lot_number: str | None = None,
        station_definition: str | None = None,
        station_serial_number: str | None = None,
        fixture_definition: str | None = None,
        fixture_serial_number: str | None = None,
        site: str | None = None,
        test_path: str | list[str] | None = None,
        keyword: str | None = None,
        sequence: str | None = None,
        no_sequence: bool = False,
        test_profile: str | None = None,
        no_test_profile: bool = False,
        test_phase: str | None = None,
        rehearse: bool = False,
        operator_id: str | None = None,
        auto_confirm: bool = False,
        inputs: dict[str, str] | None = None,
        inline_sequence: InlineSequence | None = None,
        inline_profile: ProfileConfig | None = None,
    ) -> dict[str, Any] | ToolResult:
        """Start a run and return at once with `{run_id, status}`.

        The user approves every call of this tool before it runs. The approval shows the
        run's content, which is these arguments: `test_path` (what runs), `sequence` and
        `test_profile` (the names of the sequence and profile that apply), `inline_sequence` and
        `inline_profile` (a whole sequence or profile given in the call, shown to the user in full)
        and `mock_instruments` (simulated or real hardware). Set them explicitly so the user sees
        what will run.

        Poll `testerkit_run_status` for progress; read results with `testerkit_runs`.
        Arguments are the launch fields the HTTP `POST /api/runs` takes.

        The run's operator questions are visible to this server: poll `testerkit_dialogs`
        while the run is running, relay each question to the user, and respond with their
        answer.

        Args:
            project: Project root path (from testerkit action='init' response)
            uut_part_number: Part number of the unit under test (`--uut-part-number`)
            uut_revision: Part revision (`--uut-revision`)
            uut_serial_number: Unit serial number (`--uut-serial`)
            uut_serial_numbers: Site name to serial number, for a multi-site run (`--uut-serials`)
            uut_lot_number: Lot number (`--uut-lot-number`)
            station_definition: Station id (`--station`)
            station_serial_number: Station serial number (`--station-serial`)
            fixture_definition: Fixture id (`--fixture`)
            fixture_serial_number: Fixture serial number (`--fixture-serial`)
            site: Site index or name (`--site`)
            test_path: pytest target (a directory, file or node id) or a list of them;
                none = no path. With a sequence it narrows the run to the steps whose test
                it names, or to one step (`sequences/<id>.yaml::<step>`);
                `sequences/<id>.yaml` alone runs that whole sequence
            keyword: pytest `-k` expression, passed as one argument
            sequence: Sequence id from `sequences/<id>.yaml` (`--sequence`); none = the
                project's `default_sequence`, also when `test_path` is given
            no_sequence: Run without a sequence (`--no-sequence`), for example to run a
                test the default sequence does not list
            test_profile: Profile name (`--test-profile`)
            no_test_profile: Run without a profile (`--no-test-profile`)
            test_phase: Test phase (`--test-phase`). `development` runs a profile that names
                another phase without that phase's rules (scripts and debugging)
            rehearse: Hold the run to the rules of the phase it names and save it in
                development (`--rehearse`)
            operator_id: Operator (`--operator`)
            mock_instruments: true passes `--mock-instruments` (simulated instruments);
                false passes `--no-mock-instruments` (real hardware); left out sends
                neither and the run decides as `pytest` does (the environment variable,
                then the profile, then `testerkit.yaml`, else off)
            auto_confirm: Answer operator prompts automatically (`--auto-confirm`); refused
                on a run with real instruments (use `mock_instruments=true`)
            inputs: Values for the project's `required_inputs:`, name to value (each is the
                value of that input's `--<name>` flag); a value given is not asked
            inline_sequence: A sequence given in the call (the `sequences/<id>.yaml` schema,
                without an id): its order, steps and `requires:`. Nothing is saved to the project;
                the run records it. Cannot be combined with `sequence` or `no_sequence`, and
                cannot have a call step. The project needs no station, part or fixture files
            inline_profile: A profile given in the call (the `profiles/<name>.yaml` schema).
                Nothing is saved; the run records it. Cannot be combined with `test_profile` or
                `no_test_profile`. Its `auto_confirm` and `mock_instruments` count as a named
                profile's do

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
            "auto_confirm": auto_confirm,
            "inputs": inputs,
            "inline_sequence": inline_sequence,
            "inline_profile": inline_profile,
        }
        return _marked(await run_tool(project, fields))

    # -------------------------------------------------------------------------
    # Tool 4b: testerkit_run_status
    # -------------------------------------------------------------------------

    _register(mcp, "testerkit_run_status", read_only=True)

    # -------------------------------------------------------------------------
    # Tool 4c: testerkit_dialogs
    # -------------------------------------------------------------------------

    @mcp.tool(name="testerkit_dialogs")
    def dialogs(
        action: Literal["list", "get", "respond"],
        dialog_id: UuidText | None = None,
        run_id: UuidText | None = None,
        session_id: UuidText | None = None,
        confirmed: bool = False,
        choice: int | None = None,
        value: str | None = None,
        cancelled: bool = False,
        answered_by: Literal["operator", "agent"] = "operator",
        project: str | None = None,
    ) -> dict[str, Any] | ToolResult:
        """The operator questions waiting in the project: read them, answer them.

        Every run of the project asks here, whoever started it (this server, `testerkit
        serve`, a terminal). A run waits for each question (there is no timeout unless the
        question sets one); the operator UI, `testerkit dialogs` and the run's terminal can
        answer too, and the run takes the first valid answer. This tool never waits.

        Actions:
            list: `{"dialogs": [...]}`, the open questions (`run_id` or `session_id` narrows).
                Each has `id`, `type` (confirm, choice, input), `title`, `message`,
                `step_name`, `choices` (choice), `input_type` (input: text or number),
                `suggestions` (input: the recent values for this prompt, newest first, which
                you can offer the user), `agent_answers_allowed`.
            get: One open question (`dialog_id`).
            respond: Offer an answer (`dialog_id`): `confirmed=true` for a confirm; `choice`
                (the index into `choices`) for a choice; `value` (a string) for an input;
                `cancelled=true` to cancel, which ends the run. The reply `{"status":
                "offered"}` means the offer was made, not taken: list again to see whether
                the question closed.

        Who answers: ask the user and respond with their answer, leaving `answered_by` as
        `operator` (it is recorded as the operator's). Send `answered_by="agent"` only when
        you chose the answer yourself; the run takes it only with mock instruments
        (`agent_answers_allowed`); otherwise the offer is left
        unmatched and the question stays open for the user.

        Args:
            action: list, get or respond
            dialog_id: The question (get, respond)
            run_id: Only this run's questions (list)
            session_id: Only this session's questions (list)
            confirmed: Confirm question: true to continue
            choice: Choice question: index of the selected choice
            value: Input question: the text or number entered
            cancelled: Cancel the question
            answered_by: `operator` (default) or `agent`
            project: Project root path (default: the working directory's project)
        """
        answer = DialogRespondRequest(
            confirmed=confirmed,
            choice=choice,
            value=value,
            cancelled=cancelled,
            answered_by=answered_by,
        )
        result = dialogs_tool(action, dialog_id, run_id, session_id, answer, project)
        return _marked(result)

    # -------------------------------------------------------------------------
    # Tool 5: testerkit_open
    # -------------------------------------------------------------------------

    _register(mcp, "testerkit_open")

    # -------------------------------------------------------------------------
    # Tool 6: testerkit_schema
    # -------------------------------------------------------------------------

    @mcp.tool(name="testerkit_schema")
    def schema(yaml_type: str | None = None) -> dict[str, Any] | ToolResult:
        """Get JSON Schema for a TesterKit YAML file type.

        CALL THIS BEFORE generating any YAML. The schema is the single
        source of truth for field names, types, enums, and structure.

        Args:
            yaml_type: A file type (e.g. instrument, part, station,
                sequence, fixture, asset, project). Omit to list available types.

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

    @mcp.tool(name="testerkit_metrics")
    def query_metrics(
        action: str,
        uut_part_number: str | None = None,
        station_hostname: str | None = None,
        test_phase: str | None = None,
        since: IsoTime | None = None,
        until: IsoTime | None = None,
        period: Period = "day",
        top_n: int = 10,
        min_samples: int = 10,
        project: str | None = None,
        uut_lot_number: str | None = None,
        profile_id: str | None = None,
    ) -> dict[str, Any] | ToolResult:
        """Query manufacturing-test analytics (DuckDB SQL aggregated from parquet rows).

        Fast analytics without loading all data into Python. Supports:
        - summary: FPY, final yield, run counts, duration stats
        - pareto: Top failure modes by count
        - ppk: Process performance (Ppk/Pp) per measurement
        - trend: Yield trend over time
        - retest: Retest rates per serial
        - time_loss: Time lost to failures and errors

        Args:
            action: One of: summary, pareto, ppk, trend, retest, time_loss.
            uut_part_number: Filter by part number.
            station_hostname: Filter by station hostname.
            uut_lot_number: Filter by lot number.
            profile_id: Filter by the test profile the run used.
            test_phase: Test phase. With none, development is hidden only when the other filters
                leave data from another phase; 'all' = no filter.
            since: Start date (ISO 8601 date or UTC timestamp, inclusive). The server
                is UTC-only; date-only values (e.g. ``"2024-01-01"``) are compared
                against UTC dates. Timestamps with explicit offsets are converted to UTC.
            until: End date (ISO 8601 date or UTC timestamp, inclusive). Same UTC rules
                as ``since``.
            period: Time bucket — day, week, or month.
            top_n: Number of top failures for pareto.
            min_samples: Minimum sample count for ppk.
            project: Project root path.
        """
        return _marked(
            metrics_tool(
                action,
                uut_part_number=uut_part_number,
                station_hostname=station_hostname,
                test_phase=test_phase,
                since=since,
                until=until,
                period=period,
                top_n=top_n,
                min_samples=min_samples,
                project=project,
                uut_lot_number=uut_lot_number,
                profile_id=profile_id,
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

    @mcp.tool(name="testerkit_runs")
    def query_runs(
        action: str = "list",
        run_id: str | None = None,
        limit: int = 50,
        project: str | None = None,
        uut_serial_number: str | None = None,
        uut_part_number: str | None = None,
        uut_lot_number: str | None = None,
        station_definition: str | None = None,
        station_hostname: str | None = None,
        test_phase: str | None = None,
        outcome: Outcome | None = None,
    ) -> dict[str, Any] | ToolResult:
        """Query the runs table — denormalized run-level summaries.

        Args:
            action: ``list`` (most recent runs), ``get`` (one run by id), ``refused`` (the
                runs the index could not show, with the reason each was refused) or
                ``try_adding_again`` (re-read every refused run file once and report what
                happened to each; never deletes a file).
            run_id: Required when ``action='get'``: the run's id, or a start of it that
                only one run has.
            limit: Max rows when ``action='list'`` (default 50).
            project: Project root path.
            uut_serial_number: Only runs of this unit. This and the filters below are run
                columns, matched exactly, for ``action='list'``. A blank one counts as not given.
            uut_part_number: Only runs of this part number.
            uut_lot_number: Only runs of this lot.
            station_definition: Only runs on this station file's id.
            station_hostname: Only runs on this computer.
            test_phase: Only runs of this phase.
            outcome: Only runs that ended so: passed, failed, errored, skipped, done,
                terminated or aborted.
        """
        if action not in ("list", "get", "refused", "try_adding_again"):
            return _marked(
                problem(
                    400,
                    f"Unknown action '{action}'. Valid: "
                    "['list', 'get', 'refused', 'try_adding_again']",
                )
            )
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
            )
        )

    # -------------------------------------------------------------------------
    # Tool: testerkit_steps
    # -------------------------------------------------------------------------

    _register(mcp, "testerkit_steps")

    # -------------------------------------------------------------------------
    # Tool: testerkit_history
    # -------------------------------------------------------------------------

    _register(mcp, "testerkit_history", read_only=True)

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
