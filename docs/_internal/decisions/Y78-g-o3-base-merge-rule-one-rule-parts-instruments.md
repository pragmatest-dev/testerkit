---
id: Y78
date: 2026-11-21
title: "G-O3: `base:` merge rule, one rule for parts, instruments, fixtures, stations"
---

**G-O3: `base:` merge rule, one rule for parts, instruments, fixtures, stations.** Keyed maps merge by key: same name replaces the inherited entry WHOLE (no field-level merge inside an entry), new name adds, `name: null` removes (removing a name the base lacks = load error). Plain values and lists replace whole (`parts:`, `stations:`, `revision`). `base:` may chain; cycle = load error. Distinct from the asset overlay (Y59/Y64/Y42): an asset record overrides only per-asset fields of a definition's entry (e.g. `instruments.dmm.resource_name`). Before building: check today's part `base:` merge against this rule so existing part variants don't change silently.
