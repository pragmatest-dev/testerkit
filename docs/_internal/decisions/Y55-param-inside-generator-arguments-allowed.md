---
id: Y55
date: 2026-11-19
title: "`{param:}` inside generator arguments is allowed"
---

**`{param:}` inside generator arguments is allowed** (removes it from O7's defer list; owner: "this reference structure is good"). One reference form for all five uses: test argument, sub-sequence argument, list element, whole list, generator argument (`{linear: {start: {param: vmin}, stop: {param: vmax}, step: 0.1}}`). References resolve before generators expand; results are type-checked; the vector preview shows the expanded list.
