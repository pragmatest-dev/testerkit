# Docs style guide

Status: proposed 2026-12-21; "Explaining an idea" added 2026-12-25 from the owner's corrections to Phases. Worked examples: Phases and Policies for an idea, Retries for a task. Both wait for the owner's approval.

The reader is a test engineer with a unit on the bench and a deadline. They know hardware well and read Python, but may never have written a pytest fixture.

## Clarity

1. **One page answers one question.** Write the question down first. Cut what doesn't answer it.
2. **Every page gives the why on its first screen,** right after what the thing is: what goes wrong at the bench without it. Not scattered further down. Then say when not to use it. (Owner, 2026-12-25)
3. **Every section starts with a reason,** one to three sentences on why a test engineer would want this. Then the example.
4. **Say what happens, then the setting that causes it.** Leave out how the code does it.
5. **Show the failure too.** A reader usually arrives because something failed.
6. **Explain a TesterKit word in a few plain words** the first time it appears, then link it. A link alone is not an explanation.
7. **Put surprises in one list at the end,** each starting with the rule in bold.
8. **Aim for about 400 to 550 words plus code.** Split a page that needs many more. Full field lists belong in Reference.

## Explaining an idea

1. **Example at once.** An abstract word gets a concrete case beside it: a phase, such as validation or production; an action, such as turning on a supply.
2. **Order: what it is, what it looks like at the bench, why it exists, how it relates to its neighbours.**
3. **One idea per page.** When a second one needs more than a few sentences, give it its own page.
4. **Give the recorded reason.** Look in `docs/_internal/decisions/`, the old log and the discussions for why we built it, and state that. If there is no recorded reason, ask the owner. Never make one up. (Owner, 2026-12-25)
5. **Keep commands, output and settings tables** on the how-to and reference pages.
6. **Examples look like examples.** Write "when you're characterizing boards you might not require limits", never "characterization turns limits off". Only a name built into TesterKit is stated as a fact.
7. **Say an exception once, in its own sentence.** Not "these are on, except where they are off".
8. **Don't count things in the text.** "These five" goes stale when a sixth arrives. A number that is part of an example is fine.
9. **Define a thing by what it is,** not by an effect it has or a figure of speech. "The stage of testing the product is in", never "what the results count as". Then use that same definition on every page.
10. **Read the page once as somebody who knows none of our words.** Mark each place where they would ask "what's that?".

### What we take from other docs

Read 2026-12-25 for how they explain, not how they look. Copy the technique, never the text.

1. **Define in one sentence, then say how it relates.** TofuPilot: "A unit is one physical unit under test, identified by a serial number. Each unit belongs to one part, one revision…"
2. **When things nest, draw them early, with an example in every box.** TofuPilot's data model page opens with a tree: "Phase (e.g. Measure Voltage)".
3. **Show the result before the setting that makes it.** TofuPilot's measurements page opens with a finished results table.
4. **Give items of one kind the same shape:** what it is, an example, what TesterKit does.
5. **Or start from a problem the reader has met, then name the idea.** React describes a form that has to remember its input, and only then says "this is called state".
6. **Show the obvious approach failing** before the one that works (React).
7. **Answer the objection the reader is already making.** Tailwind heads a section "Why not just use inline styles?"
8. **Compare with something they know, and say where the comparison ends.** Pydantic: models are like dataclasses, with differences that matter.
9. **If a word means something else elsewhere, say so at once.** Pydantic explains its own use of "validation". Do it without naming the other tool: "a phase is a stage of testing, not a step of a test".
10. **State the default first, then how to change it, then what the change costs** (Django).
11. **Say when the reader doesn't need it** (Kubernetes, on namespaces).

What we don't take: TofuPilot's pages often say what a setting does without saying why you'd want it, and list limits nobody asked about.

### How a section opens

The kind of page decides (Owner, 2026-12-25):

- **A page that progresses** (Simple to advanced, Learn): start from what the reader already has, show what it lacks, then the new thing that replaces it. Each section builds on the one before.
- **A page that stands alone** (a concept page, reference): start with the thing itself and what it does. Don't assume the reader saw another page first.

### Names in an example

Say what every name in the code is, where it's defined and who provides it, the first time it appears: `dmm` is a pytest fixture defined in `conftest.py`; `verify` is a fixture from TesterKit. When it's a pytest idea, explain it in one sentence and link to the pytest page on it. Open the file before writing the sentence. (Owner, 2026-12-25: "psu and dmm are fixtures that return your own drivers" was rejected as vague and inaccurate.)

### Forms to avoid

The owner rejected these on 2026-12-25 because they undermine credibility. Most are listed in [Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing).

1. **Invented scenes:** "Somebody fixes one and forgets the other", "A customer returns a board and you can't say…". We don't know what people do. State what the product does and the technical consequence.
2. **Claims about people:** "somebody will forget", "the person who decides limits doesn't write Python".
3. **Not X, but Y:** "It isn't a miss, it's an answer." Say what it is.
4. **Sets of three** for rhythm. List what there is.
5. **Short closing lines that sum up:** "Same tests, different choices."
6. **Paired contrasts for effect:** "knows how… knows when".
7. **Puffery and stock words:** crucial, seamless, powerful, robust, "that's why", "the result?".
8. **"serves as", "acts as", "ensures":** use "is", or say what happens.

An example that says "for example" and shows values, code or output is fine. A story is not.

## Tone

1. **Talk to the reader as "you".** Use "we" only in Learn.
2. **State facts flatly.** Drop "typically", "should be able to", "simple" and "powerful".
3. **Give the reason when a rule looks odd.** "`measure` never triggers a retry on its value, because it records a reading without judging it."
4. **Don't sell, and don't compare** with other tools. The only exception is a page titled "TesterKit vs <tool>". (Owner, 2026-12-25)
5. **Don't teach the reader's own job.** They know what a limit is. Still say what you mean by a word people use differently, such as "stage" or "phase".

## Words

| Use | Not | Because |
|---|---|---|
| UUT | DUT | The data and the command line say UUT |
| vector | point, sweep point | One set of conditions a sweep produces |
| sweep | vector | The loop you write, not what it produces |
| passed, failed, errored, done | OK, NG, good | They are the recorded outcomes |
| policy | requirement, rule | One thing a phase asks of a run; a phase has policies (owner, 2026-12-25) |
| the name in the code | a friendlier synonym | The reader has to type it |

## pytest

1. **Explain a pytest idea in a sentence or two,** then link the exact section of pytest's documentation. Open the link and check it. (Owner, 2026-12-23)
2. **Where TesterKit differs from pytest, say so beside the link.**

## Layout

1. **Section names are nouns:** "Default behavior", not "When nobody picks one"; "Results by phase", not "Why the phase matters". The same name is the heading, the entry in the page navigation, the scroll marker and the link (`#default-profile`), so it has to be clear when read alone and at most three words. Not "Purpose", "Contents" or "Notes", which say nothing by themselves. Don't rename a published section without checking its links. (Owner, 2026-12-25; GitLab asks for the same.) The page's title may still name a task.
2. **Use a table for settings and choices,** sentences for reasons.
3. **Start each file's code block with its path as a comment.** Both viewers show it, and the website can turn it into a tab.
4. **Use one example throughout a page,** with realistic names, values and units.

## Motion

1. **Motion shows what changed or where you are.** Nothing moves for decoration.
2. **It follows the reader's own action,** a scroll, click or key press, and finishes within a fifth of a second.
3. **Feedback appears where the reader is looking.** A copied link is confirmed on the link.
4. **It switches off** for readers who ask their system for less motion.

## Widgets

1. **Tabs hold the files of one example.** Never put steps, or things to compare, in tabs.
2. **An interactive widget needs a rule that surprises people.** One per page at most.
3. **Give the reader something to try:** "Drag the reading to 3.40 V, then one step past it."
4. **Let the reader change the inputs and see why the result changed.** Check the widget's rule against real TesterKit runs, every combination if possible.
5. **Show the real file changing.** "Not set" and "set to 0" are different choices, so never use one on/off switch for both.
6. **The page must make sense without it.** Put the same facts in a table or code block.

## Proof

1. Run every example as written, and paste its real output.
2. Check every other claim against the code.
3. Get data through a screen, a command, an MCP tool or the API they wrap, never by teaching SQL. The Parquet format itself stays documented, for people who transform their own local files. If that takes a long script, list the missing command as a product issue.
4. Finish with a pass that only deletes.

## Before and after

From the current retry reference:

> Each retry of an unswept test or a `testerkit_sweeps` / `parametrize` item is a new step row with an incremented `step_retry`.

On the new page:

> Every attempt is saved.

The full rule stays in Reference.
