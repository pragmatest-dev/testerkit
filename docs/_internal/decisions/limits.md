# Limits, specs and bands

**Y22, Y24 – One form for every limit, band condition and range:** `low`, `high`, `comparator`,
`unit`; a tolerance is `nominal` with `tolerance_pct` or `tolerance_abs`. Both ends count as
inside by default. `min`/`max` and `lower`/`upper` are errors that name the right word.
*Why:* one way to say each thing; the saved data uses the same words.

**Y230 – A limit that cannot judge anything is an error before it is used.** A number with only
`nominal`, `EQ` without `nominal`, an empty limit. *Why:* otherwise every value passes.

**Y242 – `NaN` fails every limit; no value at all is an error.** *Why:* `NaN` says "no valid
result", such as the rise time of a rail that never rose; an empty reading is usually a mistake in
the code.

**Y287 – TesterKit judges the number it gets; the limit says what is plausible.** No number an instrument
sends has a special meaning, `9.91E37` ("not a number" on some oscilloscopes) included. A measurement for
which a huge number would be wrong gets a `high` too. *Why (owner):* a built-in list of such numbers is
"ultra-specific and magic", we don't control the drivers, and a number that large fails every limit with
an upper end. *Completes Y242 (#97).*

**Y288 – A step's own limit that no measurement used gives a warning, in every phase, and never changes
the outcome.** It states what is known: for which measurement the limit is, that it was not used, and
what the step measured. It suggests no other name, because what the author meant is unknown. A limit has
no name of its own; the name is the measurement's. A shared limit at the top of the
sequence, and a step that was skipped or stopped early, give none. *Why (owner):* "we aren't preventing
all mistakes... we're giving tools to get testing done"; a test may take a measurement only sometimes.
A policy that a step's limits must be used is left for later, because steps that run a sequence make it
complicated.
**Y289 – A limit in the `verify` call is a default, like every other setting in the code.** A sequence
or profile that sets a limit for the same measurement replaces it, and `null` there removes it. A limit that
depends on an earlier reading is a function that reads the value from the context, not a limit
calculated in the call. *Why (owner):* it "is the order for all settings" (Y79).

**Y124 – A `verify` without a limit: the phase decides.** Required: the step errors. Not required:
recorded, with one warning. A limit written as `null` always means "record, do not judge".
*Why:* test code must not change for a phase that has no limits yet.

**Y28, Y82 – No automatic uncertainty and no margin for a whole phase.** A margin is
`guardband_pct` on one limit. *Why:* margins are sized per measurement; one percentage for a
phase fits none of them.

**Y290 – A margin is a percentage, `guardband_pct`, or an amount in the limit's unit, `guardband_abs`;
never both on one limit.** With one end, the percentage is of the limit's value, whether or not the
comparator is written: `{high: 5, guardband_pct: 20}` accepts up to 4. With two ends, the percentage is of the
distance and half of it comes off each end; an amount comes off each end whole. *Why:* a dropped margin
passes units that should fail, and conformity guides subtract the measurement uncertainty, an amount,
from a one-sided limit (UKAS LAB 48, Sandia SAND2021-8069); a factor on the limit is in use too
(NASA-HDBK-8739.19-4, 5.3.2). *Completes Y82.*

**Y291 – A band in a part file takes `low`, `high`, `nominal` and `typical`, each copied from the
datasheet's column of that name.** `low` and `high` become the limit. `nominal` is the target and replaces
`value`; it judges only with a tolerance or an accuracy. `typical` is a note: it never judges and no limit
is derived from it. `qualifier` goes away in part files: the four names say it, and with it a band could
contradict itself. In instrument files, `value` and `qualifier` stay. *Why:* only minimum and maximum are guaranteed;
nominal (the design target) and typical (what most units show) are different things, and which one a
datasheet prints varies by maker and table. The number was already saved as `nominal`. *Completes Y230.*

**Y164 – A one-sided check on a part's spec uses the matching edge.** `LE` on 3.3 V ±2 % checks
≤ 3.366 V.

**Y306 – When two units meet, TesterKit converts if only the prefix differs (mA and uA) and refuses
everything else (V and A).** It converts exactly, in decimals, and converts the limit to the reading's
unit; the reading is saved as the test gave it, also when the units don't fit. A side without a unit takes
the other's. The unit in the `verify` call stays the reading's unit when a file replaces the limit (Y289).
If the call states none and the limits for it state two different units, it is an error. *Why:* comparing
the bare numbers passes 60 mV on a limit of 50 mV, and refusing what can be calculated exactly would stop
good tests. Refused too, for now: a tolerance or guardband in K on a value in degC, or in dB on a value in
dBm. *Why (owner):* "more conservative and we can change in future". *Says for readings what Y25 said for conditions.*

**Y72 – An unknown unit in a file is an error at load,** never during the run.

**Y266 – An editor suggests the names a test measures,** read from its code (a name written directly in
`verify` or `measure`) and from past results. Any name can be typed; an unknown one gets a note, not a
refusal. *Why:* a mistyped name gives a limit that checks nothing, and a list the test author must keep
goes out of date.

**Y268 – An editor shows numbers for a limit from the part only when all parts with that spec agree.**
Otherwise it says "from the part" and lists each part's numbers in the panel. The file holds the link to
the spec, never copied numbers. *Why:* a sequence names no part, so one part's numbers could be read as
true for all.

**Y393 – A limit only judges; it never chooses pins.** A limit that names a characteristic adds no
connection to a test and reserves no instrument. The pins of a loop are named on the step or marker
(`characteristics:`, `connections:`) or in the test's loop (`for_characteristic`, which the step need
not list). Limits at the top of a sequence, and limit markers on a class or module, stay one definition
for every step that measures that name. A limit with only a tolerance is about the characteristic its
measurement is named after, else the step's one listed characteristic or the loop's, never another
limit's. A measurement takes the characteristic's name; a name of its own only where one characteristic
is measured more than once. *Why:* inherited limits added pins, the warning before the run about it was
false (#365), a profile that removed a limit emptied the loop, and unused instruments were reserved.
*Not chosen:* no limits at the top; a list of limits on each step to opt in; a loop that follows the
measurement's limit to its pin. *Owner:* yes, 2026-12-30. *Completes Y233.*

**Y394 – A test loops over the argument `connections`.** Docs, examples, skills, scaffolds and error
messages take `connections`, as they take `pins`. `context.connections` is the same object, keeps
working and is described in the reference, for a test that takes `context` anyway. *Why:* shorter,
the signature shows that the test uses the wiring, and it has the same form as `pins` and `verify`.
*Owner:* yes, 2026-12-30.

## Bands

**Y34 – The narrowest band that fits wins; the order never matters.** Two bands that overlap
without one lying inside the other are an error at load. *Why:* moving lines in a file must not
change a verdict. *Replaces "first match wins" in Y23.*

**Y23 – No band fits: an error,** never "no limit". The fields beside `bands` are a complete limit of
their own, the fallback, used only when no band fits. `unit` may stand there alone; any other field there
that cannot judge is an error at load, as in a band. *Why:* a gap in the spec must not pass a unit.

**Y347 – Every band is a complete limit; only `unit` holds for the whole one.** A band takes nothing
else from the fields beside `bands` or from another band: without a `low` there is no lower limit, with
no `null` needed. A band with a unit of its own, another prefix only (Y306), has all its numbers in it.
A band or limit with `characteristic` is exactly the part's limit at these conditions, unit included.
The same in part files. No special warning or refusal for files written when a band took values.
*Why (owner):* "full limit expectation, if you leave out a low then there is no low". *Replaces Y307.*

**Y168, Y22 – Condition names are free and must match exactly.** No built-in list and no synonyms;
a name that nothing supplies is an error. *Why:* TesterKit cannot know everyone's names, but a
misspelled one would silently choose the wrong limit. *A marker still ignores it: #96.
Replaces the name list of Y24 and Y25.*

**Y81 – Bands are the only way to vary a limit.** `lookup` and `steps` are gone; formulas wait on
the roadmap. *Why:* three ways that overlap are harder to learn and to get right.

**Y207 – `bands_covered` is a check a phase asks for,** never a default. *Why:* names are free, so
a difference in spelling looks like a gap and would stop good runs. *Replaces Y206.*

## Pins

**Y233 – A loop over connections never skips a check,** and a limit from the part is only checked
at that characteristic's own pins. A loop with nothing to visit is an error. *Why:* a loop that ran
zero times passed a failing check unseen.

## Units

**Y416 – TesterKit ships `%/V`, `%/A`, `%/degC` and `ppm/degC` (2026-12-31),** with the quantities
`ratio_per_voltage`, `ratio_per_current` and, for the last two, `ratio_per_temperature`. *Why:* datasheets
give line regulation in `%/V`, and a part file with that unit was refused. Open for later: whether a project
may declare a unit whose quantity is new.
