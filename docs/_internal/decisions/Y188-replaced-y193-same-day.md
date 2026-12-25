---
id: Y188
date: 2026-12-03
title: "[REPLACED by Y193 the same day]"
---

**[REPLACED by Y193 the same day]** **Default `on_fail` splits by phase (amends Y75 (5)'s "one default for every step type").** Built-in fallback, used only when no step, sequence or profile sets `on_fail`: `development` → `continue` (every failure in one debugging run; `requires:` still protects dependents); any other phase name → `stop` (safe for hardware; with Y187 a deep failure ends the run level by level). No new `phases:` key: change it through the profile's top-level `on_fail:` (plan card L7-5, "the run's default"), the sequence default, or the step's own value. Follows Y185 (development is the only named phase). Owner adopted (2026-12-03).
