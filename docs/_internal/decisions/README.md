# Decisions

What the owner decided and why, by category. Only decisions that hold today are here. Read the
categories your work touches before you propose, build or review, and cite the numbers.

**The categories are the issue labels too,** as `area: <name>`, and a file has the same name as its
label: `sequences`, `limits`, `profiles`, `phases`, `prompts`, `instruments`, `execution`, `data`,
`reports`, `ui`, `cli`, `api`, `vscode`, `docs`. A category gets its file with its first decision.

Not carried over from the old log yet: `data`, `reports`, `ui`, `cli`, `api`, `vscode` and `docs`. Until they
are, search the old log for those.

**Read them on `main`.** Every worktree on this PC sees it at once:
`git show main:docs/_internal/decisions/limits.md`

**Names have a page of their own,** [naming.md](../naming.md): the rule for each kind of name and the words
to use. A decision that settles a name or a word changes that page too.

**Add one** only after the owner said yes:

- On `main`, in a commit of its own, never on a feature branch.
- The next free number (`git grep -ohE "\bY[0-9]{3}\b" main -- docs/_internal | sort -u | tail -1`), the
  rule, then the reason in a sentence. No discussion.
- If it replaces an older one, take the old one out and say so: `Replaces Y23.`
- Not built yet? Name the issue that builds it, and take that note out when it is done.

[The old log](../explorations/sequences-and-yaml.md) has every decision up to Y258 with the original
wording, also the replaced ones.
