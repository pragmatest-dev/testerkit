---
id: Y142
date: 2026-11-24
title: "Step `description:` is shown only on config/code pages (narrows Y110)"
---

**Step `description:` is shown only on config/code pages (narrows Y110).** Owner: "This is part of the code and/or config so... we have full history." `description:` appears where config and code are viewed (sequence/config pages, which carry git history), read from the file as of the version being viewed. Results pages, reports and exports show only `step_name` — never a description, so nothing shows text untrue for that run. To see what a step was meant to do at run time: the run's `git_commit` → the sequence file at that commit. No column; Y110 otherwise unchanged (optional, free text, never referenced). Plan card L3a-8: show `description:` on sequence/config pages only; nothing in run data or results pages.
