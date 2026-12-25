---
id: Y210
date: 2026-12-04
title: "`step_target` is the step's code module: one value per step, the same on its vector rows (amends Y154's…"
---

**`step_target` is the step's code module: one value per step, the same on its vector rows (amends Y154's "each variant's id stays on its vector row").** Like TestStand's step code module, it says what the step runs (a test's node id / `test:` value, a called sequence's id, a prompt) — fixed per step, so every vector row repeats the step row's variant-less value like every other step column (`step_name`, `step_path`, `step_type` …). No pytest `[variant]` brackets on any row, in any mode: the bracket is a pytest artifact that duplicates the vector's own `inputs` and that results-client (API) runs can never carry; a vector is identified by `vector_index` + its inputs everywhere. Reverts the vector-row part of commit 41eef656 (B2-6). Owner ruled B (2026-12-04).
