"""The options and variables that have a new name now (Y353, Y354, Y370). The old ones are errors
that give the new one. So are an old action of an
MCP tool and an old address of the HTTP API (Y381)."""

from __future__ import annotations

import os

from testerkit.config_errors import ConfigError

OPTIONS = {
    "--station": "--station-definition",
    "--fixture": "--fixture-definition",
    "--uut-serial": "--uut-serial-number",
    "--uut-serials": "--uut-serial-numbers",
    "--fixture-serial": "--fixture-serial-number",
    "--station-serial": "--station-serial-number",
}

METRICS_ACTIONS = {"summary": "yield"}  # of the MCP tool ``testerkit_metrics`` (Y381)
ROUTES = {  # of the HTTP API, under its prefix (Y381, Y428)
    "/metrics/summary": "/metrics/yield",
    "/files/catalog": "/files",
}

# The policies of a phase, renamed to ``require_`` and the thing required (Y270, Y382, Y386).
POLICIES = {
    "verify_limit_configured": "require_limits",
    "unit_serial_recorded": "require_uut_serial_number",
    "required_inputs_recorded": "require_inputs",
    "files_committed": "require_committed_files",
    "all_steps_selected": "require_all_steps",
    "fixture_serial_recorded": "require_fixture_serial_number",
    "instruments_in_calibration": "require_calibration",
    "measurements_linked_to_spec": "require_characteristics",
    "bands_covered": "require_band_coverage",
}

# The durations of ``testerkit connect`` and ``testerkit forward`` (Y370), and their variables.
FORWARD_OPTIONS = {
    "--timeout": "--timeout-seconds",
    "--interval": "--interval-seconds",
    "--channel-flush-age": "--channel-flush-age-seconds",
    "--event-flush-age": "--event-flush-age-seconds",
    "--live-linger-ms": "--live-linger-seconds",
    "--live-max-gate-s": "--live-max-gate-seconds",
    "--live-min-interval-s": "--live-min-interval-seconds",
    "--live-keepalive-after": "--live-keepalive-after-seconds",
    "--live-files-linger-ms": "--live-files-linger-seconds",
    "--live-files-ended-grace-s": "--live-files-ended-grace-seconds",
    "--live-events-linger-ms": "--live-events-linger-seconds",
    "--live-channels-linger-ms": "--live-channels-linger-seconds",
    "--live-channels-descriptor-refresh-ms": "--live-channels-descriptor-refresh-seconds",
}
FORWARD_VARIABLES = {
    "TESTERKIT_FORWARD_CHANNEL_FLUSH_AGE": "TESTERKIT_FORWARD_CHANNEL_FLUSH_AGE_SECONDS",
    "TESTERKIT_FORWARD_EVENT_FLUSH_AGE": "TESTERKIT_FORWARD_EVENT_FLUSH_AGE_SECONDS",
    "TESTERKIT_LIVE_LINGER_MS": "TESTERKIT_LIVE_LINGER_SECONDS",
    "TESTERKIT_LIVE_MAX_GATE_S": "TESTERKIT_LIVE_MAX_GATE_SECONDS",
    "TESTERKIT_LIVE_MIN_INTERVAL_S": "TESTERKIT_LIVE_MIN_INTERVAL_SECONDS",
    "TESTERKIT_LIVE_KEEPALIVE_AFTER_S": "TESTERKIT_LIVE_KEEPALIVE_AFTER_SECONDS",
    "TESTERKIT_LIVE_FILES_LINGER_MS": "TESTERKIT_LIVE_FILES_LINGER_SECONDS",
    "TESTERKIT_LIVE_FILES_ENDED_GRACE_S": "TESTERKIT_LIVE_FILES_ENDED_GRACE_SECONDS",
    "TESTERKIT_LIVE_EVENTS_LINGER_MS": "TESTERKIT_LIVE_EVENTS_LINGER_SECONDS",
    "TESTERKIT_LIVE_CHANNELS_LINGER_MS": "TESTERKIT_LIVE_CHANNELS_LINGER_SECONDS",
    "TESTERKIT_LIVE_CHANNELS_DESCRIPTOR_REFRESH_MS": (
        "TESTERKIT_LIVE_CHANNELS_DESCRIPTOR_REFRESH_SECONDS"
    ),
}


def forward_note(old: str) -> str:
    """What the error for *old*, an option or variable of Y370, adds after the new name."""
    if old.lower().endswith(("-ms", "_ms")):
        return ", and takes seconds now, not milliseconds"
    return ", in seconds"


_VARIABLES = {
    "TESTERKIT_UUT_SERIAL": "TESTERKIT_UUT_SERIAL_NUMBER",
    "TESTERKIT_FIXTURE_SERIAL": "TESTERKIT_FIXTURE_SERIAL_NUMBER",
}
# One variable per site, ending in the site index.
_SITE_PREFIX = ("TESTERKIT_UUT_SERIAL_SITE_", "TESTERKIT_UUT_SERIAL_NUMBER_SITE_")


_SERVICE_VARIABLES = {
    "TESTERKIT_DAEMON_IDLE_TIMEOUT": "TESTERKIT_SERVICE_IDLE_TIMEOUT_SECONDS",
    "TESTERKIT_DAEMON_SPAWN_TIMEOUT": "TESTERKIT_SERVICE_SPAWN_TIMEOUT_SECONDS",
    "TESTERKIT_DAEMON_CPU_CAP": "TESTERKIT_SERVICE_CPU_CAP",
    "TESTERKIT_RUN_ORPHAN_TIMEOUT": "TESTERKIT_RUN_ORPHAN_TIMEOUT_SECONDS",
}


def check_renamed_service_variables() -> None:
    """Refuse an old variable of the background services that is set.

    Call it in the program that starts or uses a service, never in the service itself, which
    would end with the message in its log only.

    Raises:
        ConfigError: naming the variable and its new name.
    """
    for old, new in _SERVICE_VARIABLES.items():
        if os.environ.get(old, "").strip():
            raise ConfigError(field=old, problem=f"{old} is now {new}", fix=f"set {new} instead")


def check_renamed_variables() -> None:
    """Refuse an old variable that is set, so a unit is never saved without its serial number
    because of the old name. An empty variable is not set.

    Raises:
        ConfigError: naming the variable and its new name.
    """
    check_renamed_service_variables()
    old_prefix, new_prefix = _SITE_PREFIX
    for name, value in sorted(os.environ.items()):
        new = _VARIABLES.get(name)
        if name.startswith(old_prefix):
            new = new_prefix + name.removeprefix(old_prefix)
        if new and value.strip():
            raise ConfigError(field=name, problem=f"{name} is now {new}", fix=f"set {new} instead")
