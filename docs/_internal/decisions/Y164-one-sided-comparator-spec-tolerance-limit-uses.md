---
id: Y164
date: 2026-11-30
title: "A one-sided comparator on a spec/tolerance limit uses the matching edge of the window (extends Y24)"
---

**A one-sided comparator on a spec/tolerance limit uses the matching edge of the window (extends Y24).** Top edge for LE/LT, bottom edge for GE/GT (e.g. `{characteristic: vout, comparator: LE}` with vout 3.3 V ±2 % → `vout ≤ 3.366`); a spec that already has the one bound uses it. Decision 16.
