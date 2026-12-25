---
id: Y230
date: 2026-12-22
title: "A limit must hold what its comparator needs, or it is an error before it is used (extends Y22, Y24)"
---

**A limit must hold what its comparator needs, or it is an error before it is used (extends Y22, Y24).** Covers limits in code, markers, YAML and taken from a part spec. (1) A number with only `nominal` is an error: add a tolerance, a range, or `comparator: EQ` or `NE`; text with only `nominal` still means "must equal". (2) `EQ` and `NE` need a `nominal`. (3) A limit with nothing to judge against is an error; so is a part value with no tolerance, unless the limit adds one. One-sided limits need no comparator and do not change. YAML and markers: at load; a limit given to `verify`: when that line runs. Owner adopted ("Record the rule"). Not built. Open: how a part states min, typ and max, and typical values.
