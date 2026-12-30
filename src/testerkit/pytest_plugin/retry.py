"""Runner-neutral retry-config translation.

Each runner translates a TesterKit :class:`RetryConfig` to its own retry
primitive — pytest maps to pytest-rerunfailures' ``@pytest.mark.flaky``,
OpenHTF maps to its phase-retry decorator, unittest maps to a custom
loop. The kwarg-mapping for ``flaky`` lives here so the pytest plugin
is a thin call site; the Pydantic model itself owns validation.

Inline decorators pass raw kwargs to ``@pytest.mark.testerkit_retry(...)``
— the runner's plugin runs them through ``RetryConfig.model_validate``
to apply the same constraints (``max_retries >= 0``, ``delay_seconds >= 0``,
no extra fields) that sequence / profile YAML gets at load.
"""

from __future__ import annotations

from typing import Any, Literal

import pytest

from testerkit.data.models import Outcome
from testerkit.execution.step_timeout import SequenceTimeout
from testerkit.execution.verify import is_failed_check
from testerkit.models.test_config import RetryConfig
from testerkit.prompts import PromptStoppedError
from testerkit.pytest_plugin.autouse import note_break


def retry_config_to_flaky_kwargs(config: RetryConfig) -> dict[str, Any]:
    """Translate a :class:`RetryConfig` into ``pytest-rerunfailures`` ``flaky`` kwargs.

    Mapping:

    * ``max_retries=N`` → ``reruns=N`` — both count *additional*
      executions beyond the original; the bases line up directly.
    * ``delay_seconds=S`` → ``reruns_delay=S``.
    * ``when`` has no ``flaky`` equivalent; see :func:`apply_when`.
    * A stop at a prompt (``PromptStoppedError``) is never rerun, nor is a step that a
      sequence's time limit ended (``SequenceTimeout``).
    """
    flaky_kwargs: dict[str, Any] = {
        "reruns": config.max_retries,
        "rerun_except": [PromptStoppedError, SequenceTimeout],
    }
    if config.delay_seconds:
        flaky_kwargs["reruns_delay"] = config.delay_seconds
    return flaky_kwargs


# This attempt's verdict when it is not a pass, and the retry the item's ``flaky`` mark came from.
_VERDICT_KEY: pytest.StashKey[Literal["failed", "errored"]] = pytest.StashKey()
_RETRY_KEY: pytest.StashKey[tuple[RetryConfig, dict[str, Any]]] = pytest.StashKey()


def apply_when(item: pytest.Item, config: RetryConfig, flaky_kwargs: dict[str, Any]) -> None:
    """Narrow *flaky_kwargs* to ``config.when`` and remember the retry on the item."""
    if config.when is not None:

        def verdict_matches() -> bool:
            return item.stash.get(_VERDICT_KEY, None) == config.when

        flaky_kwargs["condition"] = verdict_matches
    item.stash[_RETRY_KEY] = (config, flaky_kwargs)


def note_verdict(item: pytest.Item, verdict: Literal["failed", "errored"]) -> None:
    """Record that this attempt failed or errored; errored outranks failed."""
    if item.stash.get(_VERDICT_KEY, None) != "errored":
        item.stash[_VERDICT_KEY] = verdict


def judge_report(
    item: pytest.Item,
    call: pytest.CallInfo,
    report: pytest.TestReport,
    recorded: Outcome | None,
) -> None:
    """Note what a phase means for retries and ``context.changed``, and have an errored attempt
    that passed retried. A skip is no verdict, but ``context.changed`` counts it as a break.

    *recorded* is what the open step reads during the call. The verdict is the recorded one: an
    empty reading errors the step without raising, and anything raised in setup or teardown, an
    ``assert`` too, is recorded errored. pytest-rerunfailures reruns only a failed report, so
    every errored attempt but the last is reported failed to it.
    """
    exc_type = None
    if call.excinfo is not None and not issubclass(call.excinfo.type, pytest.skip.Exception):
        exc_type = call.excinfo.type
    note_break(item, call.excinfo.type if call.excinfo is not None else None, recorded)
    check = (
        call.excinfo is not None and report.when == "call" and is_failed_check(call.excinfo.value)
    )
    if recorded == Outcome.ERRORED or (exc_type is not None and not check):
        note_verdict(item, "errored")
    elif check:
        note_verdict(item, "failed")
    if call.excinfo is not None:
        return
    retry = item.stash.get(_RETRY_KEY, None)
    if retry is None or report.when != "call" or not report.passed:
        return
    config, flaky_kwargs = retry
    mark = item.get_closest_marker("flaky")
    if (
        config.when != "failed"
        and item.stash.get(_VERDICT_KEY, None) == "errored"
        and mark is not None
        and mark.kwargs == flaky_kwargs  # not overridden by a ``flaky`` written in code
        and item.get_closest_marker("xfail") is None
        and 0 < getattr(item, "execution_count", 0) <= config.max_retries
    ):
        report.outcome = "failed"
        report.longrepr = "a reading was empty, so no verdict was possible"


def new_attempt(item: pytest.Item) -> None:
    """Forget the previous attempt's verdict."""
    if _VERDICT_KEY in item.stash:
        del item.stash[_VERDICT_KEY]
