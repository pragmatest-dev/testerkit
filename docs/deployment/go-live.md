# Go live

At the end of this page, a bench is ready to test its first production unit. You need a project whose tests pass on that bench. Each line below links to the page that shows how to do it.

## Checklist

Go through the sections in this order, because a rehearsal needs the project and the bench. It powers the real instruments and the real board.

| Section | Done when |
|---|---|
| [Project](#project) | `testerkit validate` ends with `0 failed` |
| [Bench](#bench) | `testerkit station check` names this bench and reports every instrument |
| [Rehearsal](#rehearsal) | the production run passes as a rehearsal |
| [Operators](#operators) | an operator has tested one board without help |
| [Data](#data) | a backup has been restored once |

## Project

- The [phase](../profiles/set-up-a-phase.md), the stage of testing the runs are saved as, is declared with the policies you want.
- A [profile](../profiles/write-a-profile.md) for the line names the phase, the sequence, the station and the limits.
- The run asks for what you want to know about each unit, such as the operator and the work order: [required inputs](../runs/required-inputs.md).
- The [sequence switches every output off](../sequences/setup-and-cleanup.md) in its cleanup steps.

[Production setup](../profiles/production-setup.md) goes through these settings with an example.

## Bench

- The computer has the project, with the versions it was tested with: [Set up a station PC](station-pc.md).
- The [station file](../stations/set-up-a-station.md) or the bench's asset has this computer's name. Without it, a run can use the addresses of another bench.
- Every instrument answers and is the expected one: [station check](../stations/set-up-a-station.md#station-check).
- Every instrument has a [calibration date](../stations/track-calibration.md).
- People and equipment are protected in hardware. [TesterKit is not a safety device](../runs/stop-a-run.md).

## Rehearsal

- All files are committed, including those the bench setup wrote.
- A [rehearsal](../profiles/rehearsals.md) passes with a real board on this bench.

## Operators

- The [operator screens](../operator-ui/operator-guide.md) are open at the bench, and the operator can start a run there.
- Operators know where the unit's [serial number](../runs/unit-identity.md) comes from. TesterKit accepts a scan of the wrong label, because it doesn't check the format.
- They can [answer a prompt](../runs/answer-a-prompt.md).
- They know [how to stop a run](../runs/stop-a-run.md) and that closing the browser tab doesn't stop it.
- They know the [outcomes](../runs/outcomes.md). After `aborted`, an output can still be on.

## Data

- You know which [folder](../data/data-directory.md) the results go to. Without `data_dir` in `testerkit.yaml`, it belongs to the user account that runs the tests, so use one account for all of them.
- The folder is [backed up](../data/manage-data.md#backup), and you have restored a copy once.
- You decided how long to keep results, and [prune](../data/manage-data.md#pruning) older ones if the disk is small.
- You can [find a unit's runs](../data/trace-a-unit.md) by its serial number, for example with `testerkit runs --uut-serial-number SN001`.

## Related pages

- [Upgrade TesterKit](upgrades.md): change the version on a bench that is in use.
- [Troubleshooting](troubleshooting.md): what to do when a run doesn't start or is missing.
- [Check line health](../analysis/check-line-health.md): follow the results once the line runs.
