---
id: Y106
date: 2026-11-21
title: "`scaffold:` retired; instrument definitions reuse `datasheet:` (open item 7c)"
---

**`scaffold:` retired; instrument definitions reuse `datasheet:` (open item 7c).** Optional `datasheet:` (path or URL), the key part definitions already have (`models/part.py`): present = checked against that document (written by the datasheet pipeline); absent = not checked (`station setup` identity-only definitions, the skill's model-knowledge fast path, shipped generics). No verdict effect, never in run data; tools may show "no datasheet". Y68 stands as written (setup writes identity only, no flag). Why: nothing in Python reads `scaffold` (`models/catalog.py:65` declares it); "scaffold" already means the `testerkit init` skeleton; a flag to remember to clear rots; `source: datasheet\|knowledge\|discovered` rejected (a definition is mixed-provenance), `verified:` rejected (against what?). Follow-on: the datasheets skill's fast path is renamed (e.g. "quick entry") so "scaffold" keeps one meaning; six shipped generics drop the flag. Source: `.tmp/yaml-sweep/fable-full-picture.md` §24.
