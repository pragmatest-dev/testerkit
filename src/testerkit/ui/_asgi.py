"""ASGI app entry point for uvicorn auto-reload support.

When ``testerkit serve --reload`` is used, uvicorn watches for file changes and
restarts the worker process.  On each restart the worker re-imports this module
which:

1. Imports ``nicegui`` (creating a fresh ``core.app``).
2. Imports all UI pages (``@ui.page`` decorators register routes on ``core.app``).
3. Adds the FastAPI API router.
4. Calls ``add_run_config()`` so the NiceGUI lifespan check passes.
5. Adds standard middleware that ``ui.run()`` normally applies.

The exported ``app`` is the NiceGUI ASGI application ready for uvicorn.
"""

from __future__ import annotations

import inspect
import sys
import time
from pathlib import Path


def _log(msg: str) -> None:
    sys.stderr.write(msg + "\n")
    sys.stderr.flush()


_start = time.perf_counter()
_log(f"[ASGI] Starting reload at {time.strftime('%H:%M:%S')}")

from fastapi.middleware.gzip import GZipMiddleware  # noqa: E402

_log(f"[ASGI] +{(time.perf_counter() - _start) * 1000:.0f}ms - fastapi imported")

from nicegui import core  # noqa: E402

_log(f"[ASGI] +{(time.perf_counter() - _start) * 1000:.0f}ms - nicegui.core imported")

from nicegui.middlewares import RedirectWithPrefixMiddleware, SetCacheControlMiddleware  # noqa: E402, I001

_log(f"[ASGI] +{(time.perf_counter() - _start) * 1000:.0f}ms - middlewares imported")

# Register UI pages on core.app (side-effect imports)
import testerkit.ui.app  # noqa: F401, E402  # pyright: ignore[reportUnusedImport]

_log(f"[ASGI] +{(time.perf_counter() - _start) * 1000:.0f}ms - testerkit.ui.app imported")

from testerkit.api.app import create_api_router, register_problem_handlers  # noqa: E402
from testerkit.api.serve_stop import wait_for_runs_on_stop  # noqa: E402
from testerkit.data.index_wait import SCREEN, set_default_policy  # noqa: E402

_log(f"[ASGI] +{(time.perf_counter() - _start) * 1000:.0f}ms - api router imported")

# Add API routes
core.app.include_router(create_api_router())
register_problem_handlers(core.app)
core.app.on_startup(wait_for_runs_on_stop)

from testerkit.models.names_and_units import project_folder  # noqa: E402
from testerkit.ui.custom import load_project_pages  # noqa: E402

set_default_policy(SCREEN)  # a page shows what has been read; an API request sets its own wait
load_project_pages(project_folder() or Path.cwd())

# Configure NiceGUI the same way ui.run() would
if not core.app.config.has_run_config:
    run_config = {
        "reload": True,
        "title": "TesterKit",
        "viewport": "width=device-width, initial-scale=1",
        "favicon": Path(__file__).resolve().parent / "static" / "branding" / "favicon-32.png",
        "dark": False,
        "language": "en-US",
        "binding_refresh_interval": 0.1,
        "reconnect_timeout": 3.0,
        "message_history_length": 1000,
        "tailwind": True,
        "prod_js": True,
        "show_welcome_message": True,
        # From NiceGUI 4 on.
        "unocss": None,
        "markdown": False,
    }
    accepted = inspect.signature(core.app.config.add_run_config).parameters
    core.app.config.add_run_config(**{k: v for k, v in run_config.items() if k in accepted})

    # Middleware that ui.run() normally adds
    core.app.add_middleware(GZipMiddleware)
    core.app.add_middleware(RedirectWithPrefixMiddleware)
    core.app.add_middleware(SetCacheControlMiddleware)

app = core.app


def _install_global_exception_handler() -> None:
    """Toast-on-error so a buggy page never takes the server down.

    NicegUI dispatches event handler exceptions through
    ``app.on_exception``; without a handler they bubble to the
    ASGI worker as 500s and (occasionally) escape to the
    terminal as tracebacks. Either way, a single bad lambda in
    one page should not break navigation to other pages.

    The handler:

    * Logs the full traceback to stderr (operators / devs see it).
    * Posts a small ``ui.notify`` "negative" toast to the affected
      browser session — same UX as NiceGUI's built-in
      "Connection lost" banner, just for application errors.

    The toast itself is best-effort: ``ui.notify`` requires an
    active client context. If the exception fires outside a page
    handler (e.g. background thread, timer callback), the notify
    silently no-ops and we just log.
    """
    import logging
    import traceback

    from nicegui import app as nicegui_app
    from nicegui import ui

    logger = logging.getLogger("testerkit.ui")

    def _on_exception(exc: Exception | None = None) -> None:
        # ``exc`` may be None depending on dispatcher; pull from
        # ``sys.exc_info`` as a fallback so we always have *something*
        # to log.
        if exc is None:
            import sys

            _, exc_val, _ = sys.exc_info()
            exc = exc_val if isinstance(exc_val, Exception) else None
        if exc is not None:
            logger.error(
                "UI handler raised %s: %s\n%s",
                type(exc).__name__,
                exc,
                "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
            )
        try:
            label = type(exc).__name__ if exc is not None else "Error"
            ui.notify(
                f"Page error: {label} — see server log for details",
                type="negative",
                position="bottom-right",
                timeout=5000,
            )
        except Exception:  # noqa: BLE001 — toast is best-effort outside client ctx
            pass

    nicegui_app.on_exception(_on_exception)


_install_global_exception_handler()


def _hold_serve_level_daemon_refs() -> None:
    """Delegate to :func:`testerkit.api.app.warm_data_daemons` — the same call the
    default ``create_app()`` entrypoint makes — so ``testerkit serve --reload`` and
    plain ``testerkit serve`` acquire the daemons and establish the channels
    Flight→UI bridge identically (#59-3). See that function for the rationale.
    """
    from testerkit.api.app import warm_data_daemons

    try:
        warm_data_daemons()
    except Exception as exc:  # noqa: BLE001 — best-effort eager acquire
        _log(f"[ASGI] warm_data_daemons failed: {exc}")


if __name__ != "__mp_main__":
    # Only hold daemon refs in the supervisor process, not in every
    # reload worker. Workers are spawned fresh on each code change;
    # acquiring daemons in each worker would re-ingest all parquets
    # on every reload cycle.
    _hold_serve_level_daemon_refs()
_log(f"[ASGI] +{(time.perf_counter() - _start) * 1000:.0f}ms - READY")
