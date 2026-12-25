# Decisions

What the owner decided, one file per decision. The docs say what TesterKit does; a decision
says why. Read the decisions about your topic before you propose, build or review anything.

**Find one.** The file names are the index. `main` always has the newest decisions, and every
worktree on this PC can read it without a merge:

```bash
git ls-tree --name-only main docs/_internal/decisions/       # the list
git grep -il "retry" main -- docs/_internal/decisions        # by word
git show main:docs/_internal/decisions/<file>                # one decision
```

A later decision wins over an earlier one. Check that nothing newer changes the one you found.

**Add one.** Only after the owner has said yes.

1. Take the next free number on `main`. Name the file `Y<number>-<short-title>.md`.
2. Copy the header of any file here: `id`, `date`, `title`.
3. Write the rule first, then the reason in a sentence or two. Leave the discussion out.
4. If it changes an older decision, say which one, and add a line at the top of the old file:
   `Replaced by Y300.` or `Changed by Y300: <what>.` Leave the rest of the old text alone.
5. Commit it on its own, before the code that builds it.

**Cite one** by its number: `Y257`. Decisions Y218.1 to Y218.202 were numbered points of one
decision; older text and code cite them as "Y218 (179)", which is `Y218.179`.

`tests/test_decisions.py` checks the folder.
