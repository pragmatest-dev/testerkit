---
id: Y45
date: 2026-11-17
title: "Asset model D8: fixture unit serial"
---

**Asset model D8: fixture unit serial.** Opt-in per fixture file: `serialized: true`. Typed identity input `--fixture-serial` → env → prompt (same rules as the unit serial); asked only when the selected fixture is serialized and never in development (Y32); no recent-values list (Y33: serials never offered — proposal default, owner settled without changing it). New `RunStarted` field + run column `fixture_serial_number` beside `fixture_id`. Not a `required_inputs` entry. Reading a fixture ID (resistor/EEPROM) is an ordinary step that checks it equals the entered serial.
