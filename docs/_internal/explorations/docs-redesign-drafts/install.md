# Install

You need Python 3.11 or newer, and about 500 MB of disk space. You don't need any hardware to begin.

> **Draft note, remove before publishing.** Checked against main `87c5dabd` (TesterKit 0.7.2), run 2026-12-23. Outputs are trimmed to the lines that matter. Installed from PyPI with pip and with uv on Linux, Python 3.12. The Windows commands were not run.

## Install TesterKit

Give each project its own [virtual environment](https://docs.python.org/3/library/venv.html#how-venvs-work), a folder that holds its packages. Then two projects can use different versions.

**Linux and macOS**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install testerkit
```

If Ubuntu or Debian says `ensurepip is not available`, run `sudo apt install python3-venv` and start again.

**Windows (PowerShell)**

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install testerkit
```

If PowerShell refuses to run the second line, allow scripts for your user once: `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser`.

**With [uv](https://docs.astral.sh/uv/getting-started/installation/)**, which can also fetch Python for you:

```bash
uv venv
uv pip install testerkit
```

pytest is installed too.

## Check that it works

```bash
testerkit --version
testerkit init my_project --tier bringup
cd my_project
pytest -v
```

```text
testerkit, version 0.7.2
...
tests/test_example.py::test_rail_within_spec PASSED                      [100%]
1 passed in 0.07s
```

The instrument in this test is simulated. If you see `command not found` instead, the virtual environment isn't active in this terminal. Run the `activate` line again.

## Connect real instruments

TesterKit uses your driver, and most drivers use [VISA](https://pyvisa.readthedocs.io/en/latest/introduction/getting.html) to reach the instrument. PyVISA is installed with TesterKit. The VISA library underneath is not. Choose one:

| | Install | Choose it when |
|---|---|---|
| Vendor library | [NI-VISA](https://www.ni.com/en/support/downloads/drivers/download.ni-visa.html), or your instrument vendor's | you use GPIB, or already have it |
| Python only | `pip install pyvisa-py` | the instruments are on the network and you can't install software on this PC |

If both are there, PyVISA uses the vendor library.

Then look for your instruments:

```bash
testerkit discover --visa
```

```text
VISA: No instruments found
```

> **This message also appears when there's no VISA library at all.** Install one before you check the cables.

An instrument with a library of its own needs no VISA. Install that library in the same environment.

## Add what you need

Extras are added in square brackets: `pip install "testerkit[pdf]"`.

| Extra | For |
|---|---|
| `pdf` | reports as PDF |
| `ni` | using NI-DAQmx devices. The NI driver has to be installed too. Finding them with `testerkit discover` [needs one more package](../set-up-the-bench/find-and-address-instruments.md#scan-the-bench). |
| `lxi` | finding network instruments with `testerkit discover` |
| `pymeasure` | the PyMeasure driver library |
| `stdf`, `hdf5`, `tdms`, `mdf4` | exporting in that format. `all-exporters` is all four. |
| `grafana` | dashboards in Grafana |

## Behind a company proxy

pip and uv read the proxy from the environment:

```bash
export HTTPS_PROXY=http://proxy.example.com:8080
```

In PowerShell: `$env:HTTPS_PROXY = "http://proxy.example.com:8080"`. See [pip's page](https://pip.pypa.io/en/stable/user_guide/#using-a-proxy-server) for passwords and certificates.

## On a computer without internet

Download the packages on another computer with the same operating system and Python version:

```bash
pip download testerkit -d wheels
```

Copy the `wheels` folder, about 140 MB, and [install from it](https://pip.pypa.io/en/stable/user_guide/#installing-from-local-packages):

```bash
pip install --no-index --find-links wheels testerkit
```

Tests, results and screens then work without a network. Only diagrams in the built-in documentation need the internet.

## Remove it

`pip uninstall testerkit`, or delete the `.venv` folder. Your results stay. To remove them too, delete [the data folder](../fundamentals/where-your-data-goes.md#find-the-folder).

## Good to know

- **Pin the version on a production station:** `pip install testerkit==0.7.2`. Every station then runs the same one, and an upgrade is your decision.
- **Install it inside the environment, not for the whole computer.** Many Linux systems refuse the second with `externally-managed-environment`.

## Open

- OPEN: Which operating systems do we promise? (docs-plan.md, question 9.) The automatic tests run on Linux only. Nobody ran the Windows and macOS lines for this draft.
- OPEN: `testerkit discover` should say when no VISA library is installed (issue 105). The warning above goes away then.

## Next

[Quickstart](quickstart.md), or [Choose your starting point](choose-your-starting-point.md) if you know what kind of project you need.
