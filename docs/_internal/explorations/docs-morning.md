# For the owner's morning review

Started 2026-12-23. New bugs go in the issue list in [docs-redesign.md](docs-redesign.md) with a number; this page holds what needs an answer or a look.

## Start here

[parallel-plan.md](parallel-plan.md): how to work in parallel and combine branches with one full test run per batch. It needs one yes: run the full suite only for a merge into `main`.

## Questions

To be asked one at a time, in this order.

1. **Factory template and phases.** Y218 (8) keeps the factory tier's `phases:` block to production only. The adopted phases design refuses a phase nobody declared, and the template also writes a `validation` profile, so the phases branch now declares `validation` and `characterization` in the template. Keep that, or stop writing the `validation` profile and stay with production only?
2. **Launch form.** Y218 (37) says it has no test-phase control. The phases design asks for rehearse and `development` there. Which holds?
3. **A run killed in its first second** still leaves no record (issue 42). Saving after the run starts and after each step starts would fix it; the cost is not measured.
4. **Part specs.** Confirm one sentence from 2026-11-16: a part characteristic is written like a limit, `nominal` with `tolerance_pct` or `tolerance_abs`.
5. **An attempt that both failed and errored:** does `when: failed` retry it? As built, no.

**From the docs plan** ([docs-plan.md](docs-plan.md), "Questions for the owner"), after the five above: prompt steps when a test path names every test; uneven windows and typical values; guardband on a one-sided limit; a misspelled name under `limits:`; a limit inside `verify()` that wins silently; a data folder on a network drive; a "Deploy and maintain" section; three renames and three splits; which operating systems we promise; the style guide.

## Double check of the issue list

Owner, 2026-12-23: "We will run the list against a double check agent once your pass is done". A fresh agent, which found and fixed none of them, takes every issue: rerun it on current `main` and the fix branches; decided already (cite the row, else search the sessions); duplicate or same cause; and, where marked fixed, is it. Not run yet.

## Bugs that can pass a bad unit

Issues 80, 83 to 92 in the list. Most go against a decision that is already recorded (Y22, Y23, Y34, Y168, Y206), so they need building, not deciding.
