"""FastAPI + NiceGUI application."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Coroutine, Iterator
from http import HTTPStatus
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.openapi.utils import get_openapi
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    Response,
    StreamingResponse,
)
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from testerkit import __version__ as _testerkit_version_str
from testerkit.analysis.history import RunHistory, load_history
from testerkit.analysis.measurements_query import IncludeFieldTypeError
from testerkit.api._mime import sniff_mime
from testerkit.api.config_lists import (
    asset_row,
    list_assets_response,
    list_fixtures_response,
    list_instruments_response,
    list_parts_response,
    list_profiles_response,
    list_sequences_response,
    list_stations_response,
    profile_detail,
)
from testerkit.api.models import (
    LaunchRequest,
    NewRequest,
    RunStatus,
    SaveRequest,
)
from testerkit.api.params import (
    ROLE_IS_INSTRUMENT_ROLE,
    SITE_IS_SITE_INDEX,
    BaseUrl,
    ChannelId,
    ChannelInstrumentChannel,
    ChannelKind,
    ChannelPin,
    ChannelRole,
    ChannelSession,
    ChannelSiteIndex,
    ChannelWriter,
    DaySince,
    DayUntil,
    EventRole,
    EventsCursor,
    EventSession,
    EventSince,
    EventType,
    EventUntil,
    FileRun,
    FilesCursor,
    FileSession,
    FileUri,
    FileUriFilter,
    GitRemoteFilter,
    HistoryMeasurement,
    HostnameFilter,
    IdentityDefinition,
    IdentityHostname,
    IdentityPart,
    IncludeIncomplete,
    InstrumentRoleFilter,
    InstrumentSerialFilter,
    IsoTime,
    LastN,
    Limit,
    LotFilter,
    MaxPoints,
    MetricsPeriod,
    MetricsPhase,
    MetricsSince,
    MetricsUntil,
    MinSamples,
    OpenId,
    OpenType,
    OutcomeFilter,
    PartFilter,
    PhaseFilter,
    ProfileFilter,
    ProjectNameFilter,
    ReadingsOfUnit,
    RunId,
    RunsCursor,
    SaveableTypeText,
    SchemaTypeText,
    SequenceFilter,
    SerialFilter,
    ServedProject,
    SessionsCursor,
    StationFilter,
    TopN,
    UuidText,
)
from testerkit.api.prompts.routes import prompt_router
from testerkit.api.responses import (
    ActiveRunsResponse,
    AssetRow,
    AssetsResponse,
    ChannelDataResponse,
    ChannelsListResponse,
    ChannelsRecentResponse,
    ChannelStreamsResponse,
    DiscoverResponse,
    EnumLookupResponse,
    EnumReferenceResponse,
    EventsResponse,
    FilesCatalogResponse,
    FixtureResponse,
    FixturesListResponse,
    InputSetCellsBatchResponse,
    InputSetCellsResponse,
    InputSetDaysResponse,
    InputSetsResponse,
    InputSetValuesResponse,
    InstrumentResponse,
    InstrumentsListResponse,
    InstrumentTypesResponse,
    MeasurementIdentitiesResponse,
    MeasurementsListResponse,
    MetricsResponse,
    NewEntityResponse,
    OpenEntityResponse,
    PartRequirementsResponse,
    PartResponse,
    PartsListResponse,
    ProfileDetail,
    ProfilesListResponse,
    ReadDirectoryResponse,
    ReadFileResponse,
    ReadTemplateResponse,
    RunLaunchResponse,
    RunsListResponse,
    SaveResponse,
    SequenceResponse,
    SequencesListResponse,
    SessionDetailResponse,
    SessionsResponse,
    StationCapabilitiesResponse,
    StationDayLabelResponse,
    StationResponse,
    StationsListResponse,
    StepsListResponse,
    StepsTreeResponse,
    ValidateResponse,
    YamlSchemaResponse,
    definition_response,
    with_id,
)
from testerkit.api.run_status import status_of_run
from testerkit.api.runner import ServerStopping, get_runner, served_project_root
from testerkit.api.schemas import (
    CapabilitySummary,
    RequirementSummary,
    RunView,
    load_run_steps,
    load_run_view,
)
from testerkit.config_errors import ConfigError
from testerkit.data._json_numbers import spell_non_finite
from testerkit.data.backends.parquet import ParquetBackend, is_file_reference, load_ref
from testerkit.data.data_dir import (
    channels_folder,
    events_folder,
    files_folder,
    project_data_dir,
    resolve_data_dir,
    runs_folder,
)
from testerkit.data.index_wait import SERVER, IndexNotReadyError, using
from testerkit.data.models import Waveform
from testerkit.data.page_cursor import CursorError
from testerkit.data.pictures import content_response, is_content_key
from testerkit.data.read_models import (
    InputSetCell,
    InputSetCellsBatchRequest,
    InputSetCellsRequest,
    InputSetValuesRequest,
    MeasurementIdentity,
    batch_limit,
    batch_limit_refusal,
    cell_limit,
    cells_limit_refusal,
    trend_codes_refusal,
    trend_limit,
)
from testerkit.data.ref import LinkNotice
from testerkit.data.refused_runs import (
    RecoverResult,
    RefusedRunsReport,
    recover_refused_runs,
    refused_runs_report,
)
from testerkit.data.run_ids import AmbiguousRunIdError
from testerkit.matching.service import MatchAllResponse, MatchSingleResponse
from testerkit.models.config_problem import (
    DefinitionProblemResponse,
    IndexNotReadyResponse,
    RequestNotValidResponse,
    is_problem,
    problem,
)
from testerkit.renamed import ROUTES
from testerkit.store import definition_snapshot
from testerkit.store import get_asset as store_get_asset

# Chunk size for streaming a file artifact body out of the blob backend —
# big enough to amortize per-read overhead, small enough to bound memory.
_FILE_STREAM_CHUNK = 1 << 20  # 1 MiB


def warm_data_daemons() -> None:
    """Eagerly acquire the data daemons and bridge live channel data into the UI.

    Both ``testerkit serve`` (via :func:`create_app`) and ``testerkit serve
    --reload`` (via ``testerkit.ui._asgi``) call this once at startup so the
    two entrypoints establish an identical set of daemon refs and the
    same cross-process channels bridge. Historically only the
    ``--reload`` path did this (``_hold_serve_level_daemon_refs`` in
    ``_asgi.py``); the default ``testerkit serve`` path went through
    ``create_app()`` alone and never bridged the channels daemon's
    Flight stream into NiceGUI's ``ui_channel_data`` signals, so
    cross-process channel samples (e.g. a producer subprocess streaming
    to a station's channels) never reached the channel-detail page
    (#59-3).

    Acquiring here at module-load time (rather than lazily on first
    query) spawns all four daemons (runs, events, channels, files)
    eagerly and registers an ``atexit`` + SIGTERM handler that releases
    them on shutdown. While ``serve`` is alive, refs stay > 0, so
    per-page idle-shutdown never fires for the duration of the UI
    session — a first visit to any page feels the same as any other.

    Idempotent: ``bind_flight_location`` no-ops on a location it has
    already bound, and each daemon's ``acquire()`` is itself
    ref-counted. Safe to call more than once (e.g. if both entrypoints
    end up calling it, or from tests).
    """
    import logging

    from testerkit.data import runs_duckdb_manager as _runs_mgr
    from testerkit.data.channels import flight_manager as _channels_mgr
    from testerkit.data.event_store import EventStore
    from testerkit.data.files import catalog_manager as _files_mgr

    logger = logging.getLogger("testerkit.api.app")

    results = Path(resolve_data_dir())
    runs_dir = runs_folder(results)
    events_dir = events_folder(results)
    channels_dir = channels_folder(results)
    files_dir = files_folder(results)
    runs_dir.mkdir(parents=True, exist_ok=True)
    events_dir.mkdir(parents=True, exist_ok=True)
    channels_dir.mkdir(parents=True, exist_ok=True)
    files_dir.mkdir(parents=True, exist_ok=True)

    try:
        _runs_mgr.acquire(runs_dir)
    except Exception:  # noqa: BLE001 — best-effort eager acquire
        logger.exception("runs service eager acquire failed")
    try:
        # Warm the events daemon through the EventStore seam (not the raw
        # duckdb_manager): get_shared() spawns the daemon AND caches the
        # thread-flat shared instance the API's read paths reuse.
        EventStore.get_shared(results)
    except Exception:  # noqa: BLE001
        logger.exception("events service eager acquire failed")
    channels_location: str | None = None
    try:
        channels_location = _channels_mgr.acquire(channels_dir)
    except Exception:  # noqa: BLE001
        logger.exception("channels service eager acquire failed")
    try:
        _files_mgr.acquire(files_dir)
    except Exception:  # noqa: BLE001
        logger.exception("files catalog service eager acquire failed")

    # Bridge the channels daemon's Flight server into NiceGUI Event
    # signals so live-channel pages (channel detail chart, /live
    # channel-values panel) receive samples push-style. Without this
    # the per-channel ``ui_channel_data(ch_id)`` signal never fires
    # from cross-process activity.
    if channels_location:
        try:
            from testerkit.ui.shared.event_binding import bind_flight_location

            bind_flight_location(channels_location)
        except Exception:  # noqa: BLE001
            logger.exception("channels Flight bridge failed")


def _serialize_ref(result: object) -> Response | dict:
    """:func:`_ref_payload` with NaN and infinity as their words (Y243)."""
    answer = _ref_payload(result)
    return answer if isinstance(answer, Response) else spell_non_finite(answer)


def _ref_payload(result: object) -> Response | dict:
    """Pick a wire format for a materialized ``load_ref`` return value.

    Browser-renderable bytes pass through with a magic-byte-sniffed
    ``Content-Type``; typed values (``Waveform``, Pydantic, ``dict``,
    ``ndarray``, ``pa.Table``) come back as JSON. Anything else is a
    415 — we have nothing useful to give the client.
    """
    if isinstance(result, bytes):
        return Response(content=result, media_type=sniff_mime(result[:64]))
    if isinstance(result, LinkNotice):
        # A notice, not data: marked so a client never reads it as the sample.
        return {"kind": "link_notice", **result.model_dump()}
    if isinstance(result, Waveform):
        return result.model_dump()
    if isinstance(result, BaseModel):
        return result.model_dump()
    if isinstance(result, dict):
        return result

    type_name = type(result).__name__
    if type_name == "ndarray":  # numpy import is heavy; duck-type instead
        return {
            "shape": list(getattr(result, "shape", ())),
            "dtype": str(getattr(result, "dtype", "")),
            "data": result.tolist(),  # type: ignore[attr-defined]
        }
    if type_name == "Table":  # pyarrow.Table — same reasoning
        return {"data": result.to_pylist()}  # type: ignore[attr-defined]

    raise HTTPException(
        status_code=415,
        detail=f"Cannot serialize ref payload of type {type_name!r}",
    )


class _DefinitionAwareRoute(APIRoute):
    """Answers an error with an RFC 9457 ``application/problem+json`` body.

    A definition file that did not load is 422; an ``HTTPException`` keeps its status.
    """

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def guarded(request: Request) -> Response:
            try:
                # Copied into the thread that a route runs on.
                with using(SERVER):
                    return await handler(request)
            except IndexNotReadyError as exc:
                body = IndexNotReadyResponse.from_error(exc)
                return JSONResponse(
                    body.body(),
                    status_code=body.status,
                    media_type="application/problem+json",
                    headers={"Retry-After": str(int(SERVER.limit_seconds or 0))},
                )
            except ConfigError as exc:
                body = DefinitionProblemResponse.from_error(exc)
                return JSONResponse(
                    body.body(),
                    status_code=body.status,
                    media_type="application/problem+json",
                )
            except CursorError as exc:
                return _request_not_valid_response(
                    RequestNotValidResponse.from_errors([], parameter_errors=[("cursor", str(exc))])
                )
            except AmbiguousRunIdError as exc:
                return _request_not_valid_response(
                    RequestNotValidResponse.from_errors([], parameter_errors=[("run_id", str(exc))])
                )
            except HTTPException as exc:
                return JSONResponse(
                    problem(exc.status_code, str(exc.detail)),
                    status_code=exc.status_code,
                    media_type="application/problem+json",
                    headers=exc.headers,
                )

        return guarded


def _tool_reply(result: Any) -> Any:
    """A tool's result; a problem object (Y144) is sent with its own status."""
    if is_problem(result):
        return JSONResponse(
            result, status_code=result["status"], media_type="application/problem+json"
        )
    return result


def _served_project(project: str | None) -> str:
    """The project folder an HTTP request works on: always the one this server serves.

    A caller may name it or leave it out. Naming another folder is refused: a server reads and
    writes one project, and a caller must not choose what else on the machine it reaches.
    """
    root = served_project_root()
    if project and Path(project).expanduser().resolve() != root.resolve():
        raise HTTPException(
            status_code=422,
            detail=(
                "this server works only on the project it was started in: leave `project` out, "
                "or run `testerkit serve` in the other project"
            ),
        )
    return str(root)


API_PREFIX = "/api"
"""The URL prefix of every JSON API route; the problem-object handlers apply under it only."""


def _refusal_response(body: dict[str, Any] | None) -> JSONResponse | None:
    """A chart-limit refusal (a 422 problem object), or none when the request is within it."""
    if body is None:
        return None
    return JSONResponse(body, status_code=422, media_type="application/problem+json")


def _request_not_valid_response(body: RequestNotValidResponse) -> JSONResponse:
    return JSONResponse(
        body.model_dump(mode="json"), status_code=422, media_type="application/problem+json"
    )


async def request_not_valid(request: Request, exc: RequestValidationError) -> JSONResponse:
    """A malformed request is a 422 ``request-not-valid`` problem object (Y218 (27))."""
    return _request_not_valid_response(RequestNotValidResponse.from_validation_errors(exc.errors()))


def _problem_response(status: int, detail: str, headers: Any = None) -> JSONResponse:
    return JSONResponse(
        problem(status, detail),
        status_code=status,
        media_type="application/problem+json",
        headers=headers,
    )


def _is_api_path(request: Request) -> bool:
    path = request.url.path
    return path == API_PREFIX or path.startswith(f"{API_PREFIX}/")


async def _call_handler(handler: Callable[..., Any], request: Request, exc: Exception) -> Any:
    result = handler(request, exc)
    return await result if inspect.isawaitable(result) else result


def _http_error_handler(previous: Callable[..., Any] | None) -> Callable[..., Any]:
    """The HTTP-error handler: a problem object on API routes, *previous* elsewhere."""

    async def http_error(request: Request, exc: StarletteHTTPException) -> Response:
        if _is_api_path(request):
            return _problem_response(exc.status_code, str(exc.detail), exc.headers)
        if previous is not None:
            return await _call_handler(previous, request, exc)
        return await http_exception_handler(request, exc)

    return http_error


def _server_error_handler(previous: Callable[..., Any] | None) -> Callable[..., Any]:
    """The unhandled-exception handler: a 500 problem object (no traceback) on API routes."""

    async def server_error(request: Request, exc: Exception) -> Response:
        if _is_api_path(request):
            return _problem_response(500, HTTPStatus(500).phrase)
        if previous is not None:
            return await _call_handler(previous, request, exc)
        raise exc

    return server_error


def register_problem_handlers(app: Any) -> None:
    """Make *app* answer every HTTP error on an API route with the problem object (Y144).

    Only routes under ``/api`` are touched (Y218 (58)(3)): any other path goes to the
    handler registered before this one, so the operator UI keeps NiceGUI's error pages.
    NiceGUI registers its 404 page for the status code, which Starlette consults before a
    handler for the exception class, so 404 and 405 are registered by status as well."""
    handlers = app.exception_handlers
    if getattr(handlers.get(Exception), "_testerkit_problem_handler", False):
        return
    previous_http = handlers.get(StarletteHTTPException)
    app.add_exception_handler(RequestValidationError, request_not_valid)
    app.add_exception_handler(StarletteHTTPException, _http_error_handler(previous_http))
    for status in (404, 405):
        app.add_exception_handler(
            status, _http_error_handler(handlers.get(status) or previous_http)
        )
    server_error = _server_error_handler(handlers.get(Exception))
    server_error._testerkit_problem_handler = True  # pyright: ignore[reportFunctionMemberAccess]
    app.add_exception_handler(Exception, server_error)


def _describe_request_not_valid(schema: dict[str, Any]) -> dict[str, Any]:
    """The OpenAPI document with every 422 describing the ``request-not-valid`` body."""
    components = schema.setdefault("components", {}).setdefault("schemas", {})
    for name in ("HTTPValidationError", "ValidationError"):
        components.pop(name, None)
    model = RequestNotValidResponse.model_json_schema(ref_template="#/components/schemas/{model}")
    components.update(model.pop("$defs", {}))
    components["RequestNotValidResponse"] = model
    reply = {
        "description": "Request not valid",
        "content": {
            "application/problem+json": {
                "schema": {"$ref": "#/components/schemas/RequestNotValidResponse"}
            }
        },
    }
    for operations in schema.get("paths", {}).values():
        for operation in operations.values():
            if isinstance(operation, dict) and "422" in operation.get("responses", {}):
                operation["responses"]["422"] = reply
    return schema


def reject_unknown_query_parameters(request: Request) -> None:
    """A query parameter the route does not declare is a 400 (Y144)."""
    route = request.scope["route"]
    if route.path.removeprefix(API_PREFIX) in ROUTES:
        return  # a renamed address says its new one, whatever it is asked with
    known = {param.alias for param in route.dependant.query_params}
    unknown = sorted(set(request.query_params) - known)
    if "site" in unknown and "site_index" in known:
        raise HTTPException(status_code=400, detail=SITE_IS_SITE_INDEX)
    if "role" in unknown and route.path == f"{API_PREFIX}/events":
        raise HTTPException(status_code=400, detail=ROLE_IS_INSTRUMENT_ROLE)
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown query parameter {', '.join(unknown)}; this route takes "
            f"{', '.join(sorted(known)) or 'no query parameters'}",
        )


def _moved(old: str, new: str) -> Callable[[], None]:
    """The route of a renamed address: a 404 that gives the new one."""

    def moved() -> None:
        raise HTTPException(status_code=404, detail=f"{API_PREFIX}{old} is now {API_PREFIX}{new}")

    return moved


def create_api_router() -> APIRouter:
    """Create the JSON API router."""
    router = APIRouter(
        prefix=API_PREFIX,
        tags=["api"],
        route_class=_DefinitionAwareRoute,
        # Y144: every route answers an unknown query parameter with 400.
        dependencies=[Depends(reject_unknown_query_parameters)],
    )

    from testerkit.store import load_project_config

    project = load_project_config()
    data_dir: Path | None = Path(project.data_dir) if project.data_dir else None
    backend = ParquetBackend(data_dir=data_dir)

    # -------------------------------------------------------------------------
    # API docs — Swagger UI / ReDoc / OpenAPI JSON
    #
    # FastAPI's default `/docs`, `/redoc`, `/openapi.json` routes collide
    # with NiceGUI's `@ui.page("/docs")` Diátaxis browser. Mount Swagger
    # UI and ReDoc under the `/api/` prefix so the live API explorer is
    # reachable without shadowing the in-app docs browser.
    # -------------------------------------------------------------------------

    @router.get("/openapi.json", include_in_schema=False)
    def openapi_json(request: Request) -> dict[str, Any]:
        """OpenAPI 3.0 schema for the TesterKit HTTP API."""
        return _describe_request_not_valid(
            get_openapi(
                title="TesterKit HTTP API",
                version=_testerkit_version_str,
                description=(
                    "JSON API for runs, steps, measurements, sessions, prompts, "
                    "channels, parts, stations, instruments, metrics, and the "
                    "MCP-parity tool surface."
                ),
                routes=request.app.routes,
            )
        )

    @router.get("/docs", include_in_schema=False, response_class=HTMLResponse)
    def swagger_ui() -> HTMLResponse:
        """Swagger UI live API explorer (mounted under `/api/` to avoid
        colliding with NiceGUI's `/docs` Diátaxis browser).
        """
        return get_swagger_ui_html(
            openapi_url="/api/openapi.json",
            title="TesterKit HTTP API — Swagger UI",
        )

    @router.get("/redoc", include_in_schema=False, response_class=HTMLResponse)
    def redoc_ui() -> HTMLResponse:
        """ReDoc rendering of the OpenAPI schema."""
        return get_redoc_html(
            openapi_url="/api/openapi.json",
            title="TesterKit HTTP API — ReDoc",
        )

    def _measurements_query():
        from testerkit.analysis.measurements_query import MeasurementsQuery

        return MeasurementsQuery(_data_dir=data_dir)

    # -------------------------------------------------------------------------
    # Runs
    # -------------------------------------------------------------------------

    @router.get("/runs", response_model=RunsListResponse, response_model_exclude_unset=True)
    def list_runs(
        limit: Limit = 50,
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
    ):
        """List test runs, newest first. Each filter but the two of the instruments, the two of
        the project, ``since`` and ``until`` is a run column, matched exactly; in
        ``uut_serial_number`` and the instrument filters ``*`` stands for any characters.

        A blank filter counts as not given."""
        from testerkit.mcp.tools import runs_query

        return runs_query(
            limit=limit,
            cursor=cursor,
            data_dir=data_dir,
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
        )

    @router.get("/runs/refused", response_model=RefusedRunsReport)
    def list_refused_runs():
        """List the runs the index could not show, with the reason each was refused."""
        return refused_runs_report(data_dir=data_dir)

    @router.post(
        "/runs/refused/recover",
        response_model=RecoverResult,
    )
    def recover_refused_runs_route():
        """Try every refused run once and report what happened to each.

        Re-reads refused run files and never deletes one; a run that was not saved is
        written again from its events.
        """
        return recover_refused_runs(data_dir=data_dir)

    @router.get("/runs/{run_id}", response_model=RunView)
    def get_run(
        run_id: RunId,
        include_incomplete: IncludeIncomplete = False,
    ):
        """Get a specific test run with steps, instruments, and measurements.

        ``include_incomplete`` also returns the steps that are running or have not started."""
        view = load_run_view(run_id, include_incomplete=include_incomplete, data_dir=data_dir)
        if view is None:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        return view

    @router.get("/runs/{run_id}/history", response_model=RunHistory)
    def get_history(
        run_id: RunId,
        measurement_name: HistoryMeasurement = None,
    ):
        """The evidence for why a reading failed: every reading like it, side by side.

        Every failed reading of the run, or with ``measurement_name`` that measurement at every
        condition, passed or failed."""
        history = load_history(run_id, measurement_name, data_dir=data_dir)
        if history is None:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        return history

    @router.get(
        "/runs/{run_id}/measurements",
        response_model=MeasurementsListResponse,
    )
    def get_measurements(
        run_id: RunId,
    ):
        """Get measurements for a test run."""
        run = backend.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        measurements = backend.get_measurements(str(run.run_id))
        # ``file_path`` is a storage path, not part of the answer.
        return {
            "measurements": [
                {k: v for k, v in row.items() if k != "file_path"} for row in measurements
            ]
        }

    @router.get(
        "/runs/{run_id}/steps",
        response_model=StepsListResponse,
    )
    def get_steps(
        run_id: RunId,
        include_incomplete: IncludeIncomplete = False,
    ):
        """List steps for a run, ordered by step_index.

        ``include_incomplete`` also returns the steps that are running or have not started."""
        rows = load_run_steps(run_id, include_incomplete=include_incomplete, data_dir=data_dir)
        if rows is None:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        return {"steps": [r.model_dump(mode="json") for r in rows]}

    @router.get(
        "/runs/{run_id}/steps/tree",
        response_model=StepsTreeResponse,
    )
    def get_steps_tree(
        run_id: RunId,
        include_incomplete: IncludeIncomplete = False,
    ):
        """Hierarchical step tree built from ``step_path``.

        ``include_incomplete`` also returns the steps and vectors that are running or have not
        started."""
        tree = load_run_steps(
            run_id, tree=True, include_incomplete=include_incomplete, data_dir=data_dir
        )
        if tree is None:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        return {"tree": [n.model_dump(mode="json") for n in tree]}

    @router.get("/runs/{run_id}/ref")
    def get_ref(
        run_id: RunId,
        uri: Annotated[
            str,
            Field(
                description=(
                    "Address of the saved file or recording, exactly as an output of the run "
                    "gives it."
                )
            ),
        ],
    ):
        """Materialize a measurement-output ref URI to its underlying data.

        Clients pass the URI of any output verbatim. Three
        URI shapes are recognized (item 1d dual-path):

        * ``file://{date}/{session_id}/{filename}`` — FileStore canonical
          (post-1d)
        * ``file://_ref/{filename}`` — legacy per-parquet sidecar
        * ``channel://scope.ch1?session=...`` — live channel reference

        The endpoint resolves the run's parquet path, calls
        :func:`testerkit.data.backends.parquet.load_ref`, then dispatches
        on the materialized type:

        * ``Waveform`` / ``BaseModel`` / ``dict`` / ``pyarrow.Table`` →
          JSON.
        * ``numpy.ndarray`` → JSON ``{shape, dtype, data}``.
        * ``bytes`` → raw response with magic-byte-sniffed Content-Type
          so browsers render images / video / PDF / text inline.
        * Anything else (e.g. arbitrary pickled object) → 415.
        """
        run = backend.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        if not run.file_path:
            raise HTTPException(status_code=500, detail="Run has no parquet path")
        parquet_path = Path(run.file_path)

        parent = data_dir if data_dir else resolve_data_dir()
        try:
            if uri.startswith("channel://"):
                # Resolve channel refs through the daemon's warm index,
                # not an ephemeral globbing store (req 2).
                from testerkit.data.channels.client import channel_query_client

                with channel_query_client(channels_folder(parent)) as client:
                    result = load_ref(uri, parquet_path=parquet_path, channel_store=client)
            else:
                result = load_ref(uri, parquet_path=parquet_path, channel_store=None)
        except IndexNotReadyError:
            raise  # answered as 503 with Retry-After, not as a ref that can't be loaded
        except Exception as exc:  # noqa: BLE001 — surface load failures uniformly
            raise HTTPException(status_code=502, detail=f"Failed to load ref: {exc}") from exc

        # load_ref returns the URI string unchanged when the underlying
        # file is missing or the scheme isn't a recognized ref.
        if isinstance(result, str) and is_file_reference(uri) and result == uri:
            raise HTTPException(status_code=404, detail=f"Ref payload not found: {uri}")

        key = uri.removeprefix("file://")
        if is_content_key(key) and isinstance(result, bytes):
            media_type, headers = content_response(key)
            return Response(content=result, media_type=media_type, headers=headers)
        return _serialize_ref(result)

    @router.get(
        "/files",
        response_model=FilesCatalogResponse,
        response_model_exclude_unset=True,
    )
    def list_files(
        uri: FileUriFilter = None,
        session_id: FileSession = None,
        run_id: FileRun = None,
        limit: Limit = 50,
        cursor: FilesCursor = None,
    ):
        """List FileStore artifacts from the catalog (MCP-parity with ``testerkit_files``)."""
        from testerkit.mcp.tools import files_query

        return files_query(
            uri=uri,
            session_id=session_id,
            run_id=run_id,
            limit=limit,
            cursor=cursor,
            data_dir=data_dir,
        )

    @router.get("/files/content")
    def get_file(
        uri: Annotated[
            FileUri,
            Field(
                description=(
                    "Address of the file, as `file://<date>/<session id>/<file name>`, or "
                    "`file://_content/<file name>` for a file kept once, such as a picture."
                )
            ),
        ],
        request: Request,
    ) -> Response:
        """Serve a FileStore artifact directly by ``file://`` URI.

        Companion to :func:`get_ref` for the case where there's no
        materialized run yet — live streams, in-progress captures, any
        FileStore artifact reachable by URI alone.

        ``uri`` must be ``file://{date}/{session_id}/{filename}``; the endpoint
        serves the artifact through the FileStore — which reads it from the
        blob backend (local disk or a remote object store), never touching
        the filesystem here. The body is **streamed** from the backend in
        chunks (never buffered whole), with a magic-byte-sniffed
        ``Content-Type``. Honors HTTP ``Range`` (``206 Partial Content``)
        so a consumer can range-read a still-growing stream artifact
        without re-fetching the whole file.
        """
        from testerkit.data.files import get_filestore

        store = get_filestore()
        file_size = store.size(uri)
        if file_size is None:
            raise HTTPException(status_code=404, detail=f"Not found: {uri}")

        key = uri.removeprefix("file://")
        extra: dict[str, str] = {}
        if is_content_key(key):
            content_type, extra = content_response(key)
        else:
            content_type = sniff_mime(store.read_range(uri, offset=0, length=64) or b"")

        range_header = request.headers.get("range")
        if not range_header:
            handle = store.open_input(uri)
            if handle is None:
                raise HTTPException(status_code=404, detail=f"Not found: {uri}")

            def _body() -> Iterator[bytes]:
                try:
                    while chunk := handle.read(_FILE_STREAM_CHUNK):
                        yield chunk
                finally:
                    handle.close()

            return StreamingResponse(
                _body(),
                media_type=content_type,
                headers={"Accept-Ranges": "bytes", "Content-Length": str(file_size), **extra},
            )

        # Parse a single ``bytes=start-end`` range (open-ended ends ok).
        try:
            unit, _, spec = range_header.partition("=")
            start_s, _, end_s = spec.partition("-")
            if unit.strip() != "bytes":
                raise ValueError(f"unsupported range unit: {unit!r}")
            start = int(start_s) if start_s else 0
            end = int(end_s) if end_s else file_size - 1
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail=f"Bad Range: {range_header!r} ({exc})"
            ) from exc

        if start < 0 or start >= file_size or start > end:
            raise HTTPException(
                status_code=416,
                detail="Requested Range Not Satisfiable",
                headers={"Content-Range": f"bytes */{file_size}"},
            )
        end = min(end, file_size - 1)
        chunk = store.read_range(uri, offset=start, length=end - start + 1) or b""
        return Response(
            content=chunk,
            status_code=206,
            media_type=content_type,
            headers={
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(len(chunk)),
                **extra,
            },
        )

    @router.post("/runs", response_model=RunLaunchResponse, response_model_exclude_none=True)
    async def start_run(request: LaunchRequest):
        """Start a new test run."""
        try:
            return await get_runner().start(request, served_project_root())
        except ServerStopping as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @router.get("/runs/{run_id}/status", response_model=RunStatus)
    def get_run_status(
        run_id: RunId,
    ):
        """Status of any run in the project this server serves, however it was started."""
        status = status_of_run(
            run_id,
            launched=get_runner().get_status(run_id),
            data_dir=project_data_dir(served_project_root()),
        )
        if not status:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        return status

    @router.get("/active", response_model=ActiveRunsResponse)
    def list_active_runs():
        """List currently running tests."""
        active = get_runner().list_active()
        return ActiveRunsResponse(active_runs=active)

    # -------------------------------------------------------------------------
    # Prompts
    # -------------------------------------------------------------------------

    router.include_router(prompt_router(_DefinitionAwareRoute))

    # -------------------------------------------------------------------------
    # Events & Sessions
    # -------------------------------------------------------------------------

    @router.get("/events", response_model=EventsResponse, response_model_exclude_unset=True)
    def list_events(
        session_id: EventSession = None,
        event_type: EventType = None,
        instrument_role: EventRole = None,
        since: EventSince = None,
        limit: Limit = 100,
        cursor: EventsCursor = None,
        until: EventUntil = None,
    ):
        """Query events from the event store."""
        from testerkit.mcp.tools import events_query

        return events_query(
            session_id,
            event_type,
            instrument_role,
            since,
            limit,
            cursor=cursor,
            until=until,
            data_dir=data_dir,
        )

    @router.get("/sessions", response_model=SessionsResponse, response_model_exclude_unset=True)
    def list_sessions(limit: Limit = 100, cursor: SessionsCursor = None):
        """List known sessions."""
        from testerkit.mcp.tools import sessions_query

        return sessions_query(limit=limit, cursor=cursor, data_dir=data_dir)

    @router.get(
        "/sessions/{session_id}",
        response_model=SessionDetailResponse,
    )
    def get_session(
        session_id: Annotated[UuidText, Field(description="Full id of the session.")],
    ):
        """Get events for a specific session."""
        from testerkit.mcp.tools import session_detail_query

        result = session_detail_query(session_id, data_dir=data_dir)
        if result is None:
            raise HTTPException(status_code=404, detail="Session not found")
        return result

    # -------------------------------------------------------------------------
    # Channels
    # -------------------------------------------------------------------------

    @router.get("/channels", response_model=ChannelsListResponse)
    def list_channels():
        """List known channels from the channel registry."""
        from testerkit.mcp.tools import channels_list_query

        return channels_list_query(data_dir=data_dir)

    @router.get(
        "/channels/_recent",
        response_model=ChannelsRecentResponse,
    )
    def list_channels_recent(
        last_n: Annotated[
            int, Field(description="How many of the newest samples of each channel are given.")
        ] = 50,
    ):
        """Channel registry + recent samples per channel.

        Used by the operator UI to render sparkline cells and live-
        updated latest values. ``last_n`` caps the per-channel sample
        count returned (default 50 — enough for a sparkline trace).
        """
        from testerkit.mcp.tools import channels_recent_query

        return channels_recent_query(last_n=last_n, data_dir=data_dir)

    @router.get(
        "/channels/{channel_id}",
        response_model=ChannelDataResponse | ChannelStreamsResponse,
        response_model_exclude_unset=True,
    )
    def get_channel_data(
        channel_id: ChannelId,
        session_id: ChannelSession = None,
        since: Annotated[
            IsoTime | None,
            Field(
                description=(
                    "Only samples from this time on, as an ISO 8601 time. A time without an "
                    "offset is UTC."
                )
            ),
        ] = None,
        until: Annotated[
            IsoTime | None,
            Field(
                description=(
                    "Only samples up to this time, as an ISO 8601 time. A time without an offset "
                    "is UTC."
                )
            ),
        ] = None,
        last_n: LastN = None,
        max_points: MaxPoints = None,
        instrument_role: ChannelRole = None,
        instrument_channel: ChannelInstrumentChannel = None,
        uut_pin: ChannelPin = None,
        site_index: ChannelSiteIndex = None,
        kind: ChannelKind = None,
        writer_key: ChannelWriter = None,
    ):
        """Query channel data.

        A name read through several wirings is several streams; the name returns
        every one. ``instrument_role``, ``instrument_channel``, ``uut_pin`` and ``site_index``
        (the producing site of a multi-site launch) narrow it (``uut_pin=`` empty selects
        the stream with no pin, ``site_index=`` empty the streams outside a multi-site launch).
        ``kind`` reads one kind: ``number``, ``bool``, ``text``, ``list`` or ``dict``.
        ``writer_key`` reads one writer (one producing process).
        """
        from testerkit.mcp.tools import channels_query

        return _tool_reply(
            channels_query(
                channel_id,
                session_id=session_id,
                since=since,
                until=until,
                last_n=last_n,
                max_points=max_points,
                instrument_role=instrument_role,
                instrument_channel=instrument_channel,
                uut_pin=uut_pin,
                site_index=site_index,
                kind=kind,
                writer_key=writer_key,
                data_dir=data_dir,
            )
        )

    # -------------------------------------------------------------------------
    # Parts & Stations
    # -------------------------------------------------------------------------

    @router.get("/parts", response_model=PartsListResponse)
    def list_parts():
        """List every part file: the parts that loaded and the files that did not."""
        return list_parts_response()

    @router.get("/parts/{part_id}", response_model=PartResponse)
    def get_part(
        part_id: Annotated[str, Field(description="Name of the file in `parts/` without `.yaml`.")],
    ):
        """Get a part specification by ID."""
        from testerkit.store import get_part as store_get_part

        with definition_snapshot("parts", part_id) as version:
            part = store_get_part(part_id)
            if not part:
                raise HTTPException(status_code=404, detail=f"Part '{part_id}' not found")
            return definition_response(PartResponse, "part", part, version=version)

    @router.get(
        "/parts/{part_id}/requirements",
        response_model=PartRequirementsResponse,
    )
    def get_part_requirements(
        part_id: Annotated[str, Field(description="Name of the file in `parts/` without `.yaml`.")],
    ):
        """Get required capabilities for a part."""
        from testerkit.matching.service import get_required_capabilities
        from testerkit.store import get_part as store_get_part

        part = store_get_part(part_id)
        if not part:
            raise HTTPException(status_code=404, detail=f"Part '{part_id}' not found")
        reqs = get_required_capabilities(part)
        return {
            "part_definition": part_id,
            "requirements": [
                RequirementSummary(
                    function=r.function.value,
                    direction=r.direction.value,
                    characteristic_name=r.characteristic_name,
                ).model_dump()
                for r in reqs
            ],
        }

    @router.get("/sequences", response_model=SequencesListResponse)
    def list_all_sequences():
        """List every sequence file: the sequences that loaded and the files that did not."""
        return list_sequences_response()

    @router.get("/sequences/{name}", response_model=SequenceResponse)
    def get_sequence(
        name: Annotated[
            str, Field(description="Name of the file in `sequences/` without `.yaml`.")
        ],
    ):
        """Get a sequence by id."""
        from testerkit.store import get_sequence as store_get_sequence

        with definition_snapshot("sequences", name) as version:
            sequence = store_get_sequence(name)
        if not sequence:
            raise HTTPException(status_code=404, detail=f"Sequence '{name}' not found")
        return with_id(SequenceResponse, sequence, version=version)

    @router.get("/fixtures", response_model=FixturesListResponse)
    def list_all_fixtures():
        """List every fixture file: the fixtures that loaded and the files that did not."""
        return list_fixtures_response()

    @router.get("/fixtures/{fixture_id}", response_model=FixtureResponse)
    def get_fixture(
        fixture_id: Annotated[
            str, Field(description="Name of the file in `fixtures/` without `.yaml`.")
        ],
    ):
        """Get a fixture by id."""
        from testerkit.store import get_fixture as store_get_fixture

        with definition_snapshot("fixtures", fixture_id) as version:
            fixture = store_get_fixture(fixture_id)
            if not fixture:
                raise HTTPException(status_code=404, detail=f"Fixture '{fixture_id}' not found")
            return definition_response(FixtureResponse, "fixture", fixture, version=version)

    @router.get("/profiles", response_model=ProfilesListResponse)
    def list_all_profiles(
        test_phase: Annotated[str | None, Field(description="Only profiles of this phase.")] = None,
        sequence: Annotated[
            str | None, Field(description="Only profiles for this sequence.")
        ] = None,
    ):
        """List every profile: the profiles that loaded and the ones that did not.

        ``test_phase`` and ``sequence`` keep only the profiles with that phase / sequence.
        """
        return list_profiles_response(test_phase=test_phase, sequence=sequence)

    @router.get("/profiles/{profile_id}", response_model=ProfileDetail)
    def get_profile(
        profile_id: Annotated[
            str, Field(description="Name of the file in `profiles/` without `.yaml`.")
        ],
    ):
        """Get a profile by id, with its sequence's steps resolved."""
        entry = profile_detail(profile_id)
        if not entry:
            raise HTTPException(status_code=404, detail=f"Profile '{profile_id}' not found")
        return entry

    @router.get("/stations", response_model=StationsListResponse)
    def list_all_stations():
        """List every station file: the stations that loaded and the files that did not."""
        return list_stations_response()

    @router.get("/stations/{station_id}", response_model=StationResponse)
    def get_station(
        station_id: Annotated[
            str, Field(description="Name of the file in `stations/` without `.yaml`.")
        ],
    ):
        """Get a station configuration by ID."""
        from testerkit.store import get_station as store_get_station

        with definition_snapshot("stations", station_id) as version:
            config = store_get_station(station_id)
            if not config:
                raise HTTPException(status_code=404, detail=f"Station '{station_id}' not found")
            return definition_response(StationResponse, "station", config, version=version)

    @router.get(
        "/stations/{station_id}/capabilities",
        response_model=StationCapabilitiesResponse,
    )
    def get_station_capabilities(
        station_id: Annotated[
            str, Field(description="Name of the file in `stations/` without `.yaml`.")
        ],
    ):
        """Get capabilities provided by a station."""
        from testerkit.matching.service import (
            get_station_capabilities as service_get_capabilities,
        )
        from testerkit.store import get_station

        config = get_station(station_id)
        if not config:
            raise HTTPException(status_code=404, detail=f"Station '{station_id}' not found")

        capabilities = service_get_capabilities(config)
        return {
            "station_definition": station_id,
            "capabilities": [
                CapabilitySummary(
                    function=cap.function.value,
                    direction=cap.direction.value,
                    instrument_type=cap.instrument_type,
                    role=cap.role,
                    channel=cap.channel,
                ).model_dump()
                for cap in capabilities
            ],
        }

    @router.get(
        "/match",
        response_model=MatchSingleResponse | MatchAllResponse,
    )
    def match_capabilities(
        part_definition: Annotated[
            str, Field(description="Part to check: its file name in `parts/` without `.yaml`.")
        ],
        station_definition: Annotated[
            str | None,
            Field(
                description=(
                    "Check only this station, in detail: its file name in `stations/` without "
                    "`.yaml`."
                )
            ),
        ] = None,
    ):
        """Match part requirements to station capabilities.

        If station_definition is provided, returns detailed match for that station.
        Otherwise, returns all stations with their compatibility status.
        """
        from testerkit.mcp.tools import match_report

        return _tool_reply(match_report(part_definition, station_definition, None))

    # -------------------------------------------------------------------------
    # Instruments & Catalog
    # -------------------------------------------------------------------------

    @router.get("/instruments", response_model=InstrumentsListResponse)
    def list_instruments():
        """List every instrument definition: those that loaded and the files that did not."""
        return list_instruments_response()

    @router.get("/instruments/types", response_model=InstrumentTypesResponse)
    def list_instrument_types():
        """List distinct instrument ``type`` values present in the catalog."""
        from testerkit.store import scan_catalog_entries

        scan = scan_catalog_entries()
        types = {entry.type for entry in scan.items if entry.type}
        return {"instrument_types": sorted(types), "problems": scan.problems}

    @router.get("/instruments/{id}", response_model=InstrumentResponse)
    def get_catalog_entry(
        id: Annotated[
            str,
            Field(
                description=(
                    "Name of the file in `instruments/` without `.yaml`, or a kind of instrument "
                    "such as `dmm`."
                )
            ),
        ],
    ):
        """Get an instrument definition by type or ID."""
        from testerkit.store import get_catalog_entry as store_get_catalog_entry

        result = store_get_catalog_entry(id)
        if not result:
            raise HTTPException(status_code=404, detail=f"Instrument definition '{id}' not found")
        # *id* may be a type: the version is of the file of the entry found.
        with definition_snapshot("instruments", result.id) as version:
            result = store_get_catalog_entry(result.id) or result
            return definition_response(InstrumentResponse, "instrument", result, version=version)

    @router.get("/assets", response_model=AssetsResponse)
    def list_assets():
        """List asset records (physical copies of instruments, fixtures, stations) and those
        that did not load."""
        return list_assets_response()

    @router.get("/assets/{asset_id}", response_model=AssetRow)
    def get_asset(
        asset_id: Annotated[
            str,
            Field(
                description=(
                    "Name of the file in `assets/` without `.yaml`, or a serial number that only "
                    "one asset has."
                )
            ),
        ],
    ):
        """Get an asset by file name, or by serial number when only one asset has it."""
        # An ambiguous serial, or an asset that does not load, raises a ConfigError: the
        # route class answers it with the 422 problem object.
        result = store_get_asset(asset_id)
        if not result:
            raise HTTPException(status_code=404, detail=f"Asset '{asset_id}' not found")
        with definition_snapshot("assets", result.id) as version:
            result = store_get_asset(result.id) or result
        return asset_row(result, version)

    # -------------------------------------------------------------------------
    # Manufacturing-test analytics
    # -------------------------------------------------------------------------

    @router.get(
        "/metrics/yield",
        response_model=MetricsResponse,
    )
    def metrics_yield(
        uut_part_number: PartFilter = None,
        station_hostname: HostnameFilter = None,
        station_definition: StationFilter = None,
        uut_lot_number: LotFilter = None,
        profile_id: ProfileFilter = None,
        sequence_id: SequenceFilter = None,
        test_phase: MetricsPhase = None,
        since: MetricsSince = None,
        until: MetricsUntil = None,
        period: MetricsPeriod = "day",
    ):
        """Yield — FPY, final yield, total yield, runs per unit, RTY, DPMO per
        (part, hostname, station definition, phase, sequence, period)."""
        with _measurements_query() as q:
            return {
                "data": [
                    r.model_dump()
                    for r in q.yield_summary(
                        uut_part_number=uut_part_number,
                        station_hostname=station_hostname,
                        station_definition=station_definition,
                        uut_lot_number=uut_lot_number,
                        profile_id=profile_id,
                        sequence_id=sequence_id,
                        test_phase=test_phase,
                        since=since,
                        until=until,
                        period=period,
                    )
                ]
            }

    for old, new in ROUTES.items():
        router.add_api_route(old, _moved(old, new), include_in_schema=False)

    @router.get(
        "/metrics/pareto",
        response_model=MetricsResponse,
    )
    def metrics_pareto(
        uut_part_number: PartFilter = None,
        station_hostname: HostnameFilter = None,
        station_definition: StationFilter = None,
        uut_lot_number: LotFilter = None,
        profile_id: ProfileFilter = None,
        sequence_id: SequenceFilter = None,
        test_phase: MetricsPhase = None,
        since: MetricsSince = None,
        until: MetricsUntil = None,
        top_n: TopN = 10,
    ):
        """Top failure modes (DuckDB SQL)."""
        with _measurements_query() as q:
            return {
                "data": [
                    r.model_dump()
                    for r in q.pareto(
                        uut_part_number=uut_part_number,
                        station_hostname=station_hostname,
                        station_definition=station_definition,
                        uut_lot_number=uut_lot_number,
                        profile_id=profile_id,
                        sequence_id=sequence_id,
                        test_phase=test_phase,
                        since=since,
                        until=until,
                        top_n=top_n,
                    )
                ]
            }

    @router.get(
        "/metrics/ppk",
        response_model=MetricsResponse,
    )
    def metrics_ppk(
        uut_part_number: PartFilter = None,
        station_hostname: HostnameFilter = None,
        station_definition: StationFilter = None,
        uut_lot_number: LotFilter = None,
        profile_id: ProfileFilter = None,
        sequence_id: SequenceFilter = None,
        test_phase: MetricsPhase = None,
        since: MetricsSince = None,
        until: MetricsUntil = None,
        min_samples: MinSamples = 10,
        readings: ReadingsOfUnit = "first",
    ):
        """Process performance (DuckDB SQL)."""
        with _measurements_query() as q:
            return {
                "data": [
                    r.model_dump()
                    for r in q.ppk(
                        uut_part_number=uut_part_number,
                        station_hostname=station_hostname,
                        station_definition=station_definition,
                        uut_lot_number=uut_lot_number,
                        profile_id=profile_id,
                        sequence_id=sequence_id,
                        test_phase=test_phase,
                        since=since,
                        until=until,
                        min_samples=min_samples,
                        readings=readings,
                    )
                ]
            }

    @router.get(
        "/metrics/trend",
        response_model=MetricsResponse,
    )
    def metrics_trend(
        uut_part_number: PartFilter = None,
        station_hostname: HostnameFilter = None,
        station_definition: StationFilter = None,
        uut_lot_number: LotFilter = None,
        profile_id: ProfileFilter = None,
        sequence_id: SequenceFilter = None,
        test_phase: MetricsPhase = None,
        since: MetricsSince = None,
        until: MetricsUntil = None,
        period: MetricsPeriod = "day",
    ):
        """Yield trend (DuckDB SQL)."""
        with _measurements_query() as q:
            return {
                "data": [
                    r.model_dump()
                    for r in q.trend(
                        uut_part_number=uut_part_number,
                        station_hostname=station_hostname,
                        station_definition=station_definition,
                        uut_lot_number=uut_lot_number,
                        profile_id=profile_id,
                        sequence_id=sequence_id,
                        test_phase=test_phase,
                        since=since,
                        until=until,
                        period=period,
                    )
                ]
            }

    @router.get(
        "/metrics/retest",
        response_model=MetricsResponse,
    )
    def metrics_retest(
        uut_part_number: PartFilter = None,
        station_hostname: HostnameFilter = None,
        station_definition: StationFilter = None,
        uut_lot_number: LotFilter = None,
        profile_id: ProfileFilter = None,
        sequence_id: SequenceFilter = None,
        test_phase: MetricsPhase = None,
        since: MetricsSince = None,
        until: MetricsUntil = None,
        period: MetricsPeriod = "day",
    ):
        """Retest rates (DuckDB SQL)."""
        with _measurements_query() as q:
            return {
                "data": [
                    r.model_dump()
                    for r in q.retest(
                        uut_part_number=uut_part_number,
                        station_hostname=station_hostname,
                        station_definition=station_definition,
                        uut_lot_number=uut_lot_number,
                        profile_id=profile_id,
                        sequence_id=sequence_id,
                        test_phase=test_phase,
                        since=since,
                        until=until,
                        period=period,
                    )
                ]
            }

    @router.post(
        "/metrics/input-set-cells",
        response_model=InputSetCellsResponse,
    )
    def metrics_input_set_cells(request: InputSetCellsRequest):
        """Cells of one measurement identity over a window of station days (final attempts only
        unless ``include_retried``): one row per input set, scope, outcome, attempt and limit
        set, from the local measurements day summary. A station day is the local calendar date
        at the station that ran it; ``since`` and ``until`` are those dates, passed through
        unconverted. ``input_set_codes`` keeps only those input sets. Past the cell limit
        (``TESTERKIT_MEASUREMENTS_CELL_LIMIT``, 5,000 by default) the request is refused with
        a 422, never answered with a partial set: narrow it."""
        with _measurements_query() as q:
            cells = q.input_set_cells(request)
        refusal = _refusal_response(cells_limit_refusal(len(cells)))
        if refusal is not None:
            return refusal
        return {"data": [c.model_dump(mode="json") for c in cells]}

    @router.post(
        "/metrics/input-set-cells/batch",
        response_model=InputSetCellsBatchResponse,
    )
    def metrics_input_set_cells_batch(batch: InputSetCellsBatchRequest):
        """Several ``/metrics/input-set-cells`` requests in one call: ``{"requests": [...]}``,
        answered as ``{"data": [...]}`` with one element per request in the same order, each
        exactly the single route's response. A batch holds at most the batch limit
        (``TESTERKIT_MEASUREMENTS_BATCH_LIMIT``, 150 by default) requests, checked before any
        query (a 422 otherwise). The cell limit applies to each request; one request over it
        refuses the whole call (422), never a partial answer."""
        too_many = _refusal_response(batch_limit_refusal(len(batch.requests)))
        if too_many is not None:
            return too_many
        answers: list[list[InputSetCell]] = []
        with _measurements_query() as q:
            for index, request in enumerate(batch.requests):
                cells = q.input_set_cells(request)
                refusal = _refusal_response(
                    cells_limit_refusal(len(cells), ("requests", str(index)))
                )
                if refusal is not None:
                    return refusal
                answers.append(cells)
        return {"data": [{"data": [c.model_dump(mode="json") for c in cells]} for cells in answers]}

    @router.post(
        "/metrics/input-set-days",
        response_model=InputSetDaysResponse,
    )
    def metrics_input_set_days(request: InputSetCellsRequest):
        """The cells of ``/metrics/input-set-cells`` one station day at a time (same request and
        filters, no cross-day fold), oldest day first: a cell's trend is its rows across
        the days. ``input_set_codes`` is required, one to the trend limit
        (``TESTERKIT_MEASUREMENTS_TREND_LIMIT``, 10 by default) entries (a 422 otherwise).
        That bounds the input sets, not the rows (a day row is one per input set, part,
        station, phase, sequence, outcome, attempt, limit set and day), so past the cell limit
        in rows the request is refused too (a 422, never a partial answer)."""
        refusal = _refusal_response(trend_codes_refusal(request.input_set_codes))
        if refusal is not None:
            return refusal
        with _measurements_query() as q:
            days = q.input_set_days(request)
        refusal = _refusal_response(cells_limit_refusal(len(days)))
        if refusal is not None:
            return refusal
        return {"data": [d.model_dump(mode="json") for d in days]}

    @router.post(
        "/metrics/input-sets",
        response_model=InputSetsResponse,
    )
    def metrics_input_sets(identity: MeasurementIdentity):
        """The input sets seen on one measurement identity: each one's ``input_set_code`` (as a
        cell carries it) and its full canonical set, a JSON list of input entries."""
        with _measurements_query() as q:
            return {"data": [r.model_dump(mode="json") for r in q.input_sets(identity)]}

    @router.get(
        "/metrics/measurement-identities",
        response_model=MeasurementIdentitiesResponse,
    )
    def metrics_measurement_identities(
        uut_part_number: IdentityPart = None,
        station_hostname: IdentityHostname = None,
        station_definition: IdentityDefinition = None,
    ):
        """The measurement identities (step, name, characteristic ID, pin) seen on each part,
        hostname and station definition, narrowed to ``uut_part_number``, ``station_hostname`` and
        ``station_definition`` when given."""
        with _measurements_query() as q:
            rows = q.measurement_identities(
                uut_part_number=uut_part_number,
                station_hostname=station_hostname,
                station_definition=station_definition,
            )
            return {"data": [r.model_dump(mode="json") for r in rows]}

    @router.get(
        "/metrics/station-day-label",
        response_model=StationDayLabelResponse,
    )
    def metrics_station_day_label(
        uut_part_number: Annotated[
            list[str] | None,
            Query(description="Only runs of this part number; repeat it for several."),
        ] = None,
        station_hostname: Annotated[
            list[str] | None,
            Query(
                description=("Only runs from the computer with this name; repeat it for several.")
            ),
        ] = None,
        station_definition: Annotated[
            list[str] | None,
            Query(description="Only runs on this station definition; repeat it for several."),
        ] = None,
        since: DaySince = None,
        until: DayUntil = None,
    ):
        """The label for the station days of the runs of ``uut_part_number``,
        ``station_hostname`` and ``station_definition`` (each repeatable, as
        ``?station_hostname=a&station_hostname=b``;
        each narrows when given) whose station day
        falls in ``since`` .. ``until`` (``YYYY-MM-DD``, inclusive,
        station days like the view's window): ``Day (station time, America/Los_Angeles)`` for
        one zone name, ``Day (station time, UTC−07:00)`` for one offset and no name,
        ``Day (station time)`` for offsets that differ across a DST change,
        ``Day (each station's local time)`` for several zones,
        and ``UTC day`` when none of the runs recorded an offset. When only some runs
        recorded one, ``; older runs in UTC`` ends the parenthesis (``Day (station time,
        America/Los_Angeles; older runs in UTC)``)."""
        with _measurements_query() as q:
            label = q.station_day_label(
                uut_part_number=uut_part_number,
                station_hostname=station_hostname,
                station_definition=station_definition,
                since=since,
                until=until,
            )
            return {"data": label.model_dump()}

    @router.post(
        "/metrics/input-set-values",
        response_model=InputSetValuesResponse,
        response_model_exclude={"data": {"__all__": {"file_path"}}},
    )
    def metrics_input_set_values(request: InputSetValuesRequest):
        """Raw measurement rows of one cell: its ``input_set_code``, ``outcome`` and limit set
        (``limit_low`` / ``limit_high`` / ``limit_comparator``, matched exactly, null included)
        over the window or, with ``day``, one station day of it. Final attempts only unless
        ``include_retried``; each row says whether it is ``final`` or ``retried``. ``include``
        (``{role, name}`` objects, role ``input`` or ``output``) adds those values of each row's
        vector to its ``inputs`` / ``outputs``. Give ``cell`` (a cells row as returned) instead
        of the separate filters to match every key field of that cell exactly, including its
        attempt. ``input_set_codes`` is not accepted here: name one ``input_set_code``."""
        with _measurements_query() as q:
            try:
                rows = q.input_set_values(request)
            except IncludeFieldTypeError as exc:
                return _request_not_valid_response(
                    RequestNotValidResponse.from_include_error(exc.index, str(exc))
                )
            return {"data": [r.model_dump(mode="json", exclude={"file_path"}) for r in rows]}

    @router.get(
        "/metrics/time-loss",
        response_model=MetricsResponse,
    )
    def metrics_time_loss(
        uut_part_number: PartFilter = None,
        station_hostname: HostnameFilter = None,
        station_definition: StationFilter = None,
        uut_lot_number: LotFilter = None,
        profile_id: ProfileFilter = None,
        sequence_id: SequenceFilter = None,
        test_phase: MetricsPhase = None,
        since: MetricsSince = None,
        until: MetricsUntil = None,
        period: MetricsPeriod = "day",
    ):
        """Time lost to failures/errors (DuckDB SQL)."""
        with _measurements_query() as q:
            return {
                "data": [
                    r.model_dump()
                    for r in q.time_loss(
                        uut_part_number=uut_part_number,
                        station_hostname=station_hostname,
                        station_definition=station_definition,
                        uut_lot_number=uut_lot_number,
                        profile_id=profile_id,
                        sequence_id=sequence_id,
                        test_phase=test_phase,
                        since=since,
                        until=until,
                        period=period,
                    )
                ]
            }

    # -------------------------------------------------------------------------
    # MCP parity endpoints (testerkit_discover, testerkit_open, testerkit_schema, save)
    # -------------------------------------------------------------------------

    @router.post("/discover", response_model=DiscoverResponse)
    def discover_instruments(
        protocols: Annotated[
            list[str] | None,
            Query(
                description=(
                    "Kind of connection to search, such as `visa`; repeat it for several, left "
                    "out all are searched."
                )
            ),
        ] = None,
    ):
        """Scan for connected instruments across all protocols.

        HTTP equivalent of the testerkit_discover MCP tool.
        """
        from testerkit.mcp.tools import discover_tool

        return _tool_reply(discover_tool(protocols))

    @router.get("/open", response_model=OpenEntityResponse)
    def open_entity(
        request: Request,
        type: OpenType,
        id: OpenId,
        base_url: BaseUrl = None,
    ):
        """Get URL to view an entity in the browser UI.

        HTTP equivalent of the testerkit_open MCP tool.
        """
        from testerkit.mcp.tools import open_tool

        return _tool_reply(open_tool(type, id, base_url or str(request.base_url)))

    @router.get("/schema/{yaml_type}", response_model=YamlSchemaResponse)
    def get_yaml_schema(
        yaml_type: Annotated[
            SchemaTypeText,
            Field(description="Kind of file."),
        ],
    ):
        """Get JSON Schema for a TesterKit YAML file type.

        HTTP equivalent of the testerkit_schema MCP tool.
        """
        from testerkit.mcp.tools import schema_tool

        return _tool_reply(schema_tool(yaml_type))

    @router.post(
        "/save/{entity_type}/{entity_id}",
        response_model=SaveResponse,
        response_model_exclude_unset=True,
    )
    def save_entity(
        entity_type: Annotated[SaveableTypeText, Field(description="Kind of file.")],
        entity_id: Annotated[str, Field(description="Name of the file without `.yaml`.")],
        request: SaveRequest,
    ):
        """Create or update an entity (station, part, sequence, fixture, etc.).

        HTTP equivalent of testerkit_project(action='save', ...) MCP tool action.
        ``content`` changes only what it states: a field left out is unchanged, ``null``
        removes it (``on_fail``, ``on_error`` and ``timeout_seconds`` keep a ``null``, which
        cancels what is inherited) and a list replaces the whole list. Saving over an existing
        file needs the ``version`` its get returned (409 when the file changed since). ``preview``
        returns the diff and writes nothing. Returns validation errors if the result
        does not match the schema.
        """
        from testerkit.mcp.tools import testerkit_tool

        result = testerkit_tool(
            action="save",
            type=entity_type,
            id=entity_id,
            content=request.content,
            project=_served_project(request.project),
            version=request.version,
            preview=request.preview,
        )
        result = _tool_reply(result)
        if isinstance(result, dict) and result.get("success") is False:
            raise HTTPException(
                status_code=422,
                detail=result.get("error") or result.get("errors") or str(result),
            )
        return result

    @router.get(
        "/read",
        response_model=ReadTemplateResponse | ReadDirectoryResponse | ReadFileResponse,
        response_model_exclude_unset=True,
    )
    def read_file(
        path: Annotated[
            str,
            Field(
                description=(
                    "File to read, from the project folder, or `template:<name>` or `docs:<page>`."
                )
            ),
        ],
        project: ServedProject = None,
    ):
        """Read a project file or template.

        HTTP equivalent of testerkit_project(action='read', ...) MCP tool action.
        Use path='template:test' to get the test file template.
        """
        from testerkit.mcp.tools import testerkit_tool

        result = testerkit_tool(action="read", path=path, project=_served_project(project))
        return _tool_reply(result)

    @router.post("/new/{entity_type}", response_model=NewEntityResponse)
    def new_entity(
        entity_type: Annotated[str, Field(description="Kind of file to create: `instrument`.")],
        request: NewRequest,
    ):
        """Create an entity from a shipped template (an instrument definition).

        HTTP equivalent of testerkit_project(action='new', ...) MCP tool action.
        """
        from testerkit.mcp.tools import testerkit_tool

        return _tool_reply(
            testerkit_tool(
                action="new",
                type=entity_type,
                id=request.id,
                template=request.template,
                project=_served_project(request.project),
            )
        )

    @router.get("/validate", response_model=ValidateResponse, response_model_exclude_unset=True)
    def validate_file(
        path: Annotated[
            str | None, Field(description="File or folder to check; left out, the whole project.")
        ] = None,
        project: ServedProject = None,
    ):
        """Validate a project file or folder, or the whole project when `path` is left out,
        as ``testerkit validate --json`` does: each file with its status, errors, warnings
        and notes. A warning or a note does not fail a file.

        HTTP equivalent of testerkit_project(action='validate', ...) MCP tool action.
        """
        from testerkit.mcp.tools import testerkit_tool

        return _tool_reply(
            testerkit_tool(action="validate", path=path, project=_served_project(project))
        )

    @router.get(
        "/enum/{abbrev}", response_model=EnumLookupResponse, response_model_exclude_unset=True
    )
    def lookup_enum(
        abbrev: Annotated[str, Field(description="Abbreviation from a datasheet, such as `FRES`.")],
    ):
        """Resolve a datasheet abbreviation to its MeasurementFunction enum value(s).

        HTTP equivalent of testerkit_project(action='lookup_enum', id=abbrev) MCP tool action.
        Example: GET /enum/FRES → resistance_4w
        """
        from testerkit.mcp.tools import testerkit_tool

        return _tool_reply(testerkit_tool(action="lookup_enum", id=abbrev))

    @router.get("/enum-reference", response_model=EnumReferenceResponse)
    def enum_reference():
        """Get the full abbreviation-to-enum reference table as markdown.

        HTTP equivalent of testerkit_project(action='enum_reference') MCP tool action.
        """
        from testerkit.mcp.tools import testerkit_tool

        return _tool_reply(testerkit_tool(action="enum_reference"))

    return router


def create_app():
    """Create the combined FastAPI + NiceGUI application."""
    # A bad chart-limit setting stops the app here, not as a 500 on every chart request.
    cell_limit()
    trend_limit()
    batch_limit()

    from nicegui import app

    # Import UI pages (registers routes)
    import testerkit.ui.app  # noqa: F401

    # Add the API routes, once: NiceGUI has one app for the whole process.
    # Not read from the routes: newer FastAPI lists an included router as one entry.
    if not getattr(app.state, "testerkit_api", False):
        app.state.testerkit_api = True
        app.include_router(create_api_router())
        register_problem_handlers(app)

    # Eagerly acquire the data daemons and bridge live channel data —
    # same call ``testerkit.ui._asgi`` makes for the ``--reload`` path, so
    # both entrypoints behave identically (#59-3).
    warm_data_daemons()

    # Diagnostic thread count logger — tracks the slow-leak pattern
    return app
