"""Run config provenance: the manifest each run writes beside itself.

A run's configuration is the set of config *sections* it used (the ``testerkit.yaml``
settings that applied, the station, part, fixture, instrument definitions, sequence and
profile). The manifest names each section, says where it came from, and carries the SHA-256
of its content; the content itself goes in a content-addressed store, once per hash. The
manifest's own hash is the run row's ``config_hash``.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from testerkit.data._json_numbers import spell_non_finite

# Which config entity a section is. One per operator-UI entity page.
SectionKind = Literal["project", "profile", "station", "part", "fixture", "instrument", "sequence"]

# Where a section's content came from. ``committed``: the file's git blob is the one at HEAD.
# ``modified``: it differs from HEAD, or is not in git. ``inline``: given inline by the run,
# no file. ``env-launch``: set by the launch environment. ``unknown``: git was unavailable.
SectionSource = Literal["committed", "modified", "inline", "env-launch", "unknown"]


def canonical_json(value: Any) -> str:
    """The one JSON text a value hashes as: sorted keys, no spaces, UTF-8 characters kept."""
    return json.dumps(
        spell_non_finite(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def sha256_hex(text: str) -> str:
    """SHA-256 of *text* (UTF-8) as 64 lowercase hex characters."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class ConfigSection(BaseModel):
    """One config section a run used."""

    model_config = ConfigDict(extra="forbid")

    kind: SectionKind
    name: str
    source: SectionSource
    # The definition file, relative to the project folder (its full path when outside it);
    # ``None`` when no file exists.
    path: str | None = None
    # SHA-256 of the section's resolved content (canonical JSON of the loaded model).
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class LaunchValue(BaseModel):
    """A name and value that came from the launch (an environment variable or a flag)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    value: str


class PhaseDecision(BaseModel):
    """The phase the launch asked for and the one the run is saved in.

    A rehearsal is saved in the phase it rehearsed; the run's ``run_rehearsal`` column marks it.
    ``reasons`` is filled only in files written by releases that relabelled a run.
    """

    model_config = ConfigDict(extra="forbid")

    requested: str | None = None
    phase: str
    reasons: list[str] = Field(default_factory=list)


class RunConfigManifest(BaseModel):
    """The config a run used: sections, launch values, overrides and the phase decision."""

    model_config = ConfigDict(extra="forbid")

    sections: list[ConfigSection] = Field(default_factory=list)
    env_launch: list[LaunchValue] = Field(default_factory=list)
    overrides: list[LaunchValue] = Field(default_factory=list)
    phase: PhaseDecision | None = None
    # The run this one was derived from (set by a re-run from a run's config); ``None`` otherwise.
    derived_from_run_id: str | None = None

    def config_hash(self) -> str:
        """SHA-256 of the manifest: equal config gives an equal hash, whichever run wrote it."""
        return sha256_hex(canonical_json(self.model_dump(mode="json")))
