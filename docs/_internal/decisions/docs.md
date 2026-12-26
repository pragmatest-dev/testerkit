# Docs

How the docs, the records and the work on them stay in step with the code.

**Y271 – A change is finished when its code, tests, docs, examples and changelog are in the same
commit.** A check refuses the commit otherwise, unless its message says why one stays as it is. GitHub
runs the same check. *Why:* stopping all work to catch up on the docs costs too much, so they have to
improve with every change.

**Y271 – Every public name is on a docs page,** and a test fails for one that isn't. *Not built yet: #287.*

**Y271 – A page whose code changed after it was last checked goes on a review list,** and an agent
works through it. *Why:* a check can see that a page was touched, not that it is true.

**Y271 – Each kind of information has one place:** behavior in the docs, decisions here, work in issues,
security gaps that aren't fixed yet in private notes.

**Y271 – Questions for the owner go into one queue,** the issues labelled `needs-decision`, in one form:
what happens now, the options with an example, a recommendation, what it blocks. The agent goes on with
other work. The owner goes through them one at a time.

**Y271 – A mistake that got through is fixed together with a check that would have found it.**

**Y281 – The description of a setting is written in the code, right beside the setting,** and the
reference tables, the schemas for editors and the AI tools take it from there. A test refuses a setting
without one. *Why:* one place for each text, in front of whoever changes the setting. Not built yet:
#298.
