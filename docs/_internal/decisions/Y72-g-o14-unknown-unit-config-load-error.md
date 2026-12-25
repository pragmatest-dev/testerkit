---
id: Y72
date: 2026-11-20
title: "G-O14: unknown unit in config = load error"
---

**G-O14: unknown unit in config = load error** naming the file, field and fix ("did you mean" nearest standard unit; or add it to `units:` in `testerkit.yaml`, Y25). Checked before the run starts, never mid-run. Units passed from test code (`verify(..., unit=)`) belong to the deferred test-code pass (Y49).
