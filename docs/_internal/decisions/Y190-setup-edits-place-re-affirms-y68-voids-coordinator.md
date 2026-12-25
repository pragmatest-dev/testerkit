---
id: Y190
date: 2026-12-03
title: "Setup edits in place (re-affirms Y68; voids coordinator ruling L6 8's \"comment preservation not required\")"
---

**Setup edits in place (re-affirms Y68; voids coordinator ruling L6 8's "comment preservation not required").** `station setup` / `fixture setup` write only the changed keys in place; comments, key order and untouched lines survive (prior art: tomlkit in `uv add`/`poetry add`, toml_edit in `cargo add`, `pre-commit autoupdate`, ruamel round-trip). Git makes a whole-file rewrite recoverable, not harmless: the diff must match what setup reported. Owner ruled (2026-12-03).
