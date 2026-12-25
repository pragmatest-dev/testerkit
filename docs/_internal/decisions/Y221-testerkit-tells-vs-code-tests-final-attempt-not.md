---
id: Y221
date: 2026-12-22
title: "TesterKit tells VS Code a test's final attempt, not its first (built into TesterKit)"
---

**TesterKit tells VS Code a test's final attempt, not its first (built into TesterKit).** VS Code's Python extension reports the first result it sees for each test, so a step that fails and then passes on retry shows as an error there, while pytest and the run record it as passed. When that extension runs the tests, the TesterKit pytest plugin holds a failed attempt's message until pytest decides about a retry: retried, the message is dropped; not retried, it goes out as before. It applies to every retried test, in a sequence or not. The extension has no supported way to do this, so two of its functions are replaced while the tests run: when they are not there, nothing is changed. A test runs against a real copy of the extension's plugin (MIT). Unchanged: VS Code does not show that a retry happened, and it still shows a pass whose teardown failed as a pass. Alternatives: only asking for a fix upstream; doing both. Merged to local `main` (4a0bd30e). Owner ruled A (2026-12-22).
