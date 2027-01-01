"""The versions of one definition (``testerkit.config_history``).

One git repository with a history is made for the module; a test changes its own copy. The
runs are built as a run saves them, and a stand-in for the runs query hands them out.
"""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from testerkit import config_history, config_versions
from testerkit.analysis.runs_query import ConfigurationRuns, RunRow, RunsQuery
from testerkit.config_history import (
    History,
    Version,
    describe_versions,
    load_history,
    of_repository,
    reusable_text,
    version_text,
)
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from testerkit.editing import Workspace
from testerkit.execution import run_config
from testerkit.execution._git import get_git_commit, git_output
from testerkit.models.run_config import SectionKind
from tests import test_read_models
from tests.test_config_versions import _run, _write, git_in
from tests.test_read_models import _Meas, _synthetic_run

_BASE = "instruments:\n  dmm: {type: dmm, driver: drivers.DMM, resource_name: 'TCPIP::1'}\n"
_BENCH = "base: base_bench\nname: Bench\nlocation: room 1\n"
_ASSET = "station: copied\nserial_number: {}\ninstruments:\n  dmm: {{resource_name: '{}'}}\n"
_JIG = "sites:\n  - {name: left, connections: {}}\n  - {name: right, connections: {}}\n"
# Every kind that has a file, committed once: its path and its text.
_KINDS = {
    "station": ("stations/copied.yaml", "name: Copied\n" + _BASE),
    "fixture": ("fixtures/jig.yaml", _JIG + "manufacturer: a\n"),
    "part": ("parts/b.yaml", "name: B\npart_number: B\n"),
    "instrument": ("instruments/m.yaml", "type: dmm\nmanufacturer: A\nmodel: M\ndriver: d.D\n"),
    "sequence": (
        "sequences/s.yaml",
        "description: d\nsteps:\n  - name: a\n    test: tests/t.py::a\n",
    ),
    "profile": ("profiles/q.yaml", "description: d\nsteps:\n  a: {limits: {v: null}}\n"),
    "project": ("testerkit.yaml", "name: cfg-history\n"),
}


@pytest.fixture(scope="module")
def history_repository(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """``stations/old.yaml`` built on a base, renamed to ``bench.yaml``; an unrelated commit;
    a station with no base of its own, removed by the last commit."""
    folder = tmp_path_factory.mktemp("history")
    stations = folder / "stations"

    def first() -> None:
        for path, content in _KINDS.values():
            (folder / path).parent.mkdir(exist_ok=True)
            (folder / path).write_text(content)
        (folder / "assets").mkdir()
        for name, serial in (("a", "S1"), ("b", "S2")):
            (folder / "assets" / f"{name}.yaml").write_text(_ASSET.format(serial, serial))
        (folder / "shared").mkdir()
        (folder / "shared" / "linked.yaml").write_text(_BASE)
        (stations / "linked_base.yaml").symlink_to("../shared/linked.yaml")
        (stations / "linked.yaml").write_text("base: linked_base\nname: Linked\n")
        (stations / "spare.yaml").write_text("name: Spare before\nlocation: far away\n")
        (stations / "base_bench.yaml").write_text(_BASE)
        (stations / "old.yaml").write_text(_BENCH)
        (stations / "solo.yaml").write_text("name: Solo\nlocation: a\n")
        (stations / "gone.yaml").write_text("name: Gone\n")

    steps = {
        "First bench": first,
        "Move the meter": lambda: (
            (stations / "base_bench.yaml").write_text(_BASE.replace("TCPIP::1", "TCPIP::2")),
            (stations / "spare.yaml").rename(stations / "moved.yaml"),
        ),
        "Rename the bench": lambda: (stations / "old.yaml").rename(stations / "bench.yaml"),
        "A note": lambda: (
            (folder / "shared" / "linked.yaml").write_text(_BASE.replace("TCPIP::1", "TCPIP::7")),
            (stations / "spare.yaml").write_text("name: Spare\n"),
        ),
        "Room 2": lambda: (
            (stations / "bench.yaml").write_text(_BENCH.replace("room 1", "room 2")),
            (stations / "solo.yaml").write_text("name: Solo\nlocation: b\n"),
            (stations / "gone.yaml").unlink(),
        ),
    }
    git_in(folder, "init", "-q", "-b", "main")
    for number, (message, change) in enumerate(steps.items(), 1):
        change()
        day = f"2026-12-0{number}T10:00:00+00:00"
        for args in (("add", "-A"), ("commit", "-q", "--no-verify", "-m", message)):
            git_in(folder, *args, date=day)
    return folder


@pytest.fixture
def project(history_repository: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(history_repository, tmp_path / "project"))


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return tmp_path / "data"


def _commit(project: Path, back: int) -> str:
    out = git_output("rev-parse", "--short=12", f"HEAD~{back}", cwd=project)
    assert out is not None
    return out.decode().strip()


def _group(
    row: RunRow, serial: str | None = "SN1", outcome: str = "passed", **named: Any
) -> ConfigurationRuns:
    assert row.started_at is not None and row.run_id is not None
    group = ConfigurationRuns(
        config_hash=row.config_hash,
        run_config_uri=row.run_config_uri,
        git_commit=row.git_commit,
        uut_serial_number=serial,
        outcome=outcome,
        runs=1,
        first=row.started_at,
        last=row.started_at,
        run_id=row.run_id,
        session_id=row.session_id,
    )
    return group.model_copy(update=named)


@pytest.fixture
def runs(monkeypatch: pytest.MonkeyPatch) -> list[ConfigurationRuns]:
    """The groups the runs query answers with; a test adds to the list."""
    groups: list[ConfigurationRuns] = []

    class _Runs:
        def __init__(self, **_: Any) -> None: ...

        def __enter__(self) -> _Runs:
            return self

        def __exit__(self, *_: object) -> None: ...

        def index_built(self) -> bool:
            return True

        def configuration_runs(self, **_: Any) -> list[ConfigurationRuns]:
            return groups

    monkeypatch.setattr(config_history, "RunsQuery", _Runs)
    return groups


def _load(project: Path, data: Path, name: str = "bench") -> History:
    return load_history("station", name, project_dir=project, data_dir=data)


def _named(history: History) -> list[tuple[str, int, bool]]:
    return [
        (v.commit.message if v.commit else v.source, len(v.units), v.current)
        for v in history.versions
    ]


def test_versions_of_a_renamed_station_and_its_base(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    # A run at the unrelated commit belongs to the file's version there, and so does one
    # that was saved under the old name, before the rename.
    bench = project / "stations" / "bench.yaml"
    now = bench.read_text()
    bench.write_text(_BENCH)
    here = _run(project, data, commit=_commit(project, 1))
    bench.write_text(now)
    before = here.model_copy(update={"git_commit": _commit(project, 3), "config_hash": None})
    old = project / "stations" / "old.yaml"
    old.write_text(_BENCH)
    under_old = _write(
        project,
        data,
        [old, project / "stations" / "base_bench.yaml"],
        station_definition="old",
        commit=_commit(project, 3),
    )
    old.unlink()
    runs += [_group(here, "SN1"), _group(under_old, "SN2", "failed"), _group(before, "SN3")]

    history = _load(project, data)

    assert _named(history) == [
        ("Room 2", 0, True),
        ("Rename the bench", 1, False),
        ("Move the meter", 1, False),
        ("First bench", 0, False),
    ]
    assert history.versions[2].failed == 1
    assert history.unsaved_runs == 1  # the run with no saved configuration
    described = describe_versions(history, [v.key for v in history.versions], project_dir=project)
    details = [described[v.key] for v in history.versions]
    assert [(c.label, c.committed, c.run) for c in details[0].changes] == [
        ("location", "room 1", "room 2")
    ]
    assert (details[1].compared, details[1].changes) == (True, [])
    assert [c.run for c in details[2].changes] == ["TCPIP::2"]
    assert not details[3].compared and "location" in [s.key for s in details[3].settings]


def test_a_changed_file_is_a_row_of_its_own_until_it_is_put_back(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    station = project / "stations" / "solo.yaml"
    station.write_text("name: Solo\nlocation: c\n")
    history = _load(project, data, "solo")
    assert _named(history) == [("file", 0, True), ("Room 2", 0, False), ("First bench", 0, False)]

    # The same content as the first commit: that older row is the current one.
    station.write_text("name: Solo\nlocation: a\n")
    history = _load(project, data, "solo")
    assert _named(history) == [("Room 2", 0, False), ("First bench", 0, True)]


def test_what_a_run_saved_and_git_does_not_have(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    station = project / "stations" / "solo.yaml"
    station.write_text("name: Solo\nlocation: bench by the door\n")
    row = _run_solo(project, data)
    runs.append(_group(row, "SN7"))

    history = _load(project, data, "solo")

    assert _named(history) == [("file", 1, True), ("Room 2", 0, False), ("First bench", 0, False)]
    saved = history.versions[0]
    assert saved.sha and saved.previous == history.versions[1].key
    detail = describe_versions(history, [saved.key], project_dir=project)
    assert [c.run for c in detail[saved.key].changes] == ["bench by the door"]

    # It can be used again once the file holds something else: the text the run saved.
    station.write_text("name: Solo\nlocation: b\n")
    history = _load(project, data, "solo")
    saved = next(v for v in history.versions if v.source == "saved")
    reuse = reusable_text(history, saved.key, project_dir=project)
    assert reuse.text and "bench by the door" in reuse.text


def _run_solo(project: Path, data: Path, commit: int = 0) -> RunRow:
    path = project / "stations" / "solo.yaml"
    dirty = f"{_commit(project, commit)}-dirty"
    return _write(project, data, [path], station_definition="solo", commit=dirty)


def test_an_older_commit_can_be_used_unless_its_base_changed(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    history = _load(project, data, "solo")
    first = history.versions[-1]
    reuse = reusable_text(history, first.key, project_dir=project)
    assert reuse.text == "name: Solo\nlocation: a\n"
    assert version_text(history, first.key, project_dir=project).text == reuse.text
    current = history.versions[0]
    assert reusable_text(history, current.key, project_dir=project).text is None

    history = _load(project, data)
    old_base = history.versions[-1]
    reuse = reusable_text(history, old_base.key, project_dir=project)
    assert (reuse.text, reuse.why_not) == (None, "Its base file has changed since")


def test_a_password_is_neither_shown_nor_used(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    station = project / "stations" / "solo.yaml"
    station.write_text(
        "name: Solo\ninstruments:\n  cam: {type: camera, driver: d.Cam, "
        "resource_name: 'http://u:secret@h/x'}\n"
    )
    runs.append(_group(_run_solo(project, data)))
    history = _load(project, data, "solo")
    current = history.versions[0]
    assert current.hidden  # the passwords of the run and of the file cannot be compared
    text = version_text(history, current.key, project_dir=project)
    assert text.why_not == "Not shown: the file holds a password or token"

    station.write_text("name: Solo\nlocation: b\n")
    history = _load(project, data, "solo")
    saved = next(v for v in history.versions if v.source == "saved")
    text = version_text(history, saved.key, project_dir=project)
    assert text.why_not == "Not shown: the file holds a password or token"
    reuse = reusable_text(history, saved.key, project_dir=project)
    assert (reuse.text, reuse.why_not) == (None, "It holds a password or token")


def test_a_commit_that_is_not_here(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    (project / "stations" / "solo.yaml").write_text("name: Solo\nlocation: q\n")
    row = _run_solo(project, data).model_copy(update={"git_commit": "0123456789ab"})
    runs.append(_group(row))
    (project / "stations" / "solo.yaml").write_text("name: Solo\nlocation: z\n")
    history = _load(project, data, "solo")
    [missing] = [v for v in history.versions if v.missing_commit]
    assert (missing.source, missing.missing_commit, len(missing.units)) == (
        "saved",
        "0123456789ab",
        1,
    )


def test_without_git_versions_are_what_runs_saved(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    shutil.rmtree(project / ".git")
    station = project / "stations" / "solo.yaml"
    for location in ("x", "y"):
        station.write_text(f"name: Solo\nlocation: {location}\n")
        row = _write(project, data, [station], station_definition="solo")
        runs.append(_group(row, location))
    history = _load(project, data, "solo")
    assert history.git == "no_git"
    assert [(v.source, v.current) for v in history.versions] == [
        ("file", True),
        ("saved", False),
    ]
    assert history.versions[0].previous == history.versions[1].key

    station.write_text("name: Solo\nlocation: z\n")
    history = _load(project, data, "solo")
    assert [(v.source, v.current) for v in history.versions][0] == ("file", True)


def test_a_definition_with_no_file_has_no_current_version(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    history = _load(project, data, "gone")
    assert history.path is None
    assert [(v.removed, v.current) for v in history.versions] == [(True, False), (False, False)]


def test_one_saved_file_is_read_for_each_configuration(
    project: Path, data: Path, runs: list[ConfigurationRuns], monkeypatch: pytest.MonkeyPatch
) -> None:
    row = _run_solo(project, data)
    runs += [_group(row, f"SN{n}") for n in range(50)]
    read = []
    real = config_history.read_run_config
    monkeypatch.setattr(
        config_history,
        "read_run_config",
        lambda run, folder: read.append(run) or real(run, folder),
    )
    history = _load(project, data, "solo")
    assert len(read) == 1
    version: Version = next(v for v in history.versions if v.units)
    assert (version.runs, len(version.units)) == (50, 50)


def test_the_query_groups_runs_of_one_project_by_configuration_and_unit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = f"history-{uuid4().hex[:8]}"
    started = test_read_models._run_started
    monkeypatch.setattr(
        test_read_models,
        "_run_started",
        lambda *ids: started(*ids).model_copy(update={"project_name": project}),
    )
    serial = f"HIST-{uuid4().hex[:8]}"
    path, table = _synthetic_run(
        Path("."),
        [_Meas(value=3.3, outcome="passed")],
        part=serial,
        output_dir=resolve_data_dir() / "runs" / "test-config-history",
    )
    store = RunStore()
    try:
        store.notify_new_run(path)
    finally:
        store.close()
    run_id = table.column("run_id")[0].as_py()
    with RunsQuery() as query:
        assert query.get(run_id) is not None
        [found] = query.configuration_runs(project=project)
        assert (found.run_id, found.runs) == (run_id, 1)
        assert query.configuration_runs(project="no-such-project") == []
        assert (
            query.configuration_runs(project=project, kind="station", definitions=("none",)) == []
        )


def _saved(project: Path, data: Path, kind: SectionKind) -> ConfigurationRuns:
    """A run of the definition of *kind* as its file is now."""
    path = project / _KINDS[kind][0]
    files = run_config.config_files([path], project)
    run_id, session_id = uuid4(), uuid4()
    uri = run_config.write_run_config(files, run_id=run_id, session_id=session_id, data_dir=data)
    now = datetime.now(UTC)
    return ConfigurationRuns(
        config_hash=run_config.config_hash(files),
        run_config_uri=uri,
        git_commit=get_git_commit(project),
        uut_serial_number="SN1",
        outcome="passed",
        runs=1,
        first=now,
        last=now,
        run_id=str(run_id),
        session_id=str(session_id),
    )


def _history(project: Path, data: Path, kind: SectionKind) -> History:
    name = Path(_KINDS[kind][0]).stem
    return load_history(kind, name, project_dir=project, data_dir=data)


def _edit(project: Path, kind: SectionKind) -> str:
    """Change the file of *kind*; what it held before."""
    path = project / _KINDS[kind][0]
    before = path.read_text()
    extra = {
        "project": "default_station: copied\n",
        "station": "location: moved\n",
        "profile": "test_phase: production\n",
    }
    added = extra.get(kind, "description: edited\n")
    path.write_text(before.replace("description: d\n", "") + added)
    return before


@pytest.mark.parametrize("kind", list(_KINDS))
def test_use_this_version_saves_nothing_and_loses_nothing(
    project: Path, data: Path, runs: list[ConfigurationRuns], kind: SectionKind
) -> None:
    committed = _edit(project, kind)
    edited = (project / _KINDS[kind][0]).read_text()
    runs.append(_saved(project, data, kind))
    (project / _KINDS[kind][0]).write_text(committed)

    history = _history(project, data, kind)

    [saved] = [v for v in history.versions if v.source == "saved"]
    offered = reusable_text(history, saved.key, project_dir=project)
    assert offered.text == edited, offered.why_not
    target = project / _KINDS[kind][0]
    workspace = Workspace(project)
    name = "testerkit" if kind == "project" else history.name
    assert workspace.replace_text(kind, name, edited, "use")
    assert target.read_text() == committed  # nothing is saved yet

    # A commit's version is the file itself, for every kind.
    (project / _KINDS[kind][0]).write_text(edited)
    history = _history(project, data, kind)
    commit = next(v for v in history.versions if v.source == "commit" and not v.current)
    offered = reusable_text(history, commit.key, project_dir=project)
    assert offered.text == committed, offered.why_not


def test_settings_committed_later_belong_to_that_commit(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    # The run tried the settings before the last commit had them.
    runs.append(_group(_run_solo(project, data, commit=2)))
    history = _load(project, data, "solo")
    assert _named(history) == [("Room 2", 1, True), ("First bench", 0, False)]
    assert history.versions[0].uncommitted_runs == 1
    # A comment alone leaves the settings, so the commit stays the current one.
    with (project / "stations" / "solo.yaml").open("a") as file:
        file.write("# a note\n")
    assert _named(_load(project, data, "solo")) == _named(history)


def test_a_base_that_is_a_symlink(project: Path, data: Path, runs: list[ConfigurationRuns]) -> None:
    history = _load(project, data, "linked")
    assert [(v.commit.message, v.current) for v in history.versions if v.commit] == [
        ("A note", True),
        ("First bench", False),
    ]
    old = history.versions[-1]
    offered = reusable_text(history, old.key, project_dir=project)
    assert offered.why_not == "Its base file has changed since"
    detail = describe_versions(history, [history.versions[0].key], project_dir=project)
    assert [c.run for c in detail[history.versions[0].key].changes] == ["TCPIP::7"]


def test_a_path_used_again_lists_the_present_definition_only(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    history = _load(project, data, "spare")
    assert [v.commit.message for v in history.versions if v.commit] == ["A note"]


def test_runs_without_a_serial_number_are_counted_as_runs(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    row = _run_solo(project, data)
    runs += [_group(row, None, "failed", runs=400), _group(row, None, runs=3)]
    version = _load(project, data, "solo").versions[0]
    assert (version.units, version.units_unknown, version.runs, version.failed_runs) == (
        [],
        True,
        403,
        400,
    )


def test_a_history_that_is_cut_names_no_commit(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    # As a clone of depth 1 is: the last commit listed as having no parents.
    out = git_output("rev-parse", "HEAD", cwd=project)
    assert out is not None
    (project / ".git" / "shallow").write_text(out.decode())
    history = _load(project, data, "solo")
    assert history.history_cut
    assert [(v.commit, v.current) for v in history.versions] == [(None, True)]


def test_no_commit_and_no_answer_from_git_are_said(
    project: Path, data: Path, runs: list[ConfigurationRuns], monkeypatch: pytest.MonkeyPatch
) -> None:
    (project / ".git" / "refs" / "heads" / "main").unlink()  # as after ``git init``
    assert _load(project, data, "solo").git == "no_commit"
    monkeypatch.setattr(config_history, "locate_repository", lambda folder: None)
    assert _load(project, data, "solo").git == "no_answer"


def test_a_file_that_does_not_parse_still_lists_the_older_versions(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    (project / "stations" / "solo.yaml").write_text("a: [\n")
    history = _load(project, data, "solo")
    assert history.unreadable == "stations/solo.yaml can't be read"
    assert [(v.source, v.current) for v in history.versions] == [("commit", False)] * 2


@pytest.mark.parametrize(
    ("content", "said"),
    [
        (None, "stations/bench.yaml: Base station 'base_bench' not found"),
        ("instruments: [\n", "stations/base_bench.yaml can't be read"),
    ],
)
def test_a_base_that_cannot_be_read_still_lists_the_older_versions(
    project: Path, data: Path, runs: list[ConfigurationRuns], content: str | None, said: str
) -> None:
    base = project / "stations" / "base_bench.yaml"
    base.write_text(content) if content else base.unlink()
    history = _load(project, data)
    assert history.unreadable.startswith(said)
    assert [v.source for v in history.versions] == ["commit"] * 4
    describe_versions(history, [v.key for v in history.versions], project_dir=project)


def test_a_password_in_a_comment_is_not_shown(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    station = project / "stations" / "solo.yaml"
    station.write_text("# was http://admin:hunter2@rack\nname: Solo\nlocation: c\n")
    history = _load(project, data, "solo")
    shown = version_text(history, "file", project_dir=project)
    assert "location: c" in (shown.text or "") and "hunter2" not in (shown.text or "")


def test_the_two_forms_of_a_repository_address_are_the_same() -> None:
    ssh = "git@host.example:team/bench.git"
    groups = [
        ConfigurationRuns(
            git_remote=remote, runs=1, first=datetime.now(UTC), last=datetime.now(UTC), run_id="r"
        )
        for remote in ("https://u:token@Host.example/team/bench/", None, "git@other:x/y")
    ]
    assert of_repository(groups, ssh, named=True) == groups[:2]
    assert of_repository(groups, "git@host.example:/team/bench", named=True) == groups[:2]
    assert of_repository(groups, "http://[bad/x", named=True) == groups[1:2]
    # Without a project name, only a run that saved the address counts.
    assert of_repository(groups, ssh, named=False) == groups[:1]
    assert of_repository(groups, None, named=False) == []


def test_an_outside_definition_with_a_base_and_an_inline_sequence_are_read(
    project: Path, data: Path, tmp_path: Path, runs: list[ConfigurationRuns]
) -> None:
    folder = tmp_path / "elsewhere" / "stations"
    folder.mkdir(parents=True)
    (folder / "rig_base.yaml").write_text(_BASE)
    (folder / "rig.yaml").write_text("base: rig_base\nname: Rig\n")
    saved = run_config.config_files(
        [folder / "rig.yaml", folder / "rig_base.yaml"], project, "station"
    )
    saved[run_config.inline_key("sequence")] = "steps:\n  - name: a\n    test: test_a.py::test_a\n"
    run_id, session_id = uuid4(), uuid4()
    uri = run_config.write_run_config(saved, run_id=run_id, session_id=session_id, data_dir=data)
    row = RunRow(
        run_id=str(run_id),
        session_id=str(session_id),
        started_at=datetime.now(UTC),
        git_commit=get_git_commit(project),
        config_hash=run_config.config_hash(saved),
        run_config_uri=uri,
        station_definition="rig",
        sequence_id="inline",
    )

    found = config_versions.load_run_configuration(row, project_dir=project, data_dir=data)
    sections = {s.kind: s for s in found.sections}
    assert (sections["station"].problem, sections["station"].summary) == (
        "outside_project",
        "1 instrument",
    )
    assert (sections["sequence"].state, sections["sequence"].problem) == ("inline", None)

    # The run's commit resolves, and holds no file of this name.
    runs.append(_group(row, station_definition="rig"))
    history = _load(project, data, "rig")
    [version] = history.versions
    detail = describe_versions(history, [version.key], project_dir=project)[version.key]
    assert (history.git, version.source, detail.problem, version.runs) == (
        "found",
        "saved",
        None,
        1,
    )
    assert (version.uncommitted_runs, version.missing_commit) == (0, None)
    assert "instruments.dmm.driver" in [s.setting for s in detail.settings]


def test_an_outside_base_is_not_looked_for_in_the_project(project: Path) -> None:
    station = (project / "stations" / "solo.yaml").read_bytes().decode()
    version = config_history.Version(
        key="saved",
        source="saved",
        path="stations/solo.yaml",
        saved_files={"stations/solo.yaml": station, "stations/_outside/base.yaml": "name: B\n"},
    )
    history = History(kind="station", name="solo", path="stations/solo.yaml")
    assert not config_history._base_changed(history, version, project)


def test_line_ends_alone_do_not_make_a_second_saved_version(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    (project / "stations" / "solo.yaml").write_text("name: Solo\nlocation: now\n")
    # Two runs of the same station, from a checkout with LF and one with CRLF. Their other
    # files differ, so each run has a config_hash of its own.
    for number, end in enumerate(("\n", "\r\n")):
        saved = {
            "stations/solo.yaml": end.join(("name: Solo", "location: then", "")),
            "testerkit.yaml": f"name: cfg-history\n# {number}\n",
        }
        run_id, session_id = uuid4(), uuid4()
        uri = run_config.write_run_config(
            saved, run_id=run_id, session_id=session_id, data_dir=data
        )
        row = RunRow(
            run_id=str(run_id),
            session_id=str(session_id),
            started_at=datetime.now(UTC),
            config_hash=run_config.config_hash(saved),
            run_config_uri=uri,
        )
        runs.append(_group(row, f"SN{number}", station_definition="solo"))

    history = _load(project, data, "solo")

    assert [len(v.units) for v in history.versions if v.source == "saved"] == [2]


def test_an_outside_file_is_not_filed_under_a_project_file_with_its_settings(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    # The project had stations/gone.yaml with this text until the last commit removed it.
    saved = {"stations/_outside/gone.yaml": "name: Gone\n"}
    run_id, session_id = uuid4(), uuid4()
    uri = run_config.write_run_config(saved, run_id=run_id, session_id=session_id, data_dir=data)
    row = RunRow(
        run_id=str(run_id),
        session_id=str(session_id),
        started_at=datetime.now(UTC),
        git_commit=_commit(project, 1),
        config_hash=run_config.config_hash(saved),
        run_config_uri=uri,
    )
    runs.append(_group(row, station_definition="gone"))

    history = _load(project, data, "gone")

    assert {(v.source, len(v.units)) for v in history.versions if v.units} == {("saved", 1)}


def test_a_project_without_a_name_lists_the_runs_of_its_repository_alone(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    (project / "testerkit.yaml").write_text("default_station: copied\n")
    with (project / ".git" / "config").open("a") as config:
        config.write('[remote "origin"]\n\turl = git@host.example:team/bench-a.git\n')
    run = _saved(project, data, "station")
    for serial, remote in (
        ("A", "https://host.example/team/bench-a"),
        ("B", "git@host.example:team/bench-b.git"),
        ("NO-ADDRESS", None),
    ):
        runs.append(run.model_copy(update={"uut_serial_number": serial, "git_remote": remote}))

    history = _history(project, data, "station")

    assert not history.runs_not_findable
    assert [u.serial_number for v in history.versions for u in v.units] == ["A"]


def test_a_project_without_a_name_or_a_repository_lists_no_runs(
    project: Path, data: Path, runs: list[ConfigurationRuns]
) -> None:
    (project / "testerkit.yaml").write_text("default_station: copied\n")
    shutil.rmtree(project / ".git")
    runs.append(_saved(project, data, "station"))

    history = _history(project, data, "station")

    assert history.runs_not_findable
    assert [v.runs for v in history.versions] == [0]
