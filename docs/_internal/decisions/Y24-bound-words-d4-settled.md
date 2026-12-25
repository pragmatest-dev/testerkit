---
id: Y24
date: 2026-11-16
title: "Bound words + D4 settled"
---

**Bound words + D4 settled.** One pair, `low`/`high` + `comparator`, in every interval role (limits, `when:`, `range:`) — Fable `.tmp/yaml-sweep/fable-interval-words.md`: no standard uses role-specific bound words; comparator codes are defined in low/high; data columns `limit_low`/`limit_high`/`limit_comparator`. `lower`/`upper` rejected (column churn, no gain); Cpk/metrics pages may label bounds LSL/USL. `min`/`max` rejected with a did-you-mean (no aliases); `RangeSpec` `min`/`max` → `low`/`high` + comparator. Role wording lives in output ("limit 3.20 ≤ x ≤ 3.45 V", "applies when …", "range 1 mV to 750 V"). Validator must reject a one-sided comparator with its bound on the wrong side (bug confirmed: `{low: 5, comparator: LT}` passes every value, `test_config.py:221`). **D4:** shipped dimension list seeded from `ConditionKey` (`capability.py:375-424`), reconciled with the catalog's 102 names, one unit/value list per name, single data file generating the Python enum, JSON Schema enum and docs table; maintained by the catalog pipeline; projects add names under `dimensions:` in `testerkit.yaml`, may not redefine or alias shipped names; standard names recommended, enforced only where two files must agree; near-synonym warning (e.g. `freq` → `frequency`). Examples use `input_voltage`, `calibration_interval`.
