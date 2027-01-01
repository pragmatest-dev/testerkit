"""Transparent instrument proxy around a driver object.

Wraps any driver object and intercepts attribute access, for the wiring of a connection and
the calls a switch is told to make. Driver calls are not recorded (Y438): the proxy holds an
observer and hands it nothing.
"""

from __future__ import annotations

import inspect
import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from testerkit.config_errors import ConfigWarning, show_config_warning, warn
from testerkit.execution._state import (
    get_active_connection,
    push_active_connection,
    reset_active_connection,
)
from testerkit.instruments.observer import DriverObserver
from testerkit.models.test_config import FixtureConnection


class InstrumentProxy:
    """Transparent proxy of a driver.

    Lifecycle methods (``connect``, ``disconnect``) flow through the
    same ``__getattr__`` path as measurement methods.
    """

    def __init__(
        self,
        driver: Any,
        role: str,
        observer: DriverObserver,
        *,
        wiring: FixtureConnection | None = None,
        signatures: type | None = None,
    ) -> None:
        # The connection this handle was reached through, and the class that states the
        # method signatures when the driver object can't (a proxy of the instrument server).
        object.__setattr__(self, "_wiring", wiring)
        object.__setattr__(self, "_signatures", signatures)
        object.__setattr__(self, "_driver", driver)
        object.__setattr__(self, "_role", role)
        object.__setattr__(self, "_observer", observer)
        object.__setattr__(self, "_switch_records", None)  # set for a switch

    def __getattr__(self, name: str) -> Any:
        driver = object.__getattribute__(self, "_driver")
        wiring = object.__getattribute__(self, "_wiring")
        with _at(wiring):
            attr = getattr(driver, name)
            if not callable(attr):
                return attr

        def wrapper(*args: Any, **kwargs: Any) -> Any:
            records = object.__getattribute__(self, "_switch_records")
            role = object.__getattribute__(self, "_role")
            with _at(wiring):
                if records is not None:
                    records.before_call(role, name, args, kwargs)
                result = attr(*args, **kwargs)
                if records is not None:
                    records.after_call(role, name, args, kwargs)
                _warn_other_channel(self, name, attr, args, kwargs)
            return result

        return wrapper

    def __setattr__(self, name: str, value: Any) -> None:
        driver = object.__getattribute__(self, "_driver")
        with _at(object.__getattribute__(self, "_wiring")):
            records = object.__getattribute__(self, "_switch_records")
            if records is not None:
                records.before_call(object.__getattribute__(self, "_role"), "")
            setattr(driver, name, value)

    def __delattr__(self, name: str) -> None:
        driver = object.__getattribute__(self, "_driver")
        delattr(driver, name)

    def __repr__(self) -> str:
        driver = object.__getattribute__(self, "_driver")
        role = object.__getattribute__(self, "_role")
        return f"InstrumentProxy({role!r}, {driver!r})"


@contextmanager
def _at(connection: FixtureConnection | None) -> Iterator[None]:
    """*connection* is the active one while a driver works through its instrument, whatever a
    loop is at."""
    if connection is None:
        yield
        return
    token = push_active_connection(connection)
    try:
        yield
    finally:
        reset_active_connection(token)


def wired(inst: Any, connection: FixtureConnection) -> Any:
    """*inst* as reached through *connection*: its calls are checked against its wiring."""
    if type(inst) is not InstrumentProxy:
        return inst
    held = {
        key: object.__getattribute__(inst, f"_{key}")
        for key in ("driver", "role", "observer", "signatures")
    }
    return InstrumentProxy(wiring=connection, **held)


_CHANNEL = re.compile(r"([A-Za-z_]*)([0-9]*)")


def _channel(value: Any) -> tuple[str, int | None] | None:
    """A channel written as one plain name, number or both (``"CH2"``); ``None`` for any
    other form, such as ``"(@2)"`` or ``"1,2"``."""
    match = _CHANNEL.fullmatch(str(value).strip())
    if match is None or not match[0]:
        return None
    return match[1].lower(), int(match[2]) if match[2] else None


def _certainly_other(used: list[Any], wired_to: str) -> bool:
    """True only when every one of *used* can be compared with *wired_to* and none is it."""
    wanted = _channel(wired_to)
    if wanted is None or not used:
        return False
    for found in map(_channel, used):
        if found is None or found == wanted or (found[1] is None) != (wanted[1] is None):
            return False
        if wanted[1] is not None and found[0] != wanted[0]:
            return False  # "CH1" and "1" may be one channel
    return True


def _warn_other_channel(
    proxy: InstrumentProxy, name: str, method: Any, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> None:
    """Warn when a driver call used another channel than the one that is wired.

    The connection is the one the instrument was reached through, or the one a loop is at.
    Only a method with an argument named ``channel`` can be seen: a mock, another argument
    name and a property per channel cannot. No channel is ever filled in.
    """
    wiring = object.__getattribute__(proxy, "_wiring")
    connection = wiring or get_active_connection()
    role = object.__getattribute__(proxy, "_role")
    if connection is None or connection.instrument_role != role:
        return
    if connection.instrument_channel is None:
        return
    signatures = object.__getattribute__(proxy, "_signatures")
    try:
        if signatures is not None:
            signature = inspect.signature(getattr(signatures, name))
            args = (None, *args)  # ``self``
        else:
            signature = inspect.signature(method)
        parameter = signature.parameters.get("channel")
        if parameter is None:
            return
        used = signature.bind(*args, **kwargs).arguments.get("channel", parameter.default)
    except (AttributeError, TypeError, ValueError):
        return
    if used is None or used is inspect.Parameter.empty:
        return
    several = list(used) if isinstance(used, (list, tuple, set)) else [used]
    if not _certainly_other(several, connection.instrument_channel):
        return
    place = connection.uut_pin or connection.net or connection.name
    message = (
        f"{place} is wired to channel {connection.instrument_channel} of {role}, "
        f"but {name} used channel {used}."
    )
    try:
        warn(message, ConfigWarning, stacklevel=3)
    except ConfigWarning:  # warnings turned into errors: a warning still changes no outcome
        show_config_warning(message)
