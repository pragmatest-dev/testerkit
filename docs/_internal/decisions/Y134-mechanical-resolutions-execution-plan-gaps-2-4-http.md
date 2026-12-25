---
id: Y134
date: 2026-11-23
title: "Mechanical resolutions of execution-plan gaps 2–4 and the HTTP half of gap 1"
---

**Mechanical resolutions of execution-plan gaps 2–4 and the HTTP half of gap 1** (owner adopted). (2) Local file record `FileArtifactMetadata.resource` (beside `instrument_role`) → `instrument_resource_name` (same shape and rule as channels, Y102). (3) `VectorStarted`/`VectorEnded` `node_id` and `StepsDiscovered` item keys follow Y113: `step_target`, code-identity fields dropped. (4) A test class's own group row in a plain pytest run: `step_type: sequence`, `step_target:` the class's node id (Y13/Y76). (1, HTTP) Routes follow the folders (Y59): `/instruments/catalog/…` → `/instruments/…` (definitions), `/instruments/assets…` → `/assets/…`. Still open: CLI group spelling (`station` vs `stations`) and `--sequence` with explicit test paths.
