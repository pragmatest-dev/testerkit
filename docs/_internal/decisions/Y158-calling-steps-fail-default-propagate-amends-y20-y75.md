---
id: Y158
date: 2026-11-30
title: "A calling step's `on_fail` default is `propagate` (amends Y20, Y75, Y111)"
---

**A calling step's `on_fail` default is `propagate` (amends Y20, Y75, Y111).** (1) A CALLING step's `on_fail` default is named `propagate`: a stop inside the call passes up to the caller; `continue` contains it (call ends, caller carries on); `stop` stops the run if the call fails for any reason. Unset = written default; this replaces, for calling steps only, Y75 (5)'s "default `on_fail: continue` (one default for every step type)". The callee step's own `on_fail` decides whether it stops; the calling step decides how far the stop reaches; Y111 precedence unchanged. (2) A contained stop ends the whole call incl. its remaining sweep passes (recorded not-started with the reason, Y149). Decision 10.
