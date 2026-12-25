---
id: Y165
date: 2026-11-30
title: "Python generator helpers match YAML exactly (amends Y117's deferral; applies Y11)"
---

**Python generator helpers match YAML exactly (amends Y117's deferral; applies Y11).** `linear(start=, stop=, step= \| count=)` (stop included), `logarithmic(start=, stop=, count=)` (values, not exponents), `repeat(value=, count=)`; `linspace`/`arange`/`logspace`/`geomspace`/positional `repeat` error with the replacement. One small card, placed with L9 cleanup. (17b, CONFIRMED, no change) The `testerkit_sweeps` marker stays ONE decorator holding a list of layers (top entry = outer, no stacking, since 570ae9aa, 2026-04-26), so a sweep copies literally between code and YAML `sweeps:`; this decision only renames the generator functions inside it. Decisions 17, 17b.
