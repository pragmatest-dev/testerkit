---
id: Y131
date: 2026-11-23
title: "Config `marks:` beat the code's decorators for single-valued marks"
---

**Config `marks:` beat the code's decorators for single-valued marks.** Today config marks are appended (`pytest_plugin/markers.py:94-97`, `item.add_marker` default `append=True`), so a plugin reading the closest mark (`timeout`, `flaky`) sees the decorator — code wins, contradicting Y79. Fix: add config marks with `append=False` (prepended) so they are the closest mark. Accumulating marks (`usefixtures`, `filterwarnings`) still add up (code + config). Config vs config unchanged: the list replaces whole across sequence default → step → profile (Y78/Y79). `profiles show` and the step's run-report entry list the effective marks per test.
