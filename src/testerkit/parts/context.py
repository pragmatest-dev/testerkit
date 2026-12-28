"""Spec context for spec-driven testing.

The PartContext bridges part specifications and test execution by:
1. Loading and holding the part spec
2. Providing limit derivation from characteristics
3. Tracking channel/pin mapping for measurement traceability
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from testerkit.models.enums import Comparator
from testerkit.models.part import PartCharacteristic, PartDefinition
from testerkit.models.test_config import Limit

if TYPE_CHECKING:
    from testerkit.models.test_config import FixtureDefinition


class PartContext:
    """Context for spec-driven testing.

    Holds part spec and provides methods to derive limits and track
    channel traceability through the test execution.

    Example usage:
        spec = PartContext.from_file("parts/power_board.yaml")

        # Get limit for a characteristic at specific conditions
        limit = spec.get_limit("output_voltage", temperature=25, load=0.1)

        # Get pin info for traceability
        pin_info = spec.get_pin_info("output_voltage")
    """

    def __init__(
        self,
        part: PartDefinition,
        fixture: FixtureDefinition | None = None,
    ):
        """Initialize spec context.

        Args:
            part: Loaded Part specification.
            fixture: Optional fixture config for channel routing.
        """
        self.part = part
        self.fixture = fixture

        # Build lookup cache: pin -> [char_ids]
        self._char_by_pin: dict[str, list[str]] = {}

        for char_id, char in part.characteristics.items():
            all_pins = self._get_char_pins(char)
            for pin in all_pins:
                if pin not in self._char_by_pin:
                    self._char_by_pin[pin] = []
                self._char_by_pin[pin].append(char_id)

    def _get_char_pins(self, char: PartCharacteristic) -> list[str]:
        """Get all pin references for a characteristic."""
        pins = list(char.resolved_pins)

        # Net reference - find matching pin by net name
        if char.net and not pins:
            net_pins = self.part.get_pins_by_net(char.net)
            if net_pins:
                pins.append(net_pins[0])

        return pins

    @classmethod
    def from_file(
        cls,
        spec_path: str | Path,
        fixture: FixtureDefinition | None = None,
    ) -> PartContext:
        """Load spec context from YAML file."""
        from testerkit.store import load_part

        part = load_part(Path(spec_path))
        return cls(part, fixture)

    def get_limit(
        self,
        char_id: str,
        guardband_pct: float = 0.0,
        comparator: Comparator | None = None,
        limit_low: float | None = None,
        limit_high: float | None = None,
        guardband_abs: float = 0.0,
        **conditions: Any,
    ) -> Limit | None:
        """Derive test limit from a characteristic.

        Args:
            char_id: PartCharacteristic ID (e.g., "output_voltage").
            guardband_pct: Percentage to tighten the limit by.
            guardband_abs: Amount to tighten each end by, in the characteristic's unit;
                not together with ``guardband_pct``.
            comparator: Override comparator (defaults to GELE).
            limit_low: Explicit low limit override.
            limit_high: Explicit high limit override.
            **conditions: Condition parameters (e.g., temperature=25, load=0.1).

        Returns:
            Limit with derived low/high bounds, characteristic, and spec_ref; ``None`` when
            the band gives nothing to judge by.

        Raises:
            KeyError: If characteristic not found.
            ConfigError: If conditions are given and a `when:` name of the characteristic's
                bands is not among them.
        """
        char = self.part.characteristics.get(char_id)
        if char is None:
            raise KeyError(f"PartCharacteristic '{char_id}' not found in part '{self.part.id}'")

        from testerkit.execution.limits import check_condition_names, derive_limit

        if conditions:  # a misspelled name would leave a wider band to judge by
            check_condition_names(char, conditions, char_id=char_id, part_id=self.part.id)

        cmp = comparator or Comparator.GELE

        return derive_limit(
            char,
            conditions=conditions if conditions else None,
            guardband_pct=guardband_pct,
            guardband_abs=guardband_abs,
            comparator=cmp,
            limit_low=limit_low,
            limit_high=limit_high,
            char_id=char_id,
            part_id=self.part.id,
        )

    def get_pin_info(self, char_id: str) -> dict[str, Any]:
        """Get pin information for a characteristic.

        Returns info useful for measurement traceability.
        """
        char = self.part.characteristics.get(char_id)
        if char is None:
            return {}

        all_pins = self._get_char_pins(char)

        result: dict[str, Any] = {
            "pin": char.pin or (all_pins[0] if all_pins else None),
            "pins": all_pins,
            "uut_pin": None,
            "net": char.net,
            "fixture_connection": None,
            "instrument_channel": None,
        }

        if all_pins:
            primary_pin_id = all_pins[0]
            pin = self.part.pins.get(primary_pin_id)
            if pin:
                result["uut_pin"] = pin.designator
                if pin.net is not None:
                    result["net"] = pin.net

                if self.fixture:
                    connection = self.fixture.connection_for_pin(
                        primary_pin_id, char.function, pin.net
                    )
                    if connection is not None:
                        result["fixture_connection"] = connection.name
                        result["instrument_channel"] = connection.instrument_channel

        return result

    def get_all_characteristics_for_pin(self, pin_id: str) -> list[str]:
        """Get all characteristic IDs that reference a pin."""
        return self._char_by_pin.get(pin_id, [])

    def list_characteristics(self) -> list[str]:
        """List all characteristic IDs."""
        return list(self.part.characteristics.keys())

    def list_pins(self) -> list[str]:
        """List all pin IDs."""
        return list(self.part.pins.keys())
