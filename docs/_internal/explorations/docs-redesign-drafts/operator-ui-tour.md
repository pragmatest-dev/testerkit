# Operator UI tour

TesterKit comes with a set of screens that run in a web browser. Operators start tests and read results there. Engineers also use them to see yield and to look at stations and sequences. This page says what each screen is for.

> **Draft note, remove before publishing.** Opened on 0.7.2 (main `87c5dabd`), 2026-12-23; Results and Launch Test again on main `e48fa091`. Screenshots to be added.

## Open it

```bash
testerkit serve
```

Run it in your project folder and open `http://localhost:8000`. By default only this PC can open it, and there is no login. See [Who can reach TesterKit](who-can-reach-testerkit.md).

## Run something

| Screen | Use it to |
|---|---|
| **Dashboard** | See each station and the ten most recent runs. **Start Test** on a station opens the launch form for it |
| **Launch Test** | Start a run. See [Launch a test](launch-a-test.md) |
| **Active Tests** | Return to a run in progress. It is in the sidebar only while something runs, and counts the prompts waiting for an answer |

## Read results

| Screen | Use it to |
|---|---|
| **Results** | Find a run and open it. See [Find and read a run](../analyze-results/find-and-read-a-run.md) |
| **Metrics** | See yield, the most common failures, Ppk, retests, lost time and how much each instrument is used. See [Yield and metrics](../analyze-results/yield-and-metrics.md) |
| **Measurements** | Plot one value over many units |
| **Events** | See everything that happened, in order |
| **Channels** | See what the instruments read and were set to |
| **Files** | Open images, files and the settings saved with each run |

Metrics hides `development` runs as soon as the project has others. If a run is in Results but not in Metrics, choose its phase above the charts.

## See how the project is set up

| Screen | Use it to |
|---|---|
| **System Designer**, **Stations**, **Fixtures**, **Instruments** | See benches, wiring and instrument models |
| **Parts** | See what you test and its limits |
| **UUTs** | See every serial number tested, with its runs, passes and failures |
| **Tests**, **Sequences**, **Profiles** | See what can be run |

The files in your project stay in charge. What you save on a screen goes into them, so Git shows it as a change.

## Good to know

- **"Observed in history (no matching source)" isn't always a problem.** The Tests screen lists steps there whose names aren't test functions. Steps from a sequence, such as `output_voltage`, are listed too.
- **Filters are part of the address.** Set them, then copy the address to share the view with someone who can open the screens.
- **The screens show one project:** the folder where you started `testerkit serve`. Start a second one with another `--port`.
- **You can't stop a run here,** except by cancelling a prompt. See [Stop a run safely](stop-a-run-safely.md).

Need something else for your operators? [Build your own page](build-your-own-operator-page.md).
