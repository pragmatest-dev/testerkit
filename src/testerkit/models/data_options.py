"""Producer-local data options — the project-controllable knobs.

One home for the tuning levers that used to be scattered across the channel
sink, channel store, IPC writer, push relay, and files frame relay. They group
by scope (store or session) and by *who can change them*:

- These models hold the **producer-local** knobs — they run in the project's
  own process, so a project owns them and may set them in ``testerkit.yaml`` under
  ``channels:`` / ``files:`` / ``session:``. Defaults reproduce the historical
  values exactly.
- Daemon-global caps (a shared singleton's internals) are NOT here: a project
  influences daemon behavior only by what the producer/consumer sends on the
  wire (the subscribe ``?policy=`` pattern, or the session *will* stamped on
  ``SessionStarted``), never via config. Those live as constants next to the
  daemon code that uses them.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any, Self, TypeVar

from pydantic import BaseModel, Field, ModelWrapValidatorHandler, model_validator

from testerkit.config_errors import ConfigError, refuse_old_durations
from testerkit.models.config_problem import check_beside

# A run with no events for this long is force-closed by the runs daemon's orphan
# sweep. A session outlives its runs, so a session's idle lease must never be
# shorter than this (a run's synthetic RunEnded is itself session traffic that
# renews the session lease, so the run is always reaped first). The runs daemon
# imports this as its sweep timeout; SessionOptions validates the lease against it.
RUN_ORPHAN_TIMEOUT_SECONDS = 900.0

# Env override for the orphan-sweep timeout, needed for ops tuning and tests (the
# default is 900s — impractical to wait out in a test). An invalid value falls
# back to the default.
RUN_ORPHAN_TIMEOUT_ENV = "TESTERKIT_RUN_ORPHAN_TIMEOUT_SECONDS"


def resolve_orphan_timeout() -> float:
    """The runs-daemon orphan-sweep timeout: the ``TESTERKIT_RUN_ORPHAN_TIMEOUT_SECONDS``
    env override (seconds) if set and parseable, else ``RUN_ORPHAN_TIMEOUT_SECONDS``."""
    raw = os.environ.get(RUN_ORPHAN_TIMEOUT_ENV)
    if raw is None:
        return RUN_ORPHAN_TIMEOUT_SECONDS
    try:
        return float(raw)
    except ValueError:
        return RUN_ORPHAN_TIMEOUT_SECONDS


_M = TypeVar("_M")


def _refuse_old_durations(
    data: Any,
    handler: ModelWrapValidatorHandler[_M],
    renamed: Mapping[str, tuple[str, float]],
) -> _M:
    """:func:`refuse_old_durations` in a validator that says the other problems too."""
    try:
        refuse_old_durations(data, renamed)
    except ConfigError as exc:
        rest = {key: value for key, value in data.items() if key not in renamed}
        return check_beside(data, handler, [exc, *exc.also], rest)
    return handler(data)


class ChannelOptions(BaseModel):
    """Channel-store data options (settable in ``testerkit.yaml`` under ``channels:``).

    Most of these tune how channel *writes* are buffered and published — they apply to
    ``write`` / ``write_many`` / ``stream`` alike, not only streaming.
    ``display_max_points`` is the one read-side knob.
    """

    model_config = {"extra": "forbid", "frozen": True}

    @model_validator(mode="wrap")
    @classmethod
    def _old_keys(cls, data: Any, handler: ModelWrapValidatorHandler[Self]) -> Self:
        return _refuse_old_durations(
            data,
            handler,
            {
                "sink_flush_interval": ("sink_flush_interval_seconds", 1),
                "writer_flush_interval": ("writer_flush_interval_seconds", 1),
                "push_max_wait": ("push_max_wait_seconds", 1),
            },
        )

    sink_flush_rows: int = Field(
        default=1000,
        gt=0,
        description=(
            "How many samples `testerkit.channels.stream` collects before it passes them on."
        ),
    )
    sink_flush_interval_seconds: float = Field(
        default=0.005,
        gt=0,
        description=(
            "Longest time in seconds that `testerkit.channels.stream` holds samples "
            "before it passes them on."
        ),
    )

    writer_flush_threshold: int = Field(
        default=100,
        gt=0,
        description="How many samples are collected before they are written to disk.",
    )
    writer_flush_interval_seconds: float = Field(
        default=1.0,
        gt=0,
        description="Longest time in seconds that samples wait before they are written to disk.",
    )

    # Producer push relay: coalesce up to this many rows OR this long before one
    # do_put; bounded queue, drop-oldest on overflow (live = from-now). The wait
    # sets the live-feed lag AND the do_put batch size — bigger batches amortize
    # the daemon's ~1.5ms fixed per-INSERT cost, so a short wait makes concurrent
    # producers ship tiny batches that serialize on the daemon insert. 50ms is the
    # measured knee: 4-writer scalar ingest ~14k->27k samp/s (factor 0.48->0.84)
    # vs 5ms, at a 50ms live lag (imperceptible for monitoring). Lower it for a
    # tighter live feed; raise it for higher concurrent ingest.
    push_max_rows: int = Field(
        default=1000,
        gt=0,
        description="How many samples are collected before they are sent to the live charts.",
    )
    push_max_wait_seconds: float = Field(
        default=0.05,
        gt=0,
        description=(
            "Longest time in seconds that samples wait before they are sent to the live "
            "charts; a shorter time makes the charts react faster but costs speed when "
            "several programs record at once."
        ),
    )
    push_queue_max: int = Field(
        default=10_000,
        gt=0,
        description=(
            "How many samples may wait to be sent to the live charts; when more wait, the "
            "oldest are left out of the live chart but stay in the saved data."
        ),
    )

    # Display reduction (docs/48 D25/D26). Channels are always stored raw; a window
    # shown in the operator UI is reduced with M4 only when it holds more rows than
    # this, and returned raw at or below it. Reason: ~20k rows is a few hundred KB of
    # JSON the browser parses and draws in tens of milliseconds, already far more than
    # the pixel columns of any screen, so the reduction above it is visually lossless.
    # Same default as the cloud's TK_CHANNELS_DISPLAY_MAX_POINTS. Raise it if windows
    # reduce too often; lower it if the page gets slow to load or draw.
    display_max_points: int = Field(
        default=20_000,
        gt=0,
        description=(
            "Most samples that a chart draws as they are; a longer recording is reduced "
            "for the chart, never in the saved data."
        ),
    )


class SessionOptions(BaseModel):
    """Session liveness policy — the producer's *will* defaults (settable in
    ``testerkit.yaml`` under ``session:``).

    The **owner** resolves these at session open and stamps them onto
    ``SessionStarted``; the reaper reads them off that event (never config). The
    lease and grace decide only where the session's processes cannot be checked
    (another host): on this machine a session ends by its opener, or once every
    process running it is dead. A second producer sharing the
    ``session_id`` attaches without a ``SessionStarted``, so there is exactly one
    will per session. Per-producer variation (interactive vs test) is a caller
    override at ``open_session``, not a separate yaml block.
    """

    model_config = {"extra": "forbid", "frozen": True}

    idle_lease_seconds: float = Field(
        default=900.0,
        gt=0,
        description=(
            "Seconds without a sign of life after which a session on another computer "
            "counts as lost, at least 900."
        ),
    )
    abandon_grace_seconds: float = Field(
        default=300.0,
        ge=0,
        description="Further seconds that TesterKit waits before it closes a lost session.",
    )
    abandon_reason: str = Field(
        default="abandoned",
        description=(
            "Reason that is saved with a session that TesterKit closed because it was lost."
        ),
    )

    @model_validator(mode="after")
    def _lease_outlives_runs(self) -> SessionOptions:
        if self.idle_lease_seconds < RUN_ORPHAN_TIMEOUT_SECONDS:
            raise ValueError(
                f"`idle_lease_seconds` is {self.idle_lease_seconds:g} and must be at least "
                f"{RUN_ORPHAN_TIMEOUT_SECONDS:g}: a session lasts at least as long as its runs"
            )
        return self


class StreamTuning(BaseModel):
    """Streaming liveness cadence — how often an active producer emits a
    durable checkpoint (settable in ``testerkit.yaml`` under ``stream:``).

    A producer's samples/frames ride the off-spine fan-out, so a long active
    producer would otherwise emit nothing durable between its start and end
    lifecycle events and the reaper couldn't tell a live stream from a dead one.
    The producer emits one checkpoint (carrying offset-so-far) when this long has
    elapsed since its last spine event — bounded to one per cadence regardless of
    sample rate. Shared by the channel producer (``ChannelCheckpointed``, carrying
    ``sample_offset``) and the file sink (``FileCheckpointed``, carrying
    ``byte_offset``).
    """

    model_config = {"extra": "forbid", "frozen": True}

    @model_validator(mode="wrap")
    @classmethod
    def _old_keys(cls, data: Any, handler: ModelWrapValidatorHandler[Self]) -> Self:
        renamed = {"checkpoint_cadence": ("checkpoint_interval_seconds", 1.0)}
        return _refuse_old_durations(data, handler, renamed)

    checkpoint_interval_seconds: float | None = Field(
        default=None,
        gt=0,
        description=(
            "Seconds between the signs of life of a long recording, less than "
            "`idle_lease_seconds`; left out, a third of it."
        ),
    )

    def resolve_cadence(self, idle_lease_seconds: float) -> float:
        """Resolve the checkpoint cadence against a session's lease.

        ``None`` derives ``lease / 3``; an explicit value must stay under the
        lease so a live stream always asserts before it expires.
        """
        cadence = (
            self.checkpoint_interval_seconds
            if self.checkpoint_interval_seconds is not None
            else idle_lease_seconds / 3
        )
        if cadence >= idle_lease_seconds:
            raise ValueError(
                f"checkpoint_interval_seconds ({cadence}s) must be < idle_lease_seconds "
                f"({idle_lease_seconds}s) so a live stream asserts within the lease"
            )
        return cadence


class FileOptions(BaseModel):
    """File-store data options (settable in ``testerkit.yaml`` under ``files:``)."""

    model_config = {"extra": "forbid", "frozen": True}

    @model_validator(mode="before")
    @classmethod
    def _removed_keys(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for key in ("frame_push_max_rows", "frame_push_max_wait", "frame_push_queue_max"):
                if key in data:
                    raise ConfigError(
                        field=key, problem=f"`{key}:` was removed", fix="delete the line"
                    )
        return data

    backend: str | None = Field(
        default=None,
        description=(
            "Where saved files such as pictures and waveforms are kept: a folder or an "
            "address such as `s3://bucket/folder`; left out, they are in the data folder."
        ),
    )
