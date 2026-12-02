"""Instrument-specific logic: resolving station instruments, finding directories.

Persistence (load/save) lives in testerkit.store.
"""

from __future__ import annotations

from pathlib import Path

from testerkit.config_errors import ConfigError
from testerkit.models.instrument import CalibrationInfo, InstrumentInfo, InstrumentRecord
from testerkit.models.instrument_asset import InstrumentAssetFile
from testerkit.models.station import StationDefinition


def resolve_station_instruments(
    station_config: StationDefinition,
    instrument_files: dict[str, InstrumentAssetFile],
) -> dict[str, InstrumentRecord]:
    """Resolve station instruments to full records.

    Takes a StationDefinition model and instrument asset files, and produces
    complete InstrumentRecord objects for each instrument role.
    """
    records: dict[str, InstrumentRecord] = {}
    instruments_mapping = station_config.instruments or {}

    for role, inst_config in instruments_mapping.items():
        resource_name = inst_config.resource_name or ""
        protocol = "visa"
        driver = inst_config.driver
        info = InstrumentInfo()
        calibration = CalibrationInfo()
        definition = inst_config.definition

        asset = instrument_files.get(role)
        if asset:
            protocol = asset.protocol or protocol
            driver = driver or asset.driver
            info = asset.info
            calibration = asset.calibration
            definition = definition or asset.catalog_ref

        records[role] = InstrumentRecord(
            role=role,
            instrument_id=role,
            resource_name=resource_name,
            protocol=protocol,
            info=info,
            calibration=calibration,
            driver=driver,
            definition=definition,
            serial_number=inst_config.serial_number,
        )

    return records


def check_identical_definitions_are_pinned(
    station_config: StationDefinition, mock_all: bool
) -> None:
    """Two real roles of one definition need a resource name or serial number each.

    Without one, nothing tells the two instruments apart, so an identity check could
    pass with the roles swapped. Mocked roles (per role, or all with *mock_all*) are
    skipped.

    Raises:
        ConfigError: Naming the roles and the fix.
    """
    unpinned: dict[str, list[str]] = {}
    for role, config in (station_config.instruments or {}).items():
        if mock_all or config.mock or not config.definition:
            continue
        if config.resource_name or config.serial_number:
            continue
        unpinned.setdefault(config.definition, []).append(role)
    for definition, roles in unpinned.items():
        if len(roles) > 1:
            raise ConfigError(
                field=f"instruments.{roles[1]}",
                problem=(
                    f"roles {', '.join(repr(r) for r in roles)} share the definition "
                    f"{definition!r} and none sets resource_name or serial_number"
                ),
                fix="give each role a `resource_name` or a `serial_number` that tells them apart",
            )


def _find_directory(dirname: str, start_path: Path | None = None) -> Path | None:
    """Find a named directory by searching up from start path."""
    if start_path is None:
        start_path = Path.cwd()

    current = start_path.resolve()
    while current != current.parent:
        candidate = current / dirname
        if candidate.is_dir():
            return candidate
        current = current.parent

    return None


def find_instruments_dir(start_path: Path | None = None) -> Path | None:
    """Find the assets/ directory by searching up from start path."""
    return _find_directory("assets", start_path)


def find_stations_dir(start_path: Path | None = None) -> Path | None:
    """Find stations/ directory by searching up from start path."""
    return _find_directory("stations", start_path)
