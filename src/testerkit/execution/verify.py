"""Runner-neutral verify primitive.

The actual ``verify(name, value)`` callable is built in
:mod:`testerkit.execution._state`/:mod:`logger` and exposed through
each runner's native fixture/decorator surface. This module owns the
runner-agnostic pieces every runner needs:

* :class:`LimitFailure` — raised on FAIL, subclasses ``AssertionError``
* :class:`EmptyReading` — raised when a value to judge is ``None``
* a ``verify`` with no limit set raises ``ConfigError`` when the stamped phase requires
  ``verify_limit_configured`` (else it records unjudged and warns once per name)
* :func:`_compute_outcome` — pure function that returns the verify
  outcome for a value against a resolved limit
* :class:`_LimitsMapping` — read-only ``name → Limit`` view
* :class:`VerifyFn` / :data:`LimitsFn` — type signatures consumers can
  annotate against without importing the runner adapter

The pytest adapter wraps these in fixtures (see
:mod:`testerkit.pytest_plugin`).
"""

from __future__ import annotations

import inspect
from collections.abc import Mapping
from contextlib import AbstractContextManager, nullcontext
from types import TracebackType
from typing import Any, NoReturn, Protocol

import pytest

from testerkit.config_errors import ConfigError, ConfigWarning, ConnectFailure, did_you_mean, warn
from testerkit.data.models import Measurement, Outcome, Waveform, XYData
from testerkit.execution._state import (
    get_active_limits,
    get_file_limits,
    get_removed_limits,
    note_asked,
    reading_at,
)
from testerkit.execution.connections import Connection
from testerkit.execution.fixture_phase import refuse_in_fixture
from testerkit.execution.limits import check_limit_can_judge, limit_in_unit
from testerkit.execution.phase_policy import run_requirement
from testerkit.execution.sidecar import unjudging_band_note
from testerkit.execution.step_timeout import StepTimeout
from testerkit.instruments.lifecycle import IdentityMismatch
from testerkit.models.bounds import describe_bound
from testerkit.models.names_and_units import project_names_and_units, resolve_unit
from testerkit.models.test_config import Limit, coerce_limit
from testerkit.prompts.core import PromptStoppedError


class VerifyFn(Protocol):
    """Signature of the ``verify`` fixture callable.

    Typing the fixture as this Protocol lets IDEs autocomplete
    ``verify("label", value, limit=..., characteristic=...)`` instead of
    showing ``Any``.

    **Verbs separate cleanly**: ``verify`` judges scalars; ``observe``
    handles all shapes (routing + URI). To capture an artifact AND
    judge a metric, use both: ``observe("scope.cap", wf)`` to land the
    capture in ChannelStore — the resulting URI is written to the
    outputs IO entry under the name ``scope.cap`` (role ``output``) — then
    ``verify("overshoot", overshoot(wf), Limit(...))`` to judge the
    scalar metric. The artifact is queryable via
    ``FieldRef.output("scope.cap")`` in a ``parametric`` or
    ``histogram`` call (EAV join on role + name) — by data presence,
    not a flat ``out_<name>`` column (design doc §7).
    """

    def __call__(
        self,
        name: str,
        value: float | int | None,
        limit: Limit | dict[str, Any] | None = ...,
        characteristic: str | None = ...,
        namespace: str | None = ...,
        unit: str | None = ...,
        connection: Connection | None = ...,
    ) -> Measurement: ...


class MeasureFn(Protocol):
    """Signature of the ``measure`` fixture callable.

    The record-only peer of :class:`VerifyFn` — records a value with
    :attr:`Outcome.DONE` and no pass/fail judgment. Same row primitive
    underneath as ``verify``; the only difference is that ``measure``
    never judges and never raises on a missing limit.
    """

    def __call__(
        self,
        name: str,
        value: float | int | None,
        limit: Limit | dict[str, Any] | None = ...,
        characteristic: str | None = ...,
        namespace: str | None = ...,
        unit: str | None = ...,
        connection: Connection | None = ...,
    ) -> Measurement: ...


LimitsFn = Mapping[str, Limit]
"""Type alias for the ``limits`` fixture — a read-only ``name → Limit`` map."""


class LimitFailure(AssertionError):
    """Raised when a ``verify`` measurement falls outside its limit.

    Subclasses :class:`AssertionError` so ``pytest.raises(AssertionError)``
    still matches. Exposes structured fields for downstream tooling.
    """

    def __init__(
        self,
        *,
        name: str,
        value: float | None,
        limit: Limit,
        uut_pin: str | None = None,
        spec_ref: str | None = None,
    ) -> None:
        self.name = name
        self.value = value
        self.limit = limit
        self.uut_pin = uut_pin
        self.spec_ref = spec_ref
        super().__init__(self._format())

    def _format(self) -> str:
        unit = f" {self.limit.unit}" if self.limit.unit else ""
        limit = self.limit
        words = describe_bound(
            limit.low,
            limit.high,
            limit.comparator,
            limit.unit,
            "limit",
            nominal=limit.nominal,
            name=self.name,
        )
        lines = [f"{self.name} = {self.value}{unit} fails {words}"]
        trailer: list[str] = []
        if self.uut_pin:
            trailer.append(f"pin: {self.uut_pin}")
        if self.spec_ref:
            trailer.append(f"spec: {self.spec_ref}")
        if trailer:
            lines.append("  " + "    ".join(trailer))
        return "\n".join(lines)


class EmptyReading(Exception):
    """Raised when ``verify`` is given no value (``None``): nothing could be judged.

    Not an :class:`AssertionError`: the step is errored, not failed.
    """

    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(
            f"verify({name!r}, ...) got no value (None), so nothing could be judged. Check that "
            "the function or driver call that reads it returns a value, and that a mocked "
            "instrument has a mock value for it."
        )


class _Refusal(pytest.fail.Exception):
    """A ``pytest.fail`` of TesterKit's own: the test is used wrong, not the unit at fault."""


# Recorded messages and pytest's output name the class, so it reads as pytest's own.
_Refusal.__name__ = _Refusal.__qualname__ = "Failed"
_Refusal.__module__ = "builtins"


def refuse(reason: str) -> NoReturn:
    """Fail the test as ``pytest.fail(reason, pytrace=False)`` does, but record it errored.

    TesterKit calls this, never ``pytest.fail``, which in a test means a failed unit.
    """
    __tracebackhide__ = True
    raise _Refusal(reason, pytrace=False)


# Where pytest calls ``pytest.fail`` for a check the test wrote, by module and function. Everything
# else it fails is a complaint about how the test is written.
_PYTEST_CHECKS = frozenset(
    {
        ("_pytest.raises", "__exit__"),  # raises, RaisesGroup (pytest 8.4 and later)
        ("_pytest.python_api", "raises"),  # the call form, before 8.4
        ("_pytest.python_api", "__exit__"),  # the with block, before 8.4
        ("_pytest.recwarn", "__exit__"),  # warns, deprecated_call
        ("_pytest.unittest", "addUnexpectedSuccess"),
    }
)


def _raised_by_a_tool(exc: BaseException) -> bool:
    """Whether ``pytest.fail`` was called by pytest for something other than a check of the
    test's, or by the pytest-timeout plugin, whose timeout is errored (Y320)."""
    tb, module, function = exc.__traceback__, "", ""
    while tb is not None:
        name = tb.tb_frame.f_globals.get("__name__", "")
        if name != "_pytest.outcomes":  # where ``pytest.fail`` itself is
            module, function = name, tb.tb_frame.f_code.co_name
        tb = tb.tb_next
    if module == "pytest_timeout":
        return True
    return module.startswith("_pytest.") and (module, function) not in _PYTEST_CHECKS


def is_failed_check(exc: BaseException) -> bool:
    """Whether *exc*, raised in a test, says the unit failed: a check the test wrote that does
    not hold, such as a false ``assert``, the test's own ``pytest.fail`` or an expected error
    that is missing (``pytest.xfail``, a subclass of ``pytest.fail``'s, is none)."""
    if isinstance(exc, AssertionError):
        return True
    if not isinstance(exc, pytest.fail.Exception):
        return False
    if isinstance(exc, _Refusal | pytest.xfail.Exception):
        return False
    return not _raised_by_a_tool(exc)


def exception_message(exc: BaseException) -> str | None:
    """The message a record keeps when *exc* ended it, or ``None`` when it keeps none.

    A failure judged by limits keeps none (its measurements explain it). An assertion's
    or a stopped prompt's own text is kept as written, as is an instrument identity mismatch
    or a failed instrument connect (the run message is the same text), as is a step's time-out
    text; any other exception reads
    ``ExcType: message`` (never the traceback).
    """
    if isinstance(exc, LimitFailure):
        return None
    if isinstance(
        exc, (AssertionError, PromptStoppedError, IdentityMismatch, ConnectFailure, StepTimeout)
    ):
        return str(exc) or None
    text = str(exc)
    name = type(exc).__name__
    return f"{name}: {text}" if text else name


def stated_reason(exc: BaseException) -> str | None:
    """The message a step keeps for the exception that ended it: a skip's reason as
    written, otherwise :func:`exception_message`."""
    if isinstance(exc, pytest.skip.Exception):
        return str(exc) or None
    return exception_message(exc)


def exception_outcome(exc: BaseException) -> Outcome:
    """The outcome of a step that *exc* ended."""
    if isinstance(exc, pytest.skip.Exception):
        return Outcome.SKIPPED
    if is_failed_check(exc):
        return Outcome.FAILED
    if isinstance(exc, PromptStoppedError | KeyboardInterrupt):
        return Outcome.TERMINATED
    return Outcome.ERRORED


_NO_LIMIT_FIX = (
    "give it a limit (pass limit=, or set one in the sequence, a profile or a part "
    "characteristic), or write `{name}: null` under limits to record it without judging"
)


def _require_limit(run_scope: Any, name: str) -> None:
    """Stop a ``verify`` with nothing set when the run's phase requires a limit."""
    requirement = run_requirement(run_scope, "verify_limit_configured")
    if requirement is None:
        return
    rules = run_scope.phase_rules
    phase = rules.phase if rules else run_scope.test_run.test_phase or "development"
    raise ConfigError(
        field=name,
        problem=(
            f"verify({name!r}, ...) has no limit, and phase {phase!r} has "
            f"{requirement.describe()}. {unjudging_band_note(name)}"
        ).rstrip(". "),
        fix=_NO_LIMIT_FIX.format(name=name),
    )


def _record_unjudged(run_scope: Any, name: str, value: Any, unit: str | None) -> Measurement:
    """Handle a ``verify`` with nothing set: the run's rules decide.

    A phase that requires ``verify_limit_configured`` stops the step (ERRORED, a
    configuration mistake); any other phase records the value unjudged (DONE) and warns
    once per measurement name for the run.
    """
    if name not in run_scope.unlimited_names:
        _require_limit(run_scope, name)
        run_scope.unlimited_names.add(name)
        limited = [key for key, limit in get_active_limits().items() if limit is not None]
        removed = get_removed_limits()
        near = did_you_mean(name, [*limited, *removed])
        state = "is null" if near in removed else "has a limit"
        hint = f"Did you mean {near!r}, which {state} under limits:? " if near else ""
        hint = unjudging_band_note(name) or hint
        warn(
            f"verify({name!r}, ...) has no limit, so it was recorded without judging. "
            f"{hint}{_NO_LIMIT_FIX.format(name=name)}",
            ConfigWarning,
            stacklevel=3,
        )
    return run_scope.measure(name, value, limit=None, unit=unit)


def _not_a_number(verb: str, name: str, value: Any) -> TypeError:
    """The error for a curve or another value that isn't one number."""
    if isinstance(value, (Waveform, XYData)):
        what = "a curve isn't a single number"
    else:
        what = f"{verb} takes a number, not {type(value).__name__}"
    return TypeError(
        f"{verb}({name!r}, ...): {what}; save it with `observe({name!r}, value)`, "
        f"or {verb} a number worked out from it."
    )


def _compute_outcome(value: float | None, limit: Limit) -> Outcome:
    """Compute the verify outcome for a value against a resolved limit.

    Pure function — returns the outcome instead of mutating a
    Measurement. Verify resolves the limit upfront, calls this to
    decide PASSED / FAILED / ERRORED, and passes the result to
    ``logger.measure(outcome=...)`` so the cascade and event fire
    once with the final value.

    ``None`` value → ERRORED (couldn't measure → can't judge).
    """
    if value is None:
        return Outcome.ERRORED
    return Outcome.PASSED if value in limit else Outcome.FAILED


class _LimitsMapping(Mapping[str, Limit]):
    """Read-only ``name → Limit`` view for the active test.

    ``limits[name]`` returns the resolved :class:`Limit` for ``name``,
    walking the same band-match-with-sibling-catch-all logic as
    ``logger.measure`` so ad-hoc assertions like
    ``assert v in limits["vout"]`` see the same band the measurement
    would. Raises ``KeyError`` when nothing is configured for ``name``,
    or when the resolved policy can't produce a Limit (characterization
    mode — record-only, no pass/fail check).
    """

    def __init__(self, configs: dict[str, Any]):
        self._configs = configs

    def __getitem__(self, key: str) -> Limit:
        from testerkit.execution._state import get_active_characteristic
        from testerkit.execution.sidecar import resolve_limit

        cfg = self._configs[key]
        resolved = resolve_limit(cfg, test_char=get_active_characteristic(), name=key)
        if resolved is None:
            raise KeyError(key)
        return resolved

    def __iter__(self):
        return iter(self._configs)

    def __len__(self) -> int:
        return len(self._configs)

    def __contains__(self, key: object) -> bool:
        return key in self._configs


def _warn_unknown_unit(verb: str, name: str, unit: str | None, *, limited: bool) -> None:
    """Warn about a unit in test code that TesterKit does not know, most often a typo.

    The reading is recorded with the unit as written. With a limit in the call (*limited*),
    which can't judge it, the step then errors. A unit in a config file is checked when the
    file loads, where it is an error."""
    if not unit:
        return
    try:
        resolve_unit(unit, project_names_and_units())
    except ConfigError as exc:
        # Name the test's own line, whichever form of the verb it called.
        level, frame = 1, inspect.currentframe()
        while frame is not None and frame.f_globals.get("__name__", "").startswith("testerkit."):
            level, frame = level + 1, frame.f_back
        after = ", and the limit can't judge it" if limited else ""
        warn(
            f"{verb}({name!r}): {exc.problem}; {exc.fix}. Recorded as written{after}.",
            ConfigWarning,
            stacklevel=level,
        )


def _at_connection(
    verb: str, name: str, connection: Connection | None, characteristic: str | None
) -> AbstractContextManager[None]:
    """What a reading taken with ``connection=`` runs under; nothing without one."""
    if connection is None:
        return nullcontext()
    if not isinstance(connection, Connection):
        raise TypeError(
            f"{verb}({name!r}): connection= takes a connection, from pins[...], "
            f"connections[...] or a loop over them, not {type(connection).__name__}."
        )
    return reading_at(connection.definition, characteristic)


def _perform_verify(
    name: str,
    value: float | int | None,
    limit: Limit | dict[str, Any] | None = None,
    characteristic: str | None = None,
    namespace: str | None = None,
    unit: str | None = None,
    connection: Connection | None = None,
) -> Measurement:
    """The actual verify implementation. Called by both
    :meth:`Context.verify` (the method form) and the bare ``verify``
    pytest fixture (the callable form). Resolves the active logger
    via the usual ContextVar chain — no runner-specific arguments
    needed.

    The two shapes — method on Context and bare callable — share
    this one body so the verb behaves identically regardless of which
    surface the test author reaches for. Symmetric with
    :meth:`Context.observe` / the bare ``observe`` fixture.

    **Verbs are separate**:

    * ``verify`` is **judgment-bearing** — it takes a scalar and a
      limit, decides PASSED / FAILED / ERRORED, and raises on FAIL or ERRORED.
      Non-scalar values raise :class:`TypeError` pointing at
      ``observe``.
    * ``observe`` handles **all shapes** — scalar / array / Waveform /
      blob. Non-scalars route to the right store; the resulting URI
      lands in the output IO entry under ``<name>`` for downstream
      query via ``role='output' AND name=<name>`` (design doc §7).

    To capture an artifact AND judge a metric in the same step::

        # URI lands in the outputs IO entry under name "scope.ch1.capture" (role "output")
        observe("scope.ch1.capture", wf)
        verify("overshoot", overshoot(wf), Limit(low=0, high=0.5))

    The artifact is queryable via ``FieldRef.output("scope.ch1.capture")``
    in ``parametric`` / ``histogram`` (EAV join on role + name) — by data
    presence, not a flat ``out_scope_ch1_capture`` column.
    """
    # A missed limit or an empty reading is the test's result: hide this frame from pytest.
    __tracebackhide__ = True
    refuse_in_fixture(name, namespace)
    # Item 16: namespace= prefix sugar. The effective name (used for
    # limit lookup, measurement_name on the row, and the outputs IO entry
    # key) is "{namespace}.{name}". Pure opt-in.
    if namespace:
        name = f"{namespace}.{name}"
    note_asked(name)

    from testerkit.execution._state import (
        get_active_vector_params,
        get_current_run_scope,
        get_limit_failures,
        pushed_active_characteristic,
    )
    from testerkit.execution.run_scope import _resolve_measurement_limit, check_one_unit

    run_scope = get_current_run_scope()
    if run_scope is None:
        raise RuntimeError(
            "verify() called without an active TesterKit run scope — "
            "is a TesterKit runner plugin installed?"
        )

    # Verb-semantic guard: ``verify`` is judgment-bearing and operates
    # on numeric scalars. Non-scalar values belong to ``observe`` —
    # raise a clear error pointing the caller at the right verb rather
    # than silently routing the value to a store. Keeps the verbs
    # clean: observe = "stash this"; verify = "judge this number."
    if isinstance(value, str):
        raise TypeError(
            f"verify({name!r}, ...): verify takes a number, not text ({value!r}). "
            f"Check it with `assert`, or record it with `observe({name!r}, value)`."
        )
    if value is not None and not isinstance(value, (int, float)):
        raise _not_a_number("verify", name, value)

    # Accept dict literals at the call site (shared with ``logger.measure``).
    limit_obj = coerce_limit(limit)

    # The reading's unit is the call's: `unit=`, else the unit of the limit in the call, also
    # when a file replaces that limit (Y306).
    reading_unit = unit or (limit_obj.unit if limit_obj else None) or None
    if unit and limit_obj is not None and not limit_obj.unit:
        limit_obj = limit_obj.model_copy(update={"unit": unit})
    _warn_unknown_unit(
        "verify",
        name,
        unit or (limit_obj.unit if limit_obj else None),
        limited=limit_obj is not None,
    )

    # Resolve limit + record under the same ``characteristic`` context
    # so the limit chain and auto-traceability both see the override.
    char_ctx = (
        pushed_active_characteristic(characteristic)
        if characteristic is not None
        else nullcontext()
    )

    # A limit in the call is a default: a sequence or profile that states one for this name
    # replaces it whole, and its ``null`` removes it.
    if name in get_file_limits():
        limit_obj = None

    with char_ctx, _at_connection("verify", name, connection, characteristic):
        effective_limit = None
        removed = limit_obj is None and name in get_removed_limits()
        if not removed:
            try:
                if limit_obj is not None:
                    check_limit_can_judge(limit_obj, f"the limit of verify({name!r}, ...)")
                effective_limit = _resolve_measurement_limit(
                    name,
                    inline_any=False,
                    low=None,
                    high=None,
                    nominal=None,
                    comparator=None,
                    limit=limit_obj,
                    unit=None,
                )
                if effective_limit is not None:
                    check_one_unit(name, reading_unit, value, effective_limit)
                    effective_limit = limit_in_unit(effective_limit, reading_unit)
            except ConfigError as exc:
                # recorded, then raised
                run_scope.measure(name, value, unit=reading_unit, refused=exc)
        if effective_limit is not None:
            outcome = _compute_outcome(
                float(value) if value is not None else None,
                effective_limit,
            )
            measurement = run_scope.measure(
                name, value, limit=limit_obj, outcome=outcome, unit=reading_unit
            )
        elif value is None:
            # No value is an error whether or not there is a limit (Y242).
            if not removed:
                _require_limit(run_scope, name)
            outcome = Outcome.ERRORED
            measurement = run_scope.measure(
                name, None, limit=None, outcome=outcome, unit=reading_unit
            )
        elif removed:
            # An explicit ``null``: recorded, not judged, DONE, in any phase (Y124); it also
            # keeps the part's characteristic limit from applying.
            return run_scope.measure(name, value, limit=None, unit=reading_unit)
        else:
            return _record_unjudged(run_scope, name, value, reading_unit)

    if outcome == Outcome.ERRORED:
        raise EmptyReading(name)  # an error, so it ends a vectors loop too (Y218 (201))
    if outcome == Outcome.FAILED:
        failure = LimitFailure(
            name=name,
            value=measurement.value,
            limit=effective_limit,  # pyright: ignore[reportArgumentType]  # judged
            uut_pin=measurement.uut_pin,
            spec_ref=measurement.spec_ref,
        )
        collected = get_limit_failures()
        if collected is None:
            raise failure
        # The runner raises it once the loop that collects failures is done.
        collected.append(
            (dict(get_active_vector_params()), failure.with_traceback(_traceback_to_here()))
        )
    return measurement


def _traceback_to_here() -> TracebackType | None:
    """The traceback an exception raised by the caller would show, for one raised later."""
    here = inspect.currentframe()
    frame = here.f_back if here is not None else None
    traceback: TracebackType | None = None
    while frame is not None:
        traceback = TracebackType(traceback, frame, frame.f_lasti, frame.f_lineno)
        frame = frame.f_back
    return traceback


def build_verify_callable() -> VerifyFn:
    """Construct the runner-neutral ``verify`` callable.

    Each runner adapter wraps this with its native fixture/decorator
    primitive (e.g. ``@pytest.fixture`` in :mod:`testerkit.pytest_plugin`).
    The callable delegates to :func:`_perform_verify` so the method
    form (``Context.verify``) and the bare-callable form share one
    implementation.
    """
    return _perform_verify


def _perform_measure(
    name: str,
    value: float | int | None,
    limit: Limit | dict[str, Any] | None = None,
    characteristic: str | None = None,
    namespace: str | None = None,
    unit: str | None = None,
    connection: Connection | None = None,
) -> Measurement:
    """The actual measure implementation — ``verify`` minus the judgment.

    Records one measurement row with :attr:`Outcome.DONE` (the
    recorder semantic — "ran, no judgment") and never raises on a
    missing limit. Called by both :meth:`Context.measure` (the method
    form) and the bare ``measure`` pytest fixture (the callable form),
    so the verb behaves identically regardless of which surface the
    test author reaches for — symmetric with :func:`_perform_verify`.

    Resolves the active logger via the usual ContextVar chain, so it
    needs no harness reference and works in pytest-native tests and
    programmatic paths alike. The limit, when passed, is recorded on
    the row (so analysis sees the active band) but never evaluated —
    use :func:`_perform_verify` to judge.
    """
    __tracebackhide__ = True
    refuse_in_fixture(name, namespace)
    # namespace= prefix sugar — same rule as verify / observe.
    if namespace:
        name = f"{namespace}.{name}"
    from testerkit.execution._state import (
        get_current_run_scope,
        pushed_active_characteristic,
    )

    run_scope = get_current_run_scope()
    if run_scope is None:
        raise RuntimeError(
            "measure() called without an active TesterKit run scope — "
            "is a TesterKit runner plugin installed?"
        )

    if isinstance(value, (Waveform, XYData)):
        raise _not_a_number("measure", name, value)

    # Accept dict literals at the call site (shared with ``verify``).
    limit_obj = coerce_limit(limit)
    _warn_unknown_unit(
        "measure",
        name,
        unit or (limit_obj.unit if limit_obj else None),
        limited=limit_obj is not None,
    )
    char_ctx = (
        pushed_active_characteristic(characteristic)
        if characteristic is not None
        else nullcontext()
    )
    with char_ctx, _at_connection("measure", name, connection, characteristic):
        return run_scope.measure(name, value, limit=limit_obj, unit=unit)


def build_measure_callable() -> MeasureFn:
    """Construct the runner-neutral ``measure`` callable (record-only).

    The record-only peer of :func:`build_verify_callable`. Each runner
    adapter wraps this with its native fixture primitive. The callable
    delegates to :func:`_perform_measure` so the method form
    (``Context.measure``) and the bare-callable form share one body.
    """
    return _perform_measure
