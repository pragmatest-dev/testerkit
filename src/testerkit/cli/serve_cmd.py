"""Operator UI server command."""

from __future__ import annotations

from pathlib import Path

import click

from testerkit.cli.root import main
from testerkit.models.names_and_units import find_project_root
from testerkit.serve_state import clear_serve_state, write_serve_state

_PKG_ROOT = Path(__file__).resolve().parent.parent


@main.command()
@click.option("--host", default="127.0.0.1", help="Host to bind to")
@click.option("--port", default=8000, help="Port to bind to")
@click.option("--reload", is_flag=True, help="Enable auto-reload for development")
def serve(host: str, port: int, reload: bool):
    """Start the operator UI server."""
    # Launches read this file to link a run's live page; it goes when the server does.
    write_serve_state(host, port)
    try:
        _run_server(host, port, reload)
    finally:
        clear_serve_state()


def _run_server(host: str, port: int, reload: bool) -> None:
    if reload:
        import uvicorn

        testerkit_pkg = _PKG_ROOT
        project_pages = (find_project_root(Path.cwd()) or Path.cwd()) / "ui"
        uvicorn.run(
            "testerkit.ui._asgi:app",
            host=host,
            port=port,
            reload=True,
            reload_dirs=[str(d) for d in (testerkit_pkg, project_pages) if d.is_dir()],
            reload_includes=["*.py", "*.yaml"],
            log_level="warning",
            timeout_graceful_shutdown=2,
        )
    else:
        from nicegui import ui

        from testerkit.api.app import create_app
        from testerkit.ui.custom import load_project_pages

        create_app()
        load_project_pages(find_project_root(Path.cwd()) or Path.cwd())
        # ``timeout_graceful_shutdown=2`` makes Ctrl+C exit within ~2s
        # even when WebSocket clients are still connected. Without it,
        # uvicorn waits indefinitely for connections to close.
        ui.run(
            host=host,
            port=port,
            reload=False,
            title="TesterKit",
            favicon=_PKG_ROOT / "ui" / "static" / "branding" / "favicon-32.png",
            timeout_graceful_shutdown=2,
        )
