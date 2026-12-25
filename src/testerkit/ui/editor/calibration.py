"""One reading of a calibration date, as a run reads it. No UI code here."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import TypeAdapter, ValidationError

from testerkit.models.instrument import CalibrationInfo

_DATE = TypeAdapter(date)


def as_date(value: Any) -> date | None:
    """A file's date as an asset loads it (text, a number of seconds); ``None`` when it is
    not one."""
    try:
        return _DATE.validate_python(value)
    except ValidationError:
        return None


def calibration(due: date | None, today: date) -> tuple[str, str]:
    """The tone ("", "warn" or "fail") and the words for a calibration due on ``due``."""
    days = CalibrationInfo(due_date=due).days_until_due(today)
    if days is None:
        return "", "no calibration date"
    if days < 0:
        return "fail", f"{-days} day{'' if days == -1 else 's'} overdue"
    if days == 0:
        return "warn", "due today"
    if days < 100:
        return "warn" if days < 30 else "", f"{days} day{'' if days == 1 else 's'} left"
    return "", f"{round(days / 30.4)} months left"
