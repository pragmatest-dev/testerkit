"""Operator questions from the terminal: ``testerkit dialogs list`` and ``dialogs answer``.

A run waiting on an operator question shows here, whichever process started it. An answer is
offered on the event log; the asking run takes the first valid one (Y218 (107)).
"""

from __future__ import annotations

import json

import click

from testerkit.api.dialogs.service import DialogError, list_dialogs, respond_to_dialog
from testerkit.api.models import DialogRespondRequest
from testerkit.cli._common import argument
from testerkit.cli.root import main
from testerkit.data.data_dir import resolve_data_dir
from testerkit.prompts.relay import OpenDialog


@main.group()
def dialogs():
    """Operator questions that runs are waiting on."""
    pass


def _describe(dialog: OpenDialog) -> str:
    where = f" (step {dialog.step_name})" if dialog.step_name else ""
    lines = [f"{dialog.id}  [{dialog.type}] {dialog.title}: {dialog.message}{where}"]
    if dialog.choices:
        lines.extend(f"    {index}: {choice}" for index, choice in enumerate(dialog.choices))
    if dialog.input_type == "number":
        lines.append("    answer with a number: --value N")
    if dialog.suggestions:
        lines.append(f"    recent values: {', '.join(dialog.suggestions)}")
    return "\n".join(lines)


@dialogs.command("list")
@click.option("--run", "run_id", default=None, help="Only this run's questions (full run id)")
@click.option("--session", "session_id", default=None, help="Only this session's questions")
@click.option("--data-dir", default=None, help="Results directory")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def dialogs_list(run_id: str | None, session_id: str | None, data_dir: str | None, as_json: bool):
    """List the questions runs are waiting on.

    Example:
        testerkit dialogs list
    """
    try:
        listing = list_dialogs(run_id, session_id, data_dir=resolve_data_dir(data_dir))
    except DialogError as exc:
        raise click.ClickException(exc.detail) from None
    if as_json:
        click.echo(json.dumps(listing.model_dump(mode="json"), indent=2))
        return
    if not listing.dialogs:
        click.echo(
            "No open questions. A run waiting on an operator shows here; "
            "start one with `pytest` or `testerkit serve`."
        )
        return
    for dialog in listing.dialogs:
        click.echo(_describe(dialog))


@dialogs.command("answer")
@argument("dialog_id", help="Id of the prompt, as `testerkit dialogs list` shows it.")
@click.option("--confirm", "confirmed", is_flag=True, help="Answer a confirm question: continue")
@click.option("--choice", type=int, default=None, help="Answer a choice question: its index")
@click.option("--value", default=None, help="Answer an input question: the text or number")
@click.option("--cancel", "cancelled", is_flag=True, help="Cancel the question (ends the run)")
@click.option(
    "--as-agent",
    "as_agent",
    is_flag=True,
    help="This is an agent's own answer (accepted only with mock instruments)",
)
@click.option("--data-dir", default=None, help="Results directory")
def dialogs_answer(
    dialog_id: str,
    confirmed: bool,
    choice: int | None,
    value: str | None,
    cancelled: bool,
    as_agent: bool,
    data_dir: str | None,
):
    """Offer an answer to an open question (an id, or the start of one).

    The asking run takes the first valid answer, so run `testerkit dialogs list` afterwards
    to see whether the question closed.

    Example:
        testerkit dialogs answer 3f2a --confirm
    """
    folder = resolve_data_dir(data_dir)
    matches = [d for d in list_dialogs(data_dir=folder).dialogs if str(d.id).startswith(dialog_id)]
    if not matches:
        raise click.ClickException("No open question has that id; see `testerkit dialogs list`.")
    if len(matches) > 1:
        raise click.ClickException(f"{len(matches)} open questions start with {dialog_id!r}.")
    request = DialogRespondRequest(
        confirmed=confirmed,
        choice=choice,
        value=value,
        cancelled=cancelled,
        answered_by="agent" if as_agent else "operator",
    )
    try:
        respond_to_dialog(str(matches[0].id), request, data_dir=folder)
    except DialogError as exc:
        raise click.ClickException(exc.detail) from None
    click.echo(
        "Answer offered. The run takes the first valid one; "
        "`testerkit dialogs list` shows if it closed."
    )
