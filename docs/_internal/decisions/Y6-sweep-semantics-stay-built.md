---
id: Y6
date: 2026-11-14
title: "Sweep semantics stay as built"
---

Sweep semantics stay as built: keys in the **same layer iterate together** (paired, equal lengths); **separate layers are combinatorial** (nested loops). No `zip:` key, no one-key-per-layer rule — retires Fable decision 11. Fix is docs only (`reference/configuration.md:289` "cross-products" comment; `markers.md` unequal-length "OK" example), plus a validator error naming both lengths when a same-layer list mismatches.
