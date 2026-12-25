---
id: Y117
date: 2026-11-22
title: "Mechanical resolutions from the design-page rewrite and the before/after verification"
---

**Mechanical resolutions from the design-page rewrite and the before/after verification** (owner adopted). (3) Machine/tool state other than bench facts survives Y62: `.testerkit/local.yaml` `data_dir` override; `~/.testerkit/config.yaml` server URL, fallback data dir, session-start banner (Y62 removed only which-station and resource names). (5) Old O5 E1 (validator-first release) and E2 (YAML reader) are build-process items → execution plan, not design. (6) Stale "still open" references to items settled by Y27/Y81 removed. (7) The override order's command-line tier = the run-level flags already decided (`--sequence`, `--test-profile`, `--fixture`, `--station`/`--station-serial`, `--mock-instruments`, `--auto-confirm`, `--uut-*`); no flag overrides step fields (limits, params). (8) The renamed CLI/MCP command list is written in the execution plan following Y87. (Y11/Y49) Python generator helpers (`linear()` etc. in test code) belong to the deferred test-code pass; YAML generators come in this pass.
