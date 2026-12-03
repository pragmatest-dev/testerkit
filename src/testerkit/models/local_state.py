"""Per-checkout tool state: the values an operator typed recently (``.testerkit/local.yaml``).

Not a definition: nothing here describes the test, so it is not versioned and no file kind
points at it. It holds the last few answers to each prompted input so the next prompt can
offer them. It carries no ``data_dir`` (Y141) and never a serial number.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

RECENT_LIMIT = 3
"""Values remembered per input."""


class LocalState(BaseModel):
    """The recent answers to prompted inputs, newest first, keyed by the input's name."""

    model_config = ConfigDict(extra="forbid")

    recent: dict[str, list[str]] = Field(default_factory=dict)

    def suggestions(self, field: str) -> list[str]:
        """The remembered values of *field*, newest first."""
        return list(self.recent.get(field, []))

    def remember(self, field: str, value: str) -> None:
        """Put *value* first among *field*'s recent values; keep the newest :data:`RECENT_LIMIT`."""
        value = value.strip()
        if not value:
            return
        kept = [old for old in self.recent.get(field, []) if old != value]
        self.recent[field] = [value, *kept][:RECENT_LIMIT]
