"""The sentences and figures of the Metrics screen and command that depend on what is shown."""

from __future__ import annotations

from types import SimpleNamespace

from testerkit.data.measurement_text import statistic_text
from testerkit.ui.pages.metrics_page import _ppk_caption, _yield_note


def test_the_left_out_count_is_that_of_the_rows_shown() -> None:
    rows = [SimpleNamespace(readings_left_out=1) for _ in range(20)]

    assert _ppk_caption(rows, "first") == (
        "Readings of each unit: first per unit. 15 left out of the rows shown."
    )


def test_the_yield_note_names_runs_per_unit_only_with_the_table_that_shows_it() -> None:
    assert "runs per unit" not in _yield_note(sequences=1)
    assert "Total yield and runs per unit count the runs in it." in _yield_note(sequences=2)


def test_a_small_figure_keeps_its_digits() -> None:
    assert statistic_text(3.2846, 4) == "3.2846"
    assert statistic_text(2.1e-7, 4) == "2.1e-07"
    assert statistic_text(None, 4) == "0.0000"
