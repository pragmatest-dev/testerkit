---
id: Y123
date: 2026-11-23
title: "AD16: a wiring/continuity check is an ordinary test step — no special feature"
---

**AD16: a wiring/continuity check is an ordinary test step — no special feature.** Owner: "anyone can write a step and not rely on magic". Protected with `on_fail: stop` (Y20) and `requires:` on dependents (Y8). Built-in identity checks at connect still run (Y41, Y96); the step covers only what those can't prove (the signal path). Future (ROADMAP Later): continuity/hardware checks runnable outside a sequence, to check a station or fixture's wiring itself.
