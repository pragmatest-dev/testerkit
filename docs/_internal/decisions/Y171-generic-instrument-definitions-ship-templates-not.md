---
id: Y171
date: 2026-11-30
title: "Generic instrument definitions ship as TEMPLATES, not runtime dependencies (amends Y106 and Y116; removes…"
---

**Generic instrument definitions ship as TEMPLATES, not runtime dependencies (amends Y106 and Y116; removes F-4's `base:` into shipped definitions).** Y116's "Lookup is a union (project + registered packages + TesterKit)" no longer includes TesterKit's own package root for definitions: the shipped files are copy sources, and `base:` resolves only within the project. TesterKit ships its 6 generic definitions (generic_dmm/psu/smu/eload/fgen/oscilloscope) as templates: `testerkit init` copies the ones the starter station uses into the project's `instruments/`, and `testerkit instrument new --from <generic>` copies on demand. `base:` resolves only within the project (F-4's "base: into shipped definitions" mechanism removed). Mechanism 2 (a `base:`-only variant file under `instruments/` counts as a definition) is ratified. Examples 06/07, the four docs pages and three skills that `base:` on generics are updated. TesterKit ships no vendor definitions (the earlier keysight_34465a example was wrong). Decision 23.
