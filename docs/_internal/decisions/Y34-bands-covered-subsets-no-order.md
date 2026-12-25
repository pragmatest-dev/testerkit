---
id: Y34
date: 2026-11-16
title: "Bands: covered subsets, no order"
---

**Bands: covered subsets, no order** (replaces Y23's first-match; closes audit item 8). Each row is a box in condition space (range = interval with comparator edges, value/list = finite set, unmentioned dimension = whole axis). Overlapping rows must be nested: the row inside another (every dimension within the other's) wins — the innermost containing row is always unique; a partial overlap (neither inside the other) is a load error naming the overlapping box and fixes; identical rows = error; top-level values = optional fallback; order meaningless. Computed exactly (standard units, decimals), pairwise at load; lookup = innermost containing box; tools can print each row's effective region (box minus nested boxes). Every `when:` name across the list needs a value source (Y22), even for rows that don't name it. Owner: "covered subsets vs partial overlaps". Gap rules from Y23 stand (planned vector in a gap = load error; run time = ERRORED; matching = unspecified).
