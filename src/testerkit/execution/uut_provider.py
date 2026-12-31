"""Pluggable UUT identity providers for multi-site fixtures.

A UUTProvider resolves device-under-test identity for each fixture site.
Built-in providers handle CLI args and environment variables. Users can
implement the protocol for MES systems, barcode scanners, etc.
"""

import os
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from testerkit.data.models import UUT
from testerkit.execution.sites import resolve_site_token, site_label
from testerkit.renamed import check_renamed_variables

if TYPE_CHECKING:
    from testerkit.execution.sites import ResolvedSite


class UUTProviderError(ValueError):
    """Error resolving UUT identity for a site."""


@runtime_checkable
class UUTProvider(Protocol):
    """Protocol for resolving UUT identity per site."""

    def get_uut(self, site_index: int) -> UUT:
        """Return UUT identity for the given site.

        Args:
            site_index: 0-based fixture site index.

        Returns:
            UUT with at least ``serial`` populated.

        Raises:
            ValueError: If no UUT identity is available for the site.
        """
        ...


def _refuse_one_serial_twice(serials: dict[int, str], sites: list["ResolvedSite"] | None) -> None:
    """Each site tests its own unit: one serial for two of them is a mistake."""
    names = {site.site_index: site.site_name for site in sites or []}
    seen: dict[str, str] = {}
    for site_index, serial in sorted(serials.items()):
        if not serial:
            continue
        label = site_label(names.get(site_index), site_index)
        if serial in seen:
            raise UUTProviderError(
                f"sites {seen[serial]} and {label} are both given the serial {serial!r}; "
                "each site tests its own unit"
            )
        seen[serial] = label


class CLIUUTProvider:
    """Resolves UUT identity from CLI arguments.

    Supports three modes:
    - Single serial: applied to all sites (``--uut-serial-number SN001``)
    - Named per-site: ``--uut-serial-numbers left=SN001,right=SN002`` (by site name)
    - Indexed per-site: ``--uut-serial-numbers 0=SN001,1=SN002`` (by site_index)
    - Positional per-site: ``--uut-serial-numbers SN001,SN002`` (maps to sites in order)

    Part number, revision, and lot number are shared across all sites
    (they come from the same part).
    """

    def __init__(
        self,
        *,
        serial: str | None = None,
        serials: dict[int, str] | None = None,
        part_number: str | None = None,
        revision: str | None = None,
        lot_number: str | None = None,
    ) -> None:
        if serial and serials:
            raise UUTProviderError(
                "Specify either 'serial' (all sites) or 'serials' (per-site), not both"
            )
        self._serial = (serial or "").strip()  # one nobody gave stays empty
        self._serials: dict[int, str] = {i: s.strip() for i, s in (serials or {}).items()}
        self._part_number = part_number
        self._revision = revision
        self._lot_number = lot_number

    def get_uut(self, site_index: int) -> UUT:
        """Return UUT for site. Single serial applies to all sites."""
        if not self._serials:
            serial = self._serial
        elif site_index in self._serials:
            serial = self._serials[site_index]
        else:
            available = ", ".join(str(i) for i in sorted(self._serials))
            raise UUTProviderError(
                f"No UUT serial for site {site_index}. Available site indices: {available}"
            )

        return UUT(
            uut_serial_number=serial,
            uut_part_number=self._part_number,
            uut_revision=self._revision,
            uut_lot_number=self._lot_number,
        )

    @staticmethod
    def parse_serials(
        raw: str,
        sites: list["ResolvedSite"] | None = None,
    ) -> dict[int, str]:
        """Parse a ``--uut-serial-numbers`` string into a site_index→serial dict.

        Supports three formats (auto-detected):
        - **Indexed:** ``0=SN001,1=SN002``
        - **Named:** ``left=SN001,right=SN002`` (resolved via site names)
        - **Positional:** ``SN001,SN002`` (requires ``sites`` for mapping)

        For the named format, the key is resolved first as an integer
        (site_index); if that fails, it is matched against site names.

        Args:
            raw: Raw CLI string.
            sites: Resolved fixture sites. Required for positional format and
                for resolving name-based keys.

        Returns:
            Dict mapping site_index → serial.

        Raises:
            UUTProviderError: A key is malformed, doesn't resolve to a
                known site, or two keys resolve to the same
                ``site_index`` (bijection violation — see the
                site-model contract's "no site fed twice" rule).
        """
        parts = [p.strip() for p in raw.split(",")]

        # Auto-detect: if any part has '=', treat all as keyed
        if any("=" in p for p in parts):
            serials: dict[int, str] = {}
            for part in parts:
                if "=" not in part:
                    raise UUTProviderError(
                        f"Invalid --uut-serial-numbers format: '{part}'. "
                        "Expected 'index=serial' or 'name=serial' pairs."
                    )
                key, serial = part.split("=", 1)
                key = key.strip()
                serial = serial.strip()

                try:
                    site_index = resolve_site_token(key, sites or [])
                except ValueError as exc:
                    raise UUTProviderError(str(exc)) from exc

                if site_index in serials:
                    raise UUTProviderError(
                        f"--uut-serial-numbers key '{key}' resolves to site_index "
                        f"{site_index}, already assigned serial "
                        f"{serials[site_index]!r} by an earlier key."
                    )
                serials[site_index] = serial
            _refuse_one_serial_twice(serials, sites)
            return serials

        # Positional: need sites to map
        if sites is None:
            raise UUTProviderError(
                "Positional --uut-serial-numbers (no index= prefix) requires a "
                "multi-site fixture config to determine site order."
            )
        if len(parts) != len(sites):
            raise UUTProviderError(
                f"--uut-serial-numbers has {len(parts)} serial(s) "
                f"but fixture has {len(sites)} site(s)"
            )
        serials = {site.site_index: serial for site, serial in zip(sites, parts)}
        _refuse_one_serial_twice(serials, sites)
        return serials

    @classmethod
    def from_cli_args(
        cls,
        uut_serial: str | None,
        uut_serials: str | None,
        *,
        sites: list["ResolvedSite"] | None = None,
        part_number: str | None = None,
        revision: str | None = None,
        lot_number: str | None = None,
    ) -> "CLIUUTProvider":
        """Create from pytest CLI option values.

        Args:
            uut_serial: Single serial (``--uut-serial-number``).
            uut_serials: Comma-separated serials, either keyed
                (``0=SN1,1=SN2`` or ``left=SN1,right=SN2``) or
                positional (``SN1,SN2``).
            sites: Resolved fixture sites. Required when
                using positional ``--uut-serial-numbers`` or name keys.
        """
        if uut_serials:
            serials_dict = cls.parse_serials(uut_serials, sites)
            return cls(
                serials=serials_dict,
                part_number=part_number,
                revision=revision,
                lot_number=lot_number,
            )

        return cls(
            serial=uut_serial,
            part_number=part_number,
            revision=revision,
            lot_number=lot_number,
        )


class EnvironmentUUTProvider:
    """Resolves UUT identity from environment variables.

    Variable naming convention:
    - ``TESTERKIT_UUT_SERIAL_NUMBER`` — single serial for all sites
    - ``TESTERKIT_UUT_SERIAL_NUMBER_SITE_<N>`` — per-site serial by index
    - ``TESTERKIT_UUT_PART_NUMBER`` — shared part number
    - ``TESTERKIT_UUT_REVISION`` — shared revision
    - ``TESTERKIT_UUT_LOT_NUMBER`` — shared lot number
    """

    def get_uut(self, site_index: int) -> UUT:
        """Return UUT from environment variables."""
        check_renamed_variables()
        # Try site-specific first, then global
        env_key = f"TESTERKIT_UUT_SERIAL_NUMBER_SITE_{site_index}"
        serial = (
            os.environ.get(env_key, "").strip()
            or os.environ.get("TESTERKIT_UUT_SERIAL_NUMBER", "").strip()
        )

        if not serial:
            raise UUTProviderError(
                f"No UUT serial in environment for site {site_index}. "
                f"Set {env_key} or TESTERKIT_UUT_SERIAL_NUMBER."
            )

        return UUT(
            uut_serial_number=serial,
            uut_part_number=os.environ.get("TESTERKIT_UUT_PART_NUMBER"),
            uut_revision=os.environ.get("TESTERKIT_UUT_REVISION"),
            uut_lot_number=os.environ.get("TESTERKIT_UUT_LOT_NUMBER"),
        )
