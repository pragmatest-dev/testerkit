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
*Why (owner):* "naming and consistency is so important to a good framework". Not built yet: #238.

**Y352 – One table of names for 0.8.0 (2026-12-29).** The owner approved it as a whole. *Not built yet.*

| Before | Now | Issue |
|---|---|---|
| `--uut-serial`, `--uut-serials`, `--fixture-serial`, `--station-serial`, and their variables | `--uut-serial-number`, `--uut-serial-numbers`, `--fixture-serial-number`, `--station-serial-number` | #229 |
| `fixture check --station --part` | `--station-definition --part-definition` | |
| `connector_pin:` (a map) | `connector_pins:` | #316 |
| `dimensions:` in `testerkit.yaml` | `condition_names:` | #234 |
| a time without its unit in the name, such as `delay`, `push_max_wait`, `duration_s` | ends in `_seconds` | |
| `testerkit new-test` | `testerkit test new` | |
| `testerkit daemon` | `testerkit services` | #300 |
| `metrics summary`, on every surface | `metrics yield` | #248 |
| `git_commit` with `-dirty` | the bare commit, and a yes/no `git_modified` | #68 |
| `source_method` of a channel | `driver_method` | #231 |
| `list`, `dict` in runs; `array:float`, `struct` in channels | `array`, `record` in both | #245 |
| `site`, `error_message` in some events | `site_index`, `message` | |
| `due_date`, `last_cal` in Python | `cal_due`, `cal_last` | |
| `channel.checkpoint`, `file.checkpoint` | `channel.checkpointed`, `file.checkpointed` | #243 |
| `never_ran`, "Waiting" | `not_run`, `pending` | #247 |
| `sequence default`; `OK`, `FAIL` of `validate` | `sequence_default`; `passed`, `failed` | #249 |
| `require_unit_serial`, `require_fixture_serial`, `require_spec_links` (Y270) | `require_uut_serial_number`, `require_fixture_serial_number`, `require_characteristics` | #285 |

An old option, command or setting is an error that gives the new name. Results saved by 0.7.0 or newer still
open (Y272). *Why `condition_names` and not `conditions`:* `conditions:` in an instrument file holds the
ranges in which an accuracy holds; one key would have two meanings. *Why the long serial options:* part and lot
number were long already. *Replaces* the short serial options that Y36 and Y278 allowed, and three names of Y270.

**Y278 – Python uses the names of the saved data,** in queries and when it saves a run:
`list_recent(uut_serial_number="SN001")`, not `serial=`. The same holds for part, lot, station, profile,
sequence and `test_phase` (Y35). An old name is an error that gives the new one. Options of `pytest`
may stay shorter (Y36). *Why:* the name you see in a result is the name you filter by. Not built yet:
#229, #230, #236.

**Y282 – An agent that starts a run lists the values it only passes on:** `"relayed": ["uut_serial_number"]`,
by the names in the request. Those are saved as `agent_relayed`, every other value it sends as `agent`
(Y280). The list is required as soon as the agent sends such a value, and it can be empty; without it the
start is refused, and the message says what to add. *Why:* a forgotten mark must never claim that a
person gave a value.
