"""Serial port discovery via pyserial."""

from __future__ import annotations

import logging

from testerkit.instruments.discovery._base import InstrumentDiscovery, check_import
from testerkit.models.instrument import InstrumentInfo

logger = logging.getLogger(__name__)


def _check_pyserial() -> None:
    """Check if pyserial is available."""
    check_import(
        "serial.tools.list_ports",
        "Protocol 'serial' requires pyserial. Install with: pip install pyserial",
    )


def discover_serial() -> list[str]:
    """Scan for serial ports.

    Returns:
        A VISA address per port (e.g. ["ASRL3::INSTR", "ASRL/dev/ttyUSB0::INSTR"]);
        on Windows the number is the COM port's.
    """
    _check_pyserial()
    import serial.tools.list_ports

    try:
        ports = [port.device for port in serial.tools.list_ports.comports()]
    except OSError as exc:
        logger.debug("Serial discovery failed: %s", exc)
        return []
    return [f"ASRL{port.removeprefix('COM')}::INSTR" for port in ports]


class SerialDiscovery(InstrumentDiscovery):
    """Serial port discovery protocol."""

    name = "serial"

    def discover(self) -> list[str]:
        return discover_serial()

    def get_info(self, resource_name: str) -> InstrumentInfo | None:
        """``None``: the port only knows its USB adapter, never the instrument behind it."""
        return None
