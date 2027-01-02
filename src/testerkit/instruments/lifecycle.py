"""Shared instrument lifecycle: load, connect, verify, proxy.

Used by both ``StationConnection.instrument()`` and the pytest plugin's
``instruments`` fixture. Keeps the driver loading, identity verification,
calibration checking, and proxy wrapping logic in one place.
"""

from __future__ import annotations

import importlib
import logging
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from testerkit.config_errors import ConfigError, ConfigWarning, show_warning, warn
from testerkit.data.event_log import EventLog
from testerkit.instruments.observer import DriverObserver
from testerkit.models.instrument import InstrumentInfo, InstrumentRecord

logger = logging.getLogger(__name__)


@contextmanager
def project_drivers(root: Path) -> Iterator[None]:
    """Find the project's own drivers from its *root*, as a run does, for a command that is
    not a run; afterwards drop the project's modules it imported, so they do not outlive it."""
    imported_before = set(sys.modules)
    sys.path.insert(0, str(root))
    try:
        yield
    finally:
        sys.path.remove(str(root))
        for name in set(sys.modules) - imported_before:
            file = getattr(sys.modules[name], "__file__", None)
            if not file:
                continue
            path = Path(file).resolve()
            if path.is_relative_to(root.resolve()) and "site-packages" not in path.parts:
                del sys.modules[name]


def load_driver_class(driver_path: str | None) -> type | None:
    """Load a driver class from a dotted import path.

    Args:
        driver_path: e.g. ``"pymeasure.instruments.keithley.Keithley2400"``

    Returns:
        The class, or ``None`` if not found.
    """
    if not driver_path:
        return None
    try:
        return _import_driver_class(driver_path)
    except (ImportError, AttributeError, ValueError):
        return None


def _import_driver_class(driver_path: str) -> type:
    """Import the class at *driver_path*; the import error says why it could not be."""
    module_path, class_name = driver_path.rsplit(".", 1)
    module = importlib.import_module(module_path)
    return getattr(module, class_name)


def require_driver_class(
    role: str, driver_path: str, find: Callable[[str], Any] | None = None
) -> Any:
    """The class at *driver_path*, or a ``ConfigError`` naming the role and the import problem.

    The one place the "driver could not be loaded" error is written: a run start, the
    pool, ``testerkit validate`` and the editors all raise it. *find* looks for the class
    instead of importing it, raising what the import would.
    """
    try:
        return (find or _import_driver_class)(driver_path)
    except (ImportError, AttributeError, ValueError) as exc:
        raise ConfigError(
            field=f"instruments.{role}.driver",
            problem=f"driver {driver_path!r} could not be loaded: {exc}",
            fix="correct the import path, or install the package that provides it",
        ) from exc


def has_something_to_open(driver: str | None, resource_name: str | None) -> bool:
    """Whether a role that is not a mock has a driver or an address to open."""
    return bool(driver or resource_name)


def no_driver_error(role: str) -> ConfigError:
    """The error for a role with neither a driver nor a resource_name to open."""
    return ConfigError(
        field=f"instruments.{role}",
        problem="has no driver and no resource_name",
        fix="set `resource_name:` or `driver:` on the role or its definition",
    )


_CALIBRATION_WARNING_DAYS = 30


_NO_RECORD = "no calibration record"
_NO_IDENTITY = "identity_source: none (no serial reported or pinned)"


def calibration_problems(record: InstrumentRecord) -> list[str]:
    """Why *record*'s instrument is not known to be in calibration (empty when it is).

    A mocked role is never judged. The record is the asset's calibration; a date the
    instrument reports about itself never stands in for it (it only cross-checks the
    record, and a reported date that differs from the asset's is a conflict). A role whose
    identity was neither reported by the instrument nor pinned by ``serial_number`` cannot
    be tied to a calibration at all.
    """
    if record.mocked:
        return []
    problems: list[str] = []
    recorded = record.calibration.due
    reported = record.reported_cal_due
    today = datetime.now(UTC).date()
    if recorded is None:
        problems.append(_NO_RECORD)
    elif recorded < today:
        problems.append(f"calibration past due ({recorded})")
    if recorded and reported and recorded != reported:
        problems.append(f"instrument-reported date {reported} conflicts with the record {recorded}")
    if record.identity_source() == "none":
        problems.append(_NO_IDENTITY)
    return problems


def check_calibration(role: str, record: InstrumentRecord) -> None:
    """Warn about *record*'s calibration: a ``ConfigWarning`` for every problem (no record,
    no identity, past due, conflicting dates), a plain warning when the due date is near.
    A phase that requires calibration also stops the run before step 1 (see
    ``enforce_calibration``)."""
    problems = calibration_problems(record)
    if problems:
        warn(f"{role}: {'; '.join(problems)}", ConfigWarning, stacklevel=3)
        return
    calibration = record.calibration
    days_until = calibration.days_until_due()
    if days_until is not None and days_until < _CALIBRATION_WARNING_DAYS:
        warn(
            f"{role}: calibration due soon ({calibration.due}, {days_until} days remaining)",
            UserWarning,
            stacklevel=3,
        )


class IdentityMismatch(RuntimeError):
    """What answered at a role's resource is not the instrument the role declares."""

    def __init__(self, message: str, mismatches: list[str]) -> None:
        super().__init__(message)
        self.mismatches = mismatches


def _same(expected: str, actual: str | None) -> bool:
    return actual is not None and expected.strip().lower() == actual.strip().lower()


def verify_instrument_identity(
    role: str,
    actual: InstrumentInfo,
    expected: InstrumentInfo,
    resource_name: str = "",
) -> None:
    """Compare what the instrument reports with what the role declares.

    Only the model (from the role's definition) and the serial number (the role's pin)
    are compared, ignoring case and surrounding spaces, and only what the instrument reports.
    The manufacturer is recorded, never compared. A mismatch raises in every phase.

    Raises:
        IdentityMismatch: Naming the role, what was expected, what was found and the resource.
    """
    mismatches: list[str] = []
    if expected.model and actual.model and not _same(expected.model, actual.model):
        mismatches.append(f"model: expected {expected.model!r}, found {actual.model!r}")
    declared, found = expected.serial_number, actual.serial_number
    if declared and found and not _same(declared, found):
        mismatches.append(f"serial number: expected {declared!r}, found {found!r}")
    if mismatches:
        raise IdentityMismatch(
            identity_mismatch_message(role, mismatches, resource_name), mismatches
        )


def identity_mismatch_message(role: str, mismatches: list[str], resource_name: str = "") -> str:
    """The text of an identity mismatch: the role, what differs, where, and the fix."""
    where = f" at {resource_name!r}" if resource_name else ""
    return (
        f"{role}: the instrument{where} is not the one the role declares "
        f"({'; '.join(mismatches)}). "
        "Fix: point the role's resource_name at the right instrument, or correct "
        "the definition's model / the role's serial_number."
    )


def _identity_text(inst: Any, name: str) -> str | None:
    """What a driver holds under *name* as text; ``None`` when it has none or reading it fails."""
    try:
        value = getattr(inst, name, None)
    except Exception as exc:  # a property may ask the instrument and raise its library's error
        logger.debug("Could not read %s: %s", name, exc)
        return None
    if isinstance(value, int) and not isinstance(value, bool):  # a model or serial kept as a number
        value = str(value)
    return value if isinstance(value, str) and value.strip() else None


def get_instrument_info(inst: Any) -> tuple[InstrumentInfo | None, bool]:
    """What a connected instrument reports about itself, and whether that is clear.

    Drivers come from any library, so nothing is known about their names: ``model`` can be a
    setting, ``serial`` a port and ``query`` a call that is not SCPI. The identity is clear, so
    that a difference may stop a run, only with a manufacturer and a model, from the driver's
    attributes (PyMeasure, Lantz, qcodes patterns) or from an ``*IDN?`` reply of the four fields
    that IEEE 488.2 defines. Anything else with a manufacturer is only recorded. An error means
    that the instrument reports nothing; this never raises.
    """
    names = ("manufacturer", "model", "firmware")
    fields = {name: _identity_text(inst, name) for name in names}
    serial = _identity_text(inst, "serial")
    fields["serial_number"] = None if serial == "0" else serial  # "0" as in an *IDN? reply
    if fields["manufacturer"] and (fields["model"] or fields["serial_number"]):
        return InstrumentInfo.model_validate(fields), bool(fields["model"])
    from testerkit.instruments.discovery import is_standard_idn, parse_idn

    try:
        reply = inst.query("*IDN?")
    except Exception as exc:  # no query method included
        logger.debug("Could not query instrument info: %s", exc)
        return None, False
    # A SCPI error reply ('-113,"Undefined header"') has one comma.
    if not isinstance(reply, str) or reply.count(",") < 2:
        return None, False
    info = parse_idn(reply)
    if not (info.manufacturer and (info.model or info.serial_number)):
        return None, False
    return info, is_standard_idn(reply) and bool(info.model)


def read_reported_cal_due(driver: Any) -> date | None:
    """The calibration due date the driver reports through a ``cal_due`` attribute.

    A date, a datetime or an ISO date string is accepted. A driver with no such attribute,
    an attribute that does not answer, or a value that is not a date gives ``None``;
    nothing else is queried.
    """
    try:
        value = getattr(driver, "cal_due", None)
    except Exception as exc:  # a driver raises its library's own errors (VISA)
        logger.debug("Could not read cal_due: %s", exc)
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            pass
    if value is not None:
        logger.debug("Ignoring cal_due %r: not a date", value)
    return None


def load_and_connect(
    record: InstrumentRecord,
    mock: bool = False,
    mock_config: dict[str, Any] | None = None,
    driver_class: type | None = None,
) -> Any:
    """Load driver class, instantiate, and connect. Returns the raw driver.

    Args:
        record: Full instrument record with resource, driver path, etc.
        mock: If True, create a mock instrument instead of real hardware.
        mock_config: Method return values for mock instruments (e.g. ``{"measure_voltage": 3.3}``).
        driver_class: Pre-resolved driver class. Avoids redundant resolution
            when the caller already loaded the class for observer construction.

    Returns:
        Connected driver instance.
    """
    from testerkit.instruments.mocks import Mock

    if mock or record.mocked:
        inst: Any = Mock(object, **(mock_config or {}))
        # What a step's `mocks:` target is checked against.
        inst._replaces = (record.driver, record.definition)
        if record.info:
            inst.manufacturer = record.info.manufacturer
            inst.model = record.info.model
            inst.serial = record.info.serial_number
            inst.firmware = record.info.firmware
        return inst

    if driver_class is None and record.driver:
        driver_class = require_driver_class(record.role, record.driver)
    if driver_class is not None:
        inst = driver_class(record.resource_name)
    elif record.resource_name:
        import pyvisa

        rm = pyvisa.ResourceManager()
        inst = rm.open_resource(record.resource_name)
    else:
        raise no_driver_error(record.role)

    # Bring-your-own-driver: PyMeasure / Lantz / etc. expose ``connect``;
    # raw PyVISA resources (the ``rm.open_resource`` branch above) do not.
    # The ``getattr(..., None)`` is intentionally permissive for that
    # split — PyVISA is already connected by ``open_resource``.
    connect_fn = getattr(inst, "connect", None)
    if callable(connect_fn):
        connect_fn()

    return inst


def check_identity(
    driver: Any,
    role: str,
    record: InstrumentRecord,
    expected: InstrumentInfo,
) -> InstrumentInfo:
    """Read what the instrument reports, record it on *record*, compare with *expected*.

    The reported identity lands on ``record.info`` before the comparison, so a
    mismatch leaves what the instrument really said on the record.

    Returns:
        The part of *expected* that was compared. What is declared and the instrument does
        not report is left out, with a warning: it went unverified, and the run goes on.

    Raises:
        IdentityMismatch: The instrument reports an identity that differs from *expected*.
    """
    record.reported_cal_due = read_reported_cal_due(driver)
    actual_info, clear = get_instrument_info(driver)
    compared = InstrumentInfo()
    unclear: list[str] = []
    if actual_info is not None:

        def counts(declared: str | None, reported: str | None) -> bool:
            """An unclear identity can confirm what is declared, never contradict it."""
            return bool(declared and reported) and (clear or _same(str(declared), reported))

        compared = InstrumentInfo(
            model=expected.model if counts(expected.model, actual_info.model) else None,
            serial_number=(
                expected.serial_number
                if counts(expected.serial_number, actual_info.serial_number)
                else None
            ),
        )
        unclear = [
            f"{label} {reported!r}"
            for label, declared, reported, checked in (
                ("model", expected.model, actual_info.model, compared.model),
                (
                    "serial number",
                    expected.serial_number,
                    actual_info.serial_number,
                    compared.serial_number,
                ),
            )
            if declared and reported and not checked
        ]
        if expected.serial_number and not compared.serial_number:
            actual_info.serial_number = None  # it can be a port: the declared one stands
        record.info = actual_info
        record.identity_reported = True
        verify_instrument_identity(role, actual_info, compared, record.resource_name)
    unverified = [
        label
        for label, declared, checked in (
            ("model", expected.model, compared.model),
            ("serial number", expected.serial_number, compared.serial_number),
        )
        if declared and not checked
    ]
    if unverified:
        warn(
            f"{role}: could not query instrument identity, so the declared "
            f"{' / '.join(unverified)} was not verified"
            + (f" (it may have answered {', '.join(unclear)})" if unclear else ""),
            UserWarning,
            stacklevel=3,
        )
    return compared


def verify_and_wrap(
    driver: Any,
    role: str,
    record: InstrumentRecord,
    event_log: EventLog | None,
    session_id: UUID | None,
    observer: DriverObserver | None = None,
) -> Any:
    """Check calibration and wrap in InstrumentProxy.

    Args:
        observer: Observer for event interpretation. If provided along with
            event_log and session_id, wraps driver in an InstrumentProxy.

    Returns the (possibly proxied) driver.
    """
    check_calibration(role, record)

    if event_log is not None and session_id is not None and observer is not None:
        from testerkit.instruments.proxy import InstrumentProxy

        return InstrumentProxy(driver, role, observer)

    return driver


def warn_cleanup_failed(subject: str, exc: Exception) -> None:
    """Say that *subject* could not be disconnected. Never raises, also where warnings are
    errors: the caller goes on to disconnect the rest."""
    message = f"Failed to cleanup {subject}: {type(exc).__name__}: {exc}"
    show_warning(message, stacklevel=3)


def disconnect(inst: Any, role: str, resource_name: str = "") -> None:
    """Disconnect/close an instrument. Whatever the driver raises is reported as a warning
    (``KeyboardInterrupt`` and ``SystemExit`` still propagate)."""
    try:
        if hasattr(inst, "disconnect"):
            inst.disconnect()
        elif hasattr(inst, "close"):
            inst.close()
    except Exception as exc:  # a driver raises its library's own errors (VISA)
        where = f" at {resource_name!r}" if resource_name else ""
        warn_cleanup_failed(f"instrument '{role}'{where}", exc)
