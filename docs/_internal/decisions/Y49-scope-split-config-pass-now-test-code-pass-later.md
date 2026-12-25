---
id: Y49
date: 2026-11-18
title: "Scope split: config pass now, test-code pass later"
---

**Scope split: config pass now, test-code pass later** (owner: "I'd rather tackle [test code] holistically and not piecemeal … move a simplification pass for test code to after simplifying config"). This pass changes YAML/config, data records and engine behaviour only; test code keeps today's API. A sequence step carries today's marker fields unchanged, including `characteristics:` / `connections:` for wiring, and tests keep the `context.connections` loop. **Moved to the test-code pass** (research kept in `.tmp/yaml-sweep/fable-asset-model.md` §3A–3C′): asset decisions 10, 11, 13 (typed connection values, `vectors.values()`, scan/loop patterns, channel delivery, retiring `context.connections`/markers/`pins`/`routes`/`fixture_manager`), 17, 18, 20 and the hint part of 19 (interface type hints, mocks from driver class), new marker helpers (`testerkit_roles`, `characteristic()`/`connection()`), and the six binding-mixture errors. Y47 stands as a record of existing behaviour only. **Stays in the config pass:** Y12–Y46 config parts (incl. step `roles:` key, Y46), Y48 switch protection (engine behaviour). Remaining config decisions: asset 12, 14, 15, 16, 22; open O5, O6, O7, O8, O10–O16, O18, O19.
