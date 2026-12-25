---
id: Y32
date: 2026-11-16
title: "Prompting"
---

**Prompting** (Fable `fable-part-identity.md` §9). Identity values resolve once at session start: flag → env → prompt, through one prompt path (`prompts.ask`; terminal or UI dialog). Prompt only when required: development never prompts (missing value = error listing choices); other phases prompt serial always, part number only when several parts, revision only when that part number has several revision files; anything listed in `required_inputs` is always required (the config switch, owner: "prompt when required? Or put it behind a config"). Order: operator, part number, revision, lot, other `required_inputs`, serial last. Headless: flag/env or an error naming both; auto-confirm never supplies an identity value. Multi-site: one serial prompt per site. Fixes: bare-`input()` serial prompt, `required_inputs` resolving before the UI bridge and in development, auto-confirm taking the first choice, operator never recorded from a prompt.
