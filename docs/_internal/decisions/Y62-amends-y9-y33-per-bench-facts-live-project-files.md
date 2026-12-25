---
id: Y62
date: 2026-11-19
title: "Amends Y9/Y33: per-bench facts live in project files, written by `setup`"
---

**Amends Y9/Y33: per-bench facts live in project files, written by `setup`.** One bench: `hostname` and role `resource_name`s in the station definition file (instance rule, Y59). Each further copy: its asset record (`assets/<any>.yaml`: `station:`, `serial_number`, `hostname`, `location`, `instruments: {<role>: {resource_name, serial_number}}`). Run picks station by `hostname` match (`--station` overrides); two files naming one hostname = load error. No machine-wide station/bench file (`~/.testerkit/config.yaml` station setting removed) and no `.testerkit/local.yaml` bench facts — owner: a machine can hold multiple repos on different TesterKit versions, so names (station ids, roles) and schema are per project; only `machine_id` stays machine-wide. Committing is the team's choice (git-ignore `assets/` to avoid setup-induced demotion); TesterKit doesn't care. Same bench in two repos = two records, joined by serial in the cloud.
