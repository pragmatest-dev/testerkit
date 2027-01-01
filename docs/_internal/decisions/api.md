# API

**Y305 – A saved yes/no value is the past participle when it says what happened to a thing, and a
noun when it says what kind of thing it is; never `is_` or `has_`.** `mocked`, `connected`;
`run_rehearsal`. The rehearsal column of Y292 is `run_rehearsal`, by the column rule (Y66, Y80).
*Why:* "rehearsed" reads two ways (is a rehearsal, or was practised before), and two forms with a
reason each keep a third from appearing.

**Y279 – TesterKit's own names follow one page of rules, `docs/_internal/naming.md`,** and tests fail when
a name breaks them. It has the rule for each kind of name, the word list with the words no longer used,
and the exceptions with their reasons. Whoever needs a new name reads it first; a new kind of name needs
a new rule from the owner. Names that users give their phases, steps or parts are never checked.
*Why (owner):* "naming and consistency is so important to a good framework". The word list is checked
by `tests/test_naming.py`, which reads it from the page (#238). The page replaces the ontology file
(`testerkit.ontology`), which only its own script and test read and which is removed.

**Y352 – The list of condition names in `testerkit.yaml` is `condition_names:`, not `dimensions:`
(2026-12-29).** *Why:* a "dimension" is a condition everywhere else. It is not `conditions:`, because that key
of an instrument file holds the ranges in which an accuracy holds, and one key would have two meanings.
*Changes the key of Y99.*

**Y353 – A serial number is `-serial-number` in every option and variable (2026-12-29):** `--uut-serial-number`,
`--uut-serial-numbers`, `--fixture-serial-number`, `--station-serial-number`, `TESTERKIT_UUT_SERIAL_NUMBER`,
`TESTERKIT_FIXTURE_SERIAL_NUMBER`. An old one is an error that gives the new one. *Why:* the saved data, the
filters of `testerkit` and the options for part and lot number were long already. Few people type it often: a
phase that requires the number asks for it. A short form could be added later; taking one away would break
scripts. *Replaces the short serial options that Y36 and Y278 allowed.*

**Y354 – `--station-definition` and `--fixture-definition` everywhere, also in `pytest` (2026-12-29),** in place
of `--station` and `--fixture`; `--part` of `fixture check` is `--part-definition`. An old one is an error that
gives the new one. The rule: when a result holds several things about a unit, station or fixture (its
definition, its serial number, its computer), the option says which one. `--sequence`, `--operator` and
`--test-profile` each name one thing and stay. *Why (owner):* "short aliases are easy later but we're still
establishing base terminology for everyone". *Replaces the short forms that Y36 and Y278 allowed for these.*

**Y355 – `connector_pins:` in an instrument file gives each terminal one pin or a list of pins (2026-12-29),**
in place of `connector_pin:`: `hi: 3`, `lo: [9, 10, 11]`, `shield: shell`. One value is read as a list of one.
Several pins in one text, such as `"9, 10, 11"`, are an error that says to write a list. *Why:* the key holds
several entries, so it is plural (Y75), and nobody should have to hide a list in a text. The old key is an
error that gives the new one.

**Y356 – No ranges written as text (2026-12-29).** `channels:` of a capability and `pins:` of a characteristic
take a single value or a list. `CH[1:4]`, `"1:4"` and several names in one text, such as `CH1, CH2`, are an
error that prints the full list, ready to paste. *Why:* `1:4` without quotes is a time in YAML, `CH1, CH2` was
one channel without a message, and sweeps and switch routes refuse such text already. Accepted: a long line
for an instrument with many channels. A range form can come later, then the same in every file.

**Y357 – Every duration is in seconds and its name ends in `_seconds` (2026-12-29),** in settings, Python,
answers and saved data; decimals are allowed. Settings: `delay` → `delay_seconds`, `push_max_wait` →
`push_max_wait_seconds`, `sink_flush_interval` → `sink_flush_interval_seconds`, `writer_flush_interval` →
`writer_flush_interval_seconds`, `checkpoint_cadence` → `checkpoint_interval_seconds`, `settling_ms` →
`settling_seconds`; a prompt's `timeout_seconds` takes decimals too. Data and answers: `sample_interval` →
`sample_interval_seconds`, `waited_ms` → `waited_seconds`, `duration_s` → `duration_seconds`, metric answers
such as `avg_s` → `avg_seconds`. An old setting is an error that gives the new line, with the number converted.
Saved results from 0.7.0 on still open. Stay: `dt` and `t0` of a `Waveform`, `station_utc_offset_minutes`.
Another unit needs its own decision, and its name is written out as well (`_milliseconds`, not `_ms`). *Why:* a
YAML key or a column has no other place for its unit, and tools on the same bench differ (PyVISA's `timeout`
is in milliseconds). Kubernetes and Prometheus write it out too. The options of `testerkit forward` follow
in Y370.

**Y358 – A point in time ends in `_at` (2026-12-29):** the event in the past tense, then `_at`, as in
`started_at`. So a reading's `timestamp`, also called `measurement_timestamp`, becomes `measured_at`
everywhere, a channel's `first_seen` becomes `first_seen_at`, and the `last_attempt` of a run that couldn't be
saved becomes `last_attempted_at`. Not covered: whole days (`since`, `until`, `day`, calibration dates),
`value_timestamp` (now `value_datetime`, Y369), the column for a value that is itself a date, and `t0` of a `Waveform`. *Why:* the owner
wants one grammar, and a reading's time had two names. Saved results from 0.7.0 on still open.

**Y359 – "Station" is the station's name with its serial number (2026-12-29),** such as
`Power bench · BENCH-1-SIM`, in every table, page and terminal output that describes a run. Without a name it
is the name of the station's file, and without a station file it is empty. The serial number is added whenever
there is one. The hostname has its own heading, "Hostname", never "Station". The saved run is unchanged: its
station name stays empty until someone sets one. *Why:* the dashboard and the metrics showed the hostname also
for a named station, and two benches built from one design looked the same. *Amended on 2026-12-30 (Y408):*
the metrics don't count by this value, and the hostname never stands in under "Station". *Built with #144.*

**Y408 – A hostname is only ever called "Hostname", and "Station" is only ever the station someone set up
(2026-12-30).** It holds for the whole product. Whatever counts, groups or filters runs or readings by where
they ran (the metrics and the Measurements page) uses two saved fields, always both, neither a substitute
for the other: `station_hostname`, which every run has, and `station_definition`, which is empty without a
station file. Their headings are "Hostname" and "Station definition", and each has its own filter. The
station's name and serial number don't affect the count. Whatever describes one run says "Station" as in Y359
and shows the hostname separately. *Why:* the hostname is the one thing always known about a machine, and one
rule holds for everybody. *Accepted:* a bench with a new computer starts a new row, and two benches of one
design on one computer share one. *Built with #144.*

**Y278 – Python uses the names of the saved data,** in queries and when it saves a run:
`list_recent(uut_serial_number="SN001")`, not `serial=`. The same holds for part, lot, station, profile,
sequence and `test_phase` (Y35). The rows of the metrics carry the same names, in Python, the HTTP API,
the AI tools and `--json`: `uut_part_number`, `station_hostname`, `test_phase`, `sequence_id`. A column
heading that a person reads stays a word (Part, Station, Phase). An old name is an error that gives the
new one. Options of `pytest` may stay shorter (Y36). *Why:* the name you see in a result is the name you
filter by.

**Y424 – A serial number filter matches the whole number, and `*` stands for any characters (2026-12-31),**
the same in commands, Python, HTTP, MCP and the search field on the Results page: `A-1` is only that unit,
`A-1*` starts with it, `*17` ends with it. When nothing matches, the answer says how to search for a part.
Instruments are filtered by `instrument_role` and `instrument_serial_number`, written with dashes in commands.
*Why:* a script that asks for `A-1` must not get `A-17` as well.

**Y282 – An agent that starts a run lists the values it only passes on:** `"relayed": ["uut_serial_number"]`,
by the names in the request. Those are saved as `agent_relayed`, every other value it sends as `agent`
(Y280). The list is required as soon as the agent sends such a value, and it can be empty; without it the
start is refused, and the message says what to add. *Why:* a forgotten mark must never claim that a
person gave a value.

**Y370 – Durations in command options end in `-seconds` too (2026-12-29).** `testerkit connect --timeout` and
`testerkit forward --timeout` become `--timeout-seconds`; `--interval`, `--channel-flush-age`,
`--event-flush-age`, `--live-min-interval-s` and `--live-keepalive-after` become `--interval-seconds`,
`--channel-flush-age-seconds`, `--event-flush-age-seconds`, `--live-min-interval-seconds` and
`--live-keepalive-after-seconds`. `--live-max-gate-s` and `--live-files-ended-grace-s` get the longer ending too.
Five options also change from milliseconds to seconds: `--live-linger-ms`, `--live-files-linger-ms`,
`--live-events-linger-ms`, `--live-channels-linger-ms` and `--live-channels-descriptor-refresh-ms` end in
`-seconds` and take decimals. The environment variables follow. An old option or variable is an error that
names the new one and says that it takes seconds. *Why:* one word everywhere (Y357); a short form can be added
later without breaking anything.

**Y371 – `testerkit new-test` becomes `testerkit test new` (2026-12-29),** the thing and then what to do with it,
as in `testerkit instrument new`. `testerkit test` alone says that tests are run with `pytest` and how to create
one. The old command is an error that gives the new one. *Why:* it was the only command the other way round.

**Y372 – The background helpers are called "service" everywhere (2026-12-29).** `testerkit daemon` becomes
`testerkit service`, in the singular like `instrument` and `station`, and messages and screens say "service",
such as "Check the runs service". `TESTERKIT_DAEMON_IDLE_TIMEOUT` becomes
`TESTERKIT_SERVICE_IDLE_TIMEOUT_SECONDS`. The old command and the old variable are errors that give the new name.
*Why:* the docs already said service, and a test engineer doesn't necessarily know the word daemon. `TESTERKIT_DAEMON_SPAWN_TIMEOUT`,
`TESTERKIT_DAEMON_CPU_CAP` and `TESTERKIT_RUN_ORPHAN_TIMEOUT` follow this and Y357:
`TESTERKIT_SERVICE_SPAWN_TIMEOUT_SECONDS`, `TESTERKIT_SERVICE_CPU_CAP` and
`TESTERKIT_RUN_ORPHAN_TIMEOUT_SECONDS`.

**Y373 – `restart` goes: there is only `testerkit service stop` (2026-12-29).** It did the same as `stop`. After
stopping, `stop` says that the service starts again by itself when something needs it; `restart` is an error
that points to `stop`. *Why:* nobody has to start a service, and two commands for one thing only raise the
question which one is right. *With Y372, decides #300.*

**Y377 – `CalibrationInfo` has `due` and `last`, in place of `due_date` and `last_cal` (2026-12-30).** Its
`certificate` and `lab` stay. *Why (owner):* "Lots of things store with a prefix that aren't prefixed in
code": a saved row needs the prefix (`cal_due`, `step_message`), and in a class the class name says it
(`due`, `message`). `--due` and `--last` of the command have the same words. Asset files and saved data keep
`cal_due` and `cal_last`. *Considered:* `cal_due` and so on in the class, which breaks that pattern.

**Y380 – `testerkit validate` says `passed` or `failed` for each file (2026-12-30),** in the terminal, JSON, the
HTTP API and MCP, in place of `OK` and `FAIL`. *Why:* its counts already say `passed` and `failed`; whoever
looked for the files that are `failed` found none. *Considered:* `valid` and `invalid`, a third pair beside the
counts. *Part of #249.*

**Y381 – `metrics summary` becomes `metrics yield` (2026-12-30),** in the command, the HTTP API
(`/metrics/yield`) and the MCP tool (`action="yield"`). The old name is an error that gives the new one.
*Why:* the same view is the Yield tab on the screen, and every other view has one name on all surfaces.
`time-loss` in commands and addresses and `time_loss` as a value stay: each is the normal spelling there.
*Decides #248.*

**Y382 – The policy for the unit's serial number is `require_uut_serial_number` (2026-12-30),** in place of
`require_unit_serial` (Y270): `require_` and the exact name of the saved field that must have a value. "Unit"
also means V or A. `require_fixture_serial` becomes `require_fixture_serial_number` by the same rule and Y353.
*Built with the policies (#285).*

**Y383 – The policy for what a reading proves is `require_characteristic_or_pin` (2026-12-30),** in place of
`require_spec_links` (Y270). *Why:* a reading passes it by naming either one, and both are words of the part
file; "spec" also means an instrument's accuracy. *Considered:* `require_characteristics`, which would not say
that a pin is enough. *Built with the policies (#285). Part of #240.*

**Y386 – A pin alone no longer meets that policy (2026-12-30).** Every reading must name a characteristic, by its
limit or in the test; one that names only a pin fails its step. *Why:* the policy is there to show which line of
the datasheet a reading proves, and several characteristics, such as voltage and ripple, can share a pin.
It is called `require_characteristics`, in the plural like `require_limits`; this replaces the name in Y383,
which said that a pin is enough.

**Y384 – Where a setting comes from is `sequence_default`, `profile_default`, `removed_by_profile` or
`removed_by_step` (2026-12-30)** in the API and MCP, with underscores in place of spaces, beside `profile` and
`step`. A screen writes them with spaces. *Why:* every other fixed value is written that way. `env-launch`
goes from the allowed values of `run_config.json`: nothing ever wrote it. *Part of #249.*

**Y385 – `validate` warns of a channel or pin name that looks like a range (2026-12-30),** in `channels:` of a
capability and `pins:` of a characteristic: a colon between two numbers (`CH1:4`, `Dev1/ai0:3`) or the same
letters twice with numbers (`CH1-CH4`). The warning says that it is read as one name and gives the list to
write. `J1-4` is no such case. *Why:* these were taken as one channel without a message, but each can be a real
name, such as NI's `Dev1/port0/line0:7`, so they are not refused like `CH[1:4]` (Y356). *Part of #316.*

**Y389 – An action that is rarely needed can be in the command line only (2026-12-30).** *Owner:* "infrequent
stuff can go to cli". So the MCP tool `testerkit_runs` loses `try_adding_again` and only reads; it still lists
the refused runs. `testerkit runs add-again`, the Results page and the HTTP API keep the action. *Why:* one rare
action that writes cost the whole tool its read-only mark, by which an assistant can tell that listing runs
changes nothing. *Considered:* a tool of its own for the action. *Built with #224.*

**Y395 – `context.inputs` and `context.outputs` (2026-12-30),** in place of `params`, `get_param`, `observations`
and `get_observation`, and the same on `TestVector`. Both are read-only mappings; an unknown name in brackets is
an error that names it and the closest one, and says when it is saved on the run. An old name is an error that
gives the new one. Every part of `context` that a test reads or calls is a fixture of the same name, and is the
same object; only `changed` and `last` stay on `context`. A project's own fixture of the name wins. *Why:* one
word for what the saved data calls an input and an output, and context is made up of fixtures. `limits`, the
`station` and `fixture` names and what only TesterKit used on `context` are #426.

**Y433 – The warnings of `context` suggest no name (2026-12-31).** Whoever wants to know which inputs there are
lists them, as with `list(context.inputs)`.

**Y428 – `GET /api/files` is the list of files, and `GET /api/files/content?uri=…` the file itself
(2026-12-31),** also part of it (`Range`). `/api/files/catalog` goes away, and TesterKit's own pages that link
to a file change with it.

**Y429 – A scan for instruments over HTTP is `POST /api/discover`, and a GET is answered with 405
(2026-12-31).** The MCP tool and `testerkit discover` stay as they are, and so do the requests under
`/metrics/` that read with POST, because their filters are nested. *Why:* a GET must be safe to repeat, and
this request contacts the instruments.

**Y427 – Asking for readings, steps and vectors by the values of their inputs comes after 0.8.0, as one
feature (2026-12-31).** An input set is one unique combination of input values, with its names, units and
pins; it exists only in the index and can be rebuilt from the runs. A request by values looks in the list of
input sets first and then uses their codes, so the readings need no new index; that is measured with a long
list before building. Steps and vectors get the same filter, which needs their code saved also for a vector
that ended before its first reading. `input_set_code` stays, for links and charts. Open: what happens when
the same input was saved in different units. *Not built yet: #440.*
