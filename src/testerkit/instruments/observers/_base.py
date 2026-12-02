"""Observer registry and auto-detection from driver module namespace.

Extend via entry points in pyproject.toml::

    [project.entry-points."testerkit.observers"]
    mydriver = "my_package.observers:MyDriverObserver"
"""

from __future__ import annotations

from testerkit.instruments.observer import DriverObserver

# Maps driver module prefix → observer driver library name.
_PREFIX_MAP: dict[str, str] = {
    # Cross-vendor frameworks
    "pymeasure.": "pymeasure",
    "instruments.": "instrumentkit",
    "pyvisa.": "visa",
    "vxi11.": "visa",
    "qcodes.": "qcodes",
    "ophyd.": "ophyd",
    "instrumental.": "instrumental",
    "lantz.": "lantz",
    "ivi.": "ivi",
    "slave.": "slave",
    "easy_scpi.": "easy_scpi",
    "yaqc.": "yaqc",
    # Vendor SDKs
    "RsInstrument.": "rsinstrument",
    "tm_devices.": "tektronix",
    "nidaqmx.": "nidaqmx",
    "niscope.": "ni_modular",
    "nidcpower.": "ni_modular",
    "nidmm.": "ni_modular",
    "nifgen.": "ni_modular",
    "niswitch.": "ni_modular",
    "nidigital.": "ni_modular",
    # Motion control
    "thorlabs_apt.": "motion",
    "thorlabs_apt_device.": "motion",
    "zaber_motion.": "motion",
    "pipython.": "motion",
    # Protocol libraries
    "pymodbus.": "modbus",
    "minimalmodbus.": "modbus",
    # Domain-specific (generic/prefix fallback)
    "epics.": "epics",
    "lakeshore.": "lakeshore",
    "seabreeze.": "seabreeze",
    "zhinst.": "zhinst",
    "dwfpy.": "dwfpy",
    "picosdk.": "picosdk",
    "pylablib.": "pylablib",
}


def detect_driver_library(driver_class: type) -> str:
    """Detect the driver library from the driver class's module namespace."""
    module = driver_class.__module__
    for prefix, driver_library in _PREFIX_MAP.items():
        if module.startswith(prefix):
            return driver_library
    return "generic"


def get_observer_class(driver_library: str) -> type[DriverObserver]:
    """Get the observer class for a driver library. Falls back to generic."""
    return DriverObserver._registry.get(driver_library, DriverObserver._registry["generic"])
