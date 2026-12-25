---
id: Y153
date: 2026-11-30
title: "One `context` for every level; `run_context` / `RunContext` / file-level `custom_metadata` removed"
---

**One `context` for every level; `run_context` / `RunContext` / file-level `custom_metadata` removed.** One `context` fixture/object for every level. Default (A): `configure` → inputs, `observe` → outputs of the record you are in when you call it (run record in a session fixture/conftest before the first step; step/vector record in a test). Special (B): `level="run"` keyword on `configure`/`observe` (the only non-default value; names the root, never an arbitrary ancestor), and `level: run` on a YAML prompt step for parity: the value lands on the run record; the observation event still carries the emitting step's path. Removed: the `run_context` fixture, the `RunContext` class (`set/get/update/as_dict`), the parquet file-level `custom_metadata` copy; old names error with the replacement. Run row `inputs`/`outputs` get filled. Owner: "a path to more levels if needed and consolidates concepts and API — the entire objective of this refactor". Identity set mid-run (e.g. serial read from DUT EEPROM) is a SEPARATE discussion, not part of this decision. Relates to Y53. Decision 5.
