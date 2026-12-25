---
id: Y22
date: 2026-11-16
title: "D1 + bound shape + D5 settled"
---

**D1 + bound shape + D5 settled.** D1: specs are keys and numbers only (no string grammar). **One bound shape everywhere** — limits, band `when:` conditions, instrument ranges: `{low, high, comparator, unit}`, `comparator` = the existing ATML/IEEE 1671 enum (default GELE); one-sided comparators take only their bound; replaces `min`/`max`/`above`/`below` (D3 words retired, meaning kept) and `RangeSpec`'s `min`/`max`. Tolerance shape `{nominal, tolerance_pct | tolerance_abs}` (code names). `when:` entries: a bound, a single value, or a list (any-of); every `when:` name needs a value source (load error otherwise); unit-checked. D5: **no positional table** (owner: "unreadable nonsense … can't be read as a table without something like a header"); dense band lists use plain YAML flow style, one keyed row per line (`- {when: {range: 0.1, cal_interval: 24h}, pct_reading: 0.0030, pct_range: 0.0030}`); tools write band lists that way. Friend's all-of (`{4,5}&`) and absent (`None`) return as keyed forms only when a real spec needs them (Y2).
