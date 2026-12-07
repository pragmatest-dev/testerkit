"""Operator UI server command."""

from __future__ import annotations

import os
from pathlib import Path

import click

from testerkit.cli.root import main

_PKG_ROOT = Path(__file__).resolve().parent.parent


def _queue_url(host: str, port: int) -> str:
    """The address a run on this machine reaches the server at (a wildcard host is loopback)."""
    if host in ("", "0.0.0.0", "::"):
        host = "127.0.0.1"
    elif ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{port}"


@main.command()
@click.option("--host", default="127.0.0.1", help="Host to bind to")
@click.option("--port", default=8000, help="Port to bind to")
@click.option("--reload", is_flag=True, help="Enable auto-reload for development")
def serve(host: str, port: int, reload: bool):
    """Start the operator UI server."""
    # The runs this server launches ask their prompts here: tell them where (no default).
    os.environ["TESTERKIT_API_URL"] = _queue_url(host, port)
    if reload:
        import uvicorn

        testerkit_pkg = _PKG_ROOT
        uvicorn.run(
            "testerkit.ui._asgi:app",
            host=host,
            port=port,
            reload=True,
            reload_dirs=[str(testerkit_pkg)],
            reload_includes=["*.py", "*.yaml"],
            log_level="warning",
            timeout_graceful_shutdown=2,
        )
    else:
        from nicegui import ui

        from testerkit.api.app import create_app

        create_app()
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
