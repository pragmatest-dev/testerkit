---
id: Y166
date: 2026-11-30
title: "A name may be in both a sequence's `params:` and `sweeps:`; sequence `description:` allowed (extends Y21,…"
---

**A name may be in both a sequence's `params:` and `sweeps:`; sequence `description:` allowed (extends Y21, Y110, Y142).** (a) A name in both is allowed, not an error (owner: odd setup since the sweep immediately overrides the default, but legal: the declaration is what lets the loop value reach steps). (b) Sequence-level `description:` is allowed as optional text, shown where config is viewed, not in run data; same as a step's (Y110, Y142). Decision 18.
