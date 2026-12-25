---
id: Y128
date: 2026-11-23
title: "`runner:` matches pytest; step marks are rare (amends Y92, Y120)"
---

**`runner:` matches pytest; step marks are rare (amends Y92, Y120).** Profile `runner:` has one key, `addopts`, written exactly as on the command line / in `pytest.ini`; `markexpr` and `keyword` retired (`-m`/`-k` inside `addopts` do the same in pytest's words). Y120's selection rule now reads: in a sequence-bound profile, `-m`, `-k` or test paths inside `addopts` = load error. A step's (and sequence-level default's) `runner.markers` → `runner.marks` (pytest's word for applying marks, `pytest.param(..., marks=)`; avoids clashing with `pytest.ini` `markers` = registration). Owner: keep but "super rare": `marks` accepts only plugin marks TesterKit has no key for (e.g. `timeout`); a TesterKit mark (`testerkit_*`) = load error pointing to the real key; `parametrize` = load error pointing to `sweeps:`. Documented only on the reference page under "escape hatches" — never in examples, `init` tiers, tutorial or AI skills.
