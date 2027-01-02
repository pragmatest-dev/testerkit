"""A renamed field of a class that code can construct is an error under its old name."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from testerkit.data.events import InstrumentReserved, MeasurementRecorded, SiteEnded
from testerkit.data.models import Measurement, RefusesOldNames, TestVector


@pytest.mark.parametrize(
    ("cls", "old", "new"),
    [
        (Measurement, "timestamp", "measured_at"),
        (MeasurementRecorded, "measurement_timestamp", "measured_at"),
        (SiteEnded, "error_message", "message"),
        (InstrumentReserved, "waited_ms", "waited_seconds"),
        (TestVector, "param_units", "input_units"),
        (TestVector, "param_source_methods", "input_source_methods"),
        (TestVector, "observation_units", "output_units"),
        (TestVector, "observation_pins", "output_pins"),
        (TestVector, "observation_source_methods", "output_source_methods"),
    ],
)
def test_the_old_name_is_refused(cls: type[RefusesOldNames], old: str, new: str) -> None:
    with pytest.raises(ValidationError, match=f"has no '{old}'; it is now '{new}'"):
        cls.model_validate({old: None})

    assert new in cls.model_fields
