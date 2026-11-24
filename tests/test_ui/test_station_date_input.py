"""The plain date input behind the station-day Since / Until pickers (D28 P1b).

A station day is compared to the day cell as typed, so the picker must not convert the picked
date by the viewer's offset the way ``utc_date_input`` does. Pure functions; the pages' wiring is
checked by what they import.
"""

from __future__ import annotations

import pytest

from testerkit.ui.pages import explore, metrics_page
from testerkit.ui.shared import components
from testerkit.ui.shared.components import parse_station_date


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-09-26", "2026-09-26"),
        ("2026/09/26", "2026-09-26"),
        ("  2026-09-26 ", "2026-09-26"),
        ("", None),
        ("   ", None),
    ],
)
def test_parse_station_date_passes_a_date_through_unconverted(
    text: str, expected: str | None
) -> None:
    assert parse_station_date(text) == expected


@pytest.mark.parametrize("text", ["2026-09", "2026-9-26", "26-09-2026", "2026-02-30", "x"])
def test_parse_station_date_rejects_a_partial_or_impossible_date(text: str) -> None:
    with pytest.raises(ValueError, match="date"):
        parse_station_date(text)


def test_measurements_and_metrics_pickers_are_station_dates() -> None:
    for page in (explore, metrics_page):
        assert page.station_date_input is components.station_date_input
        assert not hasattr(page, "utc_date_input")
