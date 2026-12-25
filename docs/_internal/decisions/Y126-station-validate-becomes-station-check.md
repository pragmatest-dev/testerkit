---
id: Y126
date: 2026-11-23
title: "`station validate` becomes `station check`"
---

**`station validate` becomes `station check`** (one command). Today's `testerkit station validate` (`cli/station.py:122`) already queries instrument identity over VISA and compares it with the station file — the job Y68 gave `station check` (plus pins, asset lookup, calibration). "validate" = config files are correct, no hardware (`testerkit validate`, `cli/validate.py`); "check" = the hardware is what the files say (`station check`, `fixture check`). `--strict` retired (Y41: any identity mismatch is already an error).
