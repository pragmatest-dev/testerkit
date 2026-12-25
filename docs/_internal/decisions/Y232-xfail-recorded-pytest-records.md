---
id: Y232
date: 2026-12-22
title: "`xfail` is recorded as pytest records it"
---

**`xfail` is recorded as pytest records it.** An expected failure is a passed step with "expected failure: <reason>" in its message, and there is no new field to filter on. A strict `xfail` that passes is failed, a non-strict one that passes is passed, `xfail(run=False)` is skipped. A measurement that missed its limit stays failed on its own row. Owner: "Xfail is a software concept really and I'm not sure why you'd set up hardware test like this"; no hardware test framework that was looked at has it. The docs advise against it. Built: `1658a85e`, in `main`.
