"""Parameter types the HTTP routes and the MCP tools share, so both refuse the same values.

A value of the wrong form is a 422 that names the parameter (Y213, Y218 (27)). An empty string
passes: it already counted as not given.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator
from pydantic_core import PydanticCustomError

# The forms the store can compare: Python also reads 20260131, 2026-W05 and 2026-01-31T14.
_DATE_OR_TIME = re.compile(r"\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}.*)?")


def _iso_time(value: str) -> str:
    if value:
        try:
            datetime.fromisoformat(value)
            readable = _DATE_OR_TIME.fullmatch(value) is not None
        except ValueError:
            readable = False
        if not readable:
            raise PydanticCustomError(
                "iso_time", "Not a date or time such as 2026-01-31 or 2026-01-31T14:00:00Z"
            )
    return value


def _uuid_text(value: str) -> str:
    if value:
        try:
            UUID(value)
        except ValueError:
            raise PydanticCustomError("uuid_text", "Not a full UUID") from None
    return value


def _file_uri(value: str) -> str:
    if not value.startswith("file://"):
        raise PydanticCustomError("file_uri", "Not a file:// URI")
    return value


IsoTime = Annotated[str, AfterValidator(_iso_time)]
UuidText = Annotated[str, AfterValidator(_uuid_text)]
FileUri = Annotated[str, AfterValidator(_file_uri)]
Period = Literal["day", "week", "month"]
