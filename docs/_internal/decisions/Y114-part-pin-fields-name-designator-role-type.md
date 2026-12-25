---
id: Y114
date: 2026-11-21
title: "Part pin fields: `name:` → `designator:`, `role:` → `type:`"
---

**Part pin fields: `name:` → `designator:`, `role:` → `type:`** (`models/part.py:44-71`). The pin's `name:` was not the key repeated — it is the board's pin designator ("J1.1", "TP5", "U3.14"); Y103 bans `name:` inside dict entries, so it becomes `designator:` (ATML `designator` attribute, "a reference designator such as A25"; the code comment's own word). The pin's `role:` (signal\|ground\|power\|reference, `PinRole`) is a category, so it becomes `type:` (Y56/Y60: type = category; role = a test's named instrument need only). Key = logical pin name (VOUT), unchanged.
