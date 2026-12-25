---
id: Y143
date: 2026-11-24
title: "Broken or duplicate definition files in the UI: inline status in the one list (F-4 step 3)"
---

**Broken or duplicate definition files in the UI: inline status in the one list (F-4 step 3).** Runs, `testerkit validate` and anything that uses a definition stay strict (Y64/F-4). Browsing views list every file found: list pages (stations, parts, fixtures, instruments, profiles, sequences) show one `data_table()` where a broken file is still a row — name from its file name, path, one-line problem, other cells "—", linking to the detail page's error card (file, field, problem, fix); status cell = icon + word ("⚠ Error" / "✓ OK"), never colour alone (WCAG 1.4.1); problem rows sort first; a header chip "⚠ N with problems" counts all files (not the filtered view) and is a URL-mirrored filter (`?status=problems`); no problems → no chip and no Status/Problem columns; duplicate ids → both files flagged, neither treated as good. Detail pages of a broken file show the error card. Prior art: IBM Carbon status indicators, WCAG 1.4.1, VS Code inline + count; Kubernetes/Home Assistant/GitHub Actions keep failed items in the main list. Source: `.tmp/yaml-sweep/fable-full-picture.md` §34. API/MCP shape pending.
