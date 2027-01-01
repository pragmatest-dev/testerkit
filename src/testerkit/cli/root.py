"""TesterKit command-line interface."""

from __future__ import annotations

from typing import Any

import click

from testerkit import __version__
from testerkit.cli._common import add_import_folders
from testerkit.config_errors import ConfigError
from testerkit.data._daemon_lifecycle import TesterKitUpdatedError
from testerkit.data.index_wait import COMMAND, IndexNotReadyError, using


class _ConfigAwareGroup(click.Group):
    """A definition file that does not load ends any command the same way: its ``ConfigError``
    (file, field, problem, fix) on stderr and exit code 1, never a traceback. So does an index
    that is not ready. A command waits for an index with a line on stderr."""

    def invoke(self, ctx: click.Context) -> Any:
        try:
            with using(COMMAND):
                return super().invoke(ctx)
        except (ConfigError, IndexNotReadyError, TesterKitUpdatedError) as exc:
            click.echo(str(exc), err=True)
            raise SystemExit(1) from exc


@click.group(cls=_ConfigAwareGroup)
@click.version_option(version=__version__, prog_name="testerkit")
def main():
    """TesterKit hardware test platform."""
    add_import_folders()
