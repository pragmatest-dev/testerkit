"""The parts of a run's saved configuration, as a reader of ``run_config.yaml`` names them.

The file itself is a flat map of project path to that file's text. A *section* is one
definition among those files (the ``testerkit.yaml`` settings, the station, part, fixture,
instrument definitions, sequences and profile). The SHA-256 of the file's text is the run
row's ``config_hash``.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from testerkit.data._json_numbers import spell_floats

# Which config entity a section is. One per operator-UI entity page.
SectionKind = Literal["project", "profile", "station", "part", "fixture", "instrument", "sequence"]

# Where a section's content came from. ``committed``: the file is the one at the run's
# commit. ``modified``: it differs, or is not in git. ``inline``: given inline by the run.
SectionSource = Literal["committed", "modified", "inline"]


def canonical_json(value: Any) -> str:
    """The one JSON text of a value: sorted keys, no spaces, UTF-8 characters kept."""
    return json.dumps(
        spell_floats(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def sha256_hex(text: str) -> str:
    """SHA-256 of *text* (UTF-8) as 64 lowercase hex characters."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class ConfigSection(BaseModel):
    """One definition among the files a run used."""

    model_config = ConfigDict(extra="forbid")

    kind: SectionKind
    name: str
    # ``None`` when it is not known whether the file was committed.
    source: SectionSource | None = None
    # The key of the definition's file in ``run_config.yaml``.
    path: str


class LaunchValue(BaseModel):
    """A name and value that came from the launch (an environment variable or a flag)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    value: str
