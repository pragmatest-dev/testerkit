---
id: Y136
date: 2026-11-23
title: "CLI: one singular group per kind, verbs as subcommands"
---

**CLI: one singular group per kind, verbs as subcommands** (resolves execution-plan gap 1, CLI half). `testerkit station list \| show <name> \| setup \| check`; `fixture list \| show <name> \| setup <name> \| check <name>`; `instrument list \| show <name>`; `asset list \| show <serial>`; `part list \| show <name>`; `sequence list \| show <name>`; `profile list \| show <name>`. Matches today's singular groups (`cli/*.py`: station, instrument, catalog, data, schema, mcp); folders stay plural (a folder holds many; a command acts on a kind). Replaces plural `stations list` (Y56), `sequences list` / `profiles list|show` (Y18).
