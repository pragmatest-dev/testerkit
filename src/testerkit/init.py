"""Project scaffolding for testerkit init.

Shared between CLI and MCP tool for consistent project initialization.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from testerkit.config_errors import ConfigError
from testerkit.models.project import PhasePolicy
from testerkit.store import load_project_file


def _sanitize_name(name: str) -> str:
    return name.replace("-", "_").replace(" ", "_")


def _resolve_project_name(path: Path) -> str:
    """Resolve project name: git remote leaf → git repo root → folder name."""
    from testerkit.execution._git import _git_repo_root, _remote_leaf_name, get_git_remote

    remote = get_git_remote(path)
    if remote:
        leaf = _remote_leaf_name(remote)
        if leaf:
            return _sanitize_name(leaf)

    root = _git_repo_root(path)
    if root:
        return _sanitize_name(root.name)

    return _sanitize_name(path.name)


def check_command(cmd: str) -> bool:
    """Check if a command is available on the system."""
    return shutil.which(cmd) is not None


TIER_CHOICES = ("bringup", "bench", "factory")

# The factory tier's phase policy: the requirements written for a production run, through the
# store with a comment on each. (The scaffold runs on mocks, so a production run does not
# start until real instruments and git are in play.)
_FACTORY_POLICIES = PhasePolicy(
    require_uut_serial_number=True,
    require_fixture_serial_number=True,
    require_calibration=True,
    require_characteristics=True,
    require_limits=True,
    require_inputs=True,
)
_FACTORY_NOTES: dict[tuple[str | int, ...], str] = {
    ("phases",): "The phases besides development, and what each requires beyond the defaults.",
    **{
        ("phases", "production", name): note
        for name, note in (
            (
                "require_uut_serial_number",
                "each unit's serial is known (reported, given, or asked)",
            ),
            (
                "require_fixture_serial_number",
                "a serialized fixture's serial is scanned or reported",
            ),
            (
                "require_calibration",
                "every real instrument has a calibration record not past due",
            ),
            ("require_characteristics", "every reading names a characteristic of the part"),
            ("require_limits", "every verify() has a limit, or an explicit null"),
            (
                "require_inputs",
                "every declared required input is recorded (flag, env var, or asked)",
            ),
        )
    },
}


# The first line of the bringup tier's conftest, by which a project of that tier is known.
_BRINGUP_CONFTEST = '''"""Bench-bringup conftest'''


def possible_tiers(path: Path) -> set[str]:
    """The tiers that the files of the project in *path* can be from, by what ``init`` writes
    for each; empty when they say nothing."""
    found: set[str] = set()
    conftest = path / "tests" / "conftest.py"
    if conftest.exists() and conftest.read_bytes().startswith(_BRINGUP_CONFTEST.encode()):
        found.add("bringup")
    starter = ("stations/starter.yaml", "fixtures/example_fixture.yaml")
    if not any((path / name).exists() for name in starter):
        return found
    scenarios = {"production", "validation", "characterization"}
    try:
        phases = set(load_project_file(path).phases)
    except ConfigError:
        return found | {"bench", "factory"}
    if scenarios <= phases:
        return found | {"factory"}
    if not phases and not any((path / "profiles" / f"{n}.yaml").exists() for n in scenarios):
        return found | {"bench"}
    return found | {"bench", "factory"}


def refuse_another_tier(path: Path, tier: str, asked: str) -> None:
    """Refuse *tier*, asked for as *asked*, in a project that clearly has another one.

    Two tiers in one project do not work together. A project whose files do not say its tier
    is not refused.

    Raises:
        ConfigError: the project in *path* has another tier.
    """
    if not (path / "testerkit.yaml").exists():
        return
    has = possible_tiers(path)
    if not has or tier in has:
        return
    raise ConfigError(
        file=path / "testerkit.yaml",
        field=asked,
        problem=(
            f"this folder already holds a TesterKit project of tier {' or '.join(sorted(has))}; "
            f"the {tier} tier was not added and nothing was changed"
        ),
        fix=(
            f"keep this project as it is, or make a {tier} project in a new folder: "
            f"testerkit init NAME --tier {tier}"
        ),
    )


def init_project(
    path: Path,
    git: bool = True,
    station: dict[str, Any] | None = None,
    starter: bool = False,
    name: str | None = None,
    tier: str | None = None,
) -> dict[str, Any]:
    """Initialize a new TesterKit project.

    Args:
        path: Directory path to initialize (must already exist).
        git: Whether to initialize a git repository.
        station: Optional station data to write.  Dict with
            ``instruments`` mapping role names to dicts with
            ``resource`` and optional ``info`` keys.
        starter: Whether to create starter example files.
            Equivalent to ``tier="bench"``.
        name: Explicit project name (from CLI arg). If None, resolves
            via git remote leaf → git root folder → directory name.
        tier: Scaffold tier (``"bringup"``, ``"bench"``, or
            ``"factory"``). ``"bringup"`` writes MagicMock fixtures in
            conftest and one test with inline limits — no station, part or
            fixture YAML. ``"bench"`` is equivalent to ``starter=True``: a
            station, part and fixture plus a swept example test and a
            one-step sequence that is the project's ``default_sequence``.
            ``"factory"`` writes everything ``"bench"`` writes plus
            ``profiles/production.yaml``, ``profiles/validation.yaml`` and
            ``profiles/characterization.yaml`` (each names its phase only).

    Returns:
        Dict with created_dirs, created_files, warnings, notes and git_initialized.
    """
    if tier is not None and tier not in TIER_CHOICES:
        raise ValueError(f"tier must be one of {TIER_CHOICES}, got {tier!r}")
    if tier in ("bench", "factory"):
        starter = True
    if wanted := tier or ("bench" if starter else None):
        refuse_another_tier(path, wanted, f"--tier {tier}" if tier else "starter files")
    created_dirs: list[str] = []
    created_files: list[str] = []
    warnings: list[str] = []

    # Create directories. Bringup tier skips station/part/fixture.
    if tier == "bringup":
        subdirs = ["tests", "reports"]
    else:
        subdirs = [
            "parts",
            "stations",
            "fixtures",
            *(["sequences"] if starter else []),
            *(["profiles"] if tier == "factory" else []),
            "tests",
            "reports",
        ]
    for subdir in subdirs:
        dir_path = path / subdir
        if not dir_path.exists():
            dir_path.mkdir()
            created_dirs.append(subdir)

    project_name = _sanitize_name(name) if name else _resolve_project_name(path)

    # Create pyproject.toml
    pyproject_path = path / "pyproject.toml"
    if not pyproject_path.exists():
        if tier == "bringup":
            pytest_section = """[tool.pytest.ini_options]
testpaths = ["tests"]
# The project root, so tests import from drivers/.
pythonpath = ["."]
python_files = ["test_*.py"]
python_functions = ["test_*"]
enable_assertion_pass_hook = true
"""
        elif starter:
            # Starter mode: include pytest defaults so users can just run "pytest"
            # The factory tier's mocks come from testerkit.yaml and the station alone: a
            # flag here would mock every run, and a production run would never start.
            addopts = "-v" if tier == "factory" else "-v --mock-instruments"
            pytest_section = f'''[tool.pytest.ini_options]
testpaths = ["tests"]
# The project root, so tests import from drivers/.
pythonpath = ["."]
python_files = ["test_*.py"]
python_functions = ["test_*"]
enable_assertion_pass_hook = true
addopts = "{addopts}"
'''
        else:
            pytest_section = """[tool.pytest.ini_options]
testpaths = ["tests"]
# The project root, so tests import from drivers/.
pythonpath = ["."]
python_files = ["test_*.py"]
python_functions = ["test_*"]
enable_assertion_pass_hook = true
"""
        pyproject_content = f'''[project]
name = "{project_name}"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "testerkit>=0.1.0",
    "pytest>=8.0",
]

{pytest_section}
[tool.uv.sources]
# Override with a local editable install during development:
# testerkit = {{ path = "../testerkit", editable = true }}
'''
        pyproject_path.write_text(pyproject_content)
        created_files.append("pyproject.toml")

    # Create conftest.py
    conftest_path = path / "tests" / "conftest.py"
    if not conftest_path.exists():
        if tier == "bringup":
            conftest_content = '''"""Bench-bringup conftest — instrument fixtures defined directly.

No station or part YAML needed. Swap ``MagicMock`` for a real driver
(PyVISA / PyMeasure / vendor lib) when you\'re ready for the bench.
Later, a ``stations/<id>.yaml`` can register the same roles and these
fixtures can go — test bodies don\'t change.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest


@pytest.fixture
def dmm() -> MagicMock:
    """Bench DMM. Replace MagicMock with a real driver."""
    inst = MagicMock()
    inst.measure_dc_voltage.return_value = 3.3
    return inst


@pytest.fixture
def psu() -> MagicMock:
    """Bench PSU. Replace MagicMock with a real driver."""
    inst = MagicMock()
    inst.measure_voltage.return_value = 5.0
    inst.measure_current.return_value = 0.1
    return inst
'''
        elif starter:
            conftest_content = '''"""pytest configuration for TesterKit tests.

Instrument fixtures (psu, dmm) are AUTO-REGISTERED from station config.
No boilerplate needed - just use them in your tests.

To customize a station instrument, wrap it in a fixture with its own name that takes the
role directly (taking the whole `instruments` dict would take every role):

    @pytest.fixture(scope="session")
    def powered_psu(psu):
        psu.set_voltage(5.0)        # custom default
        yield psu
        psu.disable_output()        # custom teardown

For PIN-BASED fixtures with traceability (measurement -> pin -> instrument):

    @pytest.fixture(scope="session")
    def output_dmm(pins):
        return pins["TP_VOUT"]  # verify(..., connection=output_dmm) saves the pin
"""
'''
        else:
            conftest_content = '''"""Pytest configuration for TesterKit tests.

The testerkit pytest plugin auto-registers fixtures for each instrument role
defined in your station config. For example, if your station has:

    instruments:
      dmm:
        definition: bench_dmm
      psu:
        definition: bench_psu

(create a definition from a shipped template, e.g.
`testerkit instrument new bench_dmm --from generic_dmm`)

Then `dmm` and `psu` fixtures are automatically available in your tests.
No manual fixture definitions needed here.

Run with --mock-instruments for hardware-free testing:

    pytest tests/ --mock-instruments --uut-serial-number=TEST001
"""

# Add project-specific fixtures below if needed.
# Do NOT define fixtures for instrument roles (dmm, psu, etc.) —
# they are auto-registered by the testerkit plugin from station config.
'''
        conftest_path.write_text(conftest_content)
        created_files.append("tests/conftest.py")

    # The starter files to write. A folder that holds a definition gets no second one: two
    # stations would stop a run. An example file goes in only with the ones it names.
    write = _starter_plan(path) if starter and tier != "bringup" else set()
    present = {name: name in write or (path / name).exists() for name in (_FIXTURE, _SEQUENCE)}

    # Create testerkit.yaml
    testerkit_yaml_path = path / "testerkit.yaml"
    if not testerkit_yaml_path.exists():
        from testerkit.models.project import ProjectConfig
        from testerkit.store import dump_yaml

        proj_data: dict[str, Any] = {"name": project_name}
        if tier == "bringup":
            # First runs stay in ``<project>/data/``; ``testerkit data
            # promote`` copies them to the global store later.
            proj_data.update({"data_dir": "data", "mock_instruments": True})
        elif starter:
            # Starter projects write to a project-local ``data/`` dir so
            # learning runs (mock instruments, example_part, etc.) don't
            # pollute the global platformdirs store users will share across
            # projects on this machine. When the user is ready, ``testerkit
            # data promote`` copies non-starter runs into the global
            # store and removes this override.
            proj_data.update(
                {
                    "data_dir": "data",
                    "mock_instruments": True,
                }
            )
            if present[_FIXTURE]:
                proj_data["default_fixture"] = "example_fixture"
            if present[_SEQUENCE]:
                proj_data["default_sequence"] = "example"
        if tier == "factory":
            proj_data["phases"] = {
                "production": _FACTORY_POLICIES,
                "validation": PhasePolicy(),
                "characterization": PhasePolicy(),
            }
        proj = ProjectConfig(**proj_data)
        # exclude_defaults: the starter only ever sets a handful of
        # user-relevant fields (name/data_dir/default_station/
        # default_fixture/mock_instruments). Dumping the full model
        # would also emit ~20 lines of internal tuning knobs
        # (channels/files/session/stream/multi_site sub-configs) the
        # starter never touches, which round-trip fine through
        # ProjectConfig's own defaults on load.
        yaml_text = dump_yaml(
            proj.model_dump(exclude_defaults=True),
            notes=_FACTORY_NOTES if tier == "factory" else None,
        )
        testerkit_yaml_path.write_text(yaml_text)
        created_files.append("testerkit.yaml")

    # Create .gitignore
    gitignore_path = path / ".gitignore"
    # Only bringup and bench write ``data_dir: data`` to testerkit.yaml.
    local_data = tier == "bringup" or starter
    if not gitignore_path.exists():
        if local_data:
            outputs_block = """# TesterKit — local outputs (kept out of version control)
#   data/    runtime parquet + event log + channels (bringup and bench
#            projects only; after `testerkit data promote` this dir is
#            no longer used)
#   reports/ generated HTML / PDF / CSV / JSON reports
data/
reports/
"""
        else:
            outputs_block = """# TesterKit — local outputs (kept out of version control)
#   reports/ generated HTML / PDF / CSV / JSON reports
reports/
"""
        gitignore_content = f"""# Python
__pycache__/
*.py[cod]
*.egg-info/
.venv/
venv/

{outputs_block}
# TesterKit — this checkout's recent prompted values (tool state, not config)
.testerkit/

# Source-of-truth TesterKit config IS in git on purpose:
#   stations/, parts/, fixtures/, tests/, instruments/, profiles/
# Do NOT add those above — losing them silently is exactly the bug
# this template used to ship.

# IDE
.idea/

# uv
.python-version
"""
        gitignore_path.write_text(gitignore_content)
        created_files.append(".gitignore")

    # Create README.md for the new project
    readme_path = path / "README.md"
    if not readme_path.exists():
        folder_rows = {
            "parts/": "part definitions (YAML)",
            "stations/": "Station configurations (YAML)",
            "fixtures/": "Test fixture definitions (YAML)",
            "sequences/": "Test sequences: which tests run, with their limits and sweeps (YAML)",
            "profiles/": "Run settings per scenario: phase, fixture, step overrides (YAML)",
            "tests/": "Test code (Python)",
            "data/": "Local test output, kept here (gitignored). `testerkit data promote` copies it to the global store.",  # noqa: E501
            "reports/": "Generated HTML / PDF / CSV / JSON reports (gitignored)",
        }
        created_folders = {f"{d}/" for d in subdirs}
        if local_data:
            created_folders.add("data/")
        folder_table = "\n".join(
            f"| `{folder}` | {desc} |"
            for folder, desc in folder_rows.items()
            if folder in created_folders
        )
        sharing_section = (
            """
## Sharing data across projects

Test runs land in this project's local `data/` folder while you're
learning. When you're ready to share data with other projects +
benches on this machine, run:

```bash
testerkit data promote
# (skips starter-example runs by default; --include-starter to bring them too)
```

This copies your real runs into the global TesterKit store
(`~/.local/share/testerkit/data/` on Linux) and removes the local
`data_dir:` override from `testerkit.yaml`. Future runs go directly
to the global store.
"""
            if local_data
            else ""
        )
        readme_content = f"""# {project_name}

A [TesterKit](https://github.com/pragmatest-dev/testerkit) hardware test project.

## Project Structure

| Folder | Contents |
|--------|----------|
{folder_table}

## Running tests

```bash
pytest                          # run the tests (mock or real per testerkit.yaml)
testerkit serve                    # operator UI at localhost:8000
testerkit runs                     # list recent runs
```
{sharing_section}"""
        readme_path.write_text(readme_content)
        created_files.append("README.md")

    # Create .vscode/ with YAML schema validation. Generates one
    # JSON schema per TesterKit config type (sequence, profile, project,
    # station, fixture, part, catalog, asset) from the
    # backing Pydantic models, plus a settings.json that wires each
    # YAML glob (tests/**, profiles/**, etc.) to the right schema —
    # users get autocomplete + inline validation in VS Code via the
    # Red Hat YAML extension as soon as they open the project.
    vscode_dir = path / ".vscode"
    settings_path = vscode_dir / "settings.json"
    import json

    from testerkit.schema_export import export_schemas, vscode_yaml_schemas

    schemas_dir = vscode_dir / "schemas"
    try:
        schema_paths = export_schemas(schemas_dir)
        # MERGE our keys into any existing settings.json rather than skipping
        # it — a template repo (e.g. testerkit-starter) or the user may already
        # ship one, and skip-if-exists would silently drop the schema + pytest
        # wiring so the VS Code Test Explorer never turns on. Every other key
        # (e.g. ``task.allowAutomaticTasks``) is preserved. yaml.schemas →
        # config-YAML autocomplete/validation; the pytest keys light up the
        # Test Explorer (testerkit tests are pytest; testerkit_sweeps fans out to
        # real parametrize items). No interpreter path — VS Code auto-detects
        # a local ``.venv`` or the Codespace's system Python.
        existing: dict[str, object] | None = {}
        settings_existed = settings_path.exists()
        if settings_existed:
            # Tolerate JSONC (VS Code allows ``//`` comments): drop whole-line
            # comments before parsing. Comments are lost on rewrite, settings
            # preserved. If it still won't parse, leave the file untouched
            # rather than clobber the user's settings.
            body = "\n".join(
                ln
                for ln in settings_path.read_text().splitlines()
                if not ln.lstrip().startswith("//")
            )
            try:
                parsed = json.loads(body) if body.strip() else {}
                existing = parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                existing = None
        if existing is None:
            warnings.append(
                ".vscode/settings.json exists but could not be parsed to merge in the "
                "schema/pytest settings — left as-is (set python.testing.pytestEnabled "
                "manually if the Test Explorer is empty)."
            )
        else:
            existing["yaml.schemas"] = vscode_yaml_schemas()
            existing["python.testing.pytestEnabled"] = True
            existing["python.testing.pytestArgs"] = ["tests"]
            vscode_dir.mkdir(exist_ok=True)
            settings_path.write_text(json.dumps(existing, indent=2) + "\n")
            if not settings_existed:
                created_files.append(".vscode/settings.json")
        for sp in schema_paths:
            created_files.append(str(sp.relative_to(path)))
    except (ImportError, OSError) as exc:
        warnings.append(f"Failed to generate VS Code YAML schemas: {exc}")

    # Write station file if instruments were discovered
    if station and station.get("instruments"):
        from testerkit.models.station import StationDefinition, StationInstrumentConfig
        from testerkit.store import dump_yaml

        stations_dir = path / "stations"
        stations_dir.mkdir(exist_ok=True)
        station_file = stations_dir / "station.yaml"
        if not station_file.exists():
            instruments = {
                role: StationInstrumentConfig(
                    type=role,
                    resource_name=data.get("resource_name"),
                )
                for role, data in station["instruments"].items()
            }
            sc = StationDefinition(
                id="station",
                name="Default Station",
                instruments=instruments,
            )
            station_file.write_text(dump_yaml(sc.model_dump(exclude_none=True)))
            created_files.append("stations/station.yaml")

    # Create starter files if requested
    if tier == "bringup":
        created_files.extend(_create_bringup_files(path))
    elif starter:
        starter_files = _create_starter_files(path, write)
        created_files.extend(starter_files)
        if tier == "factory":
            created_files.extend(_create_factory_profiles(path))

    # Initialize git repository (skip if already in a repo)
    git_initialized = False
    notes: list[str] = []
    if git and not (path / ".git").exists():
        # Under a commit hook GIT_DIR points at the repo being committed; inheriting it would
        # read, or re-initialise, that repo. LC_ALL: git's message is read below.
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {"LC_ALL": "C"}
        inside = None
        if check_command("git"):
            inside = subprocess.run(
                ["git", "rev-parse", "--show-toplevel"],
                cwd=str(path),
                capture_output=True,
                text=True,
                env=env,
            )
        if inside is None:
            warnings.append("git not found, skipping repository initialization")
        elif inside.returncode == 0:
            notes.append(
                "No git repository made: this folder is inside the repository "
                f"{inside.stdout.strip()}"
            )
        elif "not a git repository" not in inside.stderr:
            warnings.append(
                "No git repository made: git could not tell whether this folder is inside "
                f"one: {inside.stderr.strip()}"
            )
        else:
            try:
                subprocess.run(
                    ["git", "init"],
                    cwd=str(path),
                    capture_output=True,
                    check=True,
                    env=env,
                )
                git_initialized = True
            except subprocess.CalledProcessError:
                warnings.append("Failed to initialize git repository")

    return {
        "created_dirs": created_dirs,
        "created_files": created_files,
        "warnings": warnings,
        "git_initialized": git_initialized,
        "notes": notes,
    }


def get_project_contents(path: Path) -> list[dict[str, str]]:
    """List the contents of a project directory."""
    contents = []
    for item in sorted(path.iterdir()):
        if not item.name.startswith(".") or item.name == ".gitignore":
            contents.append(
                {
                    "name": item.name,
                    "type": "dir" if item.is_dir() else "file",
                }
            )
    return contents


def _create_factory_profiles(path: Path) -> list[str]:
    """Write one profile per run scenario; none is selected by default, so bare ``pytest``
    runs as in the bench tier."""
    from testerkit.models.project import ProfileConfig
    from testerkit.store import save_profile

    created: list[str] = []
    for scenario in ("production", "validation", "characterization"):
        if not (path / "profiles" / f"{scenario}.yaml").exists():
            save_profile(
                scenario,
                ProfileConfig(test_phase=scenario),
                project_root=path,
            )
            created.append(f"profiles/{scenario}.yaml")
    return created


_STATION = "stations/starter.yaml"
_PART = "parts/example_part.yaml"
_FIXTURE = "fixtures/example_fixture.yaml"
_SEQUENCE = "sequences/example.yaml"
_TEST = "tests/test_example.py"


def _starter_plan(path: Path) -> set[str]:
    """The starter files that the project in *path* still takes."""

    def free(name: str) -> bool:
        folder = path / Path(name).parent
        return not any(folder.rglob("*.yaml")) and not any(folder.rglob("*.yml"))

    def there(name: str) -> bool:
        return name in plan or (path / name).exists()

    plan = {name for name in (_STATION, _PART) if free(name)}
    if free(_FIXTURE) and there(_STATION) and there(_PART):
        plan.add(_FIXTURE)
    if there(_FIXTURE):
        if not (path / _TEST).exists():
            plan.add(_TEST)
        if free(_SEQUENCE):
            plan.add(_SEQUENCE)
    return plan


def _create_starter_files(path: Path, write: set[str]) -> list[str]:
    """Create starter example files for a new project.

    Args:
        path: Project root directory.
        write: The starter files to write (:func:`_starter_plan`).

    Returns:
        List of created file paths (relative to project root).
    """
    from testerkit.models.sequence import SequenceConfig, TestStepConfig
    from testerkit.store import copy_instrument_template, dump_yaml, save_sequence

    created_files: list[str] = []

    # Create stations/starter.yaml
    station_file = path / _STATION
    if _STATION in write:
        station_content = {
            "name": "Starter Station",
            "description": "Auto-generated starter station with mock instruments",
            "instruments": {
                "psu": {
                    "type": "psu",
                    "definition": "generic_psu",
                    "mock": True,
                    "mock_config": {
                        "set_voltage": None,
                        "enable_output": None,
                        "measure_voltage": 5.0,
                        "measure_current": 0.25,
                    },
                },
                "dmm": {
                    "type": "dmm",
                    "definition": "generic_dmm",
                    "mock": True,
                    "mock_config": {
                        "measure_dc_voltage": 3.3,
                    },
                },
            },
        }
        comment_header = (
            "# Starter station — mock instruments for getting started.\n"
            "#\n"
            "# To connect real instruments:\n"
            "#   1. testerkit discover           — find instruments on your bench\n"
            "#   2. testerkit station setup      — create a real station config\n"
            "#   3. Keep mock_config sections — they're used by --mock-instruments for CI\n"
            "#\n"
            "# See: testerkit docs show stations/set-up-a-station\n\n"
        )
        station_file.write_text(comment_header + dump_yaml(station_content))
        created_files.append("stations/starter.yaml")
        for template in ("generic_psu", "generic_dmm"):
            if not (path / "instruments" / f"{template}.yaml").exists():
                copied = copy_instrument_template(template, project_root=path)
                created_files.append(str(copied.relative_to(path)))

    # Create parts/example_part.yaml
    part_file = path / _PART
    if _PART in write:
        part_content = {
            "name": "Example Part",
            "pins": {
                "TP_VOUT": {
                    "designator": "TP1",
                    "net": "VOUT_3V3",
                    "type": "signal",
                },
            },
            "characteristics": {
                "output_voltage": {
                    "function": "dc_voltage",
                    "direction": "output",
                    "unit": "V",
                    "pin": "TP_VOUT",
                    "bands": [
                        {
                            "nominal": 3.3,
                            "accuracy": {
                                "pct_reading": 2.0,
                            },
                        },
                    ],
                },
            },
        }
        part_file.write_text(dump_yaml(part_content))
        created_files.append("parts/example_part.yaml")

    # Create fixtures/example_fixture.yaml
    fixture_file = path / _FIXTURE
    if _FIXTURE in write:
        fixture_content = {
            "name": "Example Fixture",
            "description": "Maps UUT pins to station instrument channels",
            "parts": ["example_part"],
            "connections": {
                "vout_measure": {
                    "uut_pin": "TP_VOUT",
                    "instrument_role": "dmm",
                    "instrument_channel": "1",
                    "instrument_terminal": "hi",
                    "function": "dc_voltage",
                    "description": "Output voltage at TP_VOUT",
                },
            },
        }
        comment_header = (
            "# Example fixture — wires UUT pins through station instrument\n"
            "# channels. Each connection is named by its key, with a uut_pin\n"
            "# (matches a pin in the active part YAML) and an instrument_role\n"
            "# (matches a key in the active station's instruments: dict).\n"
            "#\n"
            "# Tests loop over ``connections.for_characteristic(...)`` and read each\n"
            "# connection's\n"
            "# instrument at its channel:\n"
            "#   connection.instrument.measure_dc_voltage(connection.instrument_channel)\n\n"
        )
        fixture_file.write_text(comment_header + dump_yaml(fixture_content))
        created_files.append("fixtures/example_fixture.yaml")

    # Create sequences/example.yaml
    if _SEQUENCE in write:
        save_sequence(
            SequenceConfig.model_validate(
                {
                    "id": "example",
                    "steps": [
                        TestStepConfig(
                            name="output_voltage",
                            test="tests/test_example.py::test_output_voltage",
                        )
                    ],
                }
            ),
            project_root=path,
        )
        created_files.append("sequences/example.yaml")

    # Create tests/test_example.py
    test_file = path / _TEST
    if _TEST in write:
        test_content = '''"""Verify a 3.3 V rail across a range of input voltages.

``testerkit_sweeps`` fans this test out at collection into one runnable item
per input voltage — ``test_output_voltage[3.3]`` / ``[5.0]`` / ``[5.5]`` in
the VSCode Test Explorer, and one measurement row per vector in the
results. Each ``vin`` value is recorded as that vector's input condition;
the pass/fail band comes from the ``output_voltage`` characteristic in
parts/example_part.yaml (3.3 V ± 2%), so no limit is hardcoded here.

Run with: pytest  (defaults live in pyproject.toml).
``psu`` comes from the station config; ``connections`` and ``verify`` are
provided by the TesterKit pytest plugin. The fixture file says which
instrument and channel are wired to the output.
"""

import pytest


@pytest.mark.testerkit_sweeps([{"vin": [3.3, 5.0, 5.5]}])
@pytest.mark.testerkit_limits(output_voltage={"characteristic": "output_voltage"})
def test_output_voltage(connections, psu, verify, vin: float) -> None:
    """Drive the input rail to ``vin``; confirm the 3.3 V output holds within spec."""
    psu.set_voltage(vin)
    psu.enable_output()
    for connection in connections.for_characteristic("output_voltage"):
        reading = connection.instrument.measure_dc_voltage(connection.instrument_channel)
        verify("output_voltage", float(reading))
'''
        test_file.write_text(test_content)
        created_files.append("tests/test_example.py")

    return created_files


def _create_bringup_files(path: Path) -> list[str]:
    """Create the bringup scaffold: one test with inline limits, no YAML layers.

    The conftest (mock instrument fixtures) and ``testerkit.yaml`` are written
    by the main ``init_project`` flow; this function only adds the test.
    """
    created_files: list[str] = []

    test_file = path / "tests" / "test_example.py"
    if not test_file.exists():
        test_file.write_text('''"""One test for a brand-new board.

The limit lives on the test as an inline marker, so no station, part or
fixture file is needed. ``dmm`` comes from ``conftest.py``.

Run::

    pytest -v
"""

from __future__ import annotations

import pytest


@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "nominal": 3.3, "unit": "V"})
def test_rail_within_spec(dmm, verify) -> None:
    """``verify`` looks up the ``v_rail`` limit by name."""
    verify("v_rail", float(dmm.measure_dc_voltage()))
''')
        created_files.append("tests/test_example.py")

    return created_files
