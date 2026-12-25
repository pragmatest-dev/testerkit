---
id: Y258
date: 2026-12-24
title: "`testerkit serve` hosts the project's own pages"
---

**`testerkit serve` hosts the project's own pages.** Owner: "allow hosting NiceGUI or html for users extensions". (1) A NiceGUI page in the project's `ui/` folder, `ui/<name>.py`, is served beside the built-in pages, on the same address; names starting with `_` are skipped. (2) A page that does not load is named in the server's output with its error and left out; the other pages and the server still start. (3) `create_layout` is public, so a user's page has the same layout as the built-in ones; changing it after a release can break users' pages. (4) The `testerkit-interactive` skill teaches an agent to build a live bench panel this way. Not covered: plain HTML pages, and a panel that keeps reading with no browser connected (demo issue 71). Owner approved with the merge (2026-12-24).
