---
id: Y33
date: 2026-11-16
title: "Recent inputs + what `.testerkit/` is"
---

**Recent inputs + what `.testerkit/` is.** Prompts offer the last 3 values per field (newest first) plus "Enter new" (owner's design) — part number, revision, lot, operator, other `required_inputs`; never a serial; read only when a prompt is actually shown (flag/env/headless/development runs never read it); no expiry timer (no `recall_hours` key) because the operator always picks; UI shows the same as a dropdown. Stored as a `recent:` section in `.testerkit/local.yaml`. **`.testerkit/` is TesterKit's own state folder** (like `.git/`/`.venv/`): tool-written via `store.py`, git-ignored, not project configuration; `local.yaml` is tool state (discovered addresses, `data_dir` override, `recent:`), not a hand-maintained file — clarifies Y9 and keeps two local files.
