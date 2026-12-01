"""Project-level configuration types.

Schema for ``testerkit.yaml`` project config files — flat, all fields at root.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, model_validator

from testerkit.models.data_options import ChannelOptions, FileOptions, SessionOptions, StreamTuning
from testerkit.models.names_and_units import (
    ConditionName,
    Unit,
    get_names_and_units,
    merge_names_and_units,
)
from testerkit.models.test_config import PromptConfig, TestEntry, check_stations_key


class ProfileConfig(TestEntry):
    """A named config set applied to a pytest session.

    Same flat shape as a :class:`TestEntry` (file-level TesterKit-marker
    fields apply to every test in the session, recursive ``tests:``
    carries per-class / per-test overrides), plus profile-only
    ``description`` / ``facets`` / ``extends``.

    ``runner:`` is a flat per-runner config block — opaque to TesterKit
    core (validated by the active runner's plugin against its own
    Pydantic schema). For pytest, fields like ``markexpr``, ``keyword``,
    ``markers`` live here; ``addopts`` is a load error (Y130 — pytest
    options belong in ``pytest.ini`` or on the command line). One runner per session means
    one schema validates the whole block; profiles authored for a
    different runner fail fast on unknown fields.

    ``extends`` names another profile whose configuration is inherited
    and overridden last-wins by this one. Chains are walked parent-first,
    so a family / platform base can declare the shared 90% and each leaf
    profile holds only deltas. Parent profiles with no ``facets`` are
    reachable only as extends targets.
    """

    description: str | None = None
    facets: dict[str, str] = Field(default_factory=dict)
    extends: str | None = None
    # Station definitions this profile runs on. A check, not a selector: the
    # chosen station (or a definition it builds on with ``base:``) must be
    # listed. Omitted = any station; an empty list is a load error.
    stations: list[str] | None = None
    # Bind a fixture by id. Resolution chain: ``--fixture`` → this
    # field → ``ProjectConfig.default_fixture``. CLI wins; explicit
    # beats declarative.
    fixture: str | None = None
    # When unset / True (default), ``verify(name, value)`` raises
    # ``MissingLimitError`` if no limit resolves from any source
    # (inline / marker / sequence / profile / part spec). Set to
    # ``False`` on a characterization-style profile to record values
    # without judging — verify() with no resolved limit falls back to
    # ``logger.measure`` semantics (Outcome.DONE). Affects ``verify``
    # only; ``logger.measure`` is already record-only and unaffected.
    # Stored as ``bool | None`` so the profile-chain merger can tell
    # unset from explicitly-True; only ``False`` opts into the lenient
    # path.
    verify_requires_limit: bool | None = None

    @model_validator(mode="before")
    @classmethod
    def _check_stations_key(cls, data: Any) -> Any:
        check_stations_key(data, old_key="station_type")
        return data


class ProfileEntry(BaseModel):
    """A profile with its name, as listed by the browsing scan."""

    id: str
    config: ProfileConfig


class MultiSiteConfig(BaseModel):
    """Multi-site orchestration knobs.

    Surfaced as ``multi_site:`` in ``testerkit.yaml``; consumed by the
    orchestrator path that spawns one pytest child per site.
    """

    model_config = {"extra": "forbid"}

    # Per-child grace budget after SIGTERM before the orchestrator
    # escalates to SIGKILL. Covers each child's full cleanup chain
    # (``pytest_keyboard_interrupt`` → fixture teardowns →
    # parquet flush). Bump for shops with slow instrument disconnects
    # (e.g. PyVISA timeouts on legacy GPIB hardware).
    child_grace_seconds: float = 5.0


class ServerConfig(BaseModel):
    """TesterKit cloud server connection settings — ``server:`` in ``testerkit.yaml``.

    Consulted by ``testerkit connect`` / ``testerkit forward`` for URL
    resolution (``--url`` → ``$TESTERKIT_SERVER_URL`` → this field → the global
    config written by a prior ``testerkit connect``). The machine's auth
    token never lives here — it is issued by the device-authorization flow
    and stored only in the global credential store, never in a project file.
    """

    model_config = {"extra": "forbid"}

    url: str | None = None


class ProjectConfig(BaseModel):
    """Schema for testerkit.yaml project config files — all fields at root."""

    model_config = {"extra": "forbid"}

    name: str
    data_dir: str | None = None
    server: ServerConfig = Field(default_factory=ServerConfig)
    # Producer-local data options (buffering / push tuning + the files blob
    # backend; session liveness / will defaults).
    channels: ChannelOptions = Field(default_factory=ChannelOptions)
    files: FileOptions = Field(default_factory=FileOptions)
    session: SessionOptions = Field(default_factory=SessionOptions)
    stream: StreamTuning = Field(default_factory=StreamTuning)
    # Optional fallback station id when no ``--station`` is passed
    # and hostname auto-match doesn't fire.
    # Set this to a real station id in your project; leaving it
    # unset means session-start expects an explicit ``--station=<id>``
    # or a hostname match.
    default_station: str | None = None
    default_fixture: str | None = None
    # Sequence run when no ``--sequence`` is given and the command line names no
    # test paths; ``--no-sequence`` turns it off for one run.
    default_sequence: str | None = None
    default_profile: str | None = None
    mock_instruments: bool = False
    profiles: dict[str, ProfileConfig] = Field(default_factory=dict)
    runner: dict[str, Any] = Field(default_factory=dict)
    required_inputs: dict[str, PromptConfig] = Field(default_factory=dict)
    multi_site: MultiSiteConfig = Field(default_factory=MultiSiteConfig)
    # Condition names the project uses (opt-in, for typo warnings and shared analytics names)
    # and units added to the shipped list; a clash with a shipped unit is a load error.
    dimensions: dict[str, ConditionName] = Field(default_factory=dict)
    units: dict[str, Unit] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_names_and_units(self) -> ProjectConfig:
        merge_names_and_units(get_names_and_units(), self.units)
        return self


# Resolve forward references — ProfileConfig inherits from TestEntry,
# so it reads MeasurementLimitConfig / MockEntry / etc. from the
# sibling module. Once that module is fully loaded, finalize the
# schema here.
ProfileConfig.model_rebuild()
ProjectConfig.model_rebuild()
