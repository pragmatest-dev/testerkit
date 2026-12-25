---
id: Y31
date: 2026-11-16
title: "Part identity: one input"
---

**Part identity: one input** (Fable `.tmp/yaml-sweep/fable-part-identity.md` §1–7). The unit's `--uut-part-number` (+ `--uut-revision`) is the only selector; the spec file is looked up from them (case-insensitive part number, then revision). `--part` removed (errors naming the replacement). Part file: `part_number:` else its `id`; `revision:` present = that revision only, absent = all revisions; two files claiming the same (part number, revision) = load error; a part file that fails to load = error, not skipped. Nothing given + exactly one part file → used, with a session line naming it; several → error in development, prompt in other phases. Recorded `uut_part_number` uses the part file's spelling; no new columns. Multi-site: one part number + revision per session, one serial per site. No `default_part` key. History: the two flags came from different jobs (7eaddf89 report metadata 2026-02-08; ed89f47b spec loading 2026-04-27) and were never reconciled. Fixes today's silent part/revision mismatch, case-split history, null part number on id-only files, and family base/variant double-match. Operator UI runner (`api/runner.py`) must pass the part number, not `--part=<id>`. Developer judging a unit against another spec → a profile choice later, not a flag.
