"""Instrument-specific logic: resolving station instruments, finding directories.

Persistence (load/save) lives in testerkit.store.
"""

from __future__ import annotations

from pathlib import Path

from testerkit.config_errors import ConfigError
from testerkit.models.instrument import CalibrationInfo, InstrumentInfo, InstrumentRecord
from testerkit.models.station import StationDefinition
from testerkit.store import find_instrument_asset, resolve_catalog_ref


def apply_asset_calibration(record: InstrumentRecord) -> None:
    """Record the calibration facts of the asset for the reported (or pinned) serial.

    The asset is found by the role's definition (or one it builds on) and the serial, never
    by the role name. No serial, no definition or no asset records nothing.
    """
    serial = record.info.serial or record.serial_number
    if not (serial and record.definition):
        return
    asset = find_instrument_asset(record.definition, serial)
    if asset is not None:
        record.calibration = CalibrationInfo(
            due_date=asset.cal_due,
            last_cal=asset.cal_last,
            certificate=asset.cal_certificate,
            lab=asset.cal_lab,
        )


def resolve_station_instruments(
    station_config: StationDefinition,
) -> dict[str, InstrumentRecord]:
    """Resolve station instruments to records, one per role."""
    records: dict[str, InstrumentRecord] = {}
    instruments_mapping = station_config.instruments or {}

    for role, inst_config in instruments_mapping.items():
        resource_name = inst_config.resource_name or ""
        protocol = "visa"
        driver = inst_config.driver
        info = InstrumentInfo()
        calibration = CalibrationInfo()
        definition = inst_config.definition

        records[role] = InstrumentRecord(
            role=role,
            resource_name=resource_name,
            protocol=protocol,
            info=info,
            calibration=calibration,
            driver=driver,
            definition=definition,
            serial_number=inst_config.serial_number,
        )
        if not inst_config.mock:
            # Run start: only a pinned serial can find the asset; connect looks again with
            # the serial the driver reports.
            apply_asset_calibration(records[role])

    return records


def check_identical_models_are_pinned(station_config: StationDefinition, mock_all: bool) -> None:
    """Two real roles of one model need a resource name or serial number each.

    Without one, nothing tells the two instruments apart, so an identity check could
    pass with the roles swapped. The model is the one the role's definition declares.
    Mocked roles (per role, or all with *mock_all*) are skipped.

    Raises:
        ConfigError: Naming the roles and the fix.
    """
    unpinned: dict[str, list[str]] = {}
    for role, config in (station_config.instruments or {}).items():
        if config.is_mocked(mock_all) or not config.definition:
            continue
        if config.resource_name or config.serial_number:
            continue
        definition = resolve_catalog_ref(config.definition)
        model = definition.model if definition else None
        if not model:
            continue
        unpinned.setdefault(model, []).append(role)
    for model, roles in unpinned.items():
        if len(roles) > 1:
            raise ConfigError(
                field=f"instruments.{roles[1]}",
                problem=(
                    f"roles {', '.join(repr(r) for r in roles)} are the same model {model!r} "
                    "and none sets resource_name or serial_number"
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


def find_stations_dir(start_path: Path | None = None) -> Path | None:
    """Find stations/ directory by searching up from start path."""
    return _find_directory("stations", start_path)
