"""PyVISA's library: what to tell the user when it is missing, and who answers ``*IDN?``.

Apart from the discovery package, whose import loads every scan plugin: a run needs only this.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyvisa.resources import MessageBasedResource

_MAKERS_LIBRARY = "(for example NI-VISA or Keysight IO Libraries Suite)"

# PyVISA has no error class for a missing library, only these texts. The first is its own
# search; the other two are the library that PYVISA_LIBRARY or a driver asks for by name, so
# another one may well be installed. Each with what to tell the user, and the fix.
_NO_LIBRARY = (
    (
        ValueError,
        "Could not locate a VISA implementation",
        "no VISA library is installed",
        f"install your instrument maker's VISA library {_MAKERS_LIBRARY}, "
        "or run `pip install pyvisa-py`",
    ),
    (
        ValueError,
        "Wrapper not found: No package named pyvisa_py",
        "PYVISA_LIBRARY or the driver asks for pyvisa-py (`@py`), which is not installed",
        "run `pip install pyvisa-py`",
    ),
    (
        OSError,
        "Could not open VISA library:",
        "PYVISA_LIBRARY or the driver asks for an instrument maker's VISA library (`@ivi`), "
        "and none is installed",
        f"install your instrument maker's VISA library {_MAKERS_LIBRARY}",
    ),
)


def _missing_library(exc: BaseException) -> tuple[str, str] | None:
    """What is missing and the fix, or ``None`` when *exc* is about something else."""
    text = str(exc).strip()
    for kind, message, reason, fix in _NO_LIBRARY:
        # The instrument server sends an error on as its type's name and text.
        if isinstance(exc, RuntimeError):
            message = f"{kind.__name__}: {message}"
        elif not isinstance(exc, kind):
            continue
        # After "Could not open VISA library:" come the libraries that were found and failed.
        if text == message if kind is OSError else text.startswith(message):
            return reason, fix
    return None


def explain_connect_error(exc: BaseException, fix: str) -> tuple[str, str]:
    """Why a connect failed, and the fix: *exc* and *fix*, or, with no VISA library, that."""
    return _missing_library(exc) or (str(exc), fix)


def connect_error_text(exc: BaseException) -> str:
    """One line for a failed connect, with the fix when the VISA library is missing."""
    missing = _missing_library(exc)
    return f"{missing[0]}. Fix: {missing[1]}" if missing else str(exc)


def visa_library_problem() -> str | None:
    """What to tell the user when PyVISA has no VISA library; ``None`` when it has one."""
    import pyvisa

    try:
        pyvisa.ResourceManager().close()
    except (OSError, ValueError, pyvisa.errors.VisaIOError) as exc:
        if _missing_library(exc):
            text = connect_error_text(exc)
            return f"{text[0].upper()}{text[1:]}."
    return None


def hislip_problem() -> str | None:
    """What to tell the user when pyvisa-py searches without zeroconf, which it needs to find
    network instruments that use HiSLIP; ``None`` otherwise."""
    try:
        import zeroconf  # noqa: F401
    except ModuleNotFoundError as exc:
        fix = "pyvisa-py needs the package zeroconf. Install with: pip install zeroconf"
        why = fix if exc.name == "zeroconf" else f"zeroconf could not be imported: {exc}"
    except ImportError as exc:
        why = f"zeroconf could not be imported: {exc}"
    else:
        return None
    import pyvisa

    try:
        manager = pyvisa.ResourceManager()
        library = type(manager.visalib).__module__
        manager.close()
    except (OSError, ValueError, pyvisa.errors.VisaIOError):
        return None
    if not library.startswith("pyvisa_py"):
        return None
    return f"Network instruments that use HiSLIP were not searched for: {why}"


def query_idn(resource: MessageBasedResource, timeout_ms: int = 2000) -> str:
    """Ask *resource* who it is, as a scan and ``station check`` both do."""
    resource.timeout = timeout_ms
    resource.write_termination = "\n"
    resource.read_termination = "\n"
    return resource.query("*IDN?").strip()


def answers_idn(resource: MessageBasedResource) -> bool:
    """Whether anything comes back for ``*IDN?``, also bytes that never make a whole line."""
    try:
        query_idn(resource)
    except Exception:  # each VISA library raises its own errors
        try:
            resource.write("*IDN?")
            resource.read_bytes(1)
        except Exception:
            return False
    return True
