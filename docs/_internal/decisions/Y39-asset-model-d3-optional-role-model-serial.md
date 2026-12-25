---
id: Y39
date: 2026-11-17
title: "Asset model D3: optional role `model:` and `serial:`"
---

**Asset model D3: optional role `model:` and `serial:`.** `model:` (today's `catalog_ref`, a catalog id) states which kind of instrument belongs in the role — written on the station design (the `base:` file) since every bench of that design expects it. `serial:` pins one exact unit — written on the bench file (bench-specific), used only where the address can't identify the unit (USB/moving addresses) or one unit is required. Machine-local `.testerkit/local.yaml` overrides addresses only (Y9/Y33), never `model:`/`serial:`.
