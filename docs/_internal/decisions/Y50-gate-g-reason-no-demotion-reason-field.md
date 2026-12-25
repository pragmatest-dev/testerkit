---
id: Y50
date: 2026-11-18
title: "Gate G-REASON: no demotion-reason field"
---

**Gate G-REASON: no demotion-reason field.** The reason a run was demoted to `development` is derivable from existing columns — `git_commit` ending `-dirty` (`execution/_git.py:60-77`) and `instruments[].mocked` (`data/schemas.py:110`) — so nothing new is recorded (P2). Replaces "the run records the demotion reason" in Y18 C6. Sources stay only where trust depends on them (identity, calibration); no per-value source fields (owner: "a source for everything … feels explosive").
