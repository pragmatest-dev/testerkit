---
id: Y91
date: 2026-11-21
title: "`verify_requires_limit` → phase policy `limits:` (open item 3)"
---

**`verify_requires_limit` → phase policy `limits:` (open item 3).** Profile key `verify_requires_limit` retired; `phases.<phase>.limits: required \| optional` in `testerkit.yaml`, default `required`. `required`: a `verify()` with no limit configured = error naming the measurement. `optional`: recorded unjudged (DONE), same as `limits: {name: null}` (Y79). A profile picks the phase (`test_phase:`); the phase brings its policy (same pattern as `calibration`, Y44).
