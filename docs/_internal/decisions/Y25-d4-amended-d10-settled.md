---
id: Y25
date: 2026-11-16
title: "D4 amended + D10 settled"
---

**D4 amended + D10 settled** (prior art: `.tmp/yaml-sweep/synonyms-prior-art.md` — SCPI, Ruff, ECLASS, SNOMED, ASAM ODS, Kubernetes, SI, UCUM, pint). **Dimension names:** comprehensive shipped list (ConditionKey + catalog names + common datasheet spellings); shipped synonyms, each unique across the list and carrying a removal date; a synonym in a file loads with warning + autofix, is an error in CI; run data / matching always store the canonical name; projects/companies add names and synonyms under `dimensions:` but cannot redefine canonical names; one synonym → two names = load error. Retracts Y24's "no aliases". **Units (D10):** shipped units list with quantity per unit and SI prefixes; one canonical symbol per unit, case-sensitive; small closed list of unambiguous typographic variants only (`Ω`→`ohm`, `°C`→`degC`, `µ`→`u`, l/L) — no bare-letter or ambiguous aliases (no `C`, no `sec`); each dimension declares a quantity, compatible units convert, incompatible = error; dB/dBm don't convert without a stated reference; projects add units (with quantity) but can't redefine or alias existing ones; conversion via pint (0.26.2 on PyPI) with redefinition set to raise, behind our own list — measure import time before adding, else a small prefix table. Replaces old D9.
