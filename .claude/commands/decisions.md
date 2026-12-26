---
description: Go through the open questions for the owner, one at a time, and record each answer.
---

# Decisions

Go through the open issues labelled `needs-decision` with the owner.

## Prepare

1. Save them all with their comments in a temporary file outside the repository, because the output is too long to read at once:
   `gh issue list --label needs-decision --state open --limit 500 --json number,title,labels,body,comments`
   The question is in the issue or in its newest comments.
2. Put them in order. First comes the question that the most other work waits for: read "What it blocks" and look for issues that name this one. Between equals, the more severe one comes first.
3. Tell the owner how many issues wait, and show the first question in the same message.

## For each question

1. **Search the recorded decisions on `main`,** as `docs/_internal/decisions/README.md` says, also the old log for an area that it names as not carried over. If a decision settles the question, comment on the issue with its number and what it says, change the label as in step 5, tell the owner in one sentence and go to the next. A decision that only touches the question doesn't settle it.
2. **Check that the question still fits the code** on `main`. Correct what changed, and leave out what you can't confirm. If the issue has no options or no recommendation, work them out from the issue and the code.
3. **Show this one question,** in plain words:
   - what has to be decided, in one sentence, with the issue number
   - what happens now, and what the user notices
   - the options, each with an example
   - your recommendation and the reason
   - what waits for the answer

   The owner has not read the issue and doesn't remember the last question. Explain every word that only the issue explains, say what another issue is about instead of only giving its number, and never write "as above". Leave out file names, function names and other technical details unless the owner asks. An issue with several questions gets them one after the other.
4. **Wait for the answer.**
   - A clear yes to one option: go to step 5.
   - Something new: work it out with the owner, say the result in one or two sentences, and ask for a yes to that.
   - A question back, or an answer that could mean two things: answer or ask. It is not a yes.
   - Not now: change nothing and go to the next question.
5. **Record it,** only after the yes:
   - Write the decision on `main` in a commit of its own, as "Add one" in `docs/_internal/decisions/README.md` says. Work in the worktree that has `main` checked out (`git worktree list`). If another session has changes or a merge open there, wait. Don't push.
   - Comment on the issue with the number and the rule in full.
   - When all questions of the issue are answered, change the label:
     `gh issue edit <number> --add-label ready --remove-label needs-decision`
6. **Show the next question** only when all of step 5 is done. Say the number of the recorded decision first.

When the owner stops or no question is left, list the decisions recorded and say how many issues still wait.
