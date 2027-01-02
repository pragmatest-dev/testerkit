"""A run's saved configuration beside what git has (``testerkit.config_versions``).

Real git repositories and real definition files; ``run_config.yaml`` is written as a run
writes it. A run does not say whether a file was committed, so the tests of the comparison
give that answer (the ``committed`` and ``modified`` fixtures).
One repository is made for the module; a test changes its own copy.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from testerkit import config_versions
from testerkit.analysis.runs_query import RunRow
from testerkit.config_versions import (
    RunConfiguration,
    SectionVersion,
    load_run_configuration,
    setting_changes,
)
from testerkit.environment import Package
from testerkit.execution._git import get_git_commit
from testerkit.execution.run_config import (
    config_files,
    config_hash,
    write_run_config,
)

_PROJECT = "name: cfg-test\n"
_BASE = """\
instruments:
  dmm:
    type: dmm
    driver: drivers.DMM
    resource_name: TCPIP::10.0.0.2::INSTR
    mock_config:
      password: first-secret
"""
_STATION = "base: base_bench\nname: Bench\n"
_WEB = "instruments:\n  cam: {type: camera, driver: d.Cam, resource_name: 'http://u:one@h/x'}\n"
_ASSET = """\
station: bench
serial_number: S1
instruments:
  dmm: {resource_name: "TCPIP::10.0.0.5::INSTR"}
"""
_SEQUENCE = """\
steps:
  - name: a
    test: tests/test_a.py::test_a
  - name: b
    test: tests/test_a.py::test_b
"""


def _write_project(folder: Path) -> None:
    (folder / "stations").mkdir(parents=True)
    (folder / "testerkit.yaml").write_text(_PROJECT)
    (folder / "stations" / "base_bench.yaml").write_text(_BASE)
    (folder / "stations" / "bench.yaml").write_text(_STATION)


def _write_the_rest(folder: Path) -> None:
    """Files that only the project at the repository's root has."""
    for name, text in {
        "stations/odd.yaml": _STATION + "no_such_key: 1\n",
        "stations/web.yaml": _WEB,
        "stations/virtual.yaml": "base: linked\nname: Virtual\n",
        "shared/derived.yaml": "base: base_bench\nname: Derived\n",
        "shared/linked.yaml": _BASE,
        "config/elsewhere.yaml": _BASE,
        "assets/bench_s1.yaml": _ASSET,
        "sequences/s.yaml": _SEQUENCE,
    }.items():
        (folder / name).parent.mkdir(exist_ok=True)
        (folder / name).write_text(text)
    os.symlink("../shared/linked.yaml", folder / "stations" / "linked.yaml")
    os.symlink("../../nowhere.yaml", folder / "config" / "away.yaml")
    os.symlink("../shared/derived.yaml", folder / "stations" / "derived.yaml")
    # Links that lead round: to each other, and to the folder above.
    os.symlink("b.yaml", folder / "sequences" / "a.yaml")
    os.symlink("a.yaml", folder / "sequences" / "b.yaml")
    os.symlink("..", folder / "sequences" / "up")


@pytest.fixture(scope="module")
def committed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One repository for the module, copied by each test: a project at its root, another in
    ``benches/``, symlinked definitions, an asset, a station this release cannot read, and a
    third project in ``shared/`` whose ``stations/`` is a real submodule."""
    folder = tmp_path_factory.mktemp("repository")
    _write_project(folder)
    _write_project(folder / "benches")
    _write_the_rest(folder)
    (folder / "config").mkdir(exist_ok=True)
    (folder / "config" / "rig_base.yaml").write_text(_BASE)
    (folder / "config" / "rig.yaml").write_text("base: rig_base\nname: Rig\n")
    stations = tmp_path_factory.mktemp("stations_repository")
    _write_project(folder / "shared")
    shutil.copytree(folder / "shared" / "stations", stations, dirs_exist_ok=True)
    shutil.rmtree(folder / "shared" / "stations")
    submodule = ("-c", "protocol.file.allow=always", "submodule", "add", "-q", str(stations))
    first = (
        ("init", "-q", "-b", "main"),
        ("add", "-A"),
        ("commit", "-q", "--no-verify", "-m", "First bench"),
    )
    for where, args in (
        *((stations, args) for args in first),
        *((folder, args) for args in first[:2]),
        (folder, (*submodule, "shared/stations")),
        (folder, first[2]),
    ):
        git_in(where, *args)
    return folder


def git_in(folder: Path, *args: str, date: str = "") -> None:
    """One git command in a test's repository, as Kim."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env |= {"GIT_AUTHOR_NAME": "Kim", "GIT_AUTHOR_EMAIL": "kim@example.com"}
    env |= {"GIT_COMMITTER_NAME": "Kim", "GIT_COMMITTER_EMAIL": "kim@example.com"}
    if date:
        env |= {"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
    subprocess.run(["git", *args], cwd=folder, env=env, check=True)


def _edit(project: Path, name: str, old: str, new: str) -> None:
    file = project / "stations" / name
    file.write_text(file.read_text().replace(old, new))


def _write(project: Path, data: Path, files: list[Path], **row: Any) -> RunRow:
    """A run that used *files*: its row, and its saved ``run_config.yaml``."""
    saved = config_files(files, project)
    run_id, session_id = uuid4(), uuid4()
    uri = f"file://2026-01-01/{session_id}/run_config.yaml"  # no such file
    if row.pop("save", True):
        uri = write_run_config(saved, run_id=run_id, session_id=session_id, data_dir=data)
    commit = row.pop("commit", None) or get_git_commit(project)
    return RunRow(
        run_id=str(run_id),
        session_id=str(session_id),
        started_at=datetime.now(UTC),
        git_commit=commit,
        git_branch="main",
        config_hash=config_hash(saved),
        run_config_uri=uri,
        **row,
    )


def _run(
    project: Path,
    data: Path,
    *,
    name: str = "bench",
    commit: str | None = None,
    save: bool = True,
) -> RunRow:
    """A run of the station *name* and its base, as they are now."""
    station = project / "stations" / f"{name}.yaml"
    files = [station, project / "stations" / "base_bench.yaml"]
    return _write(project, data, files, station_definition=name, commit=commit, save=save)


def _station_run(project: Path, data: Path, file: str) -> RunRow:
    path = project / file
    return _write(project, data, [path], station_definition=path.stem)


def _config_file(data: Path) -> Path:
    [file] = [f for f in data.rglob("run_config*.yaml") if "meta" not in f.name]
    return file


def _station(found: RunConfiguration) -> SectionVersion:
    [section] = found.sections
    return section


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def project(committed: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(committed, tmp_path / "project", symlinks=True))


def _load(run: RunRow, project: Path, data: Path) -> RunConfiguration:
    return load_run_configuration(run, project_dir=project, data_dir=data)


def test_a_commit_that_is_not_here_leaves_the_saved_settings(project: Path, data: Path) -> None:
    found = _load(_run(project, data, commit="0" * 12), project, data)
    section = _station(found)
    assert (found.git, section.kind, section.name, section.state, section.problem) == (
        "commit_not_found",
        "station",
        "bench",
        "unknown",
        "commit_not_found",
    )
    assert section.summary == "1 instrument"
    assert "instruments.dmm.driver" in [s.setting for s in section.settings]


def test_line_ends_are_not_a_change(project: Path, data: Path) -> None:
    for name in ("bench.yaml", "base_bench.yaml"):
        file = project / "stations" / name
        file.write_bytes(file.read_bytes().replace(b"\n", b"\r\n"))
    assert _station(_load(_run(project, data), project, data)).state == "committed"


def test_a_file_from_outside_the_project_is_not_compared(
    project: Path, data: Path, tmp_path: Path
) -> None:
    rig = tmp_path / "elsewhere" / "rig.yaml"
    rig.parent.mkdir()
    rig.write_text("name: Rig\n")
    saved = config_files([rig], project, "station")
    assert list(saved) == ["stations/_outside/rig.yaml"]
    run_id, session_id = uuid4(), uuid4()
    uri = write_run_config(saved, run_id=run_id, session_id=session_id, data_dir=data)
    run = RunRow(
        run_id=str(run_id),
        session_id=str(session_id),
        started_at=datetime.now(UTC),
        git_commit=get_git_commit(project),
        station_definition="rig",
        run_config_uri=uri,
    )
    section = _station(_load(run, project, data))
    assert (section.name, section.state, section.problem) == ("rig", "unknown", "outside_project")


def test_committed(project: Path, data: Path) -> None:
    found = _load(_run(project, data), project, data)
    section = _station(found)
    assert (found.git, found.dirty, section.state, section.problem) == (
        "found",
        False,
        "committed",
        None,
    )
    assert section.last_change is not None
    assert (section.last_change.author, section.last_change.message) == ("Kim", "First bench")


@pytest.mark.parametrize(
    ("name", "label", "kind"),
    [
        ("bench.yaml", "instrument psu", "added"),
        ("base_bench.yaml", "dmm resource_name", "changed"),
    ],
)
def test_modified_value_in_the_file_or_its_base(
    project: Path, data: Path, name: str, label: str, kind: str
) -> None:
    if name == "bench.yaml":
        psu = "name: Bench\ninstruments:\n  psu: {type: psu, driver: d.PSU}\n"
        _edit(project, name, "name: Bench\n", psu)
    else:
        _edit(project, name, "10.0.0.2", "10.0.0.12")
    found = _load(_run(project, data), project, data)
    [change] = _station(found).changes
    assert found.dirty
    assert (_station(found).state, change.label, change.kind) == ("modified", label, kind)


def test_comment_only_has_the_same_settings(project: Path, data: Path) -> None:
    _edit(project, "bench.yaml", "name: Bench", "# by the window\nname: Bench")
    section = _station(_load(_run(project, data), project, data))
    assert (section.state, section.changes, section.problem) == ("same_settings", [], None)


def test_a_redacted_secret_stays_redacted_on_both_sides(project: Path, data: Path) -> None:
    _edit(project, "base_bench.yaml", "first-secret", "second-secret")
    found = _load(_run(project, data), project, data)
    assert (_station(found).state, _station(found).hidden) == ("same_settings", True)
    assert "secret" not in found.model_dump_json()


def test_a_changed_address_password_is_not_called_the_same(project: Path, data: Path) -> None:
    _edit(project, "web.yaml", "u:one", "bob:two")
    section = _station(_load(_station_run(project, data, "stations/web.yaml"), project, data))
    assert (section.state, section.changes, section.hidden) == ("same_settings", [], True)


def test_never_tracked_file_shows_what_the_run_saved(project: Path, data: Path) -> None:
    (project / "stations" / "new.yaml").write_text(_STATION)
    section = _station(_load(_run(project, data, name="new"), project, data))
    assert (section.state, section.problem) == ("modified", "file_not_in_commit")
    assert "instruments.dmm.driver" in [s.setting for s in section.settings]


def test_no_git(tmp_path: Path, data: Path) -> None:
    folder = tmp_path / "loose"
    (folder / "stations").mkdir(parents=True)
    (folder / "stations" / "base_bench.yaml").write_text(_BASE)
    (folder / "stations" / "bench.yaml").write_text(_STATION)
    found = _load(_run(folder, data), folder, data)
    section = _station(found)
    assert (found.commit, section.state, section.problem) == (None, "unknown", "no_commit")
    assert _station(found).settings


@pytest.mark.parametrize("commit", ["abcdef123456", "--upload-pack=x"])
def test_commit_not_here(project: Path, data: Path, commit: str) -> None:
    _edit(project, "base_bench.yaml", "10.0.0.2", "10.0.0.12")
    found = _load(_run(project, data, commit=commit), project, data)
    assert found.git == "commit_not_found"
    assert (_station(found).problem, _station(found).changes) == ("commit_not_found", [])


def test_project_in_a_subfolder(project: Path, data: Path) -> None:
    benches = project / "benches"
    _edit(benches, "base_bench.yaml", "10.0.0.2", "10.0.0.12")
    section = _station(_load(_run(benches, data), benches, data))
    assert [c.setting for c in section.changes] == ["instruments.dmm.resource_name"]
    assert section.last_change is not None and section.last_change.message == "First bench"


def test_committed_file_this_release_cannot_read(project: Path, data: Path) -> None:
    _edit(project, "odd.yaml", "\nno_such_key: 1", "")
    section = _station(_load(_run(project, data, name="odd"), project, data))
    assert (section.state, section.problem) == ("modified", "unreadable")


@pytest.mark.parametrize(
    ("added", "setting"),
    [
        ("timeout_seconds: null", "a timeout_seconds"),
        ("on_fail: null", "a on_fail"),
        ("limits: {v: null}", "a limits v"),
    ],
)
def test_a_written_null_is_cleared(project: Path, data: Path, added: str, setting: str) -> None:
    file = project / "sequences" / "s.yaml"
    file.write_text(_SEQUENCE.replace("test_a\n", f"test_a\n    {added}\n", 1))
    run = _write(project, data, [file])
    section = _station(_load(run, project, data))
    [change] = section.changes
    assert (section.state, change.label, change.run) == ("modified", setting, "cleared")


@pytest.mark.parametrize(
    ("file", "base"),
    [("stations/linked.yaml", None), ("stations/virtual.yaml", "stations/linked.yaml")],
)
def test_a_symlinked_definition_is_read_through_its_link(
    project: Path, data: Path, file: str, base: str | None
) -> None:
    files = [project / f for f in (file, base) if f]
    run = _write(project, data, files, station_definition=Path(file).stem)
    section = _station(_load(run, project, data))
    assert (section.state, section.problem) == ("committed", None)
    assert section.last_change is not None


def test_a_link_out_of_the_repository_is_its_own_state(project: Path, data: Path) -> None:
    link = project / "config" / "away.yaml"
    link.unlink()
    link.write_text(_BASE)
    section = _station(_load(_station_run(project, data, "config/away.yaml"), project, data))
    assert section.problem == "link_not_followed"


def test_a_file_outside_the_definition_folders_is_compared(project: Path, data: Path) -> None:
    file = project / "config" / "elsewhere.yaml"
    file.write_text(_BASE.replace("10.0.0.2", "10.0.0.3"))
    section = _station(_load(_station_run(project, data, "config/elsewhere.yaml"), project, data))
    assert (section.problem, [c.label for c in section.changes]) == (None, ["dmm resource_name"])


def test_a_shallow_clone_names_no_last_change(project: Path, data: Path) -> None:
    head = (project / ".git" / "refs" / "heads" / "main").read_text()
    (project / ".git" / "shallow").write_text(head)
    section = _station(_load(_run(project, data), project, data))
    assert (section.last_change, section.history_cut) == (None, True)


def test_a_missing_submodule_commit_touches_only_its_folder(
    project: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (project / "stations" / "lib" / ".git").mkdir(parents=True)
    tree = config_versions._tree
    run = _run(project, data)

    def with_a_submodule(repository: Path, sha: str, paths) -> list[tuple[str, str, str]]:
        if sha == "1" * 40:
            raise config_versions.GitUnavailable
        return [*tree(repository, sha, paths), ("160000", "1" * 40, "stations/lib")]

    monkeypatch.setattr(config_versions, "_tree", with_a_submodule)
    found = _load(run.model_copy(update={"git_commit": (run.git_commit or "")[:12]}), project, data)
    assert (found.git, _station(found).state, _station(found).problem) == (
        "found",
        "committed",
        None,
    )


def test_a_saved_file_that_does_not_load_is_said(project: Path, data: Path) -> None:
    (project / "stations" / "bench.yaml").write_text("no_such_key: 1\n")
    section = _station(_load(_station_run(project, data, "stations/bench.yaml"), project, data))
    assert (section.state, section.problem) == ("modified", "content_unreadable")


def test_a_config_that_is_gone_or_cannot_be_read(project: Path, data: Path) -> None:
    gone = _run(project, data, save=False)
    assert _load(gone, project, data).saved == "no_longer_saved"
    assert _load(gone.model_copy(update={"run_config_uri": None}), project, data).saved == (
        "never_saved"
    )
    run = _run(project, data)
    _config_file(data).write_text("- of another release\n")
    assert _load(run, project, data).saved == "unreadable"


@pytest.mark.parametrize(("roles", "listed"), [(("m",), ["m"]), (("m", "plain"), ["m", "plain"])])
def test_an_instrument_definition_used_and_built_on_is_listed(
    roles: tuple[str, ...], listed: list[str]
) -> None:
    """A file only built on is part of the one that builds on it; one a role names too is
    listed on its own."""
    station = "".join(
        f"  r{i}: {{type: dmm, definition: {name}}}\n" for i, name in enumerate(roles)
    )
    files = {
        "stations/bench.yaml": f"instruments:\n{station}",
        "instruments/plain.yaml": "type: dmm\n",
        "instruments/m.yaml": "base: plain\n",
    }
    sections = config_versions.sections_of(files, {"station": "bench"})
    assert [s.name for s in sections if s.kind == "instrument"] == listed


def _changes(committed: object, ran: object, stated: object = None) -> list[tuple]:
    changes, _ = setting_changes(
        json.dumps(committed), json.dumps(ran), json.dumps(committed if stated is None else stated)
    )
    return [(c.label, c.kind, c.committed, c.run) for c in changes]


@pytest.mark.parametrize(
    ("committed", "ran", "stated", "expected"),
    [
        ({"a": 1, "new": None, "more": {}}, {"a": 1}, {"a": 1}, []),
        ({"a": 1}, {}, None, [("a", "changed", "1", "not set")]),
        ({"a": None}, {}, None, [("a", "changed", "null", "not set")]),
        ({}, {"a": None}, None, [("a", "changed", "not set", "null")]),
        ({"p": 1}, {"p": True}, None, [("p", "changed", "1", "true")]),
        ({"p": 10}, {"p": "10"}, None, [("p", "changed", "10", '"10"')]),
        ({"a": [1, 2]}, {"a": [1, 2, 3]}, None, [("a 3", "added", None, None)]),
        (
            {"steps": [{"name": "a", "n": 1}, {"name": "b"}]},
            {"steps": [{"name": "b"}, {"name": "c"}]},
            None,
            [("step a", "removed", None, None), ("step c", "added", None, None)],
        ),
        (
            {"steps": [{"name": "a"}, {"name": "b"}]},
            {"steps": [{"name": "b"}, {"name": "a"}]},
            None,
            [("step b", "moved", None, None)],
        ),
        (
            {"sweeps": [{"v": 1}]},
            {"sweeps": [{"v": 1}, {"v": 2}]},
            None,
            [("sweeps entry 2", "added", None, None)],
        ),
    ],
)
def test_setting_changes(committed, ran, stated, expected) -> None:
    assert _changes(committed, ran, stated) == expected


def test_a_linked_file_finds_its_base_where_the_link_stands(project: Path, data: Path) -> None:
    link = project / "stations" / "derived.yaml"
    base = project / "stations" / "base_bench.yaml"
    link.write_text("# c\n" + link.read_text())
    run = _write(project, data, [link, base], station_definition="derived")
    section = _station(_load(run, project, data))
    assert (section.state, section.problem) == ("same_settings", None)


def test_links_that_lead_round_copy_nothing_twice(project: Path, data: Path) -> None:
    _edit(project, "base_bench.yaml", "10.0.0.2", "10.0.0.12")
    section = _station(_load(_run(project, data), project, data))
    assert (section.problem, [c.label for c in section.changes]) == (None, ["dmm resource_name"])
    head = (get_git_commit(project) or "").removesuffix("-dirty")
    with config_versions.commit_snapshot(project, head, dirty=True) as snapshot:
        assert not (snapshot.root / "sequences" / "up").exists()
        assert len(list(snapshot.root.rglob("bench.yaml"))) == 1


@pytest.mark.parametrize(("release", "noted"), [("0.0.1", True), (None, False)])
def test_another_release_is_named(
    project: Path, data: Path, monkeypatch: pytest.MonkeyPatch, release: str | None, noted: bool
) -> None:
    saved = [Package(name="testerkit", version=release)] if release else []
    monkeypatch.setattr(config_versions, "saved_packages", lambda *_: saved)
    found = _load(_run(project, data), project, data)
    assert (found.other_release is not None and found.other_release[0] == "0.0.1") == noted


def test_a_file_in_a_submodule_elsewhere_is_not_called_missing(
    committed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """git lists the submodule's folder with the mode of a commit, and nothing below it."""
    asked: list[tuple[str, ...]] = []

    def listed(*args: str, cwd: Path) -> str:
        asked.append(args)
        return f"160000 commit {'a' * 40}\tvendor/lab\n"

    monkeypatch.setattr(config_versions, "_git_text", listed)
    snapshot = config_versions.CommitSnapshot(
        root=committed, repository=committed, sha="b" * 40, prefix="benches/"
    )
    assert config_versions._in_submodule(snapshot, "vendor/lab/bench.yaml")
    assert asked[0][-3:] == ("benches/vendor/lab", "benches/vendor", "benches")


def test_a_base_outside_the_definition_folders_is_compared_too(project: Path, data: Path) -> None:
    files = [project / "config" / "rig.yaml", project / "config" / "rig_base.yaml"]

    section = _station(_load(_write(project, data, files, station_definition="rig"), project, data))

    assert (section.name, section.state, section.problem) == ("rig", "committed", None)


def test_a_committed_definition_in_a_submodule_is_not_modified(project: Path, data: Path) -> None:
    """#390: a real submodule, whose files only its own repository has."""
    shared = project / "shared"

    committed_run = _station(_load(_run(shared, data), shared, data))
    _edit(shared, "bench.yaml", "name:", "description: edited\nname:")
    edited_run = _station(_load(_run(shared, data), shared, data))

    assert (committed_run.state, committed_run.problem) == ("committed", None)
    # With anything uncommitted, which commit of the submodule the run used is not recorded.
    assert (edited_run.state, edited_run.problem) == ("unknown", "submodule_commit_unknown")
