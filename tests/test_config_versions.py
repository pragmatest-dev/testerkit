"""A run's saved configuration beside what git has (``testerkit.config_versions``).

Real git repositories and real definition files; the manifest is built as a run builds it.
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
from testerkit.copies import station_on_copy
from testerkit.environment import Package
from testerkit.execution._git import get_git_commit
from testerkit.execution.run_config import (
    MANIFEST_NAME,
    build_section,
    section_path,
    write_run_config,
)
from testerkit.models.asset import StationAsset
from testerkit.models.run_config import LaunchValue, RunConfigManifest, sha256_hex
from testerkit.store import (
    list_assets,
    load_fixture,
    load_project_file,
    load_sequence,
    load_station,
    station_with_fixture,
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
    ``benches/``, symlinked definitions, an asset and a station this release cannot read."""
    folder = tmp_path_factory.mktemp("repository")
    _write_project(folder)
    _write_project(folder / "benches")
    _write_the_rest(folder)
    for args in (
        ("init", "-q", "-b", "main"),
        ("add", "-A"),
        ("commit", "-q", "--no-verify", "-m", "First bench"),
    ):
        git_in(folder, *args)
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


def _run(
    project: Path,
    data: Path,
    *,
    name: str = "bench",
    commit: str | None = None,
    save: bool = True,
) -> RunRow:
    """A run of the project as it is now: its row, and its saved configuration."""
    station = project / "stations" / f"{name}.yaml"
    files = [station, project / "stations" / "base_bench.yaml"]
    section = build_section("station", name, load_station(station), files, project, data)
    manifest = RunConfigManifest(
        sections=[section], overrides=[LaunchValue(name="--test-phase", value="development")]
    )
    run_id, session_id = uuid4(), uuid4()
    if save:
        write_run_config(manifest, run_id=run_id, session_id=session_id, data_dir=data)
    return RunRow(
        run_id=str(run_id),
        session_id=str(session_id),
        started_at=datetime.now(UTC),
        git_commit=commit or get_git_commit(project),
        git_branch="main",
        config_hash=manifest.config_hash(),
    )


def _saved_run(
    project: Path, data: Path, *sections: tuple[Any, Any, Any, Any], **row: Any
) -> RunRow:
    """A run that saved *sections*, each built from its arguments of ``build_section``."""
    manifest = RunConfigManifest(
        sections=[
            build_section(kind, name, content, files, project, data)
            for kind, name, content, files in sections
        ]
    )
    run_id, session_id = uuid4(), uuid4()
    write_run_config(manifest, run_id=run_id, session_id=session_id, data_dir=data)
    return RunRow(
        run_id=str(run_id),
        session_id=str(session_id),
        started_at=datetime.now(UTC),
        git_commit=get_git_commit(project),
        config_hash=manifest.config_hash(),
        **row,
    )


def _station_run(project: Path, data: Path, file: str) -> RunRow:
    path = project / file
    return _saved_run(project, data, ("station", path.stem, load_station(path), [path]))


def _manifest_file(data: Path) -> Path:
    [file] = [f for f in data.rglob(f"*{MANIFEST_NAME}*.json") if "meta" not in f.name]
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


def test_committed(project: Path, data: Path) -> None:
    found = _load(_run(project, data), project, data)
    section = _station(found)
    assert (found.git, found.dirty, section.state, section.problem) == (
        "found",
        False,
        "committed",
        None,
    )
    assert section.summary == "1 instrument"
    assert section.last_change is not None
    assert (section.last_change.author, section.last_change.message) == ("Kim", "First bench")
    assert [o.name for o in found.options] == ["--test-phase"]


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
    assert (found.commit, found.git, _station(found).state) == (None, "no_git", "unknown")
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


def test_an_edited_asset_is_not_called_as_committed(project: Path, data: Path) -> None:
    _edit(project, "../assets/bench_s1.yaml", "0.5", "0.99")
    file = project / "stations" / "bench.yaml"
    [asset] = list_assets(project_root=project)
    assert isinstance(asset, StationAsset)
    ran = station_on_copy(file, asset, project_root=project)
    files = [file, project / "stations" / "base_bench.yaml"]
    run = _saved_run(project, data, ("station", "bench", ran, files), station_serial_number="S1")
    section = _station(_load(run, project, data))
    assert (section.state, section.elsewhere, section.elsewhere_file) == (
        "modified",
        True,
        "assets/bench_s1.yaml",
    )
    assert [c.label for c in section.changes] == ["dmm resource_name"]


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
    run = _saved_run(project, data, ("sequence", "s", load_sequence(file), [file]))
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
    path = project / file
    run = _saved_run(project, data, ("station", path.stem, load_station(path), files))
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


def test_a_fixture_outside_the_project_is_not_read(
    project: Path, data: Path, tmp_path: Path
) -> None:
    jig = tmp_path / "outside" / "jig.yaml"
    jig.parent.mkdir()
    jig.write_text("instruments:\n  load: {type: load, driver: d.L, resource_name: A}\n")
    _edit(project, "bench.yaml", "name: Bench", "# c\nname: Bench")
    file = project / "stations" / "bench.yaml"
    fixture = load_fixture(jig)
    run = _saved_run(
        project,
        data,
        ("station", "bench", station_with_fixture(load_station(file), fixture), [file]),
        ("fixture", "jig", fixture, [jig]),
    )
    found = _load(run, project, data)
    assert {s.kind: s.problem for s in found.sections} == {
        "station": "fixture_outside_project",
        "fixture": None,
    }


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


@pytest.mark.parametrize(
    ("damage", "problem"), [("{", "content_unreadable"), (None, "content_missing")]
)
def test_saved_content_that_cannot_be_read_is_said(
    project: Path, data: Path, damage: str | None, problem: str
) -> None:
    _edit(project, "base_bench.yaml", "10.0.0.2", "10.0.0.12")
    run = _run(project, data)
    for file in (data / "files" / "_sections").rglob("*.json"):
        assert file == section_path(file.stem, data)
        if damage is None:
            file.unlink()
        else:
            file.write_text(damage)
    assert _station(_load(run, project, data)).problem == problem


def test_a_manifest_that_is_gone_or_cannot_be_read(project: Path, data: Path) -> None:
    pruned = _run(project, data, save=False)
    assert _load(pruned, project, data).saved == "no_longer_saved"
    assert _load(pruned.model_copy(update={"config_hash": None}), project, data).saved == (
        "never_saved"
    )
    run = _run(project, data)
    manifest = _manifest_file(data)
    manifest.write_text('{"of": "another release"}')
    assert _load(run, project, data).saved == "unreadable"


def test_a_default_the_run_did_not_have_is_no_change(project: Path, data: Path) -> None:
    _edit(project, "bench.yaml", "name: Bench", "# c\nname: Bench")
    run = _run(project, data)
    [file] = (data / "files" / "_sections").rglob("*.json")
    older = json.loads(file.read_text())
    del older["instruments"]["dmm"]["mock"]
    text = json.dumps(older, sort_keys=True, separators=(",", ":"))
    saved = section_path(sha256_hex(text), data)
    saved.parent.mkdir(exist_ok=True)
    saved.write_text(text)
    manifest = _manifest_file(data)
    manifest.write_text(manifest.read_text().replace(file.stem, saved.stem))
    assert _station(_load(run, project, data)).state == "same_settings"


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
    run = _saved_run(project, data, ("station", "derived", load_station(link), [link, base]))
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


def test_an_asset_counts_when_the_commit_is_clean(project: Path, data: Path) -> None:
    (project / "assets" / "new.yaml").write_text(_ASSET.replace("S1", "S2") + "location: Lab 9\n")
    file = project / "stations" / "bench.yaml"
    asset = next(a for a in list_assets(project_root=project) if a.serial_number == "S2")
    assert isinstance(asset, StationAsset)
    ran = station_on_copy(file, asset, project_root=project)
    files = [file, project / "stations" / "base_bench.yaml"]
    run = _saved_run(project, data, ("station", "bench", ran, files), station_serial_number="S2")
    run = run.model_copy(update={"git_commit": (run.git_commit or "").removesuffix("-dirty")})
    section = _station(_load(run, project, data))
    assert (section.state, section.elsewhere, section.elsewhere_file) == ("modified", True, None)
    assert [c.label for c in section.changes] == ["dmm resource_name", "location"]


def test_a_release_difference_does_not_change_a_committed_file(project: Path, data: Path) -> None:
    """A run of another release holds other fields; a file the run found committed stays so."""
    (project / "notes.txt").write_text("uncommitted")
    other = load_project_file(project / "testerkit.yaml").model_copy(update={"name": "older"})
    files = [project / "testerkit.yaml"]
    run = _saved_run(project, data, ("project", "cfg-test", other, files))
    run = run.model_copy(update={"git_commit": f"{(run.git_commit or '')[:12]}-dirty"})
    [section] = _load(run, project, data).sections
    assert (section.state, section.changes, section.problem) == ("committed", [], None)
    gone = _load(run.model_copy(update={"git_commit": "abcdef123456"}), project, data)
    assert (gone.sections[0].state, gone.sections[0].problem) == ("committed", None)


def test_a_station_that_cannot_be_compared_says_why(project: Path, data: Path) -> None:
    _edit(project, "base_bench.yaml", "10.0.0.2", "10.0.0.12")
    run = _station_run(project, data, "stations/virtual.yaml")
    run = run.model_copy(update={"git_commit": "abcdef123456-dirty"})
    section = _station(_load(run, project, data))
    assert (section.state, section.problem, section.settings) == (
        "committed",
        "commit_not_found",
        [],
    )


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
