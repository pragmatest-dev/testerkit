"""Transparent instrument proxy that delegates to a DriverObserver.

Wraps any driver object and intercepts attribute access. The proxy is
a dumb membrane — it intercepts everything and lets the observer decide
what to do with it. No policy decisions live here.
"""

from __future__ import annotations

import inspect
import re
import threading
import types
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from testerkit.config_errors import ConfigWarning, show_config_warning
from testerkit.execution._state import (
    get_active_connection,
    push_active_connection,
    reset_active_connection,
)
from testerkit.instruments.observer import DriverObserver
from testerkit.models.test_config import FixtureConnection

if TYPE_CHECKING:
    from testerkit.instruments.route_manager import RouteManager

SWITCH_METHODS = ("close_channels", "open_channels", "open_all")

# The run's route manager, for every thread; ``None`` outside a run with routes.
_router: RouteManager | None = None
# How deep this thread is in a call that TesterKit itself makes on an instrument.
_own = threading.local()


def set_router(router: RouteManager | None) -> RouteManager | None:
    """Make *router* the one that switches for every instrument call; returns the one before."""
    global _router  # noqa: PLW0603
    previous, _router = _router, router
    return previous


def current_router() -> RouteManager | None:
    return _router


@contextmanager
def testerkit_calls() -> Iterator[None]:
    """What TesterKit itself calls on an instrument in this block closes no route."""
    _own.depth = getattr(_own, "depth", 0) + 1
    try:
        yield
    finally:
        _own.depth -= 1


class InstrumentProxy:
    """Transparent proxy that delegates event interpretation to an observer.

    Lifecycle methods (``connect``, ``disconnect``) flow through the
    same ``__getattr__`` path as measurement methods. The observer
    sees them via ``on_call`` and decides whether to record (the
    observer's ``LIFECYCLE_METHODS`` set typically excludes them from
    measurement event emission).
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

    def __getattr__(self, name: str) -> Any:
        driver = object.__getattribute__(self, "_driver")
        observer = object.__getattribute__(self, "_observer")
        wiring = object.__getattribute__(self, "_wiring")
        router = _followed(self)
        with _at(wiring):
            if router is not None and _access_is_use(self, name):
                # A property reads from the instrument when it is looked up.
                with router.using(object.__getattribute__(self, "_role"), wiring):
                    attr = getattr(driver, name)
                    if not callable(attr):
                        return observer.on_getattr(name, attr)
            else:
                attr = getattr(driver, name)
                if not callable(attr):
                    return observer.on_getattr(name, attr)

        def wrapper(*args: Any, **kwargs: Any) -> Any:
            with _at(wiring):
                router = _followed(self)
                if router is None:
                    result = attr(*args, **kwargs)
                else:
                    result = _switched_call(router, self, name, attr, args, kwargs)
                _warn_other_channel(self, name, attr, args, kwargs)
                observer.on_call(name, args, kwargs, result)
            return result

        return wrapper

    def __setattr__(self, name: str, value: Any) -> None:
        driver = object.__getattribute__(self, "_driver")
        observer = object.__getattribute__(self, "_observer")
        wiring = object.__getattribute__(self, "_wiring")
        router = _followed(self)
        with _at(wiring):
            observer.on_setattr(name, value)
            if router is not None and _set_is_use(self, name):
                with router.using(object.__getattribute__(self, "_role"), wiring):
                    setattr(driver, name, value)
            else:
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
    """What a driver does through *connection*'s instrument is recorded at that connection,
    whatever a loop is at."""
    if connection is None:
        yield
        return
    token = push_active_connection(connection)
    try:
        yield
    finally:
        reset_active_connection(token)


def _followed(proxy: InstrumentProxy) -> RouteManager | None:
    """The route manager, when a use of *proxy* by the test or its fixtures concerns it."""
    router = _router
    if router is None or getattr(_own, "depth", 0):
        return None
    return router if object.__getattribute__(proxy, "_role") in router.roles else None


def _switched_call(
    router: RouteManager,
    proxy: InstrumentProxy,
    name: str,
    method: Any,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> Any:
    """Make one driver call with its route closed, and note what a switch driver call did."""
    role = object.__getattribute__(proxy, "_role")
    by_hand = name in SWITCH_METHODS and role in router.switch_roles
    channels: set[str] | None = None
    if by_hand and name != "open_all":
        given = args[0] if args else kwargs.get("channels", ())
        channels = {str(c) for c in ([given] if isinstance(given, str) else given)}
    if by_hand and name == "close_channels":
        router.closing_by_hand(role, channels or set())  # first: a failed close may half close
    with router.using(
        role,
        object.__getattribute__(proxy, "_wiring"),
        lambda: _named_channels(proxy, name, method, args, kwargs),
    ):
        result = method(*args, **kwargs)
    if by_hand and name != "close_channels":
        router.opened_by_hand(role, channels)
    return result


def _driver_class(proxy: InstrumentProxy) -> tuple[Any, type | None, bool]:
    """The driver, the class that describes it (``None`` when none can be had), and whether
    the instrument server serves it."""
    driver = object.__getattribute__(proxy, "_driver")
    signatures = object.__getattribute__(proxy, "_signatures")
    served = signatures is not None or getattr(type(driver), "_testerkit_remote", False) is True
    return driver, signatures if served else type(driver), served


def _attributes(obj: Any) -> dict[str, Any]:
    try:
        return object.__getattribute__(obj, "__dict__")
    except AttributeError:
        return {}


_MISSING = object()


def _on_class(cls: type, name: str) -> Any:
    """What *cls* or a base states under *name*, without running anything."""
    for klass in cls.__mro__:
        if name in vars(klass):
            return vars(klass)[name]
    return _MISSING


def _access_is_use(proxy: InstrumentProxy, name: str) -> bool:
    """True when looking *name* up talks to the instrument, or may.

    A method talks when it is called, not when it is looked up, and a stored attribute never.
    A property or another descriptor of the driver's class does. Where that cannot be told
    (the driver makes its attributes up, or it is served and states no such name), it may.
    """
    driver, cls, served = _driver_class(proxy)
    if getattr(type(driver), "_testerkit_stand_in", False) is True:
        return False
    if cls is None:
        return True
    member = _on_class(cls, name)
    if member is _MISSING:
        if served:
            return True
        made_up = any(
            "__getattr__" in vars(k) or "__getattribute__" in vars(k) for k in cls.__mro__[:-1]
        )
        return made_up and name not in _attributes(driver)
    if callable(member) or isinstance(member, (classmethod, types.MemberDescriptorType)):
        return False
    if not hasattr(type(member), "__get__"):
        return False
    # A value cached on the instrument is stored, not read again.
    return hasattr(type(member), "__set__") or name not in _attributes(driver)


def _set_is_use(proxy: InstrumentProxy, name: str) -> bool:
    """As :func:`_access_is_use`, for setting *name*."""
    driver, cls, served = _driver_class(proxy)
    if getattr(type(driver), "_testerkit_stand_in", False) is True:
        return False
    if cls is None:
        return True
    member = _on_class(cls, name)
    if member is not _MISSING:
        return hasattr(type(member), "__set__") and not isinstance(
            member, types.MemberDescriptorType
        )
    if served:
        return True
    own_setattr = any("__setattr__" in vars(k) for k in cls.__mro__[:-1])
    return own_setattr and name not in _attributes(driver)


def wired(inst: Any, connection: FixtureConnection) -> Any:
    """*inst* as reached through *connection*: its calls are recorded and checked there."""
    rewrapped = getattr(type(inst), "_rewrapped", None)
    if rewrapped is not None:  # a switch guard around the proxy
        return rewrapped(inst, lambda inner: wired(inner, connection))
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


def certainly_other(used: list[Any], wired_to: str) -> bool:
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


def _named_channels(
    proxy: InstrumentProxy, name: str, method: Any, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> list[Any] | None:
    """The channels a driver call names in an argument ``channel``, its default included.

    ``None`` when it has no such argument, or the call cannot be read: a mock, another
    argument name and a property per channel cannot be seen.
    """
    signatures = object.__getattribute__(proxy, "_signatures")
    try:
        if signatures is not None:
            signature = inspect.signature(getattr(signatures, name))
            args = (None, *args)  # ``self``
        else:
            signature = inspect.signature(method)
        parameter = signature.parameters.get("channel")
        if parameter is None:
            return None
        used = signature.bind(*args, **kwargs).arguments.get("channel", parameter.default)
    except (AttributeError, TypeError, ValueError):
        return None
    if used is None or used is inspect.Parameter.empty:
        return None
    return list(used) if isinstance(used, (list, tuple, set)) else [used]


def _warn_other_channel(
    proxy: InstrumentProxy, name: str, method: Any, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> None:
    """Warn when a driver call used another channel than the one that is wired.

    The connection is the one the instrument was reached through, or the one a loop is at.
    No channel is ever filled in.
    """
    wiring = object.__getattribute__(proxy, "_wiring")
    connection = wiring or get_active_connection()
    role = object.__getattribute__(proxy, "_role")
    if connection is None or connection.instrument_role != role:
        return
    if connection.instrument_channel is None:
        return
    used = _named_channels(proxy, name, method, args, kwargs)
    if used is None or not certainly_other(used, connection.instrument_channel):
        return
    place = connection.uut_pin or connection.net or connection.name
    message = (
        f"{place} is wired to channel {connection.instrument_channel} of {role}, "
        f"but {name} used channel {used[0] if len(used) == 1 else used}."
    )
    try:
        warnings.warn(message, ConfigWarning, stacklevel=3)
    except ConfigWarning:  # warnings turned into errors: a warning still changes no outcome
        show_config_warning(message)
