"""9.91E37 is judged like any number (Y287): the limit says what is plausible."""

from __future__ import annotations

from testerkit.models.test_config import Limit


def test_a_one_sided_limit_passes_it_and_an_upper_end_fails_it() -> None:
    assert 9.91e37 in Limit(low=1)
    assert 9.91e37 not in Limit(low=3, high=5)
