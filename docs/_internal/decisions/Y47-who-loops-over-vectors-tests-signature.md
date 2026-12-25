---
id: Y47
date: 2026-11-17
title: "Who loops over vectors = the test's signature"
---

**Who loops over vectors = the test's signature** (owner: "you use or you don't by signature", pytest-fixture style). No `loop:` step key. A test that takes `vectors` runs once and walks the expanded vectors itself (existing self-loop mode, `hooks.py` `pytest_generate_tests`); otherwise pytest makes one item per vector. The vector preview and `profiles show` print the mode and retry grain per step. Guardrails for mixtures (load-time errors) to be specified with the binding patterns.
