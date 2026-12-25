---
id: Y137
date: 2026-11-23
title: "`--sequence` with test paths / `-k` / `-m` narrows the sequence"
---

**`--sequence` with test paths / `-k` / `-m` narrows the sequence** (resolves execution-plan gap 5). `pytest --sequence buck tests/test_rail.py` runs only buck's steps whose `test:` is in the given paths, plus every step they `requires:` (Y8); `-k`/`-m` narrow the same way. The sequence still decides order, params, limits and which steps exist — narrowing can only remove steps. Steps not run are recorded as not selected; the session line says `sequence buck, narrowed by tests/test_rail.py`. Phase rules unchanged. Matches pytest: paths and `-k` narrow a run, never redefine it. **All execution-plan gaps resolved.**
