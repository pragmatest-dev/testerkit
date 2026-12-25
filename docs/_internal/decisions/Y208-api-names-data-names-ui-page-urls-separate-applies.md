---
id: Y208
date: 2026-12-03
title: "API names = data names; UI page URLs are separate (applies Y144, Y64)"
---

**API names = data names; UI page URLs are separate (applies Y144, Y64).** HTTP/MCP filters are the exact run column names (Y144: `uut_part_number`, `station_definition`, `uut_lot_number`, `test_phase`, …; unknown = 400), and parameters that point at a config file use the same column word: `station_definition`, `part_definition`, `fixture_definition` (e.g. `/api/match?station_definition=bench_a`); paths keep `{id}` (Y173). The operator UI's own bookmarkable page URLs are a different concern and may stay short (owner: "API doesn't have to equal url … simplify the URLs … is a different thing"); only the UI's calls to the API use the API names. Owner ruled (2026-12-03).
