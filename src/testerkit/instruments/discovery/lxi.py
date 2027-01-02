"""LXI (LAN eXtensions for Instruments) discovery via mDNS.

Discovers networked instruments advertising the ``_lxi._tcp.local.`` service
type and retrieves identity from the standard ``/lxi/identification`` HTTP
endpoint defined by the LXI specification.

Requires the optional ``zeroconf`` package::

    pip install zeroconf
    # or: pip install testerkit[lxi]
"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from urllib.request import urlopen

from testerkit.instruments.discovery._base import InstrumentDiscovery, check_import
from testerkit.models.instrument import InstrumentInfo

logger = logging.getLogger(__name__)

_LXI_SERVICE_TYPE = "_lxi._tcp.local."

# The web port each scanned address announced; the VISA address has no place for it.
_web_ports: dict[str, int] = {}


def discover_lxi(timeout: float = 3.0) -> list[str]:
    """Browse mDNS for LXI instruments.

    Returns a ``TCPIP::{ip}::INSTR`` VISA address per announced IPv4 address.

    Args:
        timeout: Seconds to wait for mDNS responses.

    Raises:
        ImportError: If zeroconf is not installed.
    """
    check_import(
        "zeroconf",
        "Protocol 'lxi' requires zeroconf. Install with: pip install zeroconf",
    )
    import threading

    from zeroconf import IPVersion, ServiceBrowser, ServiceListener, Zeroconf

    resources: list[str] = []
    lock = threading.Lock()

    class _Listener(ServiceListener):
        def add_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            info = zc.get_service_info(type_, name)
            if info is None:
                return
            for addr in info.parsed_addresses(IPVersion.V4Only):
                resource = f"TCPIP::{addr}::INSTR"
                with lock:
                    resources.append(resource)
                    if info.port:
                        _web_ports[resource] = info.port

        def remove_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            pass

        def update_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            pass

    zc = Zeroconf()
    try:
        ServiceBrowser(zc, _LXI_SERVICE_TYPE, _Listener())
        threading.Event().wait(timeout)
    finally:
        zc.close()

    return resources


def _parse_resource(resource: str) -> str:
    """The IP address in ``TCPIP::{ip}::INSTR``.

    Raises:
        ValueError: If the resource string is not in the expected format.
    """
    parts = resource.split("::")
    if len(parts) != 3 or parts[0] != "TCPIP" or parts[2] != "INSTR":
        raise ValueError(f"Invalid LXI resource string: {resource!r}")
    return parts[1]


def get_info_lxi(resource: str, timeout: float = 5.0) -> InstrumentInfo | None:
    """Fetch ``/lxi/identification`` XML and parse into InstrumentInfo.

    Args:
        resource: ``TCPIP::{ip}::INSTR`` resource string.
        timeout: HTTP request timeout in seconds.

    Returns:
        InstrumentInfo or None if the request or parsing fails.
    """
    try:
        ip = _parse_resource(resource)
    except ValueError:
        return None

    try:
        url = f"http://{ip}:{_web_ports.get(resource, 80)}/lxi/identification"
        with urlopen(url, timeout=timeout) as resp:  # noqa: S310
            xml_bytes = resp.read()
    except (OSError, ValueError) as exc:
        logger.debug("LXI get_info failed for %s: %s", resource, exc)
        return None

    return _parse_identification_xml(xml_bytes)


def _parse_identification_xml(xml_bytes: bytes) -> InstrumentInfo | None:
    """Parse LXI identification XML into InstrumentInfo.

    The XML contains elements like ``<Manufacturer>``, ``<Model>``,
    ``<SerialNumber>``, ``<FirmwareRevision>`` (case may vary by vendor).
    """
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return None

    def _find(tag: str) -> str | None:
        for elem in root.iter():
            local = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if local.lower() == tag.lower():
                text = (elem.text or "").strip()
                return text if text else None
        return None

    return InstrumentInfo(
        manufacturer=_find("Manufacturer"),
        model=_find("Model"),
        serial_number=_find("SerialNumber"),
        firmware=_find("FirmwareRevision"),
    )


class LxiDiscovery(InstrumentDiscovery):
    """LXI/mDNS discovery protocol."""

    name = "lxi"

    def discover(self) -> list[str]:
        return discover_lxi()

    def get_info(self, resource_name: str) -> InstrumentInfo | None:
        return get_info_lxi(resource_name)
