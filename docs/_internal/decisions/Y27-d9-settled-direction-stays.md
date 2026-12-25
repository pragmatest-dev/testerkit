---
id: Y27
date: 2026-11-16
title: "D9 settled: `direction` stays"
---

**D9 settled: `direction` stays** on parts and instruments, each from its own file's perspective (owner: "literally the same concept"); `applied: true` proposal withdrawn; matching inverts (DUT input ↔ instrument output, DUT output ↔ instrument input). **Electrical rule (owner):** per net at most one active driver (output) at a time; any number of receivers (inputs); two drivers on one net only through a declared mux/switch. New load check: build nets from part pins (`Pin.net`) + fixture connections; two outputs on a net with no declared switch = error naming both. Apply vs measure comes from step usage: characteristic used as a limit → needs a receiver on its net; used as a setpoint → exactly one driver; both → both (source + readback). Switching declared where it physically lives (station switch matrix, fixture relays) — designed with D11. Setpoint-from-characteristic reference in `params` is a new use, to be shown before settling.
