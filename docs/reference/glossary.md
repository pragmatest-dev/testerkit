# Glossary

What each word means in TesterKit, and the page that explains it.

## Words

### Words with two meanings

| Word | In TesterKit | Elsewhere |
|---|---|---|
| channel | a [recorded signal](../data/channels.md) | an input or output of an instrument, called the instrument channel here |
| conditions | what a reading was [taken under](../tests/inputs-and-outputs.md), or what a [band](../limits/bands.md) depends on | in a [capability](../stations/capabilities.md), the surroundings in which a datasheet value holds |
| fixture | the [hardware](../fixtures/fixtures.md) between the unit and the instruments, also called test fixture | in pytest, a [function](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are) that prepares what a test needs |
| sequence | a [file](../sequences/sequences.md) that lists steps | the order in which something happens, such as switching supplies on |
| session | the [period](../data/sessions.md) in which a program uses TesterKit | in pytest, one start of `pytest` in one process; with several sites, there is one for each site |

### All words

| Word | Meaning | Page |
|---|---|---|
| Action | a step that runs code which does something and isn't meant to judge, such as switching a supply on | [Actions](../sequences/actions.md) |
| Address | the text a driver uses to reach an instrument, such as `TCPIP::192.168.1.102::INSTR`; the setting is `resource_name` | [Addresses](../stations/addresses.md) |
| Asset | a file about one physical item, such as the power supply with serial number `SIM-PSU-001` | [Assets](../stations/assets.md) |
| Asset utilization | the time each instrument was connected to TesterKit, compared with the other instruments | [Asset utilization](../analysis/asset-utilization.md) |
| Attempt | one time that a test with a retry runs | [Retries](../tests/retries.md) |
| Automatic answer | an answer written beside a prompt, which lets a run go on without an operator | [Automatic answers](../tests/automatic-answers.md) |
| Background service | a TesterKit process that keeps running for a while after a command or a test has ended; the commands call it a daemon | [Background services](../data/background-services.md) |
| Band | a row of a limit that applies only under stated conditions; a capability can have bands too | [Bands](../limits/bands.md) |
| Base definition | a definition that another definition builds on | [Base definitions](../configuration/base-definitions.md) |
| Bench session | a connection from your own Python code to the instruments of a station, without a test | [Bench sessions](../runs/bench-sessions.md) |
| Calibration record | the entry that says when an instrument was last calibrated and when it is due again | [Calibration](../stations/calibration.md) |
| Called sequence | a sequence that another sequence runs as one of its steps | [Called sequences](../sequences/called-sequences.md) |
| Capability | one thing an instrument can measure or supply, such as measuring DC voltage up to 1000 V | [Capabilities](../stations/capabilities.md) |
| Channel | a named signal over time, such as `dmm.voltage` | [Channels](../data/channels.md) |
| Characteristic | one specified property of a part, such as an output of 3.3 V ± 2 % at the pin `TP_VOUT` | [Characteristics](../parts/characteristics.md) |
| Comparable | said of two readings that are the same measurement, taken under the same conditions | [Comparable results](../analysis/comparable-results.md) |
| Comparator | the rule a limit uses to compare a reading, such as `LT`, less than `high` | [Comparators](../limits/comparators.md) |
| Condition | a named value that a reading depends on or was taken under, such as `temperature` | [Condition names](../limits/condition-names.md) |
| Connection | a statement that one pin of the unit under test is wired to one instrument | [Connections](../fixtures/connections.md) |
| Context | what a test can ask about right now: the unit, the station, the conditions and the limits that apply | [Context](../tests/context.md) |
| Data directory | the folder where TesterKit saves its data | [Data directory](../data/data-directory.md) |
| Defect rate | the number of failures per million chances to fail | [Defect rates](../analysis/defect-rates.md) |
| Definition | a file that describes a design, such as a model of power supply or the instruments a bench is built with | [Definitions and assets](../configuration/definitions-and-assets.md) |
| Dependency | a statement that a step runs only if an earlier step of the same sequence succeeded | [Dependencies](../sequences/dependencies.md) |
| Diagnosis | the evidence TesterKit collects around a failed reading | [Diagnosis](../analysis/diagnosis.md) |
| Driver | the Python class that talks to an instrument, which you bring | [Drivers](../stations/drivers.md) |
| Event | one entry in TesterKit's record of what happened, with the time it happened | [Events](../data/events.md) |
| File | data saved during a test in a format of its own, such as a photo of the board | [Files](../data/files.md) |
| Guardband | a margin that makes a limit tighter than the specification, to allow for measurement error | [Guardbands](../limits/guardbands.md) |
| Identity check | a comparison of what an instrument says about itself with what your files say should be there | [Identity checks](../stations/identity-checks.md) |
| Input | a condition a reading was taken under, such as 5 V applied to a board | [Inputs and outputs](../tests/inputs-and-outputs.md) |
| Instrument | a device that a test uses, such as a power supply or a multimeter | [Instruments](../stations/instruments.md) |
| Instrument channel | an input or output of an instrument, such as channel 1 of an oscilloscope | [Channels](../data/channels.md) |
| Instrument definition | a file that describes one model of instrument, and what it can measure or supply | [Instrument definitions](../stations/instrument-definitions.md) |
| Launch request | the set of choices that starts a run from outside the terminal | [Launch requests](../runs/launch-requests.md) |
| Limit | what a reading is compared with to decide whether it passes, such as 3.2 to 3.4 V | [Limits](../limits/limits.md) |
| Limit function | a Python function that returns the limit for a reading | [Limit functions](../limits/limit-functions.md) |
| Mark | a label that pytest attaches to a test, such as `slow` | [Marks](../sequences/marks.md) |
| Matching | the comparison of what a part needs with what a station's instruments can do | [Matching](../stations/matching.md) |
| MCP server | the program that gives an AI assistant TesterKit's tools | [MCP server](../ai-agents/mcp-server.md) |
| Measurement | a number saved under a name, with its outcome and, when given, its unit and limit | [Measurements](../tests/measurements.md) |
| Metric | a number calculated from many saved runs | [Metrics](../analysis/metrics.md) |
| Mock | a simulated instrument: an object that takes the place of a driver and returns the values you gave it | [Mocks](../stations/mocks.md) |
| Outcome | the word TesterKit saves for how a test ended, such as `failed` or `errored` | [Outcomes](../runs/outcomes.md) |
| Output | another value the test records without a limit, such as a room temperature or a waveform | [Inputs and outputs](../tests/inputs-and-outputs.md) |
| Parameter | a named value that a sequence gives to its steps | [Parameters](../sequences/parameters.md) |
| Pareto | a list of what failed, most failures first | [Pareto](../analysis/pareto.md) |
| Part | a product you test, described in one YAML file in the folder `parts/` | [Parts](../parts/parts.md) |
| Phase | the stage of testing a product is in, such as validation or production | [Phases](../profiles/phases.md) |
| Pin | a point of the unit that you measure or drive, such as the test point TP2 | [Pins](../parts/pins.md) |
| Policy | one thing a phase requires of every run, such as a known serial number | [Policies](../profiles/policies.md) |
| Process capability | a comparison of how much a reading varies from unit to unit with the room its limits leave; Ppk and Pp are its numbers | [Process capability](../analysis/process-capability.md) |
| Profile | a named set of settings for running a sequence in one situation | [Profiles](../profiles/profiles.md) |
| Project | a folder with a file named `testerkit.yaml` at its top | [Projects](../configuration/projects.md) |
| Prompt | a question or an instruction that a test run shows to the operator | [Prompts](../tests/prompts.md) |
| pytest fixture | a function that prepares what a test needs, for example a connected multimeter | [Fixtures](../fixtures/fixtures.md) |
| Reading | a value that was measured, before or after it is saved as a measurement | [Measurements](../tests/measurements.md) |
| Recorded driver call | a reading or a setting that TesterKit saves by itself when a test calls the driver | [Recorded driver calls](../stations/recorded-calls.md) |
| Refused run | a saved run that TesterKit can't add to its lists, for example because its file is damaged | [Refused runs](../data/refused-runs.md) |
| Rehearsal | a run that is held to the policies of a phase, but is saved as `development` | [Rehearsals](../profiles/rehearsals.md) |
| Required input | a value your project asks for when a run starts, such as a work order | [Required inputs](../runs/required-inputs.md) |
| Reservation | the right of one test to use an instrument until that test has finished | [Reservation](../stations/reservation.md) |
| Results client | a Python class that saves the run of another program | [Results client](../integrations/results-client.md) |
| Retest rate | the share of units that were run more than once | [Retest rate](../analysis/retest-rate.md) |
| Retry | a setting that runs a test again when it went wrong | [Retries](../tests/retries.md) |
| Role | the name a test uses for an instrument on the bench, such as `dmm` | [Roles](../stations/roles.md) |
| Route | the path through a switch that connects an instrument to a pin | [Routes](../fixtures/routes.md) |
| Run | the results of testing one unit once | [Runs](../runs/runs.md) |
| Run configuration | a file that names the files and settings a run was made with | [Run configuration](../data/run-configuration.md) |
| Sample | one saved value of a channel | [Channels](../data/channels.md) |
| Sequence | an ordered list of steps for one test run, written in a YAML file | [Sequences](../sequences/sequences.md) |
| Session | the period from when a program starts using TesterKit until it finishes, such as one start of `pytest` | [Sessions](../data/sessions.md) |
| Setup and cleanup | two lists of steps in a sequence, before and after its tests | [Setup and cleanup](../sequences/setup-and-cleanup.md) |
| Shared instrument | an instrument that several sites use in the same launch | [Shared instruments](../fixtures/shared-instruments.md) |
| Signal group | a set of pins that belong together as a bus, such as the data and clock lines of an I2C interface | [Signal groups](../parts/signal-groups.md) |
| Site | a position for one unit on a test fixture | [Sites](../fixtures/sites.md) |
| Skill | a folder of instructions that an AI assistant reads when a task calls for it | [Skills](../ai-agents/skills.md) |
| Skip | a step left out of a run on purpose | [Skips](../sequences/skips.md) |
| Spec limit | a limit that takes its value from the part | [Spec limits](../limits/spec-limits.md) |
| Station | a test bench: a computer and the instruments it controls | [Stations](../stations/stations.md) |
| Step | one entry in a sequence, such as "check the 3.3 V rail" | [Steps](../sequences/steps.md) |
| Step selection | running only some steps of a sequence, chosen on the command line | [Step selection](../sequences/step-selection.md) |
| Store | a folder in the data directory that holds one kind of data: runs, events, channels or files | [Data stores](../data/data-stores.md) |
| Stream | one signal path within a channel name | [Channels](../data/channels.md#stream-identity) |
| Sweep | running a test under several conditions, such as input voltages and load currents | [Sweeps](../tests/sweeps.md) |
| Test | a Python function that pytest finds and runs | [Tests](../tests/tests.md) |
| Test fixture | the hardware between the unit under test and the instruments, such as a board with spring pins | [Fixtures](../fixtures/fixtures.md) |
| Time loss | the test time spent on runs that failed or errored | [Time loss](../analysis/time-loss.md) |
| Timeout | the longest time a step may take | [Timeouts](../sequences/timeouts.md) |
| Tolerance | how far a reading may be from a nominal value, such as 3.3 V ± 2 % | [Tolerances](../limits/tolerances.md) |
| Traceability | what a saved run says about how a reading was made | [Traceability](../data/traceability.md) |
| Unit | the symbol that says what a number is in, such as `V`; also short for unit under test | [Units](../limits/units.md) |
| UUT | unit under test, the one board or product that is tested | [Unit identity](../runs/unit-identity.md) |
| UUT driver | the Python class that talks to the unit under test itself | [UUT drivers](../parts/uut-drivers.md) |
| Vector | one set of conditions a step ran under | [Data model](../data/data-model.md#vector) |
| Waveform | a list of samples taken at a fixed time interval | [Waveforms](../tests/waveforms.md) |
| Yield | the share of units, or of runs, that passed | [Yield](../analysis/yield.md) |
