"""The prompt queue an MCP server hosts for the runs it launches.

``testerkit serve`` hosts the queue of the runs it launches; an MCP server does the same,
so a run an agent starts asks its questions of that agent and needs no ``testerkit serve``
(Y218 (82)). The queue is the ``/api/dialogs`` routes on 127.0.0.1, an OS-chosen port, in a
daemon thread of its own, started at the first ``testerkit_run``. It accepts only prompts
of runs this server launched (Y218 (84)).
"""

from __future__ import annotations

import os
import socket
import threading
import time

import uvicorn
from fastapi import Depends, FastAPI

from testerkit.api.app import API_PREFIX, register_problem_handlers, reject_unknown_query_parameters
from testerkit.api.dialogs.manager import get_dialog_manager
from testerkit.api.dialogs.routes import dialog_router

_lock = threading.Lock()
_url: str | None = None


def ensure_dialog_host() -> str:
    """Start this process's prompt queue if it is not running; return its address.

    The address becomes this process's ``TESTERKIT_API_URL``, which the runs it launches
    inherit (replacing a stale value from the shell).

    Raises:
        RuntimeError: the queue did not come up.
    """
    global _url
    with _lock:
        if _url is None:
            get_dialog_manager()  # this process's own queue, made before the address is set
            _url = _start()
        os.environ["TESTERKIT_API_URL"] = _url
        return _url


def _start() -> str:
    app = FastAPI(dependencies=[Depends(reject_unknown_query_parameters)])
    app.include_router(dialog_router(), prefix=API_PREFIX)
    register_problem_handlers(app)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    # No access log and no logging config: stdout is the MCP protocol.
    config = uvicorn.Config(
        app, log_config=None, access_log=False, log_level="warning", ws="none", lifespan="off"
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, name="testerkit-prompt-queue", daemon=True
    )
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            raise RuntimeError("The prompt queue of this MCP server did not start.")
        time.sleep(0.01)
    return f"http://127.0.0.1:{port}"
