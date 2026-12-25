---
id: Y57
date: 2026-11-19
title: "`resource_name`"
---

**`resource_name`** (not `address`, not plain `resource`) for the string a driver uses to reach a device — the VISA/IVI/PyVISA/LabVIEW term ("resource" = the device, "resource name" = the string; owner: "resource isn't the string thing"). Covers `TCPIP::…`, `ASRL7::INSTR`, `Dev1`, vendor handles; passed to the driver unchanged; written by setup from discovery. One sweep (no users): YAML key, run `instruments[]` entry `resource_name`, measurement `instrument_resource_name`, instrument/route events, cloud files column. Rejects the `address` rename in the full-picture proposal (`.tmp/yaml-sweep/fable-full-picture.md`). Under review from that proposal (owner: layout "feels better", not yet settled): kind folders for definitions (`parts/`, `instruments/` [was `catalog/`], `fixtures/`, `stations/`) + one `assets/` folder for physical copies of any kind; one asset schema (exactly one of `instrument:`/`fixture:`/`station:`, `serial_number`, per-copy facts only, kind-checked); one file per copy; free subfolders inside each kind folder (id = filename, unique per kind); runs verify declared roles at connect, full scans only in setup.
