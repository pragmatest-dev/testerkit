---
id: Y14
date: 2026-11-15
title: "A1 settled"
---

**A1 settled:** a sequence is a YAML file `sequences/<id>.yaml` of step instances (`id` + `test:`/`sequence:` + marker-equivalent fields), run with `pytest --sequence <id>`; not a pytest module, not generated at run time. **Gated on one prototype** that must show: (1) two instances of one test record as two steps (distinct `step_id`, not a retry); (2) `params` overriding a test argument that has a default, via a supported pytest route; (3) a step referencing a test in an installed package. If the prototype fails, re-plan before building on A1.
