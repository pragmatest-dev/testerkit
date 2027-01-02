# Naming

Read this page before you make up a name for a column, setting, option, command, event or anything else
in TesterKit. If no rule fits, ask the owner, record the rule as a [decision](decisions/README.md) and add
it here, and only then use the name.

The numbers are decisions: look in [`decisions/`](decisions/README.md) first, then in
[the old log](explorations/sequences-and-yaml.md). An issue number means that the code doesn't follow the
rule everywhere yet.

## Rules

### Saved data

| Kind of name | Rule | Right | Wrong | Decision |
|---|---|---|---|---|
| Column | Starts with the thing it describes | `step_outcome`, `uut_pin` | `outcome` | Y66, Y80 |
| Saved yes/no | Past participle for what happened to a thing; noun for what kind of thing it is; never `is_` or `has_` | `mocked`, `connected`, `run_rehearsal` | `is_rehearsal`, `run_rehearsed` | Y305 |
| Field inside a nested record | No prefix for the record's own fields; a prefix for a field about something else | `role` in `instruments`, `instrument_role` in `measurements` | `measurement_unit` in `measurements` | Y52, Y80 |
| Identifier | `_id`: generated, assigned outside TesterKit, or the name of a sequence or profile file | `run_id`, `operator_id`, `sequence_id` | `step_id` for a name a person wrote | Y36, Y80 |
| Name a person writes | `_name` | `step_name`, `station_name` | | Y76, Y80 |
| Hardware: which design | `_definition` | `station_definition` | `station_id` | Y64, Y80 |
| Hardware: which physical unit | `_serial_number` | `fixture_serial_number` | `fixture_serial` | Y64, Y80 |
| Reference to a named entry in a file | The owner, then the kind of entry, with no `_name` or `_id`. `characteristic` stands alone | `fixture_connection`, `instrument_role` | `characteristic_id` | Y77, Y80 |
| Term of the industry | Written in full | `uut_lot_number` | `uut_lot` | Y80 |
| Event | The thing, then what happened to it, in the past tense. The thing is the word in the saved data | `instrument.connected`, `step.started` | `fixture.instrument_connected`, `site.completed` | Y277, #243 |

### Files

| Kind of name | Rule | Right | Wrong | Decision |
|---|---|---|---|---|
| Policy of a phase | `require_` and the thing required | `require_calibration` | `instruments_in_calibration` | Y270, #285 |
| Key | Plural for several entries, singular for one | `prompts:` on a test, `prompt:` for a prompt step | | Y75 |
| Folder of definitions | Plural | `stations/` | | Y59, Y136 |

### Python, HTTP, MCP and commands

| Kind of name | Rule | Right | Wrong | Decision |
|---|---|---|---|---|
| Python argument | The name in the saved data | `uut_serial_number=` | `serial=` | Y278, #229, #230, #236 |
| HTTP or MCP filter | The name of the column | `station_definition` | `station` | Y208 |
| Property of `context` and `TestVector`, and its fixture | The word of the saved data | `inputs`, `outputs` | `params`, `observations` | Y395 |
| Field of a launch request | The name of the column it fills; without a column, the name of the option | `uut_lot_number`, `mock_instruments` | `lot` | Y216 |
| Filter option of `testerkit` | The name of the column | `--uut-part-number` | `--part` | Y211, Y217 |
| Command that reads what an MCP tool reads | The name of the tool | `testerkit events` for `testerkit_events` | | Y261 |
| Command group for a kind of definition | Singular, then a verb | `testerkit station list` | `testerkit stations list` | Y136 |
| `pytest` option | May be shorter than the column only when results hold one thing of that kind | `--operator`, `--uut-serial-number`, `--station-definition` | `--uut-serial`, `--station` | Y36, Y278, Y353, Y354 |
| `pytest` option that switches a default of the project off | `--no-` and the name of the option | `--no-sequence` | | Y97 |
| Environment variable for an option | `TESTERKIT_` and the option | `TESTERKIT_TEST_PHASE` | | Y87 |
| Class for a definition or an asset | The kind, then `Definition` or `Asset` | `StationDefinition`, `StationAsset` | `StationConfig` | Y65 |

Options and commands have hyphens where columns and MCP tools have underscores (Y36).

### When you rename

- An old Python argument, option or event filter is an error that gives the new name (Y217, Y277, Y278).
- Results saved by 0.7.0 or newer still open (Y272).

## Words

One word for each thing. Names that users give their own phases, steps or parts are free, and no test
checks them (Y279).

`tests/test_naming.py` reads this table. "Checked in" says where a word of "No longer used" fails a test:

- `names`: a command, option, MCP tool or parameter, HTTP path or field, or field of a settings file or
  saved record has the word as one of its parts (`dialog_id`);
- `whole names`: such a name is that word and nothing else (`max`, not `max_retries`);
- `text`: a sentence that TesterKit shows, or a docs page, skill or example;
- empty: not checked, because the word also means something else or an issue about it is open.

A word that an open issue is about is not checked until the issue is decided (#239, #240). Some old words are not
checked because they also have a good use: "stand in" as a verb, a driver's own "simulation", "added", "never ran".

| Word | Meaning | No longer used | Checked in | Decision |
|---|---|---|---|---|
| UUT | The unit being tested | | | Y66, Y80 |
| role | The name a test asks for, such as `dmm` | | | Y60 |
| type | A class of instrument | | | Y56, Y60 |
| definition | The file for one model or design | catalog_ref, family | whole names | Y60, Y64, #239 |
| asset | One physical instrument, station or fixture | | | Y59, Y60, #239 |
| resource name | The text a driver uses to reach a device | address, resource | whole names | Y57, Y102 |
| Station | The station someone set up: its name with its serial number, else the name of its file; empty without a station file | "Station" for a computer's name | | Y359, Y408 |
| Hostname | The network name of the computer that ran the run, which every run has | "Station" | | Y408 |
| mock | What a run uses in place of real hardware | mock hardware, launch with mocks | text | Y73, Y270, #233 |
| sweep | The values to loop over, as written | | | Y3 |
| vector | One combination of input values that the test plans to run, from a sweep | point | | Y3, Y11, Y426 |
| vector | As above | condition point | names, text | Y426 |
| input set | The inputs a reading was really taken with, swept or not: its saved `inputs` | | | Y426 |
| condition | One input value | | | Y426 |
| param | A value that a step gives a test | | | Y53, #234 |
| input | A value that the run records as given | | | Y53, #234 |
| output | A value that the run records without judging it, such as with `observe` | observation | names, text | Y53, Y395, #234 |
| low, high | The ends of a limit, band condition or range | min, max, lower, upper | whole names | Y22, Y24 |
| condition name | A name that a `when:` may use, listed in `condition_names:` | dimension | names | Y352, #234 |
| policy | One thing a phase asks of a run | requirement, rule | | Y260, Y270, #285 |
| prompt | A question to the operator | dialog | names, text | Y274, #228 |
| answer | The reply to a prompt | respond | names, text | Y274, #228 |
| auto answer | An answer that TesterKit gives by itself | auto-confirm, stand-in answer | names, text | Y275, #227 |
| stop | To end a run before it is finished. "Cancel" still closes a form without saving | cancel | names | Y276, #241 |
| rehearsal | A run that meets a phase's full policy but does not count | dry run, trial run, validation run | names, text | Y292, #313 |

The words for how a step or a run ended (Y75, Y218, Y238):

| Word | Meaning |
|---|---|
| passed | Judged, and nothing failed |
| failed | Measured outside a limit, or an `assert` was not met |
| errored | No verdict was possible |
| skipped | Left out, with the reason |
| done | Finished, with nothing to judge |
| terminated | Stopped, and cleanup was attempted |
| aborted | Ended without cleanup |

## Exceptions

| Name | Rule it breaks | Reason | Decision |
|---|---|---|---|
| `test_phase` | Column | `phase` alone is already a measurement function. The `phases:` block keeps its name | Y35 |
| `inputs`, `outputs`, `measurements`, `instruments` | Column | Each is a list, and its entries hold the fields | Y52, Y53 |
| `--test-profile` | `pytest` option | A `pytest` plugin already has `--profile` | Y80, #236 |
| `sequence` and `test_profile` in a launch request | Launch field | They have the names of the options, not `sequence_id` and `profile_id` | Y216, #236 |
| `spec_ref` | Reference | None recorded | Y80 |
| `main:` and `steps:` in a sequence | One word for each thing | `setup:` and `cleanup:` hold steps too, so `steps:` is odd beside them | Y259, #220 |
| Addresses of the pages in the browser | Name of the column | People read and share them, so they may be short | Y208 |
| `setup:`, `main:`, `cleanup:` | Key | Each names a group of steps, not the steps it holds | Y75, Y259 |
| `when:` | Key | It names a condition, a clause, not a collection | Y75 |
| `reserve:` in a sequence | Key | It is an instruction, like `setup:` | Y431 |
| `mock_config:` on a station's instrument | Key | It is one configuration | Y431 |
| `channels:` and `files:` in `testerkit.yaml` | Key | Each names what is set up | Y431 |
