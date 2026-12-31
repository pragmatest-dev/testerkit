"""Operator UI server command."""

from __future__ import annotations

import errno
import signal
import socket
import sys
from pathlib import Path

import click

from testerkit.cli.root import main
from testerkit.data.index_wait import screens
from testerkit.models.names_and_units import project_folder
from testerkit.renamed import check_renamed_service_variables
from testerkit.serve_state import clear_serve_state, write_serve_state

_PKG_ROOT = Path(__file__).resolve().parent.parent


@main.command()
@click.option(
    "--host",
    default="127.0.0.1",
    help=(
        "Address to listen on. There is no login: anyone who can reach the server can read and "
        "change the project and start runs, so use another address only on a network you trust."
    ),
)
@click.option("--port", type=click.IntRange(0, 65535), default=8000, help="Port to bind to")
@click.option(
    "--reload",
    is_flag=True,
    help="Enable auto-reload for development. An edit restarts the server, which stops its "
    "runs and waits for their cleanup.",
)
def serve(host: str, port: int, reload: bool):
    """Start the operator UI server.

    Stopping it stops the runs it started and waits for their cleanup.
    """
    # Before anything is written or said: the server itself fails only after "ready to go".
    check_renamed_service_variables()
    _check_port(host, port)
    # Launches read this file to link a run's live page; it goes when the server does.
    from testerkit.api.runner import served_project_root  # heavy: loaded only to serve

    write_serve_state(host, port, served_project_root())
    # Said here, once, though --reload starts a process of its own for the server.
    click.echo("testerkit: stopping serve stops its runs and waits for their cleanup")
    try:
        _run_server(host, port, reload)
    finally:
        clear_serve_state()


def _check_port(host: str, port: int) -> None:
    """End the command when the server cannot listen on *host* and *port*."""
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise click.ClickException(
            f"Cannot listen on {host}: {exc.strerror}. Give another address with --host."
        ) from None
    usable, not_here = False, None
    for family, kind, proto, _, address in found:
        try:
            with socket.socket(family, kind, proto) as probe:
                # As the server binds: a port that a stopped server just left is free. On
                # Windows the option would take a port that is in use.
                if sys.platform != "win32":
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                if family == socket.AF_INET6:
                    probe.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                probe.bind(address)
            usable = True
        except OSError as exc:
            # The server leaves out an address this computer doesn't have, such as the IPv6
            # one of localhost, and listens on the others.
            if exc.errno in (errno.EADDRNOTAVAIL, errno.EAFNOSUPPORT):
                not_here = exc
                continue
            if exc.errno == errno.EADDRINUSE:
                problem = f"Port {port} on {host} is in use"
            else:
                problem = f"Cannot listen on {host} port {port}: {exc.strerror}"
            raise click.ClickException(f"{problem}. Give another port with --port.") from None
    if not_here and not usable:
        raise click.ClickException(
            f"Cannot listen on {host}: {not_here.strerror}. Give another address with --host."
        )


def _run_server(host: str, port: int, reload: bool) -> None:
    if reload:
        import uvicorn

        testerkit_pkg = _PKG_ROOT
        # The reloading process knows SIGINT and SIGTERM only: a closed terminal stops it,
        # and with it the server and its runs, as SIGTERM does.
        sighup = getattr(signal, "SIGHUP", None)
        if sighup is not None and signal.getsignal(sighup) == signal.SIG_DFL:
            signal.signal(sighup, lambda *_: signal.raise_signal(signal.SIGTERM))
        project_pages = (project_folder() or Path.cwd()) / "ui"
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
        from nicegui import app, ui

        from testerkit.api.app import create_app
        from testerkit.api.serve_stop import wait_for_runs_on_stop
        from testerkit.ui.custom import load_project_pages

        # A page shows what has been read; a request of the API sets its own wait.
        with screens():
            create_app()
            app.on_startup(wait_for_runs_on_stop)
            load_project_pages(project_folder() or Path.cwd())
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
