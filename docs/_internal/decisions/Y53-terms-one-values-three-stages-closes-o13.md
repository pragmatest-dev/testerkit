---
id: Y53
date: 2026-11-18
title: "Terms for one value's three stages (closes O13)"
---

**Terms for one value's three stages (closes O13).** `params` = what a step gives a test (config key; pytest's and TesterKit's internal word: `callspec.params`, `Vector.params()`); `inputs` = what the run records (data model `inputs`/`outputs`, `context.configure`); `conditions` = spec-side only (band `when:` keys, `Capability.conditions`, `ConditionKey`). Sweep/loop values are recorded as `inputs`, not "conditions" (fixes Y13/Y21 wording). Station-type `settings: dict` dies with Y37.
