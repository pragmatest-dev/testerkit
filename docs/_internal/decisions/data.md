# Data

Not carried over from the old log yet: search it for older `data` decisions.

**Y10 – A file's kind comes from its folder, never from its content;** its id is its file name. A
name or folder may carry only what fails loudly when wrong. *Why (owner):* "I don't love encoding
important information into file names."

**Y265 – A `testerkit.yaml` inside a kind folder is a load error** that says to rename the file.
Elsewhere below the root it may be a separate project. *Why:* one file must not have two kinds.

**Y75 – By default, a key that holds several entries is plural and a key that holds one value is
singular:** a map keyed by name, or a list when the order means something (`limits:`, `prompts:`,
`params:`, `sweeps:`); singular for one (`limit:`, `prompt:`, `test:`, `sequence:`). A key may differ
when there is a reason, such as a group name (`setup:`) or a clause (`when:`); the reason is written on
the naming page. *Why:* the key should tell the user whether to write one value or several, without
forcing an awkward name. Keys that differ without a recorded reason: #316.

**Y431 – `reserve:` in a sequence, `mock_config:` on a station's instrument, and `channels:` and `files:` in
`testerkit.yaml` keep their names (2026-12-31).** The naming page records the reasons. *Why:* `reserve` is an
instruction like `setup:`, `mock_config` is one configuration, and `channels` and `files` name what is set up.
*Completes Y75.*

**Y263 – Each run saves the configuration it used as one `run_config.yaml` in the files store:**
a flat map of project path to that file's text, exactly as written, holding only the files the run
used. No top-level key, no redaction, saved whatever the git state; the existing loaders read it back,
and the run's `config_hash` is computed from it. *Why (owner):* it may be the only record of what an
agent's or an unpushed run used, and "it should be the same as our config objects everywhere", with no
second format.

**Y264 – An inline sequence or profile is saved in `run_config.yaml` at `sequences/_inline/inline.yaml`
or `profiles/_inline/inline.yaml`;** `_inline/` is reserved in project folders. *Why:* the folder gives
the kind like any other file, the inline file is deleted after the run, and a project's own
`inline.yaml` can't collide.

**Y341 – `run_config.yaml` holds no asset records.** *Why (owner):* asset records are lab inventory that changes on its own
schedule, not test settings, and the calibration facts a run used (serial, calibration dates,
certificate, lab and where each came from) are already saved on every row of the run.

**Y413 – A config file from outside the project is saved in `run_config.yaml` in a reserved folder of its
kind,** such as `stations/_outside/bench.yaml`. `_outside/` is reserved in project folders, like `_inline/`.
Two outside files of the same kind with the same file name in one run are reported before the run starts.
*Why:* the folder gives the kind, as for every other file and for `_inline/` (Y264); the same file gets the
same name on every computer, so `config_hash` stays comparable; and no personal folder names are saved.

**Y445 – `config_hash` ignores how lines end (2026-12-31).** The hash is taken over each file's path and its
text with uniform line ends (CRLF counts as LF), in a fixed form of TesterKit's own, so it no longer depends
on how the YAML library lays out the saved map. The saved `run_config.yaml` stays exactly as the files were
written. *Why:* the same commit gives the same hash on Windows and Linux, and a library update changes no
hash.

**Y269 – `run_config.yaml` holds configuration only, never test code.** Test code is covered by the
run's `git_commit` and its `-dirty` mark, and by the `files_committed` setting. *Why (owner):* tests
can be large, and they are not a run's configuration. An opt-in copy of a run's test files through
the files store is a later feature (ROADMAP).

**Y272 – TesterKit 0.8.0 supports upgrades from 0.7.0 on, not from older versions.** Results saved by
0.7.0 or newer open in 0.8.0. Settings files are not converted: `testerkit validate` and an upgrade
guide say what to change, and the user commits it. *Why (owner):* "Configs are easy, we just need to
give guidance or run tools against existing and they can do change commits." Nobody can repair saved
results by hand. Replaces Y71 and the part of Y52 that refuses older data, from 0.7.0 on.

**Y277 – Every event name is the thing and then what happened to it, in the past tense:**
`instrument.connected`, `step.started`, `vector.ended`, `site.ended`, `instrument.configured`. The
thing is the word used in the saved data. No `test.` or `fixture.` in front of another thing. Events
saved by 0.7.0 or newer are shown under the new names (Y272); a filter with an old name is an error
that gives the new one. *Why (owner):* "consistency is king".

**Y324 – TesterKit's warnings are saved as events of the run,** `warning.raised`, with the text and the step.
The terminal, the result with its Events tab, `show`, the reports, API and MCP all have the same warning. Those
of other libraries are not saved. The outcome doesn't change. *Why:* a rule warns instead of stopping so that
tools stay flexible, and that only helps if somebody sees it; a person at the browser saw none. *Owner:* the
events of a run are the place where it shows up.

**Y325 – The reference lists only events that can occur.** Removed, because nothing ever wrote them:
`fixture.uut_scanned`, `fixture.calibration_warning` (now a `warning.raised`, Y324), `diagnostic.error` and the
fields `row_counts` and `site_names`. `sync.arrived` and `sync.release` were written by 0.7.x; they stay
readable, and the reference says so. *Why:* a program that waits for an event that never comes waits for
ever. An event comes back together with the code that writes it.

**Y280 – A saved value says who or what it came from, not how it was entered,** in one of these words:

- `operator`: a person. A prompt was answered, or an option or a variable was given.
- `agent_relayed`: an AI assistant passed on a value that the operator named or said yes to.
- `agent`: an AI assistant chose the value or worked it out.
- `auto_answer`: TesterKit gave the answer prepared for a prompt (Y275).
- `code`: the test's Python set it.
- `config`: a YAML file of the project, or the settings of a CI job.
- `reported`: the hardware, through its driver.

Over MCP an agent has to say which of its two applies; there is no default. TesterKit can't check that,
and an agent or a script that types a command looks like a person: the docs say both. *Why (owner):* the
agent is sometimes the "middle man" and sometimes decides by itself. *Replaces the source words of Y175
and Y236, and in Y218 (83) that a passed-on answer is the operator's.* Not built yet (#231): the
`prompt.answered` event says `answered` both for a person's answer and for one that an assistant passed on.
Open: whether its `response_type`, and `none` in an instrument's `identity_source` and `cal_source`, take
these words.

**Y297 – An integer channel becomes a float channel when the first float arrives,** for the rest of the
session. It never goes back. Once promoted, every number is saved as a float. A number that a float can't
hold exactly is refused, never rounded. For single values and arrays; files already written keep their
type. Another type still gives an error, also inside a record. *Why:* refusing the float lost every later
reading of an instrument whose first one happened to be whole, with a single warning. *Completes Y237,
which left this open.*

**Y304 – The test number in an STDF file is calculated from the step, the reading, its pin and its sweep values,**
as the user wrote them. Position, unit, date, run, station, limits and code don't count, so the number
stays when they change. *Owner:* "unique in the ways needed and no more". Each pin and
each sweep condition has its own number, attempts and test sites share one, and the name in the file shows the
values: `rail/v_rail vin=5`. The number only identifies; it has no order. Two different readings with the
same number give a warning that names both. The git commit of the run goes into the revision of the
program (`JOB_REV`). *Why:* analysis programs match a test across units by its number, and the standard
keeps summaries, default limits and units per number. A number from the position shifts when a step is
added. *Owner:* "make sure the formula is likely to stay consistent over
time". So both halves are published standards: the text is canonical JSON (RFC 8785), the number the first
32 bits of its SHA-256. One function builds the text for this purpose only, and a test holds fixed numbers.
When TesterKit later changes how it names, saves or shows a step, the text keeps its old form. A change
that can't be avoided goes into the upgrade guide. A
number written by the user can be added when someone needs fixed ones.

**Y328 – A number, text, true or false from a pytest fixture's `params` counts in the STDF test number, as a sweep value
does,** and so does one from `pytest_generate_tests`: `test_rail/v_rail vin=5`. Any other value, such as a list or a
driver, doesn't count, and the export warns that readings which differ only in it share one number. *Why:* 5 V and
12 V are two conditions, however the test was written, and one number would mix them in the analysis program. A list
can be changed by a test while it runs, and an object's text can change from run to run, so the number would change
too. Nothing can change these numbers after the release; leaving out what is unsure keeps room to count it later.
*Completes Y304.*

**Y342 – A whole number of any size is saved exactly, and a run that can't be saved is never just missing.** A number that
fits in 64 bits is in `value_int`. A larger one, such as a register that reads `0xFFFFFFFFFFFFFFFF`, is in `value_text` as
digits, still marked `scalar:int`, and `value_int` is empty. A reader takes `value_int`, else `value_text`. In the JSON
that TesterKit sends, such a number is text, because many programs would round it. A run whose file can't be written, for any
reason, joins the list of refused runs with its cause, and is tried again when the service starts. *Why:* one such number
lost the whole run without a word. Refusing the number when it is recorded was rejected: a register reading is valid.
The saved form can't change after the release (#343).

**Y345 – An object as a sweep value doesn't count in the STDF test number.** A sweep value counts when it is saved
as a value: a number, text, true, false, `None`, or a list, tuple or dictionary of these. An object, bytes, or a list
that holds one doesn't, and the export warns that readings which differ only in it share one number. *Why:* the
number was calculated from the text Python prints for an object, which changed with every run. Readings that share a
number are easier to live with than numbers that never match, and some of these values can be counted later.
*Completes Y304 and Y328.*

**Y346 – A character outside ASCII is written into an STDF file as its code, `<U+00B5>`,** and in a unit as its
usual spelling: `u`, `ohm`, `degC`. The test number is calculated from the text as it was. *Why:* STDF text is
ASCII, 5 µV was exported as 5 V, and two units could share a serial number. The code has a frame because
`U+10B5` followed by `1` would read like `U+10B51`.

**Y310 – In a run without a sequence, a test is identified by its function name and its file,** wherever
TesterKit itself groups results: failures by step, the history of a reading, rolled yield. The step is
still called `test_voltage`; a list adds the file where two share a name. A test moved to another file
starts a new history. A step of a sequence keeps its own name as identity (Y76), whatever code it runs.
In a table the user chooses the grouping. *Why:* one line that mixes two tests looks normal, two lines
that belong together are easy to see. The number in an STDF file still leaves out the file (Y304).
*Completes Y76.*

**Y405 – The CSV and JSON exports say which test a reading is from, in `step_target` (2026-12-30).** The CSV
export has it as a column, the last of the fixed ones, so the others keep their names and places; the JSON
export has it on each step, beside `step_path`. The value is the one saved in the run, empty or left out
where a step has none. *Why (owner):* two tests of one name in two files looked the same in Excel; HDF5 and
TDMS already tell them apart by the file. *Completes Y310.*

**Y311 – A record in a channel keeps every field.** A new field is saved from then on, in a new file;
files already written don't change. When read, a field that a sample didn't have is empty. A write that
leaves out a field is saved. The fields join within one channel name only, so each kind of record has a
name of its own: `psu.status`, `chamber.status`. *Why:* a value was lost without a message, and capturing
no data is the worst case. Accepted: a misspelled field becomes a field of its own. A declared type for
records can come when someone needs it.

**Y315 – A default value that a test's argument used is saved as an input,** with the source `code` (Y280):
`def test_rail(vin=5.0)` gives "at vin=5" when nothing else sets `vin`. Only plain values: a number, a text,
true or false; never what a fixture gives. *Why:* the test did run at 5 V. When someone changed the default
to 12, both kinds of reading were in one history and one average, without a sign. Accepted: the history of
a test with such a default starts again once after the upgrade; the upgrade guide says so (#295).
*Completes Y13. Not built yet: #142.*

**Y335 – A query during an index build gives everything or an error, never a part.** While an index is built,
commands, Python, the HTTP API and the MCP tools wait until it is complete. Commands show the files read, the
total and the seconds; a Python call gives one warning. The wait ends with an error that has both counts:
in commands and Python after 60 seconds without progress or when the index service stops, in the HTTP API
(status 503 with `Retry-After`) and the MCP tools after 10 seconds. What a call returns doesn't change. Screens don't wait:
they show what has been read and say that it is incomplete. A restart is no exception: until this start's scan has ended, an answer
waits or is refused, never a part. The limit is on the time without progress, not on
the whole time, so that a large store can finish. *Why:* a part looks like a complete answer, and a wait
without a sign of life looks like a hang.

**Y336 – `data prune` keeps the runs that this version can't show.** A refused run, whatever the reason, is kept
by default. The command says how many it kept and why, and names the command that lists them and the one that
deletes them: `--refused` deletes refused runs older than the given age, and only those. A run that waits for
its upload to a server is still kept. *Why:* pruning can't be undone, and nobody should lose a run that was never in
their list without asking for it. A run that was kept can still be deleted later.
*Completes Y218 (179).*

**Y337 – A `Waveform` takes its unit: `Waveform(dt=..., Y=[...], unit="V")`.** The unit is saved with the curve.
`attributes={"unit": "V"}` keeps working, but the docs teach only `unit=`. Two different units for one curve are
an error, and so is an argument that `Waveform` doesn't know. *Why:* the driver knows the unit when it makes
the curve, and it is what people write first; until now it was dropped without a message.

**Y338 – A second `observe` of a name in the same place keeps the last value and warns.** Each vector of a loop
is a place of its own, and so is the test around the loop: a name observed in several of them is saved for
each, and nothing warns. The warning
names both values and says how to keep both: two names, or `stream` for many values of one signal. The same
value twice gives no warning. Calls that TesterKit records from an instrument by itself are not affected.
*Why:* an observed value isn't judged, so a repeat can't make a bad unit pass, and updating a value can be
intended. Stopping the test would lose more data than the repeat. `measure` and `verify` still refuse a
second reading of one name.

**Y349 – Not every export format has to be lossless (2026-12-28).** HDF5 and MDF4 keep every vector and the
last of repeated readings in a vector, and the export says so. A reading that only an earlier attempt took is
kept. CSV, JSON, STDF and TDMS hold them all.

**Y360 – Every new channel file name carries a counter from 0.** One file per stream, session and writer, e.g.
`vout~a1b2c3d4_3f2a1b0c-9c1b7e22_0.arrow`; a second file of the same stream, writer and day takes the next number
(`…_1.arrow`), after a whole-number channel widens to decimals or the same writer opens the stream again.
*Why (owner, A):* an Arrow file can't change its column type partway, and a finished file is never changed, so
both cases need a second file; a counter is the pattern event files already use, and only new names have the
`-writer` part, so 0.7 names stay easy to tell apart. Adding it later would be a third name format to read
forever. *Not built yet: #356.*

**Y361 – An event file that ended properly is finished; an open one is checked against the process in its header.**
Event files are named by writer (#356), not process, so each new file records its process id and start time once in
its header when it is created. The header entry is `testerkit.process`, holding `{"pid": 41872, "started_at":
"2026-12-30T14:03:07.250000+00:00"}`; *why (owner, 2026-12-31):* one entry like the header's other structured
entries, and `testerkit.` says TesterKit reports it. A file with the Arrow end marker (written when its log closes
and when it moves to a new file after the UTC date change) is finished. A file without one may still grow only
while that process runs and is no younger than the file; otherwise its writer crashed and the file is finished as
far as it got. 0.7 files keep the process id in their names, e.g. `…-41872_0001.arrow`, and are checked by it as
before. The forwarder still sends a growing file's complete batches as they come; the check only decides whether to
come back for more (forwarder) and whether a folder is kept as "being written" or "unreadable" (`data prune`).
*Why (owner, A):* the same test as today, read from the header instead of the name; names stay short with one
identity, and it works for a folder copied from another computer.
*Note (2026-12-31, review):* a folder copied from another computer whose writer's process id is in use there stays
"may be written" until that process ends or the writer's next file exists; it costs a kept folder and a later note,
never rows.

**Y362 – A 0.7 event file and a new one are told apart by the file's header, not its name.** A file whose header
holds the process entry (Y361) is new; one without it is a 0.7 file, and its process id comes from its name. Names
stay `{session}-{writer8}_{n}.arrow`, e.g. `3f2a1b0c-…-9c1b7e22_0.arrow`, even when the writer's 8 characters are all
digits (`…-12345678_0.arrow`, which also fits a 0.7 process id). Prune, promote, the clean-up sweep and the
forwarder's order read only the session and the order, so they treat both kinds alike.
*Why (owner, A):* no new naming rule, one small read only for files without an end marker, and the header is
already written for Y361.

**Y367 – A channel sample names the driver method it came from: `driver_method` (2026-12-29).** It replaces
`source_method` in channel files and in the event that starts a channel. It holds the method or attribute the
test really used, such as `measure_current` or `set_current`, where a setting was saved as `current` before.
It is empty when the test's own code recorded the sample, so `observe`, `stream` and `remote` are no longer
told apart. Runs keep `source_method`, which says who gave a value. Files saved before stay readable. *Why:*
one name had two meanings, and which call was made is a fact, while whether it was a reading or a setting is
judged by the method's name. *Part of #231. Built with the other saved names, in one change agreed with Cloud.*

**Y368 – `value_type` holds the type as Python writes it (2026-12-29).** `float`, `int`, `str`, `bool`,
`datetime`, `list[float]`, `list[list[float]]` and `dict`, the same in runs and in channels, in place of
`scalar:float`, `list` or `array:float`, and `dict` or `struct`. A list of mixed values, which only a run's
inputs and outputs can hold, is `list`. `uri` and `other:<type>` stay. The rule has no exceptions:
`value_type` is Python's word, although `float` has 64 bits here and 32 in some data tools; the reference says
so. *Why:* `scalar:float` mixed a concept (one value) with a type, and one kind of value had several names.
*Decides #245.*

The channel filter `kind` says `number`, `bool`, `text`, `list` and `dict`: `list` was `array` and `dict`
was `record`. It stays a level of its own, because a channel can go from `int` to `float` and both are
`number`. The filter was never released.

**Y369 – The fields that hold a value are named by the same types (2026-12-29).** In a run's inputs and
outputs, `value_double` becomes `value_float`, `value_text` becomes `value_str` and `value_timestamp` becomes
`value_datetime`. `value_int`, `value_bool` and `value_json` (lists and dicts, as JSON text) stay. *Why:* a
reader finds the field from the type without a table, and the file's own column type already says how the
value is stored. *Considered:* keeping `value_double`, as OpenTelemetry says `double_value`.

*Old files, for Y358, Y367, Y368 and Y369:* they are built in one step, with one new version of the format,
so there is one format before 0.8.0 and one after. TesterKit reads both. Other tools that read a folder with
both (DuckDB and pandas by default) show the renamed fields of one of them as empty, without a warning, so the
upgrade guide lists the old and new names and how to read both. After 0.8.0 no field in there is renamed.

**Y374 – A run keeps `<commit>-dirty` in `git_commit` (2026-12-29).** The mark stays on the commit when the code
wasn't fully committed: a file was changed, or the run used one that git doesn't know. Without git the field
is empty. *Why (owner):* "anyone seeing the commit hash wouldn't accidentally use it"; git refuses it, too.
*Considered:* a second yes/no field (`git_committed`, `git_files_committed`, `git_modified`,
`git_uncommitted`, `git_dirty`). Each name was easily confused, untrue in one case or a contradiction beside a
commit, and a reader had to know that the second field exists. One can still be added later, with the mark
kept. *Decides #68.*

**Y375 – A channel saves `site_index` in place of `site` (2026-12-29).** In the channel file's metadata, the live
stream, the channel events and the index: the number of the site, as runs have it, and empty where `site` is
empty today. The site's name is not copied onto channels; a screen shows it from the run. *Why (owner):* the
"underlying index is most consistent with other strings as display". `site` held the name or, without one,
the number as text, so `site="0"` found nothing for a site called `left`, without a message. A channel saves
what identifies it and the run describes it: of the station, too, a channel has only the hostname.
*Considered:* `site_index` and `site_name`; the name can still be added later. *Built with the one change of the
saved format (Y357). New files have the number in the code of their name; older ones keep the site's
name, so that they and links to them keep working.*

**Y387 – A channel filter and the Channels page use the site's number (2026-12-30):** `site_index=0`. The name is
shown on a run's page only, where the run is loaded. *Why:* every site has a number and the name is optional;
a channel looks nothing up in a run today, and only `pytest` runs with several units have sites at all, not
`connect()` or a panel. *Considered:* also the name, as in `pytest --site`; it can be added later.

**Y376 – The event of a site that ended says `message`, not `error_message` (2026-12-30).** The events of runs,
steps and vectors have the reason in `message` already. *Why:* one word for one thing, and a reason isn't
always an error. Older events stay readable. *Built with the one change of the saved format (Y357).*

**Y378 – A step whose turn never came is `not_started`, "Not Started" on screen (2026-12-30).** In place of
`never_ran`, "Never Ran" and the count "Not Run". The saved outcome stays empty. The reason below it no longer
repeats "not started:". *Why:* the owner found `never_ran` and `not_run` "a little obtuse"; the step has no
start time, whether the run was stopped, an earlier step ended it or `-k` left the test out. `skipped` stays
the word for a step skipped on purpose. The filter "Didn't run" shows both kinds and keeps its name.

**Y379 – A step still to come has no status on the run's page while the run is going (2026-12-30).** In place of
"Waiting"; a screen reader gets a hidden "Not started". When the run has ended, the step is "Not Started"
(Y378). `testerkit show`, reports and JSON say `not_started` during the run as well, and the page's count of
such steps is "Not Started". *Why (owner):* a status on each of them is "a noisy status signal". A program
needs a word, because an empty place could look like an error, and that word is hard to change later; the
page is easy to change. "Waiting" stays the word for an operator's answer or an instrument in use.
*Considered:* a faint "Not started" on the page.

**Y401 – The names `step_retry` and `vector_retry` stay, counted from 0 (2026-12-30).** 0 is the first try and 1
the first retry. Decided earlier in conversation and confirmed by the owner on 2026-12-30 (#237, closed).
*2027-01-02 (#466):* events and exports have them too, in place of a `retry` that meant one or the other. The same change
gave saved and sent names that had missed a rule their decided form (Y80, Y208, Y325, Y353, Y358, Y424): `serial_number`,
`fixture_connection`, `instrument_role`, `*_definition` in answers, `last_updated_at`, `testerkit_version`. Events are format
0.5; 0.2 to 0.4 are read through the adapter.

**Y407 – A run saves the address of its `run_config.yaml` as the run field `run_config_uri` (2026-12-31).** Like
every run field it is on every row of the run file, e.g. `file://2026-12-30/3f2a1b0c-…/run_config.yaml`, so a
run, step or vector row read from the run file carries it, and prune and promote keep the file as they keep a run's other linked files.
*Why (owner):* runs already link files by address; one run field costs the same on every row as on the run row
alone (≈0.6 KB on a 6461-row run), and `_uri` is the word for a file address (Y368).

**Y411 – `testerkit data prune` deletes uploaded runs of `TesterKitClient` like any other run (2026-12-31).** On a
computer that uploads, a run is deleted once it is on the server's upload list, and kept until then, whatever
saved it. Deleting can't be undone, and the help and the docs say so. *Why:* they were kept only because they
were never uploaded, and now they are. *Replaces the part of Y218 (179) that keeps them.*

**Y447 – Where uploading is set up, `testerkit data prune` keeps files and signals that were not uploaded (2027-01-01).**
It says how many it kept and why. Where uploading is not set up, nothing changes. "Set up" is recognised as for
runs and events, and also when no upload got through. Only what the uploader noted as sent may be deleted;
nothing is inferred from folder names, times or watermarks. A file that was passed over or that the server did
not take is not sent; `prune` names the latter apart, and `--full-check` sends them again. The uploader notes which of files and signals every pass was told to leave out, and
`prune` deletes those by age; a sent list or a watermark of the store outweighs that note. One pass that sends a
store settles that it is sent from here. No note means keep. `testerkit forward --full-check` looks through every
date folder once and keeps the lists. *Why:* they were deleted by age alone, also if they were never uploaded,
and deleting can't be undone. (#453)

**Y421 – The highest version wins: an older program never stops a newer service (2026-12-31).** It says that
TesterKit was updated and which program to restart, and stops asking; a newer program replaces an older
service; a test that already runs in the older version finishes and saves its results. The same for runs,
events, channels and files. An older program uses a newer service when both expect the same index. Two
development builds with one version number need a stored fact to tell which is newer, never a guess. *Why:*
the old and the new program stopped each other's services again and again.

**Y422 – One shared search finds the stored files wherever `files.backend` points (2026-12-31).** A local
folder, a shared drive or `s3://`. The files service builds its list with it, in full only when the list
has to be built, otherwise files are added as they are saved. `testerkit forward` uses the same search and
not the files service, so it works with no service running, and looks at the recent date folders each time.
A files service of one place is not used for another. *Why:* files saved while no service ran were missing
from the list, and none was uploaded.

**Y423 – `observe` of a recording links what the test recorded (2026-12-31).** `stream` does not link itself to a
test: a recording can span vectors, tests and runs. `observe(name, recording)` links it, and the link to a channel
has the first sample and how many (`sample_offset`, `sample_count`), so it covers what this test or vector
recorded. A link with only `sample_offset` is one sample, one with neither is the whole channel. A link to a file
stays the whole file. *Why:* the link covered what other tests had written to the channel. *Decides #126.*

**Y432 – A query for a name that doesn't exist says so (2026-12-31).** An empty answer for a channel or an event
type that doesn't exist comes with a warning, once for a name, that suggests no other name. Channel names come
from the service's own list, event types from the code. *Decides #160.*

**Y426 – A vector, an input set and a condition are three things, and nothing is renamed (2026-12-31).** A
vector is what the test plans to run: one combination of input values from a sweep. An input set is the
inputs a reading was really taken with, swept or not; a value set with `context.configure` during a vector is
part of the input set, not of the plan. A condition is one input value. *Why:* an input set is the saved
`inputs`, so the names `input_set` and `input_set_code` stay.

**Y430 – A run that can't be shown has one of five codes as its `reason` (2026-12-31):** `older_format`,
`newer_format`, `damaged_file` (was `unreadable`), `not_saved` and `other` (was `not_stored`). The cause
stays in `error`, as text for people, and its wording can change. The list on the Results page is headed
"N runs are missing from this list"; its Reason column shows the cause itself for `other` and "Could not be
saved: <cause>" for `not_saved`; the button says "Recover" (below); a full disk is named in plain words. The word
"added" goes away on the page, in the commands and in the docs. A run listed because its real end could not
be written is not missing: its reason says "Its real end could not be saved". Entries saved in the index under
the old codes are renamed, or the index is rebuilt once. More exact codes or texts on what to do can come
later.
*2027-01-02:* the command is `testerkit runs recover` (was `add-again`), the button **Recover** (was "Try again"), the
HTTP address `POST /runs/refused/recover` with `recovered` and `still_missing`. *Why:* the owner asked of "try again":
"What is being tried again?" The name says what you get, and `retry` already means running a step again. The owner on
`recover`: "Is better than we started".

**Y434 – A run's `project_name` is the name written in `testerkit.yaml`, and empty without one
(2026-12-31);** lists show a dash. `testerkit init` still writes a name. Runs saved earlier keep their name.
*Why:* a guessed name could differ between two copies of one project, and its runs were split under two names
without a message.

**Y450 – A channel stream is one growing file for each writer and UTC day (2027-01-01).** It ends when the
stream closes and before the first write after the date changes (no midnight timer); floats after integers, a
new record field, a failed write or a taken name take the next `n`. A new file has the `testerkit.process`
header entry of event files (Y361) and ends with the end marker; channels and events share that code. Stored
and sent names: the index ledger has `byte_offset` and `finished`; the forward cursor stays version 2 and gains
`positions`, the byte up to which the next file was sent; a POST's range name holds the first and last
`sample_offset` sent. A file without the header (TesterKit 0.7) is read when all of it reads. The forwarder
sends a slow stream by the age of its oldest unsent sample. `data prune` keeps a file its writer may still add
to; one of a writer that is gone ages out. A file the system cannot read is retried, not taken
as finished, for events too, until its writer has a later file.
How Y361 applies to channels: only the end marker or a later file of the writer ends a channel file for good.
When the writer's process looks gone, what is there is read, but the file is not marked finished: the index
reads it again once it is larger than `byte_offset`, and the forwarder stays at its end. `data prune` still goes
by the process, as for events, and takes a file sent to its end as sent. *Why:* the process test can be wrong (a
clock set forward, a forwarder in a container), and what the writer added later would never be read. Each flush
is one batch, a query holds the writer's lock only to note what there is to read, and `data promote` leaves a
file that may still be written where it is, channels and events alike. The events' 10,000-row cap stays (F3).
*Why:* a file at every write made a cold index build of one station day take hours. *Decides #199 (F1, F2).*

**Y444 – A record sent to a channel is saved whole in the existing `value` column (tentative 2026-12-31, adopted
2027-01-02).** One typed Arrow struct with a field for each name, for single records and streams alike. Only records
change: numbers, text, lists and waveforms keep their files. So a field can have any name, also one of TesterKit's own
columns. Files saved before, with a column for each field, are read as they are. A zero-dimensional NumPy array is one
number and is saved as one. PyArrow 21 or later reads files together whose fields differ. *Why:* what was sent is the
value, as for every other kind, and a column that TesterKit adds later takes no name from the user. *Decides #450.*
