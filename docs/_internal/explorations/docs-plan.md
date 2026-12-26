# Docs plan: how the pages get written

Adopted by the owner on 2026-12-25, with one day to produce. It replaces the first plan, which is in git at `a9e40ed6`.

| What | Where |
|---|---|
| Which pages exist, and what each one covers | [docs-structure.md](docs-structure.md): the sidebar is section 2, the page contracts are section 4 |
| How a page is written | [style-guide.md](docs-redesign-drafts/style-guide.md) |
| Who writes what, how it is reviewed, how it stays true | this file |
| Why a feature exists | `docs/_internal/decisions/` on `main`, then `sequences-and-yaml.md` |

## Rules for every page

1. **The page describes the code on `main` today.** Something decided and not built is left out. The issue that builds it changes the page. A "Waits" line in a contract therefore holds a page only when the page is in the list "Held pages" below.
2. **Every statement is checked in the code before it is written,** and every command and example is run. Output is pasted from that run. A statement that can't be checked is left out and reported.
3. **The contract is the scope.** Write its sections, from its sources, and answer its question. If the contract is wrong about the code, the code wins: write what is true and report the contract.
4. **The reason comes from the record.** Where the contract says "no recorded reason", the page opens without one and the page goes on the list of reasons to ask the owner for. Never make one up.
5. **A fault in the product is reported, never worked around in the text.** The page states what happens today. The coordinator checks the fault and files the issue.
6. **Anything that touches security goes to the coordinator only,** not into a page, a sources file, a commit message or an issue.
7. **No SQL against TesterKit's data, no other tools named** outside the "TesterKit vs" pages, no counts in the text, no invented scenes.

## One page

The writer finishes a page completely before starting the next one.

1. **Read** the contract, the style guide, the sources the contract names, and the pages it needs.
2. **Read the code** the page describes. Write down each file.
3. **Run** the example in an empty scratch project whose `testerkit.yaml` sets `data_dir`. Never use the shared data folder. Clear it afterwards.
4. **Write** `docs/<topic>/<page>.md` at the address in the contract, and `docs/_internal/sources/<topic>/<page>.md` beside it (see "Sources file").
5. **Cut.** Read it once only to delete.
6. **Reading review by a fresh agent** that knows test engineering and no TesterKit. It gets the page and the style guide. It marks each word used before it is explained, each name in an example that isn't identified, each question left open, each rejected form of writing, each section name that isn't clear alone, and what can be cut. This comes first because it changes the most text.
7. **Fix.**
8. **Accuracy review by a fresh agent.** It gets the page, not the sources file. It finds each statement's proof in the code by itself, runs every command, opens every external link, and returns each error with the file and line that contradicts it. It checks what the page says and doesn't search for product faults; one it meets is noted in a line.
9. **Fix, then the same reviewer checks the fixes,** until it finds no error. It reads the sentences that changed and what they touch; the whole page when its structure changed. A sentence that is only removed needs no review.
10. **Commit** the page with its sources file. One page, one commit.

**Links and front matter.** Link to a page by its address in the structure with `.md`, also when it isn't written yet: the docs test accepts the addresses in `tests/docs_planned_pages.txt` and no others. Leave out front matter until the viewer reads it (Mechanics); the kind and the question stand in the contract.

If the third accuracy review still finds errors, stop that page, report it and go on.

## Bulk first, review after (owner, 2026-12-25)

This replaces the order in "One page" and "How a lane runs" where they differ. It cuts the use of the plan's allowance.

1. No lane leads. The coordinator starts each agent with one short brief that holds its contracts, the templates, the decisions and the known facts.
2. A writer takes a group of related pages, reads the code for them once, writes a fact sheet with the function that proves each behavior, runs one example project, and fills in the template of each page's kind. It proves each statement before writing it.
3. All pages of a topic are written before any review.
4. Then one reading review and one accuracy review cover the topic. The accuracy reviewer proves statements from the code, without the fact sheet. The coordinator reads every page and corrects small things directly; the writer gets the rest in one message.
5. The same accuracy reviewer checks the corrected sentences.
6. A topic is merged into the docs branch only after that.

Repeated pages (a file type, a screen, an integration) get their own template from one finished page. Reference content comes from the generator wherever the code holds it.

## One topic

When every page of a topic is finished, one fresh agent reads the topic from its landing to its end:

- each concept is explained in one place, with the same words everywhere else
- nothing is used before it is explained, in the order of the sidebar
- no two pages say the same thing, and no contract is missing something
- names, values and files in the examples agree between pages
- every link goes where it says, and guides stand under their concept

The writer fixes what it finds, one page at a time, and each page that changed a fact gets step 8 again. The coordinator then reads the topic, merges it and shows the owner.

## The whole

1. The coverage check in section 5 of the structure is run against the code again: every setting, fixture, marker, option, command, screen, route and tool has a home.
2. One reader follows the route of a new test engineer, from the Overview through the Quickstart and the lessons, in an empty folder.
3. `tests/docs_planned_pages.txt` is deleted, so every link must lead to a page. The docs tests run, then the full suite, once.
4. The owner says when it is merged. Merging to `main` publishes the pages.

**The merge (agreed 2026-12-25).** The commits per page are for writing and review, and `main` gets two commits instead:

1. the mechanics: sidebar, redirects, commit check, docs viewer
2. the pages: every new page, its sources file, and the removal of the old pages

Decision commits that this branch carries reach `main` first, each as its own commit, together with the branch `docs/changelog-0.7.3`. The Demo session merges `fix/vscode-stopped-step` and `feat/cli-reads` into local `main` (2026-12-25): every MCP read tool then has a command of the same name, and `testerkit_diagnose` is `testerkit_history`. Pages on commands and MCP tools follow that version. The squash happens when no lane is writing; a lane that continues afterwards starts from the new `main`. The branch `docs/topics` stays on GitHub with the history of each page. This is an exception for this work, and other branches still merge without a squash.

## Lanes

A lane is one writer in its own worktree and branch, which starts its own reviewers. Lanes never edit each other's files. A link to a page of another lane uses the address in the contract.

| Lane | Topics, in order | Pages |
|---|---|---|
| Pattern (coordinator) | Overview, then Profiles and phases | 9 |
| 1. Test design | Tests, Limits, Sequences | 51 |
| 2. Hardware | Configuration, Stations and instruments, Fixtures, Parts | 44 |
| 3. Operation | Runs, Operator UI, Deployment | 44 |
| 4. Results | Data, Analysis, AI agents, Integrations | 58 |
| 5. Reference | the mechanics below, by a Sonnet agent; then Reference | 40 |
| Last | the rest of Get started, whose lessons link to everything | 15 |

### How a lane runs

A lane works on one topic at a time. Each topic has one **lead** in the lane's worktree. The lead writes no pages. It keeps the order, starts the agents, and commits.

1. For each concept the lead starts a **writer** (steps 1 to 5 of "One page"), which also writes the guides under it, one page after the other, until its context reaches about 200,000 tokens. Each page then gets a fresh **reading reviewer** and a fresh **accuracy reviewer**. Only one of these agents works at a time in a lane, and no writer reads ahead. Findings go back to the same writer. One page is finished and committed before the next one starts.
2. Every agent gets the paths of this plan, the style guide and the structure, the address of its page, and the worktree. It reads its instructions there. The lead doesn't rewrite them.
3. The lead reads each page itself before committing. A review that says "no findings" without saying what was checked is done again.
4. Finished pages of the topic are the pattern for the next ones: a writer reads the two before its own.
5. Nobody edits the published pages in the old folders, `tests/` or `src/`. The old pages are removed and redirected once, at the end.
6. The lead commits only the page and its sources file, and never pushes. The coordinator pushes and merges.
7. Product faults, missing reasons, contract errors and doubts go into the lane's report file outside the repository. Its path is in the lead's instructions.
8. When the topic review is done, the lead reports and stops. The coordinator starts the next topic with a fresh lead.

**Inside a topic:** concept pages, then guides, then the landing.

**The order when time runs out.** The day must end with whole topics, never with half of every topic. Pages that repeat a published page in a new place come last: most of Reference, then the screens. A topic that isn't finished keeps its published pages until it is.

**Load on the PC.** Lanes run single examples. Nobody runs the full suite except the coordinator, once per merge to the docs branch at most. No operation runs longer than five minutes.

**Use of the plan's allowance.** At most six agents run at once, leads included, so three lanes at a time (owner, 2026-12-25). The order is: the topics already started, then Limits, Sequences, Stations and instruments, Fixtures, Parts, Analysis, and the rest.

**Models.** Writers and reviewers: Opus. The mechanics in lane 5: Sonnet, reviewed by Opus.

## Mechanics

- The viewer inside TesterKit and `testerkit docs` read the topic folders. Today both know five fixed folders.
- The package contains the topic folders.
- The reference generator writes to the new addresses.
- Every old address leads to its new page (section 6 of the structure has the list).
- The website shows the headings and guides under a concept. That is a change in its own repository.
- The writer and review agents in `.claude/agents/` get this procedure and the settled words. Until then, lanes don't use them: they still say DUT and the old folders.

## Keeping it true

**The rule:** a change to what TesterKit does is finished when its page says so. The same pull request changes both.

**Sources file.** Each page has `docs/_internal/sources/<topic>/<page>.md`:

```text
# limits/tolerances
Checked: <commit on main>
Code:
- src/testerkit/models/test_config.py
- src/testerkit/execution/limits.py
Decisions: Y12, Y230
Claims:
- "a tolerance needs a nominal": src/testerkit/models/test_config.py, <function>
Runs:
- <command>: <what it showed>
```

Claims name a function, not a line number, because lines move.

**Commit check (agreed 2026-12-25).** On commit, a script takes the changed code files and lists the pages whose sources name them. The commit goes through when those pages changed too, or when its message has a line `Docs: unchanged, <reason>` that names them. A code file that no page names is listed as a gap.

**Issues.** An issue that changes behavior names its pages, found with the same script. The agent that fixes it follows "One page" from step 2 for each of them, reviews included. The pull request says which pages changed.

**New names.** A new setting, fixture, marker, option, command, screen, route or tool needs a page before it is merged.

## Held pages

| Page | Until |
|---|---|
| Network access `deployment/network-access` | the owner decides |
| TesterKit server `integrations/server` | the server is released |
| Reference units `analysis/reference-units` | its design is agreed |

Quickstart and Station PC name only the systems on which we have run the examples.

## Progress

The coordinator updates this table when a topic is merged into the docs branch.

| Topic | Pages | Written | Reviewed | Shown to the owner |
|---|---|---|---|---|
| Overview | 1 | 1 | reading 1, accuracy 4 | 2026-12-25 |
| Get started, the rest | 12 | 12 | reading and a newcomer walk-through, as a group |  |
| Tests | 20 | 20 | reading and accuracy, as a group | 2026-12-25 |
| Limits | 16 | 16 | reading and accuracy, as a group | 2026-12-25 |
| Sequences | 15 | 15 | reading and accuracy, as a group | 2026-12-25 |
| Parts | 6 | 6 | reading and accuracy, as a group |  |
| Stations and instruments | 22 | 22 | reading and accuracy, as a group | 2026-12-25 |
| Fixtures | 8 | 8 | reading and accuracy, as a group |  |
| Profiles and phases | 8 | 8 | per page, then as a topic | 2026-12-25 |
| Runs | 14 | 14 | reading and accuracy, as a group | 2026-12-25 |
| Operator UI | 22 | 22 | reading and accuracy, as a group |  |
| Deployment | 8 | 7 | the seven: reading and accuracy; Network access on hold |  |
| Data | 19 | 19 | reading and accuracy, as a group | 2026-12-25 |
| Analysis | 21 | 17 | the seventeen: reading and accuracy; three being written, one on hold |  |
| AI agents | 8 | 8 | reading and accuracy, as a group | 2026-12-25 |
| Integrations | 10 | 9 | the nine: reading and accuracy; the server page on hold |  |
| Configuration | 8 | 8 | per page, the last four as a group | 2026-12-25 |
| Reference | 40 | | | |

## Questions carried from the first plan

Three questions already in [docs-morning.md](docs-morning.md) also hold pages here, so they are not repeated: number 1 (phases in the factory template: Phases, Choose your starting point), number 2 (phase on the launch form: Phases, Launch a test) and number 4 (the part shape: every page marked "part shape").

1. If a test path names every test of a sequence, do its prompt steps still run? If not, that run cannot start as production. (Open in phases-design.md; would change Y219.)
2. How does a part file state an uneven window (min, typ, max), and is a typical value ever a limit? (Issues 80, 81, 83.)
3. What does a guardband mean on a one-sided limit? Today it is silently ignored when no comparator is given. (Issue 3; log silent.)
4. Should a misspelled reading name under `limits:` be an error at load? Today a looser limit can apply silently. (Issue 49; log silent.)
5. Should a limit written inside `verify(…)` keep beating the sequence and profile with no notice? (Issue 50; log silent.)
6. Is a data folder on a network drive supported? (Log silent; locks cover one PC.)
7. Do the seven pages under "Section not settled" get their own section, "Deploy and maintain", or go into Run and operate and Connect other tools? The reviews disagree.
8. Do you approve these changes to the map: rename "Interactive sessions" to "Use the bench from Python", "Logs and external storage" to "Send results to other systems", and "Choose your starting point" to "Organise a project"; split Sweeps, Learn 7 and Learn 8?
9. Which operating systems may the docs promise? The automated tests run on Linux only.
10. Do you adopt the style guide, with one added rule: after the first example, state the rule that lets the reader predict a case not shown, with its reason?
