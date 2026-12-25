---
id: Y120
date: 2026-11-23
title: "Profiles without a sequence: step settings for discovered tests + pytest selection (open decision 7;…"
---

**Profiles without a sequence: step settings for discovered tests + pytest selection (open decision 7; amends Y118, Y18, Y92).** Fixes a Y118 regression (today's profile `tests:` keyed by test name works for pytest-discovered tests). A profile without `sequence:` may have `steps:`; keys are step_paths of the plain pytest run (test name, `Class/method`, Y76) or a pytest node id (`tests/psu/test_rail.py::test_rail`); a name matching more than one collected test = load error naming the node ids to use; a key matching nothing = load error (Y94) — except a test excluded by the run's selection is simply unmatched and `profiles show` lists it. Selection: in a profile WITHOUT `sequence:`, pytest's own selection is allowed (`runner.markexpr` = `-m`, `runner.keyword` = `-k`, `addopts` incl. `-m`/`-k`/paths) — without a sequence, selection is vanilla pytest's job (owner); command-line selection combines with it as pytest combines `addopts`. In a profile WITH `sequence:`, selection options (incl. via `addopts`) = load error (the sequence decides what runs, Y18).
