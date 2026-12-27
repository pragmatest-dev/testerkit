---
name: work-an-issue
description: The procedure for every issue in this repository, from picking a ready issue to handing over the finished change. Use it to work on an issue, to ask the owner a question, to file a fault you found, or when you find a security problem.
---

# Work an issue

## From the issue to the merge

1. **Take an issue** with the label `ready`. Mark it:
   `gh issue edit <number> --add-label in-progress --remove-label ready`
   An issue is ready only when nothing a user can see is left to choose: the names of commands, options and settings, the texts on screens, and whether something is refused, warned about or accepted. If something is, go to "When you have a question".
2. **Read the decisions of its area on `main`:** `git show main:docs/_internal/decisions/<area>.md`. The `README.md` there says where to look for an area that has no file yet. Cite the numbers you follow in the commit message.
3. **Check that the fault still exists** on the newest `main`, with the steps in the issue. If it is gone, say so in the issue with the commit you checked, close it and take another.
4. **Make your own worktree and branch** from `main`:
   `git worktree add .claude/worktrees/<name> -b <branch> main`
5. **Make the change.** Before you make up a name, read `docs/_internal/naming.md`; if no rule there fits, it is a question for the owner. Put code, tests, docs, examples and changelog in one commit, until every line under "Done when" is true. Name the issue in the commit message. For a part that stays as it is, add the line from "What a Commit Needs" in `CONTRIBUTING.md`.
6. **Commit.** The commit hook runs the tests of what you changed. Leave the full suite to the merge into `main`.
7. **Hand the branch over for review.** Name the commit, what you checked and what is still open. Fix what the review finds in a new commit.
8. **Merge into `main` and push `main`** only after the owner said yes to this merge. A yes to an earlier merge doesn't count.
9. **Finish the issue** when the change is on `main`: take the "Not built yet" note out of the decision, remove `in-progress` and close the issue.

## When you have a question

1. Search the recorded decisions. If one settles it, follow it and don't ask.
2. Otherwise never guess, and don't ask in the chat. Write the question in the form of `.github/ISSUE_TEMPLATE/decision.md`: what happens now, the options with an example each, a recommendation, what it blocks.
3. If the question stops your issue, add it there as a comment and mark the issue:
   `gh issue edit <number> --add-label needs-decision --remove-label in-progress`
   If it doesn't, file it as a new issue with the label `needs-decision`.
4. Take other work. The owner answers with `/decisions`, and the issue is `ready` again.

## When you find a new fault

1. Search all issues, the closed ones too: `gh issue list --state all --search "<words>"`
2. Confirm the fault in the code and by running it.
3. File it in the form of `.github/ISSUE_TEMPLATE/bug_report.md`, with a severity and an area label. Add `ready` if nothing a user can see is left to choose (step 1 above), otherwise `needs-decision` with the question.

## When you find a security problem

Tell the owner directly. Until a release has the fix, write nothing about it in an issue, a page, a commit message or a pushed branch.

## When a mistake got through

Fix it, and add the check that would have found it in the same commit.
