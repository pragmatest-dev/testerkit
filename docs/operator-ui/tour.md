# Operator UI

The operator UI is a set of browser screens for starting tests, answering their questions and reading the results.

## Server

In the [project](../configuration/projects.md) folder, run this and open the address it prints:

```bash
testerkit serve
```

```text
testerkit: stopping serve stops its runs and waits for their cleanup
NiceGUI ready to go on http://127.0.0.1:8000
```

Ctrl+C in that terminal stops the server and the runs started from it.

## Screens

![The operator UI: the sidebar with the groups of screens, a running test and the bell at the top right, and the Dashboard](../_assets/operator-ui/tour.png)

The top bar shows the project's [git branch](editing.md#another-git-branch) beside the name. The lists of stations, parts, fixtures, instruments, tests, sequences and profiles follow the project's files: an open list is drawn again when a file changes, and keeps your filter and sorting.

The top right shows what goes on now. While tests of the project run, wherever they were started, their number is there, such as **2 running**. A click lists them, those that wait for an answer first. The bell beside it lists the open questions.

The sidebar has these groups:

**Navigation**: start tests and read results.

- [Dashboard](dashboard.md): stations and the latest runs.
- [Launch](launch.md): start a run, which opens its [run page](run-page.md).
- [Results](results.md): the list of runs. Each opens its [run page](run-page.md).
- [Metrics](metrics.md): yield, failures and time.
- [Measurements](measurements.md): one measurement across runs.

**Data stores**: what the runs recorded.

- [Events](events.md): everything that happened, in order.
- [Channels](channels.md): recorded signals.
- [Files](files.md): saved pictures, logs and data.

**Configuration**: the project's files.

- [System designer](designer.md): draw the wiring between a part and a station (experimental).
- [Stations](stations.md), [Parts](parts.md), [Fixtures](fixtures.md), [Instruments](instruments.md), [UUTs](uuts.md), [Tests](tests.md), [Sequences](sequences.md), [Profiles](profiles.md): the project's setup.
- [Project](project-settings.md): the settings of the whole project, `testerkit.yaml`.

**DOCUMENTATION**: these pages.

The sidebar marks the section of the page you are on. In a window 1180 pixels wide or narrower it is folded away, and the menu button at the top left opens it. Many files can be [changed in the browser](editing.md).

The last line of the sidebar switches between light and dark: **Device** follows the setting of your computer or phone, **Light** and **Dark** stay as chosen. It starts on **Light**. In a tab of the [VS Code extension](../integrations/vs-code.md), **Device** follows the VS Code theme, and a page starts on it; another choice lasts until VS Code closes. A browser remembers the choice, so each computer has its own, and nothing is saved in the project. Reports and their PDFs are always light, and a dark page turns light while it prints.

## File status

The lists under **Configuration** use the same words:

- **Configured**: the project has a file for this entry.
- **Observed**: saved runs name it, but the project has no file for it. It has no page to open.
- **Error**: its file doesn't load. The row names the problem.

Where a list has the choices **All**, **Configured** and **Observed**, the address keeps your choice. **⚠ 1 with problems** beside the title counts the files that don't load. Click it to show only those.

## Related pages

- [Operator guide](operator-guide.md): test one unit, from start to result.
- [Custom pages](custom-pages.md): add a screen of your own.
