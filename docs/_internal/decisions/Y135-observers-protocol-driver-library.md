---
id: Y135
date: 2026-11-23
title: "Observers: \"protocol\" → \"driver library\""
---

**Observers: "protocol" → "driver library".** An observer is an adapter between the test and a driver library that records what passes through (settings → `InstrumentSet`, configure → `InstrumentConfigure`, reads → channel samples `source_method: observer.read`); `DriverObserver` and the word "observer" stay. The strings it keys on name driver libraries (PyMeasure, nidaqmx, pymodbus…), not protocols: `observer_protocols` (plugin-author attribute) → `driver_libraries`; `detect_protocol` → `detect_driver_library`; `get_observer_class(protocol)` → `get_observer_class(driver_library)`; docstrings/comments "observer protocol name" → "driver library name" (`instruments/observer.py`, `instruments/observers/`). Behaviour and the `testerkit.observers` entry point unchanged.
