---
id: Y77
date: 2026-11-21
title: "`characteristic_id` → `characteristic`"
---

**`characteristic_id` → `characteristic`.** Measurement reference fields are named after what they point at and hold the name you wrote, no suffix — same as `uut_pin`, `fixture_connection`, `instrument_role`, and the YAML reference `limits: {v_rail: {characteristic: rail_3v3}}`. Avoids `characteristic_name` (flat `_name` columns like `station_name`/`part_name`/`operator_name` are display labels). Unique key in data = `part_definition` + `characteristic`. Sweep: 30 files local, 8 in testerkit-server (no users; mechanical). Refines Y76's naming rule: reference fields inside a nested record are bare (`<entity>_<thing>` or the entity word), not `_name`/`_id`.
