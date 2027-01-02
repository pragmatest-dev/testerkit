# Use VS Code

At the end, you run and debug tests and [sequence](../sequences/sequences.md) steps in VS Code. You need a [project](../configuration/projects.md), and Microsoft's Python extension with the project's Python selected.

## Test Explorer

Open the project folder itself, the one with `testerkit.yaml`. A project made with `testerkit init` already has the settings that turn on pytest. In another project, the TesterKit extension adds them, if there is a `tests` folder and you haven't chosen a test setup yourself. Without the extension, add them to `.vscode/settings.json`:

```json
{
  "python.testing.pytestEnabled": true,
  "python.testing.pytestArgs": ["tests"]
}
```

The Testing view then lists your tests, and a click runs one.

**A click uses the real instruments of your default station,** unless the project says otherwise. To replace them with [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values, add `mock_instruments` to `testerkit.yaml`:

```yaml
# testerkit.yaml
name: board_check
mock_instruments: true
```

The runs are saved like those from the command line, but without a serial number, because VS Code doesn't give one.

## Sequence steps

If `testerkit.yaml` names a `default_sequence`, the Testing view lists the steps of that sequence in place of the test functions. This is the list for a sequence `rail` with a sweep:

```text
sequences
  rail.yaml
    power_on
    rail_within_spec
    rail_across_input[vin=4.5]
    rail_across_input[vin=5.0]
    rail_across_input[vin=5.5]
    power_off
```

- **Running one step also runs the sequence's setup and cleanup,** here `power_on` and `power_off`. The limits of the sequence apply. [Step selection](../sequences/step-selection.md) describes this.
- **A test that is in no step isn't listed.** Add a step for it, or run it in a terminal with `--no-sequence`.
- **To list another sequence,** put its file in `pytestArgs` in place of `tests`, such as `"sequences/rail.yaml"`. The folder `sequences` alone lists nothing.

Without a `default_sequence`, the view lists the test functions, and they run without the settings of any sequence.

## Retried tests

VS Code shows the final attempt of a [retried](../tests/retries.md) test. One that failed first and then passed is shown as passed, as pytest and the saved run have it. `testerkit show <run id>` lists every attempt.

## File completion

With the YAML extension, VS Code suggests the settings in TesterKit's files and marks wrong ones. `testerkit init` sets this up. [Editor support](../configuration/editor-support.md) does it for an existing project.

## Debugger

Set a breakpoint in a test or a driver, and choose **Debug Test** on the test or step in the Testing view.

**An output that a step switched on stays on while you are stopped.** The step's [`timeout_seconds`](../sequences/timeouts.md) doesn't end it while the debugger is attached. In a sequence, the cleanup steps also run when you quit the debugger with `q` at a `(Pdb)` prompt; [Debug a test](../tests/debug-a-test.md#debugger-exit) lists what each way of leaving does.

The TesterKit extension adds **Run step** and **Debug** above each step of a sequence file, and a list of the project's runs. Runs of other projects in the same results folder are left out; **All Runs** opens the [Results page](../operator-ui/results.md) with all of them. Pages that open in VS Code are light or dark as your VS Code theme is, unless you choose [Light or Dark](../operator-ui/tour.md#screens) in the page. A project is known by its `name` in `testerkit.yaml` and its git repository; its worktrees and branches count as the same project. Set **Part** and **UUT** in its **Run** section to repeat a test on the same unit without typing its part number and serial number. Only development runs keep the serial number. Runs in any other phase ask for it each time, and a run on a fixture with several sites asks for each site's. It also gives Copilot TesterKit's [tools](../ai-agents/mcp-server.md), in VS Code 1.101 or later. **Set Up AI Assistant**, in the **…** menu of its **Run** and **Project** sections, adds the [skills](../ai-agents/skills.md) that tell Copilot when to use them, and sets up other assistants. The same menu updates TesterKit. In a folder without a `testerkit.yaml`, **Create Project** makes one as [`testerkit init`](../reference/cli.md#testerkit-init) does, blank or with an example test, and asks which assistant to set up. The extension needs TesterKit 0.8.0 or later. Build it from a copy of the [TesterKit repository](https://github.com/pragmatest-dev/testerkit/tree/main/editors/vscode), with Node.js 22 or later installed:

```bash
cd editors/vscode
npx @vscode/vsce package --skip-license
```

**The extension was tried on Linux only so far.** On Windows or macOS, first check without a unit that **Stop** runs your cleanup steps.

Then run **Extensions: Install from VSIX...** in VS Code, and choose the `.vsix` file this made.

## Related pages

- [Debug a test](../tests/debug-a-test.md): one step, a breakpoint, and reading an instrument by hand.
- [Editor support](../configuration/editor-support.md): completion in VS Code and other editors.
- [Step selection](../sequences/step-selection.md): run part of a sequence.
