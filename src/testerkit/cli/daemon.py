"""The ``service`` commands: status, stop and restart of the background services."""

from __future__ import annotations

from pathlib import Path

import click

from testerkit.cli._common import add_renamed, argument
from testerkit.cli.root import main
from testerkit.data._services import service_managers


def _resolve_daemon_dirs(
    targets: tuple[str, ...] | None,
    *,
    all_flag: bool,
) -> list[tuple[str, Path]]:
    """Resolve user-specified targets to ``[(label, dir), ...]``, in the order to stop them.

    With ``--all`` (or no targets), every service of the configured ``data_dir``. Targets
    can be the labels themselves or absolute directory paths to operate on a non-default
    project.
    """
    from testerkit.data.data_dir import resolve_data_dir

    data_dir = Path(resolve_data_dir())
    canonical = {name: data_dir / name for name in service_managers()}
    if not targets or all_flag:
        return list(canonical.items())
    out: list[tuple[str, Path]] = []
    for t in targets:
        if t in canonical:
            out.append((t, canonical[t]))
        else:
            p = Path(t).resolve()
            out.append((p.name, p))
    order = list(canonical)
    return sorted(out, key=lambda row: order.index(row[0]) if row[0] in order else len(order))


def _manager_for(label: str, daemon_dir: Path):
    """Return the ``DaemonManager`` instance for a daemon-dir label."""
    managers = service_managers()
    # A directory named otherwise is taken for an events one.
    return managers.get(label, managers["events"])(daemon_dir)


@main.group("service")
def daemon_group():
    """Manage TesterKit background services (runs / events / channels / files)."""
    pass


add_renamed(main, "daemon", "service")


@daemon_group.command("status")
def daemon_status() -> None:
    """Show running services, their PIDs, refs, and locations.

    Reads the per-service state file directly. No service contact
    required — works even if a service is unreachable but its state
    file is still on disk (in which case the listed PID may be
    dead; check with ``ps`` if in doubt).
    """
    rows = _resolve_daemon_dirs((), all_flag=True)
    click.echo(f"{'service':<10} {'pid':<8} {'alive':<6} {'refs':<5} location")
    click.echo("-" * 80)
    for label, daemon_dir in rows:
        if not daemon_dir.exists():
            click.echo(f"{label:<10} {'-':<8} {'-':<6} {'-':<5} (no dir)")
            continue
        mgr = _manager_for(label, daemon_dir)
        state = mgr.read_state()
        pid = state.get("pid")
        alive = mgr.running() is not None
        refs = len(state.get("refs", []) or [])
        loc = state.get("location", "")
        pid_str = str(pid) if pid is not None else "-"
        alive_str = "yes" if alive else ("no" if pid is not None else "-")
        click.echo(f"{label:<10} {pid_str:<8} {alive_str:<6} {refs:<5} {loc}")


@daemon_group.command("restart")
@argument("targets", nargs=-1, help="Services to restart, such as runs, events, channels or files.")
@click.option("--all", "all_flag", is_flag=True, help="Restart every service under the project")
def daemon_restart(targets: tuple[str, ...], all_flag: bool) -> None:
    """Restart selected services (SIGTERM the running process; respawn on next access).

    Use after editing service code while ``testerkit serve --reload``
    is running, or after bumping ``_SCHEMA_VERSION`` so the schema
    rebuild path runs at the next acquire.

    Targets can be ``runs`` / ``events`` / ``channels`` / ``files``
    (resolved against the configured ``data_dir``) or absolute directory
    paths. With ``--all`` or no targets, restarts all of them.
    """
    rows = _resolve_daemon_dirs(targets, all_flag=all_flag)
    for label, daemon_dir in rows:
        if not daemon_dir.exists():
            click.echo(f"[{label}] no directory at {daemon_dir} — skipped")
            continue
        mgr = _manager_for(label, daemon_dir)
        try:
            mgr.force_restart()
        except Exception as exc:  # noqa: BLE001 — operator command, surface and keep going
            click.echo(f"[{label}] restart failed: {exc}")
            continue
        click.echo(f"[{label}] restarted (next acquire spawns fresh)")


@daemon_group.command("stop")
@argument("targets", nargs=-1, help="Services to stop, such as runs, events, channels or files.")
@click.option("--all", "all_flag", is_flag=True, help="Stop every service under the project")
def daemon_stop(targets: tuple[str, ...], all_flag: bool) -> None:
    """Stop selected services without respawning.

    Same kill semantics as ``restart`` (SIGTERM the pid in state,
    SIGKILL after grace), but doesn't trigger a respawn. The next
    actual ``acquire()`` from a UI / CLI / test will lazily spawn
    a fresh service when needed.
    """
    rows = _resolve_daemon_dirs(targets, all_flag=all_flag)
    for label, daemon_dir in rows:
        if not daemon_dir.exists():
            click.echo(f"[{label}] no directory at {daemon_dir} — skipped")
            continue
        mgr = _manager_for(label, daemon_dir)
        service = mgr.running()
        if service is None:
            click.echo(f"[{label}] not running")
            continue
        try:
            mgr._kill_daemon(service)  # noqa: SLF001 — operator-side use of internal helper
            mgr.cleanup_state_files(service.pid)
        except Exception as exc:  # noqa: BLE001
            click.echo(f"[{label}] stop failed: {exc}")
            continue
        click.echo(f"[{label}] stopped (pid {service.pid})")
