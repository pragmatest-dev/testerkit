# Launch

The Launch Test screen starts a run from the browser. Open it at `/launch`. The form is titled **Test Configuration**.

![The launch form with a part, a station and the profile development picked, and Mock instruments checked](../_assets/operator-ui/launch.png)

## Contents

| Field | What it sets |
|---|---|
| **Part** | The product. Required if the project has part files. |
| **UUT Serial Number** | The [unit's](../runs/unit-identity.md) serial number. Without one, the run isn't listed under [UUTs](uuts.md). For a fixture with [several sites](../fixtures/sites.md) there is one field per site, under the site's name: fill in every field or none. The fixture is the profile's, else the project's `default_fixture`, else the only one that fits the part and the station. |
| **Run as** | The profile's phase, a [rehearsal](../profiles/rehearsals.md#launch-form) (a trial under that phase's policies, which doesn't count) or development. |
| **Sequence** | The [sequence](../sequences/sequences.md). Locked when the profile decides it. |
| **Test Path** | Only the tests in this folder. You can't pick a single file. |
| **Station** | The bench. Lists the stations that fit the part, and the one the run would choose. If none fits, it lists all of them and says so. |
| **Profile** | The [profile](../profiles/profiles.md) starts at the server's `TESTERKIT_TEST_PROFILE` if set, otherwise the project's default, marked **(default)**. Choose **(none)** to run without either. |
| **Mock instruments** | The instruments are [mocks](../stations/mocks.md), objects that take the place of drivers and return preset values. |
| **Operator** | Your name. |

The project's [required inputs](../runs/required-inputs.md) follow as extra fields, each marked **required** or **optional** for the run's [phase](../profiles/phases.md), with the unit of a number. A choice input is a list. A wrong value stays in its field and is named under it, such as `1,5` for a number, and so is a wrong `TESTERKIT_<NAME>` variable that the server has. **Start Test** stays off while a required input has no value or a value is wrong. An empty optional input is left out. An `operator_id` input is the **Operator** field. An input with a [picture](../tests/prompts.md#pictures) shows it under the field.

**Station** starts with the one the run would choose, and the reason, such as "Bench 01 (default_station)".

**Mock instruments** starts as the run would set it, and follows the profile until you change it. **Unchecked, the run controls the real instruments.** Checked, the unit isn't tested, and [Results](results.md#runs-with-mocks) doesn't mark the run as one with mocks.

## Actions

**Start Test** starts the run and opens its [run page](run-page.md). A choice that doesn't fit, such as a sequence that isn't the profile's, ends the launch there, with the reason on the page and the output below it.

## Filters

The address keeps part, station, profile, **Run as** and your choice for **Mock instruments**, so you can bookmark a setup. It leaves out the serial number, operator, sequence and test path.

## Empty state

With no files in the project, the lists are empty. If a file the form needs has a mistake, an error names it.

## Related pages

- [Launch requests](../runs/launch-requests.md): the same choices over HTTP and from AI tools.
- [Run a test](../runs/run-a-test.md): the same choices in the terminal.
- [Operator guide](operator-guide.md): one unit, step by step.
