"""Operator prompts from the terminal: ``testerkit prompts list`` and ``prompts answer``.

A run waiting on an operator prompt shows here, whichever process started it. An answer is
offered on the event log; the asking run takes the first valid one (Y218 (107)).
"""

from __future__ import annotations

import json

import click

from testerkit.api.models import PromptAnswerRequest
from testerkit.api.prompts.service import PromptRefused, answer_prompt, list_prompts
from testerkit.cli._common import argument
from testerkit.cli.root import main
from testerkit.data.data_dir import resolve_data_dir
from testerkit.prompts.relay import OpenPrompt


@main.group()
def prompts():
    """Prompts that runs are waiting on."""
    pass


def _describe(prompt: OpenPrompt) -> str:
    where = f" (step {prompt.step_name})" if prompt.step_name else ""
    lines = [f"{prompt.id}  [{prompt.type}] {prompt.title}: {prompt.message}{where}"]
    if prompt.image:
        lines.append(f"    picture: {prompt.image}")
    if prompt.choices:
        lines.extend(f"    {index}: {choice}" for index, choice in enumerate(prompt.choices))
    if prompt.input_type == "number":
        lines.append("    answer with a number: --value N")
    if prompt.suggestions:
        lines.append(f"    recent values: {', '.join(prompt.suggestions)}")
    return "\n".join(lines)


@prompts.command("list")
@click.option("--run", "run_id", default=None, help="Only this run's prompts (full run id)")
@click.option("--session", "session_id", default=None, help="Only this session's prompts")
@click.option("--data-dir", default=None, help="Results directory")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def prompts_list(run_id: str | None, session_id: str | None, data_dir: str | None, as_json: bool):
    """List the prompts runs are waiting on.

    Example:
        testerkit prompts list
    """
    try:
        listing = list_prompts(run_id, session_id, data_dir=resolve_data_dir(data_dir))
    except PromptRefused as exc:
        raise click.ClickException(exc.detail) from None
    if as_json:
        click.echo(json.dumps(listing.model_dump(mode="json"), indent=2))
        return
    if not listing.prompts:
        click.echo(
            "No open prompts. A run waiting on an operator shows here; "
            "start one with `pytest` or `testerkit serve`."
        )
        return
    for prompt in listing.prompts:
        click.echo(_describe(prompt))


@prompts.command("answer")
@argument("prompt_id", help="Id of the prompt, as `testerkit prompts list` shows it.")
@click.option("--confirm", "confirmed", is_flag=True, help="Answer a confirm prompt: continue")
@click.option("--choice", type=int, default=None, help="Answer a choice prompt: its index")
@click.option("--value", default=None, help="Answer a text or number prompt: what you enter")
@click.option("--stop", "stopped", is_flag=True, help="Stop the run that asks")
@click.option("--cancel", "old_cancel", is_flag=True, hidden=True)
@click.option(
    "--as-agent",
    "as_agent",
    is_flag=True,
    help="This is an agent's own answer (refused where the phase needs the operator's)",
)
@click.option("--data-dir", default=None, help="Results directory")
def prompts_answer(
    prompt_id: str,
    confirmed: bool,
    choice: int | None,
    value: str | None,
    stopped: bool,
    old_cancel: bool,
    as_agent: bool,
    data_dir: str | None,
):
    """Offer an answer to an open prompt (an id, or the start of one).

    The asking run takes the first valid answer, so run `testerkit prompts list` afterwards
    to see whether the prompt closed.

    Example:
        testerkit prompts answer 3f2a --confirm
    """
    if old_cancel:
        raise click.UsageError("--cancel is now --stop")
    folder = resolve_data_dir(data_dir)
    matches = [d for d in list_prompts(data_dir=folder).prompts if str(d.id).startswith(prompt_id)]
    if not matches:
        raise click.ClickException("No open prompt has that id; see `testerkit prompts list`.")
    if len(matches) > 1:
        raise click.ClickException(f"{len(matches)} open prompts start with {prompt_id!r}.")
    request = PromptAnswerRequest(
        confirmed=confirmed,
        choice=choice,
        value=value,
        stopped=stopped,
        answered_by="agent" if as_agent else "operator",
    )
    try:
        answer_prompt(str(matches[0].id), request, data_dir=folder)
    except PromptRefused as exc:
        raise click.ClickException(exc.detail) from None
    click.echo(
        "Answer offered. The run takes the first valid one; "
        "`testerkit prompts list` shows if it closed."
    )
