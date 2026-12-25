---
id: Y110
date: 2026-11-21
title: "Optional step `description:` (readable text), no column"
---

**Optional step `description:` (readable text), no column.** Step `name:` stays identifier-style (Y76; used by profiles, `requires:`, `{output:}`, data). `description:` = any text, same word/meaning as on station, fixture, part, connection, role (Y105); never referenced; shown in the local operator UI and reports beside the name, read from the sequence file. Not in run data (cloud/exported runs show the name only); a `step_description` column can be added later if cloud reports need it, covering sequence descriptions and test docstrings together (today `TestStep.description` is not persisted either). Source: `.tmp/yaml-sweep/fable-full-picture.md` §19.
