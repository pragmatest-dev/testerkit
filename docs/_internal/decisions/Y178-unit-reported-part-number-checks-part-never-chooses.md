---
id: Y178
date: 2026-12-03
title: "A unit-reported part number checks the part, never chooses it (amends Y96; follows Y177)"
---

**A unit-reported part number checks the part, never chooses it (amends Y96; follows Y177).** The unit's driver is named by the part file, so the part must be chosen before the unit can report. Part order: `--uut-part-number` (launch page always passes it) → several part files: the operator chooses (development: error listing them) → the only part file. The unit's reported part number / revision is then checked against the chosen part; a mismatch stops the run. Y96's "unit-reported part number" selection step is removed. Owner chose option A (2026-12-03).
