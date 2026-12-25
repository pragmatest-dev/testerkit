---
id: Y74
date: 2026-11-20
title: "G-T3: a profile may set a sequence's top-level params"
---

**G-T3: a profile may set a sequence's top-level params.** Profile `params:` sets values of the sequence interface (Y54) for every sequence in its `sequences:` scope; a name not declared by a sequence in scope = load error naming profile + sequence. Order (last wins): sequence default → profile → calling sequence's arguments for a sub-sequence (Y21 cascade). Avoids overriding every step that uses `{param: name}`.
