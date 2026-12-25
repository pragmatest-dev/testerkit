---
id: Y103
date: 2026-11-21
title: "No `name:` inside dict entries (closes O19; open item 6c)"
---

**No `name:` inside dict entries (closes O19; open item 6c).** A dict is keyed by name (Y89), so the key is the name, written once: fixture `connections:` entries drop their required `name:`; same for `instruments:` roles, `pins:`, `characteristics:`, `params:`, `limits:`, `prompts:`. A `name:` inside a dict entry = load error naming the key. Lists keep `name:` (no key): sequence `steps:`, fixture `sites:`.
