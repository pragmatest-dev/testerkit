---
id: Y122
date: 2026-11-23
title: "AD15: sites state only what differs"
---

**AD15: sites state only what differs.** A fixture may have shared top-level `connections:` and `sites:` together (today they are mutually exclusive, `models/test_config.py:443-500`). `sites:` stays a list (position = site index, Y89), each with `name`, `uut_resource_name` (Y101) and optional `connections:`. A site's connection entry changes only the fields it names (e.g. `instrument_channel`) — a named exception to Y78/Y79 whole-replace, the same kind as the asset overlay (Y59/Y64): one position overriding what differs there. A site key not in the shared `connections:` adds a site-only connection and must be complete (`uut_pin`/`net` + `instrument_role`), else load error naming it. Y121 (one connection per pin + function) is checked per site after merging. Source: `yaml-schema-proposals.md` P4.1 (its dict-keyed sites not taken; list per Y89).
