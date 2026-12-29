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
a whole session can still be added later. Not built yet: #118.
