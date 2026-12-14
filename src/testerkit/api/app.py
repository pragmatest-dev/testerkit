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
    ORJSONResponse,
    Response,
    StreamingResponse,
)
from fastapi.routing import APIRoute
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from testerkit import __version__ as _testerkit_version_str
from testerkit.analysis.measurement_surface import (
    MeasurementRefusal,
    MeasurementRowsRequest,
    MeasurementRowsResult,
    MeasurementViewRequest,
    find_identities,
    measurement_rows,
    measurement_view,
)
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
from testerkit.api.dialogs.routes import dialog_router
from testerkit.api.models import (
    LaunchRequest,
    NewRequest,
    RunStatus,
    SaveRequest,
)
from testerkit.api.responses import (
    ActiveRunsResponse,
    AssetRow,
    AssetsResponse,
    FixtureResponse,
    FixturesListResponse,
    GenericObjectResponse,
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
    MeasurementViewResponse,
    MetricsResponse,
    PartRequirementsResponse,
    PartResponse,
    PartsListResponse,
    ProfileDetail,
    ProfilesListResponse,
    RunLaunchResponse,
    RunsListResponse,
    SequenceResponse,
    SequencesListResponse,
    StationCapabilitiesResponse,
    StationDayLabelResponse,
    StationResponse,
    StationsListResponse,
    StepsListResponse,
    StepsTreeResponse,
    definition_response,
    with_id,
)
from testerkit.api.run_status import status_of_run
from testerkit.api.runner import get_runner, served_project_root
from testerkit.api.schemas import CapabilitySummary, RequirementSummary, RunView, load_run_view
from testerkit.config_errors import ConfigError
from testerkit.data.backends.parquet import ParquetBackend, is_file_reference, load_ref
from testerkit.data.data_dir import project_data_dir, resolve_data_dir
from testerkit.data.measurement_lookup import FIND_PAGE_DEFAULT
from testerkit.data.models import Waveform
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
from testerkit.matching.service import MatchAllResponse, MatchSingleResponse
from testerkit.models.config_problem import (
    DefinitionProblemResponse,
    RequestNotValidResponse,
    is_problem,
    problem,
)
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
    runs_dir = results / "runs"
    events_dir = results / "events"
    channels_dir = results / "channels"
    files_dir = results / "files"
    runs_dir.mkdir(parents=True, exist_ok=True)
    events_dir.mkdir(parents=True, exist_ok=True)
    channels_dir.mkdir(parents=True, exist_ok=True)
    files_dir.mkdir(parents=True, exist_ok=True)

    try:
        _runs_mgr.acquire(runs_dir)
    except Exception:  # noqa: BLE001 — best-effort eager acquire
        logger.exception("runs daemon eager acquire failed")
    try:
        # Warm the events daemon through the EventStore seam (not the raw
        # duckdb_manager): get_shared() spawns the daemon AND caches the
        # thread-flat shared instance the API's read paths reuse.
        EventStore.get_shared(results)
    except Exception:  # noqa: BLE001
        logger.exception("events daemon eager acquire failed")
    channels_location: str | None = None
    try:
        channels_location = _channels_mgr.acquire(channels_dir)
    except Exception:  # noqa: BLE001
        logger.exception("channels daemon eager acquire failed")
    try:
        _files_mgr.acquire(files_dir)
    except Exception:  # noqa: BLE001
        logger.exception("files catalog daemon eager acquire failed")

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
                return await handler(request)
            except ConfigError as exc:
                body = DefinitionProblemResponse.from_error(exc)
                return JSONResponse(
                    body.body(),
                    status_code=body.status,
                    media_type="application/problem+json",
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
    known = {param.alias for param in route.dependant.query_params}
    unknown = sorted(set(request.query_params) - known)
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown query parameter {', '.join(unknown)}; this route takes "
            f"{', '.join(sorted(known)) or 'no query parameters'}",
        )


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
                    "JSON API for runs, steps, measurements, sessions, dialogs, "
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

    def _steps_query():
        from testerkit.analysis.steps_query import StepsQuery

        return StepsQuery(_data_dir=data_dir)

    # -------------------------------------------------------------------------
    # Runs
    # -------------------------------------------------------------------------

    @router.get("/runs", response_model=RunsListResponse, response_class=ORJSONResponse)
    def list_runs(limit: int = 50):
        """List recent test runs."""
        from testerkit.analysis.runs_query import RunsQuery

        q = RunsQuery(_data_dir=data_dir)
        try:
            rows = q.list_recent(limit=limit, include_incomplete=True)
        finally:
            q.close()
        return {"runs": [r.model_dump(exclude={"file_path"}) for r in rows]}

    @router.get("/runs/{run_id}", response_model=RunView, response_class=ORJSONResponse)
    def get_run(run_id: str):
        """Get a specific test run with steps, instruments, and measurements."""
        view = load_run_view(run_id, data_dir=data_dir)
        if view is None:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        return view

    @router.get(
        "/runs/{run_id}/measurements",
        response_model=MeasurementsListResponse,
        response_class=ORJSONResponse,
    )
    def get_measurements(run_id: str):
        """Get measurements for a test run."""
        if backend.get_run(run_id) is None:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        measurements = backend.get_measurements(run_id)
        return {"measurements": measurements}

    @router.get(
        "/runs/{run_id}/steps",
        response_model=StepsListResponse,
        response_class=ORJSONResponse,
    )
    def get_steps(run_id: str):
        """List steps for a run, ordered by step_index."""
        q = _steps_query()
        try:
            rows = q.list_for_run(run_id)
        finally:
            q.close()
        if not rows:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        return {"steps": [r.model_dump(mode="json") for r in rows]}

    @router.get(
        "/runs/{run_id}/steps/tree",
        response_model=StepsTreeResponse,
        response_class=ORJSONResponse,
    )
    def get_steps_tree(run_id: str):
        """Hierarchical step tree built from ``step_path``."""
        q = _steps_query()
        try:
            tree = q.tree_for_run(run_id)
        finally:
            q.close()
        if not tree:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        return {"tree": [n.model_dump(mode="json") for n in tree]}

    @router.get("/runs/{run_id}/ref")
    def get_ref(run_id: str, uri: str):
        """Materialize a measurement-output ref URI to its underlying data.

        Clients pass the URI from any ``out_*`` column verbatim. Three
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

                with channel_query_client(parent / "channels") as client:
                    result = load_ref(uri, parquet_path=parquet_path, channel_store=client)
            else:
                result = load_ref(uri, parquet_path=parquet_path, channel_store=None)
        except Exception as exc:  # noqa: BLE001 — surface load failures uniformly
            raise HTTPException(status_code=502, detail=f"Failed to load ref: {exc}") from exc

        # load_ref returns the URI string unchanged when the underlying
        # file is missing or the scheme isn't a recognized ref.
        if isinstance(result, str) and is_file_reference(uri) and result == uri:
            raise HTTPException(status_code=404, detail=f"Ref payload not found: {uri}")

        return _serialize_ref(result)

    @router.get(
        "/files/catalog",
        response_model=GenericObjectResponse,
        response_class=ORJSONResponse,
    )
    def list_files(
        uri: str | None = None,
        session_id: str | None = None,
        run_id: str | None = None,
        limit: int = 50,
    ):
        """List FileStore artifacts from the catalog (MCP-parity with ``testerkit_files``)."""
        from testerkit.mcp.tools import files_query

        return files_query(
            uri=uri,
            session_id=session_id,
            run_id=run_id,
            limit=limit,
            data_dir=data_dir,
        )

    @router.get("/files")
    def get_file(uri: str, request: Request) -> Response:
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

        if not uri.startswith("file://"):
            raise HTTPException(status_code=400, detail=f"Not a file:// URI: {uri!r}")
        store = get_filestore()
        file_size = store.size(uri)
        if file_size is None:
            raise HTTPException(status_code=404, detail=f"Not found: {uri}")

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
                headers={"Accept-Ranges": "bytes", "Content-Length": str(file_size)},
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
            },
        )

    @router.post("/runs", response_model=RunLaunchResponse)
    async def start_run(request: LaunchRequest):
        """Start a new test run."""
        return await get_runner().start(request, served_project_root())

    @router.get("/runs/{run_id}/status", response_model=RunStatus)
    def get_run_status(run_id: str):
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
        return ActiveRunsResponse(active_runs=active, count=len(active))

    # -------------------------------------------------------------------------
    # Dialogs
    # -------------------------------------------------------------------------

    router.include_router(dialog_router(_DefinitionAwareRoute))

    # -------------------------------------------------------------------------
    # Events & Sessions
    # -------------------------------------------------------------------------

    @router.get("/events", response_model=GenericObjectResponse, response_class=ORJSONResponse)
    def list_events(
        session_id: str | None = None,
        type: str | None = None,
        role: str | None = None,
        since: str | None = None,
        limit: int = 100,
    ):
        """Query events from the event store."""
        from testerkit.mcp.tools import events_query

        return events_query(
            session_id,
            type,
            role,
            since,
            limit,
            data_dir=data_dir,
        )

    @router.get("/sessions", response_model=GenericObjectResponse, response_class=ORJSONResponse)
    def list_sessions():
        """List known sessions."""
        from testerkit.mcp.tools import sessions_query

        return sessions_query(data_dir=data_dir)

    @router.get(
        "/sessions/{session_id}",
        response_model=GenericObjectResponse,
        response_class=ORJSONResponse,
    )
    def get_session(session_id: str):
        """Get events for a specific session."""
        from testerkit.mcp.tools import session_detail_query

        result = session_detail_query(session_id, data_dir=data_dir)
        if result is None:
            raise HTTPException(status_code=404, detail="Session not found")
        return result

    # -------------------------------------------------------------------------
    # Channels
    # -------------------------------------------------------------------------

    @router.get("/channels", response_model=GenericObjectResponse, response_class=ORJSONResponse)
    def list_channels():
        """List known channels from the channel registry."""
        from testerkit.mcp.tools import channels_list_query

        return channels_list_query(data_dir=data_dir)

    @router.get(
        "/channels/_recent",
        response_model=GenericObjectResponse,
        response_class=ORJSONResponse,
    )
    def list_channels_recent(last_n: int = 50):
        """Channel registry + recent samples per channel.

        Used by the operator UI to render sparkline cells and live-
        updated latest values. ``last_n`` caps the per-channel sample
        count returned (default 50 — enough for a sparkline trace).
        """
        from testerkit.mcp.tools import channels_recent_query

        return channels_recent_query(last_n=last_n, data_dir=data_dir)

    @router.get(
        "/channels/{channel_id}",
        response_model=GenericObjectResponse,
        response_class=ORJSONResponse,
    )
    def get_channel_data(
        channel_id: str,
        session_id: str | None = None,
        since: str | None = None,
        until: str | None = None,
        last_n: int | None = None,
        max_points: int | None = None,
        instrument_role: str | None = None,
        instrument_channel: str | None = None,
        uut_pin: str | None = None,
        site: str | None = None,
    ):
        """Query channel data.

        A name read through several wirings is several streams; the name returns
        every one. ``instrument_role``, ``instrument_channel``, ``uut_pin`` and ``site``
        (the producing site of a multi-site launch) narrow it (``uut_pin=`` empty selects
        the stream with no pin, ``site=`` empty the streams outside a multi-site launch).
        """
        from testerkit.mcp.tools import channels_query

        return channels_query(
            channel_id,
            session_id=session_id,
            since=since,
            until=until,
            last_n=last_n,
            max_points=max_points,
            instrument_role=instrument_role,
            instrument_channel=instrument_channel,
            uut_pin=uut_pin,
            site=site,
            data_dir=data_dir,
        )

    # -------------------------------------------------------------------------
    # Parts & Stations
    # -------------------------------------------------------------------------

    @router.get("/parts", response_model=PartsListResponse)
    def list_parts():
        """List every part file: the parts that loaded and the files that did not."""
        return list_parts_response()

    @router.get("/parts/{part_id}", response_model=PartResponse)
    def get_part(part_id: str):
        """Get a part specification by ID."""
        from testerkit.store import get_part as store_get_part

        part = store_get_part(part_id)
        if not part:
            raise HTTPException(status_code=404, detail=f"Part '{part_id}' not found")
        return definition_response(PartResponse, "part", part)

    @router.get(
        "/parts/{part_id}/requirements",
        response_model=PartRequirementsResponse,
    )
    def get_part_requirements(part_id: str):
        """Get required capabilities for a part."""
        from testerkit.matching.service import get_required_capabilities
        from testerkit.store import get_part as store_get_part

        part = store_get_part(part_id)
        if not part:
            raise HTTPException(status_code=404, detail=f"Part '{part_id}' not found")
        reqs = get_required_capabilities(part)
        return {
            "part_id": part_id,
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
    def get_sequence(name: str):
        """Get a sequence by id."""
        from testerkit.store import get_sequence as store_get_sequence

        sequence = store_get_sequence(name)
        if not sequence:
            raise HTTPException(status_code=404, detail=f"Sequence '{name}' not found")
        return with_id(SequenceResponse, sequence)

    @router.get("/fixtures", response_model=FixturesListResponse)
    def list_all_fixtures():
        """List every fixture file: the fixtures that loaded and the files that did not."""
        return list_fixtures_response()

    @router.get("/fixtures/{fixture_id}", response_model=FixtureResponse)
    def get_fixture(fixture_id: str):
        """Get a fixture by id."""
        from testerkit.store import get_fixture as store_get_fixture

        fixture = store_get_fixture(fixture_id)
        if not fixture:
            raise HTTPException(status_code=404, detail=f"Fixture '{fixture_id}' not found")
        return definition_response(FixtureResponse, "fixture", fixture)

    @router.get("/profiles", response_model=ProfilesListResponse)
    def list_all_profiles(test_phase: str | None = None, sequence: str | None = None):
        """List every profile: the profiles that loaded and the ones that did not.

        ``test_phase`` and ``sequence`` keep only the profiles with that phase / sequence.
        """
        return list_profiles_response(test_phase=test_phase, sequence=sequence)

    @router.get("/profiles/{profile_id}", response_model=ProfileDetail)
    def get_profile(profile_id: str):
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
    def get_station(station_id: str):
        """Get a station configuration by ID."""
        from testerkit.store import get_station as store_get_station

        config = store_get_station(station_id)
        if not config:
            raise HTTPException(status_code=404, detail=f"Station '{station_id}' not found")
        return definition_response(StationResponse, "station", config)

    @router.get(
        "/stations/{station_id}/capabilities",
        response_model=StationCapabilitiesResponse,
    )
    def get_station_capabilities(station_id: str):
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
            "station_id": station_id,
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
    def match_capabilities(part_definition: str, station_definition: str | None = None):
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
    def get_catalog_entry(id: str):
        """Get an instrument definition by type or ID."""
        from testerkit.store import get_catalog_entry as store_get_catalog_entry

        result = store_get_catalog_entry(id)
        if not result:
            raise HTTPException(status_code=404, detail=f"Instrument definition '{id}' not found")
        return definition_response(InstrumentResponse, "instrument", result)

    @router.get("/assets", response_model=AssetsResponse)
    def list_assets():
        """List asset records (physical copies of instruments, fixtures, stations) and those
        that did not load."""
        return list_assets_response()

    @router.get("/assets/{asset_id}", response_model=AssetRow)
    def get_asset(asset_id: str):
        """Get an asset by file name, or by serial number when only one asset has it."""
        # An ambiguous serial, or an asset that does not load, raises a ConfigError: the
        # route class answers it with the 422 problem object.
        result = store_get_asset(asset_id)
        if not result:
            raise HTTPException(status_code=404, detail=f"Asset '{asset_id}' not found")
        return asset_row(result)

    # -------------------------------------------------------------------------
    # Manufacturing-test analytics
    # -------------------------------------------------------------------------

    @router.get(
        "/metrics/summary",
        response_model=MetricsResponse,
        response_class=ORJSONResponse,
    )
    def metrics_summary(
        uut_part_number: str | None = None,
        station_hostname: str | None = None,
        uut_lot_number: str | None = None,
        test_phase: str | None = None,
        since: str | None = None,
        until: str | None = None,
        period: str = "day",
    ):
        """Yield summary — FPY, final yield, RTY, DPMO, DPPM per (part, station, phase, period)."""
        with _measurements_query() as q:
            return {
                "data": [
                    r.model_dump()
                    for r in q.yield_summary(
                        part=uut_part_number,
                        station=station_hostname,
                        lot=uut_lot_number,
                        phase=test_phase,
                        since=since,
                        until=until,
                        period=period,
                    )
                ]
            }

    @router.get(
        "/metrics/pareto",
        response_model=MetricsResponse,
        response_class=ORJSONResponse,
    )
    def metrics_pareto(
        uut_part_number: str | None = None,
        station_hostname: str | None = None,
        uut_lot_number: str | None = None,
        test_phase: str | None = None,
        since: str | None = None,
        until: str | None = None,
        top_n: int = 10,
    ):
        """Top failure modes (DuckDB SQL)."""
        with _measurements_query() as q:
            return {
                "data": [
                    r.model_dump()
                    for r in q.pareto(
                        part=uut_part_number,
                        station=station_hostname,
                        lot=uut_lot_number,
                        phase=test_phase,
                        since=since,
                        until=until,
                        top_n=top_n,
                    )
                ]
            }

    @router.get(
        "/metrics/ppk",
        response_model=MetricsResponse,
        response_class=ORJSONResponse,
    )
    def metrics_ppk(
        uut_part_number: str | None = None,
        station_hostname: str | None = None,
        uut_lot_number: str | None = None,
        test_phase: str | None = None,
        since: str | None = None,
        until: str | None = None,
        min_samples: int = 10,
    ):
        """Process performance (DuckDB SQL)."""
        with _measurements_query() as q:
            return {
                "data": [
                    r.model_dump()
                    for r in q.ppk(
                        part=uut_part_number,
                        station=station_hostname,
                        lot=uut_lot_number,
                        phase=test_phase,
                        since=since,
                        until=until,
                        min_samples=min_samples,
                    )
                ]
            }

    @router.get(
        "/metrics/trend",
        response_model=MetricsResponse,
        response_class=ORJSONResponse,
    )
    def metrics_trend(
        uut_part_number: str | None = None,
        station_hostname: str | None = None,
        uut_lot_number: str | None = None,
        test_phase: str | None = None,
        since: str | None = None,
        until: str | None = None,
        period: str = "day",
    ):
        """Yield trend (DuckDB SQL)."""
        with _measurements_query() as q:
            return {
                "data": [
                    r.model_dump()
                    for r in q.trend(
                        part=uut_part_number,
                        station=station_hostname,
                        lot=uut_lot_number,
                        phase=test_phase,
                        since=since,
                        until=until,
                        period=period,
                    )
                ]
            }

    @router.get(
        "/metrics/retest",
        response_model=MetricsResponse,
        response_class=ORJSONResponse,
    )
    def metrics_retest(
        uut_part_number: str | None = None,
        station_hostname: str | None = None,
        uut_lot_number: str | None = None,
        test_phase: str | None = None,
        since: str | None = None,
        until: str | None = None,
        period: str = "day",
    ):
        """Retest rates (DuckDB SQL)."""
        with _measurements_query() as q:
            return {
                "data": [
                    r.model_dump()
                    for r in q.retest(
                        part=uut_part_number,
                        station=station_hostname,
                        lot=uut_lot_number,
                        phase=test_phase,
                        since=since,
                        until=until,
                        period=period,
                    )
                ]
            }

    @router.post(
        "/metrics/input-set-cells",
        response_model=InputSetCellsResponse,
        response_class=ORJSONResponse,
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
        response_class=ORJSONResponse,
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
        response_class=ORJSONResponse,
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
        response_class=ORJSONResponse,
    )
    def metrics_input_sets(identity: MeasurementIdentity):
        """The input sets seen on one measurement identity: each one's ``input_set_code`` (as a
        cell carries it) and its full canonical set, a JSON list of input entries."""
        with _measurements_query() as q:
            return {"data": [r.model_dump(mode="json") for r in q.input_sets(identity)]}

    @router.get(
        "/metrics/measurement-identities",
        response_model=MeasurementIdentitiesResponse,
        response_class=ORJSONResponse,
    )
    def metrics_measurement_identities(
        uut_part_number: str | None = None,
        station_hostname: str | None = None,
        measurement_name: str | None = None,
        step_path: str | None = None,
        name_contains: str | None = None,
        cursor: str | None = None,
        limit: int = Query(FIND_PAGE_DEFAULT, ge=1),
    ):
        """The measurement identities (step, name, characteristic ID, pin) seen on each part
        and station, narrowed (AND) to ``uut_part_number``, ``station_hostname``,
        ``measurement_name`` and ``step_path`` (each exact) and ``name_contains`` (a
        case-insensitive substring of the step path or the measurement name) when given. A
        page of ``limit`` (50 by default, at most 100; a larger value is clamped and the
        answer's ``limit`` says so) after ``cursor``, with the ``total`` and, when more remain,
        an opaque ``next_cursor`` (pass it back as ``cursor``) and a ``hint`` to narrow down. The
        empty text for ``uut_part_number`` or ``station_hostname`` matches identities seen with
        none."""
        with _measurements_query() as q:
            try:
                page = find_identities(
                    q,
                    part=uut_part_number,
                    station=station_hostname,
                    measurement_name=measurement_name,
                    step_path=step_path,
                    name_contains=name_contains,
                    limit=limit,
                    cursor=cursor,
                )
            except MeasurementRefusal as refusal:
                return _refusal_response(refusal.body)
        return page.model_dump(mode="json")

    @router.post(
        "/metrics/measurement-view",
        response_model=MeasurementViewResponse,
        response_model_exclude_none=True,
        response_class=ORJSONResponse,
    )
    def metrics_measurement_view(request: MeasurementViewRequest):
        """One measurement named by ``measurement_name`` (plus ``step_path``,
        ``characteristic``, ``uut_pin`` when the name is shared; an ambiguous or unknown name
        is a 422 listing the candidates) summarized for an agent: totals, then the worst
        conditions (``by="condition"``, ``offset`` pages them) or the days (``by="day"``;
        weeks over 120 days), at most about 16 KB. ``where`` chooses input sets by value."""
        with _measurements_query() as q:
            try:
                return {"data": measurement_view(q, request)}
            except MeasurementRefusal as refusal:
                return _refusal_response(refusal.body)

    @router.post(
        "/metrics/measurement-rows",
        response_model=MeasurementRowsResult,
        response_model_exclude={"data": {"__all__": {"file_path"}}},
        response_class=ORJSONResponse,
    )
    def metrics_measurement_rows(request: MeasurementRowsRequest):
        """The raw readings of the input sets named by ``where``, ``input_set_code`` or
        ``cell`` for one measurement named as in ``/metrics/measurement-view``, one page
        (``limit``: 50 by default, at most 100, a larger value is clamped) after ``cursor``, with
        the ``total`` and, when more remain, an opaque ``next_cursor`` (pass it back as
        ``cursor``) and a ``hint`` to narrow down."""
        with _measurements_query() as q:
            try:
                result = measurement_rows(q, request)
            except MeasurementRefusal as refusal:
                return _refusal_response(refusal.body)
            return result.model_dump(mode="json", exclude={"data": {"__all__": {"file_path"}}})

    @router.get(
        "/metrics/station-day-label",
        response_model=StationDayLabelResponse,
        response_class=ORJSONResponse,
    )
    def metrics_station_day_label(
        uut_part_number: Annotated[list[str] | None, Query()] = None,
        station_hostname: Annotated[list[str] | None, Query()] = None,
        since: str | None = None,
        until: str | None = None,
    ):
        """The label for the station days of the runs of ``uut_part_number`` and
        ``station_hostname`` (each repeatable, as ``?station_hostname=a&station_hostname=b``;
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
                part=uut_part_number, station=station_hostname, since=since, until=until
            )
            return {"data": label.model_dump()}

    @router.post(
        "/metrics/input-set-values",
        response_model=InputSetValuesResponse,
        response_model_exclude={"data": {"__all__": {"file_path"}}},
        response_class=ORJSONResponse,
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
        response_class=ORJSONResponse,
    )
    def metrics_time_loss(
        uut_part_number: str | None = None,
        station_hostname: str | None = None,
        uut_lot_number: str | None = None,
        test_phase: str | None = None,
        since: str | None = None,
        until: str | None = None,
        period: str = "day",
    ):
        """Time lost to failures/errors (DuckDB SQL)."""
        with _measurements_query() as q:
            return {
                "data": [
                    r.model_dump()
                    for r in q.time_loss(
                        part=uut_part_number,
                        station=station_hostname,
                        lot=uut_lot_number,
                        phase=test_phase,
                        since=since,
                        until=until,
                        period=period,
                    )
                ]
            }

    # -------------------------------------------------------------------------
    # MCP parity endpoints (testerkit_discover, testerkit_open, testerkit_schema, save)
    # -------------------------------------------------------------------------

    @router.get("/discover", response_model=GenericObjectResponse)
    def discover_instruments(protocols: list[str] | None = None):
        """Scan for connected instruments across all protocols.

        HTTP equivalent of the testerkit_discover MCP tool.
        """
        from testerkit.mcp.tools import discover_tool

        return _tool_reply(discover_tool(protocols))

    @router.get("/open", response_model=GenericObjectResponse)
    def open_entity(type: str, id: str, base_url: str = "http://localhost:8000"):
        """Get URL to view/edit an entity in the browser UI.

        HTTP equivalent of the testerkit_open MCP tool.
        """
        from testerkit.mcp.tools import open_tool

        return _tool_reply(open_tool(type, id, base_url))

    @router.get("/schema/{yaml_type}", response_model=GenericObjectResponse)
    def get_yaml_schema(yaml_type: str):
        """Get JSON Schema for a TesterKit YAML file type.

        HTTP equivalent of the testerkit_schema MCP tool.
        """
        from testerkit.mcp.tools import schema_tool

        return _tool_reply(schema_tool(yaml_type))

    @router.post("/save/{entity_type}/{entity_id}", response_model=GenericObjectResponse)
    def save_entity(entity_type: str, entity_id: str, request: SaveRequest):
        """Create or update an entity (station, part, sequence, fixture, etc.).

        HTTP equivalent of testerkit_project(action='save', ...) MCP tool action.
        Returns validation errors if content does not match the schema.
        """
        from testerkit.mcp.tools import testerkit_tool

        result = testerkit_tool(
            action="save",
            type=entity_type,
            id=entity_id,
            content=request.content,
            project=request.project,
        )
        result = _tool_reply(result)
        if isinstance(result, dict) and result.get("success") is False:
            raise HTTPException(
                status_code=422,
                detail=result.get("error") or result.get("errors") or str(result),
            )
        return result

    @router.get("/read", response_model=GenericObjectResponse)
    def read_file(path: str, project: str | None = None):
        """Read a project file or template.

        HTTP equivalent of testerkit_project(action='read', ...) MCP tool action.
        Use path='template:test' to get the test file template.
        """
        from testerkit.mcp.tools import testerkit_tool

        result = testerkit_tool(action="read", path=path, project=project)
        return _tool_reply(result)

    @router.post("/new/{entity_type}", response_model=GenericObjectResponse)
    def new_entity(entity_type: str, request: NewRequest):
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
                project=request.project,
            )
        )

    @router.get("/validate", response_model=GenericObjectResponse)
    def validate_file(path: str, project: str | None = None):
        """Validate a project file or folder, as ``testerkit validate --json`` does.

        HTTP equivalent of testerkit_project(action='validate', ...) MCP tool action.
        """
        from testerkit.mcp.tools import testerkit_tool

        return _tool_reply(testerkit_tool(action="validate", path=path, project=project))

    @router.get("/enum/{abbrev}", response_model=GenericObjectResponse)
    def lookup_enum(abbrev: str):
        """Resolve a datasheet abbreviation to its MeasurementFunction enum value(s).

        HTTP equivalent of testerkit_project(action='lookup_enum', id=abbrev) MCP tool action.
        Example: GET /enum/FRES → resistance_4w
        """
        from testerkit.mcp.tools import testerkit_tool

        return _tool_reply(testerkit_tool(action="lookup_enum", id=abbrev))

    @router.get("/enum-reference", response_model=GenericObjectResponse)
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

    # Add API routes
    api_router = create_api_router()
    app.include_router(api_router)
    register_problem_handlers(app)

    # Eagerly acquire the data daemons and bridge live channel data —
    # same call ``testerkit.ui._asgi`` makes for the ``--reload`` path, so
    # both entrypoints behave identically (#59-3).
    warm_data_daemons()

    # Diagnostic thread count logger — tracks the slow-leak pattern
    return app
