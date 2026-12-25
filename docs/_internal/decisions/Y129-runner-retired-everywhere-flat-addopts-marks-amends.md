---
id: Y129
date: 2026-11-23
title: "`runner:` retired everywhere; flat `addopts:` and `marks:` (amends Y92, Y128)"
---

**`runner:` retired everywhere; flat `addopts:` and `marks:` (amends Y92, Y128).** Profile top-level `addopts:` (string, exactly as on the command line / in `pytest.ini`); step and sequence-default top-level `marks:` (list of single-key plugin marks, e.g. `[{timeout: 600}]`). Both are pytest's own words, so no wrapper is needed (owner: "I don't think the runner is worth keeping"). Y128's rules stand: `marks:` only for plugin marks (TesterKit marks and `parametrize` = load error); `-m`/`-k`/test paths in `addopts` = load error in sequence-bound profiles (Y120); timeout/plugins/parallelism via `marks`/`addopts` (`-p`, `-n`); `marks:` documented only under reference "escape hatches".
