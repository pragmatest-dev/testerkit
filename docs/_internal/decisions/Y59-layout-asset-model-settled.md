---
id: Y59
date: 2026-11-19
title: "Layout and asset model settled"
---

**Layout and asset model settled** (closes AD22, N1). Definitions in kind folders: `parts/`, `instruments/` (was `catalog/`; matches the cloud's "Instrument"), `fixtures/`, `stations/`; physical copies of any kind (instrument, fixture, station) in one `assets/` folder (today's `instruments/` asset files move there). One asset schema: exactly one definition key (`instrument:` / `fixture:` / `station:`), `serial_number` required, per-copy facts only (`resource_name`, `hostname`, `location`, `roles.<role>.resource_name|serial_number`, `cal_due`, `cal_certificate`), fields checked per kind, anything belonging to the definition = load error. One file per copy. Free subfolders inside every kind folder; top folder = kind (Y10); id = filename, unique per kind (duplicates = load error). Runs connect and verify declared roles (identity vs definition, pinned serials, asset lookup by model + serial); full discovery scans only in `setup`. Instance rule (from the full-picture proposal): a definition may state per-copy facts for its only copy; an asset record states them for one copy and can change nothing else.
