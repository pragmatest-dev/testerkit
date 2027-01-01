"""Pytest lifecycle hooks for the TesterKit plugin.

Every ``pytest_*`` hook the plugin contributes lives here, plus the
private helpers each hook uses (cascade application, retry-marker
translation, parametrize expansion, run-time setup/teardown adapters,
…). Pytest discovers hooks by inspecting the plugin module's
namespace; :mod:`testerkit.pytest_plugin.__init__` re-imports the names
defined here so the entry-point sees them.
"""

from __future__ import annotations

import argparse
import ast
import bdb
import functools
import inspect
import os
import signal
import sys
import textwrap
import threading
import time
import types
import unittest
from collections import Counter
from collections.abc import Callable, Generator, Iterable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext, suppress
from contextvars import Token
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, cast

import pytest
import yaml
from pydantic import ValidationError

from testerkit.config_errors import (
    ConfigError,
    ConfigWarning,
    did_you_mean,
    show_config_warning,
    warn,
    with_file,
)
from testerkit.data import runs_duckdb_manager
from testerkit.data._collection_indices import StepKey, assign_indices
from testerkit.data._daemon_lifecycle import TesterKitUpdatedError, note_update, update_notice
from testerkit.data._json_safe import is_simple, json_safe, keeps_value, value_key
from testerkit.data.data_dir import runs_folder
from testerkit.data.models import (
    CollectedItem,
    Outcome,
    TestVector,
    escalate_outcome,
    final_attempts,
    retry_aware_rollup,
)
from testerkit.env_vars import check_yes_no_variables
from testerkit.execution import dead_output, lifeline
from testerkit.execution._state import (
    add_selection_line,
    clear_selection_lines,
    get_active_instruments,
    get_active_part_context,
    get_active_profile,
    get_active_profile_name,
    get_active_site_runner,
    get_current_code_identity,
    get_current_context,
    get_current_run_scope,
    get_current_site_index,
    get_current_step,
    get_current_vector,
    get_instrument_pool,
    get_registered_instrument_roles,
    get_selection_lines,
    set_active_instruments,
    set_active_part_context,
    set_active_profile,
    set_collected_items,
    set_current_code_identity,
    set_current_run_scope,
    set_current_site_index,
    set_current_site_name,
    set_current_step_aliases,
    set_current_step_config,
    set_instrument_records,
    set_registered_instrument_roles,
    set_session_scope,
    set_test_node_aliases,
    set_test_node_configs,
)
from testerkit.execution.audit import audit_traceability
from testerkit.execution.dead_output import stdout_was_terminal
from testerkit.execution.fixture_phase import in_fixtures
from testerkit.execution.identity import (
    ReportedIdentity,
    check_reported_part,
    connect_fixture_driver,
    connect_unit_driver,
    disconnect_unit_driver,
    read_fixture_reported_serial,
    read_reported_identity,
    resolve_fixture_serial,
    resolve_serial,
)
from testerkit.execution.phase_policy import (
    PolicyInForce,
    banner_lines,
    project_file,
    run_requirement,
    unlisted_phase_line,
)
from testerkit.execution.profile_steps import (
    REPLACED_WHOLE,
    Layer,
    ambiguous_key_error,
    ambiguous_keys,
    check_discovered_steps,
    check_profile_steps,
    discovered_entry,
    discovered_limit_layers,
    discovered_removals,
    discovered_replaced,
    discovered_skip,
    no_test_error,
    skip_choices,
    static_tests,
    unmatched_keys,
)
from testerkit.execution.profiles import (
    MOCK_INSTRUMENTS_ENV,
    ProfileError,
    fill_lot_number,
    fill_operator,
    install_active_profile,
    install_session_inputs,
    load_project_defaults,
    required_input_key_to_cli_flag,
    required_input_stages,
    validate_phase_wiring,
)
from testerkit.execution.prompt_events import picture_store
from testerkit.execution.prompt_images import (
    check_prompt_pictures,
    forget_pictures,
    picture_problem,
)
from testerkit.execution.role_clashes import role_clash
from testerkit.execution.run_config import RunConfigNotSaved
from testerkit.execution.sequence import (
    CodeLayers,
    NameLevel,
    SkipChoice,
    UnsetParam,
    action_judges_text,
    called_sequence,
    cascade,
    case_arguments,
    check_auto_answer_names,
    check_calls,
    check_declared_params,
    check_declared_roles,
    check_requires,
    check_roles,
    fixture_arguments,
    is_output_ref,
    load_called,
    plan_prompt_step,
    plan_step,
    replaced_values,
    required_steps,
    resolve_names,
    resolve_step_params,
    sequence_loop,
    stated_fields,
    step_level,
    step_requires,
    step_test_error,
    sweep_definitions,
    swept_names,
    unfilled_arguments,
    unknown_sweep,
    unmet_requirement,
    unset_params,
    unused_param_text,
    unused_params,
    without_unset,
    without_unset_call,
    without_unset_loop,
)
from testerkit.execution.sidecar import (
    check_limit_names,
    unknown_characteristic_error,
    unknown_characteristics,
)
from testerkit.execution.site_runner import is_orchestrator_mode, is_worker_mode
from testerkit.execution.sites import site_label
from testerkit.execution.step_timeout import (
    SequenceClock,
    StepTimeout,
    drop_step_timeout,
    interrupt_by,
    paused_step_timeout,
    reset_sequence_clocks,
    step_timeout,
    stop_step_timeout,
    suspended_step_timeout,
    through_subtest,
    with_line_numbers,
)
from testerkit.execution.uut_provider import CLIUUTProvider, UUTProviderError
from testerkit.execution.value_sources import (
    VALUE_SOURCES_ENV,
    SourceWord,
    given_source,
    read_value_sources,
)
from testerkit.execution.vectors import Vector
from testerkit.execution.verify import (
    LimitFailure,
    exception_message,
    exception_outcome,
    is_failed_check,
    refuse,
    stated_reason,
)
from testerkit.instruments.loader import check_identical_models_are_pinned
from testerkit.instruments.locks import ReservationError, ResourceInUse, describe_holder
from testerkit.instruments.pool import Held, served_roles
from testerkit.instruments.visa_library import explain_connect_error
from testerkit.models.names_and_units import (
    PROJECT_FOLDER_ENV,
    find_project_root,
    project_folder,
    reset_project_root,
    set_project_root,
)
from testerkit.models.part import PartDefinition
from testerkit.models.sequence import (
    CODE_STEPS,
    ActionStep,
    CodeStep,
    PromptStep,
    SequenceStepConfig,
)
from testerkit.models.test_config import (
    FixtureConnection,
    RetryConfig,
    SweepEntry,
    TestEntry,
    check_prompt_limits,
    sweep_layer_rows,
    sweep_rows,
)
from testerkit.prompts import (
    NO_AUTO_ANSWER,
    PromptStoppedError,
    PromptUnavailableError,
    UnansweredInCIError,
    auto_answers_active,
    record_answer,
)
from testerkit.prompts import ask as ask_prompt
from testerkit.prompts.core import (
    TESTERKIT_USE_AUTO_ANSWERS,
    auto_answers_is_set,
    auto_answers_mode,
    auto_answers_mode_of,
    hold_auto_answers,
    release_auto_answers,
    reset_agent_answers_allowed,
    resolve_auto_answer,
    set_agent_answers_allowed,
    set_terminal_scope,
)
from testerkit.pytest_plugin import (
    nesting,
    run_records,
    saved_warnings,
    unittest_cleanup,
    xdist_workers,
)
from testerkit.pytest_plugin.autouse import (
    CALL_PASSED,
    end_item_vector,
    limits_of,
    note_break,
)
from testerkit.pytest_plugin.helper_asserts import assert_counts, register_helper_asserts
from testerkit.pytest_plugin.helpers import (
    FIXTURE_DRIVER_KEY,
    PHASE_RULES_ENV,
    PROFILE_SWEPT,
    PROJECT_FILE_KEY,
    PROJECT_KEY,
    RAN_KEY,
    RUN_POOL_KEY,
    RUN_RECORDS_KEY,
    SESSION_ID_KEY,
    SESSION_SCOPE_KEY,
    STEP_INHERITED_MARKS,
    STEP_OUTER,
    STEP_PARAMS,
    STEP_PINNED,
    STEP_ROLE_ARGS_KEY,
    STEP_ROLES_KEY,
    STEP_VECTOR,
    UNIT_DRIVER_KEY,
    UNIT_IDENTITY_KEY,
    VALUE_SOURCES_KEY,
    YAML_NAMES,
    AnswerRef,
    UnitIdentity,
    ask_identity,
    check_sequence_parts,
    class_nodes,
    class_path,
    clear_answers,
    command_line_test_paths,
    config_search_roots,
    decide_implicit_fixture,
    find_fixture_file,
    fixture_owned_roles,
    given_fixture_serial,
    identity_prompts_allowed,
    item_conditions,
    item_value_sources,
    item_vector_params,
    join_marker_names,
    load_chosen_fixture,
    load_chosen_station,
    load_run_station,
    mocks_active,
    no_sequence_tip,
    node_cls_func,
    part_question_pending,
    phase_line,
    phase_rules,
    requested_test_phase,
    resolve_answers,
    resolve_part_choice,
    resolve_station_id,
    role_not_chosen,
    run_folder,
    select_fixture,
    select_part,
    select_sequence,
    select_station,
    sequence_narrowing,
    skipped_finally_warning,
    state_node,
    step_ids_given,
    store_answer,
    yaml_names,
)
from testerkit.pytest_plugin.markers import (
    DEFAULT_LIMITS,
    FILE_LAYERS,
    FILE_LIMITS,
    REPLACED_MARKS,
    TESTERKIT_MARKER_NAMES,
    StackedMarkersError,
    apply_entry_markers,
    enforce_no_inline_stacking,
    field_markers,
    mock_entries,
    replace_code_markers,
)
from testerkit.pytest_plugin.phase_check import check_launch
from testerkit.pytest_plugin.pytest_internals import (
    conftest_definition,
    fixture_is_defined,
    is_projects_own,
    make_output_tolerant,
    merge_suspended_finalizers,
    restore_suspended_finalizers,
    test_file_definition,
    wider_requesters,
)
from testerkit.pytest_plugin.reservation import (
    RESERVATION_FAILED_FIXTURE,
    RESERVATION_FAILURE,
    Take,
    class_fixture_take,
    guard_role_requests,
    item_take,
    release_role_requests,
    site_wiring,
    whole_from_the_start,
    wired_as_site,
)
from testerkit.pytest_plugin.retry import (
    apply_when,
    judge_report,
    new_attempt,
    retry_config_to_flaky_kwargs,
)
from testerkit.pytest_plugin.run_config import build_run_config
from testerkit.pytest_plugin.run_instruments import (
    RunRoles,
    connect_before_step_one,
    connect_role,
)
from testerkit.pytest_plugin.sequence_cleanup import (
    CLEANUP_PLUGIN,
    SequenceCleanup,
    StopRequested,
    request_stop,
    restartable,
)
from testerkit.pytest_plugin.sequence_levels import (
    STEP_LEVELS,
    StepLevel,
    levels_of,
    with_support,
)
from testerkit.pytest_plugin.step_code import (
    code_layers,
    entries_from_marks,
    marks_of,
    refuse_class,
    step_file,
)
from testerkit.pytest_plugin.stop_signals import (
    STOP_SIGNALS_KEY,
    STOP_SIGNALS_PLUGIN,
    StopSignals,
    stop_reason,
)
from testerkit.pytest_plugin.sweeps import (
    join_rows,
    marked_rows,
    parametrize_argnames,
    parametrize_call_rows,
    parametrize_calls_for_entry,
    parametrize_row,
    plain_row,
    sweep_to_parametrize_args,
)
from testerkit.pytest_plugin.unittest_step import CaseStep, case_item_class, case_of
from testerkit.pytest_plugin.unused_limits import (
    body_ended,
    end_item,
    start_item,
    watch_step_limits,
)
from testerkit.pytest_plugin.vscode import report_final_attempts
from testerkit.renamed import OPTIONS, check_renamed_variables
from testerkit.store import (
    check_definition_ids,
    check_fixture_fit,
    check_part_pins,
    fixture_parts_to_check,
    load_fixture,
    load_part,
    load_sequence,
    load_strict,
    part_base_chain,
    profile_file,
    read_yaml,
    station_base_chain,
)
from testerkit.utils.paths import make_importable

if TYPE_CHECKING:
    from testerkit.execution.sites import ResolvedSite

# Step ids (UUIDs as strings) that have shown verdict intent during
# their execution — either pytest's rewritten assert hit and passed,
# or a TesterKit measurement with a limit was recorded against them.
# Used by ``_stamp_step_from_call_outcome`` to pick PASSED (intent
# present) vs DONE (no intent) on a clean exit. Cleared per session
# in ``pytest_sessionfinish``.
_STEP_JUDGMENT_INTENT: set[str] = set()

# The steps whose test body failed an assertion. The step may later record ERRORED over it (a
# teardown that breaks), and a stop decision still needs to know it also failed.
_STEP_ASSERT_FAILED: set[str] = set()


def _also_failed(step: Any) -> bool:
    """Whether *step* had a failure of its own, whatever else it came to (a missed limit, a
    failed assertion): the recorded outcome of a step that failed and then errored is ERRORED."""
    if str(step.id) in _STEP_ASSERT_FAILED:
        return True
    measurements = [*step.measurements, *(m for v in step.vectors for m in v.measurements)]
    return any(m.outcome == Outcome.FAILED for m in measurements)


def mark_step_judgment_intent(step_id: str) -> None:
    """Record that a step has shown verdict intent.

    Public so a judged operator prompt can call us: that's
    structurally equivalent to a passing assert. A judged measurement
    needs no mark, as its own outcome is on the step.
    """
    _STEP_JUDGMENT_INTENT.add(step_id)


def _abort_session(session: pytest.Session) -> None:
    """Ctrl-\\: record the run ``ABORTED`` and close the session (RunEnded, SessionEnded)."""
    run = session.stash.get(_RUN_SCOPE_KEY, None)
    if run is not None:
        run.record_external_outcome(Outcome.ABORTED)
        run.record_run_message("the run was ended and its cleanup skipped (SIGQUIT)")
        saved_warnings.run_warnings_of(session.config).close()
        run.finalize()
    scope = session.stash.get(SESSION_SCOPE_KEY, None)
    if scope is not None:
        scope.emit_ended()
        scope.close_for_exit()


def _disconnect_targets(session: pytest.Session) -> dict[str, Callable[[], None]]:
    """What Ctrl-\\ disconnects, one entry per instrument: the run's pool roles, the unit's
    driver and the fixture's driver."""
    config = session.config
    targets: dict[str, Callable[[], None]] = {}
    pool = config.stash.get(RUN_POOL_KEY, None)
    if pool is not None:
        pool.refuse_connections()
        for role in list(pool.active):
            targets[f"instrument {role}"] = functools.partial(pool.disconnect, role)
    for key, name in ((UNIT_DRIVER_KEY, "unit"), (FIXTURE_DRIVER_KEY, "fixture")):
        targets[name] = functools.partial(_disconnect_driver, config, key)
    return targets


def _install_termination_handler(session: pytest.Session | None = None) -> None:
    """Convert SIGTERM into KeyboardInterrupt so pytest's existing
    keyboard-interrupt path runs full fixture teardown.

    The chain we get for free once SIGTERM is converted:

    1. ``KeyboardInterrupt`` raised in the main thread on the next
       Python eval-loop tick.
    2. Pytest's runner catches it and fires our
       :func:`pytest_keyboard_interrupt` hook → step + run stamped
       ``TERMINATED`` (cleanup-attempted semantic).
    3. Fixture teardowns run (instruments disconnect, channel /
       event store close, parquet finalize).
    4. Process exits cleanly.

    Real-world limits worth knowing:

    * **Main thread blocked in C extension** (PyVISA query, scope
      transfer, etc.) — the signal queues until Python re-enters
      its eval loop. Cleanup fires eventually; not instant.
    * **External SIGKILL after timeout** (Docker: ~10s, systemd
      default: 90s) — if cleanup runs longer than the budget, we
      get partial state. The fixture teardown order matters:
      instrument-safe-state runs first (highest priority), parquet
      flush runs last (most likely casualty).
    * **SIGKILL straight up** — no Python runs; nothing to do.

    We install only when no user handler is already registered, so
    operator scripts that wrap pytest don't get stomped on.
    """
    if session is not None and threading.current_thread() is threading.main_thread():
        from testerkit.execution.site_runner import is_worker_mode  # cycle at module level

        signals = session.stash[STOP_SIGNALS_KEY] = StopSignals(
            session,
            end_run=functools.partial(_abort_session, session),
            targets=functools.partial(_disconnect_targets, session),
            grace=session.config.stash[PROJECT_KEY].multi_site.child_grace_seconds,
            worker=is_worker_mode(),
        )
        signals.install()
        if session.config.pluginmanager.hasplugin("terminalreporter"):
            make_output_tolerant(session.config)
        dead_output.tolerate(sys.__stdout__, sys.__stderr__)  # a test's print, under ``-s``
        signals.take_pending_stop()  # before anything can ask a question
        return

    existing = signal.getsignal(signal.SIGTERM)
    # SIG_DFL is "default action" (terminate); SIG_IGN is ignore.
    # Anything else is a user-installed handler we shouldn't touch.
    if existing not in (signal.SIG_DFL, signal.SIG_IGN, None):
        return

    def _term_to_interrupt(signum, frame):  # noqa: ARG001
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGTERM, _term_to_interrupt)
    except ValueError:
        # ``signal.signal`` only works in the main thread. If
        # pytest is already running on a non-main thread (rare —
        # only via embedding), we silently skip; cleanup falls back
        # to atexit-style flushing.
        pass


def pytest_assertion_pass(item: pytest.Item, lineno: int, orig: str, expl: str) -> None:
    """Pytest fires this whenever a rewritten ``assert`` passes.

    We use it as the runtime signal that the currently-open step
    declared verdict intent. At step-end, if a step exited cleanly
    AND we saw at least one passing assertion (or a limited
    measurement), we stamp ``PASSED``; otherwise ``DONE``.

    This is the runtime version of the AST scan we tried first —
    accurate by construction (per assert hit, per step), no static
    analysis, no module/function scoping puzzles. pytest reports the asserts of
    the modules it rewrites, which for the helper files of the tests folder
    TesterKit asks it to (:mod:`~testerkit.pytest_plugin.helper_asserts`).

    Only an assert in the project's own tests is a verdict
    (:func:`~testerkit.pytest_plugin.helper_asserts.assert_counts`). pytest also rewrites
    TesterKit and every other installed pytest plugin, whose asserts check their
    own workings and say nothing about the unit (Y124: a step that only records
    is ``DONE``).
    """
    _ = lineno, orig, expl
    from testerkit.execution._state import get_current_step

    step = get_current_step()
    if step is None:
        return
    file, module = _asserting_file()
    if _is_project_code(file) and assert_counts(file, module, item):
        _STEP_JUDGMENT_INTENT.add(str(step.id))


_TESTERKIT_DIR = Path(__file__).resolve().parents[1]


def _asserting_file() -> tuple[str, str]:
    """The file and module name of the assert that fired :func:`pytest_assertion_pass`: the hook
    is given none, so it is the nearest caller that is not the pytest or pluggy code calling
    the hook."""
    frame: types.FrameType | None = sys._getframe(2)  # past this function and the hook
    while frame is not None:
        if str(frame.f_globals.get("__name__", "")).partition(".")[0] not in ("_pytest", "pluggy"):
            file = frame.f_globals.get("__file__") or frame.f_code.co_filename
            return str(file), str(frame.f_globals.get("__name__", ""))
        frame = frame.f_back
    return "", ""


@functools.cache
def _is_project_code(filename: str) -> bool:
    """True unless *filename* is TesterKit's own or an installed package's."""
    if not filename:
        return False
    # Both the path as given and the one it links to: installers may link a package's files.
    path = Path(filename).resolve()
    installed = {"site-packages", "dist-packages"}.intersection(
        (*Path(filename).parts, *path.parts)
    )
    return not installed and not path.is_relative_to(_TESTERKIT_DIR)


@contextmanager
def _profile_errors_as_usage() -> Iterator[None]:
    """Context manager: re-raise any ``ProfileError`` as ``pytest.UsageError``.

    Used at each site that calls into the profile / phase-wiring resolver
    and wants the failure to surface as a clean pytest usage error
    rather than a stack trace into TesterKit internals.
    """
    try:
        yield
    except ProfileError as exc:
        raise pytest.UsageError(str(exc)) from exc


@contextmanager
def _config_errors_as_usage() -> Iterator[None]:
    """Context manager: re-raise any ``ConfigError`` as ``pytest.UsageError``.

    Used in the startup hooks that load configuration, so a configuration
    mistake prints its file, field, problem and fix instead of an
    ``INTERNALERROR`` traceback.
    """
    try:
        yield
    except (ConfigError, UnansweredInCIError) as exc:
        # An unanswerable prompt in CI at session start: no run has begun, so it ends here
        # with its message (it names TESTERKIT_USE_AUTO_ANSWERS). A prompt stopped inside a test or
        # a fixture ends the run through the run's own record instead (Y218 (121)).
        raise pytest.UsageError(str(exc)) from exc


_AGENT_ANSWERS_TOKEN = pytest.StashKey[Token[Callable[[], bool] | None]]()
# The part that was active when the session started (the outer run's, in a nested run).
_PRIOR_PART_KEY = pytest.StashKey[object]()
_TERMINAL_SCOPE_KEY = pytest.StashKey[Callable[[], AbstractContextManager[None]]]()
_TERMINAL_KEY = pytest.StashKey["_Terminal"]()
_INPUTS_PENDING_KEY = pytest.StashKey[bool]()
_COLLECTION_FAILURES_KEY = pytest.StashKey["_CollectionFailures"]()
_REFUSED_OUTPUT = "testerkit_refused"
_UPDATE_OUTPUT = "testerkit_updated"
# Where an xdist worker tells its controller why the launch was refused.


class _Terminal:
    """The process's stdin, stdout and stderr as they were before pytest redirected them."""

    def __init__(self) -> None:
        self.descriptors = tuple(_duplicate(descriptor) for descriptor in range(3))
        self.streams = (sys.stdin, sys.stdout, sys.stderr)
        self._lock = threading.Lock()
        self._users = 0
        self._captured_descriptors: tuple[int | None, ...] = ()
        self._captured_streams: tuple[Any, Any, Any] = self.streams

    def close(self) -> None:
        for descriptor in self.descriptors:
            if descriptor is not None:
                os.close(descriptor)
        self.descriptors = (None, None, None)

    @contextmanager
    def scope(self) -> Iterator[None]:
        """Around a prompt at the terminal: put the kept stdin, stdout and stderr back in
        place of pytest's output capture, so the question shows and the keyboard is read;
        capture continues after. Nested and concurrent uses share one hand-over."""
        with self._lock:
            self._users += 1
            if self._users == 1:
                self._hand_over()
        try:
            yield
        finally:
            with self._lock:
                self._users -= 1
                if self._users == 0:
                    self._take_back()

    def _hand_over(self) -> None:
        _flush(sys.stdout, sys.stderr)
        self._captured_streams = (sys.stdin, sys.stdout, sys.stderr)
        self._captured_descriptors = tuple(
            None if kept is None else _duplicate(descriptor)
            for descriptor, kept in enumerate(self.descriptors)
        )
        for descriptor, kept in enumerate(self.descriptors):
            if kept is not None and self._captured_descriptors[descriptor] is not None:
                os.dup2(kept, descriptor)
        sys.stdin, sys.stdout, sys.stderr = self.streams

    def _take_back(self) -> None:
        _flush(sys.stdout, sys.stderr)
        sys.stdin, sys.stdout, sys.stderr = self._captured_streams
        for descriptor, captured in enumerate(self._captured_descriptors):
            if captured is not None:
                os.dup2(captured, descriptor)
                os.close(captured)
        self._captured_descriptors = ()


def _duplicate(descriptor: int) -> int | None:
    try:
        return os.dup(descriptor)
    except OSError:  # the stream is closed
        return None


def _flush(*streams: Any) -> None:
    for stream in streams:
        with suppress(AttributeError, OSError, ValueError):
            stream.flush()


# A plugin gets its options before pytest starts capturing output, so that is where the
# terminal is kept; the run that configures next takes it (an in-process pytest run inside a
# test keeps what the outer run's capture gave it).
_kept_terminals: list[_Terminal] = []


def pytest_unconfigure(config):
    """Hand the active part back: a nested pytest run must not leave
    its own set."""
    saved_warnings.tear_down(config)
    if _PRIOR_PART_KEY in config.stash:
        set_active_part_context(config.stash[_PRIOR_PART_KEY])
        del config.stash[_PRIOR_PART_KEY]
    previous_terminal_scope = config.stash.get(_TERMINAL_SCOPE_KEY, None)
    if previous_terminal_scope is not None:
        set_terminal_scope(previous_terminal_scope)
        del config.stash[_TERMINAL_SCOPE_KEY]
    terminal = config.stash.get(_TERMINAL_KEY, None)
    if terminal is not None:
        terminal.close()
        del config.stash[_TERMINAL_KEY]
    agent_token = config.stash.get(_AGENT_ANSWERS_TOKEN, None)
    if agent_token is not None:
        reset_agent_answers_allowed(agent_token)
        del config.stash[_AGENT_ANSWERS_TOKEN]


def _restore_env(name: str, value: str | None) -> None:
    """Put the environment variable *name* back to *value* (``None``: unset)."""
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value


def _agent_answers_allowed(config: pytest.Config) -> bool:
    """Whether an agent may answer this run's prompts itself: yes unless the run's phase has
    ``require_operator_answers`` (Y285). A run whose rules cannot be resolved allows none."""
    try:
        return phase_rules(config).requirement("require_operator_answers") is None
    except ConfigError:
        return False


def pytest_configure(config):
    """Register TesterKit markers and auto-register instrument role fixtures."""
    # A plugin that a conftest.py loads (`pytest_plugins`) is too late for the hook that does it.
    _keep_project_folder(config)
    saved_warnings.set_up(config)
    clear_selection_lines()
    # What the process inherited, before the flag or the profile switch auto answers on below.
    inherited_auto_answers = os.environ.get(TESTERKIT_USE_AUTO_ANSWERS)
    config.stash[_PRIOR_PART_KEY] = get_active_part_context()
    config.stash[VALUE_SOURCES_KEY] = read_value_sources()
    # The run's prompts are relayed on the event log: an agent's own answer is taken unless the
    # phase requires the operator's.
    config.stash[_AGENT_ANSWERS_TOKEN] = set_agent_answers_allowed(
        lambda: _agent_answers_allowed(config)
    )
    config.pluginmanager.register(_ReserveBeforeFixtures(), "testerkit-reserve-before-fixtures")
    config.pluginmanager.register(unittest_cleanup, "testerkit-unittest-cleanup")
    failures = config.stash[_COLLECTION_FAILURES_KEY] = _CollectionFailures()
    config.pluginmanager.register(failures, "testerkit-collection-failures")
    report_final_attempts(config)
    if _kept_terminals:
        # Without one (the plugin was loaded after capture began) prompts stay as they are.
        terminal = config.stash[_TERMINAL_KEY] = _kept_terminals.pop()
        config.stash[_TERMINAL_SCOPE_KEY] = set_terminal_scope(terminal.scope)
    if config.getoption("--part"):
        raise pytest.UsageError("--part is now --uut-part-number (the run column name)")
    if config.getoption("--auto-confirm"):
        raise pytest.UsageError("--auto-confirm is now --use-auto-answers")
    for old, new in OPTIONS.items():
        if config.getoption(old) is not None:
            raise pytest.UsageError(f"{old} is now {new}")
    with _config_errors_as_usage():
        check_renamed_variables()
        # A word the variable does not know ends the launch here, before anything connects,
        # also when the option below replaces it.
        auto_answers_mode_of(inherited_auto_answers)
        check_yes_no_variables()
    if config.getoption("use_auto_answers", default=False):
        # The flag is the same switch as the env var and wins over it; site workers inherit it.
        # The run puts the variable back as it found it, so a later in-process run is not
        # switched on by this one.
        before = os.environ.get(TESTERKIT_USE_AUTO_ANSWERS)
        os.environ[TESTERKIT_USE_AUTO_ANSWERS] = "1"
        config.add_cleanup(lambda: _restore_env(TESTERKIT_USE_AUTO_ANSWERS, before))
    for marker in (
        "testerkit_params(**kwargs): Give values to the test's own arguments "
        "(a constant per argument); same meaning as a sequence step's `params:`.",
        "testerkit_sweeps([{argname: argvalues}, ...]): Declare nested "
        "parametric sweeps — runner-neutral alias for parametrize. The "
        "payload is a list of sweep dicts; each dict is one nesting "
        "level (top = outer, slowest loop). Single-key dict = one axis; "
        "multi-key dict = zipped axes (paired argvalues). Stacking "
        "multiple testerkit_sweeps markers on one test is an error; put "
        "every level in the one list.",
        "testerkit_retry(max_retries=N, delay_seconds=S, when='failed'|'errored'): Declare retry "
        "policy — runner-neutral alias for retry markers. Translates to "
        "pytest-rerunfailures' @pytest.mark.flaky in pytest; OpenHTF / "
        "unittest wrappers map to their own retry primitives. "
        "max_retries is retries beyond the original (0 = no retry); delay_seconds "
        "is the time between retries; when limits the retry to failed or errored "
        "attempts (default: both).",
        "testerkit_limits(**kwargs): Inject limits by measurement name. "
        "Precedence per measurement name: code < sequence < step < profile.",
        "testerkit_characteristics([<characteristic>, ...]): Bind the test to one "
        "or more part characteristics; provides spec-relative limit "
        "context and auto-derives fixture connections from the "
        "characteristic's pins. A test may list several characteristics.",
        "testerkit_connections([<name>, ...] | **{instrument: channels}): "
        "Bind the test to fixture-connection names (positional list, matches "
        "`testerkit_characteristics`) OR to raw instrument channels (kwargs by "
        "instrument name, matches `testerkit_limits` shape). The two forms are "
        "alternatives — list shape requires a fixture YAML; dict shape works "
        "pre-fixture-config for early bringup.",
        "testerkit_prompts(**kwargs): Declare named operator prompts; "
        "each kwarg is `name=PromptConfig-shaped dict`. The `prompt` "
        "fixture resolves them by name (or implicitly when only one is "
        "in scope).",
        "testerkit_auto_answers(**kwargs): auto answers for the test's "
        "prompts, `<prompt name>=<value>` (the code form of a test step's "
        "`auto_answers:`; the sequence's wins). Used only under --use-auto-answers; a "
        'value may be `{"param": <name>}` from the test\'s own params.',
        "testerkit_mocks([{target: <fixture.attr>, **patch_kwargs}, ...]): "
        "Install mocks for the duration of a test. The payload is a list "
        "of mock dicts; each dict's kwargs (excluding `target`) follow "
        "unittest.mock.patch.object(target, ...). Stacking multiple "
        "testerkit_mocks markers on one test is an error; put every mock "
        "in the one list.",
    ):
        config.addinivalue_line("markers", marker)
    with _config_errors_as_usage(), _profile_errors_as_usage():
        for root in config_search_roots(config):
            check_definition_ids(root)
        install_active_profile(config)
        config.stash[PROJECT_KEY] = load_project_defaults()
        config.stash[PROJECT_FILE_KEY] = project_file()
        _install_profile_checks(config)
    # A setting read at launch holds for the whole run: auto answers, once the flag and the
    # profile above have set it.
    hold_auto_answers()
    config.add_cleanup(release_auto_answers)

    # Auto-register instrument role fixtures from station config
    with _config_errors_as_usage():
        station_choice = select_station(config)
        part_choice = select_part(config)
        sequence_choice = select_sequence(config)
    if station_choice is not None:
        add_selection_line("station", station_choice[0].stem, station_choice[1])
    if part_choice is not None:
        add_selection_line("part", part_choice[0].stem, part_choice[1])
    if sequence_choice is not None:
        _install_sequence(config, *sequence_choice)
    _refuse_workers_with_sites(config, getattr(config.option, "numprocesses", None))
    if station_choice is None:
        return
    station_path = station_choice[0]

    try:
        station_model = load_run_station(config)
    except ConfigError as exc:
        raise pytest.UsageError(str(exc)) from exc
    except (ValidationError, yaml.YAMLError, OSError, ValueError) as exc:
        # Fail fast on station config errors — same posture as profile
        # load failures. A typo'd station path silently warning would
        # surface as a confusing "instrument not found" later.
        raise pytest.UsageError(f"Failed to load station config {station_path!s}: {exc}") from exc

    if not station_model:
        return

    instruments_map = station_model.instruments or {}
    set_registered_instrument_roles(frozenset(instruments_map.keys()))

    # Clear any per-test alias / config state an earlier session left behind.
    set_test_node_aliases({})
    set_test_node_configs({})

    # A module object, not a class: its attributes are plain functions, so no ``staticmethod``
    # wrapper is needed (pytest 9.2 warns about a wrapped fixture).
    fixtures_module = types.ModuleType("testerkit_instrument_fixtures")

    for role in instruments_map:

        def _make(r=role):
            @pytest.fixture(scope="session")
            def _fix(request):
                return RunRoles(request.config).get(r)

            _fix.__name__ = r
            _fix.__qualname__ = r
            return _fix

        setattr(fixtures_module, role, _make())

    # A role a fixture adds is a test argument too, whichever way that fixture ends up
    # chosen: it resolves at first use, and says so when the run did not choose its fixture.
    for role, owners in fixture_owned_roles(config).items():
        if role in instruments_map:
            continue

        def _make_owned(r=role, owned_by=owners):
            @pytest.fixture(scope="session")
            def _fix(request):
                roles = RunRoles(request.config)
                if r not in roles:
                    raise role_not_chosen(r, owned_by)
                return roles[r]

            _fix.__name__ = r
            _fix.__qualname__ = r
            return _fix

        setattr(fixtures_module, role, _make_owned())

    config.pluginmanager.register(fixtures_module, fixtures_module.__name__)


def _install_profile_checks(config) -> None:
    """Check the profile's ``steps:`` where they can be checked before collection.

    A profile without a sequence keeps the keys for discovered tests: their fields are
    checked here and their names are matched once the tests are collected.
    """
    profile = get_active_profile()
    if profile is None:
        return
    requested_test_phase(config)
    if config.getoption("--test-profile", default=None):
        source = "--test-profile"
    elif os.environ.get("TESTERKIT_TEST_PROFILE"):
        source = "TESTERKIT_TEST_PROFILE"
    else:
        source = "default_profile"
    add_selection_line("profile", get_active_profile_name() or "", source)
    if profile.use_auto_answers and not auto_answers_is_set(
        os.environ.get(TESTERKIT_USE_AUTO_ANSWERS)
    ):
        # The profile's switch comes after the flag and the env var, which win when set.
        before = os.environ.get(TESTERKIT_USE_AUTO_ANSWERS)
        os.environ[TESTERKIT_USE_AUTO_ANSWERS] = "1"
        config.add_cleanup(lambda: _restore_env(TESTERKIT_USE_AUTO_ANSWERS, before))
    if not profile.steps or select_sequence(config) is not None:
        return
    check_discovered_steps(get_active_profile_name() or "", profile)
    seen = _DiscoveredTests()
    config.stash[_DISCOVERED_KEY] = seen
    config.pluginmanager.register(seen, "testerkit-discovered-tests")


def pytest_report_header(config):
    """Show testerkit results location and the active profile in the header."""
    from testerkit.data.data_dir import resolve_data_dir

    data_dir = config.getoption("--data-dir", default=None)
    resolved = resolve_data_dir(data_dir)
    if data_dir or load_project_defaults().data_dir:
        lines = [
            f"testerkit: results → {resolved}"
            " (local — remove data_dir from testerkit.yaml for global storage)"
        ]
    else:
        lines = [f"testerkit: results → {resolved}"]

    profile_name = get_active_profile_name()
    if not profile_name and not config.getoption("--no-test-profile", default=False):
        available = sorted(load_project_defaults().profiles)
        if available:
            lines.append(
                f"testerkit: no profile (available: {', '.join(available)}"
                " — use --test-profile <name>)"
            )

    if _closing_the_terminal_stops_the_run(config):
        lines.append("testerkit: closing this terminal stops the run; its cleanup still runs")

    if not is_worker_mode():
        lines.extend(get_selection_lines())
        interrupted = skipped_finally_warning()
        if interrupted:
            lines.append(interrupted)
        if (mocks := _mock_station_roles(config)) and not _header_left_out(config):
            lines.append(_mock_line(mocks))
        lines.append(phase_line(config))
        lines.extend(
            banner_lines(
                phase_rules(config).phase,
                config.stash.get(PROJECT_KEY, None) or load_project_defaults(),
                config.stash.get(PROJECT_FILE_KEY, None),
            )
        )
        if select_sequence(config) is None:
            lines.append(no_sequence_tip(config))

    return lines


def _mock_line(roles: list[str]) -> str:
    return f"testerkit: mock instruments on this station: {', '.join(roles)}"


def _header_left_out(config) -> bool:
    """``-q`` and ``--no-header`` leave the header out."""
    return config.option.verbose < 0 or config.option.no_header


def _mocked_method_lines(config, items: list[pytest.Item]) -> list[str]:
    """The methods of station instruments that the collected tests' ``mocks:`` replace."""
    station = load_run_station(config)
    if station is None:
        return []
    methods: dict[str, dict[str, None]] = {}
    for item in items:
        for marker in field_markers(item, "testerkit_mocks"):
            try:
                targets = [entry.target for entry in mock_entries(marker)]
            except ValueError:
                continue  # the mock fixture reports a malformed entry at the step
            for target in targets:
                role, _, method = target.partition(".")
                if role in station.instruments:
                    methods.setdefault(role, {})[method] = None
    if not methods:
        return []
    named = ", ".join(f"{role} ({', '.join(names)})" for role, names in sorted(methods.items()))
    return [f"testerkit: mocked methods in these tests: {named}"]


def _mock_station_roles(config) -> list[str]:
    """The roles of the run's station that are mocks."""
    station = load_run_station(config)
    if station is None:
        return []
    mocked = mocks_active(config)
    return sorted(role for role, inst in station.instruments.items() if inst.is_mocked(mocked))


def _closing_the_terminal_stops_the_run(config) -> bool:
    """Whether to say so at the start: a run of its own (not a site, an xdist worker or one
    another process started) whose output is a terminal, where the hang-up signal is not
    ignored (``nohup``). The header itself is left out with ``-q``."""
    sighup = getattr(signal, "SIGHUP", None)  # not on Windows
    return (
        sighup is not None
        and signal.getsignal(sighup) != signal.SIG_IGN
        and stdout_was_terminal()
        and lifeline.starter() is None
        and not is_worker_mode()
        and not hasattr(config, "workerinput")
        and not config.option.collectonly
    )


# Stash keys for the producer session opened at sessionstart and closed at
# sessionfinish — the run fixture (RunStarted) and pytest_sessionfinish
# (SessionEnded + close) read the scope/id from here (the keys live in ``helpers``).
# The run controller (RunScope) for THIS pytest session, stored by the run
# fixture. Used by pytest_sessionfinish to finalize the session's own run on a
# KeyboardInterrupt (where sessionfinish fires before the fixture's teardown) —
# scoped to this session's run, NOT get_current_run_scope() (which a nested
# in-process pytester run restores to the OUTER run, finalizing it prematurely).
_RUN_SCOPE_KEY: pytest.StashKey = pytest.StashKey()
# The runs materializer daemon's dir for THIS pytest session, so
# pytest_sessionfinish can release the exact ref acquired in
# _open_session_for_pytest (never recompute independently — a nested
# in-process pytester session must release its own acquire, not the
# outer session's).
_RUNS_DIR_KEY: pytest.StashKey = pytest.StashKey()
# Set in a launched run's own process (never an xdist worker): the pytest session, for the
# xdist hooks, which are handed only the config.
_CONTROLLER_KEY: pytest.StashKey[pytest.Session] = pytest.StashKey()


def _pass_mock_instruments_on(config: pytest.Config) -> None:
    """Give the run's ``mock_instruments`` to every process the run starts (sites, xdist
    workers, scripts) and to a ``connect()`` in the run. Put back as found when pytest is
    done, so a later in-process run settles its own."""
    before = os.environ.get(MOCK_INSTRUMENTS_ENV)
    config.add_cleanup(lambda: _restore_env(MOCK_INSTRUMENTS_ENV, before))
    os.environ[MOCK_INSTRUMENTS_ENV] = "1" if mocks_active(config) else "0"


def _open_session_for_pytest(session) -> None:
    """Open the producer session (correlation root) at pytest start.

    Lifted out of the run fixture. Station identity resolves through the
    runner-neutral store path (same as connect()), so it needs no pytest
    fixtures and matches how any producer opens a session. The SessionScope
    is stashed on the pytest session for the run fixture (RunStarted) and
    pytest_sessionfinish (SessionEnded + close) to pick up.
    """
    from pathlib import Path
    from uuid import UUID, uuid4

    from testerkit.data.channels.store import ChannelStore
    from testerkit.data.data_dir import resolve_data_dir
    from testerkit.execution.session_scope import build_session_started, open_session
    from testerkit.pytest_plugin.helpers import (
        is_multi_site_worker,
        is_xdist_worker_of_launched_session,
        resolve_station_id,
        stream_site_index,
    )
    from testerkit.store import load_project_config

    config = session.config
    data_dir_opt = config.getoption("--data-dir")
    data_dir = Path(data_dir_opt) if data_dir_opt else resolve_data_dir()

    _pass_mock_instruments_on(config)
    env_session_id = os.environ.get("_TESTERKIT_SESSION_ID")
    session_id = UUID(env_session_id) if env_session_id else uuid4()

    station_config = load_chosen_station(config)
    # Test sessions take the project's session-will defaults as-is (fail-fast
    # liveness — no interactive lease bump). testerkit.yaml ``session:`` → platform
    # default when unset.
    project = load_project_config()
    started = build_session_started(
        station_config,
        session_id=session_id,
        mock_instruments=mocks_active(config),
        session_type="test_run",
        operator_id=config.getoption("--operator", default=None),
        station_definition=resolve_station_id(config),
        session_options=project.session,
    )
    scope = open_session(
        started,
        session_id=session_id,
        data_dir=data_dir,
        reuse_existing=True,
        # A site, or an xdist worker of a launched run, attaches to the session its
        # orchestrator or controller opened and ends; it neither starts nor ends it.
        emit_lifecycle=not (is_multi_site_worker() or is_xdist_worker_of_launched_session(config)),
    )
    channel_store = ChannelStore(
        data_dir,
        session_id,
        options=project.channels,
        serve=True,
        event_log=scope.event_log,
        checkpoint_interval_seconds=project.stream.resolve_cadence(
            project.session.idle_lease_seconds
        ),
        site_index=stream_site_index(session.config),
    )
    scope.attach_channel_store(channel_store)

    # Acquire the runs materializer daemon on the same data_dir so it
    # subscribes to the events daemon and materializes runs live during this
    # pytest session. Without this, nothing launches the runs daemon during a
    # bare ``pytest`` run — only a reader (``testerkit runs`` / RunsQuery) did,
    # lazily, on its first query. Same acquire pattern as
    # RunsQuery.__init__ (testerkit/analysis/runs_query.py). Launched
    # unconditionally, same condition as the channel store above (NOT gated
    # by ``emit_lifecycle``/``is_multi_site_worker()``) — the daemon is a
    # per-(dir) refcounted singleton, so every site worker acquiring the same
    # canonical dir is safe as long as each acquire is matched by a release
    # (see pytest_sessionfinish).
    runs_dir = runs_folder(data_dir)
    runs_dir.mkdir(parents=True, exist_ok=True)
    runs_duckdb_manager.acquire(runs_dir)

    session.stash[SESSION_SCOPE_KEY] = scope
    session.stash[SESSION_ID_KEY] = session_id
    set_session_scope(scope)  # prompts at session start emit their prompt events into it
    session.stash[_RUNS_DIR_KEY] = runs_dir


def pytest_sessionstart(session):
    """Open the producer session + wire prompt routing + validate UUT serial."""
    _install_termination_handler(session)
    xdist_workers.write_down_worker(session.config)  # after the handlers: it may be signalled
    clear_answers()

    config = session.config
    with _config_errors_as_usage():
        phase_rules(config)  # the phase is decided here, once
        _resolve_and_install_site(config)
        if config.getoption("--collect-only", default=False):
            _check_station_wiring(config)  # no identity is asked in a listing

    # Open the correlation-root session before anything that can emit events or ask
    # the operator (identity prompts go through the prompt system). Collect-only runs
    # produce no data, so they open no session.
    if not config.getoption("--collect-only", default=False):
        try:
            _open_session_for_pytest(session)
            if os.environ.get("_TESTERKIT_SESSION_ID") and not hasattr(config, "workerinput"):
                config.stash[_CONTROLLER_KEY] = session  # its xdist workers, if any, attach
        except TesterKitUpdatedError as exc:
            _disconnect_unit(config)
            raise pytest.UsageError(str(exc)) from exc
        except BaseException:
            # pytest never calls sessionfinish when sessionstart raises.
            _disconnect_unit(config)
            raise
    try:
        _resolve_identity(config)
    except BaseException:
        _close_session_after_failed_start(session)
        raise


@pytest.hookimpl(optionalhook=True)
def pytest_configure_node(node) -> None:
    """The xdist controller of a launched run, before each worker starts: it ends the launched
    session, so on Ctrl-\\ it ends its workers first (``xdist_workers``)."""
    xdist_workers.hand_notes(node.config, node.workerinput, crash_message, stop_reason)
    session = node.config.stash.get(_CONTROLLER_KEY, None)
    if session is None or not xdist_workers.hand_directory(node.config, node.workerinput):
        return
    signals = session.stash.get(STOP_SIGNALS_KEY, None)
    if signals is not None:
        grace = node.config.stash[PROJECT_KEY].multi_site.child_grace_seconds
        signals.end_children = functools.partial(xdist_workers.end_workers, node.config, grace)


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node, error) -> None:  # noqa: ARG001
    """A worker that refused the launch ends it with the reason. During Ctrl-\\ a worker
    that has ended is not replaced: the controller's main thread waits here while the run
    ends, which ends the process."""
    session = node.config.stash.get(_CONTROLLER_KEY, None)
    signals = session.stash.get(STOP_SIGNALS_KEY, None) if session is not None else None
    if signals is not None and signals.quit_pressed:
        threading.Event().wait()
    if notice := getattr(node, "workeroutput", {}).get(_UPDATE_OUTPUT):
        note_update(notice)
    if refused := getattr(node, "workeroutput", {}).get(_REFUSED_OUTPUT):
        # Without this xdist only reports that no worker is left.
        raise pytest.UsageError(refused)


def _close_session_after_failed_start(session) -> None:
    """Close the session opened in ``pytest_sessionstart`` when identity resolution
    fails (pytest never calls sessionfinish when sessionstart raises)."""
    scope = session.stash.get(SESSION_SCOPE_KEY, None)
    if scope is not None:
        set_session_scope(None)
        if scope.channel_store is not None:
            scope.channel_store.close()
        scope.emit_ended()
        scope.close_stores()
    runs_dir = session.stash.get(_RUNS_DIR_KEY, None)
    if runs_dir is not None:
        runs_duckdb_manager.release(runs_dir)


def _resolve_identity(config: pytest.Config) -> None:
    """Settle the part and the station wiring at session start.

    The ``required_inputs`` are asked after the launch check (:func:`_ask_run_inputs`), so a
    run that does not start asks for nothing. When the part is itself still a question, the
    tests cannot be checked before it is answered: the inputs are asked here, in their order
    around it (Y32).
    """
    if config.getoption("--collect-only", default=False):
        return
    first, later = required_input_stages(config.stash[PROJECT_KEY])
    with _config_errors_as_usage():
        forget_pictures()
        check_prompt_pictures(
            config.stash[PROJECT_KEY].required_inputs,
            "required_inputs",
            store=picture_store(get_current_run_scope()),
        )
    try:
        with _config_errors_as_usage(), _profile_errors_as_usage():
            ask_now = part_question_pending(config)
            if ask_now:
                _ask_inputs(config, first)
                if not is_worker_mode():  # a worker records what the orchestrator resolved
                    fill_operator(config)
            if select_part(config) is None and (choice := resolve_part_choice(config)):
                add_selection_line("part", choice[0].stem, choice[1])
            if selected := select_part(config):
                check_part_pins(load_part(selected[0]), selected[0])
            _check_station_wiring(config)
            if ask_now:
                _ask_inputs(config, later, merge=True)
                fill_lot_number(config)
            else:
                config.stash[_INPUTS_PENDING_KEY] = True
    except BaseException:
        _disconnect_unit(config)
        raise


def _ask_inputs(config: pytest.Config, keys: list[str], *, merge: bool = False) -> None:
    """Resolve the declared ``required_inputs`` in *keys*, each from a flag, then the
    environment, then a prompt."""

    def asker(prompt, field):
        # A site worker never asks: the orchestrator passes what it resolved.
        if is_worker_mode():
            raise PromptUnavailableError(f"{field!r} was not passed to this process")
        return ask_prompt(prompt, field=field)

    install_session_inputs(
        config.stash[PROJECT_KEY],
        config,
        phase=phase_rules(config).phase,
        asker=asker,
        keys=keys,
        merge=merge,
        carried=config.stash.get(VALUE_SOURCES_KEY, {}),
    )


def _ask_run_inputs(config: pytest.Config) -> None:
    """Ask for the operator (when ``operator_id`` is a required input), the lot and the other
    ``required_inputs`` that session start left for after the launch check."""
    if not config.stash.get(_INPUTS_PENDING_KEY, False):
        return
    config.stash[_INPUTS_PENDING_KEY] = False
    first, later = required_input_stages(config.stash[PROJECT_KEY])
    try:
        with _config_errors_as_usage(), _profile_errors_as_usage():
            _ask_inputs(config, first)
            if not is_worker_mode():
                fill_operator(config)
            _ask_inputs(config, later, merge=True)
            fill_lot_number(config)
    except BaseException:
        _disconnect_unit(config)
        raise


def _resolve_serials(config: pytest.Config) -> None:
    """Connect the unit and settle the fixture and unit serials, last (Y32, Y61, Y177, Y182).

    Runs once the fixture is decided (an implicitly chosen one included, Y96), still before
    the run opens. The unit's own driver is connected first (when the part names one), then
    the fixture serial (read from an active fixture's driver when it reports one) and last
    the unit serial, one per site for a multi-site fixture. A reported value is used without
    a prompt, and one given as well must match it; otherwise a flag or environment value;
    otherwise a prompt the phase's policies call for.
    """
    if config.getoption("--collect-only", default=False):
        return
    needed = {r.name: r for r in phase_rules(config).requirements}
    orchestrator = is_orchestrator_mode(config)
    try:
        with _config_errors_as_usage(), _profile_errors_as_usage():
            reported = ReportedIdentity()
            if not orchestrator:
                reported = _connect_unit(config)
            _resolve_fixture_serial(config, needed.get("require_fixture_serial_number"))
            _resolve_unit_serial(
                config, needed.get("require_uut_serial_number"), reported, orchestrator=orchestrator
            )
    except BaseException:
        _disconnect_unit(config)
        raise


def _connect_unit(config: pytest.Config) -> ReportedIdentity:
    """Connect the part's driver (kept on ``config.stash`` for the ``uut`` fixture) and read
    what it reports; stop the run when that contradicts the part."""
    choice = select_part(config)
    if choice is None:
        return ReportedIdentity()
    part = load_part(choice[0])
    if not part.driver:
        return ReportedIdentity()
    fixture = load_chosen_fixture(config)
    try:
        driver = connect_unit_driver(
            part,
            fixture.site_uut_resource_name(get_current_site_index()) if fixture else None,
            mocked=mocks_active(config),
        )
    except Exception as exc:
        reason, fix = explain_connect_error(
            exc,
            "check the fixture's uut_resource_name and the cabling, or run with --mock-instruments",
        )
        raise ConfigError(
            file=choice[0],
            field="driver",
            problem=f"the unit's driver {part.driver!r} could not connect: {reason}",
            fix=fix,
        ) from exc
    if driver is None:
        return ReportedIdentity()
    config.stash[UNIT_DRIVER_KEY] = driver
    _hold_if_ending(config, UNIT_DRIVER_KEY)
    reported = read_reported_identity(driver)
    check_reported_part(
        reported,
        given_part_number=config.getoption("--uut-part-number"),
        given_revision=config.getoption("--uut-revision"),
        part_number=part.part_number,
        part_revision=part.revision,
        driver=part.driver,
    )
    if reported.part_number or reported.serial_number:
        config.stash[UNIT_IDENTITY_KEY] = UnitIdentity(reported=True)
    return reported


def _disconnect_unit(config: pytest.Config) -> None:
    """Disconnect the unit's driver and, if the pool has not taken it over, the fixture's."""
    _disconnect_driver(config, UNIT_DRIVER_KEY)
    _disconnect_driver(config, FIXTURE_DRIVER_KEY)


def _disconnect_driver(config: pytest.Config, key: pytest.StashKey[Any]) -> None:
    """Disconnect the driver held under *key*, once."""
    driver = config.stash.get(key, None)
    if driver is not None:
        try:
            del config.stash[key]
        except KeyError:  # another thread (Ctrl-\\) took it first
            return
        subject = "fixture driver" if key == FIXTURE_DRIVER_KEY else "UUT driver"
        disconnect_unit_driver(driver, subject)


def _hold_if_ending(config: pytest.Config, key: pytest.StashKey[Any]) -> None:
    """A driver connected while Ctrl-\\ ends the run is disconnected at once and the main thread
    waits for the process to end, so nothing connects after the end began."""
    signals = config.pluginmanager.get_plugin(STOP_SIGNALS_PLUGIN)
    if signals is not None and signals.skipping:
        _disconnect_driver(config, key)
        threading.Event().wait()


def _resolve_fixture_serial(config: pytest.Config, required: PolicyInForce | None) -> None:
    """Decide the fixture serial of a ``serialized: true`` fixture whose phase requires it:
    what an active fixture's own driver reports (connected here, before the fixture-serial
    prompt), else a prompt."""
    given = given_fixture_serial(config)
    fixture = load_chosen_fixture(config)
    serialized = bool(fixture and fixture.serialized)

    def prompt() -> str | None:
        if not identity_prompts_allowed(config):
            return None
        return ask_identity(
            config,
            "Fixture serial number",
            given_by="--fixture-serial-number <serial> or set TESTERKIT_FIXTURE_SERIAL_NUMBER",
            requirement=required,
        )

    reported = None
    if fixture is not None and fixture.driver and not is_worker_mode():
        # Connected once here (Y182); the instrument pool takes this connection over.
        driver = connect_fixture_driver(fixture, mocked=mocks_active(config))
        if driver is not None:
            config.stash[FIXTURE_DRIVER_KEY] = driver
            _hold_if_ending(config, FIXTURE_DRIVER_KEY)
            reported = read_fixture_reported_serial(driver)
    serial = resolve_fixture_serial(
        given=given,
        reported=reported,
        required=required,
        serialized=serialized,
        prompt=prompt,
    )
    config.option.fixture_serial_number = serial


def _resolve_unit_serial(
    config: pytest.Config,
    required: PolicyInForce | None,
    reported: ReportedIdentity,
    *,
    orchestrator: bool,
) -> None:
    """Decide the unit serial (one per site for a multi-site orchestrator) and record where
    it came from."""
    # A serial of only spaces is none, as a typed one is.
    flag = (config.getoption("--uut-serial-number") or "").strip() or None
    config.option.uut_serial_number = flag
    # --uut-serial-numbers is for the process that starts the sites. A site, and a --site run, have
    # their own serial, whatever addopts holds.
    one_site = is_worker_mode() or config.getoption("--site")
    if config.getoption("--uut-serial-numbers") and not one_site:
        return
    given = flag or os.environ.get("TESTERKIT_UUT_SERIAL_NUMBER", "").strip() or None

    if orchestrator:
        sites = _resolved_fixture_sites(config)
        if given and len(sites) > 1:
            raise ConfigError(
                field="--uut-serial-number",
                problem=f"one serial {given!r} was given for {len(sites)} sites",
                fix="each site needs its own serial: pass --uut-serial-numbers "
                "(0=SN1,1=SN2 or left=SN1,right=SN2), or leave it out to be asked per site",
            )
        if given or required is None:
            return
        serials: list[str] = []
        for site in sites:
            label = site_label(site.site_name, site.site_index)
            choice = resolve_serial(
                given=None,
                reported=None,
                required=required,
                prompt=lambda label=label: (
                    ask_identity(
                        config,
                        f"Serial number of the unit at site {label}",
                        given_by="--uut-serial-numbers <site=serial,...>",
                        requirement=required,
                    )
                    if identity_prompts_allowed(config)
                    else None
                ),
                flag="--uut-serial-numbers",
                env_var=None,
            )
            serials.append(f"{site.site_index}={choice.serial}")
            # The site gets the serial as a variable: it is told who answered for it.
            sources: dict[str, SourceWord] = dict(config.stash.get(VALUE_SOURCES_KEY, {}))
            sources[f"uut_serial_numbers.{site.site_index}"] = cast(SourceWord, choice.source)
            config.stash[VALUE_SOURCES_KEY] = sources
        if serials:
            config.option.uut_serial_numbers = ",".join(serials)
            try:
                CLIUUTProvider.parse_serials(config.option.uut_serial_numbers, sites)
            except UUTProviderError as exc:
                raise ConfigError(problem=str(exc), fix="give each site its own serial") from exc
        return

    names = ["uut_serial_number", "uut_serial_numbers"]
    if is_worker_mode():
        names.insert(0, f"uut_serial_numbers.{get_current_site_index()}")
    choice = resolve_serial(
        given=given,
        given_source=given_source(config.stash.get(VALUE_SOURCES_KEY, {}), *names),
        reported=reported.serial_number,
        required=required,
        prompt=lambda: (
            ask_identity(
                config,
                "Serial number of the unit under test",
                given_by="--uut-serial-number <serial> or set TESTERKIT_UUT_SERIAL_NUMBER",
                requirement=required,
            )
            if identity_prompts_allowed(config)
            else None
        ),
    )
    if choice.serial:
        config.option.uut_serial_number = choice.serial
        if choice.source == "reported":
            config.stash[UNIT_IDENTITY_KEY] = UnitIdentity(reported=True)
        else:
            identity = config.stash.get(UNIT_IDENTITY_KEY, UnitIdentity())
            config.stash[UNIT_IDENTITY_KEY] = identity.model_copy(
                update={"serial_source": choice.source}
            )


def _check_station_wiring(config) -> None:
    """Stop the session when the station is not in the profile's or fixture's ``stations:``."""
    check_sequence_parts(config)  # and when the part is not in the sequence's `parts:`
    choice = select_station(config)
    fixture = load_chosen_fixture(config)
    if choice is None:
        profile = get_active_profile()
        if profile is not None and profile.stations is not None:
            raise ConfigError(
                field="stations",
                problem=(
                    f"no station can be detected, and the profile's `stations:` lists "
                    f"{profile.stations}"
                ),
                fix=(
                    "add a station definition, pass --station-definition <id>, or give a listed "
                    "station a `hostname:` that matches this machine"
                ),
            )
    else:
        validate_phase_wiring(
            profile=get_active_profile(),
            station_chain=station_base_chain(choice[0]),
            fixture_config=fixture,
        )
    if fixture is None:
        return
    part_choice = select_part(config)
    selected = load_part(part_choice[0]) if part_choice else None
    check_fixture_fit(
        fixture,
        fixture_parts_to_check(fixture, selected),
        load_chosen_station(config) if choice else None,
        part_chain=part_base_chain(part_choice[0]) if part_choice else None,
    )


def _resolve_and_install_site(config) -> None:
    """Resolve which site this process is running against, install on ContextVars.

    Resolution chain:

    1. **Worker child** (``_TESTERKIT_SITE_INDEX`` env var set by orchestrator)
       — env wins. ``--site`` on the worker's invocation is a usage
       error (operator confusion: orchestrator already chose).
    2. **Operator-set** ``--site=N`` — validated against the resolved
       fixture's site list when one exists; an unknown site is a usage
       error so typos surface immediately.
    3. **Orchestrator parent** (multi-site fixture, no ``--site``,
       this process is *about to* dispatch per-site children) —
       leave the ContextVars unset. The orchestrator parent never runs
       a test itself (``pytest_runtestloop`` short-circuits before any
       fixture executes — see ``site_runner.is_orchestrator_mode``),
       so it never emits a RunStarted; whatever the getter's default
       resolves to is never observed for this process.
    4. **No fixture / single-site fixture** — leave the ContextVars
       unset too. Unlike case 3, this process DOES run tests, so
       ``get_current_site_index()`` matters here — its ``0`` default
       (see ``execution._state``) is what makes a bare single-UUT run
       record ``site_index=0`` rather than a null we can no longer
       represent.
    """
    env_site_index_str = os.environ.get("_TESTERKIT_SITE_INDEX")
    cli_site = config.getoption("--site")

    if env_site_index_str is not None:
        if cli_site:
            raise pytest.UsageError(
                "--site is for single-process runs; this process was spawned "
                "by the multi-site orchestrator (saw _TESTERKIT_SITE_INDEX env var). "
                "Use --uut-serial-numbers at the orchestrator level instead."
            )
        site_index = int(env_site_index_str)
        set_current_site_index(site_index)
        # Look up site_name from fixture config if available
        fixture_sites = _resolved_fixture_sites(config)
        site_name = next((s.site_name for s in fixture_sites if s.site_index == site_index), None)
        set_current_site_name(site_name)
        return

    fixture_sites = _resolved_fixture_sites(config)

    if cli_site:
        _refuse_site_with_serials(config)
        from testerkit.execution.sites import resolve_site_token

        try:
            resolved_index = resolve_site_token(cli_site, fixture_sites)
        except ValueError as exc:
            raise pytest.UsageError(f"--site={exc}") from exc
        cli_site_name = next(
            (s.site_name for s in fixture_sites if s.site_index == resolved_index), None
        )
        set_current_site_index(resolved_index)
        set_current_site_name(cli_site_name)
        return
    # Multi-site fixture without --site: this is the orchestrator
    # parent. It dispatches per-site children that each carry their
    # own site_index via env var; the parent never emits a RunStarted
    # of its own, so leaving the ContextVars unset is correct.
    #
    # No fixture / single-site fixture without --site: a real
    # single-process run. Leaving the ContextVars unset here is also
    # correct — get_current_site_index() resolves the unset case to 0.


def _refuse_site_with_serials(config) -> None:
    """``--uut-serial-numbers`` is never read by a ``--site`` run, so the two together are refused.

    One arrangement stays: serials that only a project's ``addopts`` states, overridden on
    this run by ``--site`` with the unit's own serial.
    """
    if not config.getoption("--uut-serial-numbers"):
        return
    typed = any(
        str(arg) == "--uut-serial-numbers" or str(arg).startswith("--uut-serial-numbers=")
        for arg in config.invocation_params.args
    )
    one_serial = (config.getoption("--uut-serial-number") or "").strip() or os.environ.get(
        "TESTERKIT_UUT_SERIAL_NUMBER", ""
    ).strip()
    if typed or not one_serial:
        raise pytest.UsageError(
            "--site and --uut-serial-numbers cannot be used together: a --site run tests one unit, "
            "so give its serial with --uut-serial-number."
        )


def _refuse_workers_with_sites(config, workers: int | None) -> None:
    """Refuse pytest-xdist *workers* with a fixture of several sites: each would run every site."""
    if not workers or config.option.collectonly:
        return
    with _config_errors_as_usage():
        if not is_orchestrator_mode(config):
            return
        fixture = find_fixture_file(config)
    assert fixture is not None  # what makes this process the sites' orchestrator
    raise pytest.UsageError(
        f"fixture {fixture.stem!r} has several sites, which TesterKit runs as one process each, "
        f"and pytest-xdist workers (`-n {workers}`, on the command line or in addopts) would "
        "run every site again. Fix: run with `-n 0`, or run one site with --site"
    )


def _resolved_fixture_sites(config) -> list[ResolvedSite]:
    """Return resolved sites from the fixture config, or ``[]``.

    Returns ``[]`` for single-site fixtures, missing fixtures, or load
    errors — callers treat any of those as "no site validation
    available," matching the pre-fixture / bringup-tier flow. Errors
    here must not block test collection; the normal config-loading
    path will surface a real error if one exists.
    """
    from testerkit.execution.sites import resolve_fixture_sites

    fixture_path = find_fixture_file(config)
    if fixture_path is None:
        return []
    try:
        fixture_config = load_fixture(fixture_path)
    except (ValidationError, yaml.YAMLError, OSError, ValueError):
        return []
    if not fixture_config.is_multi_site or not fixture_config.sites:
        return []
    return resolve_fixture_sites(fixture_config)


@pytest.hookimpl(tryfirst=True)
def pytest_collection_finish(session) -> None:
    """Choose the fixture once collection shows which steps need one (Y139, Y96).

    A flag, the profile or ``default_fixture`` named the fixture at startup; otherwise the
    only definition that fits is chosen here, and only when a selected step needs wiring.
    The unit and fixture serials are settled right after, so a fixture chosen here is
    treated like one named up front (Y67, Y182, Y179).
    """
    # From here a test may start a run of its own. An xdist controller never comes here: it keeps
    # the variable for a worker that it starts again after a crash.
    os.environ.pop(VALUE_SOURCES_ENV, None)
    try:
        _start_after_collection(session)
    except pytest.UsageError as exc:
        # An xdist controller collects nothing itself: hand it the reasons to show.
        output = getattr(session.config, "workeroutput", None)
        if output is not None:
            output[_REFUSED_OUTPUT] = str(exc)
        raise


def _start_after_collection(session: pytest.Session) -> None:
    """Check the launch, ask what is still open and connect, before the run opens."""
    config = session.config
    # First: before anything connects or a serial number is asked for.
    _refuse_masked_instruments(session)
    _check_step_values(session)
    with _config_errors_as_usage():
        if decide_implicit_fixture(config, session.items) is not None:
            _resolve_and_install_site(config)
            # Under `-n` only the workers collect, so only they know of this fixture.
            workers = getattr(config, "workerinput", {}).get("workercount")
            _refuse_workers_with_sites(config, workers)
        # The station is final here (a fixture chosen above adds its roles): check it once.
        station_model = load_run_station(config)
        if station_model is not None:
            check_identical_models_are_pinned(station_model, mocks_active(config))
    # What can be known now is checked before anything connects or anyone is asked for a serial.
    _check_limit_names(session)
    _check_limit_characteristics(session)
    _check_launch(session)
    if not config.option.collectonly:
        _check_prompt_pictures(session)
    _check_run_config(session)
    _ask_run_inputs(config)
    _resolve_serials(config)
    _refuse_opposite_nesting(session)
    # Last: connects the run's instruments and runs the pre-run checks (calibration, bands,
    # orphaned routes) before the run opens.
    connect_before_step_one(session)
    # A session whose every test the sequence or profile skips sets up no fixture, so the run
    # is opened here instead (Y218 (80)).
    if _all_skipped_by_config(session):
        from testerkit.pytest_plugin import open_skipped_run  # circular at module level

        open_skipped_run(session)


def _check_prompt_pictures(session: pytest.Session) -> None:
    """Read, check and keep the pictures of the prompts of every step that will run (``-k``
    and skipped steps left out), so that none is met missing or unusable after step 1."""
    store = picture_store(get_current_run_scope())
    for item in session.items:
        if item.get_closest_marker("skip"):
            continue
        step = item.stash.get(_STEP_PROMPT, None)
        try:
            if step is not None:
                if problem := picture_problem(step.prompt, f"{step.where}.prompt", store=store):
                    raise problem
            elif marks := list(item.iter_markers("testerkit_prompts")):
                prompts = code_layers(marks, item.nodeid).prompts
                check_prompt_pictures(prompts, store=store)
        except ConfigError as exc:
            raise pytest.UsageError(f"{item.nodeid}: {exc}") from exc


def _refuse_masked_instruments(session: pytest.Session) -> None:
    """Stop the run when a ``conftest.py``, a test file or a test class defines a fixture a
    station instrument is named for."""
    choice = select_station(session.config)
    station = load_run_station(session.config) if choice else None
    if choice is None or station is None:
        return
    clashes: list[str] = []
    for role in sorted(station.instruments or {}):
        for item in session.items:
            if (conftest := conftest_definition(item, role)) is not None:
                clashes.append(str(role_clash(role, Path(conftest), choice[0])))
                break
            if (defined := test_file_definition(item, role)) is not None:
                file, class_name = defined
                clashes.append(str(role_clash(role, Path(file), choice[0], class_name)))
                break
    if clashes:
        raise pytest.UsageError("\n".join(clashes))


def _check_run_config(session: pytest.Session) -> None:
    """Refuse a launch whose configuration files cannot be saved in ``run_config.yaml``.

    The run saves them when it opens, inside a session fixture, where a refusal would be an
    error on every test; so they are gathered here too, before anything connects.
    """
    config = session.config
    station = load_run_station(config)
    try:
        part = select_part(config)
        build_run_config(
            config,
            project_dir=run_folder(config),
            station_config=station,
            fixture_config=load_chosen_fixture(config),
            part=load_part(part[0]) if part else None,
            instrument_definitions=[
                i.definition for i in station.instruments.values() if i.definition
            ]
            if station
            else [],
        )
    except RunConfigNotSaved as exc:
        raise pytest.UsageError(str(exc)) from exc
    except (ConfigError, LookupError, OSError):
        return  # another check or the run itself reports it


# The params a step refers to that have no value, and the error of each argument of its test
# that gets none.
_NO_VALUE: pytest.StashKey[tuple[list[UnsetParam], list[str]]] = pytest.StashKey()


def _check_step_values(session: pytest.Session) -> None:
    """Refuse, before anything runs, a param or argument that a step which is going to run has
    no value for. A step that the run leaves out or skips needs none. A listing runs no step,
    so it warns: an editor's list of tests is one."""
    if session.testsfailed and not session.config.option.continue_on_collection_errors:
        return
    needs: dict[UnsetParam, dict[str, None]] = {}
    refused: dict[str, None] = {}
    for item in session.items:
        found = item.stash.get(_NO_VALUE, None)
        if found is None or _CONFIG_SKIP in item.stash or _certainly_skipped(item):
            continue
        for one in found[0]:
            needs.setdefault(one, {})[_step_key(item)] = None
        refused.update(dict.fromkeys(found[1]))
    errors = [*(str(one.error(list(steps))) for one, steps in needs.items()), *refused]
    if session.config.option.collectonly:
        for error in errors:
            show_config_warning(error)
    elif errors:
        raise pytest.UsageError("\n".join(errors))


def _all_skipped_by_config(session: pytest.Session) -> bool:
    """Whether there are tests and every one is skipped by a `skip:` of the sequence or profile."""
    config = session.config
    if config.option.collectonly or is_orchestrator_mode(config) or not session.items:
        return False
    return all(_CONFIG_SKIP in item.stash for item in session.items)


def _certainly_skipped(item: pytest.Item) -> bool:
    """True when the item's markers skip it whatever the run: ``skip``, or a ``skipif`` with a
    condition already true. A condition written as text is not judged here."""
    if item.get_closest_marker("skip") is not None:
        return True
    for mark in item.iter_markers("skipif"):
        conditions = (mark.kwargs["condition"],) if "condition" in mark.kwargs else mark.args
        if not conditions or any(c and not isinstance(c, str) for c in conditions):
            return True
    return False


def _check_limit_names(session: pytest.Session) -> None:
    """Refuse, before anything runs, a `when:` name a plain test's own limit judges by that
    none of its params supplies.

    Only the entries on the test function itself: a module's or class's also reach tests that
    never measure them. Every other limit is checked when the measurement is taken.
    """
    config = session.config
    goes_on = config.option.continue_on_collection_errors
    if config.option.collectonly or is_worker_mode() or (session.testsfailed and not goes_on):
        return
    parts: list[PartDefinition] | None = None
    for item in session.items:
        if (
            not isinstance(item, pytest.Function)
            or isinstance(item, SequenceStepItem)
            or _CONFIG_SKIP in item.stash
            or _certainly_skipped(item)
        ):
            continue
        # A method's markers from a profile may be its class's, so only the code's count there.
        own = marks_of(item.obj) if item.cls else item.own_markers
        names = {n for m in own if m.name == "testerkit_limits" for n in m.kwargs}
        if not names:
            continue
        with _config_errors_as_usage():
            limits = limits_of(item)[0]
        parent = item.parent
        matrix = parent.stash.get(VECTORS_MATRIX_KEY, {}) if parent is not None else {}
        supplied = dict(item_vector_params(item))
        for row in matrix.get(item.originalname, []):
            supplied.update(row)
        with _config_errors_as_usage():
            if parts is None:
                choice = select_part(config)
                parts = [load_part(choice[0])] if choice else []
            for name in sorted(names & set(limits)):
                try:
                    check_limit_names(name, limits[name], parts[0] if parts else None, supplied)
                except ConfigError as exc:
                    raise pytest.UsageError(f"{item.nodeid}: {exc}") from exc


def _check_limit_characteristics(session: pytest.Session) -> None:
    """Refuse, before anything runs, a limit of a test or step that names a characteristic the
    run's part doesn't have. One that several tests get, from the top of a sequence or a marker
    of a class or module, warns: not every one of them may measure it, and the one that does
    errors."""
    config = session.config
    goes_on = config.option.continue_on_collection_errors
    if config.option.collectonly or is_worker_mode() or (session.testsfailed and not goes_on):
        return
    with _config_errors_as_usage():
        choice = select_part(config)
        part = load_part(choice[0]) if choice else None
    if part is None:
        return
    warned: set[str] = set()
    for item in session.items:
        if (
            not isinstance(item, pytest.Function)
            or _CONFIG_SKIP in item.stash
            or _certainly_skipped(item)
        ):
            continue
        with _config_errors_as_usage():
            limits = limits_of(item)[0]
        own = _own_limit_names(item)
        for name, limit in limits.items():
            for char_id in unknown_characteristics(limit, [part]):
                error = unknown_characteristic_error(part, char_id, field=f"limits.{name}")
                if name in own:
                    raise pytest.UsageError(f"{item.nodeid}: {error}")
                if str(error) not in warned:
                    warned.add(str(error))
                    show_config_warning(str(error))


def _own_limit_names(item: pytest.Function) -> set[str]:
    """The limits of *item* that are its own test's or step's, and no other's."""
    # A sequence step's markers hold every layer merged: its test's own are on the function,
    # and the file says which names it and the step state.
    step = isinstance(item, SequenceStepItem)
    marks = marks_of(item.obj) if step else item.own_markers
    names = {n for m in marks if m.name == "testerkit_limits" for n in m.kwargs}
    if step:
        names |= item.stash.get(FILE_LIMITS, frozenset())
    return names - item.stash.get(DEFAULT_LIMITS, frozenset())


def _check_launch(session: pytest.Session) -> None:
    """Hold the launch to its phase's policies (:func:`check_launch`). A listing is never refused,
    a site was checked by its orchestrator, and collection errors that stop the session are
    reported instead."""
    config = session.config
    goes_on = config.option.continue_on_collection_errors
    if config.option.collectonly or is_worker_mode() or (session.testsfailed and not goes_on):
        return
    selected = set(session.items)
    left_out = [
        item.name
        for item in config.stash.get(_ALL_STEP_ITEMS, [])
        if item not in selected and _CONFIG_SKIP not in item.stash
    ]
    # The steps of a file that could not be collected do not run either.
    failed = config.stash[_COLLECTION_FAILURES_KEY].nodeids
    left_out += [f"{nodeid} (could not be collected)" for nodeid in failed]
    running = [item for item in session.items if _CONFIG_SKIP not in item.stash]
    with _config_errors_as_usage(), _profile_errors_as_usage():
        check_launch(session, running, left_out)


class _CollectionFailures:
    """The files and classes that could not be collected."""

    def __init__(self) -> None:
        self.nodeids: list[str] = []

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if report.failed:
            self.nodeids.append(report.nodeid)


def pytest_terminal_summary(terminalreporter: Any, config: pytest.Config) -> None:
    """End with the phase the run was saved in, also under ``-q``."""
    if notice := update_notice():  # a plain line: it fails no run that errors on warnings
        terminalreporter.write_line(f"testerkit: {notice}")
    if is_worker_mode() or config.option.collectonly:
        return
    # An xdist controller opens no run of its own; its workers' runs are this launch's.
    if config.stash.get(RAN_KEY, False) or config.pluginmanager.hasplugin("dsession"):
        # Without the header, what it says of an unlisted phase comes here.
        if config.option.verbose < 0 or config.option.no_header:
            project = config.stash.get(PROJECT_KEY, None) or load_project_defaults()
            if unlisted := unlisted_phase_line(phase_rules(config).phase, project):
                terminalreporter.write_line(f"testerkit: {unlisted}")
        terminalreporter.write_line(phase_line(config))


def pytest_report_collectionfinish(config, items: list[pytest.Item]) -> list[str]:
    """The ``fixture:  <id>   (<why>)`` session line, once the fixture is chosen, and what
    ``--pdb`` turned off."""
    choice = select_fixture(config)
    lines = [f"fixture:  {choice[0].stem}   ({choice[1]})"] if choice else []
    if config.stash.get(_RETRIES_OFF, False):
        lines.append("--pdb: retries are off in this run")
    if not is_worker_mode():
        if _header_left_out(config) and (mocks := _mock_station_roles(config)):
            lines.append(_mock_line(mocks))
        lines += _mocked_method_lines(config, items)
    return lines


def pytest_collection_modifyitems(config, items: list[pytest.Item]) -> None:
    """Apply active-profile markers/filters, then capture the item list.

    Three passes:

    1. **Profile application** (only when a profile is active): lay the profile's
       ``steps:`` entries over the discovered tests as markers, and skip the tests it
       skips.

    2. **Class-level-sweep reordering**: pytest's natural collection order
       for a class-level ``testerkit_sweeps`` marker is method-first (all
       conditions of warmup, then all of efficiency...). The intended
       hardware-test order is condition-first (full sequence per condition).
       Reorder so the class sequence runs once per condition.

    3. **Snapshot** every collected item into ``_collected_items`` with
       sequence-relative ``step_index``, ``vector_index``, and
       ``vector_count_planned`` so the step manifest can report not-started
       steps and detect unrun sweep variants after execution.

    The snapshot captures markers **after** profile injection, so the
    manifest reflects the effective marker set.
    """
    _apply_cascade_to_items(items)
    _translate_retry_markers(items)
    _turn_retries_off_under_pdb(config, items)
    _stash_sweep_dimensions(items)
    _reorder_class_sweep_items(items)

    collected = _build_collected_items(items)
    set_collected_items(collected)

    _check_profile_keys(config)


def _extract_sweep_param_names(marker: pytest.Mark) -> set[str]:
    """Return the parameter names declared by one ``testerkit_sweeps`` marker.

    The inline form is ``testerkit_sweeps([{argname: argvalues, ...}, ...])``
    — args[0] is a list of axis-group dicts, each dict's keys are the
    parametrize argnames. The keyword form is ``testerkit_sweeps(argname=values)``
    — kwargs supply the names directly. We accept both shapes.
    """
    names: set[str] = set()
    if marker.args:
        payload = marker.args[0]
        if isinstance(payload, list):
            for entry in payload:
                if isinstance(entry, dict):
                    names.update(k for k in entry.keys() if not k.startswith("_"))
                elif isinstance(entry, SweepEntry):
                    names.update(entry.root.keys())
    names.update(k for k in marker.kwargs.keys() if not k.startswith("_"))
    return names


# Stash key for per-item sweep-dimension resolution. Populated during
# ``pytest_collection_modifyitems`` and read by both ``_reorder_class_sweep_items``
# (sort key) and ``_ensure_class_container`` (boundary detection).
_SWEEP_DIMS_KEY: pytest.StashKey[tuple[frozenset[str], frozenset[str]]] = pytest.StashKey()


def _class_sweep_names(node: pytest.Class) -> set[str]:
    """The names the ``testerkit_sweeps`` markers of one class itself sweep."""
    names: set[str] = set()
    for mark in getattr(node, "own_markers", []):
        if mark.name == "testerkit_sweeps":
            names.update(_extract_sweep_param_names(mark))
    return names


def _resolve_sweep_dimensions(
    item: pytest.Item,
) -> tuple[frozenset[str], frozenset[str]]:
    """Return ``(outer_param_names, inner_param_names)`` for an item.

    Outer params come from ``testerkit_sweeps`` markers attached to the
    enclosing class nodes — they define the sequence iterations a class
    container should split into. Inner params are everything else in
    ``callspec.params`` (method-level ``testerkit_sweeps``, any
    ``pytest.mark.parametrize`` at either level, ``vectors``-fixture
    expansions).

    ``inner`` is computed by subtraction: ``inner = all_callspec_params - outer``.
    That makes the helper resilient to unknown marker sources — anything
    not explicitly recognized as outer falls through to inner.
    """
    all_params = frozenset(item_vector_params(item))

    # A sequence step's outer params are the keys of its sequence's own loop.
    outer: set[str] = set(item.stash.get(STEP_OUTER, {}))
    if "testerkit_sweeps" not in item.stash.get(REPLACED_MARKS, {}):
        for node in class_nodes(item):
            outer.update(_class_sweep_names(node))

    outer_frozen = frozenset(outer) & all_params
    inner_frozen = all_params - outer_frozen
    return outer_frozen, inner_frozen


def _stash_sweep_dimensions(items: list[pytest.Item]) -> None:
    """Populate ``_SWEEP_DIMS_KEY`` on every item.

    Called once during ``pytest_collection_modifyitems`` so downstream
    readers (sort key, container boundary detection) hit a cached value
    instead of re-walking the parent tree.
    """
    for item in items:
        item.stash[_SWEEP_DIMS_KEY] = _resolve_sweep_dimensions(item)


def _outer_values_for(item: pytest.Item) -> tuple[tuple[str, Any], ...]:
    """Return the sorted ``(name, value)`` tuple of outer-dim params for an item.

    Reads from the stashed ``_SWEEP_DIMS_KEY`` if present; otherwise
    falls back to fresh resolution (e.g., for items synthesized after
    ``pytest_collection_modifyitems``).
    """
    if _SWEEP_DIMS_KEY in item.stash:
        outer_names = item.stash[_SWEEP_DIMS_KEY][0]
    else:
        outer_names = _resolve_sweep_dimensions(item)[0]
    params = item_vector_params(item)
    return tuple(sorted((name, params[name]) for name in outer_names if name in params))


def _class_at(item: pytest.Item, depth: int) -> pytest.Class | None:
    """The class node *depth* classes deep around a test; a sequence step is collected in pass
    order already, so it is never reordered."""
    if isinstance(item, SequenceStepItem):
        return None
    nodes = class_nodes(item)
    return nodes[depth] if depth < len(nodes) else None


def _reorder_class_sweep_items(items: list[pytest.Item], depth: int = 0) -> None:
    """Reorder class-level-sweep items so the full sequence runs per condition.

    pytest's default for a class-level parametrize / ``testerkit_sweeps`` marker:
    ``warmup[0], warmup[1], efficiency[0], efficiency[1]`` (method-first).
    Hardware-test intent: ``warmup[0], efficiency[0], warmup[1], efficiency[1]``
    (condition-first).

    Walks the items list looking for runs of items of one class. Within each run, re-sorts by
    (the class's sweep pass, definition order of its methods and inner classes), both as pytest
    collected them, then does the same for the inner classes of each pass. Items outside a
    class (root-level, method-level sweeps) are untouched.
    """

    def _pass_of(item: pytest.Item) -> tuple[tuple[str, str], ...]:
        # The values, not ``callspec.indices``: those count alike on every axis when a
        # sweep lowers to several ``parametrize`` calls.
        values = _containers_for(item)[depth]["outer_values"]
        return tuple((name, repr(value)) for name, value in values)

    i = 0
    while i < len(items):
        cls = _class_at(items[i], depth)
        if cls is None:
            i += 1
            continue
        j = i + 1
        while j < len(items) and _class_at(items[j], depth) is cls:
            j += 1
        # pytest collects method by method, each with its first layer changing slowest.
        # Both orders are kept by first appearance; sorting by value or name would not.
        members: dict[Any, int] = {}
        passes: dict[tuple[tuple[str, str], ...], int] = {}

        def _sort_key(item: pytest.Item) -> tuple[int, int]:
            member = _class_at(item, depth + 1) or getattr(item, "originalname", item.name)
            return (
                passes.setdefault(_pass_of(item), len(passes)),
                members.setdefault(member, len(members)),
            )

        # A stable sort: a method's own sweeps stay in pytest's order within its pass.
        group = sorted(items[i:j], key=_sort_key)
        start = 0
        for end in range(1, len(group) + 1):
            if end == len(group) or _pass_of(group[end]) != _pass_of(group[start]):
                inner = group[start:end]
                _reorder_class_sweep_items(inner, depth + 1)
                group[start:end] = inner
                start = end
        items[i:j] = group
        i = j


def _step_function_name(item: pytest.Item, func: Any, fallback: str) -> str:
    """The name a step records: a sequence step's own name, else the test function's."""
    if isinstance(item, SequenceStepItem):
        return item.originalname
    return func.__name__ if func is not None else fallback


def _container_of(item: pytest.Item) -> tuple[Any, str] | None:
    """The innermost group an item runs inside: ``(identity, path)``, or ``None`` outside any.

    A test class is one; so is a sequence whose own ``sweeps`` loop its steps, and so is a
    call step (the steps of the sequence it calls).
    """
    if isinstance(item, SequenceStepItem):
        groups = item.stash.get(_STEP_GROUPS, [])
        return (groups[-1].group, groups[-1].group.path) if groups else None
    classes = [node.obj for node in class_nodes(item)]
    return (classes[-1], class_path(classes)) if classes else None


def _call_prefix(item: pytest.Item) -> str:
    """The path of the innermost call a sequence step runs under (``""`` at the top level)."""
    for ref in reversed(item.stash.get(_STEP_GROUPS, [])):
        if ref.group.kind == "call":
            return ref.group.path
    return ""


def _enclosing_name(item: pytest.Item) -> str | None:
    """The name of the group a step nests under on the logger's step stack."""
    if isinstance(item, SequenceStepItem):
        groups = item.stash.get(_STEP_GROUPS, [])
        return groups[-1].group.name if groups else None
    container = _container_of(item)
    return container[0].__name__ if container is not None else None


# The position of the item's step in the plan: one entry per step, so every vector and pass
# of a step shares it.
_MANIFEST_INDEX: pytest.StashKey[int] = pytest.StashKey()
# The item's own 0-based position among the items of its step.
_ITEM_VECTOR_INDEX: pytest.StashKey[int] = pytest.StashKey()
# A sweep layer is ``{name: [values]}`` or ``{name: {generator: {args}}}`` as written;
# layers multiply, the first outermost.
SweepLayers = list[dict[str, Any]]
# The values of sweeps by name, as written: the objects themselves, not their JSON form.
SweepValues = dict[str, list[Any]]
# A native test's sweep layers by function name, on the node it hangs under: the layers of
# the class- and module-level sweeps its passes loop over, the layers of its own vectors, and
# the values of both as written.
SWEEP_LAYERS_KEY: pytest.StashKey[dict[str, tuple[SweepLayers, SweepLayers, SweepValues]]] = (
    pytest.StashKey()
)
# The selected sequence's declared params with their final values: the run's own inputs.
SEQUENCE_PARAMS_KEY: pytest.StashKey[dict[str, Any]] = pytest.StashKey()
# A sequence step's own sweep layers (the effective ``sweeps:``).
_STEP_SWEEP_LAYERS: pytest.StashKey[SweepLayers] = pytest.StashKey()
# The position of each call's group row at the level it sits at, by the call's path.
_GROUP_STEP_INDEX: pytest.StashKey[dict[str, int]] = pytest.StashKey()


def _item_row_target(item: pytest.Item) -> str:
    """The ``step_target`` a step row carries: a sequence step's ``test:`` value, else the
    node id without the ``[variant]`` id (each variant is its own vector row)."""
    test = item.stash.get(_STEP_TEST, None)
    if test is not None:
        return test
    if isinstance(item, pytest.Function) and item.parent is not None:
        return f"{item.parent.nodeid}::{item.originalname}"
    return item.nodeid


def _item_step_path(item: pytest.Item, func: Any, fallback: str) -> str:
    """The step's unique path: ``Class/function`` inside a class (``Outer/Inner/function`` inside
    two), else the step's own name.

    A sequence step is recorded at the top level even when its sequence's own ``sweeps`` loop
    it (Y76); inside a call it is ``<call path>/<step>``.
    """
    name = _step_function_name(item, func, fallback)
    if isinstance(item, SequenceStepItem):
        prefix = _call_prefix(item)
        return f"{prefix}/{name}" if prefix else name
    container = _container_of(item)
    if container is None:
        return name
    return f"{container[1]}/{name}"


def _build_collected_items(
    items: list[pytest.Item], skipped: Iterable[pytest.Item] = ()
) -> list[CollectedItem]:
    """Build the manifest with sequence-relative indices and planned counts.

    Identity-tuple extraction is pytest-specific (lives here); the
    sequence-relative ``step_index`` / ``vector_index`` / planned-count
    algorithm is runner-neutral (in :mod:`testerkit.data._collection_indices`)
    so the OpenHTF / unittest adapters can reuse it.

    *skipped* are the steps narrowed away at collection: they are not run through pytest,
    but they are planned (with their ``skip_reason``) so their SKIPPED records derive from
    the plan.
    """
    if skipped:
        items = sorted([*items, *skipped], key=lambda i: i.stash[_STEP_POSITION])
    keys: list[StepKey] = []
    func_names: list[str] = []
    # ``None``: a call's placeholder. A call's group row takes a position at the level it
    # sits at, in the order the call is reached: a placeholder key at that level stands for
    # it, and its index is taken out again. ``calls`` holds the groups of its first step.
    owners: list[pytest.Item | None] = []
    calls: dict[int, tuple[list[_GroupRef], int, str | None]] = {}
    reserved: set[str] = set()
    # The calls with a step that is not skipped: the other calls run nothing (Y218 (91)).
    runs_something = {
        ref.group.path
        for item in items
        if not (_skipped_without_running(item) or _code_skip_reason(item))
        for ref in item.stash.get(_STEP_GROUPS, [])
        if ref.group.kind == "call"
    }
    for item in items:
        groups = item.stash.get(_STEP_GROUPS, [])
        for position, ref in enumerate(groups):
            if ref.group.kind == "call" and ref.group.path not in reserved:
                reserved.add(ref.group.path)
                parent = groups[position - 1].group.path if position else ""
                keys.append(("", parent, f"call:{ref.group.path}"))
                func_names.append("")
                # A call skipped by its own `skip:` keeps that reason; a call whose steps are
                # all skipped is SKIPPED with no message (the steps carry theirs, Y218 (91)).
                call_skip = ref.group.skip
                if call_skip is None and ref.group.path not in runs_something:
                    call_skip = ""
                calls[len(owners)] = (groups, position, call_skip)
                owners.append(None)
        # A class's container row takes a position too, so every row of the run has its own.
        for node in [] if isinstance(item, SequenceStepItem) else class_nodes(item):
            if f"class:{node.nodeid}" not in reserved:
                reserved.add(f"class:{node.nodeid}")
                keys.append(("", "", f"class:{node.nodeid}"))
                func_names.append("")
                owners.append(None)
        parts = item.nodeid.rsplit("::", 1)
        func_name = parts[-1] if len(parts) > 1 else item.name
        func_names.append(func_name)
        owners.append(item)
        func = getattr(item, "function", None)
        container = _container_of(item)
        mod = getattr(item, "module", None)
        original = getattr(item, "originalname", func_name)
        keys.append(
            (
                mod.__name__ if mod else "",
                container[1] if container else "",
                _step_function_name(item, func, original),
            )
        )

    group_rows: dict[str, int] = {}
    placed: list[tuple[pytest.Item | None, StepKey, str, tuple[int, int, int], int]] = []
    for at, (owner, key, func_name, triple) in enumerate(
        zip(owners, keys, func_names, assign_indices(keys), strict=True)
    ):
        if owner is None:
            group_rows[key[2].removeprefix("call:")] = triple[0]
        placed.append((owner, key, func_name, triple, at))

    # One plan entry per step: the items of a step (its vectors, its passes) share it.
    collected: list[CollectedItem] = []
    entry_of: dict[StepKey, int] = {}
    seen_params: set[tuple[int, str, str]] = set()
    for item, key, func_name, (step_idx, vec_idx, _planned), at in placed:
        if item is None:
            if at not in calls:
                continue  # a class container: it takes a position, not a plan entry
            # A call has its own entry: its group record derives from it.
            groups, position, call_skip = calls[at]
            group = groups[position].group
            above = [layer for ref in groups[:position] for layer in ref.group.sweeps]
            collected.append(
                CollectedItem(
                    step_target=group.target,
                    step_path=group.path,
                    step_index=step_idx,
                    step_type="sequence",
                    step_section=group.section,
                    vector_count_planned=len(sweep_layer_rows(group.sweeps)),
                    sweeps=json_safe(group.sweeps),
                    outer_sweeps=json_safe([dict(layer) for layer in above]),
                    skip_reason=call_skip,
                )
            )
            _plan_sweep_values(collected[-1], _layer_values([*above, *group.sweeps]))
            continue
        item.stash[_GROUP_STEP_INDEX] = group_rows
        item.stash[_ITEM_VECTOR_INDEX] = vec_idx
        if key in entry_of:
            item.stash[_MANIFEST_INDEX] = entry_of[key]
            _plan_params(collected, entry_of[key], item, seen_params)
            continue
        # step_path mirrors what ``logger.start_step`` records for the
        # executed StepStarted — ``ClassName/function_name`` for class-
        # nested methods, plain ``function_name`` for module-level.
        # ``func_name`` here is parsed from the nodeid and INCLUDES the
        # parametrize ``[N]`` suffix, which the logger does NOT use
        # (the logger reads ``func.__name__``).  Strip the suffix so the
        # manifest and event streams share one step_path per logical
        # step and the materializer's GROUP BY ``(step_path, vector_index)``
        # folds the parametrize variants onto a single step row.
        func = getattr(item, "function", None)
        step_path = _item_step_path(item, func, func_name)

        outer_layers, own_layers = _item_sweep_layers(item)
        entry_of[key] = item.stash[_MANIFEST_INDEX] = len(collected)
        collected.append(
            CollectedItem(
                step_target=_item_row_target(item),
                markers=join_marker_names(item.iter_markers(), sort=True),
                step_path=step_path,
                step_index=step_idx,
                step_type=item.stash.get(_STEP_KIND, "test"),
                step_section=_item_section(item),
                vector_count_planned=len(sweep_layer_rows(own_layers)),
                sweeps=own_layers,
                outer_sweeps=outer_layers,
                skip_reason=_skipped_without_running(item) or _code_skip_reason(item),
            )
        )
        _plan_sweep_values(collected[-1], _item_sweep_values(item))
        _plan_params(collected, entry_of[key], item, seen_params)
    return collected


def _plan_sweep_values(entry: CollectedItem, values: SweepValues) -> None:
    """Name in ``stdf_values`` each swept name that has a value which doesn't count in an STDF
    test number, with the values that do (Y345). Judged on the values as written: their JSON
    form no longer says what they were."""
    for name, of_name in values.items():
        counting = [v for v in of_name if keeps_value(v)]
        if len(counting) < len(of_name):
            stored = (json_safe(v) for v in counting)
            entry.stdf_values[name] = list({value_key(v): v for v in stored}.values())


def _plan_params(
    collected: list[CollectedItem],
    position: int,
    item: pytest.Item,
    seen: set[tuple[int, str, str]],
) -> None:
    """Add to the entry at *position* the values that *item* has from a fixture's ``params`` or from
    ``pytest_generate_tests``: the names of its parametrization that no sweep layer holds.
    A name that starts with ``_`` is not saved as an input, so it is left out. *seen* holds
    what is already in the plan, so that a step with many variants costs no more per variant."""
    entry = collected[position]
    callspec = getattr(item, "callspec", None)
    if callspec is None:
        return
    swept = {name for layer in [*entry.outer_sweeps, *entry.sweeps] for name in layer}
    for name, value in callspec.params.items():
        if name in swept or name.startswith("_"):
            continue
        values = entry.stdf_values.setdefault(name, [])
        if is_simple(value):
            stored = json_safe(value)
            key = (position, name, value_key(stored))
            if key not in seen:
                seen.add(key)
                values.append(stored)


def _item_section(item: pytest.Item) -> str | None:
    """The list of its sequence a step item sits in (``setup``, ``main`` or ``cleanup``); None
    for a plain pytest test."""
    levels = levels_of(item)
    return levels[-1].section if levels else None


def _skipped_without_running(item: pytest.Item) -> str | None:
    """The reason a step does not run: a `skip:` of the sequence or profile, or not selected."""
    return item.stash.get(_CONFIG_SKIP, None) or item.stash.get(_SKIP_REASON, None)


def _code_skip_reason(item: pytest.Item) -> str | None:
    """The reason of an unconditional ``@pytest.mark.skip`` the test carries in code, if any."""
    marker = item.get_closest_marker("skip")
    if marker is None:
        return None
    if "reason" in marker.kwargs:
        return str(marker.kwargs["reason"])
    return str(marker.args[0]) if marker.args else "unconditional skip"


def _item_sweep_layers(item: pytest.Item) -> tuple[SweepLayers, SweepLayers]:
    """``(outer, own)`` sweep layers of an item's step, as the plan stores them.

    *outer* is the sweeps of the groups the step runs inside (a sequence's own loop, a
    call's sweeps, a class-level sweep); *own* is the step's own vectors.
    """
    if isinstance(item, SequenceStepItem):
        outer = [
            dict(layer) for ref in item.stash.get(_STEP_GROUPS, []) for layer in ref.group.sweeps
        ]
        return json_safe(outer), json_safe(item.stash.get(_STEP_SWEEP_LAYERS, []))
    outer, own, _ = _native_sweeps(item)
    return json_safe(outer), json_safe(own)


def _native_sweeps(item: pytest.Item) -> tuple[SweepLayers, SweepLayers, SweepValues]:
    """What :func:`_stash_sweep_layers` kept for a native test."""
    parent = item.parent
    layers = parent.stash.get(SWEEP_LAYERS_KEY, {}) if parent is not None else {}
    return layers.get(getattr(item, "originalname", item.name), ([], [], {}))


def _item_sweep_values(item: pytest.Item) -> SweepValues:
    """The values of the sweeps of an item's step, those around it included, as written."""
    if not isinstance(item, SequenceStepItem):
        return _native_sweeps(item)[2]
    around = [layer for ref in item.stash.get(_STEP_GROUPS, []) for layer in ref.group.sweeps]
    return _layer_values([*around, *item.stash.get(_STEP_SWEEP_LAYERS, [])])


def _layer_values(layers: SweepLayers) -> SweepValues:
    """The values that sweep layers list. A generator (``{linear: ...}``) makes only numbers
    and text, which all count."""
    found: SweepValues = {}
    for layer in layers:
        for name, values in layer.items():
            if isinstance(values, list):
                found.setdefault(name, []).extend(values)
    return found


def _call_values(calls: list[tuple[Any, list[Any], dict[str, Any]]]) -> SweepValues:
    """The values that the test gets from parametrize calls, by name."""
    found: SweepValues = {}
    for argnames, argvalues, _extra in calls:
        names = parametrize_argnames(argnames)
        for raw in argvalues:
            row = parametrize_row(argnames, raw)
            if isinstance(row, (tuple, list)):  # pytest or the loop reports any other row
                for name, value in zip(names, row, strict=False):
                    found.setdefault(name, []).append(value)
    return found


def _translate_retry_markers(items: list[pytest.Item]) -> None:
    """Pytest adapter — translate ``testerkit_retry`` markers into ``pytest.mark.flaky``.

    Most-specific marker wins when multiple stack from different scopes
    (file → class → test → profile). The validation + flaky-kwarg
    mapping is runner-neutral; only the destination marker is pytest's.
    """
    for item in items:
        retry_markers = field_markers(item, "testerkit_retry")
        if not retry_markers:
            continue
        for stated in retry_markers:
            if stated.args:
                raise pytest.UsageError(
                    f"{item.nodeid}: testerkit_retry takes named arguments only: write "
                    f"@pytest.mark.testerkit_retry(max_retries={stated.args[0]!r})"
                )
        marker = retry_markers[0]
        try:
            retry_config = RetryConfig.model_validate(dict(marker.kwargs))
        except ValueError as exc:
            raise pytest.UsageError(f"{item.nodeid}: invalid testerkit_retry — {exc}") from exc
        # A retry a sequence or profile states goes in front, so it beats a ``flaky`` in code
        # (Y131). Between code markers the order stays as written.
        from_file = any(marker is own for own in item.own_markers) and not any(
            marker is code for code in marks_of(getattr(item, "obj", None))
        )
        flaky_kwargs = retry_config_to_flaky_kwargs(retry_config)
        # A sequence step's delay is waited for by the sequence, so that a stop or a time limit
        # can end it (pytest-rerunfailures' own wait can't be ended).
        delay = None
        if isinstance(item, SequenceStepItem):
            delay = flaky_kwargs.pop("reruns_delay", None)
        apply_when(item, retry_config, flaky_kwargs)
        item.add_marker(pytest.mark.flaky(**flaky_kwargs), append=not from_file)
        if delay:
            item.stash[_RETRY_DELAY] = (delay, flaky_kwargs)


# The seconds between two attempts of a sequence step, with the retry mark they belong to.
_RETRY_DELAY: pytest.StashKey[tuple[float, dict[str, Any]]] = pytest.StashKey()


def _delay_before_retry(item: pytest.Item) -> float:
    """The delay this plugin waits before the next attempt of *item*."""
    seconds, retry_mark = item.stash.get(_RETRY_DELAY, (0.0, None))
    mark = item.get_closest_marker("flaky")
    if mark is None or mark.kwargs != retry_mark:
        return 0.0  # a `flaky` written in code: its delay is pytest-rerunfailures'
    return seconds


def _tell_as_failed(report: pytest.TestReport, reason: str) -> None:
    """No attempt follows the one *report* is of: report it failed, with *reason* first."""
    report.outcome = "failed"
    told: Any = report.longrepr
    crash = getattr(told, "reprcrash", None)
    if crash is None:
        report.longrepr = f"{reason}: {told}"
    else:
        crash.message = f"{reason}: {crash.message}"
        told.addsection("no further attempt", reason)


_RETRIES_OFF: pytest.StashKey[bool] = pytest.StashKey()


def _turn_retries_off_under_pdb(config: pytest.Config, items: list[pytest.Item]) -> None:
    """With ``--pdb`` no test is retried: the prompt opens at the first failure (Y300).

    pytest-rerunfailures stops the run at a test with reruns, so each gets a mark for none, in
    front of whatever asked for them.
    """
    if not config.getoption("usepdb"):
        return
    for item in items:
        mark = item.get_closest_marker("flaky")
        if mark is None or not mark.kwargs.get("reruns", mark.args[0] if mark.args else 1):
            continue
        item.add_marker(pytest.mark.flaky(reruns=0), append=False)
        config.stash[_RETRIES_OFF] = True


class _DiscoveredTests:
    """Sees every collected test before ``-k`` / ``-m`` deselect any, for profile key matching."""

    def __init__(self) -> None:
        self.tests: list[tuple[str | None, str, str]] = []

    @pytest.hookimpl(tryfirst=True)
    def pytest_collection_modifyitems(self, items: list[pytest.Item]) -> None:
        self.tests = []
        for item in items:
            if isinstance(item, pytest.Function) and not isinstance(item, SequenceStepItem):
                cls_name, func_name = node_cls_func(item)
                self.tests.append((cls_name, func_name or item.name, item.nodeid))


_DISCOVERED_KEY = pytest.StashKey[_DiscoveredTests]()


def _check_profile_keys(config: pytest.Config) -> None:
    """A profile without a sequence: each ``steps:`` key names one collected test.

    A name matching several tests, or a key matching none, is a usage error. ``-k`` / ``-m``
    deselections are seen in full. When the command line names test paths, pytest collects only
    those, so a key naming a test elsewhere is told from a typo by reading the project's other
    test files without importing them: a key that names a test there stays silent, a key that
    names none is an error.
    """
    profile = get_active_profile()
    seen = config.stash.get(_DISCOVERED_KEY, None)
    if profile is None or not profile.steps or seen is None or select_sequence(config):
        return
    name = get_active_profile_name() or ""
    try:
        for key, nodes in ambiguous_keys(profile, seen.tests).items():
            raise ambiguous_key_error(name, key, nodes)
        missing = unmatched_keys(profile, seen.tests)
        # Test paths, and a start below the project folder, both collect only a part.
        started = Path(config.invocation_params.dir).resolve()
        below = (folder := project_folder()) is not None and folder.resolve() in started.parents
        if missing and (below or command_line_test_paths(config)):
            elsewhere = static_tests(
                run_folder(config),
                scan=[config.rootpath / path for path in config.getini("testpaths")] or None,
                files=config.getini("python_files"),
                functions=config.getini("python_functions"),
                classes=config.getini("python_classes"),
                skip_dirs=config.getini("norecursedirs"),
            )
            missing = unmatched_keys(profile, [*seen.tests, *elsewhere])
        if missing:
            raise no_test_error(name, missing[0])
    except ConfigError as exc:
        raise pytest.UsageError(str(exc)) from exc


def _enforce_no_inline_stacking(item: pytest.Item) -> None:
    """Pytest adapter — count inline ``testerkit_X`` markers; delegate to runner-neutral check."""
    try:
        enforce_no_inline_stacking([m.name for m in item.own_markers])
    except StackedMarkersError as exc:
        raise pytest.UsageError(f"{item.nodeid}: {exc}") from exc


def _enforce_judged_once(item: pytest.Item) -> None:
    """A prompt's ``limit:`` and a ``testerkit_limits`` entry of one name: a usage error."""
    judging = [
        m for m in item.iter_markers() if m.name in ("testerkit_limits", "testerkit_prompts")
    ]
    with _config_errors_as_usage():
        layers = code_layers(judging, item.nodeid)
    try:
        check_prompt_limits(layers.prompts, layers.limits)
    except ConfigError as exc:
        raise pytest.UsageError(f"{item.nodeid}: {exc}") from exc


def _entry_for_item(item: pytest.Item) -> TestEntry:
    """The marker fields the active profile gives one discovered test."""
    if not isinstance(item, pytest.Function):
        return TestEntry()
    cls_name, func_name = node_cls_func(item)
    return discovered_entry(get_active_profile(), cls_name, func_name or item.name, item.nodeid)


def _skip_for_item(item: pytest.Function) -> SkipChoice | None:
    """The ``skip:`` the active profile states for one discovered test, or ``None``."""
    cls_name, func_name = node_cls_func(item)
    return discovered_skip(
        get_active_profile(),
        cls_name,
        func_name or item.name,
        item.nodeid,
        get_active_profile_name() or "",
    )


def _drop_code_skip(item: pytest.Item) -> None:
    """Remove the function's own unconditional ``@pytest.mark.skip`` (not skipif, not a class's
    or module's marks): a stated ``skip:`` replaces it."""
    item.own_markers[:] = [m for m in item.own_markers if m.name != "skip"]


def _looks_like_a_sidecar(yaml_path: Path) -> bool:
    """True when the file is a mapping that uses marker keys (``limits:``, ``tests:``, ...).

    Test data that happens to sit beside a test (``test_parser.yaml``) is not a sidecar.
    """
    try:
        data = read_yaml(yaml_path)
    except (OSError, ValueError, yaml.YAMLError):
        return False
    return isinstance(data, dict) and bool(set(data) & (set(TestEntry.model_fields) | {"tests"}))


def _reject_leftover_sidecar(item: pytest.Item, seen: set[Path]) -> None:
    """A ``<test module>.yaml`` beside a collected test module is a usage error.

    Sidecar files are no longer read; the error names the file and where its
    content goes instead of letting it be ignored silently.
    """
    module_file = getattr(getattr(item, "module", None), "__file__", None)
    if module_file is None:
        return
    yaml_path = Path(module_file).with_suffix(".yaml")
    if yaml_path in seen:
        return
    seen.add(yaml_path)
    if yaml_path.exists() and _looks_like_a_sidecar(yaml_path):
        raise pytest.UsageError(
            str(
                ConfigError(
                    file=yaml_path,
                    problem="a test file's `.yaml` sidecar is no longer read",
                    fix=(
                        "move its limits, sweeps and mocks into a step of a sequence "
                        "(sequences/<id>.yaml) or onto the test as markers, then delete the file"
                    ),
                )
            )
        )


def _apply_cascade_to_items(items: list[pytest.Item]) -> None:
    """Apply the profile cascade as TesterKit + ecosystem markers per item."""
    seen_sidecars: set[Path] = set()
    for item in items:
        _reject_leftover_sidecar(item, seen_sidecars)
        # A sequence step takes its config from the sequence file (applied at collection).
        if not isinstance(item, pytest.Function) or isinstance(item, SequenceStepItem):
            continue
        _enforce_no_inline_stacking(item)
        _enforce_judged_once(item)
        cls_name, func_name = node_cls_func(item)
        entry = _entry_for_item(item)
        replace_code_markers(
            item,
            entry,
            discovered_replaced(
                get_active_profile(), cls_name, func_name or item.name, item.nodeid
            ),
        )
        config_skip = _skip_for_item(item)
        limits, prompts = discovered_removals(
            get_active_profile(), cls_name, func_name or item.name, item.nodeid
        )
        if limits:
            item.add_marker(pytest.mark.testerkit_limits(**dict.fromkeys(limits)))
        item.stash[FILE_LIMITS] = frozenset({*entry.limits, *limits})
        item.stash[FILE_LAYERS] = discovered_limit_layers(
            get_active_profile(), cls_name, func_name or item.name, item.nodeid
        )
        if entry.limits:
            owner = (cls_name or "").replace("/", ".")
            step = ".".join(filter(None, (owner, func_name or item.name)))
            file = profile_file(run_folder(item.config), get_active_profile_name() or "")
            watch_step_limits(
                item,
                (item.nodeid.partition("[")[0], step),
                step,
                ((name, file) for name in entry.limits),
            )
        if prompts:
            item.add_marker(pytest.mark.testerkit_prompts(**dict.fromkeys(prompts)))
        if config_skip is not None:
            _drop_code_skip(item)
            if config_skip.skips:
                item.add_marker(pytest.mark.skip(reason=config_skip.text))
                item.stash[_CONFIG_SKIP] = config_skip.text


@pytest.hookimpl(wrapper=True, trylast=True)
def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    """Close the producer session once pytest has torn down every fixture.

    A run that ends by itself has no teardown left here (the last item tore down everything).
    A run that was stopped by something other than a sequence's stop (``pytest.exit()``, a
    foreign flag, a crash) still has its fixtures to tear down, and pytest does that in its own
    ``pytest_sessionfinish``; this one wraps it, so the run ends (RunEnded) and the stores close
    after the teardowns, which can still emit events, disconnect instruments and record
    measurements. The run is finalised from the stash, NOT ``get_current_run_scope()``: a nested
    in-process pytester run restores the ContextVar to the OUTER run on teardown, so finalizing
    the current logger here would seal the outer run prematurely (mid-suite).

    The warnings are captured here: inside pytest's own wrapper, which puts the original
    ``showwarning`` back, and around all that this one does.
    """
    with saved_warnings.capturing(saved_warnings.run_warnings_of(session.config)), in_fixtures():
        try:
            return (yield from _finish_session(session, exitstatus))
        finally:
            output = getattr(session.config, "workeroutput", None)
            if output is not None and (notice := update_notice()):
                output[_UPDATE_OUTPUT] = notice  # the controller writes the closing lines


def _finish_session(session: pytest.Session, exitstatus: int) -> Generator[None, Any, Any]:
    if hasattr(session.config, "workerinput") and exitstatus == pytest.ExitCode.INTERRUPTED:
        # xdist ends a worker 10 s after the controller stops, whatever it is doing: the run
        # closes now (before the fixtures come down) so it is recorded however long they take.
        # The instruments stay connected until the teardowns, which switch off, have run.
        _close_session(session, disconnect=False)
        try:
            return (yield)
        finally:
            _disconnect_instruments(session)
    try:
        return (yield)
    finally:
        _close_session(session)


def _close_session(session: pytest.Session, *, disconnect: bool = True) -> None:
    """Finalize the run, close the producer session and clear the session-scoped ContextVars."""
    signals = session.stash.get(STOP_SIGNALS_KEY, None)
    if signals is not None:
        signals.enter("closing", "closing the run")
        if not signals.ending.acquire(blocking=False):
            threading.Event().wait()  # Ctrl-\\ is ending the run; it ends the process
    try:
        _end_session(session, disconnect=disconnect)
    finally:
        if signals is not None:
            signals.closed()  # its handlers stay until pytest unconfigures: a late press is no stop


def _disconnect_instruments(session: pytest.Session) -> None:
    from testerkit.pytest_plugin import release_run_pool  # circular at module level

    release_run_pool(session)
    # The unit's driver was connected at session start; it goes away with the session.
    _disconnect_unit(session.config)


def _end_session(session: pytest.Session, *, disconnect: bool = True) -> None:
    from testerkit.pytest_plugin import (  # circular at module level
        close_skipped_run,
        open_skipped_run,
    )

    waiting = session.stash.get(_UNRECORDED, [])
    # Skips made before any fixture are recorded in a run, but do not make one by themselves.
    if waiting and (
        _RUN_SCOPE_KEY in session.stash
        or any(_PYTEST_SKIP not in item.stash for item, _, _ in waiting)
    ):
        # No test set up, so no run was opened for the steps pytest did not run.
        if _RUN_SCOPE_KEY not in session.stash:
            open_skipped_run(session)
        record_unrecorded_steps(session, session.stash[_RUN_SCOPE_KEY])
        _close_open_class_container(session.stash[_RUN_SCOPE_KEY])
    close_skipped_run(session)
    if disconnect:
        _disconnect_instruments(session)
    run = session.stash.get(_RUN_SCOPE_KEY, None)
    try:
        if run is not None:
            # Close any open class container so its StepEnded reaches the event log,
            # then finalize the run (RunEnded) before the stores close below.
            _close_open_class_container(run)
            _end_sequence_hold(session)
            crash = xdist_workers.noted_crash(session.config)
            if crash is not None:
                run.record_run_message(crash)
                run.record_external_outcome(Outcome.ERRORED)
            saved_warnings.run_warnings_of(session.config).close()
            run.finalize()
            set_current_run_scope(None)
    finally:
        _end_run_record(session)
        if disconnect:
            _disconnect_unit(session.config)  # again: the run can fail before the first call

    # Close the producer session: channel store flushes first (subscribers see
    # the final frames), then SessionEnded (orchestrator-only) + store teardown.
    # close_stores() restores any outer binding (the closed channel store is passed
    # over) — this replaces the blunt set_*(None) clears.
    scope = session.stash.get(SESSION_SCOPE_KEY, None)
    if scope is not None:
        set_session_scope(None)
        if scope.channel_store is not None:
            scope.channel_store.close()
        scope.emit_ended()
        if not scope.emit_lifecycle:
            # An attached process (a site, an xdist worker) does not end the session. Its last
            # events (RunEnded) are acknowledged by the events daemon here, before this
            # process reports back and exits; the session's owner ends and seals the session
            # only after that (an xdist controller once every worker has exited). Closing the
            # store waits for the same acknowledgements, but says nothing when they fail.
            scope.event_store.flush()
        scope.close_stores()

    # Release our runs-daemon ref acquired in _open_session_for_pytest. Never
    # block/wait for `run.materialized` here — the daemon materializes off
    # the events bus asynchronously and idles down on its own timeout;
    # blocking pytest exit on it was explicitly rejected. Guarded by the
    # stash (absent on --collect-only, where no session was opened) so this
    # never double-releases or releases a ref this session never acquired.
    runs_dir = session.stash.get(_RUNS_DIR_KEY, None)
    if runs_dir is not None:
        runs_duckdb_manager.release(runs_dir)

    set_active_instruments({})
    set_instrument_records({})
    set_test_node_aliases({})
    set_test_node_configs({})
    set_collected_items([])
    set_active_profile(None)
    _STEP_JUDGMENT_INTENT.clear()
    _STEP_ASSERT_FAILED.clear()


_FOLDER_KEPT: pytest.StashKey[bool] = pytest.StashKey()


def _keep_project_folder(config: pytest.Config) -> None:
    """Find the run's one project folder and keep it for everything the run does (Y284).

    The folder is importable for the run, behind everything else in ``sys.path``.

    The nearest ``testerkit.yaml`` at or above the folder pytest was started in, else at or
    above pytest's root folder. Two different projects stop the run. Both are put back when
    pytest is done with *config*, also after a start that failed. A second call does nothing.
    """
    if config.stash.get(_FOLDER_KEPT, False):
        return
    started = find_project_root(Path(config.invocation_params.dir))
    rooted = find_project_root(config.rootpath)
    if started is not None and rooted is not None and started != rooted:
        raise pytest.UsageError(
            f"Two projects: pytest was started in the project {started}, and its root folder "
            f"{config.rootpath} belongs to the project {rooted}. Start pytest inside one project."
        )
    folder = started or rooted
    before = os.environ.get(PROJECT_FOLDER_ENV)
    config.add_cleanup(lambda: _restore_env(PROJECT_FOLDER_ENV, before))
    _restore_env(PROJECT_FOLDER_ENV, None if folder is None else str(folder))
    token = set_project_root(folder)
    config.add_cleanup(lambda: reset_project_root(token))
    # pytest's own ``pythonpath`` has been added by now, so nothing is added twice.
    # The folder is appended: whatever was found before is still found first.
    if folder is not None and make_importable(folder):
        config.add_cleanup(lambda: _drop_import_folder(folder))
    config.stash[_FOLDER_KEPT] = True


def _drop_import_folder(folder: Path) -> None:
    with suppress(ValueError):
        sys.path.remove(str(folder))


@pytest.hookimpl(tryfirst=True)
def pytest_load_initial_conftests(early_config, parser, args):
    """Keep the run's project folder, before any ``conftest.py`` can ask for it, and force on
    the assertion-pass hook.

    ``enable_assertion_pass_hook`` is an INI option that pytest's
    assertion rewriter consults to decide whether to fire
    :func:`pytest_assertion_pass` on every passing rewritten assert.
    TesterKit uses that hook to detect verdict intent (PASSED-vs-DONE
    on step exit). Without it, every clean-exit step lands as DONE
    and runs cascade to "aborted" via the parquet close-fallback.

    We force it on for every project that loads the TesterKit plugin
    rather than asking each one to remember the magic line in
    ``pyproject.toml``. Set on ``early_config._inicache`` *before*
    test modules are imported and rewritten — by the time
    ``pytest_configure`` fires, the rewriter has already cached
    its decision per-module.

    **Cache invalidation**: Pytest's assertion rewriter caches the
    rewritten bytecode in ``__pycache__/`` files. The cache key
    bakes in the rewriter's input but NOT the value of
    ``enable_assertion_pass_hook`` at compile time. So if a
    project ever ran tests with the flag off (or with the TesterKit
    plugin not loaded yet — possible during plugin-development
    workflows or during rebuilds), the cached ``.pyc`` files
    contain bytecode WITHOUT the hook calls injected. Subsequent
    runs reuse those stale ``.pyc``s and silently skip the hook,
    landing every test as DONE despite passing asserts. We tag the
    rewriter's bytecode hash so toggling the flag busts the cache.
    """
    _ = parser
    _keep_project_folder(early_config)
    # pytest has no public way to do this (Y218 (196)). If a release drops this private name,
    # a project can still set the option itself; without it results would be recorded wrong.
    with suppress(AttributeError, TypeError):
        early_config._inicache["enable_assertion_pass_hook"] = True
    if not early_config.getini("enable_assertion_pass_hook"):
        raise pytest.UsageError(
            "this version of pytest does not let TesterKit turn on `enable_assertion_pass_hook`, "
            "which tells TesterKit that an assert passed. Fix: add "
            "`enable_assertion_pass_hook = true` under [tool.pytest.ini_options] in "
            "pyproject.toml (or under [pytest] in pytest.ini), then delete the project's "
            "__pycache__ folders once"
        )
    _enable_hook_in_rewriter_cache_key()
    if isinstance(early_config, pytest.Config):
        register_helper_asserts(early_config)
        saved_warnings.start_early(early_config)


_TESTERKIT_REWRITER_TAG = "testerkit-asserthook-v1"


def _enable_hook_in_rewriter_cache_key() -> None:
    """Mix our plugin tag into pytest's assertion-rewriter cache key.

    ``_pytest.assertion.rewrite.PYTEST_TAG`` is the cache-tag string
    pytest writes into ``.pyc`` filenames in ``__pycache__/``. When
    that string changes, pytest treats existing ``.pyc``s as a
    different bytecode flavor and recompiles. We append a
    TesterKit-specific suffix so any cache compiled before this plugin
    was loaded (or with the assertion-pass hook off) gets
    recompiled — matching the actually-active hook setting.

    Idempotent: a second append is skipped if the tag is already in
    place.
    """
    try:
        from _pytest.assertion import rewrite as _rewrite

        if _TESTERKIT_REWRITER_TAG not in _rewrite.PYTEST_TAG:
            _rewrite.PYTEST_TAG = f"{_rewrite.PYTEST_TAG}-{_TESTERKIT_REWRITER_TAG}"
            _rewrite.PYC_TAIL = "." + _rewrite.PYTEST_TAG + _rewrite.PYC_EXT
    except (ImportError, AttributeError):
        # If pytest internals change, fall back silently — the worst
        # case is the historical staleness bug, which is fixable by
        # clearing __pycache__ manually.
        pass


def pytest_addoption(parser):
    """Add TesterKit command-line options."""
    with _config_errors_as_usage():
        # Looked up here: a variable inherited from another run is not this run's project.
        project = load_project_defaults(find_project_root(Path.cwd()) or Path.cwd())
    _kept_terminals.append(_Terminal())
    group = parser.getgroup("testerkit")
    group.addoption("--uut-serial-number", default=None, help="UUT serial number")
    group.addoption(
        "--uut-serial-numbers",
        default=None,
        help="Per-site UUT serials: 0=SN1,1=SN2 (by index) or left=SN1,right=SN2 (by name)",
    )
    group.addoption(
        "--site",
        default=None,
        help="Physical fixture site for this single-process run "
        "(e.g. ``0``, ``1``, or a named site like ``left``). Use this when "
        "running a single UUT against a specific position in a multi-site "
        "fixture so the run records which site was exercised. Multi-site "
        "orchestration uses ``--uut-serial-numbers`` instead — supplying both is an error.",
    )
    group.addoption("--uut-part-number", default=None, help="UUT part number")
    group.addoption("--uut-revision", default=None, help="UUT revision")
    group.addoption(
        "--uut-lot-number",
        default=None,
        help="UUT lot/batch number (mirrors TESTERKIT_UUT_LOT_NUMBER env var)",
    )
    group.addoption(
        "--station-definition",
        default=None,
        help="Station ID or YAML path. Bare id looks up "
        "``stations/<id>.yaml``; a value with ``/`` or ``.yaml``/"
        "``.yml`` is used as an explicit path. When unset, the "
        "resolver tries hostname auto-match against station assets and stations/*.yaml "
        "``hostname:`` fields, then falls back to "
        "``ProjectConfig.default_station``.",
    )
    group.addoption(
        "--station-serial-number",
        default=None,
        help="Serial number of the station copy to run on. Names the copy's asset record and "
        "so the station definition it belongs to; with --station-definition, it must be a copy "
        "of that station. A serial no asset has is an error.",
    )
    group.addoption(
        "--sequence",
        default=None,
        help="Sequence id: run the steps of ``sequences/<id>.yaml``. Test paths, step ids, "
        "``-k`` and ``-m`` narrow the run to the steps they match.",
    )
    group.addoption(
        "--no-sequence",
        action="store_true",
        default=False,
        help="Run without a sequence even when ``default_sequence`` is set in testerkit.yaml.",
    )
    group.addoption(
        "--operator",
        default=None,
        help="Operator id (badge or login). Default: an `operator_id` required input, "
        "else the OS login user.",
    )
    group.addoption(
        "--data-dir",
        default=None,
        help="Directory for Parquet results (default: the project's data_dir, else the "
        "platform data dir)",
    )
    group.addoption("--part", default=None, help=argparse.SUPPRESS)
    for old in OPTIONS:
        group.addoption(old, default=None, help=argparse.SUPPRESS)
    group.addoption(
        "--auto-confirm", action="store_true", dest="old_auto_confirm", help=argparse.SUPPRESS
    )
    group.addoption(
        "--mock-instruments",
        action="store_true",
        default=None,
        dest="mock_instruments",
        help="Use mock instruments instead of real hardware. "
        "Resolution: this flag > TESTERKIT_MOCK_INSTRUMENTS env var > "
        "the profile's `mock_instruments:` > testerkit.yaml `mock_instruments:` > false.",
    )
    group.addoption(
        "--use-auto-answers",
        action="store_true",
        default=False,
        dest="use_auto_answers",
        help="Do not ask the operator: press Continue on confirms and answer every other "
        "prompt with its auto answer (`auto_answer:` / `auto_answers:`). Same switch as the "
        "TESTERKIT_USE_AUTO_ANSWERS env var; the flag wins. A run starts with it only in a "
        "phase with `require_operator_answers: false`, as `development` is by default.",
    )
    group.addoption(
        "--no-mock-instruments",
        action="store_false",
        default=None,
        dest="mock_instruments",
        help="Use real hardware (overrides TESTERKIT_MOCK_INSTRUMENTS env "
        "and a profile's or testerkit.yaml's `mock_instruments: true`).",
    )
    group.addoption(
        "--fixture-definition",
        default=None,
        help="Fixture ID or YAML path. Bare id looks up "
        "``fixtures/<id>.yaml``; a value with ``/`` or ``.yaml``/"
        "``.yml`` is used as an explicit path. When unset, the "
        "resolver tries the active profile's ``fixture:`` field, then "
        "``ProjectConfig.default_fixture``, then the single-file "
        "fallback in ``fixtures/``.",
    )
    group.addoption(
        "--fixture-serial-number",
        default=None,
        help="Serial number of the fixture copy on the bench "
        "(env TESTERKIT_FIXTURE_SERIAL_NUMBER). Must belong to an asset of the chosen fixture "
        "definition or one it builds on; a serial no asset has is recorded as given, for a copy "
        "with no record yet.",
    )
    group.addoption(
        "--test-phase",
        default=None,
        help="The phase the run is saved in and whose policies it must meet: development "
        "(default, no policies) or any other name, with the policies `phases:` in "
        "testerkit.yaml sets for it. Typed with a profile of another phase, only development is "
        "accepted: it runs the profile without the phase's policies.",
    )
    group.addoption(
        "--rehearse",
        action="store_true",
        default=False,
        help="Run exactly as the phase asked for requires, and save the run in that phase "
        "as a rehearsal, so it does not count.",
    )
    group.addoption(
        "--test-profile",
        default=None,
        help="Named profile from `profiles/` (its phase, fixture, sequence and step "
        "overrides for the session).",
    )
    group.addoption(
        "--no-test-profile",
        action="store_true",
        default=False,
        help="Ignore the environment and project profile defaults for this run. "
        "Cannot be combined with --test-profile.",
    )
    # The one allowed key whose flag is already a built-in flag (Y180); every other built-in
    # flag's key is refused when testerkit.yaml loads (Y218 (41)).
    builtin_flags = {"--uut-lot-number"}
    for key in sorted(project.required_inputs):
        flag = required_input_key_to_cli_flag(key)
        if flag in builtin_flags:
            continue
        prompt_cfg = project.required_inputs[key]
        group.addoption(
            flag,
            default=None,
            help=prompt_cfg.message + " (testerkit.yaml: required_inputs)",
        )


def _extract_code_identity(item: pytest.Item) -> dict[str, str | None]:
    """Extract the step target and markers from a pytest.Item node.

    ``nodeid`` and ``own_markers`` are guaranteed by the pytest.Item API.
    """
    return {
        "step_target": _item_row_target(item),
        "markers": join_marker_names(item.own_markers),
    }


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_setup(item):
    """Per-test setup: clear aliases/config, capture code identity.

    What the test takes is reserved, and the stand-ins are reset, by
    :class:`_ReserveBeforeFixtures`, between pytest's own skip evaluation and the setup of the
    first fixture. :func:`pytest_runtest_teardown` gives it back after the teardown has finished.
    """
    set_current_step_aliases(dict(item.stash.get(STEP_ROLES_KEY, {})))
    set_current_step_config({})
    start_item(item)

    set_current_code_identity(_extract_code_identity(item))

    with in_fixtures():
        return (yield)


class _ReserveBeforeFixtures:
    """Reserve what a test takes after pytest has decided not to skip it and before any of its
    fixtures set up, with public hook ordering only.

    pytest's skip evaluation (``skip``, ``skipif``, ``xfail(run=False)``) is a ``tryfirst`` setup
    hook that raises, so a skipped test never reaches this one, and the answer it gave is the
    one the test runs under. pytest sets the fixtures up in its own setup hook, which is
    registered before every plugin's. This hook has no priority, so among those it runs after
    the ``tryfirst`` ones and before a hook registered earlier: after the skip evaluation and
    before the fixtures. ``tests/test_execution/test_reserve_order.py`` pins that order.
    """

    def pytest_runtest_setup(self, item: pytest.Item) -> None:
        _reserve_before_setup(item)
        # Reset the stand-ins once the test holds what it takes. A served instrument another site
        # holds refuses the question; it is not this test's to reset.
        for inst in get_active_instruments().values():
            try:
                if hasattr(inst, "reset_mock_state"):
                    inst.reset_mock_state()
            except ResourceInUse:
                pass


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_teardown(item, nextitem):
    """Give back what the test reserved once its teardown has finished, on every path."""
    if item.stash.get(_RESERVATION_FAILED, False):
        # A rerun after a failed reservation sets up wider fixtures the failed attempt did not;
        # their teardown must survive the plugin's restore of the failed attempt's.
        merge_suspended_finalizers(item.session)
    try:
        with in_fixtures():
            return (yield)
    except BaseException as exc:
        note_break(item, type(exc))
        raise
    finally:
        end_item_vector(item)
        _release_after_teardown(item)
        end_item(item)


def _run_pool(config: pytest.Config) -> Any:
    """The run's instrument pool: published by the run fixture, held in the stash before."""
    return get_instrument_pool() or config.stash.get(RUN_POOL_KEY, None)


def _pending_container_takes(logger_inst: Any, item: pytest.Item) -> list[Take]:
    """What each container *item* is about to open keeps, outermost first (one entry per
    container, empty for one that keeps nothing). Empty when every container is already open.

    A class keeps what it names; a called sequence keeps what its ``reserve:`` names.
    """
    stack = (getattr(logger_inst, _OPEN_CLASS_ATTR, None) or []) if logger_inst else []
    wanted = _containers_for(item)
    if len(stack) >= len(wanted):
        return []
    takes: list[Take] = []
    for container in wanted[len(stack) :]:
        group: _Group | None = container["group"]
        if group is not None:
            takes.append(Take(roles=frozenset(group.reserve)))
        else:
            cls = container["container"]
            takes.append(_class_hold_take(item, cls if isinstance(cls, type) else None))
    return takes


def _nesting_paths(session: pytest.Session, site: int) -> list[nesting.Path]:
    """Every selected test's levels, as fixture site *site* reads them: the launched
    sequence's ``reserve:``, each class and called sequence around it, and its step."""
    config = session.config
    station = load_run_station(config)
    instruments = station.instruments if station is not None else {}
    mocked = mocks_active(config)

    def resource(role: str) -> str:
        inst = instruments.get(role)
        if inst is not None and inst.is_mocked(mocked):
            return f"mock:{role}"
        return (inst.resource_name if inst is not None else None) or role

    switches = site_wiring(config, site).switch_roles

    def level(place: str, take: Take) -> nesting.Level:
        return nesting.Level(
            place=place,
            resources=frozenset(
                [resource(role) for role in take.roles]
                + [nesting.channel_node(resource(s), c) for s, c in take.channels]
            ),
            # A `reserve:` names a switch as any other role; the pool takes it whole.
            whole_switches=frozenset(
                resource(role) for role in take.switches | (take.roles & switches)
            ),
        )

    launched = config.stash.get(_SEQUENCE_RESERVE, ())
    steps: dict[int, Take] = {}
    classes: dict[Any, Take] = {}
    paths: dict[nesting.Path, None] = {}
    with wired_as_site(config, site):
        for item in session.items:
            levels: list[nesting.Level] = []
            if launched:
                levels.append(level("the sequence's `reserve:`", Take(roles=frozenset(launched))))
            for container in _containers_for(item):
                group: _Group | None = container["group"]
                if group is not None:
                    place = f"the call `{group.path}`'s `reserve:`"
                    levels.append(level(place, Take(roles=frozenset(group.reserve))))
                    continue
                cls = container["container"]
                token = (cls, container["outer_values"])
                if token not in classes:
                    classes[token] = _class_hold_take(item, cls if isinstance(cls, type) else None)
                name = getattr(cls, "__qualname__", str(cls))
                levels.append(level(f"the class `{name}`", classes[token]))
            key = item.stash.get(_MANIFEST_INDEX, None)
            if key is None:
                take = item_take(item)
            else:
                if key not in steps:
                    steps[key] = _step_take(item, key)
                take = steps[key]
            levels.append(level(f"the test `{item.nodeid}`", take))
            paths[nesting.Path(levels=tuple(levels))] = None
    return list(paths)


def _refuse_opposite_nesting(session: pytest.Session) -> None:
    """Stop the run before anything connects or reserves when two places keep and take
    resources in opposite orders, over every site of the fixture."""
    config = session.config
    if not session.items or not get_registered_instrument_roles():
        return
    fixture = load_chosen_fixture(config)
    sites = range(len(fixture.sites)) if fixture is not None and fixture.sites else range(1)
    paths: list[nesting.Path] = []
    for site in sites:
        paths += _nesting_paths(session, site)
    order = nesting.Nesting.of(paths)
    loop = order.cycle()
    if loop is not None:
        pytest.exit(nesting.message(loop), returncode=pytest.ExitCode.USAGE_ERROR)
    _wait_for_conflicting_runs(session, order)


# This run's record among the machine's running runs, kept until the session ends.
_RUN_RECORD: pytest.StashKey[run_records.RunningRun] = pytest.StashKey()


def _wait_for_conflicting_runs(session: pytest.Session, order: nesting.Nesting) -> None:
    """Wait, before anything is taken, for every running run on this machine whose order of
    keeping and taking would make a loop with this run's, then record this run.

    Only the process that starts the run does it: not a site worker of a launch, and not a
    run that only collects. A mocked resource is no instrument another run could reach, so
    an order that names one is left out.
    """
    config = session.config
    if os.environ.get("_TESTERKIT_SITE_INDEX") is not None or config.option.collectonly:
        return
    real = nesting.Nesting(
        edges={
            pair: edge
            for pair, edge in order.edges.items()
            if not any(name.startswith("mock:") for name in pair)
        }
    )
    reporter = config.pluginmanager.get_plugin("terminalreporter")

    def say(message: str) -> None:
        if reporter is not None:
            reporter.write_line(message, yellow=True)
        else:
            print(message)

    station = load_run_station(config)
    running = run_records.start_run(
        real, station_definition=station.id if station is not None else "", say=say
    )
    if running is not None:
        session.stash[_RUN_RECORD] = running


def _end_run_record(session: pytest.Session) -> None:
    """Take this run's record away once the run is over."""
    running = session.stash.get(_RUN_RECORD, None)
    if running is not None:
        del session.stash[_RUN_RECORD]
        running.end()


# The item's reservation failed in an attempt (kept for its reruns).
_RESERVATION_FAILED: pytest.StashKey[bool] = pytest.StashKey()
# The fixture names an item had before a failed reservation or a skip cut them down.
_FULL_FIXTURES: pytest.StashKey[list[str]] = pytest.StashKey()


def _keep_fixtures(item: pytest.Item, also: Callable[[str], bool]) -> None:
    """Set up only the run's recording fixtures (and those *also* names) for this item.

    pytest shares one list of fixture names between every parameter value of a test and its
    reruns, so the item gets a list of its own and :func:`_restore_fixtures` puts the full one
    back after its teardown.
    """
    if not isinstance(item, pytest.Function):
        return
    full = item.stash.get(_FULL_FIXTURES, None)
    if full is None:
        full = item.stash[_FULL_FIXTURES] = list(item.fixturenames)
    item.fixturenames = [n for n in full if n in _RECORDING_FIXTURES or also(n)]


def _restore_fixtures(item: pytest.Item) -> None:
    full = item.stash.get(_FULL_FIXTURES, None)
    if full is not None and isinstance(item, pytest.Function):
        item.fixturenames = full
        del item.stash[_FULL_FIXTURES]


def _skipped_before_setup(item: pytest.Item) -> bool:
    """True when the item will be skipped before any fixture runs because a sequence step's
    ``requires:`` is unmet: it reserves nothing and never waits. (``skip``, ``skipif`` and
    ``xfail(run=False)`` never get here: pytest's own hook has raised before.)"""
    gate = item.config.pluginmanager.get_plugin("testerkit-sequence-gate")
    return isinstance(gate, _SequenceStepGate) and gate.settle_skip(item)


@dataclass
class _StepHold:
    """What one step reserved for all its runs: its sweep values and its retries."""

    key: int | None  # the step's place in the plan: its variants and retries share it
    take: Take
    held: Held
    step_index: int | None
    step_retry: int


# The step hold of the item that runs now, on the session: at most one, since a step's runs
# are the items that follow one another with the same plan entry.
_STEP_HOLD: pytest.StashKey[_StepHold] = pytest.StashKey()


def _step_take(item: pytest.Item, key: int | None) -> Take:
    """What every selected run of *item*'s step takes, together.

    A run pytest later skips counts: reserving for it costs time, never a wrong result.
    """
    take = item_take(item)
    if key is None:
        return take
    for other in item.session.items:
        if other is not item and other.stash.get(_MANIFEST_INDEX, None) == key:
            take |= item_take(other)
    return take


def _reserve_step(
    item: pytest.Item,
    pool: Any,
    take: Take,
    step_idx: int | None,
    step_retry: int,
    on_wait: Callable[[str, Exception], None] | None = None,
) -> None:
    """Reserve *take* for *item*'s whole step, unless an earlier run of the step has.

    The first run of a step that reaches setup (so not one pytest skips) takes what every
    selected run of the step takes, all together, and keeps it until the last run's teardown
    has finished (:func:`_end_step_hold`). A later run or retry of the step finds it reserved.
    A run that still takes more (not from the plan) reserves that all together for itself.
    """
    key = item.stash.get(_MANIFEST_INDEX, None)
    hold = item.session.stash.get(_STEP_HOLD, None)
    if hold is not None and (key is None or hold.key != key):
        _end_step_hold(item.session)
        hold = None
    if hold is None:
        held = pool.reserve_all(
            take.roles,
            take.switches,
            take.channels,
            step_index=step_idx,
            step_retry=step_retry,
            on_wait=on_wait,
        )
        hold = item.session.stash[_STEP_HOLD] = _StepHold(key, take, held, step_idx, step_retry)
    if not hold.take.covers(take):
        item.stash[_ITEM_HOLD] = pool.reserve_all(
            take.roles,
            take.switches,
            take.channels,
            step_index=step_idx,
            step_retry=step_retry,
        )


def reserve_looked_up(item: pytest.Item, connection: FixtureConnection, route_manager: Any) -> None:
    """Reserve what a connection the test looked up leads to and the test did not reserve
    before it started: its instrument and, with a *route_manager*, the channels of its route.
    At once or not at all, before the instrument is contacted (Y294), and kept until the step
    ends."""
    pool = _run_pool(item.config)
    if pool is None:
        return
    records = item.config.stash.get(RUN_RECORDS_KEY, {})
    wanted: list[tuple[str, tuple[str, ...]]] = [(connection.instrument_role, ())]
    if route_manager is not None and connection.route is not None:
        channels = tuple(sorted(set(connection.route.channels)))
        wanted.append((connection.route.switch_role, channels))
    for role, channels in wanted:
        record = records.get(role)
        if record is None:
            continue  # no such role: connecting it says so
        if role in served_roles() and not record.mocked:
            connect_role(item.config, role)  # asks the server, which holds the instrument
        else:
            pool.note_record(role, record)
        if channels:
            if all(pool.holds_channel(role, channel) for channel in channels):
                continue
        elif pool.holds_reservation(role):
            continue
        hold = _lookup_hold(item)
        try:
            if channels:
                pool.reserve_channels(role, channels, timeout=0)
                route_manager.refuse_when_busy(connection.name)  # also a route closed by a script
            else:
                pool.reserve(role, step_index=hold.step_index, step_retry=hold.step_retry)
        except ResourceInUse as exc:
            exc.args = (f"{exc}. {_how_to_wait_for(role)}",)
            raise
        hold.held.taken.append((role, channels))


def _how_to_wait_for(role: str) -> str:
    """How a test gets the instrument of *role*, one it took at first use, waited for. What
    a step lists can select other connections too, or contradict its characteristics."""
    return (
        "A connection the step doesn't list is reserved when the test first uses it, and is not "
        "waited for. To reserve it before the test starts, and wait for it, take the instrument "
        f"as an argument of the test (`{role}`)"
    )


def _lookup_hold(item: pytest.Item) -> _StepHold:
    """The step's hold, started here when the step reserved nothing before it."""
    hold = item.session.stash.get(_STEP_HOLD, None)
    if hold is None:
        step_idx, _vec_idx, _inputs = _step_vector_for_item(item)
        hold = item.session.stash[_STEP_HOLD] = _StepHold(
            item.stash.get(_MANIFEST_INDEX, None),
            Take(),
            Held(),
            step_idx,
            getattr(item, "execution_count", 1) - 1,
        )
    return hold


def _end_step_hold(session: pytest.Session) -> None:
    """Give back the step hold, once its last run is over."""
    hold = session.stash.get(_STEP_HOLD, None)
    if hold is None:
        return
    del session.stash[_STEP_HOLD]
    pool = _run_pool(session.config)
    if pool is not None:
        pool.release_all(hold.held, step_index=hold.step_index, step_retry=hold.step_retry)


def _continues_step(item: pytest.Item, nextitem: pytest.Item | None) -> bool:
    """True when the run that follows *item* is another run of the same step and nothing
    stops the session first."""
    session = item.session
    if nextitem is None or session.shouldstop or session.shouldfail:
        return False
    key = item.stash.get(_MANIFEST_INDEX, None)
    return key is not None and nextitem.stash.get(_MANIFEST_INDEX, None) == key


# The runs that have started and not yet been over: node id -> (the run, the run after it).
_RUNNING: dict[str, tuple[pytest.Item, pytest.Item | None]] = {}


def _run_over(nodeid: str, *, completed: bool) -> None:
    """A run is over (every retry of it included): keep its step's reservation for the run
    that follows when that is another run of the same step, else give it back."""
    pending = _RUNNING.pop(nodeid, None)
    if pending is None:
        return
    item, nextitem = pending
    # A run cut short (a stop) keeps what it reserved, as a run's reservation always did: its
    # fixtures are torn down at the end of the session and may still use the instrument.
    if completed and not _continues_step(item, nextitem):
        _end_step_hold(item.session)


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_protocol(item, nextitem):
    """Remember which run is going, and give its step's reservation back when it is over
    (every retry of a run is inside this one call)."""
    _RUNNING[item.nodeid] = (item, nextitem)
    completed = False
    try:
        result = yield
        completed = True
        return result
    except (KeyboardInterrupt, pytest.exit.Exception):
        # A stop in a rerun (pytest-rerunfailures) puts back the teardowns it set aside, so the
        # session, module and class fixtures come down. A sequence holds its stop until the
        # cleanup steps have run, so its rerun is passed over by its own skip.
        if item.config.pluginmanager.get_plugin(CLEANUP_PLUGIN) is None:
            restore_suspended_finalizers(item)
        raise
    finally:
        # No prompt came if reporting the failed call raised: the step ends here.
        _close_after_prompt(item)
        _run_over(item.nodeid, completed=completed)


# The runs whose last attempt failed and will be tried again (pytest-rerunfailures reports it).
_RETRYING: set[str] = set()


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if report.outcome == "rerun":
        _RETRYING.add(report.nodeid)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_logfinish(nodeid, location):  # noqa: ARG001
    """An attempt's teardown is finished: when no retry follows, decide about the step's
    reservation before the other end-of-run hooks, so what they do does not keep another site
    waiting."""
    if nodeid in _RETRYING:
        _RETRYING.discard(nodeid)
        return
    _run_over(nodeid, completed=True)


def warn_unreserved_support_roles(session: pytest.Session, shared: Iterable[str]) -> None:
    """Warn, before the run, of a ``setup:`` or ``cleanup:`` step that uses an instrument the
    sites share and that the ``reserve:`` of its sequence does not name: another site can use
    the instrument between this sequence's setup, steps and cleanup. Nothing is added to
    ``reserve:`` automatically."""
    shared = set(shared)
    launched = set(session.config.stash.get(_SEQUENCE_RESERVE, ()))
    unnamed: dict[str, set[str]] = {}
    for item in session.items:
        levels = levels_of(item)
        if not levels or levels[-1].section == "main":
            continue
        groups = [c["group"] for c in _containers_for(item) if c["group"] is not None]
        named = set(groups[-1].reserve) if groups else launched
        take = item_take(item)
        used = (set(take.roles) | set(take.switches) | {s for s, _ in take.channels}) & shared
        for role in sorted(used - named):
            unnamed.setdefault(role, set()).add(f"{levels[-1].section}: {levels[-1].name}")
    for role, where in sorted(unnamed.items()):
        warn(
            f"the sites share `{role}`, and the {', '.join(sorted(where))} step(s) use it, but "
            "the `reserve:` of their sequence does not name it, so another site can use it "
            "between this sequence's setup, steps and cleanup. Fix: add it to `reserve:` at "
            "the top of the sequence file.",
            stacklevel=2,
        )


# What the launched sequence keeps for the whole run, taken by its first step.
_SEQUENCE_HOLD: pytest.StashKey[Held] = pytest.StashKey()


def _reserve_sequence(item: pytest.Item, pool: Any, step_retry: int) -> None:
    """Take what the launched sequence's ``reserve:`` names, once, before its first step."""
    session = item.session
    roles = item.config.stash.get(_SEQUENCE_RESERVE, ())
    if not roles or _SEQUENCE_HOLD in session.stash:
        return
    session.stash[_SEQUENCE_HOLD] = pool.reserve_all(frozenset(roles), step_retry=step_retry)


def _end_sequence_hold(session: pytest.Session) -> None:
    """Give back what the launched sequence kept, after its last step and its containers."""
    held = session.stash.get(_SEQUENCE_HOLD, None)
    if held is None:
        return
    del session.stash[_SEQUENCE_HOLD]
    pool = _run_pool(session.config)
    if pool is not None:
        pool.release_all(held)


def _reserve_before_setup(item: pytest.Item) -> None:
    """Reserve, before the test's setup fixtures run, everything its step takes and, when its
    class container is about to open, what the class keeps (no time limit).

    A test that will be skipped reserves nothing. A reservation that fails, whatever the
    error, gives the test one setup error recorded as the step's "resource unavailable": no
    fixture of the test runs, and the error is raised by the first fixture after the run's, where
    the step can be recorded.
    """
    pool = _run_pool(item.config)
    if pool is None or _skipped_before_setup(item):
        return
    take = item_take(item)
    logger_inst = get_current_run_scope()
    if logger_inst is not None:
        _close_left_containers(logger_inst, item)
    step_idx, _vec_idx, _inputs = _step_vector_for_item(item)
    step_retry = getattr(item, "execution_count", 1) - 1
    try:
        # A wait for a busy instrument counts for no clock (Y320).
        with _before_the_step(item), paused_step_timeout():
            _reserve_layers(item, pool, take, logger_inst, step_idx, step_retry)
    except Exception as exc:
        failure = ReservationError(f"resource unavailable: {exc or type(exc).__name__}")
        failure.__cause__ = exc
        item.stash[RESERVATION_FAILURE] = failure
        item.stash[_RESERVATION_FAILED] = True
        _keep_fixtures(item, lambda name: name == RESERVATION_FAILED_FIXTURE)
        return
    guard_role_requests(item, pool)


def _before_the_step(item: pytest.Item) -> AbstractContextManager[None]:
    """A stop while the step waits for its instruments comes before the step started: the
    sequences around it run no cleanup for it."""
    cleanup = item.config.pluginmanager.get_plugin(CLEANUP_PLUGIN)
    return cleanup.reserving(item) if cleanup is not None else nullcontext()


def _reserve_layers(
    item: pytest.Item,
    pool: Any,
    take: Any,
    logger_inst: Any,
    step_idx: int | None,
    step_retry: int,
) -> None:
    """Take the reservations of the sequence around the item, of the containers about to open,
    and of the item."""
    _reserve_sequence(item, pool, step_retry)
    on_wait = _say_what_cleanup_waits_for(item)
    holds: list[Held] = []
    item.stash[_CLASS_HOLD] = holds
    for container_take in _pending_container_takes(logger_inst, item):
        holds.append(
            pool.reserve_all(
                container_take.roles,
                container_take.switches,
                container_take.channels,
                step_retry=step_retry,
                on_wait=on_wait,
            )
            if container_take
            else Held()
        )
    if take:
        _reserve_step(item, pool, take, step_idx, step_retry, on_wait)


def _say_what_cleanup_waits_for(
    item: pytest.Item,
) -> Callable[[str, Exception], None] | None:
    """What tells the operator that cleanup step *item* waits, for which instrument and for
    whom (Y329): until it is free, an output the step switches off stays on. ``None`` for any
    other step."""
    cleanup = next((level for level in levels_of(item) if level.section == "cleanup"), None)
    if cleanup is None:
        return None
    reporter = item.config.pluginmanager.get_plugin("terminalreporter")

    def say(role: str, refusal: Exception) -> None:
        holder = getattr(refusal, "holder", None)
        whom = describe_holder(holder) if holder is not None else "another run or script"
        message = (
            f"Cleanup step {levels_of(item)[-1].name!r} waits for `{role}`, which {whom} "
            "holds. Until then, what the step switches off stays on. To keep "
            f"`{role}` until cleanup has ended, add it to `reserve:` at the top of the "
            "sequence file you run."
        )
        capture = item.config.pluginmanager.get_plugin("capturemanager")
        # The step is in its setup phase, whose output pytest keeps until the step has ended.
        with capture.global_and_fixture_disabled() if capture is not None else nullcontext():
            if reporter is None:
                print(message, flush=True)
                return
            reporter.ensure_newline()
            reporter.write_line(message, yellow=True)
            reporter.flush()

    return say


def _release_after_teardown(item: pytest.Item) -> None:
    """Give back the test's reservation, and a class hold no container took over."""
    release_role_requests(item.config)
    _restore_fixtures(item)
    pool = _run_pool(item.config)
    if pool is None:
        return
    step_idx, _vec_idx, _inputs = _step_vector_for_item(item)
    step_retry = getattr(item, "execution_count", 1) - 1
    held = item.stash.get(_ITEM_HOLD, None)
    if held is not None:
        del item.stash[_ITEM_HOLD]
        pool.release_all(held, step_index=step_idx, step_retry=step_retry)
    for held in reversed(item.stash.get(_CLASS_HOLD, [])):
        pool.release_all(held, step_retry=step_retry)
    if _CLASS_HOLD in item.stash:
        del item.stash[_CLASS_HOLD]


def _step_vector_for_item(
    item: pytest.Item,
) -> tuple[int | None, int | None, dict[str, Any]]:
    """Look up pre-assigned ``(step_index, vector_index, inputs)`` for an item.

    Returns ``(None, None, {})`` if the manifest doesn't know about the item
    (legacy paths, custom items collected outside ``pytest_collection_modifyitems``).
    The logger coerces the inputs dict to JSON-safe values when storing on the
    vector and emitting the events.
    """
    from testerkit.execution._state import get_collected_items

    try:
        items = get_collected_items()
    except LookupError:
        return None, None, {}
    position = item.stash.get(_MANIFEST_INDEX, None)
    if position is None or position >= len(items):
        return None, None, {}
    return items[position].step_index, item.stash[_ITEM_VECTOR_INDEX], item_vector_params(item)


# Attribute name used on the logger instance to track the currently-open
# class container.  Stored on the logger (not in a module-level dict) so
# id-reuse after garbage collection can't shadow a fresh logger's state,
# and so the lifecycle is naturally tied to logger lifetime.
#
# The payload is a dict snapshot of the currently-open iteration:
#   {
#       "container":         the test class, or the looped sequence's file node
#                            (used for identity check),
#       "outer_values":      tuple[(name, value), ...] of the outer-dim sweep
#                            params for this iteration. Determines boundary
#                            transitions — when the next item's outer values
#                            differ, close+reopen.
#       "vector_index":      0-based iteration counter for THIS class. A class
#                            run with three voltage values produces vector_index
#                            0/1/2 across its three container events.
#       "first_step_index":  Position in ``logger.test_run.steps`` of THIS
#                            container's TestStep. Children appended after this
#                            index are the iteration's children for rollup.
#   }
_OPEN_CLASS_ATTR = "_testerkit_open_class_container"
# Per-class iteration counter, scoped to one logger lifetime.  Stores
# ``{class node id or call path: next_vector_index}``.  Independent of the open-container
# state because counters must survive close+reopen cycles.
_CLASS_ITERATION_COUNTERS_ATTR = "_testerkit_class_iteration_counters"


def _class_scoped_instrument_roles(cls: type | None) -> list[str]:
    """Instrument roles the CLASS declares via ``@pytest.mark.usefixtures``.

    A class-level ``usefixtures`` is the user's signal that the instrument
    covers the whole class — so it is reserved for the lifetime of the class
    **container step** rather than cycled per method. A role requested as a
    method parameter (``def test_x(self, dmm)``) is NOT a class marker and keeps
    its per-step grain. Returned sorted so multi-role acquisition uses a
    canonical order, matching the per-step reserve loop.
    """
    if cls is None:
        return []
    registered = get_registered_instrument_roles()
    roles: set[str] = set()
    for mark in marks_of(cls):
        if getattr(mark, "name", None) == "usefixtures":
            for arg in getattr(mark, "args", ()):
                if arg in registered:
                    roles.add(arg)
    return sorted(roles)


def _class_hold_take(item: pytest.Item, cls: type | None) -> Take:
    """What a class keeps from its first test to its last teardown, taken when its container
    opens.

    The roles the class names with ``@pytest.mark.usefixtures`` and what the ``scope="class"``
    fixtures of yours that its selected tests use take. Nothing else: its tests reserve what
    they take themselves. Empty when the class names nothing, so it reserves nothing of its own.
    """
    if cls is None:
        return Take()
    take = Take(roles=frozenset(_class_scoped_instrument_roles(cls)))

    outer_values = _outer_values_for(item)
    # The class's own tests of this pass. *item* can be a test of a class inside it, whose
    # values hold that class's sweep too.
    inside = [
        other
        for other in item.session.items
        if getattr(other, "cls", None) is cls
        and all(pair in outer_values for pair in _outer_values_for(other))
    ]
    for other in inside:
        take |= class_fixture_take(other)
    return whole_from_the_start(take, inside)


def _release_container_reservations(open_state: dict[str, Any]) -> None:
    """Release the class hold taken when the container's first test began to set up.

    Drops the container's own share of each reservation; a resource is freed only when every
    test's share has also unwound, so this is what ends the hold across the class.
    """
    held = open_state.get("held")
    if not held:
        return
    pool = get_instrument_pool()
    if pool is None:
        return
    pool.release_all(held)


def _containers_for(item: pytest.Item) -> list[dict[str, Any]]:
    """The containers an item runs inside, outermost first (its classes, or a sequence's groups).

    ``outer_values`` are the values of the container's own sweep, which tell its passes apart;
    ``condition`` those its vector carries, the sweeps of the classes around it included.
    """
    if isinstance(item, SequenceStepItem):
        return [
            {
                "container": ref.group,
                "key": ref.group.path,
                "outer_values": tuple(sorted(ref.row.items())),
                "condition": tuple(sorted(ref.row.items())),
                "pass_index": ref.index,
                "group": ref.group,
            }
            for ref in item.stash.get(_STEP_GROUPS, [])
        ]
    nodes = class_nodes(item)
    if not nodes:
        return []
    values = _outer_values_for(item)
    above: set[str] = set()
    containers = []
    for node in nodes:
        names = _class_sweep_names(node)
        above |= names
        own = tuple(pair for pair in values if pair[0] in names)
        condition = tuple(pair for pair in values if pair[0] in above) if own else ()
        containers.append(
            {
                "container": node.obj,
                "key": node.nodeid,
                "outer_values": own,
                "condition": condition,
                "pass_index": None,
                "group": None,
            }
        )
    return containers


def _same_container(open_state: dict[str, Any], wanted: dict[str, Any]) -> bool:
    return (
        open_state["container"] is wanted["container"]
        and open_state["outer_values"] == wanted["outer_values"]
        # ``1``, ``True`` and ``1.0`` are equal, and are three values of a sweep.
        and value_key(json_safe(open_state["outer_values"]))
        == value_key(json_safe(wanted["outer_values"]))
        and open_state.get("pass_index") == wanted["pass_index"]
    )


def _close_container(logger_inst: Any, open_state: dict[str, Any]) -> None:
    """Cascade the iteration's outcome into the container row and close it."""
    # Cascade child step outcomes into the container before we close it
    # so the container row reflects "did anything in this iteration fail".
    _stamp_container_outcome(logger_inst, open_state)
    open_vec = open_state.get("vector")
    if open_vec is not None:
        logger_inst.end_outer_vector(open_vec)
    logger_inst.end_step()
    _release_container_reservations(open_state)


def _close_left_containers(
    logger_inst: Any, item: pytest.Item
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Close the open containers *item* has left, innermost first, releasing their class holds.

    Returns the open stack, the containers *item* wants (outermost first) and how many of
    them are already open.
    """
    stack: list[dict[str, Any]] = getattr(logger_inst, _OPEN_CLASS_ATTR, None) or []
    wanted = _containers_for(item)
    keep = 0
    while keep < min(len(stack), len(wanted)) and _same_container(stack[keep], wanted[keep]):
        keep += 1
    while len(stack) > keep:
        _close_container(logger_inst, stack.pop())
    setattr(logger_inst, _OPEN_CLASS_ATTR, stack)
    return stack, wanted, keep


def _ensure_class_container(logger_inst: Any, item: pytest.Item) -> None:
    """Open the containers an item runs inside, closing those it has left.

    A pytest class IS a hardware-test sequence — a named, ordered group of
    steps. Logging it as a step gives ``step_path`` the hierarchical form
    ``TestPowerSequence/test_efficiency`` automatically (children push onto
    ``_step_stack``). A sequence file whose own ``sweeps`` loop its steps is the same
    kind of group, one iteration per pass; so is a call step, one iteration per row of
    its sweeps. Groups nest: a call inside a loop, a call inside a called sequence.

    The open containers are a stack. An item wants a chain of containers (outermost
    first); the ones both share stay open, the others close (innermost first) and the
    item's own open. Two containers are the same iteration when they are the same
    group and class and have the same outer-dim sweep values and index; a different
    iteration closes and reopens, so iteration N's events sit under a fresh container
    row with the iteration's ``vector_index`` and outer-dim ``inputs``.

    Called before ``logger.start_step`` for the test method itself, and from
    ``pytest_runtest_makereport`` so a setup-phase failure also closes the
    container instead of leaving it dangling until session end.
    """
    stack, wanted, keep = _close_left_containers(logger_inst, item)
    if keep == len(stack) == len(wanted):
        return  # same iteration of every container — still inside; nothing to do

    holds: list[Held] = item.stash.get(_CLASS_HOLD, [])  # each container owns its own from here
    if _CLASS_HOLD in item.stash:
        del item.stash[_CLASS_HOLD]
    for position, want in enumerate(wanted[keep:]):
        identity = want["container"]
        outer_values = want["outer_values"]
        group: _Group | None = want["group"]
        container_name = group.name if group is not None else identity.__name__
        counter_key = want["key"]

        # A class that hoists instruments to class scope took them (its own and its tests',
        # in one go) when its first test began to set up (``_reserve_before_setup``); the
        # container owns that hold for its whole lifetime. Each test's own reservation is a
        # share of the same reservations, so the resources are held continuously across the
        # class. A refused class hold leaves the container open holding nothing, so the
        # test's "resource unavailable" step record lands under the class path.
        container_retry = getattr(item, "execution_count", 1) - 1
        container_held = holds[position] if position < len(holds) else Held()

        counters: dict[str, int] | None = getattr(logger_inst, _CLASS_ITERATION_COUNTERS_ATTR, None)
        if counters is None:
            counters = {}
            setattr(logger_inst, _CLASS_ITERATION_COUNTERS_ATTR, counters)
        vi = counters.get(counter_key, 0)
        counters[counter_key] = vi + 1

        # ``first_step_index`` is the position where the container's TestStep
        # is about to be appended (``len(steps)`` before append).  Children
        # appended afterwards are this iteration's children for rollup.
        first_step_index = len(logger_inst.test_run.steps)
        if group is not None:
            container_target: str | None = group.target
        else:
            container_target = want["key"]
        logger_inst.start_step(
            container_name,
            # A container nested under another one names it, so the parent stays open.
            class_name=stack[-1]["name"] if stack else container_name,
            step_type="sequence",
            step_section=group.section if group is not None else None,
            step_target=container_target,
            step_index=getattr(item, "stash", {})
            .get(_GROUP_STEP_INDEX, {})
            .get(group.path if group is not None else f"class:{want['key']}"),
            step_retry=container_retry,
            step_path=group.path if group is not None else None,
            inputs=group.params if group is not None else None,
        )
        # A class-outer vector is a real condition point ONLY when the class
        # carries a ``testerkit_sweeps`` marker (``condition`` non-empty). For
        # an unswept container there is no condition point: pushing one would
        # (a) write a spurious empty vector row and (b) install a bogus
        # enclosing vector for the methods, mis-routing their measurements off
        # their own vectors and onto the step row. So open the outer vector
        # only when the class actually sweeps — otherwise the container is a
        # pure structural step and the methods' context stays un-shadowed.
        c_vec: TestVector | None = None
        if want["condition"]:
            c_vec = TestVector(
                index=vi,
                inputs=dict(want["condition"]),
                # A sequence's sweeps are its file's; a class's are a marker's.
                param_source_methods=(
                    dict.fromkeys(dict(want["condition"]), "config") if group is not None else {}
                ),
            )
            logger_inst.begin_outer_vector(c_vec)
        stack.append(
            {
                "container": identity,
                "name": container_name,
                "outer_values": outer_values,
                "pass_index": want["pass_index"],
                "looped": group is not None and group.kind == "loop",
                "skip": group.skip if group is not None else None,
                "vector_index": vi,
                "first_step_index": first_step_index,
                "vector": c_vec,
                "held": container_held,
            }
        )


def _close_open_class_container(logger_inst: Any) -> None:
    """Force-close any still-open containers at session end, innermost first."""
    stack: list[dict[str, Any]] = getattr(logger_inst, _OPEN_CLASS_ATTR, None) or []
    try:
        while stack:
            open_state = stack.pop()
            try:
                _stamp_container_outcome(logger_inst, open_state)
                vec = open_state.get("vector")
                if vec is not None:
                    logger_inst.end_outer_vector(vec)
                logger_inst.end_step()
            finally:
                _release_container_reservations(open_state)
    finally:
        setattr(logger_inst, _OPEN_CLASS_ATTR, None)


def _parent_of(step_path: str) -> str:
    """Derive the parent path from a step path (inverse of the path join)."""
    return step_path.rsplit("/", 1)[0] if "/" in step_path else ""


def _stamp_container_outcome(logger_inst: Any, open_state: dict[str, Any]) -> None:
    """Cascade THIS iteration's child step outcomes into the container's outcome.

    A container step (a class / sequence) doesn't run measurements itself —
    its outcome is the worst outcome among ITS OWN ITERATION's children.
    Walks ``test_run.steps`` from ``first_step_index + 1`` to the end of the
    list (i.e., everything appended since the container opened), filtering
    by deriving parent from ``step_path`` to skip nested-deeper
    descendants. Severity ladder via ``escalate_outcome``.

    Critical isolation property: when class TestSeq runs three iterations,
    iteration 1's children at indices [3..5] must NOT leak into iteration
    0's rollup walking [1..2]. The ``first_step_index`` watermark is what
    keeps these disjoint.

    No-op when the container step can't be located (defensive — the rest of
    cleanup proceeds).
    """
    first_idx = open_state["first_step_index"]
    steps = logger_inst.test_run.steps
    if first_idx >= len(steps):
        return
    container = steps[first_idx]
    container_path = container.step_path
    # Retry-aware: a child test that ran twice (testerkit_retry +
    # pytest-rerunfailures) contributes only its FINAL attempt's
    # outcome to the container rollup. ``retry_aware_rollup`` groups
    # by ``step_target`` (last-attempt-wins per group) — same shape as the
    # run-level rollup in ``logger.finalize``, just scoped to one
    # container's children. Industry convention: pytest-rerunfailures,
    # STDF MIR.RTST_COD, Jenkins flaky-test-handler all treat the
    # final attempt as the disposition; the prior attempts stay in
    # the step record as retest metadata.
    # A looped sequence's steps are recorded at the top level, so all of the iteration's
    # steps are its children; a class's methods are the steps one level below its path.
    looped = open_state.get("looped", False)
    eligible = [
        s for s in steps[first_idx + 1 :] if looped or _parent_of(s.step_path) == container_path
    ]
    container.outcome = retry_aware_rollup(eligible)
    # A call whose time ran out has no verdict, also between two of its steps.
    if open_state.get("timed_out"):
        container.outcome = escalate_outcome(container.outcome, Outcome.ERRORED)
    # A call skipped by its own `skip:` keeps that reason (Y176 (1), Y218 (75)).
    if container.outcome == Outcome.SKIPPED and open_state.get("skip"):
        _keep_message(container, open_state["skip"])


def _start_item_step(
    logger_inst: Any,
    item: pytest.Item,
    func: Any,
    func_name: str,
    step_idx: int | None,
    step_retry: int,
) -> None:
    """Open the step record for *item* (the call wrapper and a setup failure share it)."""
    logger_inst.start_step(
        func_name,
        class_name=_enclosing_name(item),
        step_type=item.stash.get(_STEP_KIND, "test"),
        step_section=_item_section(item),
        step_target=_item_row_target(item),
        step_index=step_idx,
        step_retry=step_retry,
        step_path=(
            _item_step_path(item, func, func_name) if isinstance(item, SequenceStepItem) else None
        ),
    )
    step = logger_inst.test_run.steps[-1]
    step._item_id = item.nodeid
    saved_warnings.item_step(item.config, step.step_path, logger_inst.current_step_index)
    # A skip or a failed reservation trims the fixture names; the full list is kept aside.
    names = item.stash.get(_FULL_FIXTURES, getattr(item, "fixturenames", ()))
    if "vectors" in names and not is_projects_own(item, "vectors"):
        step._loop_item = item.nodeid


def _item_step_inputs(
    item: pytest.Item,
) -> tuple[int | None, int | None, dict[str, Any]]:
    """``(step_index, vector_index, inputs)`` for an item's record: the values its test gets,
    which are recorded as the step's inputs."""
    step_idx, vec_idx, _inputs = _step_vector_for_item(item)
    return step_idx, vec_idx, item_conditions(item)


def _own_inputs(item: pytest.Item, inputs: dict[str, Any]) -> dict[str, Any]:
    """The *inputs* that are the item's own, not the value of a sequence around it."""
    outer = dict(_outer_values_for(item))
    # A name the step sweeps is its own, the sequence sweeping it too or not.
    vector = item.stash.get(STEP_VECTOR, {})
    return {k: v for k, v in inputs.items() if k in vector or k not in outer or v != outer[k]}


# The class hold taken for an item whose class container is about to open; the container
# takes it over when it opens.
_CLASS_HOLD: pytest.StashKey[list[Held]] = pytest.StashKey()
# What the item itself reserved before its setup, given back after its teardown.
_ITEM_HOLD: pytest.StashKey[Held] = pytest.StashKey()


def _item_retry(item: pytest.Item) -> int:
    """The 0-based rerun count of the attempt *item* is running."""
    return getattr(item, "execution_count", 1) - 1


def _record_left_out(logger_inst: Any, item: pytest.Item, inputs: dict[str, Any]) -> None:
    """Record, on the step just opened, the vectors that marks left out of its loop."""
    left_out = item.stash.get(LEFT_OUT_VECTORS, [])
    if not left_out:
        return
    matrix_map = state_node(item).stash.get(VECTORS_MATRIX_KEY, {})
    count = len(matrix_map.get(getattr(item, "originalname", ""), []))
    sources = item_value_sources(item)
    from_yaml = yaml_names(item)
    for vector, reason in left_out:
        # With the item's own inputs, such as a fixture's param, as the loop's other vectors.
        params = {**inputs, **vector.params()}
        logger_inst.record_skipped_vector(
            vector["_index"],
            params,
            reason,
            count=count,
            sources={**sources, **{n: "config" for n in vector.params() if n in from_yaml}},
        )


def _record_setup_failure_step(
    logger_inst: Any,
    item: pytest.Item,
    message: str | None,
    outcome: Outcome = Outcome.ERRORED,
    *,
    ensure_container: bool = True,
) -> None:
    """Give an item whose setup failed its own step record carrying *outcome* (it never
    reached the call)."""
    func = getattr(item, "function", None)
    func_name = _step_function_name(item, func, item.name)
    step_idx, vec_idx, inputs = _item_step_inputs(item)
    if ensure_container:
        _ensure_class_container(logger_inst, item)
    _start_item_step(logger_inst, item, func, func_name, step_idx, _item_retry(item))
    _record_left_out(logger_inst, item, inputs)
    step = logger_inst.test_run.steps[-1]
    vector: TestVector | None = None
    if _own_inputs(item, inputs):
        # Which vector this was, so a retry of it that passes replaces this record.
        index = vec_idx if vec_idx is not None else 0
        vector = TestVector(
            index=index,
            inputs=dict(inputs),
            param_source_methods=item_value_sources(item),
            outcome=outcome,
            message=message,
        )
        logger_inst.begin_outer_vector(vector)
    _keep_message(step, message)
    step.outcome = escalate_outcome(step.outcome, outcome)
    if vector is not None:
        logger_inst.end_outer_vector(vector)
    logger_inst.end_step()


@pytest.hookimpl(hookwrapper=True, trylast=True)
def pytest_runtest_call(item: pytest.Item) -> Iterator[None]:
    """Open a step for every pytest-native test; reset dedup sets after.

    Opens a logger step around the test body so every measurement
    inside the method lands in a step scoped to that test. Applies
    equally to class-based sequences and loose module-level
    ``def test_*`` functions.

    Runs as a hookwrapper (rather than an autouse fixture) so it fires
    *after* all setup fixtures — including ones that install the run scope
    via ``set_current_run_scope``. Autouse ordering between unrelated
    autouse fixtures is unspecified, which previously let
    ``log_measurement`` auto-create (and reset) the step before the
    wrapper could open it.

    Stamps ``step.outcome`` from the call-phase exception (closes the
    bare-assert visibility gap — ``assert v > 0`` failures escalate the
    step to FAILED even when no measurement was recorded). On a passing
    test, also runs :func:`_audit_traceability`: when the stamped phase requires
    ``require_characteristics``, every measurement must name a characteristic.
    """
    logger_inst = get_current_run_scope()
    func = getattr(item, "function", None)

    if logger_inst is not None:
        func_name = _step_function_name(item, func, item.name)
        # Look up pre-assigned (step_index, vector_index, inputs) from the
        # collection-time manifest so all sweep variants of the same logical
        # step share one step_index, distinguished by vector_index.
        step_idx, vec_idx, inputs = _item_step_inputs(item)
        # Open the class container if we just transitioned to a new class.
        step_retry = getattr(item, "execution_count", 1) - 1
        _ensure_class_container(logger_inst, item)
        _start_item_step(logger_inst, item, func, func_name, step_idx, step_retry)
        _record_left_out(logger_inst, item, inputs)
        outer_vec: TestVector | None = None
        if _own_inputs(item, inputs):
            outer_vec = TestVector(
                index=vec_idx if vec_idx is not None else 0,
                inputs=dict(inputs),
                param_source_methods=item_value_sources(item),
            )
            logger_inst.begin_outer_vector(outer_vec)
        item.stash[_BODY_RUNNING] = True
        outcome_obj = None

        def close() -> None:
            if outer_vec is not None:
                logger_inst.end_outer_vector(outer_vec)
            logger_inst.end_step()
            logger_inst._step_seen_names.clear()
            logger_inst._step_seen_repeatable.clear()

        def finish(report: pytest.TestReport | None, at_prompt: bool = False) -> None:
            try:
                if outcome_obj is not None:
                    _stamp_step_from_report(item, logger_inst, outcome_obj, report)
                    # A ``TestCase`` keeps what it raised from the call.
                    raised = (
                        outcome_obj.excinfo[1]
                        if outcome_obj.excinfo is not None
                        else item.stash.get(_KEPT_ASIDE, None)
                    )
                    if isinstance(raised, PromptStoppedError):
                        # The operator stopped the run at a prompt: finish this step, run
                        # teardown, start nothing else.
                        request_stop(item.session, _prompt_stop_reason(raised))
            finally:
                # What is typed at the debugger's prompt belongs to this step.
                if at_prompt:
                    item.stash[_CLOSE_AFTER_PROMPT] = close
                else:
                    close()

        # pytest makes no report for an exception that ends the session.
        ends_session = True
        try:
            outcome_obj = yield
            item.stash[_BODY_RUNNING] = False
            body_ended(item, outcome_obj.excinfo is not None)
            _raise_loop_limit_failures(item, outcome_obj)
            ends_session = outcome_obj.excinfo is not None and issubclass(
                outcome_obj.excinfo[0], KeyboardInterrupt | pytest.exit.Exception
            )
            if outcome_obj.excinfo is None:
                _audit_traceability(item, logger_inst)
        finally:
            # The verdict is pytest's (an ``xfail`` is only decided in its report), so the step
            # ends in ``pytest_runtest_makereport``.
            if ends_session:
                finish(None)
            else:
                item.stash[_OPEN_CALL] = finish
        return

    yield


def _escalate_step_and_run(logger_inst: Any, step: Any, new_outcome: Outcome) -> None:
    """Cascade ``new_outcome`` into ``step.outcome`` (when present) or
    the logger's external-run-outcome accumulator.

    Called from runner-side signal hooks (``pytest_runtest_call`` for
    call-phase exceptions, ``pytest_runtest_makereport`` for setup/
    teardown failures, ``pytest_keyboard_interrupt`` for ABORTED).

    Run-level outcome is NOT stamped incrementally here. ``finalize()``
    walks ``test_run.steps`` via :func:`retry_aware_rollup` and folds
    in :attr:`RunScope._external_run_outcome` to compute the final
    run outcome. The retry-aware rollup is what makes a passing retry
    correctly stamp the run as ``PASSED`` instead of the worst earlier
    attempt's outcome.

    When ``step is None`` (setup failure before the step opened, or a
    keyboard interrupt with no test running), the outcome has no step
    to attach to — it routes through
    :meth:`RunScope.record_external_outcome` so ``finalize()``
    still picks it up.

    Callers must pass a non-None ``logger_inst`` (they all check upstream
    via ``get_current_run_scope()``).
    """
    if step is not None:
        step.outcome = escalate_outcome(step.outcome, new_outcome)
    else:
        logger_inst.record_external_outcome(new_outcome)


def _prompt_stop_reason(exc: BaseException) -> str:
    """pytest's "Interrupted:" text for a run a prompt stopped: why, in the prompt's own
    words (an operator Stop, a timeout, a CI prompt nobody can answer)."""
    reason = (exception_message(exc) or "").splitlines()
    return (
        f"the run was stopped at a prompt: {reason[0]}"
        if reason
        else "the run was stopped at a prompt"
    )


def _keep_message(step: Any, message: str | None) -> None:
    """Keep *message* on *step* unless an earlier stated reason is already there."""
    if message and step is not None and step.message is None:
        step.message = message


_LOOP_LIMIT_FAILURES: pytest.StashKey[list[tuple[dict[str, Any], LimitFailure]]] = pytest.StashKey()


def loop_limit_failures(
    item: pytest.Item,
) -> list[tuple[dict[str, Any], LimitFailure]] | None:
    """Where the failing ``verify`` calls of *item*'s ``vectors`` loop are kept.

    ``None`` when the first one ends the loop: the step's ``on_fail`` is ``stop``, or pytest
    stops at the first failure (``-x``). Each attempt of the test starts empty.
    """
    policy = item.stash.get(_STEP_POLICY, None)
    if (policy is not None and policy.on_fail == "stop") or item.config.getoption("maxfail") == 1:
        return None
    failures: list[tuple[dict[str, Any], LimitFailure]] = []
    item.stash[_LOOP_LIMIT_FAILURES] = failures
    return failures


def _raise_loop_limit_failures(item: pytest.Item, outcome_obj: Any) -> None:
    """Fail the test body with the limit failures its ``vectors`` loop went on after.

    The first is the test's exception and lists them all. When the body ended with an error of
    its own, that error stays the test's and lists them; a skip gives way to them.
    """
    failures = item.stash.get(_LOOP_LIMIT_FAILURES, [])
    if not failures:
        return
    item.stash[_LOOP_LIMIT_FAILURES] = []
    ended_by = outcome_obj.excinfo[1] if outcome_obj.excinfo is not None else None
    first = failures[0][1]
    raised: BaseException = first
    if ended_by is not None and not isinstance(ended_by, pytest.skip.Exception):
        raised = ended_by
    if raised is not first or len(failures) > 1:
        lines = [f"limits failed in the vectors loop: {len(failures)}"]
        for params, failure in failures:
            vector = ", ".join(f"{name}={value}" for name, value in params.items())
            lines.append(f"  {vector}: {failure}")
        raised.add_note("\n".join(lines))
    outcome_obj.force_exception(raised)


@contextmanager
def _resumed_loop_vector() -> Iterator[None]:
    """Make the vector an in-body loop left by raising current again while the outcome is stamped.

    The loop's iterator closes before the runner knows the call outcome; its
    ``VectorEnded`` is held back and goes out when this block exits.
    """
    ctx = get_current_context()
    if ctx is None:
        yield
        return
    with ctx._resume_deferred_vector():
        yield


# True while an item's test body runs (its step is open).
_BODY_RUNNING: pytest.StashKey[bool] = pytest.StashKey()
# Ends the step the test body left open, given pytest's report of the call.
_OPEN_CALL: pytest.StashKey[Callable[..., None]] = pytest.StashKey()
# Ends a step that stays open while ``--pdb``'s prompt is up.
_CLOSE_AFTER_PROMPT: pytest.StashKey[Callable[[], None]] = pytest.StashKey()


@pytest.hookimpl(wrapper=True)
def pytest_exception_interact(node: pytest.Item | pytest.Collector) -> Any:
    """End the failed step once the debugger's prompt is left."""
    try:
        return (yield)
    finally:
        _close_after_prompt(node)


def _close_after_prompt(node: pytest.Item | pytest.Collector) -> None:
    close = node.stash.get(_CLOSE_AFTER_PROMPT, None)
    if close is not None:
        del node.stash[_CLOSE_AFTER_PROMPT]
        close()


# pytest did not run the test (``xfail(run=False)``).
_XFAIL_NOT_RUN: pytest.StashKey[bool] = pytest.StashKey()
# Steps pytest reported as expected failures before the run opened: (item, outcome, message).
_UNRECORDED: pytest.StashKey[list[tuple[pytest.Item, Outcome, str | None]]] = pytest.StashKey()

# pytest skipped the test in its setup.
_PYTEST_SKIP: pytest.StashKey[bool] = pytest.StashKey()

# What a stop raises: it is never an expected failure.
_STOPS = (PromptStoppedError, StopRequested, KeyboardInterrupt)


def _expected_failure(report: pytest.TestReport) -> tuple[Outcome, str] | None:
    """What a phase pytest reports as xfailed records: PASSED "expected failure: <reason>", or
    SKIPPED for ``xfail(run=False)``, which never ran. None for any other report."""
    reason = getattr(report, "wasxfail", None)
    if reason is None or not report.skipped:
        return None
    if reason.startswith("[NOTRUN] "):
        return Outcome.SKIPPED, reason
    return Outcome.PASSED, f"expected failure: {reason}" if reason else "expected failure"


# What pytest's report of the call raised, when the call itself may not have.
_KEPT_ASIDE: pytest.StashKey[BaseException | None] = pytest.StashKey()


def _stamp_step_from_report(
    item: pytest.Item,
    logger_inst: Any,
    outcome_obj: Any,
    report: pytest.TestReport | None,
) -> None:
    """Stamp the open step with what pytest reports of its call.

    An ``xfail`` pytest applied decides the step's verdict over what its measurements came to;
    they, and the vectors holding them, keep their own.
    """
    step = get_current_step()
    exc = outcome_obj.excinfo[1] if outcome_obj.excinfo is not None else None
    if step is None or report is None or isinstance(exc, _STOPS):
        report = None
    expected = _expected_failure(report) if report is not None else None
    verdict: Outcome | None = None
    with _resumed_loop_vector():
        if expected is not None:
            verdict, message = expected
            vector = get_current_vector()
            if vector is not None and vector in step.vectors:
                vector.outcome = escalate_outcome(vector.outcome, verdict)
                vector.message = vector.message or message
            step.message = message
        else:
            # A ``unittest.TestCase`` keeps its failure from the call; pytest has it at the
            # report only.
            kept = item.stash.get(_KEPT_ASIDE, None) if exc is None else None
            if kept is None:
                _stamp_step_from_call_outcome(logger_inst, outcome_obj)
            else:
                _stamp_step_from_exception(logger_inst, kept)
            if report is not None and exc is None:
                if report.passed and hasattr(report, "wasxfail"):
                    verdict = Outcome.PASSED
                elif report.failed and str(report.longrepr).startswith("[XPASS(strict)]"):
                    verdict = Outcome.FAILED
                    vector = get_current_vector()
                    if vector is not None and vector in step.vectors:
                        vector.outcome = escalate_outcome(vector.outcome, verdict)
                        vector.message = vector.message or str(report.longrepr)
                    _keep_message(step, str(report.longrepr))
    _warn_if_action_judged(item, logger_inst)
    if verdict is not None and step.outcome not in (Outcome.TERMINATED, Outcome.ABORTED):
        step.outcome = verdict


def _record_unrun_step(
    item: pytest.Item, outcome: Outcome, message: str | None, logger_inst: Any | None
) -> None:
    """Record a step pytest reported as xfailed or skipped without reaching its test body."""
    if logger_inst is None:
        item.session.stash.setdefault(_UNRECORDED, []).append((item, outcome, message))
    else:
        _record_setup_failure_step(logger_inst, item, message, outcome)


def record_unrecorded_steps(session: pytest.Session, logger_inst: Any) -> None:
    """Record the steps reported before the run opened (pytest skips an ``xfail(run=False)``
    test before any fixture, the run's own included)."""
    waiting = session.stash.get(_UNRECORDED, [])
    if not waiting:
        return
    del session.stash[_UNRECORDED]
    identity = get_current_code_identity()
    try:
        for item, outcome, message in waiting:
            set_current_code_identity(_extract_code_identity(item))
            _record_setup_failure_step(logger_inst, item, message, outcome)
    finally:
        set_current_code_identity(identity)


def _stamp_step_from_subtest(item: pytest.Item, exc: BaseException) -> None:
    """Record the failure of one ``subtests.test(...)`` block on the step that runs it.

    The block catches its exception and the body goes on, so the end of the body looks like a
    pass; pytest then fails the test by its count of failed subtests. A subtest that skips or
    xfails does not fail the test, so it leaves no mark.
    """
    logger_inst = get_current_run_scope()
    if logger_inst is None or isinstance(exc, pytest.skip.Exception | pytest.xfail.Exception):
        return
    _stamp_step_from_exception(logger_inst, exc)
    if isinstance(exc, PromptStoppedError):
        # The operator stopped the run at a prompt: pytest leaves the body at once (it does
        # not swallow the exception once the session is to fail).
        request_stop(item.session, _prompt_stop_reason(exc), fail=True)


# The steps of this run whose "an action judged" warning was already given (by step path).
_ACTION_WARNED: pytest.StashKey[set[str]] = pytest.StashKey()


def warn_action_once(config: pytest.Config, key: str, text: str) -> None:
    """Warn that action step *key* judges, once per step for the whole run."""
    warned = config.stash.setdefault(_ACTION_WARNED, set())
    if key not in warned:
        warned.add(key)
        # Raised as an error (-W error) here, it would fail pytest's report of a step that
        # is already recorded: it is only shown.
        show_config_warning(text)


def _warn_if_action_judged(item: pytest.Item, logger_inst: Any) -> None:
    """An ``action:`` step is not meant to judge: when its code did (a passed or failed
    ``assert`` or ``verify``), its verdict counts and a warning says to use ``test:``."""
    if item.stash.get(_STEP_KIND, "test") != "action":
        return
    step = get_current_step()
    if step is not None and step.outcome in (Outcome.PASSED, Outcome.FAILED):
        key = _step_key(item)
        warn_action_once(item.config, key, action_judges_text(key, takes_verify=False))


def _stamp_step_from_call_outcome(logger_inst: Any, outcome_obj: Any) -> None:
    """Translate the pluggy outcome of pytest's call phase into ``step.outcome``.

    Called from inside the ``pytest_runtest_call`` wrapper while the
    step is still open. The pluggy ``_Result`` carries ``excinfo`` for
    any exception raised during the test body. The mapping:

    * No exception:
        - if the step recorded any verdict intent at runtime — a
          rewritten assert that passed (via
          :func:`pytest_assertion_pass`) or a judged prompt
          — → ``PASSED``
        - otherwise → ``DONE`` (the step ran code, recorded no
          judgment; "recorded but unjudged" is the right semantic)
    * ``Skipped`` (``pytest.skip``, ``@pytest.mark.skip``, skipif) → SKIPPED
    * ``AssertionError`` (rewritten or bare), or the test's own ``pytest.fail`` → FAILED
    * Anything else → ERRORED

    The PASSED-vs-DONE branch consults the runtime
    ``_STEP_JUDGMENT_INTENT`` set instead of guessing from the AST.
    Accurate by construction, for the asserts that count
    (:func:`~testerkit.pytest_plugin.helper_asserts.assert_counts`).

    Uses ``escalate_outcome`` so a measurement-level FAILED that already
    cascaded into the step is not weakened by a later runner-side stamp.
    """
    from testerkit.execution._state import get_current_step

    step = get_current_step()
    if step is None:
        return
    if outcome_obj.excinfo is not None:
        _stamp_step_from_exception(logger_inst, outcome_obj.excinfo[1])
        return
    judged = str(step.id) in _STEP_JUDGMENT_INTENT
    _escalate_step_and_run(logger_inst, step, Outcome.PASSED if judged else Outcome.DONE)


def _stamp_step_from_exception(logger_inst: Any, exc: BaseException) -> None:
    """Stamp the open step, and the vector it is running, with what *exc* means for them."""
    from testerkit.execution._state import get_current_step, get_current_vector

    step = get_current_step()
    if step is None:
        return
    # A stop interrupted the step (the run's message and outcome were set when it came).
    new_outcome = Outcome.TERMINATED if isinstance(exc, StopRequested) else exception_outcome(exc)
    if is_failed_check(exc):
        _STEP_ASSERT_FAILED.add(str(step.id))
    elif isinstance(exc, PromptStoppedError):
        logger_inst.record_run_message(exception_message(exc))
    message = stated_reason(exc)
    _keep_message(step, message)
    # The vector the test body was running when it raised fails with it, even one a
    # passing measurement had already marked passed.
    vector = get_current_vector()
    if vector is not None and new_outcome != Outcome.SKIPPED:
        vector.outcome = escalate_outcome(vector.outcome, new_outcome)
        if vector.message is None:
            vector.message = message
    _escalate_step_and_run(logger_inst, step, new_outcome)


# Innermost, so pytest-rerunfailures sees the report as this leaves it.
@pytest.hookimpl(specname="pytest_runtest_makereport", wrapper=True, trylast=True)
def pytest_runtest_makereport_retry(item: pytest.Item, call: Any) -> Iterator[None]:
    if call.excinfo is not None:
        with_line_numbers(call.excinfo.value)
        call.excinfo = pytest.ExceptionInfo.from_exception(call.excinfo.value)
    report = yield
    if report.when == "setup":
        new_attempt(item)
    elif report.when == "call" and report.passed:
        item.stash[CALL_PASSED] = True
    step = get_current_step() if report.when == "call" else None
    judge_report(item, call, report, step.outcome if step is not None else None)
    return report


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_makereport(item: pytest.Item, call: Any) -> Iterator[None]:
    """Give the step the verdict of pytest's report: end the step the call left open, and
    translate setup/teardown phase failures into ``step.outcome``.

    Outermost, so the report already carries what every plugin (``xfail`` included) made of
    it. The cases:

    * a failed ``subtests.test(...)`` block, reported while the test body runs on.
    * the call → the step is stamped and ended here.
    * a phase reported as xfailed → no error; a test that never reached its body gets its
      record here.
    * ``setup`` failure → the test never ran. The step may not exist;
      the matching collected-item row stays ``planned`` unless we've
      already stamped something. We escalate any open step to ERRORED
      and rely on the manifest reconciliation for tests that never
      reached the call phase.
    * ``teardown`` failure → the step has already been closed by the
      call phase. We escalate the *closed* step's outcome and
      the run outcome so a teardown blow-up isn't silently swallowed.
    """
    # TesterKit stopped a step that ran out of time: never the failure an ``xfail`` expects. Its
    # report is built as under ``--runxfail``, so pytest, a retry and the stops read it as they
    # do for an unmarked test.
    timed_out = call.excinfo is not None and isinstance(call.excinfo.value, StepTimeout)
    runxfail = item.config.option.runxfail
    if timed_out:
        item.config.option.runxfail = True
    try:
        report = yield
    finally:
        if timed_out:
            item.config.option.runxfail = runxfail
    if call.when == "call" and item.stash.get(_BODY_RUNNING, False):
        if call.excinfo is not None:
            _stamp_step_from_subtest(item, call.excinfo.value)
        return report
    finish = item.stash.get(_OPEN_CALL, None)
    if call.when == "call" and finish is not None:
        del item.stash[_OPEN_CALL]
        item.stash[_KEPT_ASIDE] = call.excinfo.value if call.excinfo is not None else None
        finish(report, at_prompt=_opens_debugger(item, call, report))
        return report
    if call.excinfo is None:
        return report
    expected = _expected_failure(report)
    if expected is not None and not isinstance(call.excinfo.value, _STOPS):
        if expected[0] == Outcome.SKIPPED:
            item.stash[_XFAIL_NOT_RUN] = True
        if call.when != "teardown":
            _record_unrun_step(item, *expected, get_current_run_scope())
        return report
    if call.when == "call":
        return report
    logger_inst = get_current_run_scope()
    cleanup = item.config.pluginmanager.get_plugin(CLEANUP_PLUGIN)
    # A setup that skips (``skip``, ``skipif``, a skip in a fixture) never reaches the call, so
    # each such item gets its record here. A sequence's or profile's ``skip:`` does not need one,
    # and a step that a stop passes over was not run.
    found = _find_step_for_item(logger_inst, item) if logger_inst is not None else None
    if (
        call.when == "setup"
        and isinstance(call.excinfo.value, pytest.skip.Exception)
        and _CONFIG_SKIP not in item.stash
        and not (cleanup is not None and cleanup.active and cleanup.passes_over(item))
        # Another vector's record, or an earlier attempt's, is not this one's.
        and (found is None or found._item_id != item.nodeid or found.retry != _item_retry(item))
    ):
        reason = stated_reason(call.excinfo.value)
        item.stash[_PYTEST_SKIP] = True
        _record_unrun_step(item, Outcome.SKIPPED, reason, logger_inst)
        return report
    if logger_inst is None:
        return report
    exc_type = call.excinfo.type
    step = _find_step_for_item(logger_inst, item)
    if step is not None and call.when == "setup":
        # An earlier attempt's record, or another vector's: this attempt gets its own. A skip
        # leaves no record of its own, so it keeps marking the vector before it.
        other = step._item_id != item.nodeid and not issubclass(exc_type, pytest.skip.Exception)
        if step.retry != _item_retry(item) or other:
            step = None
    message = stated_reason(call.excinfo.value)
    # A prompt stopped in a fixture (an operator Stop, a timeout, an unanswerable CI prompt)
    # stops the whole run exactly as it does in the test body (Y218 (121)).
    stopped = issubclass(exc_type, PromptStoppedError)
    interrupted = issubclass(exc_type, StopRequested | KeyboardInterrupt)
    if step is not None:
        # A teardown that fails after the test itself failed (a ``unittest`` method and its
        # ``tearDown``, say) is a second reason, not a replacement: keep both, or the
        # run errors with the teardown's reason shown nowhere (#370).
        if call.when == "teardown" and message and step.message and message not in step.message:
            step.message = f"{step.message}\n{message}"
        else:
            _keep_message(step, message)
    elif not issubclass(exc_type, pytest.skip.Exception):
        # A setup error before the step opened: the item gets its own record carrying the
        # reason; the run carries on (unless a prompt stopped it), so its message stays empty.
        _record_setup_failure_step(
            logger_inst,
            item,
            message,
            Outcome.TERMINATED if stopped or interrupted else Outcome.ERRORED,
        )
        # The outcome belongs to that record, so a retry that recovers supersedes it.
        step = logger_inst.test_run.steps[-1]
    if stopped:
        new_outcome = Outcome.TERMINATED
        logger_inst.record_run_message(exception_message(call.excinfo.value))
        request_stop(item.session, _prompt_stop_reason(call.excinfo.value))
    elif interrupted:
        # The stop that interrupted the step set the run's message and outcome when it came.
        new_outcome = Outcome.TERMINATED
    elif issubclass(exc_type, pytest.skip.Exception):
        # Setup-phase skip is a normal control-flow case (``skipif``,
        # session-scoped fixture skipping). Find the step opened for
        # this nodeid (if any) and stamp SKIPPED on it; otherwise let
        # the planned-row reconciliation fall through.
        new_outcome = Outcome.SKIPPED
    else:
        new_outcome = Outcome.ERRORED
    _escalate_step_and_run(logger_inst, step, new_outcome)
    if step is not None and call.when == "teardown":
        logger_inst.amend_ended_step(step)
    return report


def _find_step_for_item(logger_inst: Any, item: pytest.Item) -> Any | None:
    """Return the most recent step recorded for *item* on the active run."""
    target = _item_row_target(item)
    path = _item_step_path(item, getattr(item, "function", None), item.name)
    for step in reversed(logger_inst.test_run.steps):
        if step.step_target == target and step.step_path == path:
            return step
    return None


def _recorded_outcome(item: pytest.Item) -> Outcome | None:
    """What the open run's record says the step for *item* came to."""
    logger_inst = get_current_run_scope()
    step = _find_step_for_item(logger_inst, item) if logger_inst is not None else None
    return step.outcome if step is not None else None


def crash_message(exc: BaseException) -> str:
    return f"pytest crashed: {exception_message(exc)}"


def _opens_debugger(item: pytest.Item, call: Any, report: pytest.TestReport) -> bool:
    """Whether ``--pdb`` opens its prompt on this report."""
    return (
        bool(item.config.getoption("usepdb"))
        and report.failed
        and call.excinfo is not None
        and not isinstance(call.excinfo.value, bdb.BdbQuit)
    )


@pytest.hookimpl(tryfirst=True)  # before the terminal reporter, whose own report can raise
def pytest_internalerror(excinfo: Any) -> None:
    """A crash inside pytest (a broken hook, a plugin) ends the run ``errored``.

    Pytest still tears the fixtures down and finishes the session, where the run is closed with
    the tests it never reached listed as not started. Without this it would close on what had
    run so far, which can all have passed.
    """
    run = get_current_run_scope()
    if run is not None:
        run.record_run_message(crash_message(excinfo.value))
        run.record_external_outcome(Outcome.ERRORED)


def pytest_keyboard_interrupt(excinfo: Any) -> None:
    """Stamp TERMINATED on any in-flight step + the active run on Ctrl-C.

    Pytest fires this once when KeyboardInterrupt propagates out of the
    test loop. Any step still open at that point was stopped
    mid-flight; the run as a whole is terminated. We use TERMINATED
    rather than ABORTED because pytest is about to run fixture
    teardowns — instruments get safe-stated, the parquet gets
    finalized via the logger fixture's teardown. TestStand
    semantics: Terminated = stopped with cleanup; Aborted is reserved
    for the no-cleanup case (Ctrl-\\: see ``stop_signals.StopSignals``).

    In orchestrator mode (the active :class:`SiteRunner` is exposed
    via ContextVar) the orchestrator forwards SIGTERM to every live
    child *before* its own teardown unwinds. Each child's installed
    SIGTERM-to-KeyboardInterrupt converter then drives the same
    cleanup chain, landing every per-site run as ``Terminated``
    instead of orphan ``Aborted`` fallbacks.
    """
    logger_inst = get_current_run_scope()
    if logger_inst is not None:
        from testerkit.execution._state import get_current_step

        step = get_current_step()
        reason = stop_reason() if isinstance(excinfo.value, KeyboardInterrupt) else None
        message = reason or exception_message(excinfo.value)
        _keep_message(step, message)
        logger_inst.record_run_message(message)
        _escalate_step_and_run(logger_inst, step, Outcome.TERMINATED)

    runner = get_active_site_runner()
    if runner is not None:
        if runner.quit_requested and logger_inst is not None:
            # Ctrl-\\ ended the sites without their cleanup, so the run is aborted.
            logger_inst.record_external_outcome(Outcome.ABORTED)
        runner._propagate_termination(stop_reason())


def _audit_traceability(item: pytest.Item, logger_inst: Any) -> None:
    """Pytest adapter — the ``require_characteristics`` check for the run's rules.

    A failed check fails the test and the step (the step was already stamped from the
    call outcome, so it is escalated here).
    """
    requirement = run_requirement(logger_inst, "require_characteristics")
    try:
        audit_traceability(
            logger_inst,
            requirement=requirement,
            spec_active=get_active_part_context() is not None,
        )
    except AssertionError as exc:
        step = get_current_step()
        if step is not None:
            _escalate_step_and_run(logger_inst, step, Outcome.FAILED)
            _keep_message(step, str(exc))
        raise


@pytest.hookimpl(tryfirst=True)
def pytest_runtestloop(session):
    """Take over the test loop when this process is the multi-site orchestrator.

    In orchestrator mode, delegates to :func:`run_multi_site_session`, which
    spawns per-site pytest children and reports aggregate results. In worker
    or single-site mode, returns ``None`` to fall through to pytest's default
    loop.
    """
    from testerkit.execution.site_runner import is_orchestrator_mode, run_multi_site_session

    if not is_orchestrator_mode(session.config):
        return None

    station_config_obj = load_chosen_station(session.config)
    session.config.stash[RAN_KEY] = True
    # Every site runs under the one decision this launch made.
    before = os.environ.get(PHASE_RULES_ENV)
    os.environ[PHASE_RULES_ENV] = phase_rules(session.config).model_dump_json()
    try:
        return run_multi_site_session(session, station_config=station_config_obj)
    finally:
        _restore_env(PHASE_RULES_ENV, before)


# StashKey for the self-loop vectors matrix. Populated by
# :func:`pytest_generate_tests` whenever the test signature asks for the
# ``vectors`` fixture: the full pre-expanded matrix (native parametrize ×
# step sweeps × profile overrides) is stashed on the test node
# for the fixture to iterate over, and pytest parametrize expansion is
# suppressed so the test executes as a single case.
VECTORS_MATRIX_KEY: pytest.StashKey[dict[str, list[Vector]]] = pytest.StashKey()
# The vectors of an item's loop that marks left out, each with its reason.
LEFT_OUT_VECTORS: pytest.StashKey[list[tuple[Vector, str]]] = pytest.StashKey()


def _profile_for_metafunc(metafunc: pytest.Metafunc) -> tuple[TestEntry, bool]:
    """What the profile's ``steps:`` gives the test, and whether its ``sweeps`` replace the
    code's ``testerkit_sweeps`` (``[]`` included)."""
    cls = metafunc.cls
    where = (cls.__name__ if cls is not None else None, metafunc.function.__name__)
    node_id = metafunc.definition.nodeid
    profile = get_active_profile()
    return (
        discovered_entry(profile, *where, node_id),
        "sweeps" in discovered_replaced(profile, *where, node_id),
    )


def _argnames(mark: pytest.Mark) -> list[str]:
    """The argument names of one ``@pytest.mark.parametrize``."""
    return parametrize_argnames(mark.args[0] if mark.args else mark.kwargs.get("argnames", ()))


def _parametrize_without(mark: pytest.Mark, names: set[str]) -> pytest.Mark | None:
    """*mark* without the arguments *names*: its other arguments keep their rows, ids and
    marks; ``None`` when none is left."""
    argnames = _argnames(mark)
    keep = [i for i, name in enumerate(argnames) if name not in names]
    if len(keep) == len(argnames):
        return mark
    if not keep:
        return None
    argvalues = mark.args[1] if len(mark.args) > 1 else mark.kwargs["argvalues"]
    rows = []
    for raw in argvalues:
        # A ``pytest.param`` carries its own id and marks.
        values = parametrize_row(mark.args[0] if mark.args else mark.kwargs["argnames"], raw)
        rows.append(
            pytest.param(
                *(values[i] for i in keep),
                marks=getattr(raw, "marks", ()),
                id=getattr(raw, "id", None),
            )
        )
    options = {k: v for k, v in mark.kwargs.items() if k not in ("argnames", "argvalues")}
    if isinstance(options.get("indirect"), (list, tuple)):
        options["indirect"] = [n for n in options["indirect"] if n not in names]
    return pytest.mark.parametrize(
        [argnames[i] for i in keep], rows, *mark.args[2:], **options
    ).mark


@pytest.hookimpl(specname="pytest_generate_tests", wrapper=True)
def pytest_hide_replaced_parametrize(metafunc: pytest.Metafunc) -> Iterator[None]:
    """A profile's sweep takes its names out of an ``@parametrize``, as a sequence step's
    sweep does, while the test is parametrized."""
    entry, _ = _profile_for_metafunc(metafunc)
    swept = swept_names(entry.sweeps)
    nodes = metafunc.definition.listchain() if swept else []
    hidden = [(node, list(node.own_markers)) for node in nodes]
    for node, marks in hidden:
        rewritten = [
            _parametrize_without(m, swept) if m.name == "parametrize" else m for m in marks
        ]
        node.own_markers[:] = [m for m in rewritten if m is not None]
    try:
        return (yield)
    finally:
        # The test's own node is done with; its class and module are shared with others.
        for node, marks in hidden:
            if node is not metafunc.definition:
                node.own_markers[:] = marks


@pytest.hookimpl(tryfirst=True)
def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """Expand parametrize entries from inline + profile scopes.

    Sources:
      * Inline ``@pytest.mark.testerkit_sweeps(...)`` decorators.
      * Profile ``config.sweeps`` and ``runner.marks`` parametrize entries.

    This hook applies each as :meth:`metafunc.parametrize`, stacking
    with inline ``@pytest.mark.parametrize`` decorators (which pytest's
    built-in hook already processes). Different argnames per entry are
    required by pytest — overlap raises a collection-time
    :class:`pytest.UsageError`.

    Self-loop mode (``vectors`` fixture in signature): only INNER
    (function-level) parametrize calls get consumed into the matrix;
    OUTER (class-level, module-level) sweeps still pass through
    :meth:`metafunc.parametrize` so pytest fans out one item per outer
    iteration. That preserves the class-container per-iteration shape
    even when the method body uses ``vectors`` for its inner sweeps.
    """
    # Classify testerkit_sweeps markers by owning node level. Function-level
    # markers (``own_markers`` on the test function) are INNER — they
    # parametrize within one logical step. Class-level + higher markers
    # are OUTER — they fan out across separate pytest items so the
    # class container can iterate per-condition.
    own_marks = [
        m for m in getattr(metafunc.definition, "own_markers", []) if m.name == "testerkit_sweeps"
    ]
    parent_marks: list[pytest.Mark] = []
    parent = metafunc.definition.parent
    while parent is not None:
        for m in getattr(parent, "own_markers", []):
            if m.name == "testerkit_sweeps":
                parent_marks.append(m)
        parent = getattr(parent, "parent", None)

    # Within a level, the TOP decorator is the outermost. ``own_markers``
    # lists decorators bottom-up, so reverse to put top first.
    own_marks.reverse()
    # Across levels, the highest ancestor (module > class) is outermost.
    # The walk above goes class-first then module; reverse so module-level
    # sweeps come first when present.
    parent_marks.reverse()

    profile_entry, replaced = _profile_for_metafunc(metafunc)
    reasons = None
    outer_sweeps, inner_sweeps = [], []
    try:
        outer_sweeps = [] if replaced else entries_from_marks(parent_marks)
        inner_sweeps = [] if replaced else entries_from_marks(own_marks)
    except ValidationError as exc:
        reasons = "; ".join(e["msg"].removeprefix("Value error, ") for e in exc.errors())
    if reasons is not None:
        # Outside the ``except``: inside it, pytest prints the pydantic traceback too.
        refuse(f"{metafunc.definition.nodeid}: testerkit_sweeps: {reasons}")

    outer_calls: list[tuple[Any, list[Any], dict[str, Any]]] = []
    for entry in outer_sweeps:
        argnames, argvalues = sweep_to_parametrize_args(entry)
        outer_calls.append((argnames, argvalues, {}))

    inner_calls: list[tuple[Any, list[Any], dict[str, Any]]] = []
    for entry in inner_sweeps:
        argnames, argvalues = sweep_to_parametrize_args(entry)
        inner_calls.append((argnames, argvalues, {}))
    # Profile parametrize is keyed by class.method, so all entries
    # are method-level → inner.
    inner_calls.extend(parametrize_calls_for_entry(profile_entry))
    loops = "vectors" in metafunc.fixturenames and not is_projects_own(
        metafunc.definition, "vectors"
    )
    _stash_sweep_layers(metafunc, outer_calls, inner_calls, loops)
    if (node := metafunc.definition.parent) is not None:
        node.stash.setdefault(PROFILE_SWEPT, {})[metafunc.definition.originalname] = swept_names(
            profile_entry.sweeps
        )

    if loops:
        # Inner sweeps + function-level @parametrize feed the matrix.
        inline_rows = _consume_parametrize_markers(metafunc)
        config_rows: list[dict[str, Any]] = [{}]
        for argnames, argvalues, _extra in inner_calls:
            rows = parametrize_call_rows(argnames, argvalues)
            config_rows = [join_rows(base, row) for base in config_rows for row in rows]
        if config_rows == [{}]:
            full_rows = inline_rows
        elif not inline_rows:
            full_rows = config_rows
        else:
            full_rows = [join_rows(i, s) for i in inline_rows for s in config_rows]
        full_matrix = [Vector(**row, _index=i) for i, row in enumerate(full_rows)]
        node_parent = metafunc.definition.parent
        if node_parent is not None:
            matrix_map = node_parent.stash.setdefault(VECTORS_MATRIX_KEY, {})
            matrix_map[metafunc.definition.originalname] = full_matrix
        # Outer sweeps STILL parametrize at the pytest level so the
        # class container fans out one iteration per outer condition.
        for argnames, argvalues, extra in outer_calls:
            metafunc.parametrize(argnames, argvalues, **extra)
        return

    for argnames, argvalues, extra in outer_calls + inner_calls:
        metafunc.parametrize(argnames, argvalues, **extra)


def _parametrize_marker_calls(
    marks: Iterable[pytest.Mark],
) -> list[tuple[Any, list[Any], dict[str, Any]]]:
    """The ``(argnames, argvalues, {})`` of the ``@pytest.mark.parametrize`` among *marks*."""
    calls: list[tuple[Any, list[Any], dict[str, Any]]] = []
    for mark in (m for m in marks if m.name == "parametrize"):
        argnames = mark.args[0] if mark.args else mark.kwargs.get("argnames")
        argvalues = mark.args[1] if len(mark.args) > 1 else mark.kwargs.get("argvalues")
        if argnames is not None and argvalues is not None:
            calls.append((argnames, list(argvalues), {}))
    return calls


def _call_layers(calls: list[tuple[Any, list[Any], dict[str, Any]]]) -> SweepLayers:
    """Sweep layers (``{name: [values]}``) of parametrize calls; values made JSON-safe."""
    layers: SweepLayers = []
    for argnames, argvalues, _extra in calls:
        names = parametrize_argnames(argnames)
        try:
            rows = parametrize_call_rows(argnames, argvalues)
        except ValueError:
            # pytest reports the malformed call itself when it parametrizes.
            continue
        layers.append({name: [json_safe(row[name]) for row in rows] for name in names})
    return layers


def _stash_sweep_layers(
    metafunc: pytest.Metafunc,
    outer_calls: list[tuple[Any, list[Any], dict[str, Any]]],
    inner_calls: list[tuple[Any, list[Any], dict[str, Any]]],
    loops: bool,
) -> None:
    """Keep a test's sweep layers on its node for the plan.

    Class-level sweeps loop the class's passes; a test outside a class has no pass to loop,
    so its outer sweeps are vectors of its own.
    """
    definition = metafunc.definition
    mark_calls = _parametrize_marker_calls(definition.iter_markers())
    outer, own = _call_layers(outer_calls), _call_layers(inner_calls + mark_calls)
    # A ``vectors`` loop takes over the sweeps and the marks on the test itself; pytest
    # parametrizes everything else, a ``{value, id}`` sweep entry as ``pytest.param``.
    looped, parametrized = [], outer_calls + inner_calls
    if loops:
        on_test = definition.own_markers
        looped = inner_calls + _parametrize_marker_calls(on_test)
        parametrized = outer_calls
        mark_calls = _parametrize_marker_calls(
            m for m in definition.iter_markers() if not any(m is o for o in on_test)
        )
    values = _call_values(parametrized + mark_calls + looped)
    if metafunc.cls is None:
        outer, own = [], outer + own
    node = metafunc.definition.parent
    if node is not None:
        node.stash.setdefault(SWEEP_LAYERS_KEY, {})[metafunc.definition.originalname] = (
            outer,
            own,
            values,
        )


def _consume_parametrize_markers(metafunc: pytest.Metafunc) -> list[dict[str, Any]]:
    """Extract function-level parametrize markers and remove them from the node.

    Returns a cross-part list of row dicts across every consumed
    marker (so ``@parametrize("vin", [...])`` + ``@parametrize("load",
    [...])`` yields ``{vin, load}`` rows). Mutates
    ``metafunc.definition.own_markers`` in place to drop the consumed
    markers so pytest's built-in parametrize handler does not re-expand
    them into separate test cases.

    Class-level ``@pytest.mark.parametrize`` is rejected: we cannot
    remove per-method markers from a shared class, and class-wide
    parametrize combined with self-loop rarely has a sensible semantic.
    Move those to the method or to the step's ``sweeps:``.
    """
    cls = metafunc.cls
    if cls is not None:
        cls_parametrize = [m for m in marks_of(cls) if m.name == "parametrize"]
        if cls_parametrize:
            raise pytest.UsageError(
                f"{metafunc.definition.nodeid}: ``vectors`` fixture is "
                "incompatible with class-level @pytest.mark.parametrize. "
                "Move the parametrize marker to the method or switch to "
                "a sequence step's ``sweeps:``."
            )

    own = metafunc.definition.own_markers
    consumed: list[pytest.Mark] = []
    remaining: list[pytest.Mark] = []
    for mark in own:
        if mark.name == "parametrize":
            consumed.append(mark)
        else:
            remaining.append(mark)

    if not consumed:
        return []

    own[:] = remaining

    rows: list[dict[str, Any]] = [{}]
    for mark in consumed:
        axis = _parametrize_mark_rows(mark)
        rows = [join_rows(base, row) for base in rows for row in axis]
    return rows


def _parametrize_mark_rows(mark: pytest.Mark) -> list[dict[str, Any]]:
    """Convert a single @pytest.mark.parametrize marker into row dicts.

    Thin wrapper that unpacks the marker's args and delegates to
    :func:`testerkit.pytest_plugin.sweeps.parametrize_call_rows` (the
    canonical row-shape converter). Translates the helper's
    ``ValueError`` into ``pytest.UsageError`` for clean reporting.
    """
    if len(mark.args) < 2:
        return []
    try:
        return parametrize_call_rows(mark.args[0], mark.args[1])
    except ValueError as exc:
        raise pytest.UsageError(str(exc)) from exc


# --- Sequence files: one pytest item per step ---------------------------------

_STEP_POSITION: pytest.StashKey[int] = pytest.StashKey()
_STEP_TEST: pytest.StashKey[str] = pytest.StashKey()
# Names pytest itself supplies to a test; they are not looked up as fixtures.
# The groups a sequence step records inside, outermost first: the sequence's own ``sweeps``
# loop, a call step per row of its sweeps, a called sequence's own loop. Each with the row
# of its sweeps the step runs in (equal rows are still separate iterations).
_STEP_GROUPS: pytest.StashKey[list[_GroupRef]] = pytest.StashKey()
# The name and limit of the run's own sequence, when it has a time limit.
_SEQUENCE_LIMIT: pytest.StashKey[tuple[str, float] | None] = pytest.StashKey()
# The index of each of the step's groups, in order: which iteration of every enclosing group.
_STEP_INSTANCE: pytest.StashKey[tuple[int, ...]] = pytest.StashKey()
# The step names the step ``requires:``, and how many of its groups the level of each shares.
_STEP_REQUIRES: pytest.StashKey[list[str]] = pytest.StashKey()
_STEP_REQ_SCOPES: pytest.StashKey[dict[str, int]] = pytest.StashKey()
# What the sequence does when the step fails or errors after its retries, and its time limit.
_STEP_POLICY: pytest.StashKey[StepPolicy] = pytest.StashKey()
# Why the step is skipped without running: set at collection (narrowed away) or at setup
# (a requirement did not pass).
_SKIP_REASON: pytest.StashKey[str] = pytest.StashKey()
# Why a sequence or profile `skip:` skips the step: it carries pytest's skip mark and runs
# through pytest as skipped.
_CONFIG_SKIP: pytest.StashKey[str] = pytest.StashKey()
# The fixtures a step skipped without running still sets up: the ones that record its row.
_RECORDING_FIXTURES = frozenset({"_run_scope", "_reseat_current_run_scope"})


# The step's name for ``requires:`` and answers: ``<call>/<step>`` inside a call, else its name.
_STEP_KEY: pytest.StashKey[str] = pytest.StashKey()


# What the launched sequence's own ``reserve:`` keeps, as station roles, for the whole run.
_SEQUENCE_RESERVE: pytest.StashKey[tuple[str, ...]] = pytest.StashKey()


def _reserved_roles(
    sequence: Any, role_maps: Sequence[Mapping[str, str]], file: Path
) -> tuple[str, ...]:
    """The station roles a sequence's ``reserve:`` names, taken through the ``roles:`` of the
    calls around it (innermost first); a role no call mentions keeps its name."""
    station_roles = get_registered_instrument_roles()
    found: list[str] = []
    for role in sequence.reserve:
        target = role
        for role_map in role_maps:
            target = role_map.get(target, target)
        if station_roles is not None and target not in station_roles:
            raise ConfigError(
                file=file,
                field="reserve",
                problem=f"`{role}` -> `{target}` is not a role of the station",
                fix=(
                    "name a role of the station under `reserve:`, or map it with `roles:` on "
                    "the call"
                ),
            )
        found.append(target)
    return tuple(dict.fromkeys(found))


class _Group:
    """A container step that sequence steps record inside.

    A ``loop`` is a sequence whose own ``sweeps`` loop its steps (its steps record at the
    top level of the path, Y76); a ``call`` is a call step (its steps record as
    ``<call path>/<step>``). ``stops_on_fail`` / ``stops_on_error`` are the call step's
    ``on_fail`` / ``on_error`` being ``stop``: when the call ends failed (errored), the caller
    stops too. A swept call is weighed row by row, so it stops at its
    first failing row. A ``stop`` inside a call always ends only the call.
    ``sweeps`` is the group's own sweep layers (resolved): each of its iterations is one row
    of their product.
    """

    def __init__(
        self,
        kind: str,
        name: str,
        path: str,
        target: str,
        stops_on_fail: bool = False,
        stops_on_error: bool = False,
        sweeps: SweepLayers | None = None,
        params: dict[str, Any] | None = None,
        section: str | None = None,
    ):
        self.kind = kind
        self.name = name
        self.path = path
        self.target = target
        self.stops_on_fail = stops_on_fail
        self.stops_on_error = stops_on_error
        self.sweeps = sweeps or []
        # The values a call step's ``params:`` pass: the group row's own inputs.
        self.params = params or {}
        # The list of the calling sequence the group sits in (``setup``, ``steps`` or
        # ``cleanup``); None for the run's own loop, which wraps every list.
        self.section = section
        # The reason a ``skip:`` of the call itself gives, once the sequence's choices are known.
        self.skip: str | None = None
        # The station roles the called sequence's ``reserve:`` keeps for each row of the call.
        self.reserve: tuple[str, ...] = ()
        # The time each row of the call has (Y320).
        self.limit: float | None = None


@dataclass
class _GroupRef:
    """One iteration of a group: its index and the row of the group's sweeps."""

    group: _Group
    index: int
    row: dict[str, Any]
    # The row with the marks and ids of its values (:func:`marked_rows`).
    marked: dict[str, Any] = dataclass_field(default_factory=dict)


def _step_key(item: pytest.Item) -> str:
    """The name other steps' ``requires:`` use for this step."""
    return item.stash.get(_STEP_KEY, getattr(item, "originalname", item.name))


# The prompt step a step item asks (a ``prompt:`` step), so it records as a prompt.
_STEP_PROMPT: pytest.StashKey[PromptStep] = pytest.StashKey()
# What kind of step an item is, as its row records it: ``test`` or ``prompt`` (also for an
# item that does not run).
_STEP_KIND: pytest.StashKey[str] = pytest.StashKey()


def _prompt_step_body(_testerkit_context: Any) -> None:
    """The signature every prompt step's body has: TesterKit's context records its answer."""


def _bound_answers(
    planned: _PlannedItem, params: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """A step's params (or *params* of its), each ``{output: name}`` bound to its answer."""
    prefix = planned.key.rpartition("/")[0]
    prefix = f"{prefix}/" if prefix else ""
    return {
        name: AnswerRef(prefix + value["output"], planned.instance)
        if is_output_ref(value)
        else value
        for name, value in (planned.params if params is None else params).items()
    }


def _prompt_step_callable(planned: _PlannedItem, values: Mapping[str, Any]) -> Callable[..., None]:
    """The body of a prompt step at one vector: ask, then record and judge the answer.

    The message's ``{name}`` placeholders fill from the step's params and sweep values; the
    filled message is what the operator sees and what the prompt event records. A stop or a
    timeout raises ``PromptStoppedError``, which terminates the run. A ``{param: name}`` auto
    answer reads the sequence's params, the step's and its vector's, and is resolved only when
    the auto-answers switch is on.
    """
    step, key, instance = planned.step, planned.key, planned.instance
    config = step.prompt.model_copy(update={"message": step.prompt.message.format(**values)})

    def prompt_step(_testerkit_context: Any) -> None:
        auto_answer = NO_AUTO_ANSWER
        if planned.auto_answer is not NO_AUTO_ANSWER and auto_answers_active():
            auto_answer = resolve_auto_answer(planned.auto_answer, {**planned.defaults, **values})
        answer = ask_prompt(config, auto_answer)
        # Kept for a later step's ``{output: <this step>}`` before it is judged.
        store_answer(key, instance, answer)
        record_answer(step.name, config, answer, output=True, level=step.level)

    return prompt_step


class SequenceStepItem(pytest.Function):
    """One step of a sequence file, collected as its own item named after the step.

    Two steps that run the same test are two items, so they record as two steps.

    A step whose test sits in a file hangs under that file's module (or class) node, the one
    pytest collected, so the module's, the class's and its folders' fixtures reach it. Between
    the two sits a :class:`_StepNode`, which makes the node id ``sequences/x.yaml::step``.
    """

    def __init__(
        self,
        *,
        step_name: str,
        headline: str,
        home: pytest.Collector | None = None,
        rebuild: Callable[[], Callable[..., Any]] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        # Makes the step's callable again, for a rerun of a method of a class.
        self._rebuild = rebuild
        # The step's name without its vector, for TesterKit's own readers. pytest is not
        # handed it: pytest 9.2 builds the node id from it and would leave the vector out.
        self.originalname = step_name
        #: The module or class node of the step's test; ``None`` for a step with no test file.
        self.home = home
        self.headline = headline

    @property
    def instance(self) -> object | None:
        """The object the step's method is bound to; ``None`` for a function.

        pytest-rerunfailures drops it before a rerun, so that each attempt has a new one.
        pytest would make it from the item's parent, which is the step's node here and not the
        class, so the step makes its callable again.
        """
        if not hasattr(self, "_instance"):
            self._obj = self._getobj()
        return self._instance

    def _getobj(self) -> Callable[..., Any]:
        if self._rebuild is None:
            return super()._getobj()
        func = self._rebuild()
        self._instance = getattr(func, "__self__", None)
        return func

    @property
    def id(self) -> Any:
        """pytest 9.2's structured node id, read from the node id string as pytest reads one
        from its cache: a vector's ``[...]`` is the id's parameters. Without this ``--lf``
        does not find a failed vector. Older pytest compares the strings and never reads it."""
        return type(super().id).parse(self.nodeid)

    def reportinfo(self) -> tuple[os.PathLike[str] | str, int | None, str]:
        """The test's file and line, under the step's own name (the failure headline)."""
        path, line, _ = super().reportinfo()
        return path, line, self.headline

    def step_clock(self) -> AbstractContextManager[None]:
        """The clock of one attempt of the step's body (its ``timeout_seconds``)."""
        policy = self.stash.get(_STEP_POLICY, None)
        limit = policy.timeout_seconds if policy is not None else None
        signals = self.session.stash.get(STOP_SIGNALS_KEY, None)
        # A timeout interrupts the test once, so a later Ctrl-C does not interrupt it again.
        return step_timeout(
            limit, _step_key(self), on_fire=signals.note_interrupted if signals else None
        )

    def clock_around_the_call(self) -> AbstractContextManager[None]:
        return self.step_clock()

    def set_up_clock(self) -> AbstractContextManager[None]:
        """What interrupts a ``TestCase``'s ``setUp``: a sequence's limit, not the step's own."""
        signals = self.session.stash.get(STOP_SIGNALS_KEY, None)
        return step_timeout(
            None, _step_key(self), on_fire=signals.note_interrupted if signals else None
        )

    def runtest(self) -> None:
        """Skip, with the reason, a step that was decided not to run; otherwise run the test."""
        reason = self.stash.get(_SKIP_REASON, None)
        if reason is not None:
            pytest.skip(reason)
        try:
            # The clock covers this attempt of the step's body: not the fixtures around it.
            with self.clock_around_the_call():
                super().runtest()
        finally:
            stop_step_timeout()


# The item class of the steps that name a ``TestCase`` method, made once per session.
_CASE_STEP_ITEM: pytest.StashKey[type[SequenceStepItem]] = pytest.StashKey()


def _case_step_item(home: pytest.Collector) -> type[SequenceStepItem]:
    """:class:`SequenceStepItem` that is also pytest's item of a ``TestCase`` method."""
    stash = home.config.stash
    if _CASE_STEP_ITEM not in stash:
        stash[_CASE_STEP_ITEM] = type(
            "SequenceCaseStepItem", (CaseStep, SequenceStepItem, case_item_class(home)), {}
        )
    return stash[_CASE_STEP_ITEM]


class StepPolicy(NamedTuple):
    """What a step does when it fails or errors, and its time limit."""

    on_fail: str = "continue"
    on_error: str = "stop"
    timeout_seconds: float | None = None


def _policy_of(levels: tuple[StepLevel, ...], step: Any, profile: Any, sequence: Any) -> StepPolicy:
    """A step's ``on_fail`` and ``on_error``, in the order of
    :func:`~testerkit.execution.sequence.cascade`, and its own ``timeout_seconds``. A cleanup step
    never stops anything, whatever the sequence, the run or the profile say; only a test or an
    action step has a time limit."""
    on_fail = cascade("on_fail", step, profile, sequence, "continue")
    on_error = cascade("on_error", step, profile, sequence, "stop")
    if levels[-1].section == "cleanup":
        on_fail = on_error = "continue"
    # A step's time limit is its own (a profile's entry is laid over it); a sequence's limits
    # the sequence, not its steps (Y320).
    timeout = step.timeout_seconds if isinstance(step, CODE_STEPS) else None
    return StepPolicy(on_fail, on_error, timeout)


def _item_name(step_name: str, ident: dict[str, Any], ids: Mapping[str, str] = {}) -> str:
    """``step[k=v-k=v]`` for a step at some vector, the bare step name for one with none. A
    value with an id is written as its id."""
    if not ident:
        return step_name
    return f"{step_name}[{'-'.join(ids.get(k) or f'{k}={v}' for k, v in ident.items())}]"


def _outer_marked(planned: _PlannedItem) -> dict[str, Any]:
    """The values of the groups around a step, with their marks and ids."""
    return functools.reduce(join_rows, (ref.marked for ref in planned.groups), {})


def _not_selected_step(reason: str) -> Callable[[], None]:
    """The body of a step the run narrowed away: it records as SKIPPED with *reason*."""

    def step() -> None:
        pytest.skip(reason)

    return step


class _StepNode(pytest.File):
    """The parent of one step item, placed under the module or class node of the step's test.

    It is a file node for the sequence file, so the item's node id is
    ``sequences/x.yaml::step`` while the item sits under its test's module, class and folders,
    whose fixtures pytest matches to it. Its name is empty, so ``-k`` matches a step by its
    own name only.
    """

    item: pytest.Item | None = None

    def collect(self) -> list[pytest.Item]:
        return [] if self.item is None else [self.item]


# The attribute of a :class:`_RoleFixtures` class that stands for its step.
_STEP_ATTRIBUTE = "testerkit_step"


class _RoleFixtures(pytest.Class):
    """One step's re-pointed role fixtures, as a class node above its step node.

    Used with pytest before 9.1, which has no ``pytest.register_fixture``: a fixture defined
    in a class overrides the fixture of the same name for the tests under that class. The
    node is named after the step's item, so ``-k`` matches nothing more than the step does.
    """

    # Builds the step node (with its item) under this node, once pytest has collected the
    # class and so registered its fixtures.
    build: Callable[[pytest.Collector], _StepNode]


# Since pytest 9.1: ``pytest.register_fixture``, which registers a fixture for the tests
# under one node.
_REGISTER_FIXTURE: Callable[..., None] | None = getattr(pytest, "register_fixture", None)

# The files (and their classes) the selected sequence's steps name, the module and class
# nodes pytest collected for them, and the node ids of those whose collection failed.
_STEP_FILES: pytest.StashKey[dict[Path, set[str]]] = pytest.StashKey()
_STEP_HOMES: pytest.StashKey[dict[Any, pytest.Collector]] = pytest.StashKey()
_STEP_HOME_ERRORS: pytest.StashKey[set[str]] = pytest.StashKey()
# The name a folder or module node had before it was emptied.
_REAL_NAME: pytest.StashKey[str] = pytest.StashKey()


def _sequence_test_refs(sequence_path: Path) -> list[str]:
    """Every ``test:`` reference of the sequence and of the sequences it calls, in step order.

    Empty when a file does not load: collecting the sequence file reports that error.
    """
    refs: list[str] = []
    seen: set[Path] = set()

    def walk(path: Path) -> None:
        if path in seen:
            return
        seen.add(path)
        sequence = load_strict(load_sequence, path)
        for step in sequence.all_steps:
            if isinstance(step, SequenceStepConfig):
                walk(load_called(step, path)[1])
            elif not isinstance(step, PromptStep):
                refs.append(step.test)

    try:
        walk(sequence_path)
    except Exception:  # noqa: BLE001 - the sequence file's own collection raises it again
        return []
    return refs


def _sequence_step_files(config: pytest.Config, sequence_path: Path) -> dict[Path, set[str]]:
    """The test files the sequence's steps name, in first-use order, each with the classes
    whose methods are steps."""
    files: dict[Path, set[str]] = {}
    for ref in _sequence_test_refs(sequence_path):
        target, _, rest = ref.partition("::")
        try:
            file = step_file(target, run_folder(config))
        except (LookupError, ImportError, ValueError):
            continue  # the step's own resolution reports it
        classes = files.setdefault(file, set())
        names = rest.split("::") if rest else []
        if len(names) == 2:
            classes.add(names[0])
    return files


def _empty_name(node: pytest.Collector) -> None:
    """Take a folder or module node's name away, so ``-k`` does not match a step by it."""
    node.stash.setdefault(_REAL_NAME, node.name)
    node.name = ""


def _step_home(
    config: pytest.Config, file: Path, class_name: str | None = None
) -> pytest.Collector:
    """The module node pytest collected for *file*, or the node of its class *class_name*."""
    homes = config.stash[_STEP_HOMES]
    home = homes.get(file if class_name is None else (file, class_name))
    if home is None and class_name is not None and file in homes:
        raise LookupError(f"{file.name} has no class {class_name!r}")
    if home is None:
        raise LookupError(f"pytest did not collect {file} (is it a .py file, and not ignored?)")
    if _NODE_MARKS not in home.stash:
        # Reading the object imports the module, which puts its markers on the node.
        home.obj  # type: ignore[attr-defined]  # noqa: B018
        _hoist_testerkit_marks(home)
    return home


def _resolve_step_test(
    config: pytest.Config, ref: str, *, action: bool = False
) -> tuple[Callable[..., Any], Path, pytest.Collector]:
    """Resolve ``path/to/file.py::name``, ``path/to/file.py::Class::method`` or the dotted form.

    Returns the function, its file and the node its step items hang under: the file's module
    node, or the class's node for a method, as pytest collected them. A method comes back
    bound to a throwaway instance so its signature is the one pytest sees (each step item
    gets an instance of its own).
    """
    target, _, rest = ref.partition("::")
    names = rest.split("::") if rest else []
    file = step_file(target, run_folder(config))
    home = _step_home(config, file)
    owner: Any = home.obj  # type: ignore[attr-defined]
    if len(names) == 2:
        if not isinstance(getattr(owner, names[0], None), type):
            raise LookupError(f"{target} has no class {names[0]!r}")
        home = _step_home(config, file, names[0])
        owner = home.obj()  # type: ignore[attr-defined]
        names = names[1:]
    if len(names) != 1:
        raise LookupError(f"{target} has no test named {rest!r}")
    func = getattr(owner, names[0], None)
    if not action:
        refuse_class(ref, func)
    if not callable(func):
        raise LookupError(f"{target} has no function {rest!r}")
    return func, file, home


def _step_selected_by_paths(
    config: pytest.Config, given: list[str], module_file: Path, func_name: str
) -> bool:
    """True when a test path (``file``, directory, ``file::Class`` or ``file::name``) names the
    step's test. *func_name* is the step's ``Class::method`` or function name."""
    for arg in given:
        file_part, _, name = arg.partition("::")
        base = (Path(config.invocation_params.dir) / file_part).resolve()
        if (module_file == base or base in module_file.parents) and (
            name in ("", func_name) or func_name.startswith(f"{name}::")
        ):
            return True
    return False


# The names of the step items a step id picked, when it picked single vectors (Y220).
_PICKED_ITEMS: pytest.StashKey[set[str]] = pytest.StashKey()


# Why the command line's selection cannot be run; the run ends with it as a usage error.
_SELECTION_ERROR: pytest.StashKey[str] = pytest.StashKey()


def _item_names(plan: list[_PlannedItem]) -> list[list[str]]:
    """The names of the items each planned step makes, one per vector. Vectors with equal
    values (``repeat``, ``[5, 5]``) get a counter, as pytest does."""
    bases = []
    for p in plan:
        outer = _outer_marked(p)
        rows = [{}] if p.walks_vectors else p.marked
        bases.append(
            [
                _item_name(
                    p.key, {**p.outer, **plain_row(row)}, join_rows(outer, row).get("_ids", {})
                )
                for row in rows
            ]
        )
    copies = Counter(base for names in bases for base in names)
    seen: Counter[str] = Counter()

    def numbered(base: str) -> str:
        if copies[base] == 1:
            return base
        seen[base] += 1
        return f"{base[:-1]}-{seen[base] - 1}]"

    return [[numbered(base) for base in names] for names in bases]


# The test paths given that no step of the sequence runs.
_UNUSED_PATHS: pytest.StashKey[list[str]] = pytest.StashKey()


def _without_the_sequence(config: pytest.Config) -> str:
    """How to run a test the sequence does not use (Y219)."""
    return (
        "--no-sequence"
        if phase_rules(config).requirement("require_all_steps") is None
        else "--test-phase development: this run's phase does not allow steps left out"
    )


def _named_steps(
    config: pytest.Config,
    sequence_file: Path,
    plan: list[_PlannedItem],
    item_names: list[list[str]],
) -> tuple[set[str], set[str] | None]:
    """The keys of the steps the command line's test paths and step ids name, and the item
    names to keep when a step id names a single vector (``None``: every vector runs).

    A test path names every step that runs a test in it; a step id
    (``sequences/buck.yaml::rail[vin=3.3]``) names one step, call or vector, and a sequence
    file alone names every step (Y220).

    Raises:
        ConfigError: a step id names no step; or the run follows ``default_sequence`` and
            nothing given names a step of it (Y219).
    """
    given = command_line_test_paths(config)
    if not given:
        return {p.key for p in plan}, None
    step_ids = {arg: step for arg, _, step in step_ids_given(config)}
    choice = select_sequence(config)
    by_default = choice is not None and choice[1] == "default_sequence"
    named: set[str] = set()
    items: set[str] = set()
    one_vector = False
    for arg in given:
        step = step_ids.get(arg)
        if step is None:
            hits = [
                p
                for p in plan
                if not isinstance(p.step, PromptStep)
                and _step_selected_by_paths(
                    config, [arg], p.module_file, p.step.test.partition("::")[2]
                )
            ]
        else:
            hits = [p for p in plan if step in ("", p.key) or step in _call_paths(p)]
        if hits:
            keys = {p.key for p in hits}
            items.update(
                name
                for p, names in zip(plan, item_names, strict=True)
                if p.key in keys
                for name in names
            )
        elif step is not None:
            hits = [p for p, names in zip(plan, item_names, strict=True) if step in names]
            if not hits:
                close = did_you_mean(step, sorted({p.key for p in plan}))
                raise ConfigError(
                    file=sequence_file,
                    field="test path",
                    problem=f"sequence {sequence_file.stem!r} has no step {step!r}",
                    fix=f"did you mean {close!r}?" if close else "name a step as pytest prints it",
                )
            items.add(step)
            one_vector = True
        named.update(p.key for p in hits)
        if not hits:
            config.stash.setdefault(_UNUSED_PATHS, []).append(arg)
    if not named and by_default:
        raise ConfigError(
            field="test path",
            problem=(
                f"{', '.join(given)} names no step of sequence {sequence_file.stem!r}, "
                "which this run follows (default_sequence)"
            ),
            fix="add a step for the test, or run it without the sequence "
            f"({_without_the_sequence(config)})",
        )
    return named, items if one_vector else None


def _marker_params(
    collector: pytest.Module | pytest.Class, func: Callable[..., Any]
) -> dict[str, Any]:
    """The values the ``testerkit_params`` markers give a bare test's arguments: its module's,
    then its classes', then its own, which wins per name."""
    params: dict[str, Any] = {}
    inherited = [m for node in collector.listchain() for m in node.own_markers]
    for mark in [*inherited, *marks_of(func)]:
        if mark.name == "testerkit_params":
            params.update(mark.kwargs)
    return params


# The TesterKit markers a module or class carries: hoisted off its node and onto each step
# item, so a step that states a field replaces them whole like the function's own.
_NODE_MARKS: pytest.StashKey[list[pytest.Mark]] = pytest.StashKey()
_HOISTED_MARKS = (*TESTERKIT_MARKER_NAMES, "testerkit_params")


def _params_not_swept(
    collector: pytest.Module | pytest.Class,
    name: str,
    func: Callable[..., Any],
    params: dict[str, Any],
) -> dict[str, Any]:
    """The test's own ``testerkit_params`` that no sweep takes (:func:`resolve_names`)."""
    marks = [*(m for node in collector.listchain() for m in node.own_markers), *marks_of(func)]
    parametrize = [
        SweepEntry(root={n: [] for n in _argnames(m)}) for m in marks if m.name == "parametrize"
    ]
    sweeps = entries_from_marks(m for m in marks if m.name == "testerkit_sweeps")
    cls_name = class_path(node.obj for node in class_nodes(collector)) or None
    node_id = f"{collector.nodeid}::{name}"
    entry = discovered_entry(get_active_profile(), cls_name, name, node_id)
    code = NameLevel(params, sweeps or None)
    profile = NameLevel({}, entry.sweeps or None)
    # A value the code's own sweep takes stays gone when a profile clears that sweep: whether
    # it should come back is not ruled, and such a test is an error either way.
    lost = resolve_names([code], parametrize).lost | resolve_names([code, profile]).lost
    return {key: value for key, value in params.items() if key not in lost}


def _hoist_testerkit_marks(node: pytest.Collector) -> None:
    """Take *node*'s TesterKit markers off it (its other markers keep driving ``-m``)."""
    node.stash[_NODE_MARKS] = [m for m in node.own_markers if m.name in _HOISTED_MARKS]
    node.own_markers[:] = [m for m in node.own_markers if m.name not in _HOISTED_MARKS]


def _inherited_marks(home: pytest.Collector) -> list[pytest.Mark]:
    """The TesterKit markers of the module and class a step's test sits in, outermost first."""
    return [m for node in home.listchain() for m in node.stash.get(_NODE_MARKS, [])]


def _code_marks(func: Callable[..., Any], home: pytest.Collector) -> list[pytest.Mark]:
    """Every marker a step's test carries in code: module, class, then the function's own."""
    return [*_inherited_marks(home), *marks_of(func)]


def _with_signature(
    wrapper: Callable[..., Any], signature: inspect.Signature, **attributes: Any
) -> Callable[..., Any]:
    """*wrapper* presenting *signature* to pytest (which reads it to find fixtures)."""
    attributes["__signature__"] = signature
    for name, value in attributes.items():
        setattr(wrapper, name, value)
    return wrapper


def _with_params_applied(func: Callable[..., Any], params: dict[str, Any]) -> Callable[..., Any]:
    """Wrap *func* so *params* are supplied and no longer appear in its signature."""
    if not params:
        return func
    signature = inspect.signature(func)
    remaining = [p for name, p in signature.parameters.items() if name not in params]

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        # An ``{output:}`` param is the answer of a prompt step that has run by now.
        return func(*args, **kwargs, **resolve_answers(params))

    return _with_signature(wrapper, signature.replace(parameters=remaining))


def _role_filler(target: str) -> Callable[..., Any]:
    """A fixture function that hands back the instrument filling station role *target*."""

    def fill(request: pytest.FixtureRequest) -> Any:
        return RunRoles(request.config).get(target)

    return fill


def _role_method(target: str) -> Callable[..., Any]:
    """:func:`_role_filler` as a method, for a fixture defined in a class."""

    def fill(self: object, request: pytest.FixtureRequest) -> Any:
        return RunRoles(request.config).get(target)

    return fill


def _repointed_roles(
    item: pytest.Function, planned: _PlannedItem, file: Path
) -> list[tuple[str, str]]:
    """The roles to re-point for the step of *item* alone: ``(role, target)`` pairs.

    The role fixtures are session-scoped; the step gets a function-scoped replacement for each
    re-pointed role, so the test and every fixture of the step that requests the role see the
    target's instrument. A session-scoped fixture of the step that requests the role cannot
    follow, so it is a load error.
    """
    repointed: list[tuple[str, str]] = []
    for test_role, target in planned.roles.items():
        field = f"{planned.step.where}.roles.{test_role}"
        wanted = test_role in item.fixturenames
        if not wanted and not _test_uses_role(planned.func, planned.arguments, test_role):
            if test_role not in planned.step.roles:
                continue  # a call's mapping that this step has no use for
            raise ConfigError(
                file=file,
                field=field,
                problem=f"`{planned.step.test}` does not request the role `{test_role}`",
                fix=(
                    "name a role the test, or a fixture it uses, takes as an argument, "
                    "or that it passes to `instrument(...)`"
                ),
            )
        if wanted:
            requesters = wider_requesters(item, test_role)
            if requesters:
                raise ConfigError(
                    file=file,
                    field=field,
                    problem=(
                        f"the session-scoped fixture `{requesters[0]}` requests "
                        f"`{test_role}`, which this step re-points"
                    ),
                    fix=(
                        f"make `{requesters[0]}` function-scoped, or do not re-point `{test_role}`"
                    ),
                )
            repointed.append((test_role, target))
    return repointed


def _step_callable(
    home: pytest.Collector,
    func: Callable[..., Any],
    params: dict[str, Any],
    under_class: bool = False,
    method: str | None = None,
) -> Callable[..., Any]:
    """The callable of one step item: *func* with its params applied.

    A class method gets an instance of its own per item (as pytest gives each test one) and
    keeps a leading ``self`` in its signature, which pytest strips for a method. A function
    whose item sits under a class node (*under_class*) gets the leading ``self`` too.
    """
    instance = None
    case = case_of(home)
    if case is not None:
        return _case_callable(case, method or func.__name__, params)
    if isinstance(home, pytest.Class):
        instance = home.obj()
        func = getattr(instance, func.__name__)
    elif not under_class:
        return _with_params_applied(func, params)
    applied = _with_params_applied(func, params)
    signature = inspect.signature(applied)
    self_parameter = inspect.Parameter("self", inspect.Parameter.POSITIONAL_OR_KEYWORD)

    @functools.wraps(applied)
    def step(*args: Any, **kwargs: Any) -> Any:
        return applied(*args, **kwargs)

    attributes = {} if instance is None else {"__self__": instance}
    return _with_signature(
        step,
        signature.replace(parameters=[self_parameter, *signature.parameters.values()]),
        **attributes,
    )


def _case_callable(
    case: type[unittest.TestCase], method: str, params: dict[str, Any]
) -> Callable[..., Any]:
    """:func:`_step_callable` for a ``TestCase`` method: bound to an instance of its own, which
    ``unittest`` then runs. It takes no fixtures, so it needs no ``self`` in its signature."""
    instance = case(method)
    func = getattr(instance, method)
    applied = _with_params_applied(func, params)
    if applied is func:
        return func
    if inspect.iscoroutinefunction(func):
        # ``unittest`` awaits only what is a coroutine function itself.
        call = applied

        @functools.wraps(call)
        async def awaited(*args: Any, **kwargs: Any) -> Any:
            return await call(*args, **kwargs)

        applied = awaited

    applied.__self__ = instance  # type: ignore[attr-defined]
    return applied


def _test_uses_role(
    func: Callable[..., Any], arguments: Mapping[str, inspect.Parameter], name: str
) -> bool:
    """True when the test takes *name* as an argument or names it as a string in its body.

    A heuristic: any string constant equal to the name counts (a docstring too), and a test
    whose source cannot be read is given the benefit of the doubt.
    """
    if name in arguments:
        return True
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(func)))
    except (OSError, TypeError, SyntaxError):
        return True
    return any(isinstance(n, ast.Constant) and n.value == name for n in ast.walk(tree))


@pytest.hookimpl(wrapper=True)
def pytest_fixture_setup(fixturedef: Any, request: pytest.FixtureRequest) -> Any:
    """No readings while a fixture is set up, also one first asked for in the test body
    (``request.getfixturevalue``). A time limit leaves a block of pytest's ``subtests`` too
    (see :func:`through_subtest`)."""
    with in_fixtures(), restartable(fixturedef, request):
        value = yield
    if fixturedef.argname == "subtests" and isinstance(value, getattr(pytest, "Subtests", ())):
        block = value.test
        value.test = lambda *args, **params: through_subtest(block(*args, **params))
    return value


@pytest.hookimpl(tryfirst=True)
def pytest_enter_pdb() -> None:
    """A test that stopped at ``breakpoint()`` has no time limit from there on."""
    drop_step_timeout()


def pytest_pycollect_makeitem(
    collector: pytest.Module | pytest.Class, name: str, obj: object
) -> Any:
    """Apply ``@pytest.mark.testerkit_params(...)`` to a collected test function.

    In a sequence run the files pytest collects are the files of the steps' tests: nothing in
    them is a test of its own, and a class whose methods are steps is collected as a class,
    so pytest registers its fixtures and setup methods.
    """
    if isinstance(collector, _RoleFixtures):
        return [collector.build(collector)] if name == _STEP_ATTRIBUTE else []
    classes = _step_file_classes(collector)
    if classes is not None:
        if isinstance(collector, pytest.Module) and name in classes and isinstance(obj, type):
            if issubclass(obj, unittest.TestCase):
                return None  # pytest's own ``unittest`` support makes the class node
            return pytest.Class.from_parent(collector, name=name)
        return []
    # What this node's own pass applied is collected as it is.
    if not callable(obj) or getattr(obj, "testerkit_params_applied_at", None) == collector.nodeid:
        return None
    # A test inherited from a class that was collected first comes here wrapped with that
    # class's values: this class's start from the function itself.
    original = getattr(obj, "testerkit_params_original", obj)
    params = _marker_params(collector, original)
    kept: dict[str, Any] = {}
    if params and collector.istestfunction(original, name):
        arguments = inspect.signature(original).parameters
        unknown = [n for n in params if n not in arguments]
        if unknown:
            raise pytest.UsageError(
                str(
                    ConfigError(
                        field=f"{name}.testerkit_params",
                        problem=f"`{name}` has no argument `{unknown[0]}`",
                        fix=f"use one of its arguments: {', '.join(arguments) or 'none'}",
                    )
                )
            )
        kept = _params_not_swept(collector, name, original, params)
    if kept:
        applied = _with_params_applied(original, kept)
        applied.testerkit_params_applied_at = collector.nodeid  # type: ignore[attr-defined]
        applied.testerkit_params_original = original  # type: ignore[attr-defined]
        # Recorded as the test's inputs (:func:`item_conditions`).
        applied.testerkit_marker_params = kept  # type: ignore[attr-defined]
    elif original is not obj:
        applied = original
    else:
        return None
    setattr(collector.obj, name, applied)
    # pytest reads the arguments to look up as fixtures from the callable it is handed.
    return collector.ihook.pytest_pycollect_makeitem(collector=collector, name=name, obj=applied)


class SequenceFile(pytest.File):
    """A ``sequences/<id>.yaml`` file collected as one item per step, in file order."""

    # The names of the nodes from the session down to this file, joined: what pytest shows
    # before the name of a step that has no test file.
    headline_prefix: str = ""
    # By step path, the names the profile's values take out of a step's sweeps.
    replaced_by_profile: dict[str, set[str]]
    # The run's profile over the sequence, ``None`` without one.
    _layer: Layer | None = None

    def _blaming(self, within: str = "") -> AbstractContextManager[None]:
        return nullcontext() if self._layer is None else self._layer.blaming(within)

    @functools.cached_property
    def _run_parts(self) -> list[PartDefinition]:
        """The run's part, for the condition names of its bands; empty with no part."""
        choice = select_part(self.config)
        return [load_part(choice[0])] if choice else []

    def collect(self) -> Iterator[pytest.Item | pytest.Collector]:
        config = self.config
        failed = config.stash.get(_STEP_HOME_ERRORS, set())
        if any(home.nodeid in failed for home in config.stash.get(_STEP_HOMES, {}).values()):
            return  # pytest reported the test file that did not import; no step can be made
        plan: list[_PlannedItem] = []
        self.replaced_by_profile = {}
        try:
            sequence = load_strict(load_sequence, self.path)
            profile = get_active_profile()
            profile_name = get_active_profile_name() or ""
            check_calls(sequence, self.path)
            layer = None
            if profile is not None:
                layer = self._layer = Layer(profile, profile_name)
                with layer.blaming():
                    check_profile_steps(profile_name, profile, sequence, self.path, load_called)
                    sequence, self.replaced_by_profile = layer.top(sequence)
            profile_roles = [dict(profile.roles)] if profile is not None and profile.roles else []
            # What the sequence and the profile say about each step's skip (Y218 (60)).
            skip_by_path = skip_choices(profile_name, profile, sequence, self.path, load_called)
            self._skip_by_path = skip_by_path
            with self._blaming():
                check_declared_roles(
                    sequence,
                    get_registered_instrument_roles(),
                    resolve_station_id(config) or "",
                    self.path,
                    profile_name,
                    profile.roles if profile is not None else None,
                )
                check_declared_params(sequence, self.path)
                check_requires(sequence, self.path)
            written = sequence
            # What misses a value is left out of the plan, and stops the run only if a step
            # that needs it is going to run (`_check_step_values`).
            sequence, unset, around = without_unset_loop(
                sequence, unset_params(sequence, self.path)
            )
            # A param the sequence itself loops never held for the whole run: each pass records it.
            looped = {name for entry in sequence_loop(sequence, self.path) for name in entry.root}
            config.stash[_SEQUENCE_RESERVE] = _reserved_roles(sequence, profile_roles, self.path)
            limit = cascade("timeout_seconds", None, profile, sequence)
            config.stash[_SEQUENCE_LIMIT] = None if limit is None else (self.path.stem, limit)
            config.stash[SEQUENCE_PARAMS_KEY] = {
                name: value for name, value in sequence.params.items() if name not in looped
            }
            tests: list[tuple[Any, Callable[..., Any], Path, pytest.Collector]] = []
            callees: dict[str, _Callee] = {}
            for step in sequence.all_steps:
                if isinstance(step, SequenceStepConfig):
                    callees[step.name] = self._load_callee(step, self.path, "")
                    tests.append((step, _prompt_step_body, self.path, self))
                elif isinstance(step, PromptStep):
                    tests.append((step, _prompt_step_body, self.path, self))
                else:
                    tests.append((step, *self._resolve_test(step, "")))
            # The sequence's own sweeps loop the whole sequence, outermost: one pass per row.
            passes = marked_rows(sequence_loop(sequence, self.path))
            loop = (
                _Group(
                    "loop",
                    self.path.stem,
                    self.path.stem,
                    self.nodeid,
                    sweeps=sweep_definitions(sequence.sweeps, sequence.params),
                )
                if sequence.sweeps
                else None
            )
            for pass_index, marked in enumerate(passes):
                pass_row = plain_row(marked)
                groups = []
                if loop is not None:
                    groups.append(_GroupRef(loop, pass_index, pass_row, marked))
                for step, func, module_file, home in tests:
                    levels = (
                        StepLevel(
                            "",
                            tuple(ref.index for ref in groups),
                            sequence.section_of(step.name),
                            step.name,
                        ),
                    )
                    if isinstance(step, SequenceStepConfig):
                        plan.extend(
                            self._plan_call(
                                sequence,
                                step,
                                callees[step.name],
                                pass_row,
                                groups,
                                "",
                                [],
                                profile_roles,
                                levels=levels,
                                caller_file=self.path,
                                unset=unset,
                                around=around,
                            )
                        )
                        continue
                    with self._blaming():
                        if isinstance(step, PromptStep):
                            planned = self._plan_prompt(
                                sequence, step, func, module_file, home, pass_row, unset
                            )
                        else:
                            planned = self._plan(
                                sequence,
                                step,
                                func,
                                module_file,
                                home,
                                pass_row,
                                profile_roles,
                                unset=unset,
                            )
                            planned.file = self.path
                        planned.unset = [*around, *planned.unset]
                    _place(
                        planned,
                        groups,
                        step.name,
                        [(name, len(groups)) for name in step_requires(step)],
                        _policy_of(levels, step, profile, sequence),
                    )
                    planned.levels = levels
                    plan.append(planned)
            for planned in plan:
                if not isinstance(planned.step, PromptStep):
                    try:
                        with self._blaming(planned.key[: planned.key.rfind("/") + 1]):
                            self._check_arguments(planned)
                    except ConfigError as exc:
                        planned.unfilled = [str(exc)]
                if isinstance(planned.step, ActionStep) and "verify" in planned.arguments:
                    warn_action_once(
                        self.config,
                        planned.key,
                        action_judges_text(planned.key, takes_verify=True),
                    )
            check_auto_answer_names(
                written,
                self.path,
                {
                    name
                    for p in plan
                    if p.effective is not None
                    for name in p.effective.entry.prompts
                },
            )
        except ConfigError as exc:
            raise pytest.UsageError(str(exc)) from exc
        for name in unused_params(written):
            warn(
                f"{self.path}: {unused_param_text(name)}",
                ConfigWarning,
                stacklevel=1,
            )

        item_names = _item_names(plan)
        try:
            named, picked = _named_steps(config, self.path, plan, item_names)
        except ConfigError as exc:
            config.stash[_SELECTION_ERROR] = str(exc)
            return
        if picked is not None:
            config.stash[_PICKED_ITEMS] = picked
        not_selected = f"not selected (narrowed by {sequence_narrowing(config) or 'deselection'})"
        position = 0
        # The named steps (a step inside a call too), and everything those require (the
        # call's own requirements included), run; the rest are skipped.
        graph = {s.name: step_requires(s) for s in sequence.all_steps}
        graph.update({p.key: p.requires for p in plan})
        runs = named | required_steps(graph, named)
        # A call's steps run when the call does, and a call that a step requires runs whole.
        runs |= {p.key for p in plan if any(path in runs for path in _call_paths(p))}
        # A step the sequence or the profile skips (or one inside a call they skip) does not
        # run, and a step that requires one is skipped by its requirement (Y218 (76)). A stated
        # `skip: false` un-skips a step.
        skipping = {path: choice for path, choice in skip_by_path.items() if choice.skips}
        skips = {p.key: skipping[p.key] for p in plan if p.key in skipping}
        unskipped = {path for path, choice in skip_by_path.items() if not choice.skips}
        runs -= set(skips)
        # Running one step runs the setup and cleanup steps of the sequences around it.
        runs = {
            plan[i].key
            for i in with_support(
                [i for i, p in enumerate(plan) if p.key in runs],
                [p.levels for p in plan],
                [i for i, p in enumerate(plan) if p.key in skips],
            )
        }
        # A call a `skip:` of its own skips records that reason on its row.
        for planned in plan:
            for ref in planned.groups:
                if ref.group.kind == "call" and ref.group.path in skipping:
                    ref.group.skip = skipping[ref.group.path].text
        for planned, names in zip(plan, item_names, strict=True):
            step, func = planned.step, planned.func
            selected = planned.key in runs
            config_skip = skips.get(planned.key)
            # A step that takes `vectors` walks its rows itself: one item for all of them.
            if planned.walks_vectors:
                planned.home.stash.setdefault(VECTORS_MATRIX_KEY, {})[step.name] = [
                    Vector(**row, _index=i) for i, row in enumerate(planned.marked)
                ]
                item_rows: list[dict[str, Any]] = [{}]
                item_marked: list[dict[str, Any]] = [{}]
            else:
                item_rows, item_marked = planned.rows, planned.marked
            outer_marked = _outer_marked(planned)
            for row, marked, name in zip(item_rows, item_marked, names, strict=True):
                stamp = functools.partial(
                    _stamp_step_item,
                    marks=join_rows(outer_marked, marked).get("_marks", ()),
                    position=position,
                    test=step.prompt.message if isinstance(step, PromptStep) else step.test,
                    outer=planned.outer,
                    vector=row,
                    yaml={*planned.step.params, *swept_names(planned.step.sweeps)},
                    groups=planned.groups,
                    requires=planned.requires,
                    req_scopes=planned.req_scopes,
                    policy=planned.policy,
                    skip_reason=None if selected or config_skip is not None else not_selected,
                    key=planned.key,
                    kind=(
                        "prompt"
                        if isinstance(step, PromptStep)
                        else "action"
                        if isinstance(step, ActionStep)
                        else "test"
                    ),
                    sweeps=planned.layers,
                    levels=planned.levels,
                )
                position += 1
                headline = f"{self.headline_prefix}.{name}"
                if selected and isinstance(step, PromptStep):
                    item = SequenceStepItem.from_parent(
                        self,
                        name=name,
                        step_name=step.name,
                        headline=headline,
                        callobj=_prompt_step_callable(planned, {**planned.params, **row}),
                    )
                    item.stash[STEP_PARAMS] = planned.params
                    item.stash[STEP_ROLES_KEY] = {}
                    item.stash[STEP_ROLE_ARGS_KEY] = []
                    item.stash[_STEP_PROMPT] = step
                    item.stash[_NO_VALUE] = (planned.unset, planned.unfilled)
                elif selected:
                    yield self._test_step(planned, name, row, stamp, planned.key in unskipped)
                    continue
                else:
                    item = SequenceStepItem.from_parent(
                        self,
                        name=name,
                        step_name=step.name,
                        headline=headline,
                        callobj=_not_selected_step(
                            not_selected if config_skip is None else config_skip.text
                        ),
                    )
                    if config_skip is not None:
                        # Runs through pytest as skipped, naming the file that said so.
                        item.add_marker(pytest.mark.skip(reason=config_skip.text))
                        item.stash[_CONFIG_SKIP] = config_skip.text
                stamp(item)
                yield item

    def _test_step(
        self,
        planned: _PlannedItem,
        name: str,
        row: dict[str, Any],
        stamp: Callable[[SequenceStepItem], None],
        unskip: bool,
    ) -> pytest.Collector:
        """The collector of one test step's item: pytest collects it and gets the item.

        The item hangs under the test's own module or class node through a
        :class:`_StepNode`. A step that re-points roles gets a fixture of its own for each:
        registered on its step node (pytest 9.1 and later), or defined in a class node above
        it (:class:`_RoleFixtures`).
        """
        home = planned.home
        case = case_of(home)
        method = planned.step.test.rpartition("::")[2]
        params = {**_bound_answers(planned), **row}
        headline = f"{home.name}.{name}" if isinstance(home, pytest.Class) else name

        def step_node(parent: pytest.Collector) -> _StepNode:
            return _StepNode.from_parent(parent, path=self.path, name="")

        def item_under(parent: pytest.Collector, under_class: bool = False) -> SequenceStepItem:
            make = functools.partial(
                _step_callable, home, planned.func, params, under_class, method
            )
            made = SequenceStepItem if case is None else _case_step_item(home)
            item = made.from_parent(
                parent,
                name=name,
                step_name=planned.step.name,
                headline=headline,
                home=home,
                rebuild=make if isinstance(home, pytest.Class) else None,
                callobj=make(),
            )
            if case is not None:
                item.method = method  # type: ignore[attr-defined]
            return item

        def finish(node: _StepNode, item: SequenceStepItem) -> _StepNode:
            item.stash[STEP_PARAMS] = _bound_answers(planned)
            item.stash[STEP_PINNED] = _bound_answers(planned, planned.pinned)
            item.stash[STEP_ROLES_KEY] = planned.roles
            item.stash[STEP_ROLE_ARGS_KEY] = [target for _, target in repointed]
            _enforce_no_inline_stacking(item)
            item.stash[_NO_VALUE] = (planned.unset, planned.unfilled)
            if unskip:
                _drop_code_skip(item)
            # The module's and class's own TesterKit markers sit under the function's.
            inherited = _inherited_marks(home)
            item.own_markers.extend(reversed(inherited))
            item.stash[STEP_INHERITED_MARKS] = inherited
            _apply_step_config(item, planned.effective, planned.stated)
            stamp(item)
            _watch_step_limits(item, planned, self.path)
            node.item = item
            return node

        node = step_node(home)
        item = item_under(node)
        try:
            with self._blaming(planned.key[: planned.key.rfind("/") + 1]):
                repointed = _repointed_roles(item, planned, self.path)
        except ConfigError as exc:
            raise pytest.UsageError(str(exc)) from exc
        if not repointed:
            return finish(node, item)
        if _REGISTER_FIXTURE is not None:
            # A fixture registered on the node reaches the items made under it afterwards.
            node = step_node(home)
            for role, target in repointed:
                _REGISTER_FIXTURE(name=role, func=_role_filler(target), node=node, scope="function")
            return finish(node, item_under(node))
        holder = _RoleFixtures.from_parent(home, name=name)
        body: dict[str, Any] = {
            f"role_{role}": pytest.fixture(name=role)(_role_method(target))
            for role, target in repointed
        }
        body[_STEP_ATTRIBUTE] = None
        holder.obj = type("RoleFixtures", (), body)

        def build(parent: pytest.Collector) -> _StepNode:
            under = step_node(parent)
            return finish(under, item_under(under, under_class=True))

        holder.build = build
        return holder

    def _resolve_test(
        self, step: CodeStep, where: str
    ) -> tuple[Callable[..., Any], Path, pytest.Collector]:
        """A test step's function, file and the node its items hang under."""
        try:
            return _resolve_step_test(self.config, step.test, action=isinstance(step, ActionStep))
        except (LookupError, ImportError) as exc:
            raise ConfigError(
                file=self.path,
                field=f"{step.list_word}.{where}{step.name}.test",
                problem=f"step {step.name!r} runs {step.test!r}, which does not resolve ({exc})",
                fix=getattr(
                    exc,
                    "fix",
                    "use `path/to/file.py::function` or `package.module::function`",
                ),
            ) from exc

    def _load_callee(
        self,
        call: SequenceStepConfig,
        file: Path,
        where: str,
    ) -> _Callee:
        """A call step's callee, checked, with its steps resolved (calls inside it too).

        The active profile's ``steps:`` entries for the callee's steps (keyed
        ``<call path>/<step>``) are laid over them first.
        """
        callee, callee_path = load_called(call, file)
        inner = f"{where}{call.name}/"
        with self._blaming(inner):
            if self._layer is not None:
                callee, taken = self._layer.called(inner, callee)
                self.replaced_by_profile.update(taken)
            check_requires(callee, callee_path)
            check_declared_params(callee, callee_path)
        steps: list[tuple[Any, Callable[..., Any], Path, Any, _Callee | None]] = []
        for child in callee.all_steps:
            if isinstance(child, SequenceStepConfig):
                nested = self._load_callee(child, callee_path, inner)
                steps.append((child, _prompt_step_body, callee_path, self, nested))
            elif isinstance(child, PromptStep):
                steps.append((child, _prompt_step_body, callee_path, self, None))
            else:
                steps.append((child, *self._resolve_test(child, inner), None))
        return _Callee(callee, callee_path, steps)

    def _plan_call(
        self,
        sequence: Any,
        call: SequenceStepConfig,
        info: _Callee,
        values: dict[str, Any],
        parent_groups: list[_GroupRef],
        parent_path: str,
        inherited: list[tuple[str, int]],
        outer_roles: list[dict[str, str]] | None = None,
        levels: tuple[StepLevel, ...] = (),
        *,
        caller_file: Path,
        unset: Mapping[str, UnsetParam],
        around: Sequence[UnsetParam],
    ) -> list[_PlannedItem]:
        """The steps of a called sequence: one set per row of the call's own sweeps.

        Inside a row, one set per pass of the callee's own ``sweeps``; a call inside the
        callee is planned the same way, nested. *outer_roles* are the ``roles:`` of the
        calls around this one, innermost first.
        """
        call, unset, call_around = without_unset_call(call, info.callee, unset, caller_file)
        callee, unset, loop_around = without_unset_loop(info.callee, unset)
        around = [*around, *call_around, *loop_around]
        profile = get_active_profile()
        call_policy = _policy_of(levels, call, profile, sequence)
        effective, call_roles, call_layers = called_sequence(
            sequence, call, callee, values, self.path
        )
        role_maps = [call_roles, *(outer_roles or [])]
        rows = marked_rows(call_layers)
        path = f"{parent_path}/{call.name}" if parent_path else call.name
        group = _Group(
            "call",
            call.name,
            path,
            callee.id,
            stops_on_fail=call_policy.on_fail == "stop",
            stops_on_error=call_policy.on_error == "stop",
            sweeps=sweep_definitions(call.sweeps, {**sequence.params, **values}),
            params={
                name: effective.params[name]
                for name in call.params
                if name not in resolve_names([step_level(call)]).lost
            },
            section=levels[-1].section if levels else None,
        )
        group.reserve = _reserved_roles(callee, role_maps, self.path)
        # The value on the call comes before the called file's. A call under ``cleanup:`` is a
        # cleanup step: only a value written on it limits it.
        if any(level.section == "cleanup" for level in levels):
            group.limit = call.timeout_seconds
        else:
            group.limit = cascade("timeout_seconds", call, None, callee)
        # The call's own ``requires:`` are among the caller's steps and gate everything inside.
        above = f"{parent_path}/" if parent_path else ""
        call_requires = [
            *inherited,
            *((f"{above}{name}", len(parent_groups)) for name in step_requires(call)),
        ]
        out: list[_PlannedItem] = []
        for row_index, marked_call in enumerate(rows):
            call_row = plain_row(marked_call)
            call_ref = _GroupRef(group, row_index, call_row, marked_call)
            row_sequence = effective.model_copy(update={"params": {**effective.params, **call_row}})
            loop = (
                _Group(
                    "loop",
                    callee.id,
                    f"{path}/{callee.id}",
                    callee.id,
                    sweeps=sweep_definitions(callee.sweeps, row_sequence.params),
                    section=group.section,
                )
                if callee.sweeps
                else None
            )
            passes = marked_rows(sequence_loop(row_sequence, info.path))
            for pass_index, marked in enumerate(passes):
                pass_row = plain_row(marked)
                groups = [*parent_groups, call_ref]
                if loop is not None:
                    groups.append(_GroupRef(loop, pass_index, pass_row, marked))
                for child, func, module_file, home, nested in info.steps:
                    inner_levels = (
                        *levels,
                        StepLevel(
                            path,
                            tuple(ref.index for ref in groups),
                            callee.section_of(child.name),
                            child.name,
                        ),
                    )
                    if nested is not None:
                        out.extend(
                            self._plan_call(
                                row_sequence,
                                child,
                                nested,
                                pass_row,
                                groups,
                                path,
                                call_requires,
                                role_maps,
                                levels=inner_levels,
                                caller_file=info.path,
                                unset=unset,
                                around=around,
                            )
                        )
                        continue
                    with self._blaming(f"{path}/"):
                        if isinstance(child, PromptStep):
                            planned = self._plan_prompt(
                                row_sequence, child, func, module_file, home, pass_row, unset
                            )
                        else:
                            planned = self._plan(
                                row_sequence,
                                child,
                                func,
                                module_file,
                                home,
                                pass_row,
                                role_maps,
                                f"{path}/{child.name}",
                                unset=unset,
                            )
                            planned.file = info.path
                        planned.unset = [*around, *planned.unset]
                    _place(
                        planned,
                        groups,
                        f"{path}/{child.name}",
                        [
                            *call_requires,
                            *((f"{path}/{name}", len(groups)) for name in step_requires(child)),
                        ],
                        _policy_of(inner_levels, child, profile, callee),
                    )
                    planned.levels = inner_levels
                    out.append(planned)
        return out

    def _plan_prompt(
        self,
        sequence: Any,
        step: PromptStep,
        func: Callable[..., Any],
        module_file: Path,
        home: pytest.Collector,
        pass_row: dict[str, Any],
        unset: Mapping[str, UnsetParam],
    ) -> _PlannedItem:
        """One prompt step in one pass: its params and the rows of its sweeps."""
        stripped = without_unset(
            sequence, step, CodeLayers(), unset, auto_answers=auto_answers_active()
        )
        sequence, step = stripped.sequence, stripped.step
        params, entries = plan_prompt_step(sequence, step, pass_row, self.path, self._run_parts)
        rows = sweep_rows(entries)
        auto_answer = NO_AUTO_ANSWER
        if "auto_answer" in step.model_fields_set:
            auto_answer = step.auto_answer
        elif step.name in sequence.auto_answers:
            auto_answer = sequence.auto_answers[step.name]
        if (
            auto_answers_mode() == "on"
            and auto_answer is NO_AUTO_ANSWER
            and step.prompt.prompt_type != "confirm"
        ):
            raise ConfigError(
                file=self.path,
                field=f"{step.where}",
                problem=(
                    f"step {step.name!r}: prompt {step.prompt.message!r} has no auto answer, "
                    "and the auto-answers switch is on"
                ),
                fix="add `auto_answer:` to the step (or the sequence's `auto_answers:`), "
                "or run without --use-auto-answers so the operator is asked",
            )
        return _PlannedItem(
            marked=marked_rows(entries),
            step=step,
            func=func,
            arguments=inspect.signature(func).parameters,
            module_file=module_file,
            home=home,
            params=params,
            effective=None,
            stated=set(),
            rows=rows,
            layers=sweep_definitions(step.sweeps, {**sequence.params, **pass_row}),
            pass_row=pass_row,
            walks_vectors=False,
            roles={},
            auto_answer=auto_answer,
            defaults={**sequence.params, **pass_row},
            unset=stripped.needed,
        )

    def _check_arguments(self, planned: _PlannedItem) -> None:
        """Every argument of a step's test has a value or a fixture (Y21). The run stops on it
        only if the step is going to run."""
        case = case_of(planned.home) is not None
        # ``unittest`` gives a method no fixtures, so a role fills no argument of it either.
        roles = {} if case else planned.roles
        supplied = {*planned.params, *roles, *(k for row in planned.rows for k in row)}
        supplied |= planned.unset_arguments
        for error in unfilled_arguments(
            planned.step,
            case_arguments(planned.func, planned.arguments) if case else planned.arguments,
            supplied,
            lambda name: fixture_is_defined(planned.home, name),
            unittest_method=case,
        ):
            raise with_file(error, self.path)

    def _plan(
        self,
        sequence: Any,
        step: Any,
        func: Callable[..., Any],
        module_file: Path,
        home: pytest.Collector,
        pass_row: dict[str, Any],
        role_maps: list[dict[str, str]] | None = None,
        path: str | None = None,
        *,
        unset: Mapping[str, UnsetParam],
    ) -> _PlannedItem:
        """One step in one pass: its params, effective config and the rows of its sweeps.

        *role_maps* are the ``roles:`` of the calls around the step, innermost first.
        """
        arguments = inspect.signature(func).parameters
        try:
            code = code_layers(_code_marks(func, home), step.test)
        except ConfigError as exc:
            raise step_test_error(step, exc, self.path) from exc
        stripped = without_unset(sequence, step, code, unset, auto_answers=auto_answers_active())
        sequence, step, code = stripped.sequence, stripped.step, stripped.code
        replaced = self.replaced_by_profile.get(path or step.name, set())
        effective, rows, _ = plan_step(
            sequence,
            step,
            code,
            pass_row,
            self.path,
            role_maps or [],
            replaced,
            self._run_parts,
            fixture_arguments(func),
            self._skip_by_path.get(path or step.name),
        )
        params = resolve_step_params(
            step, sequence, func, effective.params, self.path, pass_row, effective.replaced, rows
        )
        roles = effective.roles
        check_roles(sequence, step, roles, get_registered_instrument_roles(), self.path)
        walks_vectors = (
            "vectors" in arguments
            and case_of(home) is None
            and not is_projects_own(home, "vectors")
        )
        # A ``TestCase`` method that takes ``vectors`` is refused for that argument, as
        # ``validate`` refuses it, not for the sweeps it cannot walk.
        known = {
            n: p
            for n, p in arguments.items()
            if walks_vectors or n != "vectors" or case_of(home) is not None
        }
        error = unknown_sweep(step, known, (name for row in rows for name in row))
        if error is not None:
            raise with_file(error, self.path)
        return _PlannedItem(
            step=step,
            func=func,
            arguments=arguments,
            module_file=module_file,
            home=home,
            params=params,
            effective=effective,
            stated=stated_fields(sequence, step),
            rows=rows,
            marked=marked_rows(effective.entry.sweeps),
            layers=effective.sweep_layers,
            pass_row=pass_row,
            walks_vectors=walks_vectors,
            roles=roles,
            pinned=replaced_values(effective, sequence, pass_row) if walks_vectors else {},
            unset=stripped.needed,
            unset_arguments=stripped.arguments,
        )


@dataclass
class _PlannedItem:
    """One step in one pass of a sequence, ready to become pytest items."""

    step: Any
    func: Callable[..., Any]
    arguments: Mapping[str, inspect.Parameter]
    module_file: Path
    params: dict[str, Any]
    effective: Any
    # The marker fields the sequence's defaults or the step state: they replace the test's own.
    stated: set[str]
    rows: list[dict[str, Any]]
    # The rows with the marks and ids of their values (:func:`marked_rows`).
    marked: list[dict[str, Any]]
    # The sweep layers the rows expand from.
    layers: SweepLayers
    pass_row: dict[str, Any]
    walks_vectors: bool
    roles: dict[str, str]
    # The node the step's items hang under: the test file's module node.
    home: pytest.Collector
    # The name other steps use for it (``<call>/<step>`` inside a call), what it requires (and
    # how many of its groups each required step's level shares), what the sequence does when
    # it fails, the groups it records inside, which iteration of each, and the sweep values
    # of all of them.
    key: str = ""
    requires: list[str] = dataclass_field(default_factory=list)
    req_scopes: dict[str, int] = dataclass_field(default_factory=dict)
    policy: StepPolicy = StepPolicy()
    groups: list[_GroupRef] = dataclass_field(default_factory=list)
    instance: tuple[int, ...] = ()
    # The values that took a name out of a sweep of a test that walks ``vectors``.
    pinned: dict[str, Any] = dataclass_field(default_factory=dict)
    outer: dict[str, Any] = dataclass_field(default_factory=dict)
    # The sequences around the step, and which list of each it is in.
    levels: tuple[StepLevel, ...] = ()
    # The sequence file the step is written in.
    file: Path | None = None
    # A prompt step's auto answer as configured (``NO_AUTO_ANSWER`` when it states none), and
    # the sequence's params and loop values it may take as ``{param: name}``.
    auto_answer: Any = NO_AUTO_ANSWER
    defaults: dict[str, Any] = dataclass_field(default_factory=dict)
    # The params it refers to that have no value, the arguments of its test that those would
    # have given, and the errors of the arguments that get none.
    unset: list[UnsetParam] = dataclass_field(default_factory=list)
    unset_arguments: set[str] = dataclass_field(default_factory=set)
    unfilled: list[str] = dataclass_field(default_factory=list)


@dataclass
class _Callee:
    """A called sequence, with its steps' tests resolved (and the calls inside it)."""

    callee: Any
    path: Path
    steps: list[tuple[Any, Callable[..., Any], Path, Any, _Callee | None]]


def _place(
    planned: _PlannedItem,
    groups: list[_GroupRef],
    key: str,
    requires: list[tuple[str, int]],
    policy: StepPolicy,
) -> None:
    """Say where a planned step sits: its groups, name, requirements and policy."""
    planned.groups = groups
    planned.instance = tuple(ref.index for ref in groups)
    planned.outer = {name: value for ref in groups for name, value in ref.row.items()}
    planned.key = key
    planned.requires = [name for name, _ in requires]
    planned.req_scopes = dict(requires)
    planned.policy = policy


def _in_call(
    item: pytest.Item | None, group: _Group, position: int, scope: tuple[int, ...]
) -> bool:
    """Whether *item* is a step of *group* (at depth *position*, in the iteration *scope*)."""
    if not isinstance(item, SequenceStepItem):
        return False
    refs = item.stash[_STEP_GROUPS]
    return (
        len(refs) > position
        and refs[position].group is group
        and item.stash[_STEP_INSTANCE][:position] == scope
    )


def _in_call_row(
    item: pytest.Item | None, group: _Group, position: int, row: tuple[int, ...]
) -> bool:
    """Whether *item* is a step of *group* (at depth *position*) in the same row of its sweeps."""
    return (
        item is not None
        and _in_call(item, group, position, row[:position])
        and item.stash[_STEP_INSTANCE][: position + 1] == row
    )


def _call_paths(planned: _PlannedItem) -> list[str]:
    """The paths of the calls a planned step runs under."""
    return [ref.group.path for ref in planned.groups if ref.group.kind == "call"]


def _stamp_step_item(
    item: SequenceStepItem,
    *,
    position: int,
    test: str,
    outer: dict[str, Any],
    vector: dict[str, Any],
    groups: list[_GroupRef],
    requires: list[str],
    req_scopes: dict[str, int] | None = None,
    policy: StepPolicy = StepPolicy(),
    skip_reason: str | None = None,
    key: str | None = None,
    kind: str = "test",
    sweeps: SweepLayers | None = None,
    levels: tuple[StepLevel, ...] = (),
    marks: Sequence[pytest.Mark] = (),
    yaml: set[str] | None = None,
) -> None:
    """Record on the item where it sits in the sequence and which vector it runs."""
    for mark in marks:  # the marks of its values, as ``pytest.param`` would put them on it
        item.add_marker(mark.name)
    item.stash[STEP_LEVELS] = levels
    # Every step as collected, before a plugin such as --lf filters them away.
    item.config.stash.setdefault(_ALL_STEP_ITEMS, []).append(item)
    item.stash[_STEP_KIND] = kind
    # `-k` finds a step by the name of its test too, not only by its own name.
    if kind != "prompt":
        item.extra_keyword_matches.add(test.rpartition("::")[2])
    item.stash[_STEP_SWEEP_LAYERS] = sweeps or []
    if key is not None:
        item.stash[_STEP_KEY] = key
    item.stash[_STEP_GROUPS] = groups
    item.stash[_STEP_INSTANCE] = tuple(ref.index for ref in groups)
    item.stash[_STEP_REQ_SCOPES] = req_scopes or {}
    item.stash[_STEP_REQUIRES] = requires
    item.stash[_STEP_POLICY] = policy
    if skip_reason is not None:
        item.stash[_SKIP_REASON] = skip_reason
    item.stash[_STEP_POSITION] = position
    item.stash[_STEP_TEST] = test
    item.stash[STEP_OUTER] = outer
    item.stash[STEP_VECTOR] = vector
    item.stash[YAML_NAMES] = yaml or set()


def _watch_step_limits(item: pytest.Item, planned: _PlannedItem, sequence_file: Path) -> None:
    """Watch the limits a sequence step states, each against the file that states it."""
    profile = get_active_profile()
    entry = profile.steps.get(planned.key) if profile is not None else None
    of_profile = entry.limits if entry is not None else {}
    written_in = planned.file or sequence_file
    profile_path = written_in
    if of_profile:
        profile_path = profile_file(run_folder(item.config), get_active_profile_name() or "")
    watch_step_limits(
        item,
        (str(sequence_file), planned.key),
        planned.key,
        (
            (name, profile_path if name in of_profile else written_in)
            for name in planned.effective.step_limits
        ),
    )


def _apply_step_config(item: SequenceStepItem, effective: Any, stated: set[str]) -> None:
    """Attach the step's merged layers (code, sequence defaults, step) as markers.

    A field the sequence or step states replaces the test's own marker for it: that marker
    comes off the item. A field neither states keeps the test's marker, untouched.
    """
    entry = effective.entry
    for field in REPLACED_WHOLE:
        if field in stated:
            item.own_markers[:] = [m for m in item.own_markers if m.name != f"testerkit_{field}"]
        else:
            entry = entry.model_copy(update={field: getattr(TestEntry(), field)})
    apply_entry_markers(item, entry)
    item.stash[FILE_LIMITS] = frozenset(effective.file_limits)
    item.stash[FILE_LAYERS] = effective.limit_layers
    item.stash[DEFAULT_LIMITS] = frozenset(effective.default_limits)
    if effective.removed_limits:
        removed = dict.fromkeys(effective.removed_limits)
        item.add_marker(pytest.mark.testerkit_limits(**removed))
    if effective.removed_prompts:
        removed = dict.fromkeys(effective.removed_prompts)
        item.add_marker(pytest.mark.testerkit_prompts(**removed))
    if effective.auto_answers:
        # Appended after the test's own marker, so the config's auto answers win.
        item.add_marker(pytest.mark.testerkit_auto_answers(**effective.auto_answers))


def pytest_collect_file(file_path: Path, parent: pytest.Collector) -> SequenceFile | None:
    """Collect the selected sequence's file as a :class:`SequenceFile`."""
    choice = select_sequence(parent.config)
    if choice is not None and file_path.resolve() == choice[0].resolve():
        node = SequenceFile.from_parent(parent, path=file_path)
        # A folder above the sequence file that also holds a step's test file has an empty
        # name by now; a step with no test file is still shown and matched under its name.
        names = [n.stash.get(_REAL_NAME, n.name) for n in node.listchain()]
        node.headline_prefix = ".".join(names)
        node.extra_keyword_matches.update(n for n in names if n)
        return node
    return None


def _step_file_classes(collector: pytest.Collector) -> set[str] | None:
    """The classes of *collector*'s file whose methods are steps; ``None`` when the file is
    not one the selected sequence's steps name."""
    files = collector.config.stash.get(_STEP_FILES, None)
    if not files:
        return None
    classes = files.get(collector.path)
    return classes if classes is not None else files.get(collector.path.resolve())


class _SequenceCollection:
    """Has pytest collect the files of the sequence's steps, then the sequence file.

    pytest builds each test file's folder, module and class nodes itself, so the fixtures of
    every ``conftest.py`` on the way, of the module and of the class reach a step the way
    they reach a test of that file in a plain run. The sequence file comes last and makes
    the step items under those nodes.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        # The node ids of the collectors whose collection failed.
        self._failed: set[str] = set()

    def pytest_collection(self, session: pytest.Session) -> bool:
        config = session.config
        files = _sequence_step_files(config, self._path)
        config.stash[_STEP_FILES] = files
        config.stash[_STEP_HOMES] = {}
        config.stash[_STEP_HOME_ERRORS] = self._failed
        session.perform_collect([*(str(file) for file in files), str(self._path)])
        if error := config.stash.get(_SELECTION_ERROR, None):
            raise pytest.UsageError(error)
        return True

    def pytest_collectstart(self, collector: pytest.Collector) -> None:
        if isinstance(collector, _RoleFixtures) or _step_file_classes(collector) is None:
            return
        homes = collector.config.stash[_STEP_HOMES]
        file = collector.path.resolve()
        if isinstance(collector, pytest.Module):
            homes[file] = collector
            # ``-k`` matches a step by its own name, not by its test's file or folders.
            for node in collector.listchain():
                if isinstance(node, pytest.Directory | pytest.Module):
                    _empty_name(node)
        elif isinstance(collector, pytest.Class):
            homes[(file, collector.name)] = collector

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if report.failed:
            self._failed.add(report.nodeid)

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_make_collect_report(self, collector: pytest.Collector) -> Any:
        """Keep the sequence file last: ``--lf`` sorts the files that failed first, and the
        sequence file is one of them, but it needs the step files collected before it."""
        report = yield
        # pytest collects a ``TestCase``'s methods itself. Its class node is kept, for the steps to
        # hang under; its methods are no tests of their own.
        if _step_file_classes(collector) is not None and case_of(collector) is not None:
            report.result[:] = []
        if isinstance(collector, pytest.Session):
            report.result[:] = sorted(
                report.result, key=lambda node: getattr(node, "path", None) == self._path
            )
        return report


_ALL_STEP_ITEMS: pytest.StashKey[list[pytest.Item]] = pytest.StashKey()


def _required_items(
    everything: list[SequenceStepItem], running: list[SequenceStepItem]
) -> set[SequenceStepItem]:
    """The items the *running* ones require, transitively, matched as the run matches them: a
    requirement stands for the step, or for every step of the call, in the same pass of the
    sweeps around both."""
    by_name: dict[str, list[SequenceStepItem]] = {}
    for item in everything:
        parts = _step_key(item).split("/")
        for end in range(1, len(parts) + 1):
            by_name.setdefault("/".join(parts[:end]), []).append(item)
    needed: set[SequenceStepItem] = set()
    pending = list(running)
    while pending:
        item = pending.pop()
        instance, scopes = item.stash[_STEP_INSTANCE], item.stash[_STEP_REQ_SCOPES]
        for name in item.stash[_STEP_REQUIRES]:
            scope = instance[: scopes.get(name, len(instance))]
            for other in by_name.get(name, []):
                if other not in needed and other.stash[_STEP_INSTANCE][: len(scope)] == scope:
                    needed.add(other)
                    pending.append(other)
    return needed


class _SequenceNarrowing:
    """Keeps steps that were narrowed away in the plan (Y137, Y138, Y149).

    The sequence decides which steps exist. A step that ``-k`` / ``-m`` dropped and a kept
    step requires (transitively) comes back as itself and runs. Every other narrowed-away
    step (by ``-k`` / ``-m`` or by a test path) is deselected at collection: it does not run
    through pytest, its reason goes in its plan entry, and its SKIPPED record is derived
    from the plan.
    """

    def __init__(self) -> None:
        self._deselected: list[SequenceStepItem] = []
        # What to say when the narrowing leaves no step.
        self._nothing_left: list[str] = []

    def pytest_report_collectionfinish(self) -> list[str]:
        return self._nothing_left

    def pytest_deselected(self, items: list[pytest.Item]) -> None:
        self._deselected.extend(i for i in items if isinstance(i, SequenceStepItem))

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_collection_modifyitems(self, config: pytest.Config, items: list[pytest.Item]) -> Any:
        # After every other plugin: --lf and --ff narrow and reorder the items in a wrapper
        # of their own, which runs after the plain implementations.
        result = yield
        self._narrow(config, items)
        return result

    def _narrow(self, config: pytest.Config, items: list[pytest.Item]) -> None:
        # A plugin that reorders items (--ff) leaves the file's order; a plugin that filters
        # them without a deselection (--lf) leaves steps out: they are narrowed away.
        if items and all(isinstance(i, SequenceStepItem) for i in items):
            items.sort(key=lambda i: i.stash[_STEP_POSITION])
        # A step id that names one vector narrows as ``-k`` does: every other item leaves, and
        # what the picked ones require, and the setup and cleanup around them, comes back below.
        picked = config.stash.get(_PICKED_ITEMS, None)
        left_out: list[SequenceStepItem] = []
        if picked is not None:
            left_out = [
                i
                for i in items
                if isinstance(i, SequenceStepItem)
                and _SKIP_REASON not in i.stash
                and i.name not in picked
            ]
            leaving = set(left_out)
            self._deselected.extend(left_out)
            items[:] = [i for i in items if i not in leaving]
        present = {id(i) for i in items} | {id(i) for i in self._deselected}
        self._deselected.extend(
            i
            for i in config.stash.get(_ALL_STEP_ITEMS, [])
            if isinstance(i, SequenceStepItem) and id(i) not in present
        )
        # Steps a test path narrowed away are collected as skipped steps; they leave the run.
        by_path = [i for i in items if isinstance(i, SequenceStepItem) and _SKIP_REASON in i.stash]
        if not self._deselected and not by_path:
            return
        reason = f"not selected (narrowed by {sequence_narrowing(config) or 'deselection'})"
        everything = [i for i in (*items, *self._deselected) if isinstance(i, SequenceStepItem)]
        running = [
            i
            for i in items
            if isinstance(i, SequenceStepItem)
            and _SKIP_REASON not in i.stash
            and _CONFIG_SKIP not in i.stash
        ]
        needed = _required_items(everything, running)
        restored: list[pytest.Item] = []
        skipped: list[pytest.Item] = list(by_path)
        not_run = [i for i, s in enumerate(everything) if _SKIP_REASON in s.stash]
        not_run += [i for i, s in enumerate(everything) if _CONFIG_SKIP in s.stash]
        support = with_support(
            [
                i
                for i, s in enumerate(everything)
                if i not in not_run and (s in items or s in needed)
            ],
            [levels_of(s) for s in everything],
            not_run,
        )
        supporting = {everything[i] for i in support}
        for old in self._deselected:
            if (
                (old in needed or old in supporting)
                and _SKIP_REASON not in old.stash
                and _CONFIG_SKIP not in old.stash
            ):
                restored.append(old)
                continue
            old.stash.setdefault(_SKIP_REASON, reason)
            skipped.append(old)
        self._deselected.clear()
        chosen = sequence_narrowing(config)
        if chosen and not restored and all(i in by_path for i in items):
            steps = dict.fromkeys(
                _step_key(i) for i in sorted(everything, key=lambda i: i.stash[_STEP_POSITION])
            )
            sequence = select_sequence(config)
            self._nothing_left = [
                f"sequence {sequence[0].stem if sequence else ''!r}: `{chosen}` leaves none of its "
                f"steps, which are {', '.join(steps)}. Name a step or its test."
            ]
            if unused := config.stash.get(_UNUSED_PATHS, []):
                self._nothing_left.append(
                    f"No step of the sequence runs {', '.join(unused)}: add one, or run it "
                    f"without the sequence ({_without_the_sequence(config)})."
                )
        came_back = set(restored)
        unreported = [*by_path, *(i for i in left_out if i not in came_back)]
        if unreported:
            # A skipped step does not run through pytest: it is reported as deselected.
            config.hook.pytest_deselected(items=unreported)
            self._deselected.clear()
        items[:] = sorted(
            [*(i for i in items if i not in by_path), *restored],
            key=lambda i: i.stash.get(_STEP_POSITION, len(everything)),
        )
        # The plan lists the restored and the skipped steps; rebuild it after the early
        # snapshot. What a conftest added is not a step: the plan has steps only.
        set_collected_items(
            _build_collected_items([i for i in items if _STEP_POSITION in i.stash], skipped)
        )


# One run of a sequence that has a clock: a call's group and the iteration of its row, ``None``
# for the run's own sequence.
_ClockKey = tuple[_Group, tuple[int, ...]] | None


def _depth(item: pytest.Item, position: int | None) -> int:
    """Where, in :func:`~testerkit.pytest_plugin.sequence_levels.levels_of`, the steps of the
    call at group *position* of *item* sit; 0 for the run's own sequence."""
    if position is None:
        return 0
    return 1 + sum(ref.group.kind == "call" for ref in item.stash[_STEP_GROUPS][:position])


class _SequenceClocks:
    """What a sequence's time limit needs around each step (Y320)."""

    def __init__(self, gate: _SequenceStepGate) -> None:
        self._gate = gate

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_protocol(self, item: pytest.Item, nextitem: pytest.Item | None) -> Any:
        self._gate.before_item(item)
        try:
            return (yield)
        finally:
            interrupt_by(())

    @pytest.hookimpl(wrapper=True, trylast=True)
    def pytest_runtest_setup(self, item: pytest.Item) -> Any:
        """Around an attempt's fixtures: a sequence's limit interrupts their setup as a stop
        does, and a teardown never. The innermost wrapper, so that what other plugins set up
        for the attempt is in place when a clock fires at once."""
        signals = item.session.stash.get(STOP_SIGNALS_KEY, None)
        try:
            with step_timeout(
                None,
                _step_key(item),
                on_fire=signals.note_interrupted if signals else None,
                # Nothing fires before the run is open, or its record would be lost: the clock
                # is armed as the fixture that opens it ends.
                later=get_current_run_scope() is None,
            ):
                return (yield)
        finally:
            stop_step_timeout()

    @pytest.hookimpl(wrapper=True)
    def pytest_fixture_setup(self, fixturedef: Any) -> Any:
        """Opening the run is never interrupted half way."""
        if fixturedef.argname not in ("_run_scope", "_run_instruments"):
            return (yield)
        with suspended_step_timeout():
            return (yield)


class _SequenceStepGate:
    """Decides, before any fixture runs, that a step is skipped, and keeps what each step did.

    A step is skipped without running when the run narrowed it away or a step it
    ``requires:`` did not pass. It sets up only the fixtures that record its row (the run
    scope), so an autouse fixture (a DUT power-on, say) never runs for it, and it is still
    recorded as a SKIPPED step.
    """

    def __init__(self) -> None:
        # What holds a stop back until the cleanup steps have run (set when installed).
        self.cleanup: SequenceCleanup | None = None
        # The recorded steps of each (step name, iteration of its groups) so far, for later
        # steps' requirements.
        self._ran: dict[tuple[str, tuple[int, ...]], list[Any]] = {}
        # The steps a `skip:` of the sequence or profile skipped (they record no step as they
        # run), so a step that requires one is skipped by it (Y218 (76)).
        self._config_skipped: set[tuple[str, tuple[int, ...]]] = set()
        # The step (name, what happened, the setting that says stop) that ended the run.
        self._stopped: tuple[str, str, str] | None = None
        # The calls a ``stop`` inside ended: the call and the iteration of the groups around
        # it, with the step (name, iteration) that stopped.
        self.ended: dict[tuple[_Group, tuple[int, ...]], tuple[str, tuple[int, ...]]] = {}
        # The calls whose result was already weighed (call, iteration of the groups around it).
        self._closed: set[tuple[_Group, tuple[int, ...]]] = set()
        # What pytest reported of the item in the protocol now, once its retries ran out: a
        # failure, a failed fixture (setup or teardown), and whether any phase was skipped.
        self._current_failure: str | None = None
        self._phase_error = False
        self._skipped = False
        # The recorded steps that errored, by identity, for the calls around them.
        self._errored: set[int] = set()
        # The sequence clocks that have started (Y320): the run's own under ``None``, a call's
        # under its group and the iteration of its row.
        self._clocks: dict[_ClockKey, SequenceClock] = {}
        # The clocks whose time is up: nothing more starts inside them but cleanup steps.
        self._timed_out: set[_ClockKey] = set()
        # Why each of them ended, for the exit code.
        self._time_ups: list[str] = []
        # The step in the protocol now, the attempt whose delay was waited for, and whether a
        # limit ended that delay.
        self._running: SequenceStepItem | None = None
        self._waited = 0
        self._cut_off = False
        self._passing_over = False
        reset_sequence_clocks()

    def _steps_of(self, name: str, scope: tuple[int, ...]) -> list[Any]:
        """The recorded steps a requirement *name* stands for, in the groups' iteration *scope*.

        A step; or a call, which stands for every step it ran, in every row of its sweeps, and
        for itself where its own time ran out.
        """
        return [
            step
            for (key, instance), steps in self._ran.items()
            if (key == name or key.startswith(f"{name}/")) and instance[: len(scope)] == scope
            for step in steps
        ]

    def _outcome_of(self, name: str, scope: tuple[int, ...]) -> Outcome | None:
        """The rolled-up outcome of requirement *name* in *scope*: SKIPPED when config skipped."""
        outcome = retry_aware_rollup(self._steps_of(name, scope))
        if outcome is None and any(
            (key == name or key.startswith(f"{name}/")) and instance[: len(scope)] == scope
            for key, instance in self._config_skipped
        ):
            return Outcome.SKIPPED
        return outcome

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtest_setup(self, item: pytest.Item) -> None:
        self.settle_skip(item)

    def settle_skip(self, item: pytest.Item) -> bool:
        """Decide now whether *item* is skipped (a step whose ``requires:`` is unmet is), and
        when it is, keep only the recording fixtures. True when the step is skipped.

        Safe to call again: the test's reservation asks first, so a skipped step reserves nothing.
        """
        if not isinstance(item, SequenceStepItem):
            return False
        # A `skip:` of the sequence or profile carries pytest's skip mark: it skips before
        # any fixture runs.
        if _CONFIG_SKIP in item.stash:
            return True
        if _SKIP_REASON not in item.stash:
            instance = item.stash[_STEP_INSTANCE]
            scopes = item.stash[_STEP_REQ_SCOPES]
            why = unmet_requirement(
                item.stash[_STEP_REQUIRES],
                lambda name: self._outcome_of(name, instance[: scopes.get(name, len(instance))]),
            )
            if why is None and self.cleanup is not None:
                why = self.cleanup.setup_reason(item)
                why = f"not run: {why}" if why is not None else None
            if why is None:
                return False
            item.stash[_SKIP_REASON] = f"step {_step_key(item)!r} {why}"
        _keep_fixtures(item, lambda _name: False)
        item.stash[STEP_ROLE_ARGS_KEY] = []
        return True

    def _timed(self, item: pytest.Item) -> list[tuple[_ClockKey, int | None, str, float]]:
        """The sequences around *item* whose time limit covers it, the outermost first: the
        clock's key, where the call stands (``None`` for the run's own sequence), the sequence's
        name and the limit. A limit never covers a step under the ``cleanup:`` of its own
        sequence, or of a sequence inside it."""
        if not isinstance(item, SequenceStepItem):
            return []
        levels = levels_of(item)
        instance = item.stash[_STEP_INSTANCE]
        found: list[tuple[_ClockKey, int | None, str, float]] = []
        own = item.config.stash.get(_SEQUENCE_LIMIT, None)
        if own is not None:
            found.append((None, None, *own))
        for position, ref in enumerate(item.stash[_STEP_GROUPS]):
            group = ref.group
            if group.kind == "call" and group.limit is not None:
                key = (group, instance[: position + 1])
                found.append((key, position, group.target, group.limit))
        return [
            entry
            for entry in found
            if not any(level.section == "cleanup" for level in levels[_depth(item, entry[1]) :])
        ]

    def before_item(self, item: pytest.Item) -> None:
        """Before *item* sets anything up: end a sequence whose time ran out since the step
        before, start the clocks of the sequences that begin with it, and say which may
        interrupt it."""
        interrupt_by(())
        cleanup = self.cleanup
        if (
            not isinstance(item, SequenceStepItem)
            or _CONFIG_SKIP in item.stash
            or _SKIP_REASON in item.stash
            or (cleanup is not None and cleanup.passes_over(item))
        ):
            return
        timed = self._timed(item)
        for key, position, _name, _limit in timed:
            clock = self._clocks.get(key)
            if clock is not None and clock.expired():
                self._time_up(item, key, position, clock)
                return
        for key, _position, name, limit in timed:
            if key not in self._clocks:
                self._clocks[key] = SequenceClock(name, limit)
        interrupt_by(self._clocks[key] for key, *_ in timed)

    def after_item(self, item: SequenceStepItem) -> bool:
        """End every sequence whose limit interrupted *item*, or ended its retry delay. True
        when one did."""
        interrupt_by(())
        ended = False
        for key, position, _name, _limit in self._timed(item):
            clock = self._clocks.get(key)
            if clock is not None and clock.fired and key not in self._timed_out:
                self._time_up(item, key, position, clock)
                ended = True
        return ended

    def _end_out_of_time(self, item: SequenceStepItem, nextitem: pytest.Item | None) -> None:
        """End every sequence whose time ran out in *item* without interrupting anything (in a
        teardown, say): also when nothing of it is left to start."""
        # A stopping run starts nothing more but cleanup steps, so only theirs can run out.
        cleanup = self.cleanup
        if cleanup is not None and cleanup.stopping and not cleanup.exempt(item):
            return
        for key, position, _name, _limit in self._timed(item):
            clock = self._clocks.get(key)
            if clock is None or key in self._timed_out or not clock.expired():
                continue
            # A call a `stop` inside has ended already is not running any more.
            if position is not None and self._stopped_call(item, position):
                continue
            self._time_up(item, key, position, clock, nextitem=nextitem, interrupted=False)

    def _stopped_call(self, item: SequenceStepItem, position: int) -> bool:
        group = item.stash[_STEP_GROUPS][position].group
        return (group, item.stash[_STEP_INSTANCE][:position]) in self.ended

    def _time_up(
        self,
        item: SequenceStepItem,
        key: _ClockKey,
        position: int | None,
        clock: SequenceClock,
        *,
        nextitem: pytest.Item | None = None,
        interrupted: bool = True,
    ) -> None:
        """The time of a sequence around *item* is up: nothing more of it runs but its cleanup
        steps, and its call step (the run, for the run's own) is errored.

        A call inside it around *item* is errored too when it did not finish: *item* or what
        comes before it was cut off (*interrupted*), or *nextitem* is still in it."""
        self._timed_out.add(key)
        self._time_ups.append(clock.message)
        scope = get_current_run_scope()
        stack: list[dict[str, Any]] = getattr(scope, _OPEN_CLASS_ATTR, None) or []
        wanted = _containers_for(item)
        instance = item.stash[_STEP_INSTANCE]
        for at, ref in enumerate(item.stash[_STEP_GROUPS]):
            if ref.group.kind != "call" or (position is not None and at < position):
                continue
            row = instance[: at + 1]
            if at != position and not (interrupted or _in_call_row(nextitem, ref.group, at, row)):
                continue
            # A call that has not started (its row is not open) has no outcome.
            if scope is None or at >= len(stack) or not _same_container(stack[at], wanted[at]):
                continue
            self._timed_out.add((ref.group, row))
            stack[at]["timed_out"] = True
            self._say_why_call_ended(at, clock.message)
            self._call_errored(item, at, scope.test_run.steps[stack[at]["first_step_index"]])
        if position is None:
            if scope is not None:
                scope.record_run_message(clock.message)
                scope.record_external_outcome(Outcome.ERRORED)
            request_stop(item.session, clock.message, fail=True)

    def _call_errored(self, item: SequenceStepItem, position: int, call: Any) -> None:
        """Tell a call's own error where a step's error is told: what `requires:` and the calls
        around it read, and the setup rule."""
        ref = item.stash[_STEP_GROUPS][position]
        call.outcome = escalate_outcome(call.outcome, Outcome.ERRORED)
        self._errored.add(id(call))
        self._ran.setdefault(
            (ref.group.path, item.stash[_STEP_INSTANCE][: position + 1]), []
        ).append(call)
        if self.cleanup is not None:
            depth = _depth(item, position)
            self.cleanup.note_failure(item, "errored", depth=depth)
            # A call under `cleanup:` that runs out may leave something switched on, also where
            # no step of it was interrupted.
            around = levels_of(item)[:depth]
            if any(level.section == "cleanup" for level in around):
                self.cleanup.note_broken("/".join(level.name for level in around), "errored")

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        """A run in which a sequence ran out of time never ends as a pass."""
        passes = (pytest.ExitCode.OK, pytest.ExitCode.NO_TESTS_COLLECTED)
        if self._time_ups and session.exitstatus in passes:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED

    @pytest.hookimpl(tryfirst=True, specname="pytest_runtest_logreport")
    def pytest_runtest_before_told(self, report: pytest.TestReport) -> None:
        """Before the terminal and the JUnit file read a report. Where a sequence's time runs
        out in the delay before the next attempt, the delay is waited here: the attempt just
        made is then told as the failure it is saved as, not as one to be tried again. The
        attempt that is passed over after it is not told as a skip."""
        item = self._running
        if item is None or item.nodeid != report.nodeid:
            return
        if self._cut_off:
            if report.skipped:
                self._passing_over = True
                report.outcome, report.longrepr = "passed", None
            elif self._passing_over and report.when == "teardown" and report.passed:
                # The JUnit file would take it for one more run of the step, one that passed.
                report.when = "setup"
        elif report.outcome == "rerun":
            delay = _delay_before_retry(item)
            clocks = (self._clocks.get(key) for key, *_ in self._timed(item))
            if any(c is not None and c.left() <= delay for c in clocks):
                self._wait_before_retry(item, report)

    @pytest.hookimpl(trylast=True, specname="pytest_runtest_logreport")
    def pytest_runtest_between_attempts(self, report: pytest.TestReport) -> None:
        """An attempt that will be tried again is reported: wait the delay before the next one."""
        item = self._running
        if report.outcome == "rerun" and item is not None and item.nodeid == report.nodeid:
            self._wait_before_retry(item, report)

    def _wait_before_retry(self, item: SequenceStepItem, report: pytest.TestReport) -> None:
        """Wait the delay before the next attempt of *item*. A stop ends the wait, and so does
        a sequence's time limit; the next attempt is then passed over as a step that does not
        start, and every fixture comes down as usual."""
        attempt = getattr(item, "execution_count", 1)
        if attempt == self._waited:
            return  # a second report of the same attempt
        self._waited = attempt
        until = time.monotonic() + _delay_before_retry(item)
        while True:
            if self.cleanup is not None and self.cleanup.ends_wait(item):
                return
            clocks = [self._clocks.get(key) for key, *_ in self._timed(item)]
            out = next((c for c in clocks if c is not None and c.expired()), None)
            if out is not None:
                self._end_retries(item, out)
                _tell_as_failed(report, out.message)
                return
            left = until - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(left, 0.05))

    def _end_retries(self, item: SequenceStepItem, clock: SequenceClock) -> None:
        """A sequence's time ran out between two attempts of *item*: the attempt made is
        errored, and no more follow."""
        clock.fired = True
        self._cut_off = True
        scope = get_current_run_scope()
        step = _find_step_for_item(scope, item) if scope is not None else None
        if scope is not None and step is not None:
            step.message = clock.message
            _escalate_step_and_run(scope, step, Outcome.ERRORED)
            scope.amend_ended_step(step, clean_only=False)
        self.after_item(item)

    def in_ended_call(self, item: pytest.Item) -> bool:
        """Whether *item* is a step of a call that a ``stop`` inside, or its time limit, has
        ended."""
        if not isinstance(item, SequenceStepItem):
            return False
        instance = item.stash[_STEP_INSTANCE]
        for position, ref in enumerate(item.stash[_STEP_GROUPS]):
            if (ref.group, instance[: position + 1]) in self._timed_out:
                depth = _depth(item, position)
                if not any(level.section == "cleanup" for level in levels_of(item)[depth:]):
                    return True
            stopper = self.ended.get((ref.group, instance[:position]))
            # Nothing more of an ended call runs, not even the stopping step's other vectors
            # (Y214); its cleanup steps still do.
            if stopper is not None:
                depth = _depth(item, position)
                if not any(level.section == "cleanup" for level in levels_of(item)[depth:]):
                    return True
        return False

    @staticmethod
    def _say_why_call_ended(position: int, message: str) -> None:
        """Keep *message* on the call's open group row: the reason its unrun rows carry."""
        scope = get_current_run_scope()
        stack: list[dict[str, Any]] = getattr(scope, _OPEN_CLASS_ATTR, None) or []
        if scope is not None and position < len(stack):
            _keep_message(scope.test_run.steps[stack[position]["first_step_index"]], message)

    def _stop(
        self,
        item: SequenceStepItem,
        failure: str,
        key: str | None = None,
        above: int | None = None,
        setting: str | None = None,
    ) -> None:
        """A step (or a call, named *key*, standing at depth *above*) failed with
        ``on_fail: stop`` (*failure* ``failed``) or ``on_error: stop`` (``errored``): end the
        innermost call around it, else the run.
        """
        key = key or _step_key(item)
        setting = setting or _setting_of(failure)
        instance = item.stash[_STEP_INSTANCE]
        groups = item.stash[_STEP_GROUPS]
        for position in reversed(range(len(groups) if above is None else above)):
            group = groups[position].group
            if group.kind == "call":
                self.ended[(group, instance[:position])] = (key, instance)
                self._say_why_call_ended(
                    position, f"call stopped after `{key}` {failure} ({setting}: stop)"
                )
                return
        self._stopped = (key, failure, setting)

    def _stop_failed_calls(self, item: SequenceStepItem, nextitem: pytest.Item | None) -> None:
        """A call step that says ``stop`` stops its caller when the call ends failed (``on_fail``)
        or errored (``on_error``).

        A row of the call is over when a ``stop`` inside ended the call, or when the next step is
        outside that row; a swept call that says ``stop`` stops at its first failing row (Y214).
        """
        groups = item.stash[_STEP_GROUPS]
        instance = item.stash[_STEP_INSTANCE]
        for position in reversed(range(len(groups))):
            group = groups[position].group
            if group.kind != "call":
                continue
            row = instance[: position + 1]
            if (group, row) in self._closed:
                continue
            # The call is weighed once, when its row is over: the called sequence's cleanup steps
            # are part of it, so a stop inside does not weigh it early.
            if _in_call_row(nextitem, group, position, row):
                continue
            self._closed.add((group, row))
            # A call is a step: it failed or errored by what its steps' final attempts recorded
            # (cleanup steps included), and stops its caller if either key says ``stop``. A step
            # recorded ERRORED that was not itself an error (a skip after an empty reading)
            # counts under ``on_fail``. A step recorded PASSED holds no failure, whatever its
            # measurements missed (an ``xfail``). What is recorded for the call does not change.
            finals = final_attempts(self._steps_of(group.path, row))
            errored = (group, row) in self._timed_out or any(id(s) in self._errored for s in finals)
            failed = any(
                s.outcome == Outcome.FAILED
                or (s.outcome == Outcome.ERRORED and id(s) not in self._errored)
                or (s.outcome != Outcome.PASSED and _also_failed(s))
                for s in finals
            )
            # A call that sits in ``setup:`` and errored skips what follows, whatever its
            # ``on_error`` says (the setup rule), so it does not stop the run.
            levels = levels_of(item)
            call_in_setup = position < len(levels) and levels[position].section == "setup"
            # ``on_fail`` words the call by the worst its steps recorded.
            worst = "errored" if any(s.outcome == Outcome.ERRORED for s in finals) else "failed"
            for setting, what, held, stops in (
                ("on_error", "errored", errored and not call_in_setup, group.stops_on_error),
                ("on_fail", worst, failed, group.stops_on_fail),
            ):
                if held and stops:
                    self._stop(item, what, key=group.path, above=position, setting=setting)
                    return

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        # A retried attempt reports ``rerun``; only the final attempt can report ``failed``.
        if report.failed and self._current_failure is None:
            self._current_failure = "failed" if report.when == "call" else "errored"
        if report.failed and report.when != "call":
            self._phase_error = True
        if report.skipped:
            self._skipped = True

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(
        self, item: pytest.Item, nextitem: pytest.Item | None
    ) -> Iterator[None]:
        self._current_failure = None
        self._phase_error = self._skipped = self._cut_off = self._passing_over = False
        self._running = item if isinstance(item, SequenceStepItem) else None
        self._waited = 0
        outcome = yield
        self._running = None
        if not isinstance(item, SequenceStepItem):
            return
        # ``pytest.exit`` or a Ctrl-C left the protocol: that ends the run with its own reason.
        leaving = outcome.excinfo is not None
        run_scope = get_current_run_scope()
        step = _find_step_for_item(run_scope, item) if run_scope is not None else None
        # pytest's report says whether the step failed; the recorded outcome says which key
        # answers. One thing pytest reports as a pass stops too: a step with no verdict (an empty
        # reading errors it and raises nothing). A missed limit the test caught does not.
        failure, self._current_failure = self._current_failure, None
        reported = failure is not None
        if step is not None:
            if reported:
                failure = _FAILURE_OF.get(step.outcome, failure)
            elif not self._skipped and step.outcome == Outcome.ERRORED:
                failure = "errored"
        # The last attempt was reported as one to be tried again, and none followed.
        if self._cut_off:
            failure, reported = "errored", True
        # A step that failed and also errored (or the other way round) did both.
        failed = failure == "failed" or (reported and step is not None and _also_failed(step))
        errored = failure is not None and (failure == "errored" or self._phase_error)
        if step is not None and errored:
            self._errored.add(id(step))
        # A sequence whose time is up ends whatever the step's own settings say.
        timed_out = self.after_item(item) or self._cut_off
        if failure is not None and self.cleanup is not None:
            self.cleanup.note_failure(item, failure)
        if _CONFIG_SKIP in item.stash or _XFAIL_NOT_RUN in item.stash:
            self._config_skipped.add((_step_key(item), item.stash[_STEP_INSTANCE]))
        # A setup step that errored skips what follows it (the setup rule), whatever its
        # ``on_error``. Only the innermost level decides: a step in a called sequence's main list
        # is not a setup step because the call sits in ``setup:``.
        levels = levels_of(item)
        in_setup = bool(levels) and levels[-1].section == "setup"
        if (
            failure is not None
            and not leaving
            and not (failure == "errored" and in_setup)
            and not timed_out
            and self._stopped is None
            and _SKIP_REASON not in item.stash
        ):
            # Each key answers for what it covers: a step that failed and then errored (a missed
            # limit, then a teardown that breaks) stops if either says ``stop``. What is recorded
            # for the step stays its outcome (errored).
            policy = item.stash[_STEP_POLICY]
            if failed and policy.on_fail == "stop":
                self._stop(item, "failed")
            elif errored and policy.on_error == "stop":
                self._stop(item, "errored")
        if step is not None:
            ran = self._ran.setdefault((_step_key(item), item.stash[_STEP_INSTANCE]), [])
            if not any(step is seen for seen in ran):
                ran.append(step)
        if self._stopped is None and not leaving:
            self._end_out_of_time(item, nextitem)
        if self._stopped is None and not leaving:
            self._stop_failed_calls(item, nextitem)
        if self._stopped is not None:
            name, what, setting = self._stopped
            # Like ``-x``: teardown runs, nothing else starts but the cleanup steps (not even the
            # stopping step's other vectors), and the manifest records the rest not-started
            # (Y214).
            request_stop(
                item.session,
                f"step {name!r} {what} and its `{setting}` is `stop`",
                fail=True,
            )
            stopping_scope = get_current_run_scope()
            if stopping_scope is not None:
                stopping_scope.record_run_message(
                    f"run stopped after `{name}` {what} ({setting}: stop)"
                )
            if self.cleanup is not None and self.cleanup.active:
                self._stopped = None  # held there; a call in cleanup can still end itself


# What a step's outcome is called in a stop message, and which setting then decides.
_FAILURE_OF = {Outcome.FAILED: "failed", Outcome.ERRORED: "errored"}


def _setting_of(failure: str) -> str:
    """The setting that decides what a step does when it ``failed`` or ``errored``."""
    return "on_fail" if failure == "failed" else "on_error"


def _record_interrupt(item: pytest.Item | None, exc: BaseException) -> None:
    """The run is stopped by the operator: stamp it TERMINATED when the stop comes, with its
    message, for the run may close before pytest says so."""
    scope = get_current_run_scope()
    if scope is None:
        return
    scope.record_run_message(stop_reason() or exception_message(exc))
    scope.record_external_outcome(Outcome.TERMINATED)


def _record_crash(item: pytest.Item, exc: BaseException) -> None:
    """An error raised between two steps: the run is ``errored``, and so is a step it left open."""
    scope = get_current_run_scope()
    if scope is None:
        return
    scope.record_run_message(crash_message(exc))
    finish = item.stash.get(_OPEN_CALL, None)
    _escalate_step_and_run(
        scope, get_current_step() if finish is not None else None, Outcome.ERRORED
    )
    if finish is not None:
        del item.stash[_OPEN_CALL]
        finish(None)


class _SequenceStepTeardown:
    """What a step leaves behind ends with it."""

    @pytest.hookimpl(trylast=True)
    def pytest_runtest_teardown(self, item: pytest.Item) -> None:
        """A step's role re-pointing ends with the step."""
        if isinstance(item, SequenceStepItem):
            set_current_step_aliases({})


def _install_sequence(config: pytest.Config, path: Path, why: str) -> None:
    """Run the chosen sequence: show the choice, collect only its file, keep narrowed steps."""
    if getattr(config.option, "numprocesses", None):
        raise pytest.UsageError(
            "a sequence runs its steps in order in one process, and pytest-xdist workers "
            "would split them. Fix: run with `-n 0`, or run without a sequence (--no-sequence)"
        )
    narrowing = sequence_narrowing(config)
    add_selection_line(
        "sequence", path.stem, f"{why}, narrowed by {narrowing}" if narrowing else why
    )
    # Test paths narrow the sequence; they never decide what is collected, but a path that
    # does not exist is an error, as in a plain pytest run.
    for given in command_line_test_paths(config):
        if not (Path(config.invocation_params.dir) / given.partition("::")[0]).exists():
            raise pytest.UsageError(f"file or directory not found: {given}")
    config.pluginmanager.register(_SequenceCollection(path), "testerkit-sequence-collection")
    config.pluginmanager.register(_SequenceNarrowing(), "testerkit-sequence-narrowing")
    gate = _SequenceStepGate()
    config.pluginmanager.register(gate, "testerkit-sequence-gate")
    cleanup = SequenceCleanup(
        ended=gate.in_ended_call,
        will_skip=_skipped_before_setup,
        on_stop=_record_interrupt,
        recorded=_recorded_outcome,
        on_crash=_record_crash,
    )
    gate.cleanup = cleanup
    config.pluginmanager.register(_SequenceStepTeardown(), "testerkit-sequence-setup-errors")
    config.pluginmanager.register(cleanup, CLEANUP_PLUGIN)
    # Registered last, so it is the outermost: before anything says whether a step starts.
    config.pluginmanager.register(_SequenceClocks(gate), "testerkit-sequence-clocks")
