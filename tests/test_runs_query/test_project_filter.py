"""The run list of one project, by its name and its repository's address (#462)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from click.testing import CliRunner
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.analysis.runs_query import RunsQuery
from testerkit.cli import main
from testerkit.client import TesterKitClient
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from testerkit.models.names_and_units import PROJECT_FOLDER_ENV
from tests.test_api.test_query_surfaces import _tool, client  # noqa: F401 - a fixture
from tests.test_read_models import _Meas, _synthetic_run

_TAG = uuid4().hex[:8]
_ALPHA, _BETA, _GAMMA = (f"{name}-{_TAG}" for name in ("alpha", "Beta", "gamma"))
_SSH = f"git@host.example:org/{_TAG}.git"
_HTTPS = f"https://someone@host.example/org/{_TAG}"
_OTHER = f"git@host.example:org/other-{_TAG}.git"

# serial suffix: day, project name, address. The runs of beta are the newest.
_SAVED = {
    "ssh": (1, _ALPHA, _SSH),
    "https": (2, _ALPHA, _HTTPS),
    "none": (3, _ALPHA, None),
    "forked": (4, _ALPHA, _OTHER),
    "nameless": (5, "", _SSH),
    "beta1": (6, _BETA, _SSH),
    "beta2": (7, _BETA, _SSH),
    "gamma": (8, _GAMMA, None),
}


def _serial(key: str) -> str:
    return f"SN-PROJECT-{_TAG}-{key}"


@pytest.fixture(scope="module")
def saved() -> None:
    store = RunStore()
    for key, (day, name, remote) in _SAVED.items():
        path, _ = _synthetic_run(
            Path("."),
            [_Meas(name="vout", value=3.3, unit="V")],
            serial=_serial(key),
            started=datetime(2003, 5, day, 12, tzinfo=UTC),
            sequence_id="rail",
            project_name=name,
            git_remote=remote,
            output_dir=resolve_data_dir() / "runs" / "test-project-filter",
        )
        store.notify_new_run(path)


def _found(**filters: Any) -> set[str]:
    # The sequence and the period keep out what else is in the shared store.
    wanted = {"sequence_id": "rail", "since": "2003-05-01", "until": "2003-05-31", **filters}
    with RunsQuery() as q:
        rows = q.list_recent(limit=50, **wanted)
        assert q.count(**wanted) == len(rows)
    prefix = _serial("")
    return {str(r.uut_serial_number).removeprefix(prefix) for r in rows}


@pytest.mark.parametrize("remote", [_SSH, _HTTPS, f"{_HTTPS}.git/"], ids=["ssh", "https", "slash"])
def test_one_project_in_two_worktrees(saved: None, remote: str) -> None:
    found = _found(project_name=_ALPHA.upper(), git_remote=remote)
    assert found == {"ssh", "https", "none"}


def test_a_name_alone_takes_every_address(saved: None) -> None:
    assert _found(project_name=_ALPHA) == {"ssh", "https", "none", "forked"}


def test_two_projects_with_a_sequence_of_one_name_in_one_repository(saved: None) -> None:
    assert _found(project_name=_BETA, git_remote=_HTTPS) == {"beta1", "beta2"}
    assert _found(project_name=[_BETA, _GAMMA]) == {"beta1", "beta2", "gamma"}


def test_an_address_alone_finds_the_project_without_a_name(saved: None) -> None:
    assert _found(git_remote=_HTTPS) == {"nameless"}
    assert _found(git_remote=f"https://host.example/org/none-{_TAG}") == set()


def test_the_filter_applies_before_the_limit(saved: None, client: Any) -> None:  # noqa: F811
    """Four runs of other projects are newer than the newest run of this one."""
    wanted = {
        "project_name": _ALPHA,
        "git_remote": _HTTPS,
        "since": "2003-05-01",
        "until": "2003-05-31",
        "limit": 2,
    }
    answer = client.get("/api/runs", params=wanted).json()
    assert [r["uut_serial_number"] for r in answer["runs"]] == [_serial("none"), _serial("https")]
    assert answer["total"] == 3
    assert _tool("testerkit_runs", wanted) == answer
    args = ["runs", "--json"]
    for name, value in wanted.items():
        args += [f"--{name.replace('_', '-')}", str(value)]
    typed = CliRunner().invoke(main, args)
    assert typed.exit_code == 0, typed.output
    assert json.loads(typed.stdout) == answer


def test_the_results_page_offers_each_project_once(saved: None) -> None:
    with RunsQuery() as q:
        names = q.distinct_filter_values()["project_name"]
    assert [n for n in names if n.lower() == _BETA.lower()] == [_BETA]
    assert "" not in names


async def test_the_results_page_takes_the_project_from_its_address(saved: None) -> None:
    main = Path(__file__).parents[1] / "test_ui" / "results_page_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open(f"/results?project_name={_GAMMA}&since=2003-05-01&until=2003-05-31")
        await user.should_see(kind=ui.table, retries=50)
        (table,) = user.find(kind=ui.table).elements
        assert [row["serial"] for row in table.rows] == [_serial("gamma")]


def test_a_client_run_is_found_by_its_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``TesterKitClient`` saves the project's name and repository, as a pytest run does."""
    name = f"client-{uuid4().hex[:8]}"
    remote = f"git@host.example:org/{name}.git"
    data_dir = resolve_data_dir()
    # A repository with no commit, written by hand: enough to have an address.
    git = tmp_path / ".git"
    (git / "objects").mkdir(parents=True)
    (git / "refs").mkdir()
    (git / "HEAD").write_text("ref: refs/heads/main\n")
    (git / "config").write_text(f'[remote "origin"]\n\turl = {remote}\n')
    (tmp_path / "testerkit.yaml").write_text(f"name: {name}\n")
    monkeypatch.delenv(PROJECT_FOLDER_ENV, raising=False)
    monkeypatch.chdir(tmp_path)

    run = TesterKitClient(data_dir=data_dir).start_run("SN-CLIENT", "bench").finish()

    address = f"https://host.example/org/{name}"
    with RunsQuery(_data_dir=data_dir) as q:
        by_name = q.list_recent(project_name=name)
        by_both = q.list_recent(project_name=name, git_remote=address)
    assert [r.run_id for r in by_name] == [str(run.run_id)]
    assert [r.run_id for r in by_both] == [str(run.run_id)]
