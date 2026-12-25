---
id: Y40
date: 2026-11-17
title: "Driver location + asset D19"
---

**Driver location + asset D19.** `driver:` is optional on both: the catalog model gives the default driver class; a station role may override it (e.g. a user HAL class); a simple bench with no catalog entry writes `driver:` on the role only (owner: "fine for simplicity with no catalog"). Asset records carry no driver (Y38). Resolution order stays role → catalog default. **D19:** when a test states an interface hint and the bound driver can't be imported, it is a load error on real hardware (replaces today's warning → catalog → raw-VISA fallback); under mocks the binding is listed unchecked.
