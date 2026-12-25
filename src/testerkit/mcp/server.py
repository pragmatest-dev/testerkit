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
- ``testerkit_diagnose`` — Why a reading failed: history, possible causes, next check
- Prompt ``datasheet-to-test`` — Full workflow guide

Tool names are part of agent prompts and therefore part of the
public contract. Renames after 0.1.0 require a deprecated-alias
window. Pick names deliberately the first time.
"""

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
from testerkit.mcp.tools import (
    channels_tool,
    definition_problem,
    diagnose_tool,
    dialogs_tool,
    discover_tool,
    events_tool,
    files_tool,
    input_set_cells_tool,
    input_set_days_tool,
    input_set_values_tool,
    input_sets_tool,
    match_tool,
    measurement_identities_tool,
    metrics_tool,
    open_tool,
    run_status_tool,
    run_tool,
    runs_tool,
    schema_tool,
    sessions_tool,
    station_day_label_tool,
    steps_tool,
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
- `testerkit_diagnose(run_id=...)` — Why a reading failed, and the next check to offer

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

        - validate: Validate a file or folder, as `testerkit validate --json` does
          testerkit_project(action="validate", path="instruments/bench_dmm.yaml",
                 project="/path/to/project")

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
            path: Path for init/read/validate actions (read also takes docs:<page>)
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

    @mcp.tool(name="testerkit_match")
    def match(
        part_definition: str | None = None,
        station_definition: str | None = None,
        fixture_definition: str | None = None,
        requirements: list[dict[str, Any]] | None = None,
        project: str | None = None,
    ) -> dict[str, Any] | ToolResult:
        """Check compatibility between parts, stations, and fixtures.

        Usage patterns:
        - match(requirements=[...], project="...") → Recommend catalog instruments
        - match(part_definition="...") → every station, grouped compatible / partial /
          incompatible, each with its missing capabilities, band gaps and unchecked points
          (the `GET /api/match` body)
        - match(part_definition="...", station_definition="...") → that station's row plus
          `compatible` and `matches` (the `GET /api/match` body)
        - match(fixture_definition="...", project="...") → Find stations with required
          instruments

        Requirements format (for catalog recommendations):
        ```python
        testerkit_match(requirements=[
            {"function": "dc_voltage", "direction": "input", "high": 50, "unit": "V"},
            {"function": "dc_voltage", "direction": "output", "high": 12, "unit": "V"},
            {"function": "dc_voltage", "direction": "input", "high": 50, "unit": "V",
             "accuracy": {"pct_reading": 0.01, "pct_range": 0.005}},
            {"function": "ac_voltage", "direction": "input", "high": 10, "unit": "V",
             "conditions": {"frequency": {"low": 1000, "high": 100000, "unit": "Hz"}}},
            {"function": "dc_voltage", "direction": "input",
             "resolution": {"digits": 6.5}},
        ], project=".")
        ```

        Args:
            part_definition: part id to check compatibility for
            station_definition: Station ID for detailed check (requires part_definition)
            fixture_definition: Fixture ID to find compatible stations
            requirements: Ad-hoc capability requirements for catalog instrument
                recommendations. Each dict: function (required), direction (required),
                low, high, unit (optional), accuracy (optional dict with
                pct_reading/pct_range/absolute), resolution (optional dict with
                digits/bits/value/unit), conditions (optional dict of condition
                dicts with low/high/unit).
            project: Project root path (required for fixture/requirements matching)

        Returns:
            Compatibility results with requirements and matches.
        """
        return _marked(
            match_tool(
                part_definition, station_definition, fixture_definition, requirements, project
            )
        )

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

    @mcp.tool(name="testerkit_run_status", annotations=ToolAnnotations(readOnlyHint=True))
    def run_status(run_id: str, project: str | None = None) -> dict[str, Any] | ToolResult:
        """Status of any run in the project, however it was started (this server, `testerkit
        serve`, a terminal, CI), read from the event log: `status` (pending, running or ended,
        derived from the rest), `outcome` (passed, failed, skipped, errored, terminated,
        aborted or done; empty while the run is going), `message` (why a run that could not
        finish ended), `started_at`, `ended_at`, `progress_pct`, `current_step`,
        `sequence_id` (the sequence the run follows, also when a profile or the project's
        `default_sequence` chose it; empty for a plain run). A run whose
        unit failed is ended with outcome `failed`; a run that could not finish is ended
        with outcome `errored`; a run whose process died is ended with outcome `aborted`.

        Args:
            run_id: The run's id (`testerkit_run` returns one for the runs it starts)
            project: Project root path (default: the working directory's project)
        """
        return _marked(run_status_tool(run_id, project))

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

    @mcp.tool(name="testerkit_open")
    def open_ui(
        type: str, id: str, base_url: str = "http://localhost:8000"
    ) -> dict[str, Any] | ToolResult:
        """Get URL to view an entity in the browser UI.

        Use this when detailed viewing or visual editing is needed.

        Args:
            type: Entity type (part, station, run, fixture)
            id: Entity ID
            base_url: UI server URL (default: http://localhost:8000)

        Returns:
            URL to open in browser.
        """
        return _marked(open_tool(type, id, base_url))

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

    @mcp.tool(name="testerkit_events")
    def query_events(
        session_id: UuidText | None = None,
        event_type: str | None = None,
        role: str | None = None,
        since: IsoTime | None = None,
        limit: int = 100,
        project: str | None = None,
    ) -> dict[str, Any] | ToolResult:
        """Query events from the event store.

        Args:
            session_id: Filter by session UUID.
            event_type: Filter by event type (e.g. "channel.started", "session.started").
            role: Filter by instrument role.
            since: ISO timestamp (UTC). Bare values without a timezone offset are
                treated as UTC. Values with an explicit offset are converted to UTC.
                Only events after this time are returned.
            limit: Max events to return (default 100).
            project: Project root path.
        """
        return _marked(events_tool(session_id, event_type, role, since, limit, project))

    # -------------------------------------------------------------------------
    # Tool 8: testerkit_sessions
    # -------------------------------------------------------------------------

    @mcp.tool(name="testerkit_sessions")
    def list_sessions(project: str | None = None) -> dict[str, Any] | ToolResult:
        """List known sessions with metadata.

        Returns SessionStarted events for the 100 most recent sessions.

        Args:
            project: Project root path.
        """
        return _marked(sessions_tool(project))

    # -------------------------------------------------------------------------
    # Tool 9: testerkit_channels
    # -------------------------------------------------------------------------

    @mcp.tool(name="testerkit_channels")
    def query_channels(
        channel_id: str,
        session_id: str | None = None,
        last_n: int | None = None,
        max_points: int | None = None,
        project: str | None = None,
        instrument_role: str | None = None,
        instrument_channel: str | None = None,
        uut_pin: str | None = None,
        site: str | None = None,
        kind: str | None = None,
    ) -> dict[str, Any] | ToolResult:
        """Query channel data from the streaming channel store.

        Args:
            channel_id: Channel to query (e.g. "scope.ch1_waveform").
            session_id: Filter to a specific session.
            last_n: Return only the last N rows.
            max_points: Downsample to at most this many rows (M4).
            project: Project root path.
            instrument_role: Only the stream read by this instrument role.
            instrument_channel: Only the stream read on this instrument channel.
            uut_pin: Only the stream wired to this UUT pin; "" for streams with no pin.
            site: Only the stream written by this site of a multi-site launch; "" for
                streams outside one.
            kind: Only the samples of one kind: "number", "bool", "text", "array" or
                "record".
        """
        return _marked(
            channels_tool(
                channel_id,
                session_id,
                last_n,
                max_points,
                project,
                instrument_role,
                instrument_channel,
                uut_pin,
                site,
                kind,
            )
        )

    # -------------------------------------------------------------------------
    # Tool: testerkit_files
    # -------------------------------------------------------------------------

    @mcp.tool(name="testerkit_files")
    def query_files(
        uri: str | None = None,
        session_id: str | None = None,
        run_id: str | None = None,
        limit: int = 50,
        project: str | None = None,
    ) -> dict[str, Any] | ToolResult:
        """List FileStore artifacts (blobs, waveforms, streaming captures).

        Returns catalog rows newest-first — each carrying its ``file://``
        URI, name, format, session_id, run_id, and created_at. Fetch an
        artifact's bytes separately via its URI (HTTP ``GET /files?uri=``).

        Args:
            uri: Return the single artifact with this ``file://`` URI.
            session_id: Filter to artifacts written by this session.
            run_id: Filter to artifacts produced by this run.
            limit: Maximum rows to return (newest first).
            project: Project root path.
        """
        return _marked(files_tool(uri, session_id, run_id, limit, project))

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

    @mcp.tool(name="testerkit_input_set_cells")
    def query_input_set_cells(
        step_path: str,
        measurement_name: str,
        since: str,
        until: str | None = None,
        characteristic: str | None = None,
        uut_pin: str | None = None,
        uut_part_number: str | None = None,
        station_hostname: str | None = None,
        test_phase: list[str] | None = None,
        sequence_id: str | None = None,
        input_set_codes: list[str] | None = None,
        include_retried: bool = False,
        project: str | None = None,
    ) -> dict[str, Any] | ToolResult:
        """Cells of one measurement over a window of station days (each station's local
        calendar date; ``since`` and ``until`` are those dates, passed through unconverted).

        A cell is the measurements sharing one input set, scope (part, station, phase,
        sequence), outcome, attempt and limit set; it carries its ``input_set_code`` and
        statistics (n, mean, m2, min, max). No default phase filter. ``characteristic`` and
        ``uut_pin`` match exactly: leave them out to match measurements that have none.

        Args:
            step_path: Step path of the measurement.
            measurement_name: Measurement name.
            since: First station day of the window (``YYYY-MM-DD``).
            until: Last station day of the window (default: no upper bound).
            characteristic: Characteristic of the measurement.
            uut_pin: UUT pin of the measurement.
            uut_part_number: Narrow to one part number.
            station_hostname: Narrow to one station hostname.
            test_phase: Narrow to these test phases, a list (an empty list or none means
                every phase).
            sequence_id: Narrow to one sequence.
            input_set_codes: Keep only these input sets (their ``input_set_code``, from
                ``testerkit_input_sets``).
            include_retried: Also return retried (superseded) attempts.
            project: Project root path.
        """
        return _marked(
            input_set_cells_tool(
                step_path=step_path,
                measurement_name=measurement_name,
                since=since,
                until=until,
                characteristic=characteristic,
                uut_pin=uut_pin,
                uut_part_number=uut_part_number,
                station_hostname=station_hostname,
                test_phase=test_phase,
                sequence_id=sequence_id,
                input_set_codes=input_set_codes,
                include_retried=include_retried,
                project=project,
            )
        )

    @mcp.tool(name="testerkit_input_set_days")
    def query_input_set_days(
        step_path: str,
        measurement_name: str,
        since: str,
        until: str | None = None,
        characteristic: str | None = None,
        uut_pin: str | None = None,
        uut_part_number: str | None = None,
        station_hostname: str | None = None,
        test_phase: list[str] | None = None,
        sequence_id: str | None = None,
        input_set_codes: list[str] | None = None,
        include_retried: bool = False,
        project: str | None = None,
    ) -> dict[str, Any] | ToolResult:
        """The cells of ``testerkit_input_set_cells`` one station day at a time, oldest first.

        The same arguments and filters (no default phase filter); a cell's trend is its rows
        across the days. ``input_set_codes`` is required: name one to ten input sets (the
        trend limit). A window with more day rows than the cell limit is refused.
        ``characteristic`` and ``uut_pin`` match exactly: leave them out to match
        measurements that have none.

        Args:
            step_path: Step path of the measurement.
            measurement_name: Measurement name.
            since: First station day of the window (``YYYY-MM-DD``).
            until: Last station day of the window (default: no upper bound).
            characteristic: Characteristic of the measurement.
            uut_pin: UUT pin of the measurement.
            uut_part_number: Narrow to one part number.
            station_hostname: Narrow to one station hostname.
            test_phase: Narrow to these test phases, a list (an empty list or none means
                every phase).
            sequence_id: Narrow to one sequence.
            input_set_codes: Keep only these input sets (their ``input_set_code``, from
                ``testerkit_input_sets``).
            include_retried: Also return retried (superseded) attempts.
            project: Project root path.
        """
        return _marked(
            input_set_days_tool(
                step_path=step_path,
                measurement_name=measurement_name,
                since=since,
                until=until,
                characteristic=characteristic,
                uut_pin=uut_pin,
                uut_part_number=uut_part_number,
                station_hostname=station_hostname,
                test_phase=test_phase,
                sequence_id=sequence_id,
                input_set_codes=input_set_codes,
                include_retried=include_retried,
                project=project,
            )
        )

    @mcp.tool(name="testerkit_input_sets")
    def query_input_sets(
        step_path: str,
        measurement_name: str,
        characteristic: str | None = None,
        uut_pin: str | None = None,
        project: str | None = None,
    ) -> dict[str, Any] | ToolResult:
        """The input sets seen on one measurement.

        Each row is an ``input_set_code`` (as a cell of ``testerkit_input_set_cells``
        carries it) and its full canonical set, a JSON list of input entries (name, pin,
        typed value, unit). ``characteristic`` and ``uut_pin`` match exactly: leave them
        out to match measurements that have none.

        Args:
            step_path: Step path of the measurement.
            measurement_name: Measurement name.
            characteristic: Characteristic of the measurement.
            uut_pin: UUT pin of the measurement.
            project: Project root path.
        """
        return _marked(
            input_sets_tool(
                step_path=step_path,
                measurement_name=measurement_name,
                characteristic=characteristic,
                uut_pin=uut_pin,
                project=project,
            )
        )

    @mcp.tool(name="testerkit_measurement_identities")
    def query_measurement_identities(
        uut_part_number: str | None = None,
        station_hostname: str | None = None,
        project: str | None = None,
    ) -> dict[str, Any] | ToolResult:
        """The measurement identities (step, name, characteristic ID, pin) seen on each part
        and station, narrowed to ``uut_part_number`` and ``station_hostname`` when given.

        Args:
            uut_part_number: Narrow to one part number.
            station_hostname: Narrow to one station hostname.
            project: Project root path.
        """
        return _marked(
            measurement_identities_tool(
                uut_part_number=uut_part_number, station_hostname=station_hostname, project=project
            )
        )

    @mcp.tool(name="testerkit_station_day_label")
    def query_station_day_label(
        uut_part_number: str | list[str] | None = None,
        station_hostname: str | list[str] | None = None,
        since: IsoTime | None = None,
        until: IsoTime | None = None,
        project: str | None = None,
    ) -> dict[str, Any] | ToolResult:
        """The label for the station days of the runs of ``uut_part_number`` and
        ``station_hostname``.

        Summary days are each station's local calendar date. The label names the zone of the
        stations in view: ``Day (station time, America/Los_Angeles)`` for one zone name,
        ``Day (station time, UTC−07:00)`` for one offset and no name, ``Day (station time)``
        for offsets that differ across a DST change, ``Day (each station's local time)`` for
        several zones, and ``UTC day`` when none of the runs recorded an offset. When only some
        runs recorded one, ``; older runs in UTC`` ends the parenthesis. Only runs whose
        station day is in ``since`` .. ``until`` count. A malformed ``since`` or ``until``
        returns a 422 problem object.

        Args:
            uut_part_number: Narrow to one part number or a list of them (an empty list or
                none means every part).
            station_hostname: Narrow to one station hostname or a list of them (an empty list or
                none means every station).
            since: First station day, ``YYYY-MM-DD`` (inclusive).
            until: Last station day, ``YYYY-MM-DD`` (inclusive).
            project: Project root path.
        """
        return _marked(
            station_day_label_tool(
                uut_part_number=uut_part_number,
                station_hostname=station_hostname,
                since=since,
                until=until,
                project=project,
            )
        )

    @mcp.tool(name="testerkit_input_set_values")
    def query_input_set_values(
        step_path: str,
        measurement_name: str,
        since: str,
        input_set_code: str,
        until: str | None = None,
        day: str | None = None,
        characteristic: str | None = None,
        uut_pin: str | None = None,
        uut_part_number: str | None = None,
        station_hostname: str | None = None,
        test_phase: list[str] | None = None,
        sequence_id: str | None = None,
        include_retried: bool = False,
        include: list[dict[str, str]] | None = None,
        outcome: str | None = None,
        limit_low: float | None = None,
        limit_high: float | None = None,
        limit_comparator: str | None = None,
        cell: dict[str, Any] | None = None,
        project: str | None = None,
    ) -> dict[str, Any] | ToolResult:
        """Raw measurement rows of one cell, from a ``testerkit_input_set_cells`` row.

        Pass the whole cell row as ``cell`` to get exactly that cell's rows (part, station,
        phase, outcome, attempt and limit set all matched exactly, null included). Or, for a
        hand-written query, pass the separate filters (``outcome``, the limit set, ...); each
        row says whether it is the ``final`` or a ``retried`` attempt. No default phase
        filter. ``characteristic`` and ``uut_pin`` match exactly: leave them out to match
        measurements that have none.

        Args:
            step_path: Step path of the measurement.
            measurement_name: Measurement name.
            since: First station day of the window (``YYYY-MM-DD``).
            input_set_code: The input set's code, from ``testerkit_input_set_cells``.
            until: Last station day of the window (default: no upper bound).
            day: Narrow to one station day of the window (``YYYY-MM-DD``).
            characteristic: Characteristic of the measurement.
            uut_pin: UUT pin of the measurement.
            uut_part_number: Narrow to one part number.
            station_hostname: Narrow to one station hostname.
            test_phase: Narrow to these test phases, a list (an empty list or none means
                every phase).
            sequence_id: Narrow to one sequence.
            include_retried: Also return retried (superseded) attempts.
            include: Input / output fields to read back per row, as ``{"role": "output" |
                "input", "name": ...}`` objects; values land in each row's ``outputs`` /
                ``inputs``.
            outcome: Narrow to this measurement outcome (the cell's).
            limit_low: The cell's lower limit. Give the cell's non-null limit values (any of
                ``limit_low`` / ``limit_high`` / ``limit_comparator``) to match its limit set
                exactly; one left out matches null.
            limit_high: The cell's upper limit (see ``limit_low``).
            limit_comparator: The cell's limit comparator (see ``limit_low``).
            cell: One row of ``testerkit_input_set_cells`` exactly as returned. Replaces
                ``uut_part_number``, ``station_hostname``, ``test_phase``,
                ``sequence_id``, ``include_retried``, ``outcome`` and the limit fields, which must
                then be left out; its identity fields must equal this call's ``step_path``,
                ``measurement_name``, ``characteristic``, ``uut_pin`` and
                ``input_set_code``.
            project: Project root path.
        """
        return _marked(
            input_set_values_tool(
                step_path=step_path,
                measurement_name=measurement_name,
                since=since,
                input_set_code=input_set_code,
                until=until,
                day=day,
                characteristic=characteristic,
                uut_pin=uut_pin,
                uut_part_number=uut_part_number,
                station_hostname=station_hostname,
                test_phase=test_phase,
                sequence_id=sequence_id,
                include_retried=include_retried,
                include=include,
                outcome=outcome,
                limit_low=limit_low,
                limit_high=limit_high,
                limit_comparator=limit_comparator,
                cell=cell,
                project=project,
            )
        )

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

    @mcp.tool(name="testerkit_steps")
    def query_steps(
        run_id: str,
        action: str = "list",
        project: str | None = None,
        include_incomplete: bool = False,
    ) -> dict[str, Any] | ToolResult:
        """Query the steps table for one run.

        Args:
            run_id: The run's id, or a start of it that only one run has.
            action: ``list`` for flat ordered rows; ``tree`` for the
                ``step_path``-derived hierarchy.
            project: Project root path.
            include_incomplete: Also return the steps that are running, waiting or never ran.
                One with no ``started_at`` and no outcome is waiting, or never ran once the
                run has ended. One that has started and not ended is running, until the run
                has ended.
        """
        if action not in ("list", "tree"):
            return _marked(problem(400, f"Unknown action '{action}'. Valid: ['list', 'tree']"))
        return _marked(steps_tool(run_id, action, project, include_incomplete))  # type: ignore[arg-type]

    # -------------------------------------------------------------------------
    # Tool: testerkit_diagnose
    # -------------------------------------------------------------------------

    @mcp.tool(name="testerkit_diagnose", annotations=ToolAnnotations(readOnlyHint=True))
    def diagnose(
        run_id: str,
        measurement_name: str | None = None,
        project: str | None = None,
    ) -> dict[str, Any] | ToolResult:
        """The evidence for why a reading failed. Start here for a limit failure. It names no
        cause: look for the variable that goes with the bad readings yourself.

        ``table`` is CSV, one line per reading of this measurement at these conditions, with
        every recorded variable that changed. Read it for drift, one bad unit, combinations and
        faults that come and go, which ``patterns`` (one variable at a time, with how often
        chance looks as strong) does not find. ``overview`` is every check of every run side by
        side, to see whether the unit is odd in one check or many, so you need no query of your
        own. ``always_together`` lists variables the data
        cannot tell apart; ``never_recorded`` what to ask the user, along with repairs,
        reseating and room temperature. Say "suspected" until a test confirms it. Offer the one
        test that would, and run it only with the user's approval.

        Args:
            run_id: The run's id, or a start of it that only one run has.
            measurement_name: Look at this measurement at every condition, passed or failed.
                Left out, every failed reading of the run.
            project: Project root path.
        """
        return _marked(diagnose_tool(run_id, measurement_name, project))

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
