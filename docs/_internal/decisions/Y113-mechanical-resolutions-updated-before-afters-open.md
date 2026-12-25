---
id: Y113
date: 2026-11-21
title: "Mechanical resolutions of the updated before/after's open items"
---

**Mechanical resolutions of the updated before/after's open items** (`config-before-after.md` §6; owner adopted). (2a) Other events take their columns' renames: `RunStarted` `part_id`/`station_id`/`fixture_id`/`station_type` → `part_definition`/`station_definition`/`fixture_definition` (type dropped), `InstrumentDisconnected`/`CalibrationWarning` follow the instrument entry (`role`, `definition`, `serial_number`), step events carry `step_type`/`step_target` and drop the code-identity fields (Y64, Y76). (3) Prompt step keys = Y75(9) + `description` (Y110) + `auto_answer` (Y112): `name`, `prompt`, `params`, `sweeps`, `requires`, `on_fail`, `description`, `auto_answer`. (4) A profile override of a prompt's dialog replaces the whole `prompt:` (Y79); only `auto_answer` sits outside it. (5) Starter `pyproject.toml` `addopts` drop `--station` (one station used automatically, Y96) and `--uut-serial` (development needs no serial, Y98). (6) Session-line wording settled at build time (Y96 fixes content). (8) `TESTERKIT_UUT_RESOURCE` → `TESTERKIT_UUT_RESOURCE_NAME` (Y87 + Y101).
