---
id: Y35
date: 2026-11-16
title: "`test_phase` everywhere"
---

**`test_phase` everywhere** (audit item 14): the run column, `--test-phase`, `TESTERKIT_TEST_PHASE`, and the profile key `test_phase:` (replaces C6's `phase:`). Kept as the one exception to the run table's entity-prefix pattern (`run_*`, `step_*`, `uut_*`, `part_*`, `station_*`…); a bare `phase` would collide with `MeasurementFunction.PHASE`. The `phases:` policy block in `testerkit.yaml` keeps its name.
