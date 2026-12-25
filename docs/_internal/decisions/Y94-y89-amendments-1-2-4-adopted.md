---
id: Y94
date: 2026-11-21
title: "Y89 amendments 1, 2, 4 adopted"
---

**Y89 amendments 1, 2, 4 adopted** (Fable §20; amendment 3 adopted separately as Y95). (1) Every profile `steps:` key must match at least one step in the profile's scope; a key matching nothing = load error; `profiles show` lists what each key matched (replaces Y18's "in each listed sequence"). (2) Profile `params:` set a sequence's defaults (lowest tier): a call site's value or a sweep over that param still wins (restates Y74 with sweeps explicit); to change one call site, override the call step's `params:` by name. (4) A path entry replaces a name entry whole for that call site (Y79); it must restate what it keeps.
