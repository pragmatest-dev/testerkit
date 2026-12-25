---
id: Y81
date: 2026-11-21
title: "G-O15: limit forms consolidated on bands (amends Y2)"
---

**G-O15: limit forms consolidated on bands (amends Y2).** `lookup` and `steps` retired — declared but never wired (`models/test_config.py:567-640`); bands (Y34, covered subsets, innermost wins) express both (exact-value `when:` for lookup; nested range `when:` + parent default for steps; `steps` also used retired `below:`). `expr` (formula limits) deferred to the existing ROADMAP item "Limit resolution: expression / lookup / step / callable strategies" (needs a safe evaluator; nothing uses it). `callable` kept (wired). Y2's principle (advanced capability kept, simple default) holds via one band mechanism instead of three overlapping ones.
