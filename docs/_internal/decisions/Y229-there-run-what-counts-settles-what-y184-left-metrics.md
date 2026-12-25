---
id: Y229
date: 2026-12-22
title: "When there is a run, and what it counts in (settles what Y184 left to the metrics redesign)"
---

**When there is a run, and what it counts in (settles what Y184 left to the metrics redesign).** (1) Once the first step or fixture starts there is always a run, however it ends. A prompt step in the sequence is a step. TesterKit's own checks and launch questions (serial, required inputs) come before the run; stopped there, there is no run, and Runs shows a start that did not happen, with the reason. (2) A run counts only in the metrics it has something to say about. Yield and failure rates: only runs that reached a verdict (it passed, or something about the unit failed); an error or a stop never erases a failure. Cpk, histograms, trends: every judged reading, also from a run stopped later. Errors and lost time: every run. Units with no verdict are shown beside yield, never dropped silently. Owner adopted ("Yes"). Not built; the counting part belongs to the metrics item in ROADMAP.
