"""Discovery plugin interface, registry, and orchestrator.

Built-in plugins live in sibling modules (visa.py, ni.py, serial.py,
lxi.py). Third-party plugins are loaded via entry points.

Extending discovery
~~~~~~~~~~~~~~~~~~~
Subclass ``InstrumentDiscovery`` (an instrument that answers a scan) or
``FixtureDiscovery`` (a self-identifying fixture: a controller, an ID chip or
reader), set ``name``, and declare an entry point::

    # my_package/discovery.py
    from testerkit.instruments.discovery import InstrumentDiscovery
    from testerkit.models.instrument import InstrumentInfo

    class SrsDiscovery(InstrumentDiscovery):
        name = "srs"
        def discover(self) -> list[str]: ...
        def get_info(self, resource_name: str) -> InstrumentInfo | None: ...

    # pyproject.toml
    # [project.entry-points."testerkit.discovery"]
    # srs = "my_package.discovery:SrsDiscovery"
"""

from __future__ import annotations

import abc
import logging
from typing import Any

from pydantic import ValidationError

from testerkit.models.instrument import InstrumentInfo, SearchProblem

logger = logging.getLogger(__name__)

# =============================================================================
# Plugin base classes + auto-registration
# =============================================================================

_PROTOCOL_REGISTRY: dict[str, _Discovery] = {}


class _Discovery(abc.ABC):
    """What both discovery base classes share: the registry and the two methods.

    Subclass ``InstrumentDiscovery`` or ``FixtureDiscovery`` and set ``name`` to
    auto-register. Each plugin provides:

    - ``discover()`` — scan for available resources (SLOW, setup-time only)
    - ``get_info(resource_name)`` — query a specific resource's identity (FAST)
    """

    name: str

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        if hasattr(cls, "name"):
            _PROTOCOL_REGISTRY[cls.name] = cls()

    @abc.abstractmethod
    def discover(self) -> list[str]:
        """Scan for available resource names."""

    @abc.abstractmethod
    def get_info(self, resource_name: str) -> InstrumentInfo | None:
        """Query identity for a specific resource."""

    def _search_problem(self, found: list[str]) -> SearchProblem | None:
        """What kept a scan that returned *found* from searching all it should."""
        return None


class InstrumentDiscovery(_Discovery):
    """Discovery plugin for instruments; ``station setup`` and ``testerkit discover`` scan it."""


class FixtureDiscovery(_Discovery):
    """Discovery plugin for self-identifying fixtures; ``fixture setup`` scans it."""


def get_protocol(name: str) -> _Discovery | None:
    """Get the discovery plugin registered under *name*."""
    return _PROTOCOL_REGISTRY.get(name)


def list_protocols() -> list[str]:
    """List the names of all registered discovery plugins."""
    return list(_PROTOCOL_REGISTRY.keys())


# =============================================================================
# Shared Utilities
# =============================================================================


def check_import(module: str, install_hint: str) -> None:
    """Check if an optional dependency is available.

    *install_hint* is the error only when *module*'s own package is not installed; any other
    failure of the import is raised as it is.
    """
    try:
        __import__(module)
    except ModuleNotFoundError as e:
        if e.name and (module == e.name or module.startswith(f"{e.name}.")):
            raise ImportError(install_hint) from e
        raise


def is_standard_idn(idn_response: str) -> bool:
    """Whether a reply has the four fields IEEE 488.2 defines for ``*IDN?``.

    Any other number (an error message, a manufacturer with a comma in its name) leaves open
    which field is which.
    """
    return idn_response.count(",") == 3


def parse_idn(idn_response: str) -> InstrumentInfo:
    """Parse IEEE 488.2 *IDN? response into InstrumentInfo.

    Standard format: "Manufacturer,Model,Serial,Firmware"

    Handles common deviations (extra fields, missing fields, whitespace). A serial of ``0``
    is none: the standard's word for "not available".
    """
    if not idn_response:
        return InstrumentInfo()

    parts = [p.strip() for p in idn_response.split(",")]

    return InstrumentInfo(
        manufacturer=parts[0] if len(parts) > 0 and parts[0] else None,
        model=parts[1] if len(parts) > 1 and parts[1] else None,
        serial_number=parts[2] if len(parts) > 2 and parts[2] not in ("", "0") else None,
        firmware=parts[3] if len(parts) > 3 and parts[3] else None,
    )


# =============================================================================
# Unified Discovery Interface
# =============================================================================


def _iter_protocols(
    protocols: list[str] | None = None,
    plugin_class: type[_Discovery] = InstrumentDiscovery,
) -> list[tuple[str, _Discovery]]:
    """Resolve plugin names to their handlers; only plugins that subclass *plugin_class*."""
    if protocols is None:
        protocols = list_protocols()
    result = []
    for name in protocols:
        handler = get_protocol(name)
        if handler is not None and isinstance(handler, plugin_class):
            result.append((name, handler))
    return result


def _not_searched(exc: ImportError) -> SearchProblem:
    """The problem of a source whose package is missing."""
    return SearchProblem(searched=False, message=f"Not searched. {exc}")


def discover(
    protocols: list[str] | None = None,
    plugin_class: type[_Discovery] = InstrumentDiscovery,
    *,
    problems: dict[str, SearchProblem] | None = None,
) -> dict[str, list[str]]:
    """Scan the discovery plugins for resource names.

    Args:
        protocols: Plugin names to scan, or None for every registered plugin of
            *plugin_class*.
        plugin_class: ``InstrumentDiscovery`` (default) or ``FixtureDiscovery``.
        problems: Filled with plugin name to why it could not search.

    Returns:
        Dict mapping plugin name to the resource names found.
    """
    results: dict[str, list[str]] = {}
    for name, proto in _iter_protocols(protocols, plugin_class):
        try:
            results[name] = proto.discover()
            if problems is not None and (problem := proto._search_problem(results[name])):
                problems[name] = problem
        except Exception as exc:
            if problems is not None and isinstance(exc, ImportError):
                problems[name] = _not_searched(exc)
            logger.debug("Discovery protocol %s failed: %s", name, exc)
            results[name] = []
    return results


def get_info(protocol: str, resource_name: str) -> InstrumentInfo | None:
    """Get instrument info using the specified protocol.

    Returns:
        InstrumentInfo or None if query fails or protocol not registered
    """
    handler = get_protocol(protocol)
    if handler is None:
        return None
    return handler.get_info(resource_name)


def discover_and_identify(
    protocols: list[str] | None = None,
    plugin_class: type[_Discovery] = InstrumentDiscovery,
    *,
    problems: dict[str, SearchProblem] | None = None,
) -> dict[str, list[tuple[str, InstrumentInfo | None]]]:
    """Scan the discovery plugins and query each resource's identity.

    This is the most comprehensive (and slowest) discovery function.
    """
    results: dict[str, list[tuple[str, InstrumentInfo | None]]] = {}
    for name, proto in _iter_protocols(protocols, plugin_class):
        try:
            resources = proto.discover()
            if problems is not None and (problem := proto._search_problem(resources)):
                problems[name] = problem
        except Exception as exc:
            if problems is not None and isinstance(exc, ImportError):
                problems[name] = _not_searched(exc)
            logger.debug("Discovery protocol %s failed: %s", name, exc)
            results[name] = []
            continue
        try:
            results[name] = [(r, _identify(proto, r, problems)) for r in resources]
        except Exception as exc:
            logger.debug("Discovery protocol %s failed: %s", name, exc)
            results[name] = []
    return results


def _identify(
    proto: _Discovery, resource_name: str, problems: dict[str, SearchProblem] | None
) -> InstrumentInfo | None:
    """The identity of a resource that was found. A missing package, or an identity that a
    plugin states wrongly, leaves it unidentified."""
    try:
        return proto.get_info(resource_name)
    except ImportError as exc:
        if problems is not None:
            problems[proto.name] = SearchProblem(searched=True, message=f"Not identified. {exc}")
        logger.debug("Discovery protocol %s could not identify: %s", proto.name, exc)
        return None
    except (AttributeError, ValueError) as exc:  # also an old field, such as ``info.serial``
        said = str(exc)
        if isinstance(exc, ValidationError):
            said = exc.errors()[0]["msg"].removeprefix("Value error, ")
        if problems is not None:
            problems[proto.name] = SearchProblem(searched=True, message=f"Not identified. {said}")
        logger.debug("Discovery protocol %s could not identify: %s", proto.name, exc)
        return None
