---
id: Y61
date: 2026-11-19
title: "Amends Y32: don't prompt for a serial the hardware reports"
---

**Amends Y32: don't prompt for a serial the hardware reports.** Identification rule applied to units and fixtures: if the part's `driver:` (or an active fixture's driver) reports a serial, no prompt — the reported serial is recorded; if one was also given (`--uut-serial-number`, scan) both must match or the run stops; if nothing can report it, prompt/scan per phase policy as Y32. Asset lookup for instruments (confirmed with owner): at connect the driver reports identity → model checked vs `definition` (Y41) and any `serial_number:` pin → asset record found in `assets/` by definition + serial → cal facts recorded; no report + pin → `identity_source: config`; no report, no pin → `identity_source: none` (cal gate Y44 stops production). Replaces today's join by role name (`instruments/loader.py`).
