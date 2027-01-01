"""Test harness for vector-based test execution.

The TestHarness owns vectors, handles loop iteration, retry logic, prompting,
and measurement logging. It can be used directly (without pytest) or via
the pytest plugin fixtures.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, ItemsView, Iterator, Mapping, ValuesView
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any
from uuid import UUID

import pytest
from pydantic import ValidationError

from testerkit.config_errors import (
    ConfigError,
    did_you_mean,
    frames_to_caller,
    show_warning,
    warn,
    warn_unknown_name,
)
from testerkit.data.channels.models import StreamKey, waveform_channel_fields
from testerkit.data.channels.store import ChannelStore
from testerkit.data.events import OutputRecorded, VectorEnded, VectorStarted
from testerkit.data.models import (
    Measurement,
    Outcome,
    TestStep,
    TestVector,
    Waveform,
    _utcnow,
    escalate_outcome,
)
from testerkit.data.ref import (
    Latchable,
    classify_value,
    is_ref,
    parse_channel_uri,
    stream_uri,
)
from testerkit.execution._state import (
    get_active_characteristic,
    get_active_connection,
    get_active_fixture_definition,
    get_active_limits,
    get_active_part_context,
    get_active_station_config,
    get_active_test_characteristics,
    get_capture_method,
    get_channel_store,
    get_current_code_identity,
    get_current_context,
    get_current_run_scope,
    get_current_step,
    get_current_vector,
    in_test,
    no_active_resource_error,
    push_current_context,
    push_current_step,
    push_current_vector,
    reset_current_context,
    reset_current_step,
    reset_current_vector,
    resolve_session_id,
    set_current_run_scope,
    unclosed_route,
)
from testerkit.execution.connections import Connection
from testerkit.execution.fixture_phase import a_fixture_runs, refuse_in_fixture
from testerkit.execution.limits import check_limit_can_judge, limit_in_unit, refused_by_model
from testerkit.execution.run_scope import (
    _auto_traceability,
    _characteristic_to_save,
    _resolve_measurement_limit,
)
from testerkit.execution.sidecar import (
    check_one_unit,
    resolve_characteristic_limit,
    resolve_limit_config,
)
from testerkit.execution.step_timeout import StepTimeout
from testerkit.execution.vectors import Vector, expand_vectors
from testerkit.execution.verify import (
    LimitFailure,
    _perform_measure,
    _perform_verify,
    exception_message,
    exception_outcome,
    stated_reason,
)
from testerkit.instruments.locks import ResourceInUse
from testerkit.models.test_config import (
    Limit,
    MeasurementLimitConfig,
    PromptConfig,
    RetryConfig,
    numeric_nominal,
)
from testerkit.prompts import ask

_log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from testerkit.data.models import TestRun
    from testerkit.execution.run_scope import RunScope
    from testerkit.models.part import PartDefinition
    from testerkit.models.station import StationDefinition
    from testerkit.models.test_config import FixtureDefinition
    from testerkit.parts.context import PartContext


class _NoLimit(KeyError):
    """A name that ``limits`` has no limit for."""

    def __str__(self) -> str:
        return str(self.args[0])


class _Limits(Mapping[str, Limit]):
    """``context.limits`` and the ``limits`` fixture: each limit as ``verify`` would use it now.

    A name finds its limit wherever it is written, the part file included. Iterating lists the
    names written for the test. Only asking for a limit works it out, so listing, counting and
    comparing run no limit function.

    In a script, outside a test, a ``TestHarness``'s context gives the limits that
    ``harness.measure`` uses.
    """

    __slots__ = ("_context",)

    def __init__(self, context: Context) -> None:
        self._context = context

    def _harness(self) -> TestHarness | None:
        """The harness whose limits these are; none in a test, where ``verify`` judges."""
        return None if in_test() else self._context._harness

    def _resolve(self, name: str) -> Limit | None:
        harness = self._harness()
        if harness is not None:
            return harness._resolve_limit(name)
        return _resolve_measurement_limit(
            name,
            inline_any=False,
            low=None,
            high=None,
            nominal=None,
            comparator=None,
            limit=None,
            unit=None,
        )

    def _written(self) -> list[str]:
        harness = self._harness()
        if harness is None:
            return list(get_active_limits())
        vector = harness._current_vector
        of_vector = vector.get("_limits", {}) if vector else {}
        return list(dict.fromkeys([*harness._limits, *of_vector]))

    def __getitem__(self, name: str) -> Limit:
        limit = self._resolve(name)
        if limit is not None:
            return limit
        spec = get_active_part_context()
        known = [*self._written(), *(spec.part.characteristics if spec is not None else ())]
        text = f'No limit for "{name}".'
        close = None if name in known else did_you_mean(str(name), known)
        if close is not None:
            text += f' Did you mean "{close}"?'
        raise _NoLimit(text)

    # ``Mapping``'s own ``get`` and ``in`` would take a ``KeyError`` from a limit function to
    # mean that there is no limit.
    def get(self, name: str, default: Any = None) -> Any:
        limit = self._resolve(name)
        return default if limit is None else limit

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and self._resolve(name) is not None

    def __iter__(self) -> Iterator[str]:
        return iter(self._written())

    def __len__(self) -> int:
        return len(self._written())

    def _worked_out(self) -> dict[str, Limit]:
        found = {name: self._resolve(name) for name in self}
        return {name: limit for name, limit in found.items() if limit is not None}

    def items(self) -> ItemsView[str, Limit]:
        return self._worked_out().items()

    def values(self) -> ValuesView[Limit]:
        return self._worked_out().values()

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, _Limits):
            return NotImplemented
        return other._context is self._context

    # Not seen by a type checker, which would take it to mean that any attribute exists.
    if not TYPE_CHECKING:

        def __getattr__(self, name):
            if name == "for_characteristic":
                raise AttributeError(
                    "limits has no 'for_characteristic'; use {name: limit for name, limit in "
                    "limits.items() if limit.characteristic == id}"
                )
            return object.__getattribute__(self, name)


def attempt_broke(outcome: Outcome | None, exc_type: type[BaseException] | None = None) -> bool:
    """Whether an attempt, or a vector, broke: it is recorded errored (an empty reading too), or
    an error, a skip or a failed ``assert`` left it. A missed limit does not break it.

    ``context.changed``, retries and the recorded outcome all go by this.
    """
    if outcome == Outcome.ERRORED:
        return True
    return exc_type is not None and not issubclass(exc_type, LimitFailure)


class ChangeMemory:
    """What ``context.changed`` compares against, kept across the vectors of one test.

    A value is remembered only when the test asked about it. When a vector breaks (an error, a
    skip or a failed ``assert``; a missed limit does not count) every value it saw change is
    forgotten, so the setup it guards runs again.
    """

    def __init__(self) -> None:
        self._values: dict[str, Any] = {}
        # The keys this vector asked about: the value, and whether it had changed.
        self._asked: dict[str, tuple[Any, bool]] = {}
        # Each name that had a value in a vector so far, for the warning about one that never did.
        self.inputs: set[str] = set()
        self.outputs: set[str] = set()
        # Whether a vector has run to its end: before that, a later output can't be known.
        self.ran_through = False
        self.warned: set[tuple[str, str, int]] = set()

    def changed(self, key: str, value: Any) -> bool:
        differs = key not in self._values or self._values[key] != value
        self._asked[key] = (value, differs or self._asked.get(key, (None, False))[1])
        return differs

    def end_vector(self, *, broke: bool, cut_short: bool = False) -> None:
        self.ran_through = self.ran_through or not (broke or cut_short)
        for key, (value, differed) in self._asked.items():
            if broke and differed:
                self._values.pop(key, None)
            else:
                self._values[key] = value
        self._asked.clear()


class ConfiguredAfterReading(Exception):
    """Raised when ``context.configure`` comes after a reading in the same place: the
    reading was taken with the inputs as they were then (Y417)."""

    def __init__(
        self, key: str, value: Any, inputs: Mapping[str, Any], reading: tuple[str, str]
    ) -> None:
        name, how = reading
        when = f"when {name} was {how}"
        before = "Set it before the first reading, or use"
        if key not in inputs:
            said = f"{key} had no value {when}, so it can't be set to {value!r}"
        elif type(inputs[key]) is type(value) and repr(inputs[key]) == repr(value):
            said = f"{key} was {value!r} {when}, so it can't be set again"
        else:
            said = f"{key} was {inputs[key]!r} {when}, so it can't change to {value!r}"
            before = "Use"
        super().__init__(
            f"{said} in the same place.\n{before} a sweep to measure at several values."
            + (" A loop over connections is not a new place." if get_active_connection() else "")
        )


class _NotPassed:
    """No ``default`` was given; ``default=None`` is one."""

    def __repr__(self) -> str:
        return "None"


_NOT_PASSED: Any = _NotPassed()


class UnknownName(KeyError):
    """A name that ``context.inputs`` or ``context.outputs`` doesn't have."""

    def __str__(self) -> str:
        return str(self.args[0])


class _Values(Mapping[str, Any]):
    """``context.inputs`` or ``context.outputs``: the values as they are now, read-only."""

    __slots__ = ("_read", "_what")

    def __init__(self, read: Callable[[], dict[str, Any]], what: str) -> None:
        self._read = read
        self._what = what

    @property
    def _data(self) -> dict[str, Any]:
        return self._read()

    def __getitem__(self, name: str) -> Any:
        data = self._data
        if name in data:
            return data[name]
        text = f'"{name}" is not {self._what} of this test.'
        close = did_you_mean(str(name), [str(known) for known in data])
        if close is not None:
            text += f' Did you mean "{close}"?'
        run_scope = get_current_run_scope()
        if run_scope is not None and name in (
            run_scope._run_inputs if self._what == "an input" else run_scope._run_outputs
        ):
            text += (
                f' It is saved on the run (level="run"), which context.'
                f"{self._what.split()[1]}s doesn't find."
            )
        raise UnknownName(text)

    def get(self, name: str, default: Any = None) -> Any:
        return self._data.get(name, default)

    def __contains__(self, name: object) -> bool:
        return name in self._data

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def __repr__(self) -> str:
        return repr(self._data)


# What 0.7 called members of ``context``, and what to write now.
_RENAMED = {
    "params": "'inputs': context.inputs",
    "get_param": "'inputs': context.inputs.get(name, default)",
    "observations": "'outputs': context.outputs",
    "get_observation": "'outputs': context.outputs.get(name, default)",
    "get_limit": "'limits': context.limits.get(name)",
    "configure_all": "'configure': context.configure(name, value), once for each",
    "observe_all": "'observe': context.observe(name, value), once for each",
}


class Context:
    """Hierarchical context with scoped inheritance.

    Data set at parent level is inherited by children. Children can override
    parent values locally. This enables run → step → vector scoping:

    - **Run level**: Data visible to all steps and vectors
    - **Step level**: Data visible to all vectors in that step
    - **Vector level**: Data visible only to that vector

    The context provides semantic methods for data capture:
    - configure(): Record configuration/stimulus values (→ inputs IO entry)
    - observe(): Record measured context/observations (→ outputs IO entry)

    Example usage:
        def test_output_voltage(psu, dmm, temp_probe, context):
            # Log environmental observation
            context.observe("temp_probe.temperature", temp_probe.read())
            context.observe("temp_probe.humidity", temp_probe.read_humidity())

            # Configure stimulus (if not already from vector params)
            context.configure("psu.actual_voltage", psu.read_voltage())

            # THE measurement
            return dmm.measure_dc_voltage()

    Naming convention:
    - Spec conditions use bare names: temperature, load (match spec condition keys)
    - Implementation details use fixture prefix: psu.voltage, dmm.sample_count
    """

    def __init__(
        self,
        parent: Context | None = None,
        prev: Context | None = None,
        harness: TestHarness | None = None,
        channel_store: Any | None = None,
        session_id: UUID | None = None,
    ):
        """Initialize context with optional parent for inheritance.

        Args:
            parent: Parent context to inherit values from. If None, this is a root context.
            prev: Previous sibling context (for change detection across vectors).
            harness: TestHarness reference for accessing limits and other harness features.
            channel_store: Optional ChannelStore for direct writes of numeric data.
            session_id: Session this context belongs to. Required for blob observations
                (routed through FileStore.write which is session-scoped). Production
                paths pull from the active session; some test paths leave None.
        """
        self._parent = parent
        self._prev = prev
        self._changes: ChangeMemory | None = None
        self._harness = harness
        self._channel_store = channel_store
        # session_id: single resolution rule lives in
        # ``testerkit.execution._state.resolve_session_id`` so harness /
        # files.py / future call sites all share one precedence order
        # (explicit > harness > parent > active ContextVar).
        #
        # ``fallback_to_active`` is OFF here (the default). A freshly
        # constructed Context with no parent/harness/explicit session_id
        # MUST NOT silently inherit the ambient ContextVar — bare-Context
        # unit tests should resolve to None, not to whatever session the
        # surrounding pytest run happens to have wired. The opt-in path
        # is in ``testerkit.files.py:_resolve_session_id``, where
        # ``fallback_to_active=True`` is correct because ``files.write``
        # is a user-facing module-level surface and reading from the
        # active ContextVar is the documented contract there.
        resolved = resolve_session_id(session_id, harness=harness, parent=parent)
        self._session_id: UUID | None = resolved  # type: ignore[assignment]
        # Surface a debug log if the Context is fully unwired (no
        # session_id, no harness, no parent) — the only blob path
        # available is then raising RuntimeError at first observe(blob).
        # Production paths always populate session_id; this trips
        # only in bare-Context unit tests.
        if self._session_id is None and harness is None and parent is None:
            _log.debug(
                "Context constructed with session_id=None and no harness/parent. "
                "Blob observations (PIL.Image / bytes / Pydantic / ...) will raise "
                "at runtime. Pass session_id= explicitly to enable the blob path."
            )
        self._params: dict[str, Any] = {}
        # Keys written via ``configure()`` (NOT parametrize ``set_params``) — the
        # subset that may override a vector's seeded params at step end.
        self._configured: set[str] = set()
        # The last reading taken here, ``(name, "measured" or "observed")``: after one,
        # ``configure`` is an error. Recorded instrument calls are no reading.
        self._reading: tuple[str, str] | None = None
        self._observations: dict[str, Any] = {}
        # Kept apart from ``_observations``, which recorded instrument calls fill too.
        self._observed: dict[str, tuple[Any, str | None]] = {}
        # Optional engineering unit per configured / observed name.
        self._param_units: dict[str, str] = {}
        self._observation_units: dict[str, str] = {}
        self._observation_pins: dict[str, str] = {}
        # How each configured / observed name was captured, when not written by code.
        self._param_source_methods: dict[str, str] = {}
        self._observation_source_methods: dict[str, str] = {}
        # ``connections`` iterates :class:`FixtureConnection` objects the
        # test declares via ``testerkit_characteristics`` / ``testerkit_connections``
        # markers. Populated by the pytest-native plugin's
        # ``_testerkit_resolve_connections`` autouse fixture; ``None`` when
        # the test declares no spec/connections markers. Test body:
        # ``for _ in ctx.connections: ...`` — iterating pushes the
        # active :class:`FixtureConnection` into ``_active_connection_var``
        # so driver fixtures route and the logger stamps traceability.
        self.connections: Any = None
        # Where each stream stood when this place began, and the links that ``observe``
        # gave here, which get their count when it ends: name -> (store, stream, first
        # sample, vector).
        store = channel_store if channel_store is not None else get_channel_store()
        self._stream_starts: dict[StreamKey, int] = (
            store.next_offsets() if isinstance(store, ChannelStore) else {}
        )
        self._recordings: dict[str, tuple[ChannelStore, StreamKey, int, TestVector | None]] = {}

    def _link_recording(self, name: str, value: Any, run_only: bool) -> str:
        """The link to save for a channel recording given to ``observe``.

        In a step or vector, a link to a stream covers what was recorded there: it gets
        the first sample now and the number of samples when the step or vector ends.
        Elsewhere, and for a link to something recorded before, the link stays as given.
        """
        uri: str = value if isinstance(value, str) else value.uri
        self._recordings.pop(name, None)
        if run_only or get_current_step() is None or not uri.startswith("channel://"):
            return uri
        store = getattr(value, "store", None)
        key = getattr(value, "stream_key", None)
        if store is None or key is None:
            store = self._channel_store or get_channel_store()
            key = store.stream_of(uri) if isinstance(store, ChannelStore) else None
        if not isinstance(store, ChannelStore) or key is None:
            return uri
        first = self._stream_starts.get(key, 0)
        offset = parse_channel_uri(uri).sample_offset
        if offset is not None and offset < first:
            return uri  # recorded before this place
        if isinstance(value, str) and store.next_offsets().get(key, 0) <= first:
            return uri
        self._recordings[name] = (store, key, first, get_current_vector())
        return stream_uri(key, str(store.session_id), first)

    def _close_recordings(self) -> None:
        """Give each link of :meth:`_link_recording` its number of samples."""
        recordings, self._recordings = self._recordings, {}
        for name, (store, key, first, vector) in recordings.items():
            session = str(store.session_id)
            given = stream_uri(key, session, first)
            if self._observations.get(name) != given:
                continue  # another value took its place
            count = store.next_offsets().get(key, 0) - first
            link = stream_uri(key, session, first, count)
            self._observations[name] = link
            if vector is not None and vector.outputs.get(name) == given:
                vector.outputs[name] = link
            self._emit_observation(
                name,
                link,
                self._observation_units.get(name),
                self._observation_pins.get(name),
                self._observation_source_methods.get(name),
                vector=vector,
            )

    def _vector_outputs(self) -> dict[str, Any]:
        """:meth:`_outputs` without the links that are still open on a parent."""
        outputs = self._outputs()
        parent = self._parent
        while parent is not None:
            for name, (store, key, first, _) in parent._recordings.items():
                if outputs.get(name) == stream_uri(key, str(store.session_id), first):
                    del outputs[name]
            parent = parent._parent
        return outputs

    def _note_reading(self, name: str, how: str) -> None:
        """A value was measured or observed here (see :meth:`configure`)."""
        self._reading = (name, how)

    def _child(self) -> Context:
        """Create a child context that inherits from this one.

        Inherits ``harness``, ``channel_store``, and ``session_id``
        from the parent. Does NOT capture the current vector —
        observations called on the child use the active vector from
        ``get_current_vector()`` (the ContextVar) at observe-time.

        **Caveat for nested-context patterns**: if a child Context
        outlives a vector iteration (e.g., created inside a self-loop
        body and used after ``__next__`` rolls to the next vector),
        observations on the child mirror to whichever vector is
        currently on the ContextVar — which may be a different vector
        than the one the child was created in. For most patterns
        (child created and used within the same vector scope) this
        is fine. Cross-iteration child contexts are rare and the
        caller is responsible for ensuring vector scope matches.

        Returns:
            New Context with this context as parent.
        """
        child = Context(parent=self, harness=self._harness, channel_store=self._channel_store)
        child._changes = self._changes
        if self.connections is not None:
            child.connections = self.connections
        return child

    # -------------------------------------------------------------------------
    # Semantic API (preferred)
    # -------------------------------------------------------------------------

    @staticmethod
    def _writes_run_record(level: str | None) -> tuple[bool, bool]:
        """``(run_only, also_run)`` for a ``level=`` argument.

        ``level="run"`` writes the run record only. With no level, a call made before the first
        step (a session fixture, a conftest) writes the run record as well as this context.
        """
        if level not in (None, "run"):
            raise pytest.UsageError(f'level={level!r} is not allowed; use level="run"')
        scope = get_current_run_scope()
        if level == "run":
            if scope is None:
                raise RuntimeError('level="run" needs an active run')
            return True, False
        # "Before the first step" means a session fixture or a conftest: no step is open and no
        # per-test context is pushed yet. A function fixture's setup also runs with no step
        # open, but inside its test's context, so its values belong to that test.
        return False, (
            scope is not None and get_current_step() is None and get_current_context() is None
        )

    def configure(
        self,
        key: str,
        value: Any,
        *,
        unit: str | None = None,
        level: str | None = None,
    ) -> None:
        """Record a configuration/stimulus value (an input — role ``input``).

        It comes before the readings of its step or vector: after a ``verify``, ``measure``
        or ``observe`` there, it is an error, also with the same value.

        Use for commanded values, setpoints, and settings. The value lands on the record you
        are in: the step or vector record in a test, the run record in a session fixture or
        conftest before the first step. ``level="run"`` writes the run record from anywhere.

        Args:
            key: Parameter name (e.g., "psu.voltage", "temperature").
            value: The commanded value.
            unit: Optional engineering unit for this input (``"V"``, ``"Hz"``).
                Rides onto the vector's IO entry ``unit`` field → the EAV unit column.
            level: ``"run"`` to record on the run itself; the only non-default value.
        """
        source_method = get_capture_method()
        run_only, also_run = self._writes_run_record(level)
        if run_only or also_run:
            run_scope = get_current_run_scope()
            assert run_scope is not None
            run_scope.record_run_input(key, value, unit=unit, source_method=source_method)
        if run_only:
            return
        if self._reading is not None:
            __tracebackhide__ = True  # the error ends at the test's own line
            raise ConfiguredAfterReading(key, value, self._inputs(), self._reading)
        self._params[key] = value
        self._configured.add(key)
        if self._changes is not None:
            self._changes.inputs.add(key)
        if unit is not None:
            self._param_units[key] = unit
        if source_method is not None:
            self._param_source_methods[key] = source_method
        else:
            self._param_source_methods.pop(key, None)

    def observe(
        self,
        key: str,
        value: Any,
        *,
        namespace: str | None = None,
        unit: str | None = None,
        level: str | None = None,
    ) -> None:
        """Record an observation/measurement context (an output — role ``output``).

        The value lands on the record you are in (the step or vector record in a test, the run
        record before the first step); ``level="run"`` writes the run record from anywhere, and
        its observation event keeps the emitting step's path and carries ``level="run"``.

        Per §3 + §4 of the design doc, ``observe`` is a polymorphic
        intent verb — the author writes one call and the framework
        picks the store by value shape:

        - **scalar** (int/float/bool/str/None) → inline in
          ``_observations``; lands in the vector's outputs IO entry
          (role ``output``) directly.
        - **Waveform** → ChannelStore (item 6 verb-layer unpack:
          writes ``wf.Y`` as the array payload with
          ``sample_interval_seconds=wf.dt``); the outputs IO entry carries the
          ``channel://`` URI. **Caveat**: ``t0`` and
          ``Waveform.attributes`` have no row-level home in today's
          schema (open per design doc §15) — they're dropped with a
          ``RuntimeWarning`` when non-default. Use
          ``filestore.write(name, wf)`` if you need them preserved.
        - **numeric_array** (list/tuple/ndarray of bool/int/float/str
          leaves, plus dict struct shapes) → ChannelStore;
          the outputs IO entry carries the ``channel://`` URI.
        - **blob** (bytes/Path/PIL.Image/Pydantic/anything else) →
          FileStore via :func:`get_filestore().put`; the outputs IO entry
          carries the ``file://`` URI.
        - **URI string** (``channel://...`` / ``file://...``) → stamped
          as-is (no re-write).
        - **Sink handle** (``_ChannelSink`` from
          :func:`testerkit.channels.stream`, ``_BaseSink`` from
          :func:`testerkit.files.stream`, or any object satisfying the
          :class:`~testerkit.data.ref.Latchable` Protocol) → ``.uri``
          stamped as-is (no re-write — the sink already wrote its
          data).

        Args:
            key: Observation name (e.g., "temperature", "scope.waveform").
            value: The observed value (any of the four shapes above).
            namespace: Item 16 — optional prefix sugar. When set, the
                effective name becomes ``"{namespace}.{key}"``
                (e.g., ``observe("voltage", v, namespace="psu_under_test")``
                → effective name ``"psu_under_test.voltage"``). Pure
                opt-in; nothing automatic.

                **Scope (same on observe / verify / stream):** the
                prefix applies uniformly to (1) the effective key
                used for store resolution, (2) the channel_id
                (ChannelStore writes) or file artifact name (FileStore
                writes), and (3) the event payload's ``name``. It
                does NOT affect vector parameters, limit lookup keys,
                run-context fields, or any other namespace.
        """
        source_method = get_capture_method()
        # Item 16: namespace= prefix sugar. Applies uniformly to the
        # observations dict key, the channel_id (when written to
        # ChannelStore), the file artifact name (when written to
        # FileStore), and the OutputRecorded event's ``name``.
        run_only, _ = self._writes_run_record(level)
        full_key = f"{namespace}.{key}" if namespace else key
        if self._changes is not None:
            self._changes.outputs.add(full_key)
        if unit is not None:
            self._observation_units[full_key] = unit
        if source_method is not None:
            self._observation_source_methods[full_key] = source_method
        trace = _auto_traceability()
        if trace.get("uut_pin") is not None:
            self._observation_pins[full_key] = trace["uut_pin"]

        unclosed = unclosed_route(full_key, trace.get("fixture_connection"), takes_connection=False)
        self._save_observation(full_key, value, unit=unit, run_only=run_only)
        if unclosed is not None:
            raise unclosed

    def _save_observation(
        self, full_key: str, value: Any, *, unit: str | None, run_only: bool
    ) -> None:
        """Put the value of :meth:`observe` in the store that fits its shape."""
        if value is not None:
            # Reference latching (design doc §4): if the caller hands
            # us something that's already in a store — a URI string or
            # a handle exposing ``.uri`` — stamp the URI without
            # re-writing. Checked BEFORE shape dispatch so a ``str``
            # URI doesn't fall through to the scalar-stash path and a
            # sink handle doesn't get pickled as a blob.
            if is_ref(value):
                link = self._link_recording(full_key, value, run_only)
                self._stamp_observation(full_key, link, run_only=run_only)
                return
            if isinstance(value, Latchable):
                # Closed-sink check: a Latchable's ``.uri`` is stable
                # before / during / after the sink's write window, so
                # nothing prevents ``observe(name, sink)`` after the
                # sink has been ``.close()``d. The URI is technically
                # valid (file is on disk) but the sequencing is odd —
                # latching a closed sink usually means the test code
                # is shaped wrong (observe should usually come during
                # the write window, before close). Warn instead of
                # raising so a working pattern still works; lets
                # operators discover the issue without breaking flows.
                if getattr(value, "_closed", False):
                    warn(
                        f"observe({full_key!r}, sink): sink is already "
                        f"closed. The URI ({value.uri!r}) is still valid, "
                        "but latching a closed sink usually means observe() "
                        "was called after the ``with`` block exited — "
                        "consider moving observe() inside the with-block.",
                        RuntimeWarning,
                        stacklevel=3,
                    )
                link = self._link_recording(full_key, value, run_only)
                self._stamp_observation(full_key, link, run_only=run_only)
                return

            # Item 6: Waveform routes to ChannelStore via verb-layer
            # unpack. classify_value reports Waveform as ``blob`` (no
            # ``tolist``); the design doc §4 says channel-shaped, so we
            # route directly. Y → value; dt → sample_interval_seconds; t0 →
            # sampled_at; attributes → channel descriptor attributes.
            if isinstance(value, Waveform):
                fields = waveform_channel_fields(value, observe_key=full_key, unit=unit)
                if self._channel_store is not None:
                    uri = self._channel_store.write(
                        full_key,
                        run_id=self._current_run_id(),
                        **fields,
                    )
                    self._default_io_unit_from_channel(full_key)
                    self._stamp_observation(full_key, uri, run_only=run_only, stored="file")
                    return
                # No channel store wired (bare Context test): fall through
                # to the FileStore path; Waveform becomes a .npz blob.

            vtype = classify_value(value)
            if vtype in ("numeric_array", "channel"):
                if self._channel_store is None:
                    # Exhaustiveness: array/channel values without a
                    # ChannelStore would land in ``_observations`` as a
                    # raw list/ndarray and break parquet serialization
                    # at row-build time. Fail loud at the call site
                    # instead of writing garbage to the outputs IO entry.
                    raise RuntimeError(
                        f"observe({full_key!r}): value classified as "
                        f"{vtype!r} but no ChannelStore is wired on this "
                        "Context. Construct Context with a ``channel_store=``, "
                        "or run inside a pytest session / ``connect(...)`` "
                        "block that wires the ChannelStore ContextVar."
                    )
                uri = self._channel_store.write(
                    full_key, value, run_id=self._current_run_id(), unit=unit
                )
                self._default_io_unit_from_channel(full_key)
                self._stamp_observation(full_key, uri, run_only=run_only, stored="list")
                return
            # An empty list holds nothing to file, so it needs no session.
            empty = isinstance(value, (list, tuple)) and not value
            if vtype == "blob" and not (empty and self._session_id is None):
                # Item 3a — fixes half of the image-drop. Route blobs through
                # FileStore.write; stash the resulting URI in observations.
                # Pre-3a: blobs were silently stashed as raw values, never
                # written to disk except via the at-RunEnded materializer
                # _ref path (and the latter only when run materialization
                # actually ran — blobs were lost on crash).
                if self._session_id is None:
                    raise no_active_resource_error(
                        f"session_id (observing blob {full_key!r} of type {type(value).__name__})",
                        explicit_arg="session_id",
                    )
                # Lazy: data.files chain pulls PIL / serializers; only
                # paid when this blob path actually runs.
                from testerkit.data.files import get_filestore  # noqa: PLC0415

                uri = get_filestore().write(
                    name=full_key,
                    value=value,
                    session_id=str(self._session_id),
                )
                self._stamp_observation(full_key, uri, run_only=run_only, stored="file")
                return

        self._stamp_observation(full_key, value, run_only=run_only)

    def _default_io_unit_from_channel(self, key: str) -> None:
        """Default an observation's IO entry unit from the channel it routed to.

        Only fills when the author passed no explicit ``unit=`` — the channel
        descriptor is the single source of truth (set on first write, immutable
        per session), so the outputs IO entry carries the channel's unit
        without the author re-typing it.
        """
        if self._observation_units.get(key) is not None or self._channel_store is None:
            return
        ch_unit = self._channel_store.channel_unit(key)
        if ch_unit is not None:
            self._observation_units[key] = ch_unit

    def _warn_if_observed_again(
        self, key: str, value: Any, *, run_only: bool, stored: str | None
    ) -> None:
        """Warn when this place already has another value of *key*: the last one wins (Y338).

        A place is the run, or the step or vector: each has its own context. *stored* says
        what ``observe`` wrote this time (``"list"`` or ``"file"``, a trace included).
        """
        run_scope = get_current_run_scope()
        step = get_current_step()
        at_run = run_only or self._writes_run_record(None)[1]
        if at_run and run_scope is not None:
            seen = run_scope.observed.setdefault("run", {})
        elif run_scope is not None and step is not None and get_current_context() is None:
            # A class or module fixture: its context outlives the step.
            seen = run_scope.observed.setdefault(str(step.id), {})
        else:
            seen = self._observed
        unit = self._observation_units.get(key)
        previous = seen.get(key)
        seen[key] = (value, unit)
        if previous is None:
            return
        before, before_unit = previous
        # NaN is the one value that differs from itself.
        same = type(before) is type(value) and (before == value or (before != before))
        if same and before_unit == unit:
            return
        place = "the run" if at_run else step.name if step is not None else "the test"
        if is_ref(value):
            owner = "the run" if at_run else "the test"
            what = f"both are stored, and {owner} links only to the second"
        else:
            what = f"{before!r} was replaced by {value!r}"
        # A stream holds samples: not the advice for a trace or a file.
        stream_too = stored == "list" or not is_ref(value)
        advice = "To keep both, use two names"
        if stream_too:
            advice += f', or stream("{key}", value) for many values'
        warn(
            f"{key!r} was observed twice in {place}: {what}.\n{advice}.",
            stacklevel=frames_to_caller(),
        )

    def _stamp_observation(
        self, key: str, value: Any, *, run_only: bool = False, stored: str | None = None
    ) -> None:
        """Persist an observation to ``_observations`` AND mirror to the active vector.

        The mirror is what makes output IO entries land on the parquet
        vector row at row-build time. ``build_output_columns`` (in
        ``_row_helpers``) reads from ``vector.outputs``, not
        ``Context._observations``; without the mirror, every outputs IO
        entry was empty when a measurement was emitted mid-test-body
        (before vector teardown could snapshot from the context).

        **Mirror caveat — observations outside a vector scope are
        parquet-invisible.** This method reads ``get_current_vector()``
        from the ContextVar. When that returns ``None`` (called before
        ``pytest_runtest_call`` opens a step, in a session-scoped
        helper that runs before any test body, or interactively
        without a TestHarness vector pushed), the observation is
        stashed on ``self._observations`` but NEVER lands on a
        ``TestVector.outputs`` dict — and so never reaches the
        parquet outputs IO entry. Production pytest tests and
        ``TestHarness.run_vector(...)`` are inside a vector scope by
        construction; non-standard test patterns (observations in
        autouse fixtures, helpers called before the step opens) lose
        observations silently. Document this in any test helper that
        wraps observations.
        """
        self._warn_if_observed_again(key, value, run_only=run_only, stored=stored)
        run_scope = get_current_run_scope()
        if run_scope is not None and (run_only or get_current_step() is None):
            run_scope.record_run_output(
                key,
                value,
                unit=self._observation_units.get(key),
                pin=self._observation_pins.get(key),
                source_method=self._observation_source_methods.get(key),
            )
            if run_only:
                self._emit_observation(
                    key,
                    value,
                    self._observation_units.get(key),
                    self._observation_pins.get(key),
                    self._observation_source_methods.get(key),
                    run_level=True,
                )
                return
        self._observations[key] = value
        # Before the first step it is the run's; in a fixture it is a note about the setup.
        if not self._writes_run_record(None)[1] and not a_fixture_runs():
            self._note_reading(key, "observed")
        vec = get_current_vector()
        # Defensive ``getattr``: production paths always push TestVector
        # (logger.start_step, harness.run_vector, _VectorIterator) so the
        # mirror lands; the guard tolerates duck-typed test fakes that
        # only expose ``index``/``retry`` for the emit_observation event.
        vec_obs = getattr(vec, "outputs", None)
        if isinstance(vec_obs, dict):
            vec_obs[key] = value
        unit = self._observation_units.get(key)
        vec_obs_units = getattr(vec, "observation_units", None)
        if unit is not None and isinstance(vec_obs_units, dict):
            vec_obs_units[key] = unit
        pin = self._observation_pins.get(key)
        vec_obs_pins = getattr(vec, "observation_pins", None)
        if pin is not None and isinstance(vec_obs_pins, dict):
            vec_obs_pins[key] = pin
        source_method = self._observation_source_methods.get(key)
        vec_obs_sources = getattr(vec, "observation_source_methods", None)
        if source_method is not None and isinstance(vec_obs_sources, dict):
            vec_obs_sources[key] = source_method
        self._emit_observation(key, value, unit, pin, source_method)

    def _current_run_id(self) -> UUID | None:
        """Pull the active run_id from the active RunScope ContextVar.

        Returned by :meth:`stream` / :meth:`observe` / :meth:`verify`
        write callers so ChannelStore can stamp the right run context
        on ``ChannelStarted`` / ``ChannelEnded`` lifecycle events.
        Returns ``None`` when called outside a run (interactive
        bringup, daemon-driven writes, bare unit tests).
        """
        run_scope = get_current_run_scope()
        return getattr(getattr(run_scope, "test_run", None), "run_id", None)

    def _emit_observation(
        self,
        key: str,
        value: Any,
        unit: str | None = None,
        uut_pin: str | None = None,
        source_method: str | None = None,
        *,
        run_level: bool = False,
        vector: TestVector | None = None,
    ) -> None:
        """Emit an ``OutputRecorded`` event for the value that landed in ``_observations``.

        Item 4 in the v0.2.0 data-architecture lift. Pre-item-4 the
        observe path was silent on the event timeline; subscribers
        couldn't see captures. After item 4, each observe call
        produces exactly one ``OutputRecorded`` event with the value
        (or claim URI) plus step/vector context pulled from the
        active ContextVars.

        Skips emit silently when there's no active logger /
        event_log / session — observe() should still work outside
        an event-logged context (e.g., bare unit tests of Context).
        Emits a debug log so the no-emit case is visible to anyone
        debugging "I called observe() but nothing appeared on the
        timeline."
        """
        if self._session_id is None:
            _log.debug(
                "Observation %r not emitted: Context.session_id is None "
                "(value still stashed in Context._observations and mirrored to "
                "active vector). Construct Context inside a session "
                "(pytest fixture or connect()) for event-timeline visibility.",
                key,
            )
            return
        run_scope = get_current_run_scope()
        if run_scope is None or run_scope.event_log is None:
            _log.debug(
                "Observation %r not emitted: no active RunScope / event_log. "
                "Run inside a run-scope context to land observations on the event timeline.",
                key,
            )
            return
        event_log = run_scope.event_log

        # Pull step/vector context from active ContextVars; defaults
        # are fine when called outside a step/vector (defensive).
        # A run-level value keeps the emitting step's path and is marked ``level="run"``; the
        # accumulator folds it into the run record only.
        step = get_current_step()
        vector = None if run_level else vector or get_current_vector()
        run_scope.announce_vector(vector)
        run_id = getattr(getattr(run_scope, "test_run", None), "run_id", None)

        event_log.emit(
            OutputRecorded(
                session_id=self._session_id,
                run_id=run_id,
                step_name=getattr(step, "name", "") if step else "",
                step_index=run_scope._current_step_index,
                step_path=getattr(step, "step_path", "") if step else "",
                # Ambient (no active vector) → vector_index NULL, mirroring
                # measure(): an observation with no owning condition point is
                # step-scope, NOT a fake vector 0 (which would collide with an
                # in-body loop's real vector 0 — Bug 3, for observe()).
                vector_index=vector.index if vector is not None else None,
                retry=getattr(vector, "retry", 0) if vector else 0,
                name=key,
                value=value,
                unit=unit,
                uut_pin=uut_pin,
                source_method=source_method,
                level="run" if run_level else None,
            )
        )

    def _emit_vector_started(self) -> None:
        """Emit a ``VectorStarted`` for the active in-body loop vector (Mode 2).

        Call after the iteration's :class:`TestVector` is pushed onto the active
        ContextVars, so step/vector context resolves to this iteration. No-op
        outside a run scope (bare Context unit tests). Resolution mirrors
        :meth:`_emit_observation` so in-body vectors land on the same timeline.

        ``vector_retry`` is sourced here as the 0-based occurrence ordinal of
        this step's ``vector_index`` across the whole run, via the
        session-scoped :meth:`RunScope.next_vector_occurrence` counter. Because
        the counter survives pytest reruns, it counts in-body ``testerkit_retry``
        re-executions AND outer item reruns alike. The ordinal is written back
        onto the active :class:`TestVector` so the matching ``VectorEnded`` and
        any nested ``MeasurementRecorded`` (which read ``vector.retry``) carry
        the identical value — keeping the vector key consistent across events.
        """
        if self._session_id is None:
            return
        run_scope = get_current_run_scope()
        if run_scope is None:
            return
        event_log = run_scope.event_log
        if event_log is None:
            return
        step = get_current_step()
        vector = get_current_vector()
        run_id = getattr(getattr(run_scope, "test_run", None), "run_id", None)
        step_path = getattr(step, "step_path", "") if step else ""
        vector_index = getattr(vector, "index", 0) if vector else 0
        # The outer (class-level) vector this step's method runs inside.
        enc = run_scope._step_enclosing[-1] if run_scope._step_enclosing else None
        vector_outer_index: int | None = enc.index if enc is not None else None
        step_target = getattr(step, "step_target", None) if step else None
        occurrence = run_scope.next_vector_occurrence(
            step_path, step_target, vector_outer_index, vector_index
        )
        if vector is not None:
            vector.retry = occurrence
        # Inputs from the LIVE context (flattened chain) — the same view the test
        # holds — not a copy off the vector, so every logged input matches reality.
        ctx = get_current_context()
        vs_inputs = (
            {k: v for k, v in ctx._inputs().items() if not str(k).startswith("_")}
            if ctx is not None
            else (dict(vector.inputs) if vector is not None else {})
        )
        event_log.emit(
            VectorStarted(
                session_id=self._session_id,
                run_id=run_id,
                step_name=getattr(step, "name", "") if step else "",
                step_index=run_scope._current_step_index,
                step_path=step_path,
                vector_index=vector_index,
                vector_outer_index=vector_outer_index,
                retry=occurrence,
                step_retry=getattr(step, "retry", 0) if step else 0,
                inputs=vs_inputs,
                input_units=dict(vector.param_units) if vector is not None else {},
                step_target=getattr(step, "step_target", None) if step else None,
            )
        )

    def _defer_vector_end(self, child: Context, vector: TestVector) -> None:
        """Hold a ``VectorEnded`` for an iteration the loop body left by raising.

        The iterator closes before the runner stamps the call outcome, so the
        vector still has no outcome then. :meth:`_emit_deferred_vector_end`
        emits it once the outcome is stamped.
        """
        self._deferred_vector_end = (child, vector)

    @contextmanager
    def _resume_deferred_vector(self) -> Iterator[None]:
        """Re-enter the iteration a raising loop body left, then emit its ``VectorEnded``.

        Inside the block the vector is current again, so the runner's outcome
        stamp lands on it; on exit the held event goes out with that outcome.
        No-op when nothing is held.
        """
        pending = getattr(self, "_deferred_vector_end", None)
        if pending is None:
            yield
            return
        self._deferred_vector_end = None
        child, vector = pending
        ctx_token = push_current_context(child)
        vec_token = push_current_vector(vector)
        try:
            yield
            child._emit_vector_ended()
        finally:
            reset_current_vector(vec_token)
            reset_current_context(ctx_token)

    def _emit_vector_ended(self) -> None:
        """Emit a ``VectorEnded`` for the active in-body loop vector (Mode 2).

        Call before the iteration's ContextVars are reset. Pulls the vector's
        outcome and observations from the active :class:`TestVector`.
        """
        self._close_recordings()
        if self._session_id is None:
            return
        run_scope = get_current_run_scope()
        if run_scope is None:
            return
        event_log = run_scope.event_log
        if event_log is None:
            return
        step = get_current_step()
        vector = get_current_vector()
        run_id = getattr(getattr(run_scope, "test_run", None), "run_id", None)
        outcome = getattr(vector, "outcome", None) if vector is not None else None
        enc = run_scope._step_enclosing[-1] if run_scope._step_enclosing else None
        vector_outer_index: int | None = enc.index if enc is not None else None
        # Live context (flattened) — captures in-body configure() applied during
        # this iteration, unlike a stale copy off the vector.
        ctx = get_current_context()
        ve_inputs = (
            {k: v for k, v in ctx._inputs().items() if not str(k).startswith("_")}
            if ctx is not None
            else (dict(vector.inputs) if vector is not None else {})
        )
        # Units mirror the values merge above: the vector's own units (almost
        # always empty in production — nothing seeds ``vector.param_units`` /
        # ``observation_units`` except the live-context sync below and
        # ``observe()``'s own real-time mirror into the vector) plus whatever
        # the live context picked up via ``configure(..., unit=)`` /
        # ``observe(..., unit=)`` during this iteration.
        input_units = {**(dict(vector.param_units) if vector is not None else {})}
        output_units = {**(dict(vector.observation_units) if vector is not None else {})}
        input_sources = {**(dict(vector.param_source_methods) if vector is not None else {})}
        output_sources = {**(dict(vector.observation_source_methods) if vector is not None else {})}
        if ctx is not None:
            input_units.update(ctx._configured_units)
            output_units.update(ctx._observed_units)
            input_sources = ctx._merged_param_source_methods
            output_sources.update(ctx._observed_source_methods)
        event_log.emit(
            VectorEnded(
                session_id=self._session_id,
                run_id=run_id,
                step_name=getattr(step, "name", "") if step else "",
                step_index=run_scope._current_step_index,
                step_path=getattr(step, "step_path", "") if step else "",
                vector_index=getattr(vector, "index", 0) if vector else 0,
                vector_outer_index=vector_outer_index,
                retry=getattr(vector, "retry", 0) if vector else 0,
                step_retry=getattr(step, "retry", 0) if step else 0,
                outcome=outcome.value if outcome is not None else None,
                message=getattr(vector, "message", None) if vector is not None else None,
                inputs=ve_inputs,
                outputs=dict(vector.outputs) if vector is not None else {},
                input_units=input_units,
                output_units=output_units,
                output_pins=dict(vector.observation_pins) if vector is not None else {},
                input_source_methods=input_sources,
                output_source_methods=output_sources,
                step_target=getattr(step, "step_target", None) if step else None,
            )
        )

    def stream(
        self,
        name: str,
        sample: Any,
        *,
        namespace: str | None = None,
        unit: str | None = None,
        instrument_role: str = "",
        instrument_channel: str = "",
        uut_pin: str = "",
    ) -> str:
        """Append one sample to a channel — sibling of observe / verify.

        Per §3 of the design doc, ``stream`` is the third sibling
        test-author intent verb. Always routes to ChannelStore (never
        FileStore — that's the operational-verb split that gives
        ``stream`` its commitment: subscribers know channels are
        where to look). Per Position 2: emits ``ChannelStarted`` once
        per (channel, session) on first write via the channel store's
        own machinery; subsequent writes are ChannelStore-only (no
        per-sample event).

        Unlike :meth:`observe`, ``stream`` never writes to the outputs
        IO entry on the vector — it's an append-to-stream operation, not a
        "stash this on my current context" operation. Per §3 line
        236: ``stream`` and ``observe`` are strictly orthogonal.
        Author wires the channel to the vector explicitly via
        ``observe(name, channel_handle_or_URI)`` when association is
        wanted.

        Args:
            name: Channel name.
            sample: One sample to append. Same shape rules as
                ``observe``'s array-handling path — scalar, list,
                ndarray, dict (struct). Blobs raise ``ValueError``
                at the ChannelStore gate; use ``filestore.write`` for
                blobs.
            namespace: Optional prefix sugar — effective channel_id
                is ``"{namespace}.{name}"``. Scope rules are shared
                across observe / verify / stream: prefix applies to
                (1) the effective key (here: channel_id), (2) the
                event payload's ``name``. See
                :meth:`observe` docstring for the canonical
                description.
            unit: Optional engineering unit for the channel — stamped
                on the channel descriptor (immutable within a session).
            instrument_role: The instrument role the stream is read through; same
                meaning as on ``channels.declare``.
            instrument_channel: The instrument channel; same meaning as on
                ``channels.declare``.
            uut_pin: The UUT pin the stream is wired to; same meaning as on
                ``channels.declare``.

        The stream written is the name plus these three values; a call with none
        writes the name's unwired stream.

        Returns:
            The ``channel://`` URI for this sample's stream.

        Raises:
            RuntimeError: When no ChannelStore is wired to the Context.
        """
        if self._channel_store is None:
            raise RuntimeError(
                f"Context.stream({name!r}, ...): no ChannelStore wired. "
                "Construct a TestHarness with channel_store explicitly, "
                "or run inside an active TesterKit session."
            )
        full_name = f"{namespace}.{name}" if namespace else name
        return self._channel_store.write(
            full_name,
            sample,
            run_id=self._current_run_id(),
            unit=unit,
            instrument_role=instrument_role,
            instrument_channel=instrument_channel,
            uut_pin=uut_pin,
        )

    def verify(
        self,
        name: str,
        value: float | int | None,
        limit: Any = None,
        *,
        characteristic: str | None = None,
        namespace: str | None = None,
        unit: str | None = None,
        connection: Connection | None = None,
    ) -> Any:
        """Record + judge a measurement (→ measurement row).

        Polymorphic intent verb symmetric with :meth:`observe`. Per §3
        of the design doc, ``verify`` is one of three sibling
        test-author verbs — exposed both as a method on Context (for
        programmatic / non-pytest use) and as a bare pytest fixture
        (for idiomatic pytest tests). Both shapes route through the
        same underlying ``_perform_verify`` implementation.

        Args:
            name: Measurement name.
            value: The measured value (scalar). Non-scalar dispatch
                is a deferred follow-up — see design doc §4 and the
                C3a scope decision.
            limit: Optional ``Limit`` (or dict) to judge against. When
                omitted and no limit resolves from any source, the stamped
                phase decides: ``ConfigError`` when it requires
                ``require_limits``, else recorded unjudged with a warning.
            characteristic: Override the active characteristic for
                limit resolution.
            namespace: Item 16 — optional prefix sugar. When set, the
                effective name becomes ``"{namespace}.{name}"`` for
                limit lookup, measurement row, and event payload.
                Same scope rule across observe / verify / stream —
                see :meth:`observe` docstring for the canonical
                description.

            connection: The connection the reading was taken at, from ``pins[...]``,
                ``connections[...]`` or a loop. It is saved with the reading.

        Returns:
            The recorded :class:`Measurement`.

        Raises:
            LimitFailure: When the value falls outside the limit.
            EmptyReading: When the value is ``None``, with or without a limit.
            ConfigError: When no limit is configured and the stamped phase
                requires ``require_limits``.
        """
        __tracebackhide__ = True
        return _perform_verify(
            name,
            value,
            limit=limit,
            characteristic=characteristic,
            namespace=namespace,
            unit=unit,
            connection=connection,
        )

    def changed(self, key: str) -> bool:
        """Check whether an input differs from the last value this test asked about.

        A name that was never set in this test gives ``False`` and a warning.

        A vector that breaks (an error, a skip or a failed ``assert``; a missed limit does not
        count) right after the value changed forgets it, so a retry or the next vector sees it as
        changed again. Ask the instrument when it can answer; this is for settings that cannot
        be read back.

        Args:
            key: Parameter name to check.

        Returns:
            True on the first call for *key*, when its value differs from the remembered one,
            or when the vector that changed it broke.
        """
        if self._changes is not None:
            if not self._has_param(key) and key not in self._changes.inputs:
                warn_unknown_name(
                    key,
                    "an input",
                    f'changed("{key}") can\'t notice a change',
                    self._changes.warned,
                )
                return False
            return self._changes.changed(key, self._inputs().get(key))
        if self._prev is None:
            return True
        return self._inputs().get(key) != self._prev._inputs().get(key)

    def last(self, key: str, default: Any = _NOT_PASSED) -> Any:
        """Return the value of ``key`` recorded on the previous vector.

        Reads from the immediately-preceding ``Context`` (same
        ``(parent_node, method)`` in pytest-native; same parametrize case
        stream in the legacy harness). Looks up the key as a param first,
        then as an observation — matches how callers want to read back
        "what did I set / measure last time?" without caring about which
        store holds it.

        Returns ``default`` when no previous context exists (first vector)
        or the key was never recorded. Without a ``default``, a name that is
        neither an input nor an output of the test also warns, once a vector
        has run to its end.
        """
        if self._prev is not None:
            if key in self._prev._params:
                return self._prev._params[key]
            if key in self._prev._observations:
                return self._prev._observations[key]
        if default is not _NOT_PASSED:
            return default
        memory = self._changes
        if memory is not None and memory.ran_through:
            known = memory.inputs | memory.outputs | set(self._inputs()) | set(self._outputs())
            if key not in known:
                warn_unknown_name(
                    key,
                    "an input or an output",
                    f'last("{key}") gives None',
                    memory.warned,
                )
        return None

    # -------------------------------------------------------------------------
    # Bulk operations
    # -------------------------------------------------------------------------

    def _set_params(self, values: dict[str, Any]) -> None:
        """Set multiple param values at once (typically from vector params).

        Args:
            values: Dict of parameter values.
        """
        self._set_given_params(values, {})

    def _set_given_params(self, values: dict[str, Any], sources: Mapping[str, str]) -> None:
        """:meth:`_set_params`, with who gave each value that the test's Python did not (Y280).
        TesterKit's own: a test never states a source."""
        self._params.update(values)
        if self._changes is not None:
            self._changes.inputs.update(values)
        for key in values:
            self._param_source_methods.pop(key, None)
        self._param_source_methods.update({k: v for k, v in sources.items() if k in values})

    def _set_observations(self, values: dict[str, Any]) -> None:
        """Set multiple observation values at once.

        Args:
            values: Dict of observation values.
        """
        self._observations.update(values)
        if self._changes is not None:
            self._changes.outputs.update(values)

    # -------------------------------------------------------------------------
    # Read access (with parent chain lookup)
    # -------------------------------------------------------------------------

    def _has_param(self, key: str) -> bool:
        if key in self._params:
            return True
        return self._parent is not None and self._parent._has_param(key)

    def _inputs(self) -> dict[str, Any]:
        """All input values, merged with the parent chain."""
        result: dict[str, Any] = self._parent._inputs() if self._parent is not None else {}
        result.update(self._params)
        return result

    def _outputs(self) -> dict[str, Any]:
        """All output values, merged with the parent chain."""
        result: dict[str, Any] = self._parent._outputs() if self._parent is not None else {}
        result.update(self._observations)
        return result

    @property
    def inputs(self) -> Mapping[str, Any]:
        """The inputs of the test, read-only: swept values, sequence parameters and what
        ``configure`` saved. A name that isn't there is a ``KeyError``."""
        return _Values(self._inputs, "an input")

    @property
    def outputs(self) -> Mapping[str, Any]:
        """What ``observe`` saved in the test, read-only. A name that isn't there is a
        ``KeyError``."""
        return _Values(self._outputs, "an output")

    # Not seen by a type checker, which would take it to mean that any attribute exists.
    if not TYPE_CHECKING:

        def __getattr__(self, name):
            renamed = _RENAMED.get(name)
            if renamed:
                raise AttributeError(f"{Context.__name__} has no {name!r}; it is now {renamed}")
            # Raises again what a property raised.
            return object.__getattribute__(self, name)

    @property
    def _configured_params(self) -> dict[str, Any]:
        """Only values set via ``configure()`` (excludes parametrize seeds), parent-merged."""
        result: dict[str, Any] = {}
        if self._parent is not None:
            result.update(self._parent._configured_params)
        result.update({k: self._params[k] for k in self._configured if k in self._params})
        return result

    @property
    def _configured_units(self) -> dict[str, str]:
        """Engineering units for ``configure()``-set keys that have one, parent-merged.

        Mirrors :attr:`_configured_params`'s parent-merge, but only keys that
        were given a ``unit=`` are present — an unset unit for a configured
        key is simply absent, never ``None``. This is both the public
        programmatic read of input units AND the sync source materialization
        seams (``run_scope.end_outer_vector`` / :meth:`_emit_vector_ended`)
        read to land ``configure(..., unit=...)`` onto the vector's
        ``input_units`` at vector-end (see :attr:`_param_units`).
        """
        result: dict[str, str] = {}
        if self._parent is not None:
            result.update(self._parent._configured_units)
        result.update({k: self._param_units[k] for k in self._configured if k in self._param_units})
        return result

    @property
    def _observed_units(self) -> dict[str, str]:
        """Engineering units for observed keys, parent-merged.

        Output analog of :attr:`_configured_units`. Unlike inputs, there is
        no separate "configured vs. seeded" split for outputs — every
        ``_observation_units`` entry came from ``observe()`` / ``stream()``
        (explicit ``unit=`` or a channel's default unit), so this simply
        mirrors :attr:`outputs`'s parent-merge over ``_observation_units``.
        """
        result: dict[str, str] = {}
        if self._parent is not None:
            result.update(self._parent._observed_units)
        result.update(self._observation_units)
        return result

    @property
    def _merged_param_source_methods(self) -> dict[str, str]:
        """Who gave each of :attr:`inputs`, when not the test's code; parent-merged."""
        result = self._parent._merged_param_source_methods if self._parent is not None else {}
        for key in self._params:
            result.pop(key, None)
        result.update({k: v for k, v in self._param_source_methods.items() if k in self._params})
        return result

    @property
    def _configured_source_methods(self) -> dict[str, str]:
        """How each ``configure()``-set key was captured, when not by code; parent-merged."""
        result: dict[str, str] = {}
        if self._parent is not None:
            result.update(self._parent._configured_source_methods)
        result.update(
            {
                k: self._param_source_methods[k]
                for k in self._configured
                if k in self._param_source_methods
            }
        )
        return result

    @property
    def _observed_source_methods(self) -> dict[str, str]:
        """How each observed key was captured, when not by code; parent-merged."""
        result: dict[str, str] = {}
        if self._parent is not None:
            result.update(self._parent._observed_source_methods)
        result.update(self._observation_source_methods)
        return result

    @property
    def characteristics(self) -> tuple[str, ...]:
        """Characteristic IDs in scope for the active test, in declaration order.

        Sourced from the ``testerkit_characteristics`` marker.
        Read-only view; mirrors how :attr:`inputs` exposes the active
        vector params.
        """
        return tuple(get_active_test_characteristics())

    @property
    def limits(self) -> Mapping[str, Limit]:
        """Each limit as ``verify`` would use it now, by measurement name; also the ``limits``
        fixture.

        It finds a limit wherever it is written: a marker, a sequence, a profile or the part.
        ``limits.get(name)`` is ``None`` without one. Iterating lists the limits written for
        the test.
        """
        return _Limits(self)

    # -------------------------------------------------------------------------
    # Session-level traceability (read-only ambient roll-up)
    # -------------------------------------------------------------------------

    @property
    def run(self) -> TestRun | None:
        """Active :class:`TestRun` record, or ``None`` outside a run.

        Carries run identity (id, started_at) plus UUT, station, fixture,
        part, profile, operator, and git fields. ``ctx.run.uut.uut_serial_number``
        is the canonical path to UUT identity — there is intentionally no
        ``ctx.uut`` attribute (the bare ``uut`` fixture is the live UUT
        driver, a different concept).
        """
        run_scope = get_current_run_scope()
        return run_scope.test_run if run_scope is not None else None

    @property
    def station(self) -> StationDefinition | None:
        """Active :class:`StationDefinition`, or ``None`` for bringup tier; also the
        ``station`` fixture."""
        return get_active_station_config()

    @property
    def fixture(self) -> FixtureDefinition | None:
        """The project's test fixture, reduced to this site, or ``None`` without one; also the
        ``fixture`` fixture."""
        return get_active_fixture_definition()

    @property
    def part(self) -> PartDefinition | None:
        """Active :class:`PartDefinition` definition, or ``None`` when no part is loaded.

        Also the ``part`` fixture.
        """
        pc = get_active_part_context()
        return pc.part if pc else None

    def measure(
        self,
        name: str,
        value: float | int | None,
        limit: Limit | None = None,
        *,
        characteristic: str | None = None,
        namespace: str | None = None,
        unit: str | None = None,
        connection: Connection | None = None,
    ) -> Measurement:
        """Record a measurement without judging it (→ measurement row).

        The record-only sibling of :meth:`verify` — stamps one
        measurement row with :attr:`Outcome.DONE` and never raises on a
        missing limit. Use when a value should be captured but not
        pass/fail judged (characterization, diagnostics, logged
        context). The pin and instrument (``uut_pin`` / ``instrument_*``) come
        from ``connection=`` or the loop over connections; the name of the
        measurement gives none.

        Like :meth:`verify` / :meth:`observe`, routes through the active
        logger (ContextVar) via the shared ``_perform_measure`` body, so
        the method form and the bare ``measure`` fixture behave
        identically and work in pytest-native tests and programmatic
        paths alike.

        Args:
            name: Measurement name (e.g., "output_voltage").
            value: Measured value (scalar).
            limit: Optional ``Limit`` recorded on the row (so analysis
                sees the active band) but never evaluated.
            characteristic: Override the active characteristic for
                limit/spec resolution.
            namespace: Optional prefix sugar — the effective name
                becomes ``"{namespace}.{name}"``. Same rule across
                observe / verify / measure.

            connection: The connection the reading was taken at, from ``pins[...]``,
                ``connections[...]`` or a loop. It is saved with the reading.

        Returns:
            The recorded :class:`Measurement` (``Outcome.DONE``).

        Example:
            def test_power_supply(context, dmm, psu):
                context.measure("output_voltage", dmm.measure_dc_voltage())
                context.measure("quiescent_current", psu.measure_current())
        """
        return _perform_measure(
            name,
            value,
            limit=limit,
            characteristic=characteristic,
            namespace=namespace,
            unit=unit,
            connection=connection,
        )


class _ScopedContext(Context):
    """The ``context`` a test holds — a view that always acts on the ACTIVE scope.

    A test holds one ``context`` for its whole body, but the active scope changes
    underneath it: inside a ``vectors`` loop the iterator pushes a per-iteration
    child context onto the ContextVar. Every ``context.configure`` / ``observe``
    / ``inputs`` / ``changed`` must land at whatever scope is current — the
    base outside a loop, the child inside one — the same way ``measure()``
    resolves via ``get_current_vector()``. Otherwise per-iteration data written
    through ``context`` lands on the base and leaks onto the enclosing step.

    Mechanism: this subclass stores NO state of its own — it deliberately does
    not call ``super().__init__``. Every attribute access therefore misses on the
    instance and falls through ``__getattr__`` to ``get_current_context()``, so
    the inherited ``Context`` methods read and write the active context's data
    through a single forwarding point. It IS-A ``Context`` (honest typing,
    ``isinstance`` holds — no cast). Internal code never sees this view: the
    ContextVar and every ``get_current_context()`` result are plain ``Context``
    objects, so specific-context reads (``owning._configured_params``,
    ``prev.inputs``) are unaffected.

    NEVER store this view for later comparison (e.g. a ``_prev`` snapshot): it
    forwards to whatever context is current *at read time*, so a stored view
    reads a later scope, not the one you meant to capture. Store
    ``get_current_context()`` (a plain ``Context``) instead.
    """

    def __init__(self, base: Context) -> None:
        # No super().__init__(): storing state here would shadow the forwarding.
        object.__setattr__(self, "_base", base)
        # One view each, which reads the scope of the moment: also the ``inputs`` and
        # ``outputs`` fixtures.
        inputs = _Values(lambda: self._scope()._inputs(), "an input")
        outputs = _Values(lambda: self._scope()._outputs(), "an output")
        object.__setattr__(self, "_views", (inputs, outputs))

    @property
    def inputs(self) -> Mapping[str, Any]:
        return self._views[0]

    @property
    def outputs(self) -> Mapping[str, Any]:
        return self._views[1]

    def _scope(self) -> Context:
        return get_current_context() or self._base

    def __getattr__(self, name: str) -> Any:
        return getattr(self._scope(), name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._scope(), name, value)


class TestHarness:
    """Harness for executing tests across expanded vectors.

    The harness manages:
    - Vector expansion from config
    - Iteration over vectors with .changed() tracking
    - Retry logic at the vector level
    - Measurement logging with limit resolution
    - Operator prompts
    - Mock configuration per vector (when using mocks)

    Usage (explicit loop):
        harness = TestHarness(config, logger=logger)
        for vector in harness.vectors:
            if vector.changed("temperature"):
                harness.prompt(f"Set chamber to {vector['temperature']}C")
            with harness.run_vector(vector):
                harness.verify("voltage", dmm.measure_dc_voltage())

    Usage (pytest-native):
        def test_sweep(context, psu, dmm, verify):
            psu.set_voltage(context.inputs["voltage"])
            verify("voltage", float(dmm.measure_dc_voltage()))
    """

    __test__ = False  # Prevent pytest collection (name starts with "Test")

    def __init__(
        self,
        config: Mapping[str, Any] | None = None,
        logger: RunScope | None = None,
        step_name: str = "test",
        retry: RetryConfig | None = None,
        limits: dict[str, MeasurementLimitConfig | Limit] | None = None,
        part_context: PartContext | None = None,
        instruments: dict[str, Any] | None = None,
        mock_instruments: bool = False,
        channel_store: Any | None = None,
        session_id: UUID | None = None,
    ):
        """Initialize harness.

        Args:
            config: Test configuration dict with 'vectors', 'retry', 'limits' keys.
            logger: RunScope for accumulating results.
            step_name: Name for the test step.
            retry: Retry configuration (overrides config if provided).
            limits: Limit configurations by measurement name (overrides config).
            part_context: PartContext for spec-driven limit derivation and
                         channel traceability.
            instruments: Dictionary of instrument instances for mock configuration.
            mock_instruments: Whether using mock instruments.
            channel_store: Optional ChannelStore for direct writes of numeric data.
            session_id: Session this harness's contexts belong to. Production paths
                (pytest plugin, connect.py, site_runner) pass the active session;
                test paths can leave None when the blob-observation path isn't
                exercised.
        """
        self._config = config or {}
        self._logger = logger
        self._step_name = step_name
        self._part_context = part_context
        self._instruments = instruments or {}
        self._mock_instruments = mock_instruments
        self._channel_store = channel_store
        self._session_id = session_id
        self._test_level_mock = self._config.get("mocks", {})

        # Parse retry config
        if retry is not None:
            self._retry = retry
        elif self._config.get("retry"):
            retry_data = self._config["retry"]
            if isinstance(retry_data, RetryConfig):
                self._retry = retry_data
            else:
                self._retry = RetryConfig.model_validate(retry_data)
        else:
            self._retry = RetryConfig()

        # Parse limits
        self._limits: dict[str, MeasurementLimitConfig | Limit] = {}
        stated = limits if limits is not None else self._config.get("limits", {})
        for name, limit_config in stated.items():
            if isinstance(limit_config, (Limit, MeasurementLimitConfig)):
                self._limits[name] = limit_config
            else:
                self._limits[name] = MeasurementLimitConfig.model_validate(limit_config)

        # Expand vectors from config
        vectors_config = self._config.get("vectors", {})
        if isinstance(vectors_config, list):
            # Explicit list of vectors
            self._vectors = expand_vectors(vectors_config)
        elif vectors_config:
            self._vectors = expand_vectors(vectors_config)
        else:
            # No vectors config = single empty vector
            self._vectors = [Vector(_index=0)]

        # Current execution state
        self._current_vector: Vector | None = None
        # 0-based retry counter. Set to 0 for the original execution and
        # incremented per retry inside the harness retry loop. Stamped onto
        # the per-vector TestVector + each MeasurementRecorded event.
        self._retry_index: int = 0
        # While True, ``run_with_retry`` puts its last attempt on the step itself.
        self._retrying = False

        # Hierarchical context: run → step → vector
        self._run_context: Context = Context(harness=self, channel_store=self._channel_store)
        self._step_context: Context | None = None
        self._vector_context: Context | None = None
        self._prev_vector_context: Context | None = None
        self._changes = ChangeMemory()

    @property
    def vectors(self) -> list[Vector]:
        """Expanded vectors for iteration."""
        return self._vectors

    @property
    def current_vector(self) -> Vector | None:
        """Currently executing vector."""
        return self._current_vector

    @property
    def retry_config(self) -> RetryConfig:
        """Retry configuration."""
        return self._retry

    @property
    def context(self) -> Context:
        """Current active context (vector > step > run).

        Returns the most specific active context:
        - During vector execution: vector context (inherits from step and run)
        - During step but outside vector: step context (inherits from run)
        - Outside step: run context

        This is the primary API for setting and reading context values.
        """
        if self._vector_context is not None:
            return self._vector_context
        if self._step_context is not None:
            return self._step_context
        return self._run_context

    @property
    def run_context(self) -> Context:
        """Removed: use ``context`` with ``level="run"``."""
        raise pytest.UsageError(
            '`run_context` was removed; use `context.configure(..., level="run")` and '
            '`context.observe(..., level="run")`'
        )

    def prompt(self, message: str, prompt_type: str = "confirm", **kwargs: Any) -> Any:
        """Show an operator prompt.

        Args:
            message: Prompt message (supports {param} formatting from current vector).
            prompt_type: Type of prompt ("confirm", "choice", "text").
            **kwargs: Additional prompt config (choices, timeout_seconds, etc.)

        Returns:
            Prompt result (True for confirm, selected choice, or input value).
        """
        if self._current_vector:
            message = message.format(**self._current_vector.params())

        config = PromptConfig(
            message=message,
            prompt_type=prompt_type,  # type: ignore
            choices=kwargs.get("choices"),
            timeout_seconds=kwargs.get("timeout_seconds"),
        )
        return ask(config)

    def _resolve_limit(self, name: str) -> Limit | None:
        """Resolve limit for a measurement name.

        Resolution order:
        1. Per-vector _limits (if current vector has _limits.{name})
        2. Direct Limit object in self._limits
        3. MeasurementLimitConfig, via the shared resolver (direct values,
           characteristic, bands, callable, guardband)
        4. PartContext characteristic lookup (name matches char_id)

        Args:
            name: Measurement name.

        Returns:
            Resolved Limit or None if no limit configured.
        """
        # Check per-vector _limits first
        if self._current_vector:
            vector_limits = self._current_vector.get("_limits", {})
            if name in vector_limits:
                vl = vector_limits[name]
                if isinstance(vl, Limit):
                    return vl
                if isinstance(vl, dict):
                    # Try as MeasurementLimitConfig first, then direct Limit
                    config = MeasurementLimitConfig.model_validate(vl)
                    return self._resolve_limit_config(config, name)
                if isinstance(vl, MeasurementLimitConfig):
                    return self._resolve_limit_config(vl, name)

        # Check test-level explicit limits
        if name in self._limits:
            limit_config = self._limits[name]

            # Direct Limit object
            if isinstance(limit_config, Limit):
                return limit_config

            # MeasurementLimitConfig - resolve based on type
            if isinstance(limit_config, MeasurementLimitConfig):
                result = self._resolve_limit_config(limit_config, name)
                if result is not None:
                    return result

        # Try PartContext direct lookup (measurement name = characteristic ID)
        return resolve_characteristic_limit(
            self._part_context,
            name,
            self._current_vector.params() if self._current_vector else {},
        )

    def _limit_layers(self, name: str, limit: Limit | None) -> list[Limit | MeasurementLimitConfig]:
        """What this harness states for the limit of `name`, the weakest first: its own limits,
        the vector's and the call's."""
        vector = self._current_vector.get("_limits", {}) if self._current_vector else {}
        stated = (self._limits.get(name), vector.get(name), limit)
        return [
            MeasurementLimitConfig.model_validate(entry) if isinstance(entry, dict) else entry
            for entry in stated
            if entry is not None
        ]

    def _resolve_limit_config(self, config: MeasurementLimitConfig, name: str) -> Limit | None:
        """Resolve a MeasurementLimitConfig to a Limit with the shared resolver."""
        return resolve_limit_config(
            config,
            spec_ctx=self._part_context,
            params=self._current_vector.params() if self._current_vector else {},
            context=self.context,
            name=name,
        )

    def verify(
        self,
        name: str,
        value: float | None,
        unit: str | None = None,
        limit: Limit | None = None,
        uut_pin: str | None = None,
        instrument_channel: str | None = None,
        fixture_connection: str | None = None,
    ) -> Measurement:
        """Judge a value against its limit and record it for the current vector.

        A value outside the limit is ``failed`` and raises nothing: the program goes on.

        Args:
            name: Measurement name.
            value: Measured value.
            unit: Units (optional, uses limit.unit if available).
            limit: Explicit limit (optional, overrides config lookup).
            uut_pin: UUT pin being measured (optional).
            instrument_channel: Instrument channel used (optional).
            fixture_connection: Named fixture connection used (optional).

        Returns:
            Measurement object with outcome set.
        """
        __tracebackhide__ = True
        return self._record_reading(
            name,
            value,
            unit=unit,
            limit=limit,
            uut_pin=uut_pin,
            instrument_channel=instrument_channel,
            fixture_connection=fixture_connection,
            judge=True,
        )

    def measure(
        self,
        name: str,
        value: float | None,
        unit: str | None = None,
        limit: Limit | None = None,
        uut_pin: str | None = None,
        instrument_channel: str | None = None,
        fixture_connection: str | None = None,
    ) -> Measurement:
        """Record a value for the current vector without judging it.

        A limit from the harness's ``limits`` or the part is saved with the reading, and
        the outcome is ``done``. :meth:`verify` judges.

        Returns:
            Measurement object with the outcome ``done``.

        Raises:
            TypeError: a ``limit`` was passed.
        """
        __tracebackhide__ = True
        if limit is not None:
            raise TypeError(
                f"measure({name!r}, ...) records without judging and takes no limit; "
                f"use harness.verify({name!r}, ...) to judge the value against it."
            )
        return self._record_reading(
            name,
            value,
            unit=unit,
            limit=None,
            uut_pin=uut_pin,
            instrument_channel=instrument_channel,
            fixture_connection=fixture_connection,
            judge=False,
        )

    def _record_reading(
        self,
        name: str,
        value: float | None,
        *,
        unit: str | None,
        limit: Limit | None,
        uut_pin: str | None,
        instrument_channel: str | None,
        fixture_connection: str | None,
        judge: bool,
    ) -> Measurement:
        """The shared body of :meth:`verify` and :meth:`measure`."""
        __tracebackhide__ = True
        refuse_in_fixture(name)
        # Ensure value is float
        if value is not None and not isinstance(value, float):
            try:
                value = float(value)
            except (TypeError, ValueError) as exc:
                verb = "verify" if judge else "measure"
                raise type(exc)(
                    f"{verb}({name!r}, ...) needs a number, not {value!r}; "
                    f"save anything else with observe({name!r}, ...)."
                ) from exc

        # Resolve limit
        resolved_limit, refused = limit, None
        refused_unit = limit.unit if limit else None  # kept on a refused reading, as verify does
        what = f"the limit of {'verify' if judge else 'measure'}({name!r}, ...)"
        try:
            if resolved_limit is None:
                resolved_limit = self._resolve_limit(name)
            if resolved_limit is not None:
                if judge:
                    try:
                        check_limit_can_judge(resolved_limit, what)
                    except ConfigError:
                        refused_unit = refused_unit or resolved_limit.unit
                        raise
                check_one_unit(
                    name,
                    unit or (limit.unit if limit else None),
                    value,
                    [*self._limit_layers(name, limit), resolved_limit],
                    part=self._part_context.part if self._part_context else None,
                    params=self._current_vector.params() if self._current_vector else {},
                    test_char=get_active_characteristic(),
                    named_char=get_active_characteristic(),
                )
                resolved_limit = limit_in_unit(resolved_limit, unit)
        except ValidationError as exc:  # a vector's `_limits` entry is read here
            resolved_limit, refused = None, refused_by_model(exc, what)
            vector = self._current_vector.get("_limits", {}) if self._current_vector else {}
            entry = vector.get(name)
            if isinstance(entry, dict) and isinstance(entry.get("unit"), str):
                refused_unit = refused_unit or entry["unit"]
        except ConfigError as exc:
            resolved_limit, refused = None, exc  # the reading is recorded first
        characteristic, refused = _characteristic_to_save(
            name,
            resolved_limit.characteristic if resolved_limit else None,
            self._part_context,
            refused,
        )
        if refused is not None:
            resolved_limit = None

        self.context._note_reading(name, "measured")
        # Without ``run_vector`` inside a pytest test, the test's own context is another one.
        if (current := get_current_context()) is not None:
            current._note_reading(name, "measured")
        # Create measurement
        measurement = Measurement(
            name=name,
            value=value,
            unit=unit or (resolved_limit.unit if resolved_limit else refused_unit or None),
            limit_low=resolved_limit.low if resolved_limit else None,
            limit_high=resolved_limit.high if resolved_limit else None,
            limit_nominal=numeric_nominal(resolved_limit),
            limit_comparator=resolved_limit.comparator if resolved_limit else None,
            characteristic=characteristic,
            spec_ref=resolved_limit.spec_ref if resolved_limit else None,
            uut_pin=uut_pin,
            instrument_channel=instrument_channel,
            fixture_connection=fixture_connection,
        )

        if judge:
            measurement.check_limit()
        else:
            measurement.outcome = Outcome.DONE
        if refused is not None:
            measurement.outcome = Outcome.ERRORED

        # Add to current vector (resolved from contextvar)
        current_tv = get_current_vector()
        if current_tv is not None:
            current_tv.measurements.append(measurement)

        # Stream to event log via logger (logger handles outcome updates).
        # The no-logger branch is for unit-testing the harness lifecycle
        # without an event-log fixture — vector outcome cascades but
        # step/run cascade is skipped (no logger context to read them
        # from). Production harness usage always has a logger.
        if self._logger is not None:
            self._logger.log_measurement(measurement)
        elif current_tv is not None and measurement.outcome is not None:
            current_tv.outcome = escalate_outcome(current_tv.outcome, measurement.outcome)

        if refused is not None:
            raise refused
        return measurement

    def _result_name(self) -> str:
        """The name of the current step, for what a test function returned without one."""
        step = get_current_step()
        return step.name if step is not None else self._step_name

    def _record_result(self, result: Any) -> tuple[str, int, str] | None:
        """Record what a test function returned or yielded.

        A name decides how a value is saved, never the order or the number of the limits:

        - dict or named tuple: one judged measurement for each name
        - pair ``(name, value)``: one judged measurement
        - one number: one judged measurement (see :meth:`_infer_measurement_name`)
        - list, tuple or array without names: one output named after the step
        - None: nothing

        Returns:
            For values that came without names and were not checked: ``"output"`` or
            ``"measurement"``, as they were saved, how many and under which name.
            Else ``None``.
        """
        if result is None:
            return None
        if isinstance(result, tuple) and (as_dict := getattr(result, "_asdict", None)):
            result = as_dict()
        if isinstance(result, dict):
            # A value that can't be recorded must not lose the ones after it.
            failed: Exception | None = None
            for name, value in result.items():
                try:
                    self.verify(name, value)
                except (TypeError, ValueError, ConfigError) as exc:
                    failed = failed or exc
            if failed is not None:
                raise failed
        elif isinstance(result, tuple) and len(result) == 2 and isinstance(result[0], str):
            name, value = result
            self.verify(name, value)
        elif isinstance(result, (list, tuple)) or getattr(result, "ndim", 0) > 0:
            context = self.context
            if context._channel_store is None:
                context._channel_store = get_channel_store()
            name = self._result_name()
            try:
                context.observe(name, result)
            except (TypeError, ValueError) as exc:
                pairs = [
                    item[0]
                    for item in result
                    if isinstance(item, tuple) and len(item) == 2 and isinstance(item[0], str)
                ]
                if not pairs or len(pairs) != len(result):
                    raise
                entries = ", ".join(f'"{pair}": ...' for pair in pairs)
                raise type(exc)(
                    f"{exc}. To save each value by its name, return a dict: {{{entries}}}."
                ) from exc
            return "output", len(result), name
        else:
            measurement = self.verify(self._infer_measurement_name(), result)
            if measurement.outcome == Outcome.DONE:  # no limit was found for its name
                return "measurement", 1, measurement.name
        return None

    def _warn_nothing_checked(self, vector: Vector, unnamed: list[tuple[str, int, str]]) -> None:
        """Say that a step with limits got only values without names back."""
        names = list(dict.fromkeys([*self._limits, *vector.get("_limits", {})]))
        if not names:
            return
        entries = ", ".join(f'"{limit}": ...' for limit in names)
        how = (
            f"return them by name: {{{entries}}}"
            if sum(count for _, count, _ in unnamed) == len(names)
            else 'return a name with each value: {"name": value}'
        )
        if [saved_as for saved_as, _, _ in unnamed] == ["measurement"]:
            returned, saved, them = (
                "a number without a name",
                "It is saved as the measurement",
                "it",
            )
        else:
            kinds = " and the ".join(sorted({saved_as for saved_as, _, _ in unnamed}))
            returned, saved, them = "values without names", f"They are saved as the {kinds}", "them"
        under = " and ".join(repr(n) for n in dict.fromkeys(n for _, _, n in unnamed))
        show_warning(
            f"Step {self._result_name()!r} has limits, but its function returned {returned}, "
            f"so nothing was checked. {saved} {under}. To check {them}, {how}.",
            stacklevel=frames_to_caller(),
        )

    def _infer_measurement_name(self) -> str:
        """Infer measurement name from limits config.

        Resolution order:
        1. spec ref from limit config (if MeasurementLimitConfig with ref:)
        2. limit key (if exactly one limit)
        3. step name (fallback)
        """
        if len(self._limits) == 1:
            limit_key = next(iter(self._limits.keys()))
            limit_config = self._limits[limit_key]
            # Prefer the characteristic ID when the config is a typed
            # MeasurementLimitConfig — that's the structured FK the
            # measurement should stamp.
            if isinstance(limit_config, MeasurementLimitConfig) and limit_config.characteristic:
                return limit_config.characteristic
            # Otherwise use the limit key itself
            return limit_key
        return self._result_name()

    def _reset_mock_state(self) -> None:
        """Reset mock state flags on all instruments.

        This ensures that mocks behave normally when no explicit
        mock values are configured for a vector.
        """
        for inst in self._instruments.values():
            try:
                if hasattr(inst, "reset_mock_state"):
                    inst.reset_mock_state()
            except ResourceInUse:
                pass  # a served instrument another site holds is not this run's to reset

    def _configure_mocks(self, mock_config: dict[str, Any]) -> None:
        """Configure mock instruments with values from config.

        Args:
            mock_config: Dict mapping "instrument.method" to values.
                        Example: {"dmm.measure_voltage": 3.3, "psu.measure_current": 0.5}

        If a value is callable, it will be wrapped to receive the current
        vector context as a keyword argument:

            def dynamic_voltage(cmd, *, context=None):
                load = context.inputs.get("load_current", 0) if context else 0
                return str(3.3 - load * 0.1)

            _mocks:
              inst.query: !callable dynamic_voltage
        """
        for key, value in mock_config.items():
            if "." not in key:
                continue
            inst_name, measurement = key.split(".", 1)
            if inst_name in self._instruments:
                inst = self._instruments[inst_name]
                if hasattr(inst, "set_mock_value"):
                    # Wrap callables to inject context
                    if callable(value):
                        value = self._wrap_mock_callable(value)
                    inst.set_mock_value(measurement, value)

    def _wrap_mock_callable(self, fn: Callable) -> Callable:
        """Wrap a mock callable to inject the current context.

        Args:
            fn: Original callable that may accept context kwarg

        Returns:
            Wrapped callable that passes current vector context
        """
        harness = self  # Capture reference for closure

        def wrapper(*args, **kwargs):
            # Inject context if not already provided
            if "context" not in kwargs:
                kwargs["context"] = harness._vector_context
            return fn(*args, **kwargs)

        return wrapper

    def _get_mock_config_for_vector(self, vector: Vector) -> dict[str, Any]:
        """Get mock configuration for a vector.

        Resolution order:
        1. Vector-level ``_mocks`` (per-vector config)
        2. Test-level ``mocks`` (constant for all vectors)
        """
        vector_mock = vector.get("_mocks", {})
        if vector_mock:
            return vector_mock
        if self._test_level_mock:
            return self._test_level_mock
        return {}

    @contextmanager
    def run_vector(self, vector: Vector) -> Iterator[TestVector]:
        """Context manager for executing a single vector with retry support.

        Handles:
        - Creating TestVector record
        - Setting up vector context as child of step/run context
        - Configuring mocks for this vector (when mock=True)
        - Retry logic on failure
        - Finalizing vector timing

        Args:
            vector: Vector to execute.

        Yields:
            TestVector object for the execution.

        Example:
            for vector in harness.vectors:
                with harness.run_vector(vector) as tv:
                    harness.context.observe("temp_probe.temp", 24.8)
                    harness.verify("voltage", dmm.measure())
        """
        self._current_vector = vector
        with self._own_run_scope():
            self._open_step_if_none()
            yield from self._run_vector(vector)

    @contextmanager
    def _own_run_scope(self) -> Iterator[None]:
        """Make this harness's run scope the current one while its step or vector is open.

        Vector events, observed values and inputs are resolved through it; without it a
        harness outside pytest would record none of them.
        """
        previous = get_current_run_scope()
        if self._logger is None or previous is self._logger:
            yield
            return
        set_current_run_scope(self._logger)
        try:
            yield
        finally:
            set_current_run_scope(previous)

    def _open_step_if_none(self) -> None:
        """Give a ``run_vector`` used without ``step()`` a step to put its vectors in.

        It stays open for the following vectors and closes with the run.
        """
        if self._logger is None or get_current_step() is not None:
            return
        self._logger.start_step(self._step_name)

    def _run_vector(self, vector: Vector) -> Iterator[TestVector]:
        """The body of :meth:`run_vector`, inside its step and run scope."""
        # Configure mocks for this vector if using mocks
        if self._mock_instruments and self._instruments:
            # Reset mock state from previous vector
            self._reset_mock_state()
            # Apply mock config for this vector
            mock_config = self._get_mock_config_for_vector(vector)
            if mock_config:
                self._configure_mocks(mock_config)

        # Create vector context as child of step (or run if no step)
        parent_context = self._step_context or self._run_context
        self._vector_context = Context(
            parent=parent_context,
            prev=self._prev_vector_context,
            harness=self,
            channel_store=self._channel_store,
        )

        self._vector_context._changes = self._changes
        left_by: type[BaseException] | None = None

        # Seed the per-vector context with this vector's params; the
        # ``.inputs`` property then merges them with parent-chain
        # values, which is why set() and read() look redundant but aren't.
        self._vector_context._set_params(vector.params())

        # Create TestVector record
        test_vector = TestVector(
            index=vector.get("_index", 0),
            inputs=self._vector_context._inputs(),  # merged with parent chain
            retry=self._retry_index,
            max_retries=self._retry.max_retries,
            started_at=_utcnow(),
        )
        # Add to current step if logging
        current_step = get_current_step()
        if current_step is not None:
            current_step.vectors.append(test_vector)

        # Set contextvars for concurrency-safe resolution. The context
        # var lets observer.read stamp this vector's outputs IO entry
        # for the channel on first write per (vector, channel) — item 5 / Position 2.
        vector_token = push_current_vector(test_vector)
        context_token = push_current_context(self._vector_context)
        # Vector boundary (Mode 2, programmatic path): mirror the pytest
        # ``vectors``-fixture emission so harness-driven loops also announce
        # each vector. No-op outside a run scope.
        self._vector_context._emit_vector_started()
        try:
            yield test_vector
        except AssertionError as e:
            left_by = type(e)
            test_vector.outcome = escalate_outcome(test_vector.outcome, Outcome.FAILED)
            # A failure judged by limits is explained by its measurements: no message.
            if not isinstance(e, LimitFailure):
                test_vector.message = str(e) or None
            raise
        except (Exception, StepTimeout) as e:
            left_by = type(e)
            test_vector.outcome = Outcome.ERRORED
            test_vector.message = exception_message(e)
            raise
        except (KeyboardInterrupt, SystemExit) as e:
            left_by = type(e)
            test_vector.outcome = escalate_outcome(test_vector.outcome, Outcome.TERMINATED)
            raise
        except GeneratorExit:  # a generator being closed is no result
            raise
        except BaseException as e:  # pytest.fail, pytest.skip, a cancelled task
            left_by = type(e)
            test_vector.outcome = escalate_outcome(test_vector.outcome, exception_outcome(e))
            test_vector.message = stated_reason(e)
            raise
        finally:
            # Snapshot context into TestVector before clearing. Units mirror
            # this same snapshot for inputs: unlike outputs (``observe()``
            # already mirrors into ``vec.observation_units`` live — this
            # ``test_vector`` IS the pushed active vector), nothing mirrors
            # ``configure(..., unit=)`` onto the vector in real time, so the
            # offline batch-write path (``save_test_run`` /
            # ``ParquetBackend._append_step_rows``, which reads
            # ``vector.param_units`` directly off the object — no event log
            # involved) would otherwise see the same null-unit bug as the
            # event path did before this fix.
            self._vector_context._close_recordings()
            test_vector.inputs = self._vector_context._inputs()
            test_vector.param_units = self._vector_context._configured_units
            test_vector.param_source_methods = self._vector_context._merged_param_source_methods
            test_vector.outputs = self._vector_context._vector_outputs()
            test_vector.ended_at = _utcnow()
            self._vector_context._emit_vector_ended()
            reset_current_context(context_token)
            reset_current_vector(vector_token)
            if current_step is not None and not self._retrying:
                current_step.outcome = escalate_outcome(current_step.outcome, test_vector.outcome)
            # Save current context for next vector's change detection
            self._changes.end_vector(broke=attempt_broke(test_vector.outcome, left_by))
            self._prev_vector_context = self._vector_context
            self._vector_context = None
            self._current_vector = None

    def run_with_retry(
        self,
        vector: Vector,
        test_fn: Callable[[Vector], Any],
    ) -> TestVector:
        """Run a test function for a vector with retry support.

        Args:
            vector: Vector to test.
            test_fn: Test function that takes vector and returns value or yields
                    (name, value) tuples.

        Returns:
            Final TestVector after all attempts.
        """
        last_vector: TestVector | None = None
        with self._own_run_scope():
            self._open_step_if_none()
        step = get_current_step()
        before = step.outcome if step is not None else None
        previous: Outcome | None = None  # what a retry took off the step

        self._retrying = True
        try:
            # 0-based: retry=0 is the original attempt; retry=N is the Nth retry.
            # Loop runs ``max_retries + 1`` times total (1 original + max_retries retries).
            for retry in range(self._retry.max_retries + 1):
                self._retry_index = retry
                if retry and step is not None:
                    # The last attempt decides: take back what the one before put on the step.
                    previous = escalate_outcome(step.outcome, last_vector and last_vector.outcome)
                    step.outcome = before

                try:
                    with self.run_vector(vector) as test_vector:
                        # vector.retry is the run-wide occurrence ordinal, stamped
                        # by _emit_vector_started (inside run_vector) — NOT the
                        # in-body attempt index. Don't overwrite it here.
                        last_vector = test_vector

                        measured = len(test_vector.measurements)
                        result = test_fn(vector)

                        # Handle generator (streaming measurements via yield)
                        streamed = hasattr(result, "__iter__") and hasattr(result, "__next__")
                        unnamed = [
                            saved
                            for item in (result if streamed else [result])
                            if (saved := self._record_result(item)) is not None
                        ]
                        recorded = test_vector.measurements[measured:]
                        if unnamed and all(m.outcome == Outcome.DONE for m in recorded):
                            self._warn_nothing_checked(vector, unnamed)
                        outputs_only = any(saved_as == "output" for saved_as, _, _ in unnamed)
                        if outputs_only and test_vector.outcome is None:
                            test_vector.outcome = Outcome.DONE
                except Exception:
                    pass  # run_vector already recorded outcome + error

                assert last_vector is not None
                # Check if passed
                if last_vector.outcome == Outcome.PASSED:
                    break
                if self._retry.when is not None and last_vector.outcome != self._retry.when:
                    break

                # Retry delay — only sleep if there's another retry left
                if retry < self._retry.max_retries and self._retry.delay_seconds > 0:
                    time.sleep(self._retry.delay_seconds)
        except BaseException:
            # Interrupted before a last attempt could decide: what failed stays.
            if step is not None:
                last = last_vector.outcome if last_vector is not None else None
                step.outcome = escalate_outcome(escalate_outcome(step.outcome, previous), last)
            raise
        finally:
            self._retrying = False

        assert last_vector is not None
        if step is not None:
            step.outcome = escalate_outcome(step.outcome, last_vector.outcome)
        return last_vector

    @contextmanager
    def step(self, name: str | None = None, description: str | None = None) -> Iterator[TestStep]:
        """Context manager for a test step.

        Creates a TestStep and adds it to the logger if available.
        Also creates a step-level context that inherits from the run context.

        Args:
            name: Step name (defaults to harness step_name).
            description: Step description.

        Yields:
            TestStep object.
        """
        identity = get_current_code_identity()

        step = TestStep(
            name=name or self._step_name,
            description=description,
            started_at=_utcnow(),
            step_type="test" if identity.get("step_target") else None,
            step_target=identity.get("step_target"),
            markers=identity.get("markers"),
        )
        # Create step context as child of run context
        self._step_context = self._run_context._child()

        # Register with logger and emit event via public API
        step_index = -1
        if self._logger is not None:
            step_index = self._logger.register_step(step)
            self._logger.emit_step_started(step, step_index)

        # Set contextvar for concurrency-safe resolution
        step_token = push_current_step(step)
        try:
            with self._own_run_scope():
                yield step
        except GeneratorExit:
            raise
        except BaseException as exc:
            # A step may fail before or after a vector: keep its own verdict.
            outcome = Outcome.TERMINATED if isinstance(exc, SystemExit) else exception_outcome(exc)
            step.outcome = escalate_outcome(step.outcome, outcome)
            if step.message is None:
                step.message = stated_reason(exc)
            raise
        finally:
            step.ended_at = _utcnow()
            if self._step_context is not None:  # a step inside this one cleared it
                self._step_context._close_recordings()

            # Emit StepEnded event via public API
            if self._logger is not None:
                self._logger.emit_step_ended(step, step_index)

            reset_current_step(step_token)
            self._step_context = None

    def run_all(
        self,
        test_fn: Callable[[Vector], Any],
        step_name: str | None = None,
    ) -> TestStep:
        """Run test function across all vectors.

        Convenience method that creates a step, iterates vectors, handles
        retries, and returns the completed step.

        Args:
            test_fn: Test function that takes vector and returns/yields measurements.
            step_name: Name for the test step.

        Returns:
            Completed TestStep with all vectors.
        """
        with self.step(name=step_name) as test_step:
            for vector in self._vectors:
                self.run_with_retry(vector, test_fn)

        return test_step
