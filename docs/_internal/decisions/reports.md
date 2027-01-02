# Reports

Not carried over from the old log yet: search it for older `reports` decisions.

**Y317 – A Pareto ranks only real values.** A failed run without a part number has no row by part, and the
same holds for the other columns. It stays in the runs, in the Pareto by step and in the yield of the
whole selection. When that leaves nothing to rank, the command and the page say that the failed runs have
no part number and name another grouping. *Why:* runs without a part number can be of different products,
so a row for them names no part to fix.

**Y334 – The export of a session writes one file for each run.** Each file is the one that the export of
that run alone writes, with its own run ID and serial number, in every format. The command lists the files.
It names a run that gives no file and says why, and goes on with the others; if an export failed, it ends
with an error. *Why:* the readings of two units can't be mixed up, every format can do it, and one file for
a whole session can still be added later.

**Y391 – A retest is a further run of the same unit with the same sequence, on any day and at any station
(2026-12-30).** *Owner:* "Overall retest is for a unit at a sequence regardless". This was decided before: Y83 ("a
retest on another bench is a retest"), Y246 and Y249, whose rules for attempts and for filters hold here too. A unit is
in the row of its first attempt ever for its part, phase and sequence, and its later attempts count wherever and
whenever they ran; a run that a person stopped is not an attempt. Retest rate = units with more than one attempt / units
with their first attempt in the row. *Sources read:* TofuPilot and WATS (Y246, Y249); Embedded Artistry has a
narrower rate, units that failed and then passed unchanged / all units. *Decides #133; that time loss counts runs
without a reading follows Y229.*

**Y420 – Grafana's "First-Pass Yield Over Time" shows the real first-pass yield (2026-12-31):** the first run
of each unit that has a verdict, as `testerkit metrics yield` counts it. The changelog says that the line on
existing dashboards changes. *Why:* one name then has one meaning everywhere (Y229).
