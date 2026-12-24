"""Who a unit is: the identity values a run records, and where each one came from.

A unit's identity comes from, in order: what the unit's own driver reports, a flag or
environment value, a prompt. The reported value wins when nothing else was given; a value
given as well must match it or the run stops. ``uut_identity_source`` records the result:
``reported`` (the unit said it), ``entered`` (flag, environment, scan or prompt) or
``config`` (copied from the part file because the unit said nothing).
"""

from __future__ import annotations

import warnings
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel

from testerkit.config_errors import ConfigError
from testerkit.execution.phase_policy import RequirementInForce
from testerkit.instruments.lifecycle import (
    IdentityUnanswered,
    check_identity,
    identity_unanswered_message,
    load_and_connect,
    warn_cleanup_failed,
)
from testerkit.instruments.mocks import Mock
from testerkit.models.instrument import InstrumentInfo, InstrumentRecord
from testerkit.models.part import PartDefinition
from testerkit.models.test_config import FixtureDefinition
from testerkit.parts.loader import load_part_driver

IdentitySource = Literal["reported", "entered", "config"]


class ReportedIdentity(BaseModel):
    """What a unit's driver reports: its ``serial_number``, ``part_number`` and ``revision``.

    A value the driver does not report (no such attribute, or not a non-empty string) is
    ``None``.
    """

    serial_number: str | None = None
    part_number: str | None = None
    revision: str | None = None


def connect_unit_driver(
    part: PartDefinition, uut_resource_name: str | None, *, mocked: bool
) -> Any:
    """Create and connect the driver the part names, or ``None`` when it has none.

    Under mock instruments the driver is a :class:`Mock`, which reports nothing. A driver
    that cannot be imported warns and yields ``None``.
    """
    driver_class = load_part_driver(part)
    if driver_class is None:
        if part.driver:
            warnings.warn(f"UUT driver {part.driver!r} could not be imported", UserWarning)
        return None
    if mocked:
        return Mock(driver_class)
    driver = driver_class(uut_resource_name) if uut_resource_name else driver_class()
    connect = getattr(driver, "connect", None)
    if callable(connect):
        try:
            connect()
        except BaseException:
            disconnect_unit_driver(driver)  # the constructor may already hold the resource
            raise
    return driver


def disconnect_unit_driver(driver: Any, subject: str = "UUT driver") -> None:
    """Disconnect (or close) a unit or fixture driver; a failure to do so is a warning."""
    try:
        if hasattr(driver, "disconnect"):
            driver.disconnect()
        elif hasattr(driver, "close"):
            driver.close()
    except Exception as exc:  # a driver raises its library's own errors (VISA)
        warn_cleanup_failed(subject, exc)


def read_reported_identity(driver: Any) -> ReportedIdentity:
    """Read the identity a connected unit driver reports."""
    values: dict[str, str | None] = {}
    for name in ("serial_number", "part_number", "revision"):
        value = getattr(driver, name, None)
        values[name] = value.strip() if isinstance(value, str) and value.strip() else None
    return ReportedIdentity(**values)


def check_reported_part(
    reported: ReportedIdentity,
    *,
    given_part_number: str | None,
    given_revision: str | None = None,
    part_number: str | None,
    part_revision: str | None,
    driver: str,
) -> None:
    """Stop the run when the unit's reported part number or revision contradicts the config.

    The part number and the revision are each compared with the one given (flag) and with
    the part file's. Part numbers compare without regard to case.
    """
    for label, known in (("--uut-part-number", given_part_number), ("the part file", part_number)):
        if reported.part_number and known and reported.part_number.casefold() != known.casefold():
            raise ConfigError(
                field="part_number",
                problem=(
                    f"the unit ({driver}) reports part number {reported.part_number!r}, "
                    f"but {label} says {known!r}"
                ),
                fix="connect the right unit, or correct the part number",
            )
    for label, known in (("--uut-revision", given_revision), ("the part file", part_revision)):
        if reported.revision and known and reported.revision != known:
            raise ConfigError(
                field="revision",
                problem=(
                    f"the unit ({driver}) reports revision {reported.revision!r}, "
                    f"but {label} says {known!r}"
                ),
                fix="connect the right unit, or select the part file for that revision",
            )


class SerialChoice(BaseModel):
    """The unit serial a run uses and how it was obtained (``None`` when nobody knows it)."""

    serial: str | None = None
    source: IdentitySource | None = None


def resolve_serial(
    *,
    given: str | None,
    reported: str | None,
    required: RequirementInForce | None,
    prompt: Callable[[], str | None],
    flag: str = "--uut-serial",
    env_var: str | None = "TESTERKIT_UUT_SERIAL",
) -> SerialChoice:
    """Decide the unit serial: reported, else given, else prompted when the phase requires it.

    *given* is a flag, environment or scan value.
    A reported serial needs no prompt; one given as well must match it. When nothing is
    known and *required* (the in-force ``unit_serial_recorded``) is set, *prompt* is asked;
    an empty answer stops the run naming the requirement.
    """
    if reported:
        if given and given != reported:
            raise ConfigError(
                field="serial_number",
                problem=(f"the unit reports serial {reported!r}, but {flag} gave {given!r}"),
                fix=f"scan the right unit, or drop {flag} (the unit's own serial is used)",
            )
        return SerialChoice(serial=reported, source="reported")
    if given:
        return SerialChoice(serial=given, source="entered")
    if required is None:
        return SerialChoice()
    answered = (prompt() or "").strip()
    if not answered:
        raise ConfigError(
            field="serial_number",
            problem=f"no unit serial was supplied, and {required.describe()} needs one",
            fix=f"pass {flag} <serial>{f' or set {env_var}' if env_var else ''}, or set "
            "`unit_serial_recorded: false` under the phase in testerkit.yaml",
        )
    return SerialChoice(serial=answered, source="entered")


def connect_fixture_driver(fixture: FixtureDefinition, *, mocked: bool) -> Any | None:
    """Connect an active fixture's own driver, or ``None`` when the fixture has no driver
    or the instruments are mocked (a mock reports nothing).

    The session keeps this connection: the instrument pool takes it over for the run
    (one connection per session), and the session disconnects it if the pool never does.

    Raises:
        ConfigError: The driver could not connect.
    """
    if mocked or not fixture.driver:
        return None
    try:
        return load_and_connect(_fixture_record(fixture))
    except Exception as exc:
        raise ConfigError(
            field="driver",
            problem=f"the fixture's driver {fixture.driver!r} could not connect: {exc}",
            fix="check the fixture's resource_name and the cabling, or run with --mock-instruments",
        ) from exc


def read_fixture_reported_serial(
    fixture: FixtureDefinition, driver: Any, *, require_answer: bool = False
) -> str | None:
    """The serial a connected fixture driver reports, or ``None`` when it reports none.

    Raises:
        IdentityUnanswered: The driver did not answer and *require_answer* is True.
    """
    record = _fixture_record(fixture)
    try:
        check_identity(driver, fixture.id, record, InstrumentInfo(), require_answer=require_answer)
    except IdentityUnanswered as exc:  # nothing is compared here; the message names the model
        message = identity_unanswered_message(
            fixture.id, exc.mismatches, record.resource_name, InstrumentInfo(model=fixture.model)
        )
        raise IdentityUnanswered(message, exc.mismatches) from exc
    return record.info.serial


def _fixture_record(fixture: FixtureDefinition) -> InstrumentRecord:
    return InstrumentRecord(
        role=fixture.id,
        driver=fixture.driver or "",
        resource_name=fixture.resource_name or "",
        protocol="visa",
        mocked=False,
    )


def resolve_fixture_serial(
    *,
    given: str | None,
    reported: str | None = None,
    required: RequirementInForce | None,
    serialized: bool,
    prompt: Callable[[], str | None],
) -> str | None:
    """Decide the fixture serial: the one its own driver reported (no prompt; one given as
    well must match), else prompted for a ``serialized: true`` fixture in a phase that
    requires ``fixture_serial_recorded``; otherwise what was given (or nothing)."""
    if reported:
        if given and given != reported:
            raise ConfigError(
                field="fixture_serial",
                problem=f"the fixture reports serial {reported!r}, but --fixture-serial "
                f"gave {given!r}",
                fix="use the right fixture, or drop --fixture-serial (the fixture's own "
                "serial is used)",
            )
        return reported
    if given or required is None or not serialized:
        return given
    answered = (prompt() or "").strip()
    if not answered:
        raise ConfigError(
            field="fixture_serial",
            problem=f"no fixture serial was supplied, and {required.describe()} needs one",
            fix="pass --fixture-serial <serial> or set TESTERKIT_FIXTURE_SERIAL, or set "
            "`fixture_serial_recorded: false` under the phase in testerkit.yaml",
        )
    return answered
