---
id: Y9
date: 2026-11-14
title: "Machine-local settings (A4)"
---

Machine-local settings (A4): two git-ignored files split by subject, each key in exactly one. Global `~/.testerkit/config.yaml` = machine facts (which station this PC is, server URL, fallback data location). Project `.testerkit/local.yaml` = checkout facts (non-discoverable per-role addresses, `data_dir` override). Neither may change a verdict; session-start banner lists overrides. Committed config stays at the root. Owner: "just do something, tweak later".
