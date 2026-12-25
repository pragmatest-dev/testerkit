---
id: Y44
date: 2026-11-17
title: "Asset model D7: calibration gate"
---

**Asset model D7: calibration gate.** `phases: {<phase>: {calibration: warn | required}}` in `testerkit.yaml`, default `warn`. `required` covers every non-mocked station role (shared multi-site roles included), all connected before step 1; stops on no record, past due date, or an instrument-reported cal date conflicting with the record; error lists the roles. Profiles can't loosen it; no CLI override. Workaround = a committed policy change (visible in git, recorded via the run's commit) or a local edit, which dirties git and demotes the run to `development` (existing rule) — never silent production data.
