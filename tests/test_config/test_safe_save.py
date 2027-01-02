"""A save changes only its own lines, and never leaves a damaged or unchecked file (Y256)."""

from __future__ import annotations

import copy
import os
import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli._setup import SetupPlan
from testerkit.cli.root import main
from testerkit.config_errors import ConfigError
from testerkit.models.instrument import InstrumentInfo
from testerkit.models.station import StationDefinition, StationInstrumentConfig
from testerkit.store import (
    StaleVersionError,
    UnwritableChangeError,
    definition_snapshot,
    file_version,
    get_catalog_entry,
    get_fixture,
    get_part,
    get_station,
    load_asset,
    load_catalog_entry,
    load_fixture,
    load_part,
    load_profile,
    load_sequence,
    load_station,
    save_asset,
    save_catalog_entry,
    save_fixture,
    save_part,
    save_profile,
    save_sequence,
    save_station,
    scan_catalog_entries,
    scan_fixtures,
    scan_parts,
    scan_stations,
)

_EXAMPLES = Path(__file__).parents[2] / "examples"

_KINDS = {
    "assets": (load_asset, save_asset),
    "fixtures": (load_fixture, save_fixture),
    "instruments": (load_catalog_entry, save_catalog_entry),
    "parts": (load_part, save_part),
    "sequences": (load_sequence, save_sequence),
    "stations": (load_station, save_station),
}

_SEQUENCE = """\
# Rail checks.
limits:
    v_rail: {low: 3.2, high: 3.4, unit: V}   # datasheet

steps:
    # first: power
    - name: power
      test: tests/test_rail.py::test_power

    # second: sweep the input
    - name: sweep
      test: tests/test_rail.py::test_sweep
      sweeps:
          - {vin: [3.3, 5.0]}   # nominal
          - load:
                - 0.1
                - 0.5

    # third: idle
    - name: idle
      test: tests/test_rail.py::test_idle
"""


def _changed_lines(diff: str) -> list[str]:
    return [x for x in diff.splitlines() if x[:1] in "+-" and x[:3] not in ("+++", "---")]


def test_an_edit_changes_only_its_own_lines(tmp_path: Path) -> None:
    (tmp_path / "sequences").mkdir()
    path = tmp_path / "sequences" / "rail.yaml"
    path.write_text(_SEQUENCE)
    sequence = load_sequence(path)
    power, sweep, idle = sequence.main

    swept = sweep.model_dump(exclude_defaults=True)
    swept["sweeps"][0]["vin"] = [3.3, 5.5]
    edited = type(sequence).model_validate(
        sequence.model_dump(exclude_defaults=True) | {"id": "rail", "steps": [power, swept, idle]}
    )
    result = save_sequence(edited, project_root=tmp_path)

    assert _changed_lines(result.diff) == [
        "-          - {vin: [3.3, 5.0]}   # nominal",
        "+          - {vin: [3.3, 5.5]}   # nominal",
    ]
    assert result.version == file_version(path)

    # Reordered, removed and added steps: each kept step keeps its own comment and lines.
    added = {"name": "off", "test": "tests/test_rail.py::test_off"}
    reordered = type(sequence).model_validate(
        sequence.model_dump(exclude_defaults=True) | {"id": "rail", "steps": [idle, power, added]}
    )
    save_sequence(reordered, project_root=tmp_path)

    text = path.read_text()
    assert text.startswith(_SEQUENCE.split("    # first")[0])
    assert "    # third: idle\n    - name: idle\n" in text
    assert "    # first: power\n    - name: power\n" in text
    assert text.index("# third") < text.index("# first") < text.index('name: "off"')
    assert "# second" not in text
    assert [s.name for s in load_sequence(path).main] == ["idle", "power", "off"]
    print(text)


def test_saving_an_unchanged_example_leaves_its_bytes(tmp_path: Path) -> None:
    shutil.copytree(
        _EXAMPLES, tmp_path / "e", ignore=shutil.ignore_patterns("data", ".venv", "__pycache__")
    )
    saved = 0
    for path in sorted((tmp_path / "e").rglob("*.yaml")):
        kind = path.parent.name
        if kind != "profiles" and kind not in _KINDS:
            continue
        before = path.read_bytes()
        if kind == "profiles":
            result = save_profile(path.stem, load_profile(path), project_root=path.parents[1])
        else:
            load, save = _KINDS[kind]
            result = save(load(path), project_root=path.parents[1])
        assert (result.path, result.diff, path.read_bytes()) == (path, "", before)
        saved += 1
    others = {"testerkit.yaml", ".pre-commit-config.yaml"}
    assert saved == sum(p.name not in others for p in (tmp_path / "e").rglob("*.yaml"))


def test_a_save_that_cannot_complete_leaves_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "stations").mkdir()
    path = tmp_path / "stations" / "bench.yaml"
    original = (
        b"# bench 1\r\nmanufacturer: Acme\r\nmodel: B1\r\nrevision: A\r\n"
        b"location: lab   # second floor\r\n"
    )
    path.write_bytes(original)
    path.chmod(0o640)
    station = load_station(path)
    moved = station.model_copy(update={"location": "annex"})
    version = file_version(path)

    # A preview writes nothing and says what would change.
    preview = save_station(moved, project_root=tmp_path, preview=True)
    assert "+location: annex   # second floor" in preview.diff
    assert (preview.version, path.read_bytes()) == (version, original)

    # A result that does not load never reaches the file.
    role = StationInstrumentConfig(type="dmm", definition="nowhere")
    broken = station.model_copy(update={"instruments": {"dmm": role}})
    with pytest.raises(ConfigError, match="nowhere"):
        save_station(broken, project_root=tmp_path)
    assert path.read_bytes() == original

    def full_disk(_fd: int) -> None:
        raise OSError("no space left")

    with monkeypatch.context() as patched:
        patched.setattr(os, "fsync", full_disk)
        with pytest.raises(OSError, match="no space"):
            save_station(moved, project_root=tmp_path)
    assert path.read_bytes() == original
    assert list(path.parent.iterdir()) == [path]

    with pytest.raises(StaleVersionError, match="bench.yaml"):
        save_station(moved, project_root=tmp_path, version="old")
    assert path.read_bytes() == original

    # Through a symlink: the target changes, keeping its permissions and line endings.
    target = tmp_path / "bench-real.yaml"
    path.rename(target)
    path.symlink_to(target)
    save_station(moved, project_root=tmp_path, version=version)
    assert path.is_symlink()
    assert target.read_bytes() == original.replace(b"location: lab", b"location: annex")
    assert target.stat().st_mode & 0o777 == 0o640

    path.unlink()
    with pytest.raises(StaleVersionError, match="removed"):
        save_station(moved, project_root=tmp_path, version=version)
    assert not path.exists()


def _resaved(path: Path, save, load, change) -> str:
    """Load *path*, apply *change* to its set values, save, and return the file's text."""
    model = load(path)
    data = model.model_dump(exclude_unset=True)
    change(data)
    save(type(model).model_validate({"id": path.stem} | data), project_root=path.parents[1])
    return path.read_text()


_STEP_A = "    - name: a\n      test: t::a\n"
_STEP_B = "    # about b\n\n    - name: b\n      test: t::b\n"
_STEPS = f"steps:\n{_STEP_A}\n{_STEP_B}\n    # end of steps\n\ndescription: x\n"


def test_comments_stay_with_their_entry(tmp_path: Path) -> None:
    (tmp_path / "sequences").mkdir()
    path = tmp_path / "sequences" / "s.yaml"

    def edit(text: str, change) -> str:
        path.write_text(text)
        return _resaved(path, save_sequence, load_sequence, change)

    # A comment above a step is that step's, blank lines or not; one at the end stays there.
    new = {"name": "c", "test": "t::c"}
    assert edit(_STEPS, lambda d: d["steps"].pop(0)) == _STEPS.replace(_STEP_A + "\n", "")
    assert edit(_STEPS, lambda d: d["steps"].pop(1)) == _STEPS.replace("\n" + _STEP_B, "")
    reordered = edit(_STEPS, lambda d: d["steps"].reverse())
    assert reordered.startswith("steps:\n" + _STEP_B + "\n" + _STEP_A)
    added = edit(_STEPS, lambda d: d["steps"].extend([new, {"name": "d", "test": "t::d"}]))
    assert added.count("# about b") == added.count("# end of steps") == 1
    assert added.index("name: d") < added.index("# end of steps")

    # A renamed step is the same step: its comments, key order and number forms stay.
    renamed = (
        "steps:\n    - test: t::a   # why\n      name: a\n"
        "      limits:\n          v: {high: 2, unit: V}   # datasheet\n"
    )
    assert edit(renamed, lambda d: d["steps"][0].update(name="up")) == renamed.replace(
        "name: a", "name: up"
    )

    # A "-" in a comment is not the list's dash.
    dashed = "steps:\n  - # power-on check\n    name: a\n    test: t::a\n"
    assert edit(dashed, lambda d: d["steps"].append(new)).startswith(dashed)

    # One entry per line inside brackets: each keeps its own comments.
    listed = (
        "steps:\n  - name: a\n    test: t::a\n    params:\n      v: [\n"
        "        3.0,  # brown-out\n        # typical\n        5.0,  # nominal\n"
        "        5.5   # abs max\n      ]\n"
    )

    def values(*numbers: float):
        return lambda d: d["steps"][0]["params"].update(v=list(numbers))

    assert edit(listed, values(3.0, 3.3, 5.0, 5.5)) == listed.replace(
        "        # typical", "        3.3,\n        # typical"
    )
    assert edit(listed, values(5.5, 3.0)) == listed.split("        3.0")[0] + (
        "        5.5,   # abs max\n        3.0  # brown-out\n      ]\n"
    )
    mapped = (
        "steps:\n  - name: a\n    test: t::a\n    params: {\n"
        "      x: 1,  # first\n      y: 2   # second\n    }\n"
    )
    assert edit(mapped, lambda d: d["steps"][0]["params"].update(z=3)) == mapped.replace(
        "y: 2   # second", "y: 2,   # second\n      z: 3"
    )

    # Comments that cannot each stay with their value: nothing is written.
    crowded = listed.replace("3.0,  # brown-out\n        ", "3.0, 3.3,  # low\n        ")
    with pytest.raises(UnwritableChangeError, match="comment") as refused:
        edit(crowded, values(5.0))
    assert (refused.value.line, path.read_text()) == (5, crowded)


def test_ordinary_changes_are_written(tmp_path: Path) -> None:
    (tmp_path / "stations").mkdir()
    family = tmp_path / "stations" / "family.yaml"
    family.write_text("instruments:\n  psu: {type: psu, mock: true}\n")
    (tmp_path / "stations" / "fam2.yaml").write_text("location: elsewhere\n")
    path = tmp_path / "stations" / "b.yaml"
    text = (
        "base: family\n"
        "description:\n"
        "instruments:\n"
        '  dmm: {type: dmm, resource_name: Y, mock: true, mock_config: {"1": 2}}\n'
    )
    path.write_text(text)

    def save(role_changes: dict | None = None, **changes: object) -> str:
        station = load_station(path)
        data = station.instruments["dmm"].model_dump(exclude_unset=True)
        for key, value in (role_changes or {}).items():
            data.pop(key) if value is None else data.update({key: value})
        roles = station.instruments | {"dmm": StationInstrumentConfig.model_validate(data)}
        save_station(
            station.model_copy(update={"instruments": roles, **changes}), project_root=tmp_path
        )
        return path.read_text()

    # A quoted key added to a flow mapping keeps its quotes; a long text fills an empty value.
    assert save({"mock_config": {"1": 2, "2": 3}}) == text.replace("2}}", '2, "2": 3}}')
    long = "word " * 60 + "end"
    assert f"description: {long}\n" in save(description=long)

    # A removed field with a default removes it, and does not write the default.
    assert "mock: " not in save({"mock": None}).replace("mock_config", "")

    # ... and so does the label that defaults to the file name.
    path.write_text("name: Bench\nlocation: lab\n")
    station = load_station(path)
    save_station(station.model_copy(update={"name": "b"}), project_root=tmp_path)
    assert path.read_text() == "location: lab\n"
    path.write_text(text)

    # Another base: what did not change stays as written, and a missing base is named.
    before = path.read_text()
    changed = save(base="fam2")
    assert before.split("instruments:\n")[1] in changed
    with pytest.raises(ConfigError, match="'nope'"):
        save(base="nope")

    # Each untouched line keeps its own line ending.
    path.write_bytes(b"location: lab\r\nmodel: B1\nrevision: A\r\nmanufacturer: Acme\r\n")
    station = load_station(path)
    save_station(station.model_copy(update={"model": "B2"}), project_root=tmp_path)
    assert path.read_bytes() == (
        b"location: lab\r\nmodel: B2\r\nrevision: A\r\nmanufacturer: Acme\r\n"
    )

    path.chmod(0o444)
    with pytest.raises(UnwritableChangeError, match="read-only"):
        save_station(station.model_copy(update={"model": "B3"}), project_root=tmp_path)
    assert b"B2" in path.read_bytes()


def test_an_edit_made_meanwhile_is_not_lost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "stations").mkdir()
    path = tmp_path / "stations" / "b.yaml"
    path.write_text("location: lab\n")

    # The content and its version come from one read.
    with definition_snapshot("stations", "b", project_root=tmp_path) as version:
        path.write_text("location: theirs\n")
        station = get_station("b", project_root=tmp_path)
    assert station is not None and station.location == "lab"
    assert version != file_version(path)

    # An edit while the new file is being flushed is seen.
    path.write_text("location: lab\n")
    fsync = os.fsync

    def edited_meanwhile(descriptor: int) -> None:
        fsync(descriptor)
        path.write_text("location: theirs\n")

    monkeypatch.setattr(os, "fsync", edited_meanwhile)
    with pytest.raises(StaleVersionError):
        save_station(
            station.model_copy(update={"location": "mine"}),
            project_root=tmp_path,
            version=file_version(path),
        )
    assert path.read_text() == "location: theirs\n"
    assert list(path.parent.iterdir()) == [path]


def test_setup_writes_nothing_when_the_file_changed_while_it_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    for kind, command, answers in (
        ("station", ["station", "setup"], "b\n"),
        ("fixture", ["fixture", "setup", "b"], ""),
    ):
        path = tmp_path / f"{kind}s" / "b.yaml"
        path.parent.mkdir()
        path.write_text("description: mine\n")

        def confirm(_plan: object, _yes: bool, path: Path = path) -> bool:
            path.write_text("description: theirs\n")
            return True

        module = f"testerkit.cli.{kind}"
        plan = SetupPlan(roles={"dmm": StationInstrumentConfig(type="dmm", mock=True)})
        monkeypatch.setattr(f"{module}.scan", lambda *a, plan=plan, **k: [("R", None)])
        monkeypatch.setattr(f"{module}.plan_instrument_setup", lambda *a, plan=plan, **k: plan)
        monkeypatch.setattr(f"{module}.confirm_plan", confirm)
        if kind == "fixture":
            monkeypatch.setattr(f"{module}.scan", lambda _p, cls=None, **k: [])

        result = CliRunner().invoke(main, command, input=answers)

        assert (result.exit_code, path.read_text()) == (1, "description: theirs\n"), result.output
        assert "changed while this ran" in result.output


def test_numbers_are_read_back_as_the_numbers_written(tmp_path: Path) -> None:
    numbers = [5e-6, 5.5e-06, 2e-9, 1e16, -1e-6, -2.5, 5e-05]
    config = {
        "type": "dmm",
        "mock": True,
        "mock_config": {f"n{i}": x for i, x in enumerate(numbers)},
    }
    role = StationInstrumentConfig.model_validate(config)
    path = tmp_path / "stations" / "b.yaml"
    for _ in ("a new file", "a role added to a file"):
        roles = {"dmm": role} if not path.exists() else {"dmm": role, "two": role}
        save_station(StationDefinition(id="b", instruments=roles), project_root=tmp_path)
        for held in load_station(path).instruments.values():
            assert list(held.mock_config.values()) == numbers

    # Changing one inherited range of a definition whose base holds such numbers.
    shutil.copytree(_EXAMPLES / "06-station-instruments", tmp_path / "six")
    bench = tmp_path / "six" / "instruments" / "bench_dmm.yaml"
    entry = load_catalog_entry(bench)
    capabilities = copy.deepcopy(entry.capabilities)
    span = next(s.range for c in capabilities for s in c.signals.values() if s.range)
    span.high = 750.0
    changed = entry.model_copy(update={"capabilities": capabilities})
    save_catalog_entry(changed, project_root=tmp_path / "six")
    assert load_catalog_entry(bench).capabilities == capabilities


def test_a_changed_item_keeps_only_its_own_comments(tmp_path: Path) -> None:
    (tmp_path / "sequences").mkdir()
    path = tmp_path / "sequences" / "s.yaml"

    def edit(text: str, change) -> str:
        path.write_text(text)
        return _resaved(path, save_sequence, load_sequence, change)

    swept = (
        "steps:\n  - name: a\n    test: t::a\n    sweeps:\n      - load:\n"
        "          - 0.1   # light\n          - 0.5   # nominal\n          - 1.0   # full\n"
    )

    def loads(*values: float):
        return lambda d: d["steps"][0]["sweeps"][0].update(load=list(values))

    # One removed, another changed: the changed one is told by its neighbours.
    assert edit(swept, loads(0.5, 2.0)) == swept.replace("          - 0.1   # light\n", "").replace(
        "1.0   # full", "2.0   # full"
    )

    # Several changed between the same neighbours, with comments: refused.
    two = "steps:\n  - name: a   # one\n    test: t::a\n  - name: b\n    test: t::b\n"
    renamed = lambda d: [s.update(name=s["name"] + "2") for s in d["steps"]]  # noqa: E731
    for text, change in (
        (two, renamed),
        (swept, loads(0.2, 0.7, 1.0)),
        (
            swept.split("      - load:")[0] + "      - load: [\n          0.1,  # light\n"
            "          0.5\n        ]\n",
            loads(0.2, 0.7),
        ),
    ):
        with pytest.raises(UnwritableChangeError, match="separate saves"):
            edit(text, change)
        assert path.read_text() == text
    # ... without comments they are removed and added.
    assert "name: b2" in edit(two.replace("   # one", ""), renamed).replace('"', "")

    # An emptied map or list keeps the comment on its own line; its entries' go with them.
    for name, empty in (("params", "{}"), ("sweeps", "[]")):
        entry = "x: 1" if name == "params" else "- v: [1]"
        step = f"steps:\n  - name: a\n    test: t::a\n    {name}:   # mine\n"
        rest = "    retry: {max_retries: 1}\n"
        held = f"{step}      # about\n      {entry}   # gone\n        # tail\n{rest}"
        emptied = held.split("      # about")[0].replace(":   # mine", f": {empty}   # mine")
        emptied += rest

        def empty_it(d: dict, name: str = name) -> None:
            d["steps"][0][name] = type(d["steps"][0][name])()

        assert edit(held, empty_it) == emptied

    # Text keeps the comment on the line that opens it.
    block = "description: |  # keep\n  old\n  text\nsteps:\n  - name: a\n    test: t::a\n"
    for new in ("new\ntext\n", "new"):
        after = edit(block, lambda d, new=new: d.update(description=new))
        assert "# keep" in after.splitlines()[0], after


def test_setup_checks_every_file_before_it_writes_the_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    found = [
        (name, InstrumentInfo(manufacturer="Acme", model=model, serial_number=serial))
        for name, model, serial in (("R1", "PSU-1", "S1"), ("R2", "DMM-1", ""))
    ]
    monkeypatch.setattr("testerkit.cli.station.scan", lambda *a, **k: found)
    (tmp_path / "instruments").mkdir()
    (tmp_path / "instruments" / "acme_psu_1.yaml").write_text(
        "manufacturer: Acme\nmodel: PSU-1\ntype: psu\n"
    )
    new_definition = tmp_path / "instruments" / "acme_dmm_1.yaml"
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "b.yaml").write_text("description: mine\n")
    (tmp_path / "assets").mkdir()
    asset = tmp_path / "assets" / "psu.yaml"
    asset.write_text('instrument: acme_psu_1\nserial_number: "S1"\nlocation: old\n')

    def confirm(_plan: object, _yes: bool) -> bool:
        asset.write_text(asset.read_text().replace("old", "theirs"))
        return True

    monkeypatch.setattr("testerkit.cli.station.confirm_plan", confirm)
    answers = "b\npsu\n2030-01-01\ndmm\ndmm\n"

    result = CliRunner().invoke(main, ["station", "setup"], input=answers)

    assert result.exit_code == 1 and "assets/psu.yaml changed" in result.output, result.output
    assert "theirs" in asset.read_text() and "cal_due" not in asset.read_text()
    assert not new_definition.exists()

    refused = CliRunner().invoke(main, ["station", "setup"], input="line1/bench\n")
    assert refused.exit_code == 1 and "usable id" in refused.output, refused.output
    assert not new_definition.exists()


def test_an_edit_made_during_an_unversioned_save_is_not_lost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "stations" / "b.yaml"
    path.parent.mkdir()
    path.write_text("location: lab\n")
    monkeypatch.setattr(os, "fsync", lambda _fd: path.write_text("location: theirs\n"))

    with pytest.raises(StaleVersionError):
        save_station(StationDefinition(id="b", location="mine"), project_root=tmp_path)

    assert path.read_text() == "location: theirs\n"


def test_a_file_that_appears_during_a_save_is_not_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "stations" / "b.yaml"

    def appear(_fd: int) -> None:
        path.write_text("location: theirs\n")

    monkeypatch.setattr(os, "fsync", appear)

    with pytest.raises(StaleVersionError, match="changed or was removed"):
        save_station(StationDefinition(id="b", location="mine"), project_root=tmp_path)

    assert path.read_text() == "location: theirs\n"
    assert list(path.parent.iterdir()) == [path]


def test_setup_checks_that_every_file_is_writable_and_names_what_it_wrote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    info = InstrumentInfo(manufacturer="Acme", model="DMM-1", serial_number="S1")
    monkeypatch.setattr("testerkit.cli.station.scan", lambda *a, **k: [("R", info)])
    station = tmp_path / "stations" / "b.yaml"
    station.parent.mkdir()
    station.write_text("description: mine\n")
    definition = tmp_path / "instruments" / "acme_dmm_1.yaml"

    def setup():
        return CliRunner().invoke(
            main, ["station", "setup", "--yes"], input="b\ndmm\ndmm\n2030-01-01\n"
        )

    station.chmod(0o444)
    refused = setup()
    assert refused.exit_code == 1 and "read-only" in refused.output, refused.output
    assert "nothing was written" in refused.output
    assert not definition.exists() and not (tmp_path / "assets").exists()
    station.chmod(0o644)

    def fail(*args: object, **kwargs: object) -> object:
        if kwargs.get("preview"):
            return save_station(*args, **kwargs)  # type: ignore[arg-type]
        raise StaleVersionError(file=station, problem="it changed; nothing was written")

    monkeypatch.setattr("testerkit.cli.station.save_station", fail)
    failed = setup()
    assert failed.exit_code == 1 and definition.exists(), failed.output
    assert "nothing was written" not in failed.output
    assert "Already written: instruments/acme_dmm_1.yaml, assets/" in failed.output


def test_a_new_definition_does_not_edit_a_file_that_appears(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    info = InstrumentInfo(manufacturer="Acme", model="DMM-1", serial_number="")
    monkeypatch.setattr("testerkit.cli.station.scan", lambda *a, **k: [("R", info)])
    station = tmp_path / "stations" / "b.yaml"
    definition = tmp_path / "instruments" / "acme_dmm_1.yaml"
    theirs = "manufacturer: Acme\nmodel: DMM-1\ntype: dmm\ndescription: theirs\n"

    def setup_with(save: str, real, path: Path, text: str):
        def appear_then_save(*args, **kwargs):
            if not kwargs.get("preview"):
                path.parent.mkdir(exist_ok=True)
                path.write_text(text)
            return real(*args, **kwargs)

        with monkeypatch.context() as patched:
            patched.setattr(save, appear_then_save)
            result = CliRunner().invoke(main, ["station", "setup", "--yes"], input="b\ndmm\ndmm\n")
        assert result.exit_code == 1 and "changed or was removed" in result.output, result.output
        assert path.read_text() == text
        return result

    setup_with("testerkit.cli._setup.save_catalog_entry", save_catalog_entry, definition, theirs)
    definition.unlink()
    result = setup_with(
        "testerkit.cli.station.save_station", save_station, station, "description: theirs\n"
    )
    assert "Already written: instruments/acme_dmm_1.yaml" in result.output


def test_a_new_file_that_cannot_be_written_whole_is_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_open = Path.open

    def no_links(*args: object) -> None:
        raise OSError("no hard links here")

    def disk_full(self: Path, mode: str = "r", *args, **kwargs):
        handle = real_open(self, mode, *args, **kwargs)
        if self.name == "b.yaml" and mode == "xb":
            write = handle.write

            def part_of(data: bytes) -> int:
                write(data[:3])
                raise OSError("disk full")

            handle.write = part_of  # type: ignore[method-assign]
        return handle

    monkeypatch.setattr(os, "link", no_links)
    with monkeypatch.context() as patched:
        patched.setattr(Path, "open", disk_full)
        with pytest.raises(OSError, match="disk full"):
            save_station(StationDefinition(id="b", location="mine"), project_root=tmp_path)
    assert list((tmp_path / "stations").iterdir()) == []

    save_station(StationDefinition(id="b", location="mine"), project_root=tmp_path)
    assert load_station(tmp_path / "stations" / "b.yaml").location == "mine"


@pytest.mark.parametrize("text", ["locat\n", "- a\n"])
def test_a_file_without_fields_is_an_invalid_file(tmp_path: Path, text: str) -> None:
    for kind, scan_kind, get_kind in (
        ("stations", scan_stations, get_station),
        ("parts", scan_parts, get_part),
        ("fixtures", scan_fixtures, get_fixture),
        ("instruments", scan_catalog_entries, get_catalog_entry),
    ):
        path = tmp_path / kind / "odd.yaml"
        path.parent.mkdir()
        path.write_text(text)
        problems = scan_kind(project_root=tmp_path).problems
        assert [p.id for p in problems] == ["odd"] and "not a mapping" in problems[0].problem
        with pytest.raises(ConfigError, match="not a mapping"):
            get_kind("odd", project_root=tmp_path)
