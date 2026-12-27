"""The runtime file ``testerkit serve`` leaves while it runs: where it listens.

A launch reads it to link the run's live page (``<serve>/live/{run_id}``). The file holds
the host, port and pid of the serve process, and the folder of the project it serves, under
TesterKit's home directory; serve
removes it on exit, and a file whose pid is gone (a killed serve) is ignored.
"""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, ValidationError

from testerkit.data._daemon_lifecycle import _pid_alive
from testerkit.data.data_dir import _global_home

SERVE_STATE_FILENAME = "serve.json"

#: A server bound to every interface is reached on the loopback address from this machine.
_WILDCARD_HOSTS = frozenset({"0.0.0.0", "::", ""})  # noqa: S104


class ServeState(BaseModel):
    """Where a running ``testerkit serve`` listens."""

    host: str
    port: int
    pid: int
    project: str | None = None

    @property
    def url(self) -> str:
        """The base URL of the operator UI, from this machine."""
        host = "127.0.0.1" if self.host in _WILDCARD_HOSTS else self.host
        if ":" in host:
            host = f"[{host}]"
        return f"http://{host}:{self.port}"


def _path() -> Path:
    return _global_home() / SERVE_STATE_FILENAME


def write_serve_state(host: str, port: int, project: Path | None = None) -> None:
    """Record this process as the running ``testerkit serve``."""
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    served = str(project.resolve()) if project else None
    state = ServeState(host=host, port=port, pid=os.getpid(), project=served)
    path.write_text(state.model_dump_json())


def clear_serve_state() -> None:
    """Remove the file if this process wrote it."""
    state = _read()
    if state is not None and state.pid == os.getpid():
        _path().unlink(missing_ok=True)


def _read() -> ServeState | None:
    try:
        return ServeState.model_validate_json(_path().read_text())
    except (OSError, ValidationError):
        return None


def running_serve() -> ServeState | None:
    """The ``testerkit serve`` running on this machine now, else None."""
    state = _read()
    return state if state is not None and _pid_alive(state.pid) else None


def live_url(run_id: str) -> str | None:
    """The live page of *run_id* on the running serve, else None."""
    state = running_serve()
    return f"{state.url}/live/{run_id}" if state else None
