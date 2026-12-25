---
id: Y141
date: 2026-11-23
title: "No `.testerkit/local.yaml` `data_dir` override (corrects Y117(3), amends Y9)"
---

**No `.testerkit/local.yaml` `data_dir` override (corrects Y117(3), amends Y9).** It was never built (no reader in `src/`); the per-checkout case ("put this checkout's runs on another disk without editing `testerkit.yaml`") is covered by `--data-dir` on the command line (`pytest_plugin/hooks.py:297, 360`) or in a git-ignored local pytest config. Data location order stays: `--data-dir` → `testerkit.yaml` `data_dir:` → `TESTERKIT_HOME` → user-data default (`data/data_dir.py`). `.testerkit/` holds only recent inputs (Y33). Plan card L8-5: drop the `data_dir` field.
