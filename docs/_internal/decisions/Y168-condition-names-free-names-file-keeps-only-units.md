---
id: Y168
date: 2026-11-30
title: "Condition names are free; the names file keeps only units and measurement functions (replaces the…"
---

**Condition names are free; the names file keeps only units and measurement functions (replaces the condition-name list of Y24 D4 and the dimension synonyms of Y25; amends Y99, Y86).** Keep a standard UNITS list (required for conversion/comparison) and standard MEASUREMENT FUNCTIONS (catalog `MeasurementFunction`, needed for capability matching). DROP the shipped standard condition/parameter-name list and its synonyms: condition names are free and matched exactly (a part's `when:` and a test's sweep/param must use the same name; same rule as characteristics, Y161). A condition's unit and allowed values come from where the value is declared (band bound `unit:`, param/sweep declaration), not a global name table. Optional project names file for teams wanting typo checks / shared analytics names (opt-in; it declares no units, since a unit comes from where the value is declared). `vin` vs `input_voltage` is moot. The card must first map what the names file drives today (band unit conversion, L2 synonym warnings, `lx` from L3b) and remove it cleanly. Amends the L2-4 file and design §5.4 (named §5.3 in the plan cards). Decision 20.
