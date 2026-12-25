---
id: Y127
date: 2026-11-23
title: "`testerkit.yaml` inline `profiles:` and top-level `runner:` retired"
---

**`testerkit.yaml` inline `profiles:` and top-level `runner:` retired.** Inline `profiles:` was a second place for the same profiles (`store.py:365-383` merges `profiles/*.yaml` into the same dict); every profile is now a file in `profiles/` (kind folders, Y59); the internal combined dict is filled from `profiles/` only; `--test-profile` help stops mentioning inline profiles. Top-level `runner:` (`models/project.py:120`) is read by nothing; project-wide pytest options live in pytest's own config (`pytest.ini` / `pyproject.toml` `[tool.pytest.ini_options]` `addopts`). A profile's and a step's `runner:` stay (Y92). Loading either retired key = error naming the new home.
