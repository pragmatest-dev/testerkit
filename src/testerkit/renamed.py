"""The options and variables that have the long name now (Y353, Y354). The old ones are errors
that give the new one."""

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

_VARIABLES = {
    "TESTERKIT_UUT_SERIAL": "TESTERKIT_UUT_SERIAL_NUMBER",
    "TESTERKIT_FIXTURE_SERIAL": "TESTERKIT_FIXTURE_SERIAL_NUMBER",
}
# One variable per site, ending in the site index.
_SITE_PREFIX = ("TESTERKIT_UUT_SERIAL_SITE_", "TESTERKIT_UUT_SERIAL_NUMBER_SITE_")


def check_renamed_variables() -> None:
    """Refuse an old variable that is set, so a unit is never saved without its serial number
    because of the old name. An empty variable is not set.

    Raises:
        ConfigError: naming the variable and its new name.
    """
    old_prefix, new_prefix = _SITE_PREFIX
    for name, value in sorted(os.environ.items()):
        new = _VARIABLES.get(name)
        if name.startswith(old_prefix):
            new = new_prefix + name.removeprefix(old_prefix)
        if new and value.strip():
            raise ConfigError(field=name, problem=f"{name} is now {new}", fix=f"set {new} instead")
