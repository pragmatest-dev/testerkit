# For the owner's morning review

Started 2026-12-23. New bugs go in the issue list in [docs-redesign.md](docs-redesign.md) with a number; this page holds what needs an answer or a look.

## Start here

[parallel-plan.md](parallel-plan.md): how to work in parallel and combine branches with one full test run per batch. It needs one yes: run the full suite only for a merge into `main`.

## Questions

To be asked one at a time, in this order.

1. **Equipment left on (issues 122 to 125).** Closing the terminal, or stopping `testerkit serve` during a run it started, skips cleanup and leaves outputs on. Suggested: a closed terminal does what Ctrl-C does; `testerkit serve` says a run is going and doesn't stop until that run has cleaned up. No ruling found.
2. **Factory template and phases.** Y218 (8) keeps the factory tier's `phases:` block to production only. The adopted phases design refuses a phase nobody declared, and the template also writes a `validation` profile, so the phases branch now declares `validation` and `characterization` in the template. Keep that, or stop writing the `validation` profile and stay with production only?
3. **Launch form.** Y218 (37) says it has no test-phase control. The phases design asks for rehearse and `development` there. Which holds?
4. **A run killed in its first second** still leaves no record (issue 42). Saving after the run starts and after each step starts would fix it; the cost is not measured.
5. **Part specs.** Confirm one sentence from 2026-11-16: a part characteristic is written like a limit, `nominal` with `tolerance_pct` or `tolerance_abs`.
6. **A mocked instrument the run doesn't use:** does it stop a production run? The design says "a mock of any kind"; Y218 (6) judges calibration only on the instruments used. The build lets it start.
7. **`measurements_linked_to_spec` fails the step, `verify_limit_configured` errors it.** Both are mistakes in the test, and a failed step counts against yield. Same outcome for both?
8. **An attempt that both failed and errored:** does `when: failed` retry it? As built, no.

**From the docs plan** ([docs-plan.md](docs-plan.md), "Questions for the owner"), after the eight above: prompt steps when a test path names every test; uneven windows and typical values; guardband on a one-sided limit; a misspelled name under `limits:`; a limit inside `verify()` that wins silently; a data folder on a network drive; a "Deploy and maintain" section; three renames and three splits; which operating systems we promise; the style guide.

**Words:** "reading" or "measurement" in the pages (suggested: measurement, as the screens and commands say). The full table of clashes is under "Words that clash" in [docs-redesign.md](docs-redesign.md).

## Double check of the issue list

Owner, 2026-12-23: "We will run the list against a double check agent once your pass is done". A fresh agent, which found and fixed none of them, takes every issue: rerun it on current `main` and the fix branches; decided already (cite the row, else search the sessions); duplicate or same cause; and, where marked fixed, is it. Not run yet.

## Bugs that can pass a bad unit

Issues 80, 83 to 92 and 126 in the list. Most go against a decision that is already recorded (Y22, Y23, Y34, Y168, Y206), so they need building, not deciding.
