"""Unsaved changes: the loaders see them, nothing is written until a save.

Project folders under ``tmp_path``; no daemon is started.
"""

from __future__ import annotations

import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit import store
from testerkit.cli.root import main
from testerkit.cli.validate import validate_project
from testerkit.config_errors import ConfigError
from testerkit.editing import (
    FileSave,
    PartialSaveError,
    RemoveValue,
    RenameKey,
    SaveBlockedError,
    SetValue,
    Workspace,
)
from testerkit.models.names_and_units import project_names_and_units, project_root_for
from testerkit.yaml_save import StaleVersionError

_EXAMPLES = Path(__file__).parents[2] / "examples"

_PART = """\
# The rail board.
name: Rail board

pins:
  VIN:
    designator: TP1
    net: VIN_5V   # input
    type: power
  VOUT:
    designator: TP2
    net: VOUT_3V3   # output
    type: signal
"""

_FIXTURE = """\
# Direct wiring.
parts: [rail]
connections:
  out:
    uut_pin: VOUT   # measured here
    instrument_role: dmm
"""

_FILES = {
    "testerkit.yaml": "name: editing\n",
    "parts/rail.yaml": _PART,
    "parts/rail_b.yaml": "base: rail\ndescription: rev B\n",
    "fixtures/bench.yaml": _FIXTURE,
    "stations/st.yaml": "instruments:\n  dmm:\n    type: dmm\n    mock: true\n",
    "sequences/s.yaml": (
        "params:\n  volts: 5\n"
        "steps:\n  - name: a\n    test: tests/test_a.py::test_a\n"
        "    sweeps:\n      - vin: {linear: {start: 1, stop: {param: volts}, step: 1}}\n"
    ),
    "tests/test_a.py": "def test_a(vin):\n    pass\n",
}


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name, text in _FILES.items():
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(text.encode())
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _snapshot(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*.yaml")}


def _new_problems(work: Workspace) -> list[tuple[str, str | None]]:
    return [(p.file, p.field) for p in work.problems() if not p.existed_before]


def _rename_pin(kind: str = "part") -> list[SetValue | RemoveValue]:
    pin = {"designator": "TP2", "net": "VOUT_3V3", "type": "signal"}
    return [
        RemoveValue(kind="part", id="rail", path=("pins", "VOUT")),
        SetValue(kind="part", id="rail", path=("pins", "OUT"), value=pin),
    ]


def test_an_unchanged_example_file_stays_byte_identical(tmp_path: Path) -> None:
    examples = tmp_path / "examples"
    shutil.copytree(_EXAMPLES, examples, ignore=shutil.ignore_patterns("data", ".*", "__*"))
    before = _snapshot(examples)
    spaces: dict[Path, Workspace] = {}
    opened = 0
    for path in sorted(examples.rglob("*.yaml")):
        project_file = path.name == "testerkit.yaml"
        folder = next((p for p in path.parents if p.name in store._KIND_FOLDERS), None)
        if not project_file and (folder is None or path.stem.startswith("_")):
            continue
        root = path.parent if project_file else folder.parent  # type: ignore[union-attr]
        work = spaces.setdefault(root, Workspace(root))
        kind = "project" if project_file else store._KIND_FOLDERS[folder.name]  # type: ignore[union-attr]
        content = work.content(kind, path.stem)  # type: ignore[arg-type]
        text = path.read_bytes().decode().replace("\r\n", "\n")
        assert store.patched_definition_text(text, content, path) == text, path
        for key, value in content.items():
            work.change("same", [SetValue(kind=kind, id=path.stem, path=(key,), value=value)])  # type: ignore[arg-type]
        opened += 1
    assert opened > 40
    for work in spaces.values():
        assert work.changed() == [] and work.undo() is None and work.save() == []
    assert _snapshot(examples) == before


def test_edit_undo_redo_and_save_over_two_files(project: Path) -> None:
    before = _snapshot(project)
    work = Workspace(project)
    work.change(
        "Rename VOUT",
        [
            *_rename_pin(),
            SetValue(
                kind="fixture", id="bench", path=("connections", "out", "uut_pin"), value="OUT"
            ),
        ],
    )
    assert [(f.kind, f.change) for f in work.changed()] == [
        ("part", "changed"),
        ("fixture", "changed"),
    ]
    assert _new_problems(work) == [] and _snapshot(project) == before
    fixture = work.content("fixture", "bench")
    assert fixture["connections"]["out"]["uut_pin"] == "OUT"

    assert work.undo() == "Rename VOUT" and work.changed() == []
    assert work.content("fixture", "bench")["connections"]["out"]["uut_pin"] == "VOUT"
    assert work.redo() == "Rename VOUT" and work.redo() is None

    previews = work.preview()
    assert [p.path.name for p in previews] == ["rail.yaml", "bench.yaml"]
    assert "+    uut_pin: OUT   # measured here" in previews[1].diff
    saved = work.save()
    assert [s.version for s in saved] == [store.file_version(p.path) for p in previews]
    assert work.changed() == []
    for name, comments in (
        ("parts/rail.yaml", ["# The rail board.", "# input"]),
        ("fixtures/bench.yaml", ["# Direct wiring.", "# measured here"]),
    ):
        text = (project / name).read_text()
        assert all(comment in text for comment in comments), text
    # Undo after a save is an unsaved change again.
    work.undo()
    assert len(work.changed()) == 2


def test_problems_mark_what_was_there_and_work_from_a_thread(project: Path) -> None:
    (project / "stations" / "broken.yaml").write_text("instruments:\n  x: {mock: true}\n")
    work = Workspace(project)
    there = work.problems()
    assert [(p.file, p.existed_before) for p in there] == [("stations/broken.yaml", True)]

    # Renaming the pin in the part alone leaves the fixture naming a pin that is gone.
    work.change("Rename", _rename_pin())
    with ThreadPoolExecutor(1) as pool:
        found = pool.submit(work.problems).result()
    assert [(p.file, p.existed_before) for p in found] == [
        ("stations/broken.yaml", True),
        ("fixtures/bench.yaml", False),
    ]
    assert "VOUT" in found[1].problem and found[1].fix


def test_new_and_deleted_files_are_seen(project: Path) -> None:
    before = _snapshot(project)
    work = Workspace(project)
    # A deleted base: the file built on it no longer loads.
    work.delete("part", "rail")
    assert ("parts/rail_b.yaml", "base") in _new_problems(work)
    assert [p.id for p in work.problems() if p.file == "fixtures/bench.yaml"] == ["bench"]
    with pytest.raises(ConfigError, match="no part"):
        work.content("part", "rail")
    work.undo()
    assert work.changed() == []

    # A new file, in a folder that is not there yet, is validated and can be built on.
    work.new("profile", "quick", {"sequence": "nowhere"})
    assert _new_problems(work) == [("profiles/quick.yaml", "sequence")]
    work.new("sequence", "nowhere", {"steps": [{"name": "a", "test": "tests/test_a.py::test_a"}]})
    assert _new_problems(work) == []
    work.new("station", "st2", {"base": "st"})
    assert work.effective("station", "st2")["instruments"]["dmm"]["type"] == "dmm"
    work.new("asset", "st_1", {"station": "st2", "serial_number": "1"})
    assert _new_problems(work) == []
    work.new("part", "empty", {})
    work.change("name it", [SetValue(kind="part", id="empty", path=("name",), value="E")])
    assert work.content("part", "empty") == {"name": "E"}
    for kind, taken in (("part", "rail"), ("part", "empty"), ("project", "testerkit")):
        with pytest.raises(ConfigError, match="already exists"):
            work.new(kind, taken, {})  # type: ignore[arg-type]
    assert _snapshot(project) == before and not (project / "assets").exists()

    work.delete("sequence", "s")
    work.save()
    assert not (project / "sequences" / "s.yaml").exists()
    assert (project / "assets" / "st_1.yaml").is_file() and work.changed() == []


def test_content_is_what_the_file_states(project: Path) -> None:
    work = Workspace(project)
    assert work.content("part", "rail_b") == {"base": "rail", "description": "rev B"}
    work.change("net", [SetValue(kind="part", id="rail", path=("pins", "VIN", "net"), value="V")])
    assert work.effective("part", "rail_b")["pins"]["VIN"]["net"] == "V"
    sweep = work.content("sequence", "s")["steps"][0]["sweeps"][0]["vin"]
    assert sweep == {"linear": {"start": 1, "stop": {"param": "volts"}, "step": 1}}
    assert work.effective("sequence", "s")["steps"][0]["sweeps"][0]["vin"] == sweep
    # A sparse file stays sparse: an inherited entry is removed by writing null.
    work.change("drop", [SetValue(kind="part", id="rail_b", path=("pins",), value={"VIN": None})])
    assert list(work.effective("part", "rail_b")["pins"]) == ["VOUT"]
    work.save()
    assert (
        (project / "parts" / "rail_b.yaml")
        .read_text()
        .startswith("base: rail\ndescription: rev B\n")
    )


def test_a_refused_change_changes_nothing(project: Path) -> None:
    (project / "sequences" / "a.yaml").write_text("x: &a {v: 1}\ny: *a\n")
    work = Workspace(project)
    good = SetValue(kind="part", id="rail", path=("name",), value="other")
    for bad in (
        RemoveValue(kind="part", id="rail_b", path=("pins", "VIN")),
        RemoveValue(kind="part", id="rail_b", path=("name",)),
        SetValue(kind="part", id="rail", path=("characteristics", "c", "unit"), value="V"),
        SetValue(kind="fixture", id="bench", path=("parts", 3), value="x"),
        SetValue(kind="sequence", id="a", path=("y", "v"), value=2),  # behind an alias
        SetValue(kind="part", id="gone", path=("name",), value="x"),
    ):
        with pytest.raises(ConfigError):
            work.change("bad", [good, bad])
        assert work.changed() == [] and work.undo() is None
    work.change("append", [SetValue(kind="fixture", id="bench", path=("parts", 1), value="rail_b")])
    assert work.content("fixture", "bench")["parts"] == ["rail", "rail_b"]
    work.discard()
    assert work.changed() == [] and work.undo() is None


@pytest.mark.parametrize("meanwhile", ["changed", "removed", "created"])
def test_a_stale_file_blocks_the_whole_save(project: Path, meanwhile: str) -> None:
    work = Workspace(project)
    work.change("part", [SetValue(kind="part", id="rail", path=("name",), value="other")])
    if meanwhile == "created":
        work.new("part", "late", {"name": "mine"})
        (project / "parts" / "late.yaml").write_text("name: theirs\n")
    else:
        work.change("fx", [SetValue(kind="fixture", id="bench", path=("description",), value="d")])
        path = project / "fixtures" / "bench.yaml"
        path.write_text("parts: [rail]\n") if meanwhile == "changed" else path.unlink()
    before = _snapshot(project)
    with pytest.raises(store.StaleVersionError):
        work.save()
    assert _snapshot(project) == before


def test_a_write_failing_part_way_names_both(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (project / "parts" / "rail.yaml").write_bytes(_PART.replace("\n", "\r\n").encode())
    work = Workspace(project)
    work.change(
        "two",
        [
            SetValue(kind="part", id="rail", path=("name",), value="other"),
            SetValue(kind="fixture", id="bench", path=("description",), value="d"),
        ],
    )
    write = store.write_definition_text

    def failing(path: Path, text: str, *, original: bytes | None) -> bytes:
        if path.name == "bench.yaml":
            raise OSError("disk full")
        return write(path, text, original=original)

    monkeypatch.setattr(store, "write_definition_text", failing)
    with pytest.raises(PartialSaveError, match="disk full") as caught:
        work.save()
    assert [p.name for p in caught.value.written] == ["rail.yaml"]
    assert [p.name for p in caught.value.not_written] == ["bench.yaml"]
    assert [f.id for f in work.changed()] == ["bench"]
    saved = (project / "parts" / "rail.yaml").read_bytes()
    assert b"name: other\r\n" in saved and saved.count(b"\r\n") == saved.count(b"\n")
    monkeypatch.undo()
    work.save()
    assert work.changed() == []


def test_nothing_kept_crosses_pending_texts(project: Path) -> None:
    """Assets and units are cached by file time; unsaved text has none."""
    asset = project / "assets" / "st_1.yaml"
    asset.parent.mkdir()
    asset.write_text("station: st\nserial_number: '1'\n")
    for path in project.rglob("*.yaml"):
        os.utime(path, (0, 0))  # old enough for the asset cache to keep
    config = project / "testerkit.yaml"
    other = project / "assets" / "st_2.yaml"

    def seen() -> tuple[list[str], bool]:
        with project_root_for(config):
            units = project_names_and_units().units
        return [a.serial_number for a in store.list_assets(project_root=project)], "blip" in units

    assert seen() == (["1"], False)
    with store.pending_texts(
        {
            asset: "station: st\nserial_number: '9'\n",
            config: "name: editing\nunits:\n  blip: {quantity: voltage}\n",
        }
    ):
        assert seen() == (["9"], True)
        with store.pending_texts({other: "station: st\nserial_number: '2'\n"}):
            assert seen() == (["9", "2"], True)  # nested: both apply
        with store.pending_texts({asset: None}):
            assert seen() == ([], True)
        assert seen() == (["9"], True)
    assert seen() == (["1"], False)


def test_an_asset_failing_a_cross_file_check_is_its_own_problem(project: Path) -> None:
    """The other files are still checked, the fixture against its stations included."""
    work = Workspace(project)
    work.new("asset", "lost", {"station": "nowhere", "serial_number": "1"})
    work.change("Rename", _rename_pin())
    assert _new_problems(work) == [
        ("assets/lost.yaml", "station"),
        ("fixtures/bench.yaml", "fixture 'bench' connection 'out'"),
    ]

    (project / "assets").mkdir()
    for name, station in (("a", "st"), ("b", "st"), ("lost", "nowhere")):
        serial = "1" if station == "st" else "2"
        text = f"station: {station}\nserial_number: '{serial}'\n"
        (project / "assets" / f"{name}.yaml").write_text(text)
    result = CliRunner().invoke(main, ["validate"])
    assert result.exit_code == 1, result.output
    assert "assets/lost.yaml failed" in result.output and "assets/b.yaml failed" in result.output
    assert "stations/st.yaml passed" in result.output and "2 failed" in result.output


def test_validate_reads_only_the_project_it_is_given(
    project: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The current folder is another project, whose files do not load."""
    other = tmp_path_factory.mktemp("other")
    (other / "testerkit.yaml").write_text("nonsense: 1\n")
    (other / "assets").mkdir()
    (other / "assets" / "bad.yaml").write_text("nonsense: 1\n")
    files = {
        "testerkit.yaml": "name: editing\ndefault_station: st2\n",
        "instruments/meter.yaml": "manufacturer: Acme\nmodel: M1\ntype: dmm\n"
        "driver: collections.Counter\n",
        "stations/st2.yaml": "instruments:\n  psu: {type: psu, mock: true}\n"
        "  dmm: {definition: meter}\n",
        # Only the default station has the role this sequence needs.
        "sequences/s.yaml": "roles: [psu]\nsteps:\n  - name: a\n"
        "    test: tests/test_a.py::test_a\n    sweeps:\n      - vin: [1]\n",
        "fixtures/bench.yaml": _FIXTURE + "stations: [st]\n",
    }
    for name, text in files.items():
        (project / name).parent.mkdir(exist_ok=True)
        (project / name).write_text(text)
    monkeypatch.chdir(other)
    report = validate_project(project)
    assert [line for result in report.files for line in result.errors] == []


def test_save_refuses_new_problems(project: Path) -> None:
    work = Workspace(project)
    work.change("Rename", _rename_pin())
    before = _snapshot(project)
    with pytest.raises(SaveBlockedError, match="fixtures/bench.yaml") as caught:
        work.save()
    assert [(p.file, p.existed_before) for p in caught.value.problems] == [
        ("fixtures/bench.yaml", False)
    ]
    assert _snapshot(project) == before and len(work.changed()) == 1


def test_problems_are_judged_by_file(project: Path) -> None:
    part = project / "parts" / "rail.yaml"
    part.write_text("pins:\n  VOUT: {type: signal}\n")
    work = Workspace(project)
    pin = ("pins", "VOUT")
    # The file is still wrong after the edit, in another way: not a new problem.
    work.change("net", [SetValue(kind="part", id="rail", path=(*pin, "net"), value="N")])
    found = work.problems()
    assert found and all(p.existed_before for p in found)
    # Text that does not load is never written, broken before or not.
    before = _snapshot(project)
    with pytest.raises(ConfigError, match="designator"):
        work.save()
    assert _snapshot(project) == before


def test_a_broken_project_file_can_be_repaired(project: Path) -> None:
    (project / "testerkit.yaml").write_text("name: editing\nnonsense: 1\n")
    (project / "parts" / "other.yaml").write_text("nonsense: 1\n")
    (project / "profiles").mkdir()
    (project / "profiles" / "p.yaml").write_text("nonsense: 1\n")
    work = Workspace(project)
    work.change("repair", [RemoveValue(kind="project", id="testerkit", path=("nonsense",))])
    found = work.problems()
    assert found and all(p.existed_before for p in found), found
    work.save()
    assert (project / "testerkit.yaml").read_text() == "name: editing\n"


def test_text_and_whether_there_is_a_step_to_take(project: Path) -> None:
    work = Workspace(project)
    assert work.text("part", "rail") == _PART
    assert not work.can_undo and not work.can_redo
    work.change("rename", _rename_pin())
    assert "OUT:" in work.text("part", "rail")
    assert work.can_undo and not work.can_redo
    work.undo()
    assert work.can_redo and work.text("part", "rail") == _PART


def _rename(work: Workspace) -> None:
    work.rename("part", "rail", "board")


def test_a_rename_keeps_the_bytes_and_is_one_change(project: Path) -> None:
    old = project / "parts/rail.yaml"
    old.write_bytes(_PART.replace("\n", "\r\n").encode())
    bytes_before = old.read_bytes()
    (project / "parts/rail_b.yaml").unlink()
    (project / "fixtures/bench.yaml").unlink()
    work = Workspace(project)
    work.open("part", "rail")
    _rename(work)

    assert work.current_id("part", "rail") == "board"
    assert work.text("part", "board") == _PART
    with pytest.raises(ConfigError, match="there is no part"):
        work.content("part", "rail")
    [shown] = work.preview()
    assert isinstance(shown, FileSave)
    assert shown.path.name == "board.yaml" and shown.renamed_from == old
    assert "rename from" in shown.diff and "-name" not in shown.diff
    assert _new_problems(work) == []

    assert work.undo() == "Rename part rail to board"
    assert not work.changed() and work.current_id("part", "board") == "rail"
    work.redo()
    [saved] = work.save()
    assert saved.path.name == "board.yaml" and not old.exists()
    assert (project / "parts/board.yaml").read_bytes() == bytes_before

    work.undo()  # after a save, undo is a rename back
    [back] = work.preview()
    assert isinstance(back, FileSave) and back.renamed_from == project / "parts/board.yaml"
    work.save()
    assert old.read_bytes() == bytes_before and not (project / "parts/board.yaml").exists()


def test_a_rename_checks_both_names(project: Path) -> None:
    work = Workspace(project)
    for taken in ("rail_b", "rail"):
        with pytest.raises(ConfigError, match="taken"):
            work.rename("part", "rail", taken)
    with pytest.raises(ConfigError, match="usable id"):
        work.rename("part", "rail", "../out")
    assert not work.changed()

    _rename(work)
    work.rename("part", "board", "rail")  # back again is no change at all
    assert not work.changed()

    _rename(work)
    (project / "parts/rail.yaml").write_bytes(_PART.encode() + b"# someone else\n")
    (project / "parts/rail_b.yaml").unlink()
    (project / "fixtures/bench.yaml").unlink()
    with pytest.raises(StaleVersionError):
        work.save()
    assert not (project / "parts/board.yaml").exists()


def test_a_rename_is_checked(project: Path) -> None:
    work = Workspace(project)
    _rename(work)  # the fixture and rail_b still name "rail"
    assert {file for file, _ in _new_problems(work)} >= {"parts/rail_b.yaml"}
    with pytest.raises(SaveBlockedError):
        work.save()

    work.discard()
    (project / "parts/rail_b.yaml").write_bytes(b"name: B\nwrong: 1\n")
    work.rename("part", "rail_b", "rail_c")
    assert _new_problems(work) == []  # it was wrong before under its old name


def test_a_key_is_renamed_where_it_is(project: Path) -> None:
    work = Workspace(project)
    work.change("rename", [RenameKey(kind="part", id="rail", path=("pins", "VIN"), name="V_IN")])
    assert work.text("part", "rail") == _PART.replace("  VIN:", "  V_IN:")
    with pytest.raises(ConfigError, match="already"):
        work.change("x", [RenameKey(kind="part", id="rail", path=("pins", "V_IN"), name="VOUT")])
    with pytest.raises(ConfigError, match="nothing"):
        work.change("x", [RenameKey(kind="part", id="rail", path=("pins", "NO"), name="N")])


def test_edits_of_one_change_are_made_one_after_another(project: Path) -> None:
    path = project / "parts/rows.yaml"
    path.write_bytes(b"name: R\nrows:\n  # one\n  - a: 1\n  # two\n  - a: 2\n")
    work = Workspace(project)

    def put(index: int, value: int) -> SetValue:
        return SetValue(kind="part", id="rows", path=("rows", index, "a"), value=value)

    work.change("both", [put(0, 10), put(1, 20)])
    text = work.text("part", "rows")
    assert "# one\n  - a: 10\n  # two\n  - a: 20" in text
    with pytest.raises(ConfigError):
        work.change("half", [put(0, 30), put(7, 1)])
    assert work.text("part", "rows") == text
    assert work.undo() == "both" and not work.changed()


_COMMENTED = """\
# A board.
name: Rail board
description: rev A   # beside the description

pins:
  # above VIN
  VIN:
    designator: TP1
    net: VIN_5V   # input
  # between the pins
  VOUT:
    designator: TP2
    # above the net
    net: VOUT_3V3
    # below the net
  GND: {designator: TP3, net: GND}   # one line
buses:
  i2c:
    - VIN
    - VOUT   # second
    # below the list
"""


def _set(path: tuple, value: object) -> SetValue:
    return SetValue(kind="part", id="commented", path=path, value=value)


def _gone(*path: str | int) -> RemoveValue:
    return RemoveValue(kind="part", id="commented", path=path)


_RUNS = {
    "two values": [_set(("name",), "Board"), _set(("pins", "VIN", "net"), "V5")],
    "both halves of a pair": [
        _set(("pins", "VIN", "designator"), "J1"),
        _set(("pins", "VIN", "net"), "V5"),
    ],
    "beside comments": [_set(("description",), "rev B"), _set(("pins", "VIN", "net"), "V5")],
    "comment above and below": [
        _set(("pins", "VOUT", "net"), "V33"),
        _set(("pins", "VOUT", "designator"), "J2"),
    ],
    "a one-line map": [
        _set(("pins", "GND", "net"), "AGND"),
        _set(("pins", "GND", "designator"), "J3"),
    ],
    "new keys": [_set(("pins", "VIN", "type"), "power"), _set(("pins", "VOUT", "type"), "signal")],
    "a new map then into it": [
        _set(("pins", "EN"), {"designator": "TP4"}),
        _set(("pins", "EN", "net"), "EN"),
    ],
    "remove a key": [_gone("pins", "VIN", "net"), _set(("pins", "VOUT", "net"), "V33")],
    "remove the key under a comment": [_gone("pins", "VOUT", "net"), _set(("name",), "Board")],
    "remove an entry with comments": [_gone("pins", "VOUT"), _set(("name",), "Board")],
    "a list item removed, another set": [
        _gone("buses", "i2c", 0),
        _set(("buses", "i2c", 0), "SDA"),
        _set(("buses", "i2c", 1), "SCL"),
    ],
    "a key removed and set around others": [
        _gone("description"),
        _set(("name",), "Board"),
        _gone("pins"),
        _set(("pins",), {"VIN": {"designator": "TP1"}}),
        _set(("description",), "rev C"),
    ],
    "remove then add": [_gone("description"), _set(("description",), "rev C")],
    "list items": [_set(("buses", "i2c", 0), "GND"), _set(("buses", "i2c", 2), "VOUT")],
    "remove a list item": [_gone("buses", "i2c", 0), _set(("buses", "i2c", 0), "GND")],
    "remove every list item": [_gone("buses", "i2c", 0), _gone("buses", "i2c", 0)],
    "remove every key of a map": [
        _gone("pins", "VIN", "designator"),
        _gone("pins", "VIN", "net"),
        _set(("pins", "VIN", "designator"), "J1"),
    ],
    "an edit that changes nothing": [_set(("name",), "Rail board"), _set(("name",), "Board")],
    "back to what it was": [_set(("name",), "Board"), _set(("name",), "Rail board")],
    "a whole map over comments": [
        _set(("pins", "VIN"), {"designator": "J1"}),
        _set(("name",), "Board"),
    ],
}


def _outcome(project: Path, edits: list, *, one_by_one: bool) -> str:
    work = Workspace(project)
    work.open("part", "commented")
    try:
        if one_by_one:
            for edit in edits:
                work.change("one", [edit])
        else:
            work.change("all", edits)
    except ConfigError as exc:
        return f"refused: {exc.problem}"
    return work.text("part", "commented")


@pytest.mark.parametrize("name", _RUNS)
def test_a_run_of_edits_reads_as_if_made_one_after_another(project: Path, name: str) -> None:
    (project / "parts" / "commented.yaml").write_text(_COMMENTED)
    edits = _RUNS[name]
    assert _outcome(project, edits, one_by_one=False) == _outcome(project, edits, one_by_one=True)


def test_a_run_of_edits_is_patched_once(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (project / "parts" / "commented.yaml").write_text(_COMMENTED)
    patches: list[None] = []
    real = store.patched_definition_text
    monkeypatch.setattr(
        store, "patched_definition_text", lambda *a: patches.append(None) or real(*a)
    )
    work = Workspace(project)
    work.open("part", "commented")
    work.change("two", _RUNS["two values"])
    assert len(patches) == 1
    patches.clear()
    work.change("lost", _RUNS["remove an entry with comments"])
    assert len(patches) > 1  # a comment would go, so they are made one by one
