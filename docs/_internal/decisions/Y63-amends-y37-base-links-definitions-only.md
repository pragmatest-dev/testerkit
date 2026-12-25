---
id: Y63
date: 2026-11-19
title: "Amends Y37: `base:` links definitions only"
---

**Amends Y37: `base:` links definitions only.** A variant design (e.g. adds an HV supply) is a definition with `base:` (`stations/bench_hv.yaml` `base: bench`), same as parts and instruments. A physical copy of the same design is an asset record (`station: bench`, Y59/Y62), never a `base:` file — so `base:` has one meaning everywhere and a copy cannot add/remove roles or drift from its design.
