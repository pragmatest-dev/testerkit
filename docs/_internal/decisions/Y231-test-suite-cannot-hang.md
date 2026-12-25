---
id: Y231
date: 2026-12-22
title: "The test suite cannot hang"
---

**The test suite cannot hang.** Owner: "Hangs shouldn't really happen": a hang is a fault to find, never something to wait out. Every test runs with `CI` set, so an unanswered question fails at once; a static check that a test opting out supplies an answer or a timeout; a 2-minute limit per test. Built: `01c9dea6`, in `main` since `87c5dabd`.
