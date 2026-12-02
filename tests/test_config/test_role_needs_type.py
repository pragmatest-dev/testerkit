"""A role names its instrument class, directly or through its definition (L5 review M3).

The loader fills a missing ``type`` from the definition; the model itself refuses a role that
has neither, so a station no writer could save is never one the loader then rejects.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from testerkit.models.station import StationDefinition, StationInstrumentConfig


def test_a_role_with_neither_type_nor_definition_is_refused() -> None:
    with pytest.raises(ValidationError, match="needs `type`, or a `definition`"):
        StationInstrumentConfig(driver="x.Y", resource_name="GPIB::1")


def test_a_station_with_such_a_role_is_refused() -> None:
    with pytest.raises(ValidationError, match="needs `type`"):
        StationDefinition.model_validate(
            {"id": "bench", "instruments": {"psu": {"driver": "x.Y", "resource_name": "G::1"}}}
        )


def test_a_type_alone_or_a_definition_alone_is_enough() -> None:
    assert StationInstrumentConfig(type="psu", mock=True).type == "psu"
    assert StationInstrumentConfig(definition="generic_psu", mock=True).definition == "generic_psu"
