---
id: Y185
date: 2026-12-03
title: "`development` is the only phase name the framework knows (amends Y124's shipped defaults)"
---

**`development` is the only phase name the framework knows (amends Y124's shipped defaults).** Built-in `require:` lists: `development: [verify_limit_configured]`; any other name: `[unit_serial_recorded, verify_limit_configured]`. `characterization` loses its own built-in list. `production`, `validation`, `characterization` are recommended example phases — shown in docs and written by `testerkit init` — conventions, not special cases ("We can show them as example phases but don't need to treat them special in the framework"). A written `phases.<name>.require` still replaces the default for that phase. Owner adopted (2026-12-03).
